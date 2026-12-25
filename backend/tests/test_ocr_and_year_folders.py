"""Tests for year-aware bill folders, offline receipt OCR parsing, and vouching every register row."""

from __future__ import annotations

from pathlib import Path

import pytest

from rwa_audit.db import content_hash, init_db
from rwa_audit.engine.reconciler import reconcile_month
from rwa_audit.parsers import bills_scanner
from rwa_audit.parsers.bills_scanner import normalize_month_folder, scan_bills_folder
from rwa_audit.parsers.ocr import MAX_PLAUSIBLE_PAISE, OcrResult, parse_receipt_lines

# Synthetic receipt lines in the shape returned by OCR.
SV_SERVICES_LINES = [
    "EXAMPLE SERVICES", "ADDRESS: NO 1 1st cross", "Water and Waste Services", "Sample Layout,",
    "Mob no: +91 9999999999,", "INVOICES", "To,",
    "date:1/2/2026", "Sample Apartments", "SI. No", "Description", "Qty", "Unit", "Amount", "Price", "1.",
    "Operation & Maintenance of the STP, @ the", "1", "Lot", "43,000", "Apartments, month of January -2026",
    "43,000", "Total Amount in Words:", "SAC CODE:998729", "Grand Total", "43,000", "E.&O.E",
]
SK_SECURITY_LINES = [
    "SK", "EXAMPLE SECURITY SERVICES", "INVOICE", "To", "M/s. Sample Apartments", "Bill No.", "SKS/TEST-001",
    "Date:30/01/2026", "Description: Providing Of security services for the Month of JAN-2026", "1", "Manager",
    "34500", "31", "1", "34500", "Gross Total", "323123",
    "Total Payable : Three Lakh Twenty Three Thousand One Hundred and", "323123", "Twenty Three Only.",
]


def test_folder_name_with_explicit_year_wins_over_fy_rule():
    assert normalize_month_folder("February 2026", 2026) == "2026-02"
    assert normalize_month_folder("Jan-2026", 2026) == "2026-01"
    assert normalize_month_folder("March_2027", 2026) == "2027-03"
    assert normalize_month_folder("April 2026", 2026) == "2026-04"
    # Plain names keep the Indian FY behaviour
    assert normalize_month_folder("February", 2026) == "2027-02"
    assert normalize_month_folder("April", 2026) == "2026-04"


@pytest.mark.parametrize("words, paise", [
    ("Amount in Words : Eighteen Thousand Rupees only/-", 1800000),
    ("Rupees One Lakh Fifty only", 10005000),
    ("Rupees Three Thousand and Eighty Only", 308000),
    ("Rupees Ninety Thousnd only", 0),
    ("Vegetarian food only, two hundred plates", 0),
])
def test_total_is_read_from_words_when_digits_are_unusable(words: str, paise: int):
    # An upside-down photo is read bottom-up: serial numbers land next to the "Total" label
    lines = ["Total", "22", "10", "SI NO", words, "Date:31/03/2026"]
    assert parse_receipt_lines(lines).amount_paise == paise


def test_a_total_wrapped_over_two_lines_is_not_guessed_from_half_of_it():
    lines = ["Total", "22", "10", "Rupees One Lakh Twenty", "Five Thousand Rupees Only"]
    assert parse_receipt_lines(lines).amount_paise == 0


def test_parse_receipt_lines_extracts_total_date_vendor():
    sv = parse_receipt_lines(SV_SERVICES_LINES)
    assert sv.amount_paise == 43_000_00
    assert sv.txn_date == "2026-02-01"
    assert "SERVICES" in sv.vendor.upper()

    sk = parse_receipt_lines(SK_SECURITY_LINES)
    assert sk.amount_paise == 3_23_123_00  # Total Payable beats line items
    assert sk.txn_date == "2026-01-30"
    assert "SECURITY" in sk.vendor.upper()


def test_payment_screen_with_one_currency_amount_is_read():
    assert parse_receipt_lines(["Paid to Mobile", "₹891.75", "Date 05/04/2026"]).amount_paise == 89175


def test_quantity_total_does_not_override_single_payable_currency():
    result = parse_receipt_lines(["Water delivery", "Total 55 loads", "₹97,050", "Phone 9999999999"])
    assert result.amount_paise == 9705000


def test_conflicting_total_candidates_are_left_unpriced():
    result = parse_receipt_lines(["Handwritten receipt", "Total", "3,870", "23,17,600"])
    assert result.amount_paise == 0


