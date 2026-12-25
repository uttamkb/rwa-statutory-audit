from __future__ import annotations

import os
import sqlite3
import tempfile
from pathlib import Path
from typing import Any

from openpyxl.utils.exceptions import IllegalCharacterError

from rwa_audit.expenses.logger import export_expense_register_xlsx


def _output_path(conn: sqlite3.Connection, society_id: int) -> Path:
    society = conn.execute(
        "SELECT workspace_dir, financial_year FROM societies WHERE id = ?",
        (society_id,),
    ).fetchone()
    if not society:
        raise ValueError(f"Society id={society_id} not found")
    safe_fy = society["financial_year"].replace(" ", "_").replace("/", "-")
    filename = f"Expense_tracker_{safe_fy}_AppExport.xlsx"
    return Path(society["workspace_dir"]) / "audit_output" / "consolidated" / filename


def enqueue_tracker_export(conn: sqlite3.Connection, society_id: int) -> None:
    conn.execute(
        """
        INSERT INTO expense_tracker_sync_queue (society_id)
        VALUES (?)
        ON CONFLICT(society_id) DO UPDATE SET
            last_error = '',
            queued_at = datetime('now')
        """,
        (society_id,),
    )


def tracker_sync_status(conn: sqlite3.Connection, society_id: int) -> dict[str, Any]:
    output_path = _output_path(conn, society_id)
    pending = conn.execute(
        "SELECT last_error FROM expense_tracker_sync_queue WHERE society_id = ?",
        (society_id,),
    ).fetchone()
    return {
        "target_name": output_path.name,
        "output_path": str(output_path),
        "output_dir": str(output_path.parent),
        "file_exists": output_path.is_file(),
        "configured": True,
        "pending_count": int(pending is not None),
        "last_error": pending["last_error"] if pending else "",
    }


def sync_pending_tracker_writes(
    conn: sqlite3.Connection, society_id: int
) -> dict[str, Any]:
    pending = conn.execute(
        "SELECT 1 FROM expense_tracker_sync_queue WHERE society_id = ?",
        (society_id,),
    ).fetchone()
    if not pending:
        return tracker_sync_status(conn, society_id) | {"synced_count": 0}

    output_path = _output_path(conn, society_id)
    temporary_path: Path | None = None
    try:
        output_path.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.NamedTemporaryFile(
            dir=output_path.parent,
            prefix=f".{output_path.stem}.",
            suffix=output_path.suffix,
            delete=False,
        ) as temporary:
            temporary_path = Path(temporary.name)
        export_expense_register_xlsx(conn, society_id, temporary_path)
        os.replace(temporary_path, output_path)
    except (OSError, ValueError, IllegalCharacterError) as exc:
        error_message = str(exc)
        if temporary_path is not None:
            try:
                temporary_path.unlink(missing_ok=True)
            except OSError as cleanup_error:
                error_message = f"{error_message}; temporary export cleanup failed: {cleanup_error}"
        conn.execute(
            "UPDATE expense_tracker_sync_queue SET last_error = ? WHERE society_id = ?",
            (error_message, society_id),
        )
        conn.commit()
        return tracker_sync_status(conn, society_id) | {"synced_count": 0}

    conn.execute(
        "DELETE FROM expense_tracker_sync_queue WHERE society_id = ?",
        (society_id,),
    )
    conn.commit()
    return tracker_sync_status(conn, society_id) | {"synced_count": 1}
