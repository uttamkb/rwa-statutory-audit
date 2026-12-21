"""Tests for year-aware bill folders, offline receipt OCR parsing, and vouching every register row."""

from __future__ import annotations

from pathlib import Path

from rwa_audit.db import content_hash, init_db
from rwa_audit.engine.reconciler import reconcile_month
from rwa_audit.parsers import bills_scanner
from rwa_audit.parsers.bills_scanner import normalize_month_folder, scan_bills_folder
from rwa_audit.parsers.ocr import OcrResult, parse_receipt_lines

# Real RapidOCR line output from two Sanvi phone-photo bills (Feb 2026 folder)
SV_SERVICES_LINES = [
    "S.V.SERVICES", "ADDRESS: NO 1 1st cross", "A Environment ,Water and Waste", "Channasandra New Layout,",
    "Mob no: +91 8892570079,9900377329,", "Pan No:-EHCPS2767H", "GST NO:29EHCPS2767H1Z", "INVOICES", "To,",
    "date:1/2/2026", "Sowparnika sanvi phase 1", "SI. No", "Description", "Qty", "Unit", "Amount", "Price", "1.",
    "Operation & Maintenance of the STP, @ the", "1", "Lot", "42,000", "Apartments, month of January -2026",
    "42,000", "Total Amount in Words:", "SAC CODE:998729", "Grand Total", "42,000", "E.&O.E",
]
SK_SECURITY_LINES = [
    "SK", "S.K. SECURITY SERVICES", "INVOICE", "To", "M/s. Sowparnika Sanvi.", "Bill No.", "SKS/RS/2026-1168",
    "Date:30/01/2026", "Description: Providing Of security services for the Month of JAN-2026", "1", "Manager",
    "34500", "31", "1", "34500", "Gross Total", "322823", "GST NO: 29CYRPS4837G1ZK",
    "Total Payable : Three Lakh Twenty Two Thousand Eight Hundred and", "322823", "Twenty Three Only.",
]


def test_folder_name_with_explicit_year_wins_over_fy_rule():
    assert normalize_month_folder("February 2026", 2026) == "2026-02"
    assert normalize_month_folder("Jan-2026", 2026) == "2026-01"
    assert normalize_month_folder("March_2027", 2026) == "2027-03"
    assert normalize_month_folder("April 2026", 2026) == "2026-04"
    # Plain names keep the Indian FY behaviour
    assert normalize_month_folder("February", 2026) == "2027-02"
    assert normalize_month_folder("April", 2026) == "2026-04"


def test_parse_receipt_lines_extracts_total_date_vendor():
    sv = parse_receipt_lines(SV_SERVICES_LINES)
    assert sv.amount_paise == 42_000_00
    assert sv.txn_date == "2026-02-01"
    assert "SERVICES" in sv.vendor.upper()

    sk = parse_receipt_lines(SK_SECURITY_LINES)
    assert sk.amount_paise == 3_22_823_00  # Total Payable beats line items
    assert sk.txn_date == "2026-01-30"
    assert "SECURITY" in sk.vendor.upper()


def _seed(tmp_path: Path):
    conn = init_db(tmp_path / "ocr.db")
    conn.execute(
        "INSERT INTO societies (name, financial_year, workspace_dir) VALUES ('Sanvi', 'FY 2025-26', ?)",
        (str(tmp_path),),
    )
    soc_id = conn.execute("SELECT id FROM societies").fetchone()[0]
    # Feb 2026: NO bank statement at all; register rows only
    exp_rows = [
        (37, "2026-02-01", "Surya Power", "Utilities", "Diesel", 3_639_600, "NEFT"),
        (38, "2026-02-03", "SV Services", "Utilities", "STP Maintenance", 4_200_000, "NEFT"),
        (39, "2026-02-07", "Amazon", "Administrative", "Notebook", 61_700, "Credit Card"),
        (40, "2026-02-09", "Gowtham Lawyer", "Administrative", "Advance", 2_500_000, "NEFT"),
    ]
    for rno, dt, vendor, cat, desc, amt, pm in exp_rows:
        conn.execute(
            """
            INSERT INTO expense_entries (society_id, content_key, source_row_no, txn_date, month_key,
                category, vendor_name, description, amount_paise, payment_method, approved_by)
            VALUES (?, ?, ?, ?, '2026-02', ?, ?, ?, ?, ?, 'Treasurer')
            """,
            (soc_id, content_hash(soc_id, rno, vendor), rno, dt, cat, vendor, desc, amt, pm),
        )
    vouchers = [
        # OCR'd photo: amount + vendor match -> link (row without bank debit)
        ("photo_6057433085155937991_y.jpg", "IMAGE_OCR", 4_200_000, "S.V.SERVICES", "2026-02-01", "S.V.SERVICES Grand Total 42,000"),
        # OCR'd Amazon invoice photo for the credit-card swipe
        ("photo_6100141625767038584_y.jpg", "IMAGE_OCR", 61_700, "amazon.in", "2026-02-07", "amazon.in Tax Invoice Total 617.00"),
        # OCR'd photo with same amount as lawyer but unrelated vendor & far date -> must NOT link
        ("photo_6125123062526054037_y.jpg", "IMAGE_OCR", 2_500_000, "Kaveri Traders", "2025-11-01", "Kaveri Traders Total 25000"),
        # Unread photo -> never linked
        ("photo_6129626662153424136_y.jpg", "VISUAL_ONLY", 0, "", "", ""),
    ]
    for i, (fname, conf, amt, vendor, odate, raw) in enumerate(vouchers, 1):
        conn.execute(
            """
            INSERT INTO vouchers (society_id, voucher_code, month_key, file_path, file_name, file_hash,
                file_type, ocr_vendor, ocr_date, ocr_amount_paise, ocr_confidence, ocr_raw_text)
            VALUES (?, ?, '2026-02', ?, ?, ?, 'jpg', ?, ?, ?, ?, ?)
            """,
            (soc_id, f"VCH-2026-02-{i:03d}", fname, fname, content_hash(fname), vendor, odate, amt, conf, raw),
        )
    conn.commit()
    return conn, soc_id


