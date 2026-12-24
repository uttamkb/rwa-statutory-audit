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
        ("Example Golden Rule RWA", "FY 2026-27", str(tmp_path)),
    )
    soc_id = conn.execute("SELECT id FROM societies").fetchone()[0]
    conn.execute(
        """
        INSERT INTO bank_accounts (
            society_id, account_no, account_name, fund_type,
            opening_balance_paise, closing_balance_paise, balance_verified
        ) VALUES (?, 'TEST-OPERATING', 'Operating', 'OPERATING', 50000000, 30000000, 1)
        """,
        (soc_id,),
    )
    acct_id = conn.execute("SELECT id FROM bank_accounts").fetchone()[0]

    # 3 bank debits:
    # 1) BESCOM ₹92,557 -> matches expense + unlocked digital PDF by invoice/amount
    # 2) Example Security ₹50,000 -> matches expense + descriptively named PDF
    # 3) Local Plumber ₹4,500 -> matches expense, but only generic photo_001.jpg exists (MUST NOT auto-match!)
    # 4) Unrecorded bank debit ₹1,200 -> no expense tracker entry
    bank_rows = [
        (1, "2026-04-05", "T1", "NEFT-BESCOM ELECTRICITY", 9255700),
        (2, "2026-04-10", "T2", "NEFT-EXAMPLE SECURITY SERVICE", 5000000),
        (3, "2026-04-12", "T3", "UPI-SAMPLE PLUMBER", 450000),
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
        (2, "2026-04-05", "Utilities", "BESCOM", "Electricity Bill", 9255700, "NEFT", "TEST-123", "Treasurer"),
        (3, "2026-04-10", "Security", "Example Security Service", "Monthly Guarding", 5000000, "NEFT", "", "Treasurer"),
        (4, "2026-04-12", "Maintenance", "Sample Plumber", "Tap Repair", 450000, "UPI", "", "Treasurer"),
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
    # V1: TEST-123.pdf (digital PDF with invoice + amount) -> should auto-match BESCOM
    # V2: example_security_invoice.pdf (descriptive name) -> should auto-match Example Security
    # V3: photo_001.jpg (generic phone photo, no OCR text) -> MUST NOT auto-match Sample Plumber
    # V4: protected_card.pdf (PASSWORD_REQUIRED) -> MUST NOT auto-match, MUST be flagged in report
    vouchers = [
        ("VCH-2026-04-001", "TEST-123.pdf", "pdf", "PDF_TEXT", "TEST-123", 9255700, "BESCOM Electricity Bill Total 92557.00"),
        ("VCH-2026-04-002", "example_security_invoice.pdf", "pdf", "PDF_TEXT", "", 0, "Example Security Service Monthly Guarding"),
        ("VCH-2026-04-003", "photo_001.jpg", "jpg", "VISUAL_ONLY", "", 0, ""),
        ("VCH-2026-04-004", "protected_card.pdf", "pdf", "PASSWORD_REQUIRED", "", 0, ""),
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

    # BESCOM & Example Security auto-matched to their exact PDFs
    assert linked_by_vendor["BESCOM"] == "VCH-2026-04-001"
    assert linked_by_vendor["Example Security Service"] == "VCH-2026-04-002"
    # Generic photo_001.jpg and locked CC PDF must NOT be guess-linked to Sample Plumber
    assert linked_by_vendor["Sample Plumber"] is None

    # Manual override on Sample Plumber -> photo_001.jpg must survive re-reconcile
    plumber_id = conn.execute(
        "SELECT id FROM expense_entries WHERE vendor_name = 'Sample Plumber'"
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
    assert "protected_card.pdf" in locked_finding["evidence"]

    receipt_finding = next(f for f in findings if f["area"] == "Receipt Verification (Manual Approval)")
    assert "3 reconciled expense" in receipt_finding["finding"]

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
    assert "SUGGESTED RECEIPT NEEDS REVIEW" in (statuses_by_vendor.get("BESCOM") or "")
    assert "RECEIPT UNLINKED" in (statuses_by_vendor.get("Sample Plumber") or "")

    ws7 = wb["Voucher Index"]
    headers7 = [ws7.cell(1, c).value for c in range(1, ws7.max_column + 1)]
    fname_col = headers7.index("File Name") + 1
    linked_col = headers7.index("Linked Status") + 1
    v_statuses = {
        ws7.cell(r, fname_col).value: ws7.cell(r, linked_col).value
        for r in range(2, ws7.max_row + 1)
    }
    assert v_statuses["protected_card.pdf"] == "LOCKED PDF — VERIFY MANUALLY"

    # Markdown Report checks
    md_path = export_markdown_report(conn, soc_id, ["2026-04"], tmp_path / "report.md")
    md_text = md_path.read_text(encoding="utf-8")
    assert "**Verified receipts:** 0 expense(s)" in md_text
    assert "**Suggested receipts:** 2 expense(s)" in md_text
    assert "**Unlinked receipts:** 1 expense(s)" in md_text
    assert "protected_card.pdf" in md_text
    conn.close()
