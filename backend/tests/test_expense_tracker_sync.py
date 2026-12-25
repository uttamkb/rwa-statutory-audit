from pathlib import Path

import openpyxl


def _create_tracker(path: Path) -> None:
    workbook = openpyxl.Workbook()
    worksheet = workbook.active
    worksheet.title = "Expense Entry 2026"
    worksheet.append(
        [
            "Date",
            "Quarter",
            "Category",
            "Subcategory",
            "Description",
            "Amount",
            "Payment Method",
            "Vendor Name",
            "Receipt Number",
            "Approved By",
        ]
    )
    worksheet.append(
        [
            "2026-04-03",
            "Q1",
            "Utilities",
            "",
            "Existing bill",
            1250,
            "NEFT",
            "Existing Vendor",
            "INV-001",
            "Treasurer",
        ]
    )
    workbook.save(path)
    workbook.close()


def _open_workspace_with_tracker(tmp_path: Path):
    from fastapi.testclient import TestClient

    from rwa_audit.api.app import create_app

    workspace = tmp_path / "workspace"
    tracker_path = workspace / "register" / "Expense_tracker_2026.xlsx"
    tracker_path.parent.mkdir(parents=True)
    _create_tracker(tracker_path)
    original_tracker_bytes = tracker_path.read_bytes()
    client = TestClient(create_app(data_dir=tmp_path / "appdata"))
    opened = client.post(
        "/workspaces/open",
        json={"workspace_dir": str(workspace), "financial_year": "FY 2026-27"},
    )
    assert opened.status_code == 200
    society_id = opened.json()["society_id"]
    imported = client.post(
        f"/workspaces/{society_id}/import",
        json={"tracker_paths": [str(tracker_path)]},
    )
    assert imported.status_code == 200, imported.text
    return (
        client,
        society_id,
        tracker_path,
        Path(imported.json()["expense_tracker"]["output_path"]),
        original_tracker_bytes,
    )


def test_app_managed_tracker_export_updates_after_database_mutations(tmp_path: Path):
    client, society_id, source_tracker, app_export, original_bytes = (
        _open_workspace_with_tracker(tmp_path)
    )
    assert source_tracker.read_bytes() == original_bytes

    created = client.post(
        f"/workspaces/{society_id}/expenses",
        data={
            "txn_date": "2026-05-08",
            "category": "Utilities",
            "subcategory": "Electricity",
            "description": "Common-area power bill",
            "amount_inr": "14250.75",
            "payment_method": "NEFT",
            "vendor_name": "New Vendor",
            "receipt_no": "BILL-501",
            "approved_by": "Treasurer",
        },
    )
    assert created.status_code == 200, created.text
    expense_id = created.json()["expense"]["id"]
    assert created.json()["tracker_sync"]["pending_count"] == 0
    assert source_tracker.read_bytes() == original_bytes

    workbook = openpyxl.load_workbook(app_export, data_only=True)
    worksheet = workbook["Expense Entry FY 2026-27"]
    assert worksheet.max_row == 3
    assert worksheet["I3"].value == "New Vendor"
    assert worksheet["G3"].value == 14250.75
    workbook.close()

    updated = client.put(
        f"/workspaces/{society_id}/expenses/{expense_id}",
        json={"amount_inr": "15000.25", "vendor_name": "Updated Vendor"},
    )
    assert updated.status_code == 200
    assert updated.json()["tracker_sync"]["pending_count"] == 0
    workbook = openpyxl.load_workbook(app_export, data_only=True)
    worksheet = workbook["Expense Entry FY 2026-27"]
    assert worksheet.max_row == 3
    assert worksheet["I3"].value == "Updated Vendor"
    assert worksheet["G3"].value == 15000.25
    workbook.close()

    deleted = client.delete(f"/workspaces/{society_id}/expenses/{expense_id}")
    assert deleted.status_code == 200
    assert deleted.json()["tracker_sync"]["pending_count"] == 0
    workbook = openpyxl.load_workbook(app_export, data_only=True)
    worksheet = workbook["Expense Entry FY 2026-27"]
    assert worksheet.max_row == 2
    assert worksheet["I2"].value == "Existing Vendor"
    workbook.close()
    assert source_tracker.read_bytes() == original_bytes


def test_database_expense_survives_export_failure_and_retry(tmp_path: Path):
    client, society_id, _, app_export, _ = _open_workspace_with_tracker(tmp_path)
    app_export.mkdir(parents=True)

    created = client.post(
        f"/workspaces/{society_id}/expenses",
        data={
            "txn_date": "2026-05-08",
            "category": "Utilities",
            "amount_inr": "250.00",
            "payment_method": "NEFT",
            "vendor_name": "Retry Vendor",
        },
    )
    assert created.status_code == 200
    assert created.json()["tracker_sync"]["pending_count"] == 1
    assert created.json()["tracker_sync"]["last_error"]
    assert len(client.get(f"/workspaces/{society_id}/expenses").json()["expenses"]) == 2

    app_export.rmdir()
    retried = client.post(f"/workspaces/{society_id}/expenses/sync-tracker")
    assert retried.status_code == 200
    assert retried.json()["pending_count"] == 0
    assert retried.json()["synced_count"] == 1
    assert app_export.is_file()
    workbook = openpyxl.load_workbook(app_export, data_only=True)
    worksheet = workbook["Expense Entry FY 2026-27"]
    assert worksheet.max_row == 3
    assert worksheet["I3"].value == "Retry Vendor"
    workbook.close()