def test_total_line_that_also_carries_a_date_still_yields_the_amount():
    """Regression: a date on the total line used to wipe out every number on it."""
    res = parse_receipt_lines(["ACME PLUMBING WORKS", "Grand Total 43,000 Dt. 01/04/2026"])
    assert res.amount_paise == 43_000_00
    assert res.txn_date == "2026-04-01"


def test_subtotal_words_and_quantity_lines_never_win_over_the_payable_total():
    assert parse_receipt_lines(
        ["BRIGHT ELECTRICALS", "Sub Total 10,000", "CGST 900", "SGST 900", "Total 11,800"]
    ).amount_paise == 11_800_00
    assert parse_receipt_lines(
        ["CLEAN CORP", "Total Amount in Words: Eleven Thousand", "SAC CODE:998729", "Grand Total", "11,800"]
    ).amount_paise == 11_800_00
    assert parse_receipt_lines(
        ["DELTA SUPPLIES", "Total Qty 12", "Net Payable 5,400"]
    ).amount_paise == 5_400_00


def test_amount_takes_the_first_money_figure_after_the_label_not_the_largest():
    # "1" is a serial/qty column; the payable figure follows it on the same line.
    assert parse_receipt_lines(["EAGLE SECURITY", "Total Payable 1 98,000"]).amount_paise == 98_000_00


def test_rs_prefix_without_space_does_not_drop_the_leading_digit():
    """Regression: 'Total Rs.5,400' used to read as Rs.400 (the 5 was rejected after the dot)."""
    assert parse_receipt_lines(["ACME", "Total Rs.5,400"]).amount_paise == 5_400_00
    assert parse_receipt_lines(["ACME", "Grand Total Rs.12,500.50"]).amount_paise == 12_500_50
    # decimals must still not be split into a second number
    assert parse_receipt_lines(["ACME", "Total 5400.50"]).amount_paise == 5_400_50


def test_unreadable_receipt_degrades_to_zero_without_raising():
    res = parse_receipt_lines(["%%%", "   ", "###"])
    assert res.amount_paise == 0 and res.txn_date == "" and res.invoice_no == ""


def _box(text, cx, cy, h=20.0):
    return {"t": text, "cx": cx, "cy": cy, "h": h, "s": 1.0, "placed": True}


def test_amount_above_label_in_a_skewed_photo_is_found_by_geometry():
    """Regression: on a rotated photo the figure sits ABOVE 'Grand Total' and list order misses it."""
    items = [_box("43,000", 775, 244), _box("Grand Total", 775, 324), _box("To", 421, 786)]
    lines = ["Amouunut", "Grand Total", "To", "43,000"]  # scrambled reading order: nothing after the label
    assert parse_receipt_lines(lines, items).amount_paise == 43_000_00
    # without geometry the same lines yield nothing - the fallback is what recovers it
    assert parse_receipt_lines(["Grand Total", "To"]).amount_paise == 0


def test_geometry_prefers_stronger_label_and_ignores_distant_numbers():
    items = [
        _box("Total", 100, 100), _box("1,000", 140, 100),            # weak label, near
        _box("Grand Total", 100, 400), _box("5,000", 140, 400),      # strong label, near
        _box("Ph 9999999999", 100, 900),                              # far away: must not count
    ]
    assert parse_receipt_lines([i["t"] for i in items], items).amount_paise == 5_000_00
    # the figure is >3 text-heights away AND >2 lines later, so neither parser may claim it
    far = [_box("Grand Total", 100, 100), _box("To", 100, 140), _box("Date", 100, 180),
           _box("Sign", 100, 220), _box("5,000", 100, 2000)]
    assert parse_receipt_lines([i["t"] for i in far], far).amount_paise == 0


def test_absurd_amounts_are_dropped_not_stored():
    huge = parse_receipt_lines(["ACME", "Grand Total 8,42,41,00,00,000"])
    assert huge.amount_paise == 0 or huge.amount_paise <= MAX_PLAUSIBLE_PAISE


