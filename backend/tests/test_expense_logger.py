from pathlib import Path
import openpyxl
import pytest

from rwa_audit.db import init_db
from rwa_audit.expenses.logger import (
    delete_logged_expense,
    export_expense_register_xlsx,
    log_expense,
    update_logged_expense,
)
from rwa_audit.parsers.expense_tracker import import_expense_tracker


@pytest.mark.parametrize("amount", ["1e9", "999999999999999999", "9" * 40, "NaN", "Infinity"])
def test_entered_amounts_must_be_plain_and_plausible(tmp_path: Path, amount: str):
    db = init_db(tmp_path / "amounts.db")
    soc_id = db.execute(
        "INSERT INTO societies (name, financial_year, workspace_dir) VALUES (?, ?, ?)",
        ("Test", "FY 2026-27", str(tmp_path)),
    ).lastrowid
    with pytest.raises(ValueError, match="valid amount"):
        log_expense(db, soc_id, {"txn_date": "2026-12-20", "amount_inr": amount})
    saved = log_expense(db, soc_id, {"txn_date": "2026-12-20", "amount_inr": "₹1,500.50"})["expense"]
    assert saved["amount_paise"] == 150050
    with pytest.raises(ValueError, match="valid amount"):
        update_logged_expense(db, soc_id, saved["id"], {"amount_inr": amount})


def test_advance_stores_agreed_total_without_changing_expense_amount(tmp_path: Path):
    db = init_db(tmp_path / "advance.db")
    soc_id = db.execute(
        "INSERT INTO societies (name, financial_year, workspace_dir) VALUES (?, ?, ?)",
        ("Test", "FY 2026-27", str(tmp_path)),
    ).lastrowid
    result = log_expense(
        db, soc_id,
        {"txn_date": "2026-12-20", "amount_inr": "30000", "vendor_name": "Civil Works",
         "is_advance": True, "agreed_total_inr": "75000"},
    )
    assert result["expense"]["amount_paise"] == 3_000_000
    advance = db.execute(
        "SELECT agreed_total_paise FROM expense_advances WHERE expense_entry_id = ?",
        (result["expense"]["id"],),
    ).fetchone()
    assert advance["agreed_total_paise"] == 7_500_000


@pytest.mark.parametrize("agreed_total", ["", "29999.99", "0"])
def test_advance_rejects_missing_or_insufficient_agreed_total(tmp_path: Path, agreed_total: str):
    db = init_db(tmp_path / "invalid_advance.db")
    soc_id = db.execute(
        "INSERT INTO societies (name, financial_year, workspace_dir) VALUES (?, ?, ?)",
        ("Test", "FY 2026-27", str(tmp_path)),
    ).lastrowid
    with pytest.raises(ValueError):
        log_expense(
            db, soc_id,
            {"txn_date": "2026-12-20", "amount_inr": "30000",
             "is_advance": True, "agreed_total_inr": agreed_total},
        )
    assert db.execute("SELECT COUNT(*) FROM expense_entries").fetchone()[0] == 0


def test_advance_api_preserves_total_and_does_not_assume_other_missing_bills_are_advances(tmp_path: Path):
    from fastapi.testclient import TestClient
    from rwa_audit.api.app import create_app

    ws = tmp_path / "workspace"
    ws.mkdir()
    client = TestClient(create_app(data_dir=tmp_path / "data"))
    society = client.post(
        "/workspaces/open",
        json={"workspace_dir": str(ws), "society_name": "Test", "financial_year": "FY 2026-27"},
    ).json()["society_id"]
    data = {
        "txn_date": "2026-12-20", "category": "Maintenance",
        "amount_inr": "30000", "vendor_name": "Civil Works",
    }
    ordinary = client.post(f"/workspaces/{society}/expenses", data=data)
    advance = client.post(
        f"/workspaces/{society}/expenses",
        data={**data, "is_advance": "true", "agreed_total_inr": "75000"},
    )
    assert ordinary.status_code == 200
    assert advance.status_code == 200
    entries = client.get(f"/workspaces/{society}/expenses").json()["expenses"]
    by_id = {entry["id"]: entry for entry in entries}
    assert by_id[ordinary.json()["expense"]["id"]]["agreed_total_paise"] is None
    assert by_id[advance.json()["expense"]["id"]]["agreed_total_paise"] == 7_500_000
    assert by_id[advance.json()["expense"]["id"]]["amount_paise"] == 3_000_000