def _linked(conn, soc_id):
    return {
        r["vendor_name"]: r["file_name"]
        for r in conn.execute(
            """
            SELECT ee.vendor_name, v.file_name FROM reconciliation_matches rm
            JOIN expense_entries ee ON ee.id = rm.expense_entry_id
            JOIN vouchers v ON v.id = rm.voucher_id
            WHERE rm.society_id = ?
            """,
            (soc_id,),
        )
    }


def test_ocr_bills_vouch_register_rows_without_bank_statement(tmp_path: Path):
    conn, soc_id = _seed(tmp_path)
    reconcile_month(conn, soc_id, "2026-02")
    linked = _linked(conn, soc_id)
    assert linked["SV Services"] == "photo_6057433085155937991_y.jpg"
    assert linked["Amazon"] == "photo_6100141625767038584_y.jpg"
    assert "Gowtham Lawyer" not in linked  # same amount, wrong vendor, far date -> human verifies
    assert "Surya Power" not in linked

    # Re-running reconciliation is idempotent (no duplicate bill-only rows)
    reconcile_month(conn, soc_id, "2026-02")
    cnt = conn.execute(
        "SELECT COUNT(*) FROM reconciliation_matches WHERE society_id = ? AND match_tier = 'AUTO_VOUCHER'",
        (soc_id,),
    ).fetchone()[0]
    assert cnt == 2


def test_renamed_folder_moves_existing_bills_and_ocr_is_cached(tmp_path: Path, monkeypatch):
    conn = init_db(tmp_path / "scan.db")
    conn.execute(
        "INSERT INTO societies (name, financial_year, workspace_dir) VALUES ('Sanvi', 'FY 2026-27', ?)",
        (str(tmp_path),),
    )
    soc_id = conn.execute("SELECT id FROM societies").fetchone()[0]
    bills = tmp_path / "All Bills"
    (bills / "February").mkdir(parents=True)
    (bills / "February" / "photo_1_y.jpg").write_bytes(b"fake-jpeg-bytes")

    calls = []

    def fake_ocr(path):
        calls.append(path)
        return OcrResult(raw_text="S.V.SERVICES Grand Total 42,000", amount_paise=4_200_000,
                         txn_date="2026-02-01", vendor="S.V.SERVICES")

    monkeypatch.setattr(bills_scanner, "ocr_image", fake_ocr)

    res = scan_bills_folder(conn, soc_id, bills, fy_start_year=2026)
    assert res.images_ocred == 1
    row = conn.execute("SELECT month_key, ocr_confidence, ocr_amount_paise, ocr_vendor FROM vouchers").fetchone()
    assert tuple(row) == ("2027-02", "IMAGE_OCR", 4_200_000, "S.V.SERVICES")

    # User renames the folder with an explicit year -> same bill moves to Feb 2026, OCR not repeated
    (bills / "February").rename(bills / "February 2026")
    res2 = scan_bills_folder(conn, soc_id, bills, fy_start_year=2026)
    assert res2.images_ocred == 0 and len(calls) == 1
    row = conn.execute("SELECT month_key, voucher_code, ocr_confidence, file_path FROM vouchers").fetchone()
    assert row["month_key"] == "2026-02"
    assert row["voucher_code"].startswith("VCH-2026-02-")
    assert row["ocr_confidence"] == "IMAGE_OCR"
    assert "February 2026" in row["file_path"]
