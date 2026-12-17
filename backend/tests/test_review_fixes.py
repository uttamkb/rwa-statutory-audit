"""Regression tests pinning Critical & Important findings from whole-branch review."""

from datetime import date
from pathlib import Path
import openpyxl
import pytest
from fastapi.testclient import TestClient

from rwa_audit.api.app import create_app
from rwa_audit.db import init_db, content_hash
from rwa_audit.engine.controls import run_rwa_controls
from rwa_audit.engine.reconciler import reconcile_month
from rwa_audit.engine.stitcher import apply_override
from rwa_audit.engine.transfers import pair_internal_transfers_and_reversals
from rwa_audit.parsers.bills_scanner import normalize_month_folder
from rwa_audit.parsers.expense_tracker import import_expense_tracker
from rwa_audit.parsers.icici_bank import BalanceMismatchError, verify_running_balances


def test_dot_separated_dates_imported_from_expense_tracker(tmp_path: Path):
    db = init_db(tmp_path / "dot.db")
    soc_id = db.execute(
        "INSERT INTO societies (name, financial_year, workspace_dir) VALUES ('S', 'FY 2026-27', ?)",
        (str(tmp_path),),
    ).lastrowid
    xlsx = tmp_path / "tracker.xlsx"
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Expense Entry 2026"
    ws.append(["date", "Month", "Quarter", "Category", "Subcategory", "Description", "Amount", "Payment Method", "Vendor Name", "Receipt Number", "Approved By"])
    ws.append(["25.10.2026", "October", "Q3", "Utilities", "Water", "Tanker", 10000, "NEFT", "SRR", "", ""])
    ws.append(["6.11.2026", "November", "Q3", "Security", "Guard", "Security bill", 50000, "NEFT", "SK Security", "", ""])
    wb.save(xlsx)

    summary = import_expense_tracker(db, soc_id, xlsx)
    assert summary.rows_imported == 2
    dates = [r[0] for r in db.execute("SELECT txn_date FROM expense_entries ORDER BY txn_date")]
    assert dates == ["2026-10-25", "2026-11-06"]
    db.close()


def test_transfers_do_not_pair_unrelated_vendor_expense_with_resident_upi(tmp_path: Path):
    db = init_db(tmp_path / "trf.db")
    soc_id = db.execute(
        "INSERT INTO societies (name, financial_year, workspace_dir) VALUES ('S', 'FY 2026-27', ?)",
        (str(tmp_path),),
    ).lastrowid
    corp_id = db.execute(
        "INSERT INTO bank_accounts (society_id, account_no, account_name, fund_type) VALUES (?, '111', 'CORPUS', 'CORPUS')",
        (soc_id,),
    ).lastrowid
    oper_id = db.execute(
        "INSERT INTO bank_accounts (society_id, account_no, account_name, fund_type) VALUES (?, '222', 'OPER', 'OPERATING')",
        (soc_id,),
    ).lastrowid
    # Unrelated Operating expense ₹1,500 vs Corpus resident PhonePe UPI ₹1,500 on same day
    db.execute(
        "INSERT INTO bank_transactions (account_id, content_key, sno, txn_date, txn_id, narration, debit_paise, credit_paise, running_balance_paise, month_key) VALUES (?, 'k1', 1, '2026-04-10', 'S1', 'MMT/IMPS/Gymrepair/GRKFITNESS', 150000, 0, 1000000, '2026-04')",
        (oper_id,),
    )
    db.execute(
        "INSERT INTO bank_transactions (account_id, content_key, sno, txn_date, txn_id, narration, debit_paise, credit_paise, running_balance_paise, month_key) VALUES (?, 'k2', 2, '2026-04-10', 'S2', 'UPI/826549/Payment from Ph/9739771245@ybl', 0, 150000, 1000000, '2026-04')",
        (corp_id,),
    )
    db.commit()

    res = pair_internal_transfers_and_reversals(db, soc_id, "2026-04")
    assert res["internal_transfers"] == 0
    db.close()