def test_editing_advance_cannot_exceed_agreed_total(tmp_path: Path):
    db = init_db(tmp_path / "edit_advance.db")
    soc_id = db.execute(
        "INSERT INTO societies (name, financial_year, workspace_dir) VALUES (?, ?, ?)",
        ("Test", "FY 2026-27", str(tmp_path)),
    ).lastrowid
    result = log_expense(
        db, soc_id,
        {"txn_date": "2026-12-20", "amount_inr": "30000",
         "is_advance": True, "agreed_total_inr": "75000"},
    )
    with pytest.raises(ValueError):
        update_logged_expense(db, soc_id, result["expense"]["id"], {"amount_inr": "75000.01"})
    assert db.execute(
        "SELECT amount_paise FROM expense_entries WHERE id = ?", (result["expense"]["id"],),
    ).fetchone()["amount_paise"] == 3_000_000


def test_advance_total_can_be_corrected_or_removed_on_edit(tmp_path: Path):
    db = init_db(tmp_path / "edit_advance_total.db")
    soc_id = db.execute(
        "INSERT INTO societies (name, financial_year, workspace_dir) VALUES (?, ?, ?)",
        ("Test", "FY 2026-27", str(tmp_path)),
    ).lastrowid
    result = log_expense(
        db, soc_id,
        {"txn_date": "2026-12-20", "amount_inr": "30000",
         "is_advance": True, "agreed_total_inr": "75000"},
    )
    expense_id = result["expense"]["id"]
    update_logged_expense(
        db, soc_id, expense_id, {"is_advance": True, "agreed_total_inr": "80000.50"}
    )
    assert db.execute(
        "SELECT agreed_total_paise FROM expense_advances WHERE expense_entry_id = ?", (expense_id,)
    ).fetchone()[0] == 8_000_050
    with pytest.raises(ValueError):
        update_logged_expense(
            db, soc_id, expense_id, {"is_advance": True, "agreed_total_inr": "29999.99"}
        )
    update_logged_expense(db, soc_id, expense_id, {"is_advance": False})
    assert db.execute(
        "SELECT 1 FROM expense_advances WHERE expense_entry_id = ?", (expense_id,)
    ).fetchone() is None


def test_advance_edit_api_updates_agreed_total(tmp_path: Path):
    from fastapi.testclient import TestClient
    from rwa_audit.api.app import create_app

    workspace = tmp_path / "workspace"
    workspace.mkdir()
    client = TestClient(create_app(data_dir=tmp_path / "data"))
    society_id = client.post(
        "/workspaces/open",
        json={"workspace_dir": str(workspace), "society_name": "Test", "financial_year": "FY 2026-27"},
    ).json()["society_id"]
    created = client.post(
        f"/workspaces/{society_id}/expenses",
        data={"txn_date": "2026-12-20", "category": "Maintenance",
              "vendor_name": "Civil Works", "amount_inr": "30000",
              "is_advance": "true", "agreed_total_inr": "75000"},
    )
    expense_id = created.json()["expense"]["id"]
    response = client.put(
        f"/workspaces/{society_id}/expenses/{expense_id}",
        json={"is_advance": True, "agreed_total_inr": "80000.50"},
    )
    assert response.status_code == 200
    expenses = client.get(f"/workspaces/{society_id}/expenses").json()["expenses"]
    assert next(row for row in expenses if row["id"] == expense_id)["agreed_total_paise"] == 8_000_050


