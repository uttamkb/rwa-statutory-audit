"""Tests for year-aware bill folders, offline receipt OCR parsing, and vouching every register row."""

from __future__ import annotations

from pathlib import Path

from rwa_audit.db import content_hash, init_db
from rwa_audit.engine.reconciler import reconcile_month
from rwa_audit.parsers import bills_scanner
from rwa_audit.parsers.bills_scanner import normalize_month_folder, scan_bills_folder
from rwa_audit.parsers.ocr import MAX_PLAUSIBLE_PAISE, OcrResult, parse_receipt_lines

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


def test_total_line_that_also_carries_a_date_still_yields_the_amount():
    """Regression: a date on the total line used to wipe out every number on it."""
    res = parse_receipt_lines(["ACME PLUMBING WORKS", "Grand Total 42,000 Dt. 01/04/2026"])
    assert res.amount_paise == 42_000_00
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
    items = [_box("42,000", 775, 244), _box("Grand Total", 775, 324), _box("To", 421, 786)]
    lines = ["Amouunut", "Grand Total", "To", "42,000"]  # scrambled reading order: nothing after the label
    assert parse_receipt_lines(lines, items).amount_paise == 42_000_00
    # without geometry the same lines yield nothing - the fallback is what recovers it
    assert parse_receipt_lines(["Grand Total", "To"]).amount_paise == 0


def test_geometry_prefers_stronger_label_and_ignores_distant_numbers():
    items = [
        _box("Total", 100, 100), _box("1,000", 140, 100),            # weak label, near
        _box("Grand Total", 100, 400), _box("5,000", 140, 400),      # strong label, near
        _box("Ph 9900377329", 100, 900),                              # far away: must not count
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


def _open_workspace_with_one_photo(tmp_path: Path):
    from fastapi.testclient import TestClient

    from rwa_audit.api.app import create_app

    ws = tmp_path / "ws"
    month_dir = ws / "All Bills" / "April"
    month_dir.mkdir(parents=True)
    (month_dir / "photo_001.jpg").write_bytes(b"\xff\xd8\xff\xe0testjpg")
    (ws / "Expense_tracker_2026.csv").write_text(
        "date,Month,Quarter,Category,Subcategory,Description,Amount,Payment Method,Vendor Name,Receipt Number,Approved By\n"
        "2026-04-05,April,Q2,Utilities,Diesel,Generator Diesel,36396,NEFT,Surya Power,,\n",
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
                     json={"amount_inr": "36,396", "vendor": "Surya Power", "date": "2026-04-05"})
    assert r.status_code == 200, r.text
    got = r.json()["voucher"]
    assert (got["ocr_amount_paise"], got["ocr_vendor"], got["ocr_date"], got["ocr_confidence"]) == (
        36_396_00, "Surya Power", "2026-04-05", "MANUAL")

    # Re-importing re-scans the folder: the human-entered values must not be clobbered
    assert client.post(f"/workspaces/{soc_id}/import", json={}).status_code == 200
    v = client.get(f"/workspaces/{soc_id}/months/2026-04").json()["vouchers"][0]
    assert (v["ocr_amount_paise"], v["ocr_vendor"], v["ocr_confidence"]) == (36_396_00, "Surya Power", "MANUAL")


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


def test_pdf_password_is_saved_once_unlocked_and_reused(tmp_path: Path, monkeypatch):
    from rwa_audit.parsers import bills_scanner

    client, soc_id, _vid = _open_workspace_with_one_photo(tmp_path)
    month_dir = tmp_path / "ws" / "All Bills" / "April"
    (month_dir / "card_a.pdf").write_bytes(b"%PDF-1.4 a")
    (month_dir / "card_b.pdf").write_bytes(b"%PDF-1.4 b")

    def fake_hints(path, password=None):
        if password != "secret":
            return {"password_required": True, "is_cc_statement": False, "raw_text": ""}
        return {"password_required": False, "is_cc_statement": False, "raw_text": "unlocked text",
                "invoice_no": "", "amount_paise": 0, "vendor": "", "txn_date": ""}

    monkeypatch.setattr(bills_scanner, "extract_pdf_hints", fake_hints)
    url = f"/workspaces/{soc_id}/import"

    first = client.post(url, json={}).json()
    assert len(first["password_required_files"]) == 2

    wrong = client.post(url, json={"pdf_passwords": {str(month_dir / "card_a.pdf"): "nope"}}).json()
    assert len(wrong["password_required_files"]) == 2  # a wrong password is not saved

    ok = client.post(url, json={"pdf_passwords": {str(month_dir / "card_a.pdf"): "secret"}}).json()
    assert ok["password_required_files"] == []  # card_b shares the same password

    again = client.post(url, json={}).json()  # nothing typed: the saved password is reused
    assert again["password_required_files"] == []


def test_one_bill_can_vouch_two_expenses_paid_in_two_bank_debits(tmp_path: Path):
    client, soc_id, vid = _open_workspace_with_one_photo(tmp_path)
    (tmp_path / "ws" / "Expense_tracker_2026.csv").write_text(
        "date,Month,Quarter,Category,Subcategory,Description,Amount,Payment Method,Vendor Name,Receipt Number,Approved By\n"
        "2026-04-02,April,Q1,Security,CCTV,Advance for camera,10000,NEFT,AS Security Solution,,\n"
        "2026-04-05,April,Q1,Security,CCTV,Payment for CCTV,26500,NEFT,AS Security Solution,,\n",
        encoding="utf-8",
    )
    assert client.post(f"/workspaces/{soc_id}/import", json={}).status_code == 200
    detail = client.get(f"/workspaces/{soc_id}/months/2026-04").json()
    exps = [e for e in detail["unmatched_expenses"] if e["vendor_name"] == "AS Security Solution"]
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
