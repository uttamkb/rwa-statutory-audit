"""Atomic SQLite snapshot, incremental SHA-256 Drive backup, and DB restore."""

from __future__ import annotations

import hashlib
import os
from pathlib import Path
import re
import shutil
import sqlite3
import tempfile
from typing import Any

from rwa_audit.sync.drive_client import DriveTransport

_SAFE_SEGMENT_RE = re.compile(r"[^A-Za-z0-9._-]+")
_SKIP_NAMES = {".DS_Store", "Thumbs.db", ".git", "node_modules", "__pycache__"}
_ALLOWED_SOURCE_EXTS = {".pdf", ".xlsx", ".xls", ".csv", ".jpg", ".jpeg", ".png", ".webp", ".md"}


def _safe_folder_label(society_name: str, financial_year: str) -> str:
    raw = f"{society_name}_{financial_year}".strip()
    cleaned = _SAFE_SEGMENT_RE.sub("_", raw).strip("_")
    return cleaned or "RWA_Audit_Backup"


def _file_sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def create_atomic_db_snapshot(conn: sqlite3.Connection, dest_path: Path) -> Path:
    """Create a standalone snapshot without legacy plaintext PDF passwords."""
    dest_path = Path(dest_path)
    dest_path.parent.mkdir(parents=True, exist_ok=True)
    if dest_path.exists():
        dest_path.unlink()
    dest_conn = sqlite3.connect(str(dest_path))
    try:
        conn.backup(dest_conn)
        dest_conn.commit()
        dest_conn.execute("PRAGMA journal_mode=DELETE")
        dest_conn.execute("PRAGMA secure_delete=ON")
        dest_conn.execute("DELETE FROM pdf_passwords")
        dest_conn.commit()
        dest_conn.execute("VACUUM")
        if dest_conn.execute("PRAGMA integrity_check").fetchone()[0] != "ok":
            raise ValueError("Database backup failed integrity check")
    finally:
        dest_conn.close()
    return dest_path


def _collect_workspace_files(ws_dir: Path, include_source_files: bool) -> list[tuple[str, Path]]:
    """Return list of (relative_drive_path, local_path) to back up."""
    files: list[tuple[str, Path]] = []

    def _walk(sub: Path, drive_prefix: str) -> None:
        if not sub.is_dir():
            return
        for p in sorted(sub.rglob("*")):
            if not p.is_file():
                continue
            if p.name in _SKIP_NAMES or p.name.startswith("~$") or p.name.startswith("."):
                continue
            if any(part in _SKIP_NAMES for part in p.parts):
                continue
            if p.suffix.lower() not in _ALLOWED_SOURCE_EXTS:
                continue
            rel = p.relative_to(sub).as_posix()
            files.append((f"{drive_prefix}/{rel}", p))

    _walk(ws_dir / "audit_output", "audit_output")

    if include_source_files:
        for folder_name in ("statements", "register", "All Bills"):
            _walk(ws_dir / folder_name, f"source_files/{folder_name}")
        # Also include top-level bank PDFs / trackers sitting directly in ws_dir
        for p in sorted(ws_dir.iterdir()):
            if (
                p.is_file()
                and not p.name.startswith("~$")
                and not p.name.startswith(".")
                and p.suffix.lower() in {".pdf", ".xlsx", ".csv"}
            ):
                files.append((f"source_files/{p.name}", p))

    return files