def test_log_expense_with_receipt_collision_and_excel_roundtrip(tmp_path: Path):
    ws = tmp_path / "sanvi_ws"
    ws.mkdir()
    db = init_db(tmp_path / "test.db")
    soc_id = db.execute(
        "INSERT INTO societies (name, financial_year, workspace_dir) VALUES (?, ?, ?)",
        ("Sanvi RWA", "FY 2026-27", str(ws)),
    ).lastrowid
    db.commit()

    # 1. Log first expense with photo.jpg
    r1 = log_expense(
        db,
        soc_id,
        {
            "txn_date": "2026-04-12",
            "category": "Utilities",
            "subcategory": "Generator Fuel (Diesel)",
            "description": "Diesel refill",
            "amount_inr": "36396.50",
            "payment_method": "NEFT",
            "vendor_name": "Surya Power",
            "receipt_no": "INV-101",
            "approved_by": "Treasurer",
        },
        receipt_bytes=b"\xff\xd8\xff\xe0receipt_one",
        receipt_filename="photo.jpg",
    )
    assert r1["expense"]["amount_paise"] == 3639650
    assert r1["expense"]["source"] == "APP_LOGGED"
    assert r1["voucher"] is not None
    assert Path(r1["voucher"]["file_path"]).exists()
    assert Path(r1["voucher"]["file_path"]).parent.name == "April 2026"

    # 2. Log second expense with SAME filename photo.jpg (different bytes) — must NOT overwrite!
    r2 = log_expense(
        db,
        soc_id,
        {
            "txn_date": "2026-04-15",
            "category": "Housekeeping",
            "subcategory": "Cleaning Supplies",
            "description": "Phenyl & mops",
            "amount_inr": 2500,
            "payment_method": "UPI",
            "vendor_name": "Blue Mart",
            "receipt_no": "INV-102",
            "approved_by": "Manager",
        },
        receipt_bytes=b"\xff\xd8\xff\xe0receipt_two",
        receipt_filename="photo.jpg",
    )
    assert r2["voucher"]["file_path"] != r1["voucher"]["file_path"]
    assert Path(r1["voucher"]["file_path"]).read_bytes() == b"\xff\xd8\xff\xe0receipt_one"
    assert Path(r2["voucher"]["file_path"]).read_bytes() == b"\xff\xd8\xff\xe0receipt_two"

    # 3. Edit & Delete
    updated = update_logged_expense(db, soc_id, r2["expense"]["id"], {"approved_by": "President"})
    assert updated["approved_by"] == "President"

    # 4. Export to Excel and verify exact FY sheet columns + 0-duplicate round-trip re-import
    out_xlsx = export_expense_register_xlsx(db, soc_id, tmp_path / "exported_register.xlsx")
    wb = openpyxl.load_workbook(out_xlsx)
    assert "Expense Entry FY 2026-27" in wb.sheetnames
    ws_xl = wb["Expense Entry FY 2026-27"]
    assert ws_xl.max_row == 3  # header + 2 rows
    wb.close()

    # Round-trip re-import into same DB must insert 0 duplicates
    summary = import_expense_tracker(db, soc_id, out_xlsx)
    assert summary.rows_imported == 0

    delete_logged_expense(db, soc_id, r2["expense"]["id"])
    remaining = db.execute("SELECT COUNT(*) FROM expense_entries WHERE society_id = ?", (soc_id,)).fetchone()[0]
    assert remaining == 1
    db.close()


