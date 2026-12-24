from pathlib import Path
import openpyxl

from rwa_audit.db import init_db, content_hash
from rwa_audit.engine.reconciler import reconcile_month
from rwa_audit.engine.stitcher import apply_override, stitch_period
from rwa_audit.exporters.excel_pack import export_excel_audit_pack
from rwa_audit.exporters.report_md import export_markdown_report


def test_cross_month_stitch_overrides_and_8_tab_exporters(tmp_path: Path):
    db = init_db(tmp_path / "stitch.db")
    soc_id = db.execute(
        "INSERT INTO societies (name, financial_year, workspace_dir) VALUES (?, ?, ?)",
        ("Sowparnika Sanvi Ph-1", "FY 2026-27", str(tmp_path)),
    ).lastrowid
    oper_id = db.execute(
        """
        INSERT INTO bank_accounts (
            society_id, account_no, account_name, fund_type,
            opening_balance_paise, closing_balance_paise, balance_verified
        ) VALUES (?, '743001000469', 'SANVI OPERATING', 'OPERATING', 46775745, 44775745, 1)
        """,
        (soc_id,),
    ).lastrowid

    # Bank debit on 30 Apr 2026 (₹20,000), booked in register on 01 May 2026
    b_ck = content_hash(oper_id, "2026-04-30", "S999", 2000000, 0, 44775745)
    db.execute(
        """
        INSERT INTO bank_transactions (
            account_id, content_key, sno, txn_date, txn_id, narration,
            debit_paise, credit_paise, running_balance_paise, month_key
        ) VALUES (?, ?, 1, '2026-04-30', 'S999', 'NEFT/SWACHHA TANK CLEANING', 2000000, 0, 44775745, '2026-04')
        """,
        (oper_id, b_ck),
    )
    e_ck = content_hash(soc_id, "2026-05-01", 2000000, "NEFT", "Swachha", "Tank cleaning", 0)
    e_id = db.execute(
        """
        INSERT INTO expense_entries (
            society_id, content_key, source_row_no, txn_date, month_key,
            category, description, amount_paise, payment_method, vendor_name
        ) VALUES (?, ?, 10, '2026-05-01', '2026-05', 'Utilities', 'Tank cleaning', 2000000, 'NEFT', 'Swachha')
        """,
        (soc_id, e_ck),
    ).lastrowid

    v_id = db.execute(
        """
        INSERT INTO vouchers (
            society_id, voucher_code, month_key, file_path, file_name, file_hash, file_type
        ) VALUES (?, 'VCH-2026-05-001', '2026-05', '/tmp/bill.jpg', 'bill.jpg', 'hash123', 'jpg')
        """,
        (soc_id,),
    ).lastrowid
    db.commit()

    # Apply persistent voucher link override before re-running reconcile
    apply_override(
        db, soc_id, "2026-05", "EXPENSE_VOUCHER", e_id, "VOUCHED", "Linked receipt", linked_id=v_id
    )
    reconcile_month(db, soc_id, "2026-04")
    reconcile_month(db, soc_id, "2026-05")

    # Stitch resolves 30 Apr <-> 01 May timing difference
    stitched = stitch_period(db, soc_id, ["2026-04", "2026-05"])
    assert stitched["cross_month_matches"] == 1
    assert stitched["unrecorded_bank_debits_count"] == 0

    # Export 8-tab Excel Pack & Markdown Report
    xlsx_out = export_excel_audit_pack(db, soc_id, ["2026-04", "2026-05"], tmp_path / "pack.xlsx")
    md_out = export_markdown_report(db, soc_id, ["2026-04", "2026-05"], tmp_path / "report.md")

    wb = openpyxl.load_workbook(xlsx_out)
    assert wb.sheetnames == [
        "Executive Summary & Tie-Out",
        "Bank-to-Book Ledger",
        "Unrecorded Bank Outflows",
        "Unmatched Register Entries",
        "Credit Card & Cut-Off Bridge",
        "Petty Cash Roll-Forward",
        "Voucher Index",
        "Audit Findings & Controls",
        "Receipts & Payments",
        "Income & Expenditure",
        "Sign-off",
    ]
    wb.close()

    md_text = md_out.read_text(encoding="utf-8")
    assert "Sowparnika Sanvi Ph-1" in md_text
    assert "Executive Summary" in md_text
    assert "Action Checklist" in md_text
    db.close()
