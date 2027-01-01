from pathlib import Path
import openpyxl

from helpers import add_bank_txn, add_expense, seed_society
from rwa_audit.db import init_db, content_hash
from rwa_audit.engine.reconciler import reconcile_month
from rwa_audit.engine.stitcher import apply_override, stitch_period
from rwa_audit.exporters.excel_pack import export_excel_audit_pack
from rwa_audit.exporters.report_md import export_markdown_report


def test_card_exports_share_cycle_evidence_and_deduplicate_across_months(tmp_path: Path):
    from rwa_audit.engine.card_reconciliation import refresh_card_reconciliation, set_card_decision

    db = init_db(tmp_path / "card-export.db")
    soc_id, _, account = seed_society(db, tmp_path)
    statement = db.execute(
        """INSERT INTO card_statements
           (society_id, file_hash, source_path, period_start, period_end,
            opening_paise, purchases_paise, payments_credits_paise, total_due_paise, complete)
           VALUES (?, 'statement', '/statement', '2026-03-17', '2026-04-16',
                   50000, 30000, 55000, 25000, 1)""",
        (soc_id,),
    ).lastrowid
    charge_ids = []
    for number, (day, kind, value) in enumerate([
        ("2026-03-20", "purchase", 10000), ("2026-03-21", "purchase", 10000),
        ("2026-04-01", "purchase", 10000), ("2026-04-02", "refund", 5000),
        ("2026-04-03", "payment", 50000),
    ], 1):
        line = db.execute(
            """INSERT INTO card_statement_lines
               (statement_id, source_key, page, line, txn_date, merchant, amount_paise, kind)
               VALUES (?, ?, 1, ?, ?, 'Synthetic merchant', ?, ?)""",
            (statement, f"line-{number}", number, day, value, kind),
        ).lastrowid
        if kind == "purchase":
            charge_ids.append(line)
    expense = add_expense(db, soc_id, "2026-04-04", 30000, "Various", "Grouped", method="Credit Card")
    payment = add_bank_txn(db, account, "2026-05-01", "CC", "CREDIT CARD BILL", debit_p=25000)
    db.execute("UPDATE bank_transactions SET classification = 'CC_BILL_PAYMENT' WHERE id = ?", (payment,))
    set_card_decision(db, soc_id, "link_expense", expense, charge_ids, "Reviewed grouping")
    refresh_card_reconciliation(db, soc_id)
    db.commit()

    workbook_path = export_excel_audit_pack(db, soc_id, ["2026-04", "2026-05"], tmp_path / "card-pack.xlsx")
    report_path = export_markdown_report(db, soc_id, ["2026-04", "2026-05"], tmp_path / "card-report.md")
    sheet = openpyxl.load_workbook(workbook_path, data_only=True)["Credit Card & Cut-Off Bridge"]
    rows = list(sheet.iter_rows(min_row=2, values_only=True))
    statements = [row for row in rows if row[0] == "Statement"]
    allocations = [row for row in rows if row[0] == "Allocation"]
    assert len(statements) == 1
    assert statements[0][3] == 250
    assert f"#{payment}" in str(statements[0][7])
    assert len(allocations) == 1
    assert allocations[0][3] == 300
    assert "2026-03" in allocations[0][4] and "2026-04" in allocations[0][4]
    assert allocations[0][5] == "proposed"
    report = report_path.read_text(encoding="utf-8")
    assert report.count("Statement #") == 1
    assert "₹250.00" in report and "₹300.00" in report
    assert "2026-03" in report and "2026-04" in report and "proposed" in report
    assert "unlinked" in report
    assert "Variance / Unpaid Payable" not in str(rows)
    ledger = openpyxl.load_workbook(workbook_path, data_only=True)["Bank-to-Book Ledger"]
    card_row = next(row for row in ledger.iter_rows(min_row=2, values_only=True) if row[3] == "CC")
    assert card_row[5] == 250 and card_row[6] == 0

    db.execute("UPDATE card_statements SET total_due_paise = NULL, complete = 0 WHERE id = ?", (statement,))
    refresh_card_reconciliation(db, soc_id)
    workbook_path = export_excel_audit_pack(db, soc_id, ["2026-04"], tmp_path / "incomplete.xlsx")
    report_path = export_markdown_report(db, soc_id, ["2026-04"], tmp_path / "incomplete.md")
    sheet = openpyxl.load_workbook(workbook_path, data_only=True)["Credit Card & Cut-Off Bridge"]
    incomplete = next(row for row in sheet.iter_rows(min_row=2, values_only=True) if row[0] == "Statement")
    assert incomplete[3] == "unknown" and "settlement: unknown" in incomplete[5]
    assert "due: unknown" in report_path.read_text(encoding="utf-8")
    db.close()


