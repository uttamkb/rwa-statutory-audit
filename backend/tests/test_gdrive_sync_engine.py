from pathlib import Path
import sqlite3
import pytest

from rwa_audit.db import init_db
from rwa_audit.sync.engine import (
    create_atomic_db_snapshot,
    restore_db_from_drive,
    sync_workspace_to_drive,
)


class FakeDriveTransport:
    """In-memory DriveTransport double for deterministic offline testing."""

    def __init__(self, root_folder_id: str = "ROOT_FOLDER_123456"):
        self.folders: dict[tuple[str, str], str] = {}  # (parent_id, name) -> folder_id
        self.files: dict[str, dict] = {}  # file_id -> {parent_id, name, content, mime}
        self._seq = 0
        self.upload_calls = 0
        self.update_calls = 0
        self.root_folder_id = root_folder_id

    def _next_id(self, prefix: str) -> str:
        self._seq += 1
        return f"{prefix}_{self._seq}"

    def verify_folder_access(self, folder_id: str) -> dict:
        if folder_id != self.root_folder_id:
            raise ValueError(f"Folder not found: {folder_id}")
        return {"id": folder_id, "name": "Sanvi Audit Backups"}

    def ensure_subfolder(self, parent_id: str, name: str) -> str:
        key = (parent_id, name)
        if key not in self.folders:
            self.folders[key] = self._next_id("fld")
        return self.folders[key]

    def find_file(self, parent_id: str, name: str) -> str | None:
        for fid, meta in self.files.items():
            if meta["parent_id"] == parent_id and meta["name"] == name:
                return fid
        return None

    def upload_or_update_file(
        self,
        parent_id: str,
        name: str,
        local_path: Path,
        mime_type: str = "application/octet-stream",
        existing_file_id: str | None = None,
    ) -> str:
        data = local_path.read_bytes()
        target_id = existing_file_id or self.find_file(parent_id, name)
        if target_id and target_id in self.files:
            self.files[target_id]["content"] = data
            self.update_calls += 1
            return target_id
        fid = self._next_id("file")
        self.files[fid] = {
            "parent_id": parent_id,
            "name": name,
            "content": data,
            "mime": mime_type,
        }
        self.upload_calls += 1
        return fid

    def download_file(self, file_id: str, dest_path: Path) -> Path:
        if file_id not in self.files:
            raise FileNotFoundError(f"Drive file not found: {file_id}")
        dest_path.parent.mkdir(parents=True, exist_ok=True)
        dest_path.write_bytes(self.files[file_id]["content"])
        return dest_path


def test_atomic_snapshot_incremental_sync_and_restore(tmp_path: Path):
    ws = tmp_path / "sanvi_ws"
    (ws / "audit_output" / "consolidated").mkdir(parents=True)
    (ws / "statements").mkdir(parents=True)
    (ws / "All Bills" / "April").mkdir(parents=True)

    (ws / "audit_output" / "consolidated" / "Statutory_Audit_Pack_FY26-27.xlsx").write_bytes(b"excel-v1")
    (ws / "statements" / "icici_apr.pdf").write_bytes(b"%PDF-1.4 bank")
    (ws / "All Bills" / "April" / "receipt1.jpg").write_bytes(b"\xff\xd8\xff\xe0img1")

    db_path = tmp_path / "data" / "rwa_audit.db"
    conn = init_db(db_path)
    soc_id = conn.execute(
        "INSERT INTO societies (name, financial_year, workspace_dir) VALUES (?, ?, ?)",
        ("Sanvi RWA", "FY 2026-27", str(ws)),
    ).lastrowid
    conn.commit()

    # 1. Verify atomic snapshot passes PRAGMA integrity_check
    snap = create_atomic_db_snapshot(conn, tmp_path / "snap.db")
    assert snap.is_file()
    check_conn = sqlite3.connect(str(snap))
    assert check_conn.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
    check_conn.close()

    # 2. First sync uploads DB snapshot + 3 workspace files
    transport = FakeDriveTransport(root_folder_id="ROOT_FOLDER_123456")
    res1 = sync_workspace_to_drive(
        conn,
        soc_id,
        "ROOT_FOLDER_123456",
        transport,
        include_source_files=True,
    )
    assert res1["status"] == "SUCCESS"
    assert res1["files_uploaded"] == 4  # DB + excel + pdf + jpg
    assert res1["files_skipped"] == 0

    # 3. Second sync with NO workspace file changes skips all 3 workspace files (only refreshes DB if changed or skips)
    res2 = sync_workspace_to_drive(
        conn,
        soc_id,
        "ROOT_FOLDER_123456",
        transport,
        include_source_files=True,
    )
    assert res2["status"] == "SUCCESS"
    assert res2["files_skipped"] >= 3

    # 4. Modify excel file -> third sync updates ONLY that file (and DB snapshot if changed)
    (ws / "audit_output" / "consolidated" / "Statutory_Audit_Pack_FY26-27.xlsx").write_bytes(b"excel-v2-updated")
    prev_updates = transport.update_calls
    res3 = sync_workspace_to_drive(
        conn,
        soc_id,
        "ROOT_FOLDER_123456",
        transport,
        include_source_files=True,
    )
    assert res3["status"] == "SUCCESS"
    assert transport.update_calls > prev_updates

    # 5. Restore DB from Drive into a fresh path and verify integrity + society row
    restored_path = tmp_path / "restored" / "rwa_audit.db"
    restore_info = restore_db_from_drive(
        folder_id="ROOT_FOLDER_123456",
        transport=transport,
        dest_db_path=restored_path,
        society_name="Sanvi RWA",
        financial_year="FY 2026-27",
    )
    assert restore_info["integrity_ok"] is True
    assert restored_path.is_file()
    rconn = sqlite3.connect(str(restored_path))
    row = rconn.execute("SELECT name FROM societies WHERE id = ?", (soc_id,)).fetchone()
    assert row[0] == "Sanvi RWA"
    rconn.close()
    conn.close()


def test_drive_snapshot_excludes_legacy_passwords_without_changing_live_database(tmp_path: Path):
    ws = tmp_path / "workspace"
    ws.mkdir()
    conn = init_db(tmp_path / "live.db")
    society = conn.execute(
        "INSERT INTO societies (name, financial_year, workspace_dir) VALUES (?, ?, ?)",
        ("Test RWA", "FY 2026-27", str(ws)),
    ).lastrowid
    password = "legacy-fixture-secret"
    conn.execute(
        "INSERT INTO pdf_passwords (society_id, file_name, password) VALUES (?, ?, ?)",
        (society, "protected.pdf", password),
    )
    conn.commit()
    transport = FakeDriveTransport()
    sync_workspace_to_drive(conn, society, transport.root_folder_id, transport, include_source_files=False)
    snapshot = next(item["content"] for item in transport.files.values() if item["name"] == "rwa_audit_latest.db")
    assert password.encode() not in snapshot
    assert conn.execute("SELECT password FROM pdf_passwords").fetchone()[0] == password
    restored = tmp_path / "restore.db"
    restored.write_bytes(snapshot)
    check = sqlite3.connect(restored)
    assert check.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
    assert check.execute("SELECT COUNT(*) FROM pdf_passwords").fetchone()[0] == 0
    check.close()
    conn.close()
