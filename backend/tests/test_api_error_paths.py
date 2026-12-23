from pathlib import Path

from fastapi.testclient import TestClient

from helpers import findings_workspace
from rwa_audit.api.app import create_app

TRACKER_HEADER = (
    "date,Month,Quarter,Category,Subcategory,Description,Amount,Payment Method,Vendor Name,Receipt Number,Approved By\n"
)


def _override(client, soc_id, **over):
    body = {"month_key": "2026-04", "target_type": "BANK_TXN", "target_id": 1, "resolution_type": "VERIFIED_EXCEPTION"}
    body.update(over)
    return client.post(f"/workspaces/{soc_id}/overrides", json=body)


def test_override_unknown_target_is_404(tmp_path: Path):
    client, soc = findings_workspace(tmp_path, ["2026-04-05,April,Q2,Utilities,Power,Bill,1000,Cash,BESCOM,,"])
    r = _override(client, soc, target_id=9999)
    assert r.status_code == 404 and "Override target not found" in r.json()["detail"]


def test_override_month_outside_fiscal_year_is_400(tmp_path: Path):
    client, soc = findings_workspace(tmp_path, ["2026-04-05,April,Q2,Utilities,Power,Bill,1000,Cash,BESCOM,,"])
    assert _override(client, soc, month_key="2026-03").status_code == 400


def test_override_unknown_link_is_404(tmp_path: Path):
    client, soc = findings_workspace(tmp_path, ["2026-04-05,April,Q2,Utilities,Power,Bill,1000,Cash,BESCOM,,"])
    exp_id = client.get(f"/workspaces/{soc}/expenses").json()["expenses"][0]["id"]
    r = _override(client, soc, target_type="EXPENSE_VOUCHER", target_id=exp_id, resolution_type="VOUCHED", linked_id=9999)
    assert r.status_code == 404 and "Override link not found" in r.json()["detail"]


def test_unknown_ids_return_404(tmp_path: Path):
    client, soc = findings_workspace(tmp_path, ["2026-04-05,April,Q2,Utilities,Power,Bill,1000,Cash,BESCOM,,"])
    assert client.delete(f"/workspaces/{soc}/overrides/9999").status_code == 404
    assert client.post(f"/workspaces/{soc}/vouchers/unlink", json={"expense_entry_id": 9999}).status_code == 404
    assert client.patch(f"/workspaces/{soc}/vouchers/9999", json={"vendor": "X"}).status_code == 404
    assert client.get(f"/workspaces/{soc}/vouchers/9999/file").status_code == 404
    assert client.get("/workspaces/9999/months").status_code == 404


def test_reimport_same_tracker_is_idempotent(tmp_path: Path):
    client, soc = findings_workspace(
        tmp_path,
        [
            "2026-04-05,April,Q2,Utilities,Power,Bill,1000,Cash,BESCOM,,",
            "2026-05-05,May,Q2,Utilities,Power,Bill,2000,Cash,BESCOM,,",
        ],
    )
    before = client.get(f"/workspaces/{soc}/expenses").json()["expenses"]
    again = client.post(f"/workspaces/{soc}/import", json={"fy_start_year": 2026})
    assert again.status_code == 200, again.text
    after = client.get(f"/workspaces/{soc}/expenses").json()["expenses"]
    assert again.json()["expense_rows_imported"] == 0
    assert [e["id"] for e in before] == [e["id"] for e in after]
    assert len(after) == 2