def test_expense_logger_api_endpoints(tmp_path: Path):
    from fastapi.testclient import TestClient
    from rwa_audit.api.app import create_app

    ws = tmp_path / "sanvi_api_ws"
    ws.mkdir()
    app = create_app(data_dir=tmp_path / "data")
    client = TestClient(app)

    open_resp = client.post(
        "/workspaces/open",
        json={"workspace_dir": str(ws), "society_name": "Sanvi RWA", "financial_year": "FY 2026-27"},
    )
    assert open_resp.status_code == 200
    soc_id = open_resp.json()["society_id"]

    # Create expense with multipart receipt upload
    create_resp = client.post(
        f"/workspaces/{soc_id}/expenses",
        data={
            "txn_date": "2026-05-08",
            "category": "Utilities",
            "subcategory": "Electricity (BESCOM)",
            "description": "Common area power bill",
            "amount_inr": "14250.75",
            "payment_method": "NEFT",
            "vendor_name": "BESCOM",
            "receipt_no": "BILL-501",
            "approved_by": "Treasurer",
        },
        files={"receipt": ("bescom_may.jpg", b"\xff\xd8\xff\xe0bescom_receipt", "image/jpeg")},
    )
    assert create_resp.status_code == 200, create_resp.text
    created = create_resp.json()
    exp_id = created["expense"]["id"]
    assert created["expense"]["amount_paise"] == 1425075
    assert created["voucher"]["file_name"] == "bescom_may.jpg"

    # List expenses + categories
    list_resp = client.get(f"/workspaces/{soc_id}/expenses", params={"month_key": "2026-05", "source": "APP_LOGGED"})
    assert list_resp.status_code == 200
    body = list_resp.json()
    assert len(body["expenses"]) == 1
    assert "Utilities" in body["categories"]
    assert body["expenses"][0]["voucher_code"] == created["voucher"]["voucher_code"]

    # Update expense
    upd_resp = client.put(
        f"/workspaces/{soc_id}/expenses/{exp_id}",
        json={
            "approved_by": "Secretary",
            "amount_inr": "14300.00",
            "txn_date": "2026-06-08",
        },
    )
    assert upd_resp.status_code == 200
    assert upd_resp.json()["expense"]["approved_by"] == "Secretary"
    assert upd_resp.json()["expense"]["amount_paise"] == 1430000
    assert upd_resp.json()["expense"]["month_key"] == "2026-06"

    receipt_resp = client.post(
        f"/workspaces/{soc_id}/expenses/{exp_id}/receipt",
        files={"receipt": ("replacement.pdf", b"%PDF-1.4 replacement receipt", "application/pdf")},
    )
    assert receipt_resp.status_code == 200, receipt_resp.text
    replacement = receipt_resp.json()
    assert replacement["voucher"]["file_name"] == "replacement.pdf"
    assert Path(replacement["voucher"]["file_path"]).parent.name == "June 2026"
    assert Path(replacement["voucher"]["file_path"]).is_file()
    assert Path(created["voucher"]["file_path"]).parent.name == "May 2026"
    assert Path(created["voucher"]["file_path"]).is_file()
    assert replacement["expense"]["receipt_no"] == "BILL-501"

    listed_after_receipt = client.get(
        f"/workspaces/{soc_id}/expenses",
        params={"month_key": "2026-06", "source": "APP_LOGGED"},
    ).json()["expenses"][0]
    assert listed_after_receipt["voucher_id"] == replacement["voucher"]["id"]
    assert listed_after_receipt["voucher_file_name"] == "replacement.pdf"
    assert listed_after_receipt["voucher_file_path"] == replacement["voucher"]["file_path"]

    out_of_scope_create = client.post(
        f"/workspaces/{soc_id}/expenses",
        data={
            "txn_date": "2026-03-31",
            "category": "Utilities",
            "amount_inr": "100",
            "payment_method": "NEFT",
        },
    )
    assert out_of_scope_create.status_code == 400
    out_of_scope_update = client.put(
        f"/workspaces/{soc_id}/expenses/{exp_id}",
        json={"txn_date": "2027-04-01"},
    )
    assert out_of_scope_update.status_code == 400

    # Export Excel register & download it
    exp_resp = client.post(f"/workspaces/{soc_id}/expenses/export-xlsx")
    assert exp_resp.status_code == 200
    exp_data = exp_resp.json()
    assert exp_data["filename"].endswith(".xlsx")
    assert Path(exp_data["excel_path"]).is_file()

    dl_resp = client.get(f"/workspaces/{soc_id}/exports/{exp_data['filename']}")
    assert dl_resp.status_code == 200
    assert len(dl_resp.content) > 500

    # Delete expense
    del_resp = client.delete(f"/workspaces/{soc_id}/expenses/{exp_id}")
    assert del_resp.status_code == 200
    assert del_resp.json()["status"] == "deleted"

    after_list = client.get(f"/workspaces/{soc_id}/expenses").json()
    assert len(after_list["expenses"]) == 0


