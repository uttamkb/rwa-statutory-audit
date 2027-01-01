from pathlib import Path
from shutil import copyfile
from unittest.mock import patch

from pdfminer.pdfdocument import PDFPasswordIncorrect
from pypdf import PdfWriter
from pypdf.generic import DecodedStreamObject, DictionaryObject, NameObject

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


def test_card_statement_keeps_repeated_rows_and_credit():
    from rwa_audit.parsers.card_statement import parse_card_statement

    text = "\n".join([
        "Credit Card Statement",
        "Statement Period: 17/03/2026 to 16/04/2026",
        "Opening Balance: 500.00",
        "Purchases and Fees: 300.00",
        "Payments and Credits: 550.00",
        "Total Amount Due: 250.00",
        "01/04/2026 SAMPLE MERCHANT 100.00 DR",
        "01/04/2026 SAMPLE MERCHANT 100.00 DR",
        "01/04/2026 SAMPLE MERCHANT 100.00 DR",
        "02/04/2026 PURCHASE REFUND 50.00 CR",
        "03/04/2026 PAYMENT RECEIVED 500.00 CR",
    ])
    parsed = parse_card_statement([text], "synthetic-hash")

    assert parsed["complete"] is True
    assert len([line for line in parsed["lines"] if line["amount_paise"] == 10_000]) == 3
    assert len({line["source_key"] for line in parsed["lines"]}) == len(parsed["lines"])
    assert {line["kind"] for line in parsed["lines"]} >= {"purchase", "payment", "refund"}


def test_card_statement_incomplete_when_summary_or_line_total_is_missing():
    from rwa_audit.parsers.card_statement import parse_card_statement

    text = "\n".join([
        "Credit Card Statement",
        "Statement Period: 17/03/2026 to 16/04/2026",
        "Opening Balance: 500.00",
        "Purchases and Fees: 300.00",
        "Payments and Credits: 0.00",
        "01/04/2026 SAMPLE MERCHANT 100.00 DR",
    ])
    incomplete = parse_card_statement([text], "synthetic-hash")

    assert incomplete["complete"] is False
    assert incomplete["total_due_paise"] is None
    assert incomplete["issues"]


def test_card_statement_ambiguous_credit_requires_review():
    from rwa_audit.parsers.card_statement import parse_card_statement

    text = "\n".join([
        "Statement Period: 17/03/2026 to 16/04/2026",
        "Opening Balance: 500.00",
        "Purchases and Fees: 0.00",
        "Payments and Credits: 500.00",
        "Total Amount Due: 0.00",
        "03/04/2026 PAYMENT GATEWAY REFUND 500.00 CR",
    ])
    parsed = parse_card_statement([text], "synthetic-hash")

    assert parsed["lines"][0]["kind"] == "credit_unknown"
    assert parsed["complete"] is False


def test_card_statement_does_not_ignore_prefix_contaminated_transaction():
    from rwa_audit.parsers.card_statement import parse_card_statement

    text = "\n".join([
        "Statement Period: 17/03/2026 to 16/04/2026",
        "Opening Balance: 0.00",
        "Purchases and Fees: 0.00",
        "Payments and Credits: 0.00",
        "Total Amount Due: 0.00",
        "other text 01/04/2026 SAMPLE MERCHANT 100.00 DR",
    ])
    parsed = parse_card_statement([text], "synthetic-hash")

    assert parsed["complete"] is False
    assert parsed["issues"]


def test_card_statement_accepts_unambiguous_table_prefix_and_existing_row_layout():
    from rwa_audit.parsers.card_statement import parse_card_statement

    text = "\n".join([
        "Statement Period: 17/03/2026 to 16/04/2026",
        "Opening Balance: 0.00",
        "Purchases and Fees: 300.00",
        "Payments and Credits: 0.00",
        "Total Amount Due: 300.00",
        "Date SerNo Transaction Details Reward Points Amount (in Rs)",
        "06/04/2026 12345678901 SAMPLE MERCHANT IN 28 100.00",
        "11-04-2026 SECOND MERCHANT 100.00",
        "unrelated text 12 Apr 2026 THIRD MERCHANT 100.00 Dr",
    ])
    parsed = parse_card_statement([text], "synthetic-hash")

    assert parsed["complete"] is True
    assert [item["merchant"] for item in parsed["lines"]] == [
        "SAMPLE MERCHANT IN", "SECOND MERCHANT", "THIRD MERCHANT",
    ]
    assert all(item["amount_paise"] == 10_000 for item in parsed["lines"])