def _seed(tmp_path: Path):
    conn = init_db(tmp_path / "ocr.db")
    conn.execute(
        "INSERT INTO societies (name, financial_year, workspace_dir) VALUES ('Example', 'FY 2025-26', ?)",
        (str(tmp_path),),
    )
    soc_id = conn.execute("SELECT id FROM societies").fetchone()[0]
    # Feb 2026: NO bank statement at all; register rows only
    exp_rows = [
        (37, "2026-02-01", "Example Power", "Utilities", "Diesel", 3_547_600, "NEFT"),
        (38, "2026-02-03", "Example Services", "Utilities", "STP Maintenance", 4_300_000, "NEFT"),
        (39, "2026-02-07", "Market Shop", "Administrative", "Notebook", 62_300, "Credit Card"),
        (40, "2026-02-09", "Sample Counsel", "Administrative", "Advance", 2_600_000, "NEFT"),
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
        ("photo_002.jpg", "IMAGE_OCR", 4_300_000, "EXAMPLE SERVICES", "2026-02-01", "EXAMPLE SERVICES Grand Total 43,000"),
        # OCR'd Market Shop invoice photo for the credit-card swipe
        ("photo_003.jpg", "IMAGE_OCR", 62_300, "market shop", "2026-02-07", "market shop Tax Invoice Total 623.00"),
        # OCR'd photo with same amount as lawyer but unrelated vendor & far date -> must NOT link
        ("photo_004.jpg", "IMAGE_OCR", 2_600_000, "Other Vendor", "2025-11-01", "Other Vendor Total 26000"),
        # Unread photo -> never linked
        ("photo_005.jpg", "VISUAL_ONLY", 0, "", "", ""),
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
    assert linked["Example Services"] == "photo_002.jpg"
    assert linked["Market Shop"] == "photo_003.jpg"
    assert "Sample Counsel" not in linked  # same amount, wrong vendor, far date -> human verifies
    assert "Example Power" not in linked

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
        "INSERT INTO societies (name, financial_year, workspace_dir) VALUES ('Example', 'FY 2026-27', ?)",
        (str(tmp_path),),
    )
    soc_id = conn.execute("SELECT id FROM societies").fetchone()[0]
    bills = tmp_path / "All Bills"
    (bills / "February").mkdir(parents=True)
    (bills / "February" / "photo_1_y.jpg").write_bytes(b"fake-jpeg-bytes")

    calls = []

    def fake_ocr(path):
        calls.append(path)
        return OcrResult(raw_text="EXAMPLE SERVICES Grand Total 43,000", amount_paise=4_300_000,
                         txn_date="2026-02-01", vendor="EXAMPLE SERVICES")

    monkeypatch.setattr(bills_scanner, "ocr_image", fake_ocr)

    res = scan_bills_folder(conn, soc_id, bills, fy_start_year=2026)
    assert res.images_ocred == 1
    row = conn.execute("SELECT month_key, ocr_confidence, ocr_amount_paise, ocr_vendor FROM vouchers").fetchone()
    assert tuple(row) == ("2027-02", "IMAGE_OCR", 4_300_000, "EXAMPLE SERVICES")

    # User renames the folder with an explicit year -> same bill moves to Feb 2026, OCR not repeated
    (bills / "February").rename(bills / "February 2026")
    res2 = scan_bills_folder(conn, soc_id, bills, fy_start_year=2026)
    assert res2.images_ocred == 0 and len(calls) == 1
    row = conn.execute("SELECT month_key, voucher_code, ocr_confidence, file_path FROM vouchers").fetchone()
    assert row["month_key"] == "2026-02"
    assert row["voucher_code"].startswith("VCH-2026-02-")
    assert row["ocr_confidence"] == "IMAGE_OCR"
    assert "February 2026" in row["file_path"]


def _open_workspace_with_one_photo(tmp_path: Path):
    from fastapi.testclient import TestClient

    from rwa_audit.api.app import create_app

    ws = tmp_path / "ws"
    month_dir = ws / "All Bills" / "April"
    month_dir.mkdir(parents=True)
    (month_dir / "photo_001.jpg").write_bytes(b"\xff\xd8\xff\xe0testjpg")
    (ws / "Expense_tracker_2026.csv").write_text(
        "date,Month,Quarter,Category,Subcategory,Description,Amount,Payment Method,Vendor Name,Receipt Number,Approved By\n"
        "2026-04-05,April,Q2,Utilities,Diesel,Generator Diesel,35476,NEFT,Example Power,,\n",
        encoding="utf-8",
    )
    client = TestClient(create_app(data_dir=tmp_path / "appdata"))
    soc_id = client.post(
        "/workspaces/open",
        json={"workspace_dir": str(ws), "society_name": "S", "financial_year": "FY 2026-27",
              "opening_petty_cash_inr": 0},
    ).json()["society_id"]
    assert client.post(f"/workspaces/{soc_id}/import", json={}).status_code == 200
    vid = client.get(f"/workspaces/{soc_id}/months/2026-04").json()["vouchers"][0]["id"]
    return client, soc_id, vid