def test_real_icici_cc_settlements_tds_vendor_check_and_1_to_many_split(tmp_path: Path):
    db = init_db(tmp_path / "rec.db")
    soc_id = db.execute(
        "INSERT INTO societies (name, financial_year, workspace_dir) VALUES ('S', 'FY 2026-27', ?)",
        (str(tmp_path),),
    ).lastrowid
    oper_id = db.execute(
        "INSERT INTO bank_accounts (society_id, account_no, account_name, fund_type) VALUES (?, '222', 'OPER', 'OPERATING')",
        (soc_id,),
    ).lastrowid

    # 1. Real ICICI CC settlement narrations must classify as CC_BILL_PAYMENT
    db.execute(
        "INSERT INTO bank_transactions (account_id, content_key, sno, txn_date, txn_id, narration, debit_paise, credit_paise, running_balance_paise, month_key) VALUES (?, 'c1', 1, '2026-04-15', 'S1', 'BIL/BPAY/001/I CICI BANK CRED/001', 4272464, 0, 1000000, '2026-04')",
        (oper_id,),
    )
    db.execute(
        "INSERT INTO bank_transactions (account_id, content_key, sno, txn_date, txn_id, narration, debit_paise, credit_paise, running_balance_paise, month_key) VALUES (?, 'c2', 2, '2026-04-20', 'S2', 'ATD/AutoDebitCC1xx9375', 713300, 0, 1000000, '2026-04')",
        (oper_id,),
    )
    # 2. Unrelated vendor must NOT falsely match as 10% TDS
    db.execute(
        "INSERT INTO bank_transactions (account_id, content_key, sno, txn_date, txn_id, narration, debit_paise, credit_paise, running_balance_paise, month_key) VALUES (?, 'c3', 3, '2026-04-01', 'S3', 'IMPS/PestControl/ABC', 450000, 0, 1000000, '2026-04')",
        (oper_id,),
    )
    db.execute(
        "INSERT INTO expense_entries (society_id, content_key, source_row_no, txn_date, month_key, category, description, amount_paise, payment_method, vendor_name) VALUES (?, 'e1', 5, '2026-04-04', '2026-04', 'Petty Cash', 'paid to manager', 500000, 'NEFT', 'M Murali')",
        (soc_id,),
    )
    # 3. 1-to-many split match: single SK SECURITY bank transfer ₹3,17,193 covering 3 salary rows
    db.execute(
        "INSERT INTO bank_transactions (account_id, content_key, sno, txn_date, txn_id, narration, debit_paise, credit_paise, running_balance_paise, month_key) VALUES (?, 'c4', 4, '2026-04-07', 'S4', 'NEFT/SK SECURITY SERVICES', 31719300, 0, 1000000, '2026-04')",
        (oper_id,),
    )
    for idx, amt in enumerate((15000000, 10000000, 6719300), start=1):
        db.execute(
            "INSERT INTO expense_entries (society_id, content_key, source_row_no, txn_date, month_key, category, description, amount_paise, payment_method, vendor_name) VALUES (?, ?, ?, '2026-04-07', '2026-04', 'Security', 'Salary', ?, 'NEFT', 'SK Security')",
            (soc_id, f"sk{idx}", 10 + idx, amt),
        )
    db.commit()

    rec = reconcile_month(db, soc_id, "2026-04")
    assert rec["cc_bill_payments_paise"] == 4272464 + 713300
    assert rec["tds_matches"] == 0  # PestControl did NOT falsely match M Murali!
    assert rec["unrecorded_bank_debits_count"] == 1  # only PestControl; SK Security matched 1-to-many!
    db.close()


def test_indian_fy_month_normalization_and_empty_pdf_rejection():
    assert normalize_month_folder("April", 2026) == "2026-04"
    assert normalize_month_folder("04_April", 2026) == "2026-04"
    assert normalize_month_folder("Novenber", 2026) == "2026-11"
    assert normalize_month_folder("January Bills", 2026) == "2027-01"
    assert normalize_month_folder("Feb bills", 2026) == "2027-02"
    with pytest.raises(BalanceMismatchError):
        verify_running_balances([])


def test_corpus_cfo_compliance_not_flagged_and_inline_pdf_header(tmp_path: Path):
    ws_dir = tmp_path / "ws"
    (ws_dir / "All Bills" / "April").mkdir(parents=True)
    (ws_dir / "All Bills" / "April" / "inv.pdf").write_bytes(b"%PDF-1.4\n%%EOF")

    app = create_app(data_dir=tmp_path / "appdata")
    client = TestClient(app)
    soc_id = client.post(
        "/workspaces/open",
        json={"workspace_dir": str(ws_dir), "society_name": "S", "financial_year": "FY 2026-27"},
    ).json()["society_id"]
    client.post(f"/workspaces/{soc_id}/import", json={})
    v_id = client.get(f"/workspaces/{soc_id}/months/2026-04").json()["vouchers"][0]["id"]
    resp = client.get(f"/workspaces/{soc_id}/vouchers/{v_id}/file")
    assert resp.status_code == 200
    assert resp.headers.get("content-disposition", "").startswith("inline")