def _write_card_pdf(path: Path, merchant: str, password: str | None = None):
    writer = PdfWriter()
    page = writer.add_blank_page(width=612, height=792)
    page[NameObject("/Resources")] = DictionaryObject({
        NameObject("/Font"): DictionaryObject({
            NameObject("/F1"): DictionaryObject({
                NameObject("/Type"): NameObject("/Font"),
                NameObject("/Subtype"): NameObject("/Type1"),
                NameObject("/BaseFont"): NameObject("/Helvetica"),
            })
        })
    })
    lines = [
        "Credit Card Statement",
        "Statement Period: 17/03/2026 to 16/04/2026",
        "Opening Balance: 0.00",
        "Purchases and Fees: 100.00",
        "Payments and Credits: 0.00",
        "Total Amount Due: 100.00",
        f"01/04/2026 {merchant} 100.00 DR",
    ]
    content = DecodedStreamObject()
    content.set_data(
        b"BT /F1 12 Tf 50 720 Td "
        + b" ".join((b"0 -20 Td " if i else b"") + b"(" + line.encode("ascii") + b") Tj" for i, line in enumerate(lines))
        + b" ET"
    )
    page[NameObject("/Contents")] = writer._add_object(content)
    if password:
        writer.encrypt(password, algorithm="AES-128")
    with path.open("wb") as stream:
        writer.write(stream)


def test_missing_card_statement_is_marked_stale_after_scan(tmp_path: Path):
    db = init_db(tmp_path / "test.db")
    soc_id = db.execute(
        "INSERT INTO societies (name, financial_year, workspace_dir) VALUES (?, ?, ?)",
        ("Test", "FY 2026-27", str(tmp_path)),
    ).lastrowid
    bills = tmp_path / "Bills"
    april = bills / "April"
    april.mkdir(parents=True)
    statement = april / "statement.pdf"
    _write_card_pdf(statement, "SYNTHETIC MERCHANT")
    scan_bills_folder(db, soc_id, bills, run_ocr=False)
    assert db.execute("SELECT active FROM card_statements").fetchone()[0] == 1
    statement.unlink()
    scan_bills_folder(db, soc_id, bills, run_ocr=False)
    assert db.execute("SELECT active FROM card_statements").fetchone()[0] == 0


def test_missing_bills_root_marks_card_statement_stale(tmp_path: Path):
    db = init_db(tmp_path / "test.db")
    soc_id = db.execute(
        "INSERT INTO societies (name, financial_year, workspace_dir) VALUES (?, ?, ?)",
        ("Test", "FY 2026-27", str(tmp_path)),
    ).lastrowid
    bills = tmp_path / "Bills"
    april = bills / "April"
    april.mkdir(parents=True)
    statement = april / "statement.pdf"
    _write_card_pdf(statement, "SYNTHETIC MERCHANT")
    scan_bills_folder(db, soc_id, bills, run_ocr=False)
    statement.unlink()
    april.rmdir()
    bills.rmdir()
    scan_bills_folder(db, soc_id, bills, run_ocr=False)
    assert db.execute("SELECT active FROM card_statements").fetchone()[0] == 0


