from pathlib import Path
from fastapi.testclient import TestClient

from rwa_audit.api.app import create_app
from tests.test_gdrive_sync_engine import FakeDriveTransport


def test_gdrive_api_config_status_sync_and_restore(tmp_path: Path):
    ws = tmp_path / "sanvi_drive_ws"
    (ws / "audit_output" / "consolidated").mkdir(parents=True)
    (ws / "audit_output" / "consolidated" / "Report.md").write_text("# Audit Report", encoding="utf-8")

    fake_transport = FakeDriveTransport(root_folder_id="1q9SkI3x1D-Qmj_wzASiWdk6Ywl8UhbTl")
    app = create_app(
        data_dir=tmp_path / "data",
        drive_transport_factory=lambda _creds: fake_transport,
    )
    client = TestClient(app)

    open_resp = client.post(
        "/workspaces/open",
        json={"workspace_dir": str(ws), "society_name": "Sanvi RWA", "financial_year": "FY 2026-27"},
    )
    assert open_resp.status_code == 200
    soc_id = open_resp.json()["society_id"]

    # 1. Invalid Drive folder URL rejected with 400
    bad_cfg = client.post(
        f"/workspaces/{soc_id}/gdrive/config",
        json={"folder_url": "https://not-google.com/folders/123"},
    )
    assert bad_cfg.status_code == 400

    # 2. Valid Drive folder URL + OAuth client credentials saved safely
    ok_cfg = client.post(
        f"/workspaces/{soc_id}/gdrive/config",
        json={
            "folder_url": "https://drive.google.com/drive/u/0/folders/1q9SkI3x1D-Qmj_wzASiWdk6Ywl8UhbTl?usp=sharing",
            "client_id": "99887766-abcd.apps.googleusercontent.com",
            "client_secret": "GOCSPX-top-secret-client-secret",
        },
    )
    assert ok_cfg.status_code == 200
    status = ok_cfg.json()
    assert status["drive_folder_id"] == "1q9SkI3x1D-Qmj_wzASiWdk6Ywl8UhbTl"
    assert status["society_name"] == "Sanvi RWA"
    assert status["financial_year"] == "FY 2026-27"
    assert status["client_configured"] is True
    assert "GOCSPX-top-secret-client-secret" not in str(status)

    # 3. Sync using injected FakeDriveTransport
    sync_resp = client.post(
        f"/workspaces/{soc_id}/gdrive/sync",
        json={"include_source_files": True},
    )
    assert sync_resp.status_code == 200, sync_resp.text
    sync_body = sync_resp.json()
    assert sync_body["status"] == "SUCCESS"
    assert sync_body["files_uploaded"] == 2  # Report.md + rwa_audit_latest.db

    # 4. Status now includes sync_history
    st_resp = client.get(f"/workspaces/{soc_id}/gdrive/status")
    assert st_resp.status_code == 200
    st_data = st_resp.json()
    assert len(st_data["sync_history"]) == 1
    assert st_data["sync_history"][0]["status"] == "SUCCESS"
    assert "GOCSPX-top-secret-client-secret" not in str(st_data)

    # 5. Restore from Drive succeeds and keeps DB usable
    res_resp = client.post(f"/workspaces/{soc_id}/gdrive/restore")
    assert res_resp.status_code == 200, res_resp.text
    assert res_resp.json()["integrity_ok"] is True

    # Confirm DB still serves queries after restore!
    ws_list = client.get("/workspaces")
    assert ws_list.status_code == 200
    assert len(ws_list.json()["workspaces"]) == 1


def test_drive_session_revoked_returns_401(tmp_path: Path, monkeypatch):
    from rwa_audit.sync.auth import GDriveAuthManager

    def revoked(self):
        raise RuntimeError("invalid_grant")

    monkeypatch.setattr(GDriveAuthManager, "get_credentials", revoked)
    ws = tmp_path / "ws"
    ws.mkdir()
    client = TestClient(create_app(data_dir=tmp_path / "data"))
    soc_id = client.post(
        "/workspaces/open",
        json={"workspace_dir": str(ws), "society_name": "Sanvi", "financial_year": "FY 2026-27"},
    ).json()["society_id"]
    cfg = client.post(
        f"/workspaces/{soc_id}/gdrive/config",
        json={"folder_url": "https://drive.google.com/drive/folders/1q9SkI3x1D-Qmj_wzASiWdk6Ywl8UhbTl"},
    )
    assert cfg.status_code == 200
    r = client.post(f"/workspaces/{soc_id}/gdrive/sync", json={"include_source_files": False})
    assert r.status_code == 401
    assert "expired or revoked" in r.json()["detail"]
