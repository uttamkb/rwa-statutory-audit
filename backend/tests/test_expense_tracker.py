from datetime import date
from pathlib import Path
import openpyxl

from rwa_audit.db import init_db
from rwa_audit.parsers.expense_tracker import (
    ExpenseTrackerImporter,
    import_expense_tracker,
)


def _make_tracker_xlsx(path: Path, rows: list[list], non_expense_rows: list[list] | None = None):
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Expense Entry 2026"
    ws.append([
        "date", "Month", "Quarter", "Category", "Subcategory",
        "Description", "Amount", "Payment Method", "Vendor Name",
        "Receipt Number", "Approved By",
    ])
    for r in rows:
        ws.append(r)
    if non_expense_rows:
        ws2 = wb.create_sheet("Non-Expense Transfers")
        ws2.append(["Non-Expense Transfers (excluded from spend totals)"])
        ws2.append(["Note"])
        ws2.append([
            "Date", "Moved from", "Type", "Amount (₹)",
            "Payment Method", "Vendor / Bank", "Original Category", "Original Description",
        ])
        for r in non_expense_rows:
            ws2.append(r)
    wb.save(path)


def test_import_expense_tracker_xlsx_and_shift_safe_reimport(tmp_path: Path):
    db = init_db(tmp_path / "test.db")
    soc_id = db.execute(
        "INSERT INTO societies (name, financial_year, workspace_dir) VALUES (?, ?, ?)",
        ("Sanvi", "FY 2026-27", str(tmp_path)),
    ).lastrowid

    xlsx = tmp_path / "Expense_tracker_2026.xlsx"
    base_rows = [
        [date(2026, 4, 2), "April", "Q2", "Security", "CCTV", "CCTV advance", 10000, "IMPS", "CCTV VENDOR", "", ""],
        [date(2026, 4, 10), "April", "Q2", "Utilities", "Electricity", "Bescom bill", 94559.50, "NEFT", "BESCOM", "R-101", "Treasurer"],
    ]
    non_exp = [
        [date(2026, 4, 15), "2026 row 10", "Credit-card bill payment", 35000, "NEFT", "ICICI Bank", "Transfer", "Credit card bill"],
    ]
    _make_tracker_xlsx(xlsx, base_rows, non_exp)

    importer = ExpenseTrackerImporter()
    assert importer.can_import(xlsx)
    summary = import_expense_tracker(db, soc_id, xlsx)
    assert summary.rows_imported == 2
    assert summary.non_expense_rows == 1

    orig_bescom = db.execute(
        "SELECT id, amount_paise, source_row_no FROM expense_entries WHERE vendor_name = 'BESCOM'"
    ).fetchone()
    assert orig_bescom["amount_paise"] == 9455950
    assert orig_bescom["source_row_no"] == 3

    # Insert a new row at the top so BESCOM shifts from row 3 -> row 4
    shifted_rows = [
        [date(2026, 4, 1), "April", "Q2", "Housekeeping", "Cleaning", "Supplies", 1200, "UPI", "Blue Mart", "", ""],
        *base_rows,
    ]
    _make_tracker_xlsx(xlsx, shifted_rows, non_exp)
    summary2 = import_expense_tracker(db, soc_id, xlsx)
    assert summary2.rows_imported == 1  # only the 1 new row inserted
    total_exp = db.execute("SELECT COUNT(*) FROM expense_entries WHERE is_non_expense_transfer = 0").fetchone()[0]
    assert total_exp == 3

    shifted_bescom = db.execute(
        "SELECT id, source_row_no FROM expense_entries WHERE vendor_name = 'BESCOM'"
    ).fetchone()
    assert shifted_bescom["id"] == orig_bescom["id"]  # stable ID preserved!
    assert shifted_bescom["source_row_no"] == 4
    db.close()


def test_import_expense_tracker_csv(tmp_path: Path):
    db = init_db(tmp_path / "test_csv.db")
    soc_id = db.execute(
        "INSERT INTO societies (name, financial_year, workspace_dir) VALUES (?, ?, ?)",
        ("Sanvi", "FY 2026-27", str(tmp_path)),
    ).lastrowid
    csv_file = tmp_path / "Expense Entry 2026.csv"
    csv_file.write_text(
        "date,Month,Quarter,Category,Subcategory,Description,Amount,Payment Method,Vendor Name,Receipt Number,Approved By\n"
        "2026-04-05,April,Q2,Utilities,Diesel,Generator Diesel,36396,NEFT,Surya Power,INV-1,Sec\n",
        encoding="utf-8",
    )
    summary = import_expense_tracker(db, soc_id, csv_file)
    assert summary.rows_imported == 1
    row = db.execute("SELECT txn_date, amount_paise, vendor_name FROM expense_entries").fetchone()
    assert row["txn_date"] == "2026-04-05"
    assert row["amount_paise"] == 3639600
    assert row["vendor_name"] == "Surya Power"
    db.close()