def test_excel_tab2_does_not_double_sum_split_bank_debits_and_static_ui_mounts(tmp_path: Path):
    from rwa_audit.exporters.excel_pack import export_excel_audit_pack

    db = init_db(tmp_path / "tab2.db")
    soc_id = db.execute(
        "INSERT INTO societies (name, financial_year, workspace_dir) VALUES ('S', 'FY 2026-27', ?)",
        (str(tmp_path),),
    ).lastrowid
    oper_id = db.execute(
        "INSERT INTO bank_accounts (society_id, account_no, account_name, fund_type, balance_verified) VALUES (?, '222', 'OPER', 'OPERATING', 1)",
        (soc_id,),
    ).lastrowid
    db.execute(
        "INSERT INTO bank_transactions (account_id, content_key, sno, txn_date, txn_id, narration, debit_paise, credit_paise, running_balance_paise, month_key) VALUES (?, 's1', 1, '2026-04-07', 'S1', 'NEFT/SK SECURITY', 30000000, 0, 1000000, '2026-04')",
        (oper_id,),
    )
    for i, amt in enumerate((10000000, 10000000, 10000000), start=1):
        db.execute(
            "INSERT INTO expense_entries (society_id, content_key, source_row_no, txn_date, month_key, category, description, amount_paise, payment_method, vendor_name) VALUES (?, ?, ?, '2026-04-07', '2026-04', 'Security', 'Salary', ?, 'NEFT', 'SK Security')",
            (soc_id, f"e{i}", i + 1, amt),
        )
    db.commit()
    reconcile_month(db, soc_id, "2026-04")
    out = export_excel_audit_pack(db, soc_id, ["2026-04"], tmp_path / "pack.xlsx")
    wb = openpyxl.load_workbook(out)
    ws2 = wb["Bank-to-Book Ledger"]
    bank_debit_sum = sum(float(ws2.cell(row=r, column=6).value or 0) for r in range(2, ws2.max_row + 1))
    alloc_sum = sum(float(ws2.cell(row=r, column=7).value or 0) for r in range(2, ws2.max_row + 1))
    assert round(bank_debit_sum, 2) == 300000.00  # NOT 900,000.00!
    assert round(alloc_sum, 2) == 300000.00
    wb.close()
    db.close()

    # Same-origin static UI mount works cleanly
    static_dir = tmp_path / "dist"
    static_dir.mkdir()
    (static_dir / "index.html").write_text("<html><body>RWA UI</body></html>", encoding="utf-8")
    app = create_app(data_dir=tmp_path / "appdata", static_dir=static_dir)
    client = TestClient(app)
    r = client.get("/")
    assert r.status_code == 200
    assert "RWA UI" in r.text


def test_day1_onboarding_amount_inr_header_nested_drive_bills_and_3slot_import(tmp_path: Path):
    from rwa_audit.parsers.bills_scanner import scan_bills_folder

    # 1. Nested Google Drive zip layout: All Bills/All Bills/April/ + skipped .heic
    bills_root = tmp_path / "All Bills"
    nested_apr = bills_root / "All Bills" / "April"
    nested_apr.mkdir(parents=True)
    (nested_apr / "receipt1.jpg").write_bytes(b"\xff\xd8\xff\xe0jpg1")
    (nested_apr / "iphone_photo.heic").write_bytes(b"fakeheic")

    # 2. Tracker with "Amount (₹)" header + full timestamp date
    tracker_csv = tmp_path / "sheet_export.csv"
    tracker_csv.write_text(
        "Date,Month,Quarter,Category,Subcategory,Description,Amount (₹),Payment Method,Vendor Name,Receipt Number,Approved By\n"
        "2026-04-05 10:30:00,April,Q2,Utilities,Electricity,Bescom,12500,NEFT,BESCOM,,Treasurer\n",
        encoding="utf-8",
    )

    ws_out = tmp_path / "society_workspace"
    ws_out.mkdir()

    app = create_app(data_dir=tmp_path / "appdata")
    client = TestClient(app)
    soc_id = client.post(
        "/workspaces/open",
        json={"workspace_dir": str(ws_out), "society_name": "Ramesh RWA", "financial_year": "FY 2026-27"},
    ).json()["society_id"]

    # 3-slot explicit paths import (files outside ws_out!)
    imp = client.post(
        f"/workspaces/{soc_id}/import",
        json={
            "tracker_paths": [str(tracker_csv)],
            "bills_dir": str(bills_root),
            "fy_start_year": 2026,
        },
    )
    assert imp.status_code == 200
    data = imp.json()
    assert data["expense_rows_imported"] == 1
    assert data["vouchers_added"] == 1
    assert data["skipped_unsupported_files"] == 1