def test_review_fixes_edit_roundtrip_and_receipt_extension_allowlist(tmp_path: Path):
    ws = tmp_path / "sanvi_review_ws"
    ws.mkdir()
    db = init_db(tmp_path / "review.db")
    soc_id = db.execute(
        "INSERT INTO societies (name, financial_year, workspace_dir) VALUES (?, ?, ?)",
        ("Sanvi RWA", "FY 2026-27", str(ws)),
    ).lastrowid
    db.commit()

    # 1. Unsupported receipt extension (.svg) is rejected
    import pytest
    with pytest.raises(ValueError, match="Unsupported receipt file type"):
        log_expense(
            db,
            soc_id,
            {"txn_date": "2026-06-10", "category": "Utilities", "amount_inr": "1000"},
            receipt_bytes=b"<svg/>",
            receipt_filename="evil.svg",
        )

    # 2. Log + edit amount_inr -> export -> re-import produces 0 duplicates
    r1 = log_expense(
        db,
        soc_id,
        {
            "txn_date": "2026-06-10",
            "category": "Utilities",
            "description": "Power bill",
            "amount_inr": "1000.00",
            "payment_method": "NEFT",
            "vendor_name": "BESCOM",
        },
        receipt_bytes=b"\xff\xd8\xff\xe0img",
        receipt_filename="bill.jpg",
    )
    updated = update_logged_expense(db, soc_id, r1["expense"]["id"], {"amount_inr": "1250.00"})
    assert updated["amount_paise"] == 125000
    assert updated["content_key"] != r1["expense"]["content_key"]

    out_xlsx = export_expense_register_xlsx(db, soc_id, tmp_path / "edited.xlsx")
    summary = import_expense_tracker(db, soc_id, out_xlsx)
    assert summary.rows_imported == 0

    # 3. Negative/zero amount rejected on edit
    with pytest.raises(ValueError, match="greater than 0"):
        update_logged_expense(db, soc_id, r1["expense"]["id"], {"amount_inr": "0"})
    db.close()


def test_expense_api_returns_approval_threshold_and_auto_reconciles_on_mutations(tmp_path: Path):
    from fastapi.testclient import TestClient
    from rwa_audit.api.app import create_app

    ws = tmp_path / "sanvi_autorec_ws"
    ws.mkdir()
    app = create_app(data_dir=tmp_path / "appdata")
    client = TestClient(app)

    open_resp = client.post(
        "/workspaces/open",
        json={
            "workspace_dir": str(ws),
            "society_name": "AutoReconcile RWA",
            "financial_year": "FY 2026-27",
            "approval_threshold_inr": 25000,
        },
    )
    assert open_resp.status_code == 200
    soc_id = open_resp.json()["society_id"]

    # 1. GET /expenses returns approval_threshold_paise
    list_resp = client.get(f"/workspaces/{soc_id}/expenses")
    assert list_resp.status_code == 200
    assert list_resp.json()["approval_threshold_paise"] == 2500000

    # 2. POST /expenses >= 25000 without approved_by automatically runs controls for that month
    post_resp = client.post(
        f"/workspaces/{soc_id}/expenses",
        data={
            "txn_date": "2026-07-05",
            "category": "Utilities",
            "amount_inr": "30000",
            "payment_method": "NEFT",
            "vendor_name": "Surya Power",
            "approved_by": "",
        },
    )
    assert post_resp.status_code == 200
    exp_id = post_resp.json()["expense"]["id"]

    detail_before = client.get(f"/workspaces/{soc_id}/months/2026-07").json()
    assert any(f["area"] == "Approval Control" for f in detail_before["findings"])

    # 3. PUT /expenses/{id} adding approved_by automatically clears the Approval Control finding
    put_resp = client.put(
        f"/workspaces/{soc_id}/expenses/{exp_id}",
        json={"approved_by": "Treasurer"},
    )
    assert put_resp.status_code == 200
    detail_after_edit = client.get(f"/workspaces/{soc_id}/months/2026-07").json()
    assert not any(f["area"] == "Approval Control" for f in detail_after_edit["findings"])

    # 4. DELETE /expenses/{id} cleanly re-runs controls
    del_resp = client.delete(f"/workspaces/{soc_id}/expenses/{exp_id}")
    assert del_resp.status_code == 200