def test_card_statement_rescan_is_idempotent_and_preserves_review(tmp_path: Path):
    db = init_db(tmp_path / "test.db")
    soc_id = db.execute(
        "INSERT INTO societies (name, financial_year, workspace_dir) VALUES (?, ?, ?)",
        ("Test", "FY 2026-27", str(tmp_path)),
    ).lastrowid
    april = tmp_path / "Bills" / "April"
    first = april / "one" / "statement.pdf"
    second = april / "two" / "statement.pdf"
    first.parent.mkdir(parents=True)
    second.parent.mkdir(parents=True)
    _write_card_pdf(first, "MERCHANT ONE")
    _write_card_pdf(second, "MERCHANT TWO")

    scan_bills_folder(db, soc_id, april.parent, run_ocr=False)
    statements = db.execute("SELECT id, source_path FROM card_statements ORDER BY id").fetchall()
    assert len(statements) == 2
    first_id = next(row["id"] for row in statements if row["source_path"] == str(first))
    line_id = db.execute("SELECT id FROM card_statement_lines WHERE statement_id = ?", (first_id,)).fetchone()[0]
    db.execute(
        "INSERT INTO card_decisions (society_id, action, target_id, linked_id, note) VALUES (?, 'review', ?, 0, 'checked')",
        (soc_id, line_id),
    )
    expense = db.execute(
        """INSERT INTO expense_entries (society_id, content_key, txn_date, month_key, amount_paise, payment_method)
           VALUES (?, 'expense', '2026-04-01', '2026-04', 10000, 'Credit Card')""",
        (soc_id,),
    ).lastrowid
    db.execute(
        "INSERT INTO card_expense_links (line_id, expense_entry_id, origin) VALUES (?, ?, 'human')",
        (line_id, expense),
    )
    db.execute(
        """INSERT INTO card_decisions (society_id, action, target_type, target_id, note)
           VALUES (?, 'confirm_allocation', 'expense', ?, 'approved')""",
        (soc_id, expense),
    )
    db.commit()
    scan_bills_folder(db, soc_id, april.parent, run_ocr=False)
    assert db.execute("SELECT COUNT(*) FROM card_statements").fetchone()[0] == 2
    assert db.execute("SELECT COUNT(*) FROM card_statement_lines").fetchone()[0] == 2
    assert db.execute("SELECT note FROM card_decisions WHERE action = 'review'").fetchone()[0] == "checked"

    _write_card_pdf(first, "MERCHANT CHANGED")
    scan_bills_folder(db, soc_id, april.parent, run_ocr=False)
    assert db.execute("SELECT COUNT(*) FROM card_statements").fetchone()[0] == 3
    assert db.execute("SELECT active FROM card_statements WHERE id = ?", (first_id,)).fetchone()[0] == 0
    assert db.execute("SELECT stale FROM card_decisions WHERE action = 'review' AND target_id = ?", (line_id,)).fetchone()[0] == 1
    assert db.execute("SELECT stale FROM card_decisions WHERE action = 'confirm_allocation' AND target_id = ?", (expense,)).fetchone()[0] == 1
    assert db.execute("SELECT COUNT(*) FROM card_statements WHERE source_path = ? AND active = 1", (str(second),)).fetchone()[0] == 1

    _write_card_pdf(first, "MERCHANT LOCKED", password="fixture-only-password")
    result = scan_bills_folder(db, soc_id, april.parent, run_ocr=False)
    assert str(first) in result.password_required_files
    assert db.execute("SELECT COUNT(*) FROM card_statements WHERE source_path = ?", (str(first),)).fetchone()[0] == 2
    assert db.execute("SELECT COUNT(*) FROM card_statement_lines").fetchone()[0] == 3
    assert db.execute("SELECT COUNT(*) FROM card_statements WHERE source_path = ? AND active = 1", (str(first),)).fetchone()[0] == 0

    second.write_bytes(b"%PDF-1.4 invalid")
    result = scan_bills_folder(db, soc_id, april.parent, run_ocr=False)
    assert str(second) in result.unreadable_files
    assert db.execute("SELECT COUNT(*) FROM card_statements WHERE source_path = ? AND active = 1", (str(second),)).fetchone()[0] == 0
    assert db.execute("SELECT COUNT(*) FROM card_statement_lines").fetchone()[0] == 3
    db.close()


def test_card_statement_identical_file_in_two_paths_keeps_readable_evidence_active(tmp_path: Path):
    db = init_db(tmp_path / "test.db")
    soc_id = db.execute(
        "INSERT INTO societies (name, financial_year, workspace_dir) VALUES (?, ?, ?)",
        ("Test", "FY 2026-27", str(tmp_path)),
    ).lastrowid
    april = tmp_path / "Bills" / "April"
    april.mkdir(parents=True)
    first = april / "one.pdf"
    second = april / "two.pdf"
    _write_card_pdf(first, "MERCHANT")
    copyfile(first, second)
    scan_bills_folder(db, soc_id, april.parent, run_ocr=False)
    assert db.execute("SELECT COUNT(*) FROM card_statements").fetchone()[0] == 1
    assert db.execute("SELECT COUNT(*) FROM card_statement_sources").fetchone()[0] == 2

    first.write_bytes(b"%PDF-1.4 invalid")
    scan_bills_folder(db, soc_id, april.parent, run_ocr=False)
    assert db.execute("SELECT active FROM card_statements").fetchone()[0] == 1
    db.close()


def test_card_statement_source_replaced_by_non_statement_becomes_stale(tmp_path: Path):
    db = init_db(tmp_path / "test.db")
    soc_id = db.execute(
        "INSERT INTO societies (name, financial_year, workspace_dir) VALUES (?, ?, ?)",
        ("Test", "FY 2026-27", str(tmp_path)),
    ).lastrowid
    april = tmp_path / "Bills" / "April"
    april.mkdir(parents=True)
    statement = april / "document.pdf"
    _write_card_pdf(statement, "MERCHANT")
    scan_bills_folder(db, soc_id, april.parent, run_ocr=False)
    statement_id = db.execute("SELECT id FROM card_statements").fetchone()[0]

    writer = PdfWriter()
    writer.add_blank_page(width=612, height=792)
    with statement.open("wb") as stream:
        writer.write(stream)
    scan_bills_folder(db, soc_id, april.parent, run_ocr=False)

    assert db.execute("SELECT active FROM card_statements WHERE id = ?", (statement_id,)).fetchone()[0] == 0
    db.close()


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