def test_override_survives_reimport_and_reconcile(tmp_path: Path):
    ws = tmp_path / "ws"
    ws.mkdir()
    (ws / "HDFC_Operating.csv").write_text(
        "HDFC BANK\nAccount No: 50100112233445\n"
        "Date,Narration,Chq./Ref.No.,Value Dt,Withdrawal Amt.,Deposit Amt.,Closing Balance\n"
        "05/04/2026,NEFT-MYSTERY PAYEE,R1,05/04/2026,15000.00,0.00,485000.00\n",
        encoding="utf-8",
    )
    (ws / "Expense_tracker_2026.csv").write_text(
        TRACKER_HEADER + "2026-04-20,April,Q1,Utilities,Power,Other bill,700,Cash,Shop,,\n", encoding="utf-8"
    )
    client = TestClient(create_app(data_dir=tmp_path / "data"))
    soc = client.post(
        "/workspaces/open",
        json={"workspace_dir": str(ws), "society_name": "S", "financial_year": "FY 2026-27"},
    ).json()["society_id"]
    assert client.post(f"/workspaces/{soc}/import", json={"fy_start_year": 2026}).status_code == 200
    assert client.post(f"/workspaces/{soc}/months/2026-04/reconcile").status_code == 200

    debits = client.get(f"/workspaces/{soc}/months/2026-04").json()["unrecorded_debits"]
    assert len(debits) == 1
    assert _override(client, soc, target_id=debits[0]["id"]).status_code == 200

    assert client.post(f"/workspaces/{soc}/import", json={"fy_start_year": 2026}).status_code == 200
    assert client.post(f"/workspaces/{soc}/months/2026-04/reconcile").status_code == 200

    detail = client.get(f"/workspaces/{soc}/months/2026-04").json()
    assert detail["unrecorded_debits"] == []
    overridden = [m for m in detail["matched"] if m["override_id"]]
    assert len(overridden) == 1


def test_delete_override_reverts_and_reports_month(tmp_path: Path):
    ws = tmp_path / "ws"
    ws.mkdir()
    (ws / "HDFC_Operating.csv").write_text(
        "HDFC BANK\nAccount No: 50100112233445\n"
        "Date,Narration,Chq./Ref.No.,Value Dt,Withdrawal Amt.,Deposit Amt.,Closing Balance\n"
        "05/04/2026,NEFT-MYSTERY PAYEE,R1,05/04/2026,15000.00,0.00,485000.00\n",
        encoding="utf-8",
    )
    client = TestClient(create_app(data_dir=tmp_path / "data"))
    soc = client.post(
        "/workspaces/open",
        json={"workspace_dir": str(ws), "society_name": "S", "financial_year": "FY 2026-27"},
    ).json()["society_id"]
    assert client.post(f"/workspaces/{soc}/import", json={"fy_start_year": 2026}).status_code == 200
    client.post(f"/workspaces/{soc}/months/2026-04/reconcile")
    debit = client.get(f"/workspaces/{soc}/months/2026-04").json()["unrecorded_debits"][0]
    assert _override(client, soc, target_id=debit["id"]).status_code == 200
    ov = [m for m in client.get(f"/workspaces/{soc}/months/2026-04").json()["matched"] if m["override_id"]][0]["override_id"]

    r = client.delete(f"/workspaces/{soc}/overrides/{ov}")
    assert r.status_code == 200 and r.json() == {"status": "reverted", "month_key": "2026-04"}
    assert len(client.get(f"/workspaces/{soc}/months/2026-04").json()["unrecorded_debits"]) == 1


def test_gdrive_connect_reports_missing_config_and_failed_signin(tmp_path: Path, monkeypatch):
    from rwa_audit.sync.auth import GDriveAuthManager

    ws = tmp_path / "ws"
    ws.mkdir()
    client = TestClient(create_app(data_dir=tmp_path / "data"))
    soc = client.post(
        "/workspaces/open",
        json={"workspace_dir": str(ws), "society_name": "S", "financial_year": "FY 2026-27"},
    ).json()["society_id"]
    r = client.post(f"/workspaces/{soc}/gdrive/connect")
    assert r.status_code == 400 and "not configured" in r.json()["detail"]

    def boom(self, open_browser=True):
        raise RuntimeError("popup closed")

    monkeypatch.setattr(GDriveAuthManager, "start_oauth_flow", boom)
    r = client.post(f"/workspaces/{soc}/gdrive/connect")
    assert r.status_code == 500 and "Google sign-in failed" in r.json()["detail"]

    assert client.post(f"/workspaces/{soc}/gdrive/disconnect").status_code == 200
    assert client.get(f"/workspaces/{soc}/gdrive/status").json()["connected"] is False
    assert client.post("/workspaces/9999/gdrive/disconnect").status_code == 404