def test_manual_correction_is_stored_locked_and_survives_a_rescan(tmp_path: Path):
    client, soc_id, vid = _open_workspace_with_one_photo(tmp_path)

    r = client.patch(f"/workspaces/{soc_id}/vouchers/{vid}",
                     json={"amount_inr": "35,476", "vendor": "Example Power", "date": "2026-04-05"})
    assert r.status_code == 200, r.text
    got = r.json()["voucher"]
    assert (got["ocr_amount_paise"], got["ocr_vendor"], got["ocr_date"], got["ocr_confidence"]) == (
        35_476_00, "Example Power", "2026-04-05", "MANUAL")

    # Re-importing re-scans the folder: the human-entered values must not be clobbered
    assert client.post(f"/workspaces/{soc_id}/import", json={}).status_code == 200
    v = client.get(f"/workspaces/{soc_id}/months/2026-04").json()["vouchers"][0]
    assert (v["ocr_amount_paise"], v["ocr_vendor"], v["ocr_confidence"]) == (35_476_00, "Example Power", "MANUAL")


def test_manual_correction_rejects_bad_input_and_unknown_vouchers(tmp_path: Path):
    client, soc_id, vid = _open_workspace_with_one_photo(tmp_path)
    url = f"/workspaces/{soc_id}/vouchers/{vid}"
    assert client.patch(url, json={"amount_inr": "abc"}).status_code == 400
    assert client.patch(url, json={"amount_inr": "99999999999"}).status_code == 400  # > Rs 1 crore
    assert client.patch(url, json={"date": "05/04/2026"}).status_code == 400
    assert client.patch(url, json={}).status_code == 400
    assert client.patch(f"/workspaces/{soc_id}/vouchers/999999", json={"vendor": "x"}).status_code == 404
    # nothing above may have changed the voucher or locked it
    v = client.get(f"/workspaces/{soc_id}/months/2026-04").json()["vouchers"][0]
    assert v["ocr_confidence"] != "MANUAL"


def test_health_reports_whether_ocr_is_installed(tmp_path: Path):
    from fastapi.testclient import TestClient

    from rwa_audit.api.app import create_app
    from rwa_audit.parsers.ocr import ocr_installed

    body = TestClient(create_app(data_dir=tmp_path / "appdata")).get("/health").json()
    assert body["status"] == "ok"
    assert body["ocr"] == ("installed" if ocr_installed() else "missing")


def test_pdf_password_is_session_only_and_reused_until_restart(tmp_path: Path, caplog):
    from fastapi.testclient import TestClient
    from pdf_fixture import TEST_PDF_PASSWORD, create_protected_statement
    from rwa_audit.api.app import create_app

    client, soc_id, _vid = _open_workspace_with_one_photo(tmp_path)
    month_dir = tmp_path / "ws" / "All Bills" / "April"
    protected = month_dir / "card_a.pdf"
    create_protected_statement(protected)
    url = f"/workspaces/{soc_id}/import"

    first = client.post(url, json={}).json()
    assert len(first["password_required_files"]) == 1

    wrong = client.post(url, json={"pdf_passwords": {str(protected): "wrong-fixture-password"}}).json()
    assert len(wrong["password_required_files"]) == 1

    ok = client.post(url, json={"pdf_passwords": {str(protected): TEST_PDF_PASSWORD}}).json()
    assert ok["password_required_files"] == []
    assert client.post(url, json={}).json()["password_required_files"] == []

    db_path = tmp_path / "appdata" / "rwa_audit.db"
    db = init_db(db_path)
    assert db.execute("SELECT COUNT(*) FROM pdf_passwords WHERE society_id = ?", (soc_id,)).fetchone()[0] == 0
    assert db.execute("SELECT COUNT(*) FROM credit_card_items WHERE society_id = ?", (soc_id,)).fetchone()[0] == 1
    db.close()
    assert TEST_PDF_PASSWORD.encode() not in db_path.read_bytes()
    assert TEST_PDF_PASSWORD not in caplog.text
    restarted = TestClient(create_app(data_dir=tmp_path / "appdata"))
    assert len(restarted.post(url, json={}).json()["password_required_files"]) == 1


