"""Defects found in desktop QA, kept as regression tests."""

from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient

from helpers import findings_workspace

ROW = "2026-04-05,April,Q1,Utilities,Electricity,Bill,100,Cash,Vendor,,Treasurer"


def test_oversized_amount_is_a_validation_error(tmp_path: Path):
    client, soc_id = findings_workspace(tmp_path, [ROW])
    lenient = TestClient(client.app, raise_server_exceptions=False)
    response = lenient.post(
        f"/workspaces/{soc_id}/expenses",
        data={"txn_date": "2026-04-06", "category": "Utilities", "amount_inr": "999999999999999999"},
    )
    assert response.status_code == 400
    assert "valid amount" in response.json()["detail"]


def test_export_does_not_recreate_a_moved_workspace(tmp_path: Path):
    client, soc_id = findings_workspace(tmp_path, [ROW])
    (tmp_path / "ws").rename(tmp_path / "ws_moved")
    lenient = TestClient(client.app, raise_server_exceptions=False)
    requests = [
        ("export", {"json": {"months": ["2026-04"]}}),
        ("agm-budget-insights", {}),
        ("expenses", {"data": {"txn_date": "2026-04-06", "category": "Utilities", "amount_inr": "1"}}),
        ("expenses/export-xlsx", {}),
        ("import", {"json": {}}),
    ]
    for route, body in requests:
        response = lenient.post(f"/workspaces/{soc_id}/{route}", **body)
        assert response.status_code == 409, route
        assert "workspace folder" in response.json()["detail"]
    assert not (tmp_path / "ws").exists()


def test_unwritable_export_explains_which_file_failed(tmp_path: Path):
    client, soc_id = findings_workspace(tmp_path, [ROW])
    blocker = tmp_path / "ws" / "audit_output" / "consolidated" / "Statutory_Audit_Pack_FY_2026-27.xlsx"
    blocker.mkdir(parents=True, exist_ok=True)
    lenient = TestClient(client.app, raise_server_exceptions=False)
    response = lenient.post(f"/workspaces/{soc_id}/export", json={"months": ["2026-04"]})
    assert response.status_code == 400
    assert "Statutory_Audit_Pack_FY_2026-27.xlsx" in response.json()["detail"]


def test_month_holding_only_a_bill_does_not_extend_the_exported_period(tmp_path: Path):
    client, soc_id = findings_workspace(tmp_path, [ROW])
    bills = tmp_path / "ws" / "All Bills" / "January 2027"
    bills.mkdir(parents=True, exist_ok=True)
    (bills / "orphan.jpg").write_bytes(b"\xff\xd8\xff\xe0orphan")
    client.post(f"/workspaces/{soc_id}/import", json={})
    listed = [m["month_key"] for m in client.get(f"/workspaces/{soc_id}/months").json()["months"]]
    assert "2027-01" in listed
    exported = client.post(f"/workspaces/{soc_id}/export", json={"months": listed}).json()
    assert exported["stitched"]["months"] == ["2026-04"]
