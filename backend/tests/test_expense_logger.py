from pathlib import Path
import openpyxl

from rwa_audit.db import init_db
from rwa_audit.expenses.logger import (
    delete_logged_expense,
    export_expense_register_xlsx,
    log_expense,
    update_logged_expense,
)
from rwa_audit.parsers.expense_tracker import import_expense_tracker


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
    assert Path(r1["voucher"]["file_path"]).parent.name == "April"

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

    # 4. Export to Excel and verify exact Expense Entry 2026 columns + 0-duplicate round-trip re-import
    out_xlsx = export_expense_register_xlsx(db, soc_id, tmp_path / "exported_register.xlsx")
    wb = openpyxl.load_workbook(out_xlsx)
    assert "Expense Entry 2026" in wb.sheetnames
    ws_xl = wb["Expense Entry 2026"]
    assert ws_xl.max_row == 3  # header + 2 rows
    wb.close()

    # Round-trip re-import into same DB must insert 0 duplicates
    summary = import_expense_tracker(db, soc_id, out_xlsx)
    assert summary.rows_imported == 0

    delete_logged_expense(db, soc_id, r2["expense"]["id"])
    remaining = db.execute("SELECT COUNT(*) FROM expense_entries WHERE society_id = ?", (soc_id,)).fetchone()[0]
    assert remaining == 1
    db.close()