def test_reread_unlocked_pdf_uses_session_password_and_requires_it_after_restart(tmp_path: Path, monkeypatch):
    import pdfplumber
    from fastapi.testclient import TestClient
    from pdfminer.pdfdocument import PDFPasswordIncorrect
    from pdfplumber.utils.exceptions import PdfminerException
    from pdf_fixture import TEST_PDF_PASSWORD, create_protected_statement
    from rwa_audit.api.app import create_app
    from rwa_audit.parsers.ocr import OcrResult

    client, society, _ = _open_workspace_with_one_photo(tmp_path)
    protected = tmp_path / "ws" / "All Bills" / "April" / "card.pdf"
    create_protected_statement(protected)
    assert client.post(f"/workspaces/{society}/import", json={
        "pdf_passwords": {str(protected): TEST_PDF_PASSWORD}
    }).status_code == 200
    vouchers = client.get(f"/workspaces/{society}/months/2026-04").json()["vouchers"]
    voucher = next(v for v in vouchers if v["file_name"] == "card.pdf")
    monkeypatch.setattr("rwa_audit.api.app.ocr_available", lambda: True)

    def read_pdf(path, password=None, *, raise_on_error=False):
        try:
            with pdfplumber.open(path, password=password or "") as pdf:
                assert len(pdf.pages) == 1
        except (PDFPasswordIncorrect, PdfminerException):
            return None
        return OcrResult(raw_text="Total 42", amount_paise=4200)

    monkeypatch.setattr("rwa_audit.api.app.ocr_pdf_first_page", read_pdf)
    url = f"/workspaces/{society}/vouchers/{voucher['id']}/reread"
    assert client.post(url).json()["outcome"] == "updated"
    restarted = TestClient(create_app(data_dir=tmp_path / "appdata"))
    assert restarted.post(url).status_code == 423


def test_reread_reports_pdf_damaged_after_import(tmp_path: Path, monkeypatch):
    from pdf_fixture import TEST_PDF_PASSWORD, create_protected_statement

    client, society, _ = _open_workspace_with_one_photo(tmp_path)
    protected = tmp_path / "ws" / "All Bills" / "April" / "card.pdf"
    create_protected_statement(protected)
    assert client.post(f"/workspaces/{society}/import", json={
        "pdf_passwords": {str(protected): TEST_PDF_PASSWORD}
    }).status_code == 200
    vouchers = client.get(f"/workspaces/{society}/months/2026-04").json()["vouchers"]
    voucher = next(v for v in vouchers if v["file_name"] == "card.pdf")
    protected.write_bytes(b"damaged synthetic PDF")
    monkeypatch.setattr("rwa_audit.api.app.ocr_available", lambda: True)
    response = client.post(f"/workspaces/{society}/vouchers/{voucher['id']}/reread")
    assert response.status_code == 422
    assert "damaged or unsupported" in response.json()["detail"].lower()


def test_one_bill_can_vouch_two_expenses_paid_in_two_bank_debits(tmp_path: Path):
    client, soc_id, vid = _open_workspace_with_one_photo(tmp_path)
    (tmp_path / "ws" / "Expense_tracker_2026.csv").write_text(
        "date,Month,Quarter,Category,Subcategory,Description,Amount,Payment Method,Vendor Name,Receipt Number,Approved By\n"
        "2026-04-02,April,Q1,Security,CCTV,Advance for camera,10000,NEFT,Example Security Service,,\n"
        "2026-04-05,April,Q1,Security,CCTV,Payment for CCTV,26500,NEFT,Example Security Service,,\n",
        encoding="utf-8",
    )
    assert client.post(f"/workspaces/{soc_id}/import", json={}).status_code == 200
    detail = client.get(f"/workspaces/{soc_id}/months/2026-04").json()
    exps = [e for e in detail["unmatched_expenses"] if e["vendor_name"] == "Example Security Service"]
    assert len(exps) == 2
    for e in exps:
        r = client.post(f"/workspaces/{soc_id}/overrides", json={
            "month_key": "2026-04", "target_type": "EXPENSE_VOUCHER", "target_id": e["id"],
            "resolution_type": "VOUCHED", "linked_id": vid, "note": "one invoice, two payments"})
        assert r.status_code == 200, r.text
    detail = client.get(f"/workspaces/{soc_id}/months/2026-04").json()
    after = {e["id"]: e for e in detail["unmatched_expenses"]}
    assert all(after[e["id"]]["voucher_id"] == vid for e in exps)
    assert next(v for v in detail["vouchers"] if v["id"] == vid)["linked_count"] == 2
    # re-reconciling keeps both links
    client.post(f"/workspaces/{soc_id}/months/2026-04/reconcile")
    detail = client.get(f"/workspaces/{soc_id}/months/2026-04").json()
    assert all({x["id"]: x for x in detail["unmatched_expenses"]}[e["id"]]["voucher_id"] == vid for e in exps)
