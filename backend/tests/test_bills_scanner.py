from pathlib import Path
from unittest.mock import patch

from pdfminer.pdfdocument import PDFPasswordIncorrect

from rwa_audit.db import init_db
from rwa_audit.parsers.bills_scanner import (
    normalize_month_folder,
    scan_bills_folder,
)


def test_normalize_month_folder_handles_typos_and_suffixes():
    assert normalize_month_folder("April", 2026) == "2026-04"
    assert normalize_month_folder("Novenber", 2026) == "2026-11"
    assert normalize_month_folder("Feb bills", 2026) == "2027-02"
    assert normalize_month_folder("January Bills", 2026) == "2027-01"
    assert normalize_month_folder("October", 2026) == "2026-10"
    assert normalize_month_folder("random_stuff", 2026) is None


def test_scan_bills_folder_indexes_images_ignores_junk_and_flags_encrypted_pdf(tmp_path: Path):
    db = init_db(tmp_path / "test.db")
    soc_id = db.execute(
        "INSERT INTO societies (name, financial_year, workspace_dir) VALUES (?, ?, ?)",
        ("Example", "FY 2026-27", str(tmp_path)),
    ).lastrowid

    bills = tmp_path / "All Bills"
    apr = bills / "April"
    nov = bills / "Novenber"
    apr.mkdir(parents=True)
    nov.mkdir(parents=True)

    (apr / "photo_001.jpg").write_bytes(b"\xff\xd8\xff\xe0fakejpg1")
    (apr / "desktop.ini").write_text("junk", encoding="utf-8")
    (apr / "protected_statement.pdf").write_bytes(b"%PDF-1.4 encrypted")
    (nov / "photo_999.jpg").write_bytes(b"\xff\xd8\xff\xe0fakejpg2")

    with patch("rwa_audit.parsers.bills_scanner.pdfplumber.open", side_effect=PDFPasswordIncorrect()):
        res = scan_bills_folder(db, soc_id, bills, fy_start_year=2026)

    assert res.vouchers_added == 3  # 2 jpgs + 1 pdf (desktop.ini ignored)
    assert len(res.password_required_files) == 1
    assert "protected_statement.pdf" in res.password_required_files[0]

    # Re-scanning is idempotent (0 new vouchers added)
    with patch("rwa_audit.parsers.bills_scanner.pdfplumber.open", side_effect=PDFPasswordIncorrect()):
        res2 = scan_bills_folder(db, soc_id, bills, fy_start_year=2026)
    assert res2.vouchers_added == 0
    assert res2.vouchers_existing == 3

    codes = [r[0] for r in db.execute("SELECT voucher_code FROM vouchers ORDER BY voucher_code")]
    assert "VCH-2026-04-001" in codes
    assert "VCH-2026-11-001" in codes
    db.close()


def test_parse_card_lines_handles_common_statement_layouts():
    from rwa_audit.parsers.bills_scanner import parse_card_lines

    text = "\n".join([
        "Date SerNo Transaction Details Reward Points Amount (in Rs)",
        "06/04/2026 12345678901 AMAZON PAY INDIA BANGALORE IN 28 14,203.00",
        "11-04-2026 SWIGGY INSTAMART BANGALORE 2,805.00",
        "12 Apr 2026 KAVERIONWHEELS ₹20,910.00 Dr",
        "15/04/2026 PAYMENT RECEIVED THANK YOU 42,724.64 CR",
        "Total Amount Due 41,021.19",
    ])
    got = parse_card_lines(text)
    assert [(i["txn_date"], i["amount_paise"]) for i in got] == [
        ("2026-04-06", 1420300), ("2026-04-11", 280500), ("2026-04-12", 2091000)
    ]
    assert got[0]["merchant"] == "AMAZON PAY INDIA BANGALORE IN"


def test_corrupt_pdf_is_reported_without_blocking_other_receipts(tmp_path: Path):
    db = init_db(tmp_path / "test.db")
    society = db.execute(
        "INSERT INTO societies (name, financial_year, workspace_dir) VALUES (?, ?, ?)",
        ("Test", "FY 2026-27", str(tmp_path)),
    ).lastrowid
    bills = tmp_path / "All Bills"
    month = bills / "April"
    month.mkdir(parents=True)
    bad = month / "broken.pdf"
    bad.write_bytes(b"%PDF-1.4 invalid")
    (month / "receipt.jpg").write_bytes(b"synthetic-image")
    result = scan_bills_folder(db, society, bills, run_ocr=False)
    assert result.vouchers_added == 2
    assert result.password_required_files == []
    assert result.unreadable_files == [str(bad)]
    assert db.execute("SELECT ocr_confidence FROM vouchers WHERE file_name = 'broken.pdf'").fetchone()[0] == "PDF_ERROR"
    db.close()
