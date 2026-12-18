"""TDD tests for Golden Rule receipt auto-matching, locked CC PDF flagging, and Excel/MD reporting."""

from __future__ import annotations

from pathlib import Path
import openpyxl

from rwa_audit.db import content_hash, init_db
from rwa_audit.engine.controls import run_rwa_controls
from rwa_audit.engine.reconciler import reconcile_month
from rwa_audit.engine.stitcher import apply_override
from rwa_audit.exporters.excel_pack import export_excel_audit_pack
from rwa_audit.exporters.report_md import export_markdown_report


def _seed_society_with_bills(tmp_path: Path):
    conn = init_db(tmp_path / "golden.db")
    conn.execute(
        "INSERT INTO societies (name, financial_year, workspace_dir) VALUES (?, ?, ?)",
        ("Sanvi Golden Rule RWA", "FY 2026-27", str(tmp_path)),
    )
    soc_id = conn.execute("SELECT id FROM societies").fetchone()[0]
    conn.execute(
        """
        INSERT INTO bank_accounts (
            society_id, account_no, account_name, fund_type,
            opening_balance_paise, closing_balance_paise, balance_verified
        ) VALUES (?, '743001000469', 'Operating', 'OPERATING', 50000000, 30000000, 1)
        """,
        (soc_id,),
    )
    acct_id = conn.execute("SELECT id FROM bank_accounts").fetchone()[0]

    # 3 bank debits:
    # 1) BESCOM ₹94,559 -> matches expense + unlocked digital PDF by invoice/amount
    # 2) AS Security ₹50,000 -> matches expense + descriptively named PDF
    # 3) Local Plumber ₹4,500 -> matches expense, but only generic photo_6136358598_y.jpg exists (MUST NOT auto-match!)
    # 4) Unrecorded bank debit ₹1,200 -> no expense tracker entry
    bank_rows = [
        (1, "2026-04-05", "T1", "NEFT-BESCOM ELECTRICITY", 9455900),
        (2, "2026-04-10", "T2", "NEFT-AS SECURITY SOLUTION", 5000000),
        (3, "2026-04-12", "T3", "UPI-RAMESH PLUMBER", 450000),
        (4, "2026-04-15", "T4", "NEFT-MYSTERY VENDOR", 120000),
    ]
    for sno, dt, tid, narr, amt in bank_rows:
        conn.execute(
            """
            INSERT INTO bank_transactions (
                account_id, content_key, sno, txn_date, txn_id, narration,
                debit_paise, credit_paise, running_balance_paise, month_key
            ) VALUES (?, ?, ?, ?, ?, ?, ?, 0, 40000000, '2026-04')
            """,
            (acct_id, content_hash(acct_id, sno, tid), sno, dt, tid, narr, amt),
        )

    exp_rows = [
        (2, "2026-04-05", "Utilities", "BESCOM", "Electricity Bill", 9455900, "NEFT", "RPB-002128", "Treasurer"),
        (3, "2026-04-10", "Security", "AS Security Solution", "Monthly Guarding", 5000000, "NEFT", "", "Treasurer"),
        (4, "2026-04-12", "Maintenance", "Ramesh Plumber", "Tap Repair", 450000, "UPI", "", "Treasurer"),
    ]
    for rno, dt, cat, vendor, desc, amt, pm, rcpt, appr in exp_rows:
        conn.execute(
            """
            INSERT INTO expense_entries (
                society_id, content_key, source_row_no, txn_date, month_key,
                category, vendor_name, description, amount_paise, payment_method,
                receipt_no, approved_by
            ) VALUES (?, ?, ?, ?, '2026-04', ?, ?, ?, ?, ?, ?, ?)
            """,
            (soc_id, content_hash(soc_id, rno, vendor, amt), rno, dt, cat, vendor, desc, amt, pm, rcpt, appr),
        )

    # 4 vouchers in 2026-04:
    # V1: RPB-002128.pdf (digital PDF with invoice + amount) -> should auto-match BESCOM
    # V2: detailed_invoice_AS_security_solution.pdf (descriptive name) -> should auto-match AS Security
    # V3: photo_6136358598_y.jpg (generic phone photo, no OCR text) -> MUST NOT auto-match Ramesh Plumber
    # V4: 4102XXXXXXXX6000_Corporate_CC.pdf (PASSWORD_REQUIRED) -> MUST NOT auto-match, MUST be flagged in report
    vouchers = [
        ("VCH-2026-04-001", "RPB-002128.pdf", "pdf", "PDF_TEXT", "RPB-002128", 9455900, "BESCOM Electricity Bill Total 94559.00"),
        ("VCH-2026-04-002", "detailed_invoice_AS_security_solution.pdf", "pdf", "PDF_TEXT", "", 0, "AS Security Solution Monthly Guarding"),
        ("VCH-2026-04-003", "photo_6136358598_y.jpg", "jpg", "VISUAL_ONLY", "", 0, ""),
        ("VCH-2026-04-004", "4102XXXXXXXX6000_Corporate_CC.pdf", "pdf", "PASSWORD_REQUIRED", "", 0, ""),
    ]
    for code, fname, ftype, conf, inv, amt, raw in vouchers:
        conn.execute(
            """
            INSERT INTO vouchers (
                society_id, voucher_code, month_key, file_path, file_name,
                file_hash, file_type, ocr_invoice_no, ocr_amount_paise,
                ocr_confidence, ocr_raw_text
            ) VALUES (?, ?, '2026-04', ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (soc_id, code, str(tmp_path / "All Bills" / "April" / fname), fname, content_hash(fname), ftype, inv, amt, conf, raw),
        )

    conn.commit()
    return conn, soc_id


def test_auto_match_vouchers_golden_rule_and_manual_precedence(tmp_path: Path):
    conn, soc_id = _seed_society_with_bills(tmp_path)
    reconcile_month(conn, soc_id, "2026-04")

    rows = conn.execute(
        """
        SELECT ee.vendor_name, v.voucher_code
        FROM reconciliation_matches rm
        JOIN expense_entries ee ON ee.id = rm.expense_entry_id
        LEFT JOIN vouchers v ON v.id = rm.voucher_id
        WHERE rm.society_id = ? AND rm.month_key = '2026-04'
        ORDER BY ee.source_row_no
        """,
        (soc_id,),
    ).fetchall()
    linked_by_vendor = {r["vendor_name"]: r["voucher_code"] for r in rows}

    # BESCOM & AS Security auto-matched to their exact PDFs
    assert linked_by_vendor["BESCOM"] == "VCH-2026-04-001"
    assert linked_by_vendor["AS Security Solution"] == "VCH-2026-04-002"
    # Generic photo_6136358598_y.jpg and locked CC PDF must NOT be guess-linked to Ramesh Plumber
    assert linked_by_vendor["Ramesh Plumber"] is None

    # Manual override on Ramesh Plumber -> photo_6136358598_y.jpg must survive re-reconcile
    plumber_id = conn.execute(
        "SELECT id FROM expense_entries WHERE vendor_name = 'Ramesh Plumber'"
    ).fetchone()[0]
    photo_id = conn.execute(
        "SELECT id FROM vouchers WHERE voucher_code = 'VCH-2026-04-003'"
    ).fetchone()[0]
    apply_override(conn, soc_id, "2026-04", "EXPENSE_VOUCHER", plumber_id, "VOUCHED", "Verified manually", linked_id=photo_id)
    reconcile_month(conn, soc_id, "2026-04")

    plumber_vch = conn.execute(
        """
        SELECT v.voucher_code FROM reconciliation_matches rm
        JOIN vouchers v ON v.id = rm.voucher_id
        WHERE rm.expense_entry_id = ?
        """,
        (plumber_id,),
    ).fetchone()
    assert plumber_vch is not None and plumber_vch["voucher_code"] == "VCH-2026-04-003"
    conn.close()


def test_controls_and_reports_flag_locked_pdfs_and_manual_receipt_verification(tmp_path: Path):
    conn, soc_id = _seed_society_with_bills(tmp_path)
    reconcile_month(conn, soc_id, "2026-04")
    findings = run_rwa_controls(conn, soc_id, "2026-04")

    areas = {f["area"] for f in findings}
    assert "Locked Corporate CC / Encrypted PDFs" in areas
    assert "Receipt Verification (Manual Approval)" in areas

    locked_finding = next(f for f in findings if f["area"] == "Locked Corporate CC / Encrypted PDFs")
    assert "4102XXXXXXXX6000_Corporate_CC.pdf" in locked_finding["evidence"]

    receipt_finding = next(f for f in findings if f["area"] == "Receipt Verification (Manual Approval)")
    assert "1 reconciled expense" in receipt_finding["finding"]

    # Excel Audit Pack checks
    xlsx_path = export_excel_audit_pack(conn, soc_id, ["2026-04"], tmp_path / "pack.xlsx")
    wb = openpyxl.load_workbook(xlsx_path)

    ws2 = wb["Bank-to-Book Ledger"]
    headers2 = [ws2.cell(1, c).value for c in range(1, ws2.max_column + 1)]
    assert "Audit Status" in headers2
    status_col = headers2.index("Audit Status") + 1
    vendor_col = headers2.index("Vendor") + 1
    statuses_by_vendor = {
        ws2.cell(r, vendor_col).value: ws2.cell(r, status_col).value
        for r in range(2, ws2.max_row + 1)
    }
    assert "100% GREEN" in (statuses_by_vendor.get("BESCOM") or "")
    assert "Verify Receipt Manually" in (statuses_by_vendor.get("Ramesh Plumber") or "")

    ws7 = wb["Voucher Index"]
    headers7 = [ws7.cell(1, c).value for c in range(1, ws7.max_column + 1)]
    fname_col = headers7.index("File Name") + 1
    linked_col = headers7.index("Linked Status") + 1
    v_statuses = {
        ws7.cell(r, fname_col).value: ws7.cell(r, linked_col).value
        for r in range(2, ws7.max_row + 1)
    }
    assert v_statuses["4102XXXXXXXX6000_Corporate_CC.pdf"] == "LOCKED PDF — VERIFY MANUALLY"

    # Markdown Report checks
    md_path = export_markdown_report(conn, soc_id, ["2026-04"], tmp_path / "report.md")
    md_text = md_path.read_text(encoding="utf-8")
    assert "100% Green (Reconciled + Receipt Linked)" in md_text
    assert "Receipt to be verified manually & approved" in md_text
    assert "4102XXXXXXXX6000_Corporate_CC.pdf" in md_text
    conn.close()