def sync_workspace_to_drive(
    conn: sqlite3.Connection,
    society_id: int,
    folder_id: str,
    transport: DriveTransport,
    include_source_files: bool = True,
) -> dict[str, Any]:
    """Incrementally sync atomic SQLite snapshot + workspace outputs/files to Google Drive."""
    soc = conn.execute("SELECT * FROM societies WHERE id = ?", (society_id,)).fetchone()
    if not soc:
        raise ValueError("Society workspace not found")

    ws_dir = Path(soc["workspace_dir"])
    folder_meta = transport.verify_folder_access(folder_id)
    soc_folder_name = _safe_folder_label(soc["name"], soc["financial_year"])
    soc_root_id = transport.ensure_subfolder(folder_id, soc_folder_name)

    folder_cache: dict[str, str] = {"": soc_root_id}

    def _ensure_path(rel_dir: str) -> str:
        if rel_dir in folder_cache:
            return folder_cache[rel_dir]
        parts = [p for p in rel_dir.split("/") if p]
        cur_id = soc_root_id
        acc = ""
        for part in parts:
            acc = f"{acc}/{part}" if acc else part
            if acc not in folder_cache:
                folder_cache[acc] = transport.ensure_subfolder(cur_id, part)
            cur_id = folder_cache[acc]
        return cur_id

    existing_manifest = {
        r["relative_path"]: dict(r)
        for r in conn.execute(
            "SELECT * FROM sync_manifest WHERE society_id = ?",
            (society_id,),
        )
    }

    uploaded_count = 0
    skipped_count = 0
    bytes_uploaded = 0

    def _sync_one(rel_path: str, local_file: Path, mime_type: str = "application/octet-stream") -> None:
        nonlocal uploaded_count, skipped_count, bytes_uploaded
        digest = _file_sha256(local_file)
        size = local_file.stat().st_size
        prev = existing_manifest.get(rel_path)
        if prev and prev["sha256"] == digest and prev["drive_folder_id"] == folder_id:
            skipped_count += 1
            return

        rel_dir = str(Path(rel_path).parent.as_posix())
        if rel_dir == ".":
            rel_dir = ""
        parent_id = _ensure_path(rel_dir)
        existing_file_id = prev["drive_file_id"] if (prev and prev["drive_folder_id"] == folder_id) else None
        drive_file_id = transport.upload_or_update_file(
            parent_id=parent_id,
            name=Path(rel_path).name,
            local_path=local_file,
            mime_type=mime_type,
            existing_file_id=existing_file_id,
        )
        conn.execute(
            """
            INSERT INTO sync_manifest (
                society_id, relative_path, sha256, drive_file_id, drive_folder_id, size_bytes, synced_at
            ) VALUES (?, ?, ?, ?, ?, ?, datetime('now'))
            ON CONFLICT(society_id, relative_path) DO UPDATE SET
                sha256 = excluded.sha256,
                drive_file_id = excluded.drive_file_id,
                drive_folder_id = excluded.drive_folder_id,
                size_bytes = excluded.size_bytes,
                synced_at = datetime('now')
            """,
            (society_id, rel_path, digest, drive_file_id, folder_id, size),
        )
        uploaded_count += 1
        bytes_uploaded += size

    # 1. Sync workspace files first (so sync_manifest reflects them before DB snapshot)
    for rel_path, local_file in _collect_workspace_files(ws_dir, include_source_files=include_source_files):
        _sync_one(rel_path, local_file)
    conn.commit()

    # 2. Take atomic SQLite snapshot via conn.backup() and upload to database/rwa_audit_latest.db
    with tempfile.TemporaryDirectory(prefix="rwa_snap_") as tmpdir:
        snap_path = create_atomic_db_snapshot(conn, Path(tmpdir) / "rwa_audit_latest.db")
        _sync_one("database/rwa_audit_latest.db", snap_path, mime_type="application/x-sqlite3")

    conn.execute(
        """
        INSERT INTO sync_log (society_id, drive_folder_id, files_uploaded, status)
        VALUES (?, ?, ?, 'SUCCESS')
        """,
        (society_id, folder_id, uploaded_count),
    )
    conn.commit()

    return {
        "status": "SUCCESS",
        "drive_folder_id": folder_id,
        "drive_folder_name": folder_meta.get("name", ""),
        "society_subfolder": soc_folder_name,
        "files_uploaded": uploaded_count,
        "files_skipped": skipped_count,
        "bytes_uploaded": bytes_uploaded,
    }


def download_and_verify_db_from_drive(
    folder_id: str,
    transport: DriveTransport,
    staging_path: Path,
    society_name: str,
    financial_year: str,
) -> tuple[Path, str]:
    """Download latest SQLite backup from Drive to staging_path and verify PRAGMA integrity_check."""
    transport.verify_folder_access(folder_id)
    soc_folder_name = _safe_folder_label(society_name, financial_year)
    soc_root_id = transport.ensure_subfolder(folder_id, soc_folder_name)
    db_folder_id = transport.ensure_subfolder(soc_root_id, "database")
    file_id = transport.find_file(db_folder_id, "rwa_audit_latest.db")
    if not file_id:
        raise FileNotFoundError(
            f"No database backup (rwa_audit_latest.db) found in Drive folder '{soc_folder_name}/database/'."
        )

    staging_path = Path(staging_path)
    staging_path.parent.mkdir(parents=True, exist_ok=True)
    transport.download_file(file_id, staging_path)

    # Verify SQLite integrity before touching live DB
    try:
        chk = sqlite3.connect(str(staging_path))
        try:
            integrity = chk.execute("PRAGMA integrity_check").fetchone()[0]
        finally:
            chk.close()
    except sqlite3.Error as exc:
        staging_path.unlink(missing_ok=True)
        raise ValueError(f"Downloaded backup is not a valid SQLite database: {exc}") from exc

    if integrity != "ok":
        staging_path.unlink(missing_ok=True)
        raise ValueError(f"Downloaded backup failed SQLite integrity check: {integrity}")
    return staging_path, file_id


def restore_db_from_drive(
    folder_id: str,
    transport: DriveTransport,
    dest_db_path: Path,
    society_name: str,
    financial_year: str,
) -> dict[str, Any]:
    """Download latest SQLite backup from Drive, verify integrity, and replace dest_db_path."""
    dest_db_path = Path(dest_db_path)
    tmp_restore = dest_db_path.with_suffix(".restore.tmp")
    verified_path, file_id = download_and_verify_db_from_drive(
        folder_id=folder_id,
        transport=transport,
        staging_path=tmp_restore,
        society_name=society_name,
        financial_year=financial_year,
    )

    backup_path: Path | None = None
    if dest_db_path.exists():
        backup_path = dest_db_path.with_suffix(".pre_restore.bak")
        shutil.copy2(dest_db_path, backup_path)

    os.replace(verified_path, dest_db_path)
    return {
        "status": "RESTORED",
        "integrity_ok": True,
        "restored_to": str(dest_db_path),
        "previous_backup": str(backup_path) if backup_path else "",
        "drive_file_id": file_id,
    }
