"""Saved settings, spreadsheet safety, shared bills and source-file workspaces."""

from __future__ import annotations

from pathlib import Path

import openpyxl
from fastapi.testclient import TestClient

from rwa_audit.api.app import create_app


def _client(tmp_path: Path) -> TestClient:
    return TestClient(create_app(data_dir=tmp_path / "appdata"))


def _open(client: TestClient, ws_dir: Path, **fields) -> dict:
    response = client.post(
        "/workspaces/open",
        json={"workspace_dir": str(ws_dir), "financial_year": "FY 2026-27", **fields},
    )
    assert response.status_code == 200, response.text
    return response.json()


def _workspace(tmp_path: Path) -> tuple[TestClient, int]:
    ws_dir = tmp_path / "ws"
    ws_dir.mkdir()
    client = _client(tmp_path)
    return client, _open(client, ws_dir, society_name="Sanvi")["society_id"]


def test_reopening_a_workspace_keeps_settings_that_were_not_sent(tmp_path: Path):
    ws_dir = tmp_path / "ws"
    ws_dir.mkdir()
    client = _client(tmp_path)
    _open(client, ws_dir, society_name="Sanvi", opening_petty_cash_inr=7500, approval_threshold_inr=4000)

    saved = _open(client, ws_dir)["society"]
    assert (saved["name"], saved["opening_petty_cash_paise"], saved["approval_threshold_paise"]) == (
        "Sanvi", 750000, 400000,
    )

    changed = _open(client, ws_dir, society_name="Renamed", opening_petty_cash_inr=0)["society"]
    assert (changed["name"], changed["opening_petty_cash_paise"], changed["approval_threshold_paise"]) == (
        "Renamed", 0, 400000,
    )


def test_reopening_with_another_year_needs_confirmation(tmp_path: Path):
    client, _ = _workspace(tmp_path)
    ws_dir = tmp_path / "ws"
    other = {"workspace_dir": str(ws_dir), "financial_year": "FY 2025-26"}

    refused = client.post("/workspaces/open", json=other)
    assert refused.status_code == 409
    assert refused.json()["detail"]["saved_financial_year"] == "FY 2026-27"
    assert client.get("/workspaces").json()["workspaces"][0]["financial_year"] == "FY 2026-27"
    assert not (ws_dir / "All Bills" / "April 2025").exists()

    assert client.post("/workspaces/open", json={**other, "financial_year": "2026-27"}).status_code == 200
    confirmed = client.post("/workspaces/open", json={**other, "confirm_financial_year_change": True})
    assert confirmed.status_code == 200
    assert confirmed.json()["society"]["financial_year"] == "FY 2025-26"


def test_exported_workbooks_keep_input_text_as_text(tmp_path: Path):
    client, soc_id = _workspace(tmp_path)
    response = client.post(
        f"/workspaces/{soc_id}/expenses",
        data={
            "txn_date": "2026-04-05", "category": "=1+1", "amount_inr": "100",
            "payment_method": "Cash", "vendor_name": "=1+1", "description": "=1+1",
        },
    )
    assert response.status_code == 200, response.text

    paths = [
        client.post(f"/workspaces/{soc_id}/expenses/export-xlsx").json()["excel_path"],
        client.post(f"/workspaces/{soc_id}/export", json={"months": ["2026-04"]}).json()["excel_path"],
        client.post(f"/workspaces/{soc_id}/agm-budget-insights").json()["excel_path"],
    ]
    for path in paths:
        cells = [
            cell
            for sheet in openpyxl.load_workbook(path).worksheets
            for row in sheet.iter_rows()
            for cell in row
            if cell.value == "=1+1"
        ]
        assert cells, f"input text missing from {Path(path).name}"
        assert {cell.data_type for cell in cells} == {"s"}


def _log(client: TestClient, soc_id: int, day: str, amount: str, vendor: str, bill: bytes) -> dict:
    response = client.post(
        f"/workspaces/{soc_id}/expenses",
        data={"txn_date": day, "category": "Utilities", "amount_inr": amount, "vendor_name": vendor},
        files={"receipt": ("bill.jpg", bill, "image/jpeg")},
    )
    assert response.status_code == 200, response.text
    return response.json()


def _shared(client: TestClient, soc_id: int, month: str) -> list[dict]:
    detail = client.get(f"/workspaces/{soc_id}/months/{month}").json()
    return [f for f in detail["findings"] if f["area"] == "Shared Bill"]


def test_one_bill_on_two_payments_is_an_audit_finding_until_resolved(tmp_path: Path):
    client, soc_id = _workspace(tmp_path)
    first = _log(client, soc_id, "2026-04-05", "1500", "A", b"same-bill")
    assert _shared(client, soc_id, "2026-04") == []

    second = _log(client, soc_id, "2026-05-06", "9800", "B", b"same-bill")
    voucher_id = first["voucher"]["id"]
    assert second["voucher"]["id"] == voucher_id
    # Bill total unknown: both months ask for the split to be confirmed.
    assert [f["severity"] for f in _shared(client, soc_id, "2026-04")] == ["Medium"]
    assert [f["severity"] for f in _shared(client, soc_id, "2026-05")] == ["Medium"]

    def set_total(amount: str) -> None:
        assert client.patch(
            f"/workspaces/{soc_id}/vouchers/{voucher_id}", json={"amount_inr": amount}
        ).status_code == 200

    set_total("2000")
    over = _shared(client, soc_id, "2026-04")
    assert [f["severity"] for f in over] == ["High"]
    assert over[0]["impact_paise"] == 150000

    set_total("11300")
    assert _shared(client, soc_id, "2026-04") == []
    assert _shared(client, soc_id, "2026-05") == []


def test_unlinking_a_shared_bill_clears_the_finding_in_both_months(tmp_path: Path):
    client, soc_id = _workspace(tmp_path)
    _log(client, soc_id, "2026-04-05", "1500", "A", b"same-bill")
    second = _log(client, soc_id, "2026-05-06", "9800", "B", b"same-bill")

    assert client.post(
        f"/workspaces/{soc_id}/vouchers/unlink",
        json={"expense_entry_id": second["expense"]["id"]},
    ).status_code == 200

    assert _shared(client, soc_id, "2026-04") == []
    assert _shared(client, soc_id, "2026-05") == []


def test_source_file_folders_open_the_parent_workspace(tmp_path: Path):
    client = _client(tmp_path)
    statements = tmp_path / "society" / "statements"
    statements.mkdir(parents=True)

    opened = _open(client, statements, from_source_files=True)

    assert Path(opened["society"]["workspace_dir"]) == statements.parent.resolve()
    assert not (statements / "All Bills").exists()


def test_a_workspace_already_saved_in_a_source_folder_is_kept(tmp_path: Path):
    client = _client(tmp_path)
    statements = tmp_path / "society" / "statements"
    statements.mkdir(parents=True)
    original = _open(client, statements)["society_id"]

    assert _open(client, statements, from_source_files=True)["society_id"] == original