def test_excel_reimport_never_overwrites_app_logged_row(tmp_path: Path):
    ws_dir = tmp_path / "ws"
    ws_dir.mkdir()
    db = init_db(tmp_path / "reimport_guard.db")
    soc_id = db.execute(
        "INSERT INTO societies (name, financial_year, workspace_dir) VALUES (?, ?, ?)",
        ("Sanvi RWA", "FY 2026-27", str(ws_dir)),
    ).lastrowid
    db.commit()

    created = log_expense(
        db,
        soc_id,
        {
            "txn_date": "2027-01-10",
            "category": "Utilities",
            "subcategory": "Power",
            "description": "January power bill",
            "amount_inr": "12500.00",
            "payment_method": "NEFT",
            "vendor_name": "BESCOM",
            "receipt_no": "INV-101",
            "approved_by": "Secretary",
        },
    )
    exp_id = created["expense"]["id"]

    # Re-import a CSV containing a row with the exact same content_key fields
    # (txn_date, amount_paise, payment_method, vendor_name, description, is_non_expense_transfer)
    # but different mutable fields (category, approved_by, receipt_no).
    csv_path = ws_dir / "Expense_tracker_2026.csv"
    csv_path.write_text(
        "Date,Category,Subcategory,Description,Amount,Payment Method,Vendor Name,Receipt No,Approved By\n"
        "2027-01-10,Other,Misc,January power bill,12500.00,NEFT,BESCOM,OLD-999,\n",
        encoding="utf-8",
    )

    import_expense_tracker(db, soc_id, csv_path)

    row = dict(db.execute("SELECT * FROM expense_entries WHERE id = ?", (exp_id,)).fetchone())
    assert row["source"] == "APP_LOGGED"
    assert row["category"] == "Utilities"
    assert row["approved_by"] == "Secretary"
    assert row["receipt_no"] == "INV-101"


def test_export_sheet_title_uses_society_fy_and_respects_31_char_limit(tmp_path: Path):
    from rwa_audit.expenses.logger import _fy_sheet_title

    ws_dir = tmp_path / "fy_sheet_ws"
    ws_dir.mkdir()
    db = init_db(tmp_path / "fy_sheet.db")
    soc_id = db.execute(
        "INSERT INTO societies (name, financial_year, workspace_dir) VALUES (?, ?, ?)",
        ("Sanvi RWA", "FY 2026-27", str(ws_dir)),
    ).lastrowid
    db.commit()

    created = log_expense(
        db,
        soc_id,
        {
            "txn_date": "2027-01-15",
            "category": "Utilities",
            "description": "Power bill",
            "amount_inr": "5000",
            "payment_method": "NEFT",
            "vendor_name": "BESCOM",
        },
    )
    assert created["expense"]["source_sheet"] == "Expense Entry FY 2026-27"

    out_path = tmp_path / "out.xlsx"
    export_expense_register_xlsx(db, soc_id, out_path)
    wb = openpyxl.load_workbook(out_path)
    assert wb.active.title == "Expense Entry FY 2026-27"

    long_title = _fy_sheet_title("FY 2026-2027 Extra Long Audit Label")
    assert len(long_title) <= 31
    assert long_title.startswith("Expense Entry ")



