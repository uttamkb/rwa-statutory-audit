#!/usr/bin/env python3
"""Opt-in live Google Drive sync & restore integration test against a staging folder.

Safety guard: refuses to run unless RWA_LIVE_GDRIVE_TEST=1 is set.

Required environment variables:
    RWA_LIVE_GDRIVE_TEST=1
    RWA_TEST_DRIVE_FOLDER_URL   Google Drive folder URL or ID dedicated to QA staging
    RWA_TEST_GDRIVE_DATA_DIR    Directory containing an authorized gdrive_token.json &
                                gdrive_client_config.json (from a staging Google account)

Usage:
    RWA_LIVE_GDRIVE_TEST=1 \
    RWA_TEST_DRIVE_FOLDER_URL="https://drive.google.com/drive/folders/..." \
    RWA_TEST_GDRIVE_DATA_DIR="/path/to/staging-appdata" \
    backend/.venv/bin/python scripts/test_gdrive_live.py
"""

from __future__ import annotations

from datetime import datetime, timezone
import os
from pathlib import Path
import sqlite3
import sys
import tempfile

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT / "backend"))

from rwa_audit.db import init_db
from rwa_audit.expenses.logger import log_expense
from rwa_audit.sync.auth import DriveAuthManager
from rwa_audit.sync.drive_client import GoogleDriveTransport
from rwa_audit.sync.engine import restore_db_from_drive, sync_workspace_to_drive
from rwa_audit.sync.url_parser import extract_drive_folder_id


def main() -> int:
    if os.environ.get("RWA_LIVE_GDRIVE_TEST") != "1":
        print("Refusing to run live Google Drive test without RWA_LIVE_GDRIVE_TEST=1.", file=sys.stderr)
        return 2

    folder_url = os.environ.get("RWA_TEST_DRIVE_FOLDER_URL", "").strip()
    data_dir_raw = os.environ.get("RWA_TEST_GDRIVE_DATA_DIR", "").strip()
    if not folder_url or not data_dir_raw:
        print(
            "Set RWA_TEST_DRIVE_FOLDER_URL and RWA_TEST_GDRIVE_DATA_DIR before running.",
            file=sys.stderr,
        )
        return 2

    root_folder_id = extract_drive_folder_id(folder_url)
    auth = DriveAuthManager(Path(data_dir_raw))
    creds = auth.get_credentials()
    if creds is None:
        print("No valid OAuth credentials found in RWA_TEST_GDRIVE_DATA_DIR.", file=sys.stderr)
        return 1

    transport = GoogleDriveTransport(creds)
    folder_meta = transport.verify_folder_access(root_folder_id)
    print(f"Verified staging folder: {folder_meta.get('name')} ({root_folder_id})")

    run_stamp = datetime.now(timezone.utc).strftime("qa-run-%Y%m%d-%H%M%S")
    test_subfolder_id = transport.ensure_subfolder(root_folder_id, run_stamp)
    print(f"Created isolated staging subfolder: {run_stamp} ({test_subfolder_id})")

    try:
        with tempfile.TemporaryDirectory(prefix="rwa-gdrive-live-") as tmp:
            tmp_path = Path(tmp)
            ws_dir = tmp_path / "workspace"
            ws_dir.mkdir()
            db_path = tmp_path / "audit.db"
            conn = init_db(db_path)
            soc_id = conn.execute(
                "INSERT INTO societies (name, financial_year, workspace_dir) VALUES (?, ?, ?)",
                ("Live QA Staging RWA", "FY 2026-27", str(ws_dir)),
            ).lastrowid
            conn.commit()

            log_expense(
                conn,
                soc_id,
                {
                    "txn_date": "2026-04-12",
                    "category": "Utilities",
                    "description": "Live Drive QA expense 1",
                    "amount_inr": "1234.50",
                    "payment_method": "UPI",
                    "vendor_name": "BESCOM",
                    "approved_by": "Treasurer",
                },
                receipt_bytes=b"%PDF-1.4\n%%EOF\n",
                receipt_filename="qa_receipt.pdf",
            )
            society = dict(conn.execute("SELECT * FROM societies WHERE id = ?", (soc_id,)).fetchone())

            # 1. Live sync up to Drive
            sync_res = sync_workspace_to_drive(
                conn, society, test_subfolder_id, transport, include_source_files=False
            )
            print(f"Live sync completed: {sync_res}")
            assert sync_res["uploaded_files"] >= 1
            conn.close()

            # 2. Wipe local DB and restore from Drive
            db_path.unlink()
            restore_res = restore_db_from_drive(
                society, test_subfolder_id, transport, db_path
            )
            print(f"Live restore completed: {restore_res}")

            # 3. Verify restored SQLite DB integrity and row count
            restored = sqlite3.connect(db_path)
            restored.row_factory = sqlite3.Row
            try:
                rows = restored.execute("SELECT vendor_name, amount_paise FROM expense_entries").fetchall()
                assert len(rows) == 1
                assert rows[0]["vendor_name"] == "BESCOM"
                assert rows[0]["amount_paise"] == 123450
            finally:
                restored.close()
            print("Live Google Drive sync + restore verification PASSED.")
    finally:
        # Clean up the temporary staging subfolder on Drive
        try:
            transport._service.files().delete(fileId=test_subfolder_id).execute()
            print(f"Cleaned up staging subfolder: {run_stamp}")
        except Exception as exc:
            print(f"Warning: could not delete staging subfolder {test_subfolder_id}: {exc}", file=sys.stderr)

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