def test_exports_distinguish_verified_suggested_and_unlinked_receipts(tmp_path: Path):
    db = init_db(tmp_path / "reviews.db")
    soc, _, account = seed_society(db, tmp_path)
    verified = add_expense(db, soc, "2026-04-05", 10000, "First", "Verified")
    suggested = add_expense(db, soc, "2026-05-05", 20000, "Second", "Suggested")
    unlinked = add_expense(db, soc, "2026-04-06", 30000, "Third", "Unlinked")
    bill = db.execute(
        "INSERT INTO vouchers (society_id, voucher_code, month_key, file_path, file_name, file_hash) "
        "VALUES (?, 'shared', '2026-04', '/bill', 'bill.jpg', 'hash')",
        (soc,),
    ).lastrowid
    for expense, month, amount, voucher in (
        (verified, "2026-04", 10000, bill),
        (suggested, "2026-05", 20000, bill),
        (unlinked, "2026-04", 30000, None),
    ):
        bank = add_bank_txn(db, account, f"{month}-05", f"B-{expense}", "Payment", debit_p=amount)
        db.execute("UPDATE bank_transactions SET classification = 'MATCHED' WHERE id = ?", (bank,))
        db.execute(
            "INSERT INTO reconciliation_matches (society_id, month_key, bank_txn_id, expense_entry_id, voucher_id, match_tier) "
            "VALUES (?, ?, ?, ?, ?, 'TIER1_EXACT')",
            (soc, month, bank, expense, voucher),
        )
        if expense == suggested:
            db.execute(
                "INSERT INTO reconciliation_matches (society_id, month_key, bank_txn_id, expense_entry_id, voucher_id, match_tier) "
                "VALUES (?, ?, ?, ?, ?, 'TIER1_EXACT')",
                (soc, month, bank, expense, voucher),
            )
    db.commit()
    apply_override(db, soc, "2026-04", "EXPENSE_VOUCHER", verified, "VOUCHED", "", linked_id=bill)

    workbook_path = export_excel_audit_pack(db, soc, ["2026-04", "2026-05"], tmp_path / "pack.xlsx")
    report_path = export_markdown_report(db, soc, ["2026-04", "2026-05"], tmp_path / "report.md")
    workbook = openpyxl.load_workbook(workbook_path, data_only=True)
    ledger = list(workbook["Bank-to-Book Ledger"].iter_rows(min_row=2, values_only=True))
    statuses = {row[11]: row[14] for row in ledger}
    assert "VERIFIED" in statuses["First"]
    assert "SUGGESTED" in statuses["Second"] and "100% GREEN" not in statuses["Second"]
    assert "UNLINKED" in statuses["Third"]
    assert sum(row[5] for row in ledger) == 600
    workbook.close()
    report = report_path.read_text(encoding="utf-8")
    assert "**Verified receipts:** 1 expense(s)" in report
    assert "**Suggested receipts:** 1 expense(s)" in report
    assert "**Unlinked receipts:** 1 expense(s)" in report
    db.close()


def test_cross_month_stitch_overrides_and_8_tab_exporters(tmp_path: Path):
    db = init_db(tmp_path / "stitch.db")
    soc_id = db.execute(
        "INSERT INTO societies (name, financial_year, workspace_dir) VALUES (?, ?, ?)",
        ("Example Residents Association", "FY 2026-27", str(tmp_path)),
    ).lastrowid
    oper_id = db.execute(
        """
        INSERT INTO bank_accounts (
            society_id, account_no, account_name, fund_type,
            opening_balance_paise, closing_balance_paise, balance_verified
        ) VALUES (?, '100000000002', 'EXAMPLE OPERATING', 'OPERATING', 51000000, 49000000, 1)
        """,
        (soc_id,),
    ).lastrowid

    # Bank debit on 30 Apr 2026 (₹20,000), booked in register on 01 May 2026
    b_ck = content_hash(oper_id, "2026-04-30", "S999", 2000000, 0, 49000000)
    db.execute(
        """
        INSERT INTO bank_transactions (
            account_id, content_key, sno, txn_date, txn_id, narration,
            debit_paise, credit_paise, running_balance_paise, month_key
        ) VALUES (?, ?, 1, '2026-04-30', 'S999', 'NEFT/EXAMPLE TANK CLEANING', 2000000, 0, 49000000, '2026-04')
        """,
        (oper_id, b_ck),
    )
    e_ck = content_hash(soc_id, "2026-05-01", 2000000, "NEFT", "Example Cleaning", "Tank cleaning", 0)
    e_id = db.execute(
        """
        INSERT INTO expense_entries (
            society_id, content_key, source_row_no, txn_date, month_key,
            category, description, amount_paise, payment_method, vendor_name
        ) VALUES (?, ?, 10, '2026-05-01', '2026-05', 'Utilities', 'Tank cleaning', 2000000, 'NEFT', 'Example Cleaning')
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
    assert "Example Residents Association" in md_text
    assert "Executive Summary" in md_text
    assert "Action Checklist" in md_text
    db.close()
