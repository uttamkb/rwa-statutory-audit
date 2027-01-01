from pathlib import Path
import hashlib
from unittest.mock import patch
import openpyxl
import pytest
from fastapi.testclient import TestClient

from helpers import add_bank_txn, add_expense, findings_workspace, seed_society
from rwa_audit.api.app import create_app
from rwa_audit.db import init_db
from rwa_audit.engine.controls import run_rwa_controls
from rwa_audit.parsers.ocr import OcrResult


def test_month_reconcile_reruns_selected_month_but_restitches_other_months(tmp_path: Path):
    from rwa_audit.engine.reconciler import reconcile_month
    from rwa_audit.engine.stitcher import run_rwa_controls

    data = tmp_path / "appdata"
    db_path = data / "rwa_audit.db"
    db = init_db(db_path)
    society, _, account = seed_society(db, tmp_path)
    add_bank_txn(db, account, "2026-04-10", "APR", "SYNTHETIC APRIL", debit_p=5000)
    may_bank = add_bank_txn(db, account, "2026-05-02", "MAY", "SYNTHETIC MAY", debit_p=10000)
    db.commit()
    db.close()
    client = TestClient(create_app(data_dir=data))
    assert client.post(f"/workspaces/{society}/reconcile-all").status_code == 200
    db = init_db(db_path)
    assert db.execute("SELECT classification FROM bank_transactions WHERE id = ?", (may_bank,)).fetchone()[0] == "UNMATCHED"
    add_expense(db, society, "2026-04-29", 10000, "Synthetic vendor", "Cross-month")
    db.commit()
    db.close()

    with patch("rwa_audit.api.app.reconcile_month", wraps=reconcile_month) as reconcile_spy, \
         patch("rwa_audit.engine.stitcher.run_rwa_controls", wraps=run_rwa_controls) as controls_spy:
        response = client.post(f"/workspaces/{society}/months/2026-04/reconcile")
    assert response.status_code == 200
    assert [call.args[2] for call in reconcile_spy.call_args_list] == ["2026-04"]
    assert {call.args[2] for call in controls_spy.call_args_list} >= {"2026-04", "2026-05"}
    db = init_db(db_path)
    assert db.execute("SELECT classification FROM bank_transactions WHERE id = ?", (may_bank,)).fetchone()[0] == "CROSS_MONTH_MATCHED"
    db.close()


def test_voucher_file_rejects_replaced_bytes(tmp_path: Path):
    data = tmp_path / "appdata"
    db = init_db(data / "rwa_audit.db")
    society, _, _ = seed_society(db, tmp_path)
    receipt = tmp_path / "receipt.jpg"
    receipt.write_bytes(b"synthetic original")
    voucher = db.execute(
        """INSERT INTO vouchers (society_id, voucher_code, month_key, file_path, file_name, file_hash)
           VALUES (?, 'receipt', '2026-04', ?, 'receipt.jpg', ?)""",
        (society, str(receipt), hashlib.sha256(receipt.read_bytes()).hexdigest()),
    ).lastrowid
    db.commit()
    db.close()
    client = TestClient(create_app(data_dir=data))
    path = f"/workspaces/{society}/vouchers/{voucher}/file"
    assert client.get(path).status_code == 200
    receipt.write_bytes(b"synthetic replacement")
    assert client.get(path).status_code == 409


def test_card_auto_receipt_details_require_all_three_fields_in_correction(tmp_path: Path):
    data = tmp_path / "appdata"
    db_path = data / "rwa_audit.db"
    db = init_db(db_path)
    society, _, _ = seed_society(db, tmp_path)
    voucher = db.execute(
        """INSERT INTO vouchers (society_id, voucher_code, month_key, file_path, file_name, file_hash,
           ocr_vendor, ocr_date, ocr_amount_paise, ocr_confidence)
           VALUES (?, 'receipt', '2026-04', '/synthetic.jpg', 'synthetic.jpg', 'synthetic',
                   'Shop', '2026-04-01', 10000, 'IMAGE_OCR')""", (society,),
    ).lastrowid
    db.commit()
    db.close()
    client = TestClient(create_app(data_dir=data))
    path = f"/workspaces/{society}/vouchers/{voucher}"
    assert client.patch(path, json={"vendor": "Shop"}).status_code == 200
    db = init_db(db_path)
    assert db.execute("SELECT card_manual_details_verified FROM vouchers WHERE id = ?", (voucher,)).fetchone()[0] == 0
    db.close()
    assert client.patch(path, json={"vendor": "Shop", "date": "2026-04-01", "amount_inr": "100"}).status_code == 200
    db = init_db(db_path)
    assert db.execute("SELECT card_manual_details_verified FROM vouchers WHERE id = ?", (voucher,)).fetchone()[0] == 1
    db.close()


def test_card_receipt_decision_refreshes_monthly_controls(tmp_path: Path):
    data = tmp_path / "appdata"
    db = init_db(data / "rwa_audit.db")
    society, _, _ = seed_society(db, tmp_path)
    expense = add_expense(db, society, "2026-04-01", 10000, "Various", "Card purchase", method="Credit Card")
    statement = db.execute(
        """INSERT INTO card_statements
           (society_id, file_hash, source_path, period_start, period_end,
            opening_paise, purchases_paise, payments_credits_paise, total_due_paise, complete)
           VALUES (?, 'statement', '/statement', '2026-04-01', '2026-04-16', 0, 10000, 0, 10000, 1)""",
        (society,),
    ).lastrowid
    line = db.execute(
        """INSERT INTO card_statement_lines
           (statement_id, source_key, page, line, txn_date, merchant, amount_paise, kind)
           VALUES (?, 'line', 1, 1, '2026-04-01', 'Shop', 10000, 'purchase')""", (statement,),
    ).lastrowid
    receipt = tmp_path / "receipt.jpg"
    receipt.write_bytes(b"synthetic receipt")
    voucher = db.execute(
        """INSERT INTO vouchers (society_id, voucher_code, month_key, file_path, file_name, file_hash)
           VALUES (?, 'receipt', '2026-04', ?, 'receipt.jpg', ?)""",
        (society, str(receipt), hashlib.sha256(receipt.read_bytes()).hexdigest()),
    ).lastrowid
    db.commit()
    db.close()
    client = TestClient(create_app(data_dir=data))
    month = f"/workspaces/{society}/months/2026-04"
    decision = f"/workspaces/{society}/card-reconciliation/decisions"
    assert client.post(f"{month}/reconcile").status_code == 200
    assert client.post(decision, json={
        "month_key": "2026-04", "action": "link_expense", "target_id": expense, "linked_ids": [line], "note": "Reviewed",
    }).status_code == 200
    findings = client.get(month).json()["findings"]
    assert any(row["area"] == "Receipt Verification (Manual Approval)" for row in findings)
    assert client.post(decision, json={
        "month_key": "2026-04", "action": "link_receipt", "target_id": line, "linked_ids": [voucher], "note": "Reviewed",
    }).status_code == 200
    findings = client.get(month).json()["findings"]
    assert not any(row["area"] == "Receipt Verification (Manual Approval)" for row in findings)
    receipt.write_bytes(b"synthetic replacement")
    assert client.get(f"{month}/card-reconciliation").status_code == 200
    findings = client.get(month).json()["findings"]
    assert any(row["area"] == "Receipt Verification (Manual Approval)" for row in findings)


def test_card_reconciliation_api_validates_workspace_and_persists_undo(tmp_path: Path):
    data = tmp_path / "appdata"
    db = init_db(data / "rwa_audit.db")
    society, _, _ = seed_society(db, tmp_path)
    other = db.execute(
        "INSERT INTO societies (name, financial_year, workspace_dir) VALUES (?, ?, ?)",
        ("Other", "FY 2026-27", str(tmp_path / "other")),
    ).lastrowid
    statement = db.execute(
        """INSERT INTO card_statements
           (society_id, file_hash, source_path, period_start, period_end,
            opening_paise, purchases_paise, payments_credits_paise, total_due_paise, complete)
           VALUES (?, 'statement', '/statement', '2026-03-17', '2026-04-16',
                   0, 10000, 0, 10000, 1)""",
        (society,),
    ).lastrowid
    line = db.execute(
        """INSERT INTO card_statement_lines
           (statement_id, source_key, page, line, txn_date, merchant, amount_paise, kind)
           VALUES (?, 'line', 1, 1, '2026-04-01', 'Shop', 10000, 'purchase')""",
        (statement,),
    ).lastrowid
    receipt = tmp_path / "test.pdf"
    receipt.write_bytes(b"synthetic receipt")
    voucher = db.execute(
        """INSERT INTO vouchers
           (society_id, voucher_code, month_key, file_path, file_name, file_hash, ocr_amount_paise)
           VALUES (?, 'test', '2026-04', ?, 'test.pdf', ?, 10000)""",
        (society, str(receipt), hashlib.sha256(receipt.read_bytes()).hexdigest()),
    ).lastrowid
    db.commit()
    db.close()
    client = TestClient(create_app(data_dir=data))
    path = f"/workspaces/{society}/card-reconciliation/decisions"
    payload = {"month_key": "2026-04", "action": "link_receipt", "target_id": line, "linked_ids": [voucher], "note": "Reviewed"}
    assert client.post(f"/workspaces/{other}/card-reconciliation/decisions", json=payload).status_code == 404
    assert client.post(path, json={**payload, "action": "invalid"}).status_code == 422
    assert client.post(path, json=payload).status_code == 200
    undo = client.post(path, json={**payload, "action": "unlink_receipt", "linked_ids": []})
    assert undo.status_code == 200
    view = client.get(f"/workspaces/{society}/months/2026-04/card-reconciliation")
    assert view.status_code == 200
    purchase = next(item for item in view.json()["purchases"] if item["line_id"] == line)
    assert purchase["voucher_id"] is None
    assert client.post(path, json={**payload, "action": "unlink_receipt", "linked_ids": []}).status_code == 409
    assert client.get(f"/workspaces/{society}/months/2025-04/card-reconciliation").status_code == 400


def test_export_refreshes_card_evidence_without_opening_workbench(tmp_path: Path):
    data = tmp_path / "appdata"
    db = init_db(data / "rwa_audit.db")
    society, _, account = seed_society(db, tmp_path)
    statement = db.execute(
        """INSERT INTO card_statements
           (society_id, file_hash, source_path, period_start, period_end,
            opening_paise, purchases_paise, payments_credits_paise, total_due_paise, complete)
           VALUES (?, 'statement', '/statement', '2026-04-01', '2026-04-16', 0, 10000, 0, 10000, 1)""",
        (society,),
    ).lastrowid
    db.execute(
        """INSERT INTO card_statement_lines
           (statement_id, source_key, page, line, txn_date, merchant, amount_paise, kind)
           VALUES (?, 'line', 1, 1, '2026-04-01', 'Shop', 10000, 'purchase')""", (statement,),
    )
    payment = add_bank_txn(db, account, "2026-04-20", "CC", "CREDIT CARD BILL", debit_p=10000)
    db.commit()
    db.close()
    client = TestClient(create_app(data_dir=data))
    result = client.post(f"/workspaces/{society}/export", json={"months": ["2026-04"]})
    assert result.status_code == 200
    report = result.json()["report_markdown"]
    assert "settlement: settled" in report
    assert f"Bank evidence: #{payment}" in report


@pytest.mark.parametrize("rows, tab", [
    (["matched"], "matched"),
    (["unmatched"], "unmatched"),
    (["matched", "unmatched"], "combined"),
])
def test_approval_finding_points_at_the_tab_holding_the_rows(tmp_path: Path, rows: list[str], tab: str):
    data = tmp_path / "appdata"
    db = init_db(data / "rwa_audit.db")
    society, _, account = seed_society(db, tmp_path)
    if "matched" in rows:
        add_bank_txn(db, account, "2026-04-05", "B1", "NEFT/BIG VENDOR", debit_p=3000000)
        add_expense(db, society, "2026-04-05", 3000000, "Big Vendor", "Repair")
    if "unmatched" in rows:
        add_expense(db, society, "2026-04-20", 4000000, "Other Vendor", "Paint")
    db.commit()
    db.close()
    client = TestClient(create_app(data_dir=data))
    month = f"/workspaces/{society}/months/2026-04"
    assert client.post(f"{month}/reconcile").status_code == 200
    findings = client.get(month).json()["findings"]
    assert next(f for f in findings if f["area"] == "Approval Control")["target_tab"] == tab


def _bare_bill(db, society: int, month_key: str) -> int:
    return db.execute(
        "INSERT INTO vouchers (society_id, voucher_code, month_key, file_path, file_name, file_hash) "
        "VALUES (?, 'scan', ?, '/scan', 'scan.pdf', 'scan')",
        (society, month_key),
    ).lastrowid


def test_bill_linked_on_a_cross_month_pair_survives_reconciling_the_bank_month(tmp_path: Path):
    data = tmp_path / "appdata"
    db = init_db(data / "rwa_audit.db")
    society, _, account = seed_society(db, tmp_path)
    add_bank_txn(db, account, "2026-04-30", "T1", "PAYMENT TO ABC", debit_p=250000)
    may_row = add_expense(db, society, "2026-05-01", 250000, "ABC Services", "Service")
    voucher = _bare_bill(db, society, "2026-05")
    db.commit()
    client = TestClient(create_app(data_dir=data))
    april = f"/workspaces/{society}/months/2026-04"

    def paired() -> tuple:
        rows = client.get(april).json()["matched"]
        row = next(m for m in rows if m["match_tier"] == "CROSS_MONTH_TIMING")
        return row["voucher_id"], row["receipt_review_status"]

    assert client.post(f"/workspaces/{society}/reconcile-all").status_code == 200
    assert client.post(f"/workspaces/{society}/overrides", json={
        "month_key": "2026-05", "target_type": "EXPENSE_VOUCHER", "target_id": may_row,
        "resolution_type": "VOUCHED", "linked_id": voucher,
    }).status_code == 200
    assert paired() == (voucher, "verified")
    assert client.post(f"{april}/reconcile").status_code == 200
    assert paired() == (voucher, "verified")

    other = add_expense(db, society, "2026-04-10", 250000, "ABC Services", "Other job")
    db.execute("UPDATE vouchers SET ocr_amount_paise = 250000 WHERE id = ?", (voucher,))
    db.commit()
    assert client.post(f"{april}/reconcile").status_code == 200
    unmatched = client.get(april).json()["unmatched_expenses"]
    assert [(row["id"], row["voucher_id"]) for row in unmatched] == [(other, None)]
    assert paired() == (voucher, "verified")


def test_petty_cash_top_up_across_a_month_end_does_not_absorb_another_debit(tmp_path: Path):
    data = tmp_path / "appdata"
    db = init_db(data / "rwa_audit.db")
    society, _, account = seed_society(db, tmp_path)
    top_up = add_expense(db, society, "2026-04-30", 500000, "Caretaker", "Imprest", cat="Petty Cash")
    add_bank_txn(db, account, "2026-05-01", "P1", "NEFT/pettycash/CARETAKER", debit_p=500000)
    other = add_bank_txn(db, account, "2026-05-03", "X1", "NEFT/SOMEONE ELSE", debit_p=500000)
    db.commit()
    client = TestClient(create_app(data_dir=data))
    assert client.post(f"/workspaces/{society}/reconcile-all").status_code == 200
    may = client.get(f"/workspaces/{society}/months/2026-05").json()
    assert [row["id"] for row in may["unrecorded_debits"]] == [other]
    assert [m["expense_entry_id"] for m in may["matched"] if m["match_tier"] == "PETTY_CASH"] == [top_up]


def _cash_overspend(tmp_path: Path):
    """A cash expense ₹1,234.56 above the opening imprest, carried into a cash-only May."""
    data = tmp_path / "appdata"
    db = init_db(data / "rwa_audit.db")
    society, _, account = seed_society(db, tmp_path)
    add_expense(db, society, "2026-04-07", 623456, "Corner Shop", "Tea", method="Cash")
    add_expense(db, society, "2026-05-07", 100, "Corner Shop", "Milk", method="Cash")
    db.commit()
    client = TestClient(create_app(data_dir=data))
    assert client.post(f"/workspaces/{society}/reconcile-all").status_code == 200
    return client, db, society, account


def test_a_carried_petty_cash_shortfall_is_not_added_up_month_by_month(tmp_path: Path):
    client, _, society, _ = _cash_overspend(tmp_path)
    areas = client.get(f"/workspaces/{society}/findings/summary").json()["areas"]
    petty = next(a for a in areas if a["area"] == "Petty Cash Imprest")
    assert (petty["months"], petty["total_impact_paise"]) == (2, 123556)


def test_fixing_an_earlier_month_refreshes_a_cash_only_month(tmp_path: Path):
    client, db, society, account = _cash_overspend(tmp_path)
    add_bank_txn(db, account, "2026-04-06", "P1", "NEFT/pettycash/CARETAKER", debit_p=900000)
    db.commit()
    assert client.post(f"/workspaces/{society}/months/2026-04/reconcile").status_code == 200
    may = client.get(f"/workspaces/{society}/months/2026-05").json()
    assert not [f for f in may["findings"] if f["area"] == "Petty Cash Imprest"]


def test_a_later_register_row_pairs_with_an_earlier_unmatched_debit(tmp_path: Path):
    data = tmp_path / "appdata"
    db = init_db(data / "rwa_audit.db")
    society, _, account = seed_society(db, tmp_path)
    add_bank_txn(db, account, "2026-04-30", "T1", "PAYMENT TO ABC", debit_p=250000)
    db.commit()
    client = TestClient(create_app(data_dir=data))
    assert client.post(f"/workspaces/{society}/reconcile-all").status_code == 200
    assert client.post(f"/workspaces/{society}/expenses", data={
        "txn_date": "2026-05-01", "category": "Utilities", "amount_inr": "2500",
        "payment_method": "NEFT", "vendor_name": "ABC Services",
    }).status_code == 200
    assert client.get(f"/workspaces/{society}/months/2026-04").json()["unrecorded_debits"] == []


def test_approval_button_is_hidden_when_the_row_sits_in_another_month(tmp_path: Path):
    data = tmp_path / "appdata"
    db = init_db(data / "rwa_audit.db")
    society, _, account = seed_society(db, tmp_path)
    add_bank_txn(db, account, "2026-04-30", "T1", "PAYMENT TO ABC", debit_p=3000000)
    add_expense(db, society, "2026-05-01", 3000000, "ABC Services", "Service")
    db.commit()
    client = TestClient(create_app(data_dir=data))
    assert client.post(f"/workspaces/{society}/reconcile-all").status_code == 200
    findings = client.get(f"/workspaces/{society}/months/2026-05").json()["findings"]
    assert next(f for f in findings if f["area"] == "Approval Control")["target_tab"] is None


def test_voucher_correction_rejects_scientific_notation(tmp_path: Path):
    data = tmp_path / "appdata"
    db = init_db(data / "rwa_audit.db")
    society, *_ = seed_society(db, tmp_path)
    voucher = _bare_bill(db, society, "2026-04")
    db.commit()
    client = TestClient(create_app(data_dir=data))
    url = f"/workspaces/{society}/vouchers/{voucher}"
    assert client.patch(url, json={"amount_inr": "1e5"}).status_code == 400
    assert client.patch(url, json={"amount_inr": "1,000.50"}).status_code == 200


def test_cross_month_payment_is_paired_without_an_export(tmp_path: Path):
    data = tmp_path / "appdata"
    db = init_db(data / "rwa_audit.db")
    society, _, account = seed_society(db, tmp_path)
    add_bank_txn(db, account, "2026-04-30", "T1", "PAYMENT TO ABC", debit_p=250000)
    add_expense(db, society, "2026-05-01", 250000, "ABC Services", "Service")
    db.commit()
    db.close()
    client = TestClient(create_app(data_dir=data))
    base = f"/workspaces/{society}"

    def april() -> tuple[int, int]:
        detail = client.get(f"{base}/months/2026-04").json()
        paired = [m for m in detail["matched"] if m["match_tier"] == "CROSS_MONTH_TIMING"]
        return len(paired), len(detail["unrecorded_debits"])

    assert client.post(f"{base}/reconcile-all").status_code == 200
    assert april() == (1, 0)
    for month in ("2026-04", "2026-05"):
        assert client.post(f"{base}/months/{month}/reconcile").status_code == 200
        assert april() == (1, 0)
    exported = client.post(f"{base}/export", json={"months": ["2026-04"]}).json()
    assert exported["stitched"]["cross_month_matches"] == 1
    assert april() == (1, 0)


def test_legacy_pdf_password_removal_is_explicit_and_scoped(tmp_path: Path):
    data = tmp_path / "appdata"
    db = init_db(data / "rwa_audit.db")
    first, *_ = seed_society(db, tmp_path / "first")
    second, *_ = seed_society(db, tmp_path / "second")
    for society in (first, second):
        db.execute(
            "INSERT INTO pdf_passwords (society_id, file_name, password) VALUES (?, 'test.pdf', 'old-fixture')",
            (society,),
        )
    db.commit()
    db.close()
    client = TestClient(create_app(data_dir=data))
    url = f"/workspaces/{first}/pdf-passwords"
    assert client.get(url).json() == {"legacy_count": 1}
    assert client.delete(url).json() == {"removed": 1}
    assert client.get(url).json() == {"legacy_count": 0}
    assert client.get(f"/workspaces/{second}/pdf-passwords").json() == {"legacy_count": 1}
    assert client.get("/workspaces/999999/pdf-passwords").status_code == 404


def test_receipt_confirmation_requires_current_link_and_preserves_review_on_conflict(tmp_path: Path):
    data = tmp_path / "appdata"
    db = init_db(data / "rwa_audit.db")
    society, *_ = seed_society(db, tmp_path / "one")
    other, *_ = seed_society(db, tmp_path / "other")
    expense = add_expense(db, society, "2026-04-05", 50000, "Shop", "Repair")
    other_expense = add_expense(db, other, "2026-04-05", 50000, "Shop", "Repair")
    first = db.execute(
        "INSERT INTO vouchers (society_id, voucher_code, month_key, file_path, file_name, file_hash) "
        "VALUES (?, 'first', '2026-04', '/first', 'first.jpg', 'first')",
        (society,),
    ).lastrowid
    second = db.execute(
        "INSERT INTO vouchers (society_id, voucher_code, month_key, file_path, file_name, file_hash) "
        "VALUES (?, 'second', '2026-04', '/second', 'second.jpg', 'second')",
        (society,),
    ).lastrowid
    db.execute(
        "INSERT INTO reconciliation_matches (society_id, month_key, expense_entry_id, voucher_id, match_tier) "
        "VALUES (?, '2026-04', ?, ?, 'AUTO_VOUCHER')",
        (society, expense, first),
    )
    db.commit()
    db.close()
    client = TestClient(create_app(data_dir=data))
    url = f"/workspaces/{society}/receipt-reviews"
    payload = {"expense_entry_id": expense, "voucher_id": first}

    before = client.get(f"/workspaces/{society}/months/2026-04").json()
    assert before["unmatched_expenses"][0]["receipt_review_status"] == "suggested"
    assert before["vouchers"][0]["linked_expenses"][0]["receipt_review_status"] == "suggested"
    for _ in range(2):
        response = client.post(url, json=payload)
        assert response.status_code == 200
        assert response.json() == {"status": "verified"}
    assert client.post(url, json={"expense_entry_id": expense, "voucher_id": second}).status_code == 409
    assert client.post(url, json={"expense_entry_id": other_expense, "voucher_id": first}).status_code == 404
    after = client.get(f"/workspaces/{society}/months/2026-04").json()
    assert after["unmatched_expenses"][0]["receipt_review_status"] == "verified"
    assert after["vouchers"][0]["linked_expenses"][0]["receipt_review_status"] == "verified"


def test_restoring_suggested_receipt_does_not_confirm_it(tmp_path: Path):
    data = tmp_path / "appdata"
    db = init_db(data / "rwa_audit.db")
    society, *_ = seed_society(db, tmp_path / "one")
    expense = add_expense(db, society, "2026-04-05", 50000, "Shop", "Repair")
    voucher = db.execute(
        "INSERT INTO vouchers (society_id, voucher_code, month_key, file_path, file_name, file_hash) "
        "VALUES (?, 'first', '2026-04', '/first', 'first.jpg', 'first')",
        (society,),
    ).lastrowid
    db.commit()
    db.close()
    client = TestClient(create_app(data_dir=data))
    result = client.post(
        f"/workspaces/{society}/overrides",
        json={
            "month_key": "2026-04",
            "target_type": "EXPENSE_VOUCHER",
            "target_id": expense,
            "resolution_type": "VOUCHED",
            "linked_id": voucher,
            "verify_receipt": False,
        },
    )
    assert result.status_code == 200
    expense_row = client.get(f"/workspaces/{society}/months/2026-04").json()["unmatched_expenses"][0]
    assert expense_row["voucher_id"] == voucher
    assert expense_row["receipt_review_status"] == "suggested"


def test_group_link_rejects_stale_links_without_changing_verified_receipt(tmp_path: Path):
    data = tmp_path / "appdata"
    db = init_db(data / "rwa_audit.db")
    society, *_ = seed_society(db, tmp_path / "one")
    expense = add_expense(db, society, "2026-04-05", 50000, "Shop", "Repair")
    first = db.execute(
        "INSERT INTO vouchers (society_id, voucher_code, month_key, file_path, file_name, file_hash) "
        "VALUES (?, 'first', '2026-04', '/first', 'first.jpg', 'first')",
        (society,),
    ).lastrowid
    second = db.execute(
        "INSERT INTO vouchers (society_id, voucher_code, month_key, file_path, file_name, file_hash) "
        "VALUES (?, 'second', '2026-04', '/second', 'second.jpg', 'second')",
        (society,),
    ).lastrowid
    db.commit()
    db.close()
    client = TestClient(create_app(data_dir=data))
    url = f"/workspaces/{society}/overrides"
    payload = {
        "month_key": "2026-04", "target_type": "EXPENSE_VOUCHER", "target_id": expense,
        "resolution_type": "VOUCHED", "linked_id": first,
    }
    assert client.post(url, json=payload).status_code == 200
    keep = {"verify_receipt": False, "preserve_existing_receipt": True}
    for voucher, status in ((second, 409), (first, 200)):
        response = client.post(url, json={**payload, "linked_id": voucher, **keep})
        assert response.status_code == status
        expense_row = client.get(f"/workspaces/{society}/months/2026-04").json()["unmatched_expenses"][0]
        assert expense_row["voucher_id"] == first
        assert expense_row["receipt_review_status"] == "verified"


def test_group_link_keeps_an_already_suggested_payment_after_reconcile(tmp_path: Path):
    data = tmp_path / "appdata"
    db = init_db(data / "rwa_audit.db")
    society, *_ = seed_society(db, tmp_path / "one")
    advance = add_expense(db, society, "2026-04-05", 1000000, "Guard Co", "Advance")
    balance = add_expense(db, society, "2026-04-20", 2650000, "Guard Co", "Balance")
    voucher = db.execute(
        "INSERT INTO vouchers (society_id, voucher_code, month_key, file_path, file_name, file_hash, ocr_amount_paise) "
        "VALUES (?, 'bill', '2026-04', '/bill', 'Guard Co bill.pdf', 'bill', 1000000)",
        (society,),
    ).lastrowid
    db.commit()
    db.close()
    client = TestClient(create_app(data_dir=data))
    month = f"/workspaces/{society}/months/2026-04"

    def linked() -> dict[int, int | None]:
        return {row["id"]: row["voucher_id"] for row in client.get(month).json()["unmatched_expenses"]}

    assert client.post(f"{month}/reconcile").status_code == 200
    assert linked() == {advance: voucher, balance: None}
    for expense in (advance, balance):
        response = client.post(f"/workspaces/{society}/overrides", json={
            "month_key": "2026-04", "target_type": "EXPENSE_VOUCHER", "target_id": expense,
            "resolution_type": "VOUCHED", "linked_id": voucher,
            "verify_receipt": False, "preserve_existing_receipt": True,
        })
        assert response.status_code == 200
    assert client.post(f"{month}/reconcile").status_code == 200
    assert linked() == {advance: voucher, balance: voucher}


def test_confirming_receipt_refreshes_pending_control(tmp_path: Path):
    data = tmp_path / "appdata"
    db = init_db(data / "rwa_audit.db")
    society, _, account = seed_society(db, tmp_path / "one")
    expense = add_expense(db, society, "2026-04-05", 50000, "Shop", "Repair")
    bank = add_bank_txn(db, account, "2026-04-05", "B1", "Shop", debit_p=50000)
    voucher = db.execute(
        "INSERT INTO vouchers (society_id, voucher_code, month_key, file_path, file_name, file_hash) "
        "VALUES (?, 'first', '2026-04', '/first', 'first.jpg', 'first')",
        (society,),
    ).lastrowid
    db.execute(
        "INSERT INTO reconciliation_matches (society_id, month_key, bank_txn_id, expense_entry_id, voucher_id, match_tier) "
        "VALUES (?, '2026-04', ?, ?, ?, 'TIER1_EXACT')",
        (society, bank, expense, voucher),
    )
    run_rwa_controls(db, society, "2026-04")
    db.close()
    client = TestClient(create_app(data_dir=data))
    detail_url = f"/workspaces/{society}/months/2026-04"
    assert any("Receipt Verification" in row["area"] for row in client.get(detail_url).json()["findings"])
    response = client.post(
        f"/workspaces/{society}/receipt-reviews",
        json={"expense_entry_id": expense, "voucher_id": voucher},
    )
    assert response.status_code == 200
    assert not any("Receipt Verification" in row["area"] for row in client.get(detail_url).json()["findings"])


def test_reread_is_explicit_preserves_manual_edits_and_reports_unavailable(tmp_path: Path, monkeypatch):
    data = tmp_path / "appdata"
    image = tmp_path / "bill.jpg"
    image.write_bytes(b"synthetic-image")
    db = init_db(data / "rwa_audit.db")
    society, *_ = seed_society(db, tmp_path / "one")
    expense = add_expense(db, society, "2026-04-05", 11100, "Cached", "Repair")
    voucher = db.execute(
        "INSERT INTO vouchers (society_id, voucher_code, month_key, file_path, file_name, file_hash, "
        "file_type, ocr_amount_paise, ocr_vendor, ocr_confidence) "
        "VALUES (?, 'first', '2026-04', ?, 'bill.jpg', 'first', 'jpg', 11100, 'Cached', 'IMAGE_OCR')",
        (society, str(image)),
    ).lastrowid
    db.execute(
        "INSERT INTO reconciliation_matches (society_id, month_key, expense_entry_id, voucher_id, match_tier) "
        "VALUES (?, '2026-04', ?, ?, 'AUTO_VOUCHER')",
        (society, expense, voucher),
    )
    db.commit()
    db.close()
    calls = []
    monkeypatch.setattr("rwa_audit.api.app.ocr_available", lambda: True, raising=False)
    monkeypatch.setattr(
        "rwa_audit.api.app.ocr_image",
        lambda path: calls.append(path) or OcrResult(raw_text="Total 222", amount_paise=22200, vendor="Fresh"),
        raising=False,
    )
    client = TestClient(create_app(data_dir=data))
    url = f"/workspaces/{society}/vouchers/{voucher}/reread"
    assert not calls
    updated = client.post(url)
    assert updated.status_code == 200 and updated.json()["outcome"] == "updated"
    assert updated.json()["voucher"]["ocr_amount_paise"] == 22200
    assert len(calls) == 1
    assert client.get(f"/workspaces/{society}/months/2026-04").json()["unmatched_expenses"][0]["receipt_review_status"] == "suggested"
    monkeypatch.setattr("rwa_audit.api.app.ocr_image", lambda path: OcrResult(raw_text="Total unclear"))
    ambiguous = client.post(url).json()
    assert ambiguous["outcome"] == "ambiguous"
    assert ambiguous["voucher"]["ocr_amount_paise"] == 0
    assert ambiguous["voucher"]["ocr_raw_text"] == "Total unclear"
    corrected = client.patch(f"/workspaces/{society}/vouchers/{voucher}", json={"amount_inr": "333", "vendor": "Human"})
    assert corrected.status_code == 200
    manual = client.post(url).json()
    assert manual["outcome"] == "manual_preserved"
    assert manual["voucher"]["ocr_amount_paise"] == 33300
    assert manual["voucher"]["ocr_vendor"] == "Human"
    assert len(calls) == 1

    db = init_db(data / "rwa_audit.db")
    assert db.execute("SELECT COUNT(*) FROM receipt_reviews").fetchone()[0] == 0
    db.execute("UPDATE vouchers SET ocr_confidence = 'IMAGE_OCR' WHERE id = ?", (voucher,))
    db.commit()
    db.close()
    monkeypatch.setattr("rwa_audit.api.app.ocr_available", lambda: False)
    unavailable = client.post(url).json()
    assert unavailable["outcome"] == "ocr_unavailable"
    assert unavailable["voucher"]["ocr_amount_paise"] == 33300
    assert len(calls) == 1


def test_api_end_to_end_workspace_flow(tmp_path: Path):
    ws_dir = tmp_path / "sanvi_ws"
    bills_apr = ws_dir / "All Bills" / "April"
    bills_apr.mkdir(parents=True)
    (bills_apr / "photo_001.jpg").write_bytes(b"\xff\xd8\xff\xe0testjpg")

    csv_file = ws_dir / "Expense_tracker_2026.csv"
    csv_file.write_text(
        "date,Month,Quarter,Category,Subcategory,Description,Amount,Payment Method,Vendor Name,Receipt Number,Approved By\n"
        "2026-04-05,April,Q2,Utilities,Diesel,Generator Diesel,35476,NEFT,Example Power,,\n",
        encoding="utf-8",
    )

    app = create_app(data_dir=tmp_path / "appdata")
    client = TestClient(app)

    assert client.get("/health").json()["status"] == "ok"

    # 1. Open workspace
    r_open = client.post(
        "/workspaces/open",
        json={
            "workspace_dir": str(ws_dir),
            "society_name": "Example Residents Association",
            "financial_year": "FY 2026-27",
            "opening_petty_cash_inr": 5000,
        },
    )
    assert r_open.status_code == 200
    soc_id = r_open.json()["society_id"]
    assert len(r_open.json()["detected_files"]["trackers"]) == 1

    # 2. Import
    r_imp = client.post(f"/workspaces/{soc_id}/import", json={})
    assert r_imp.status_code == 200
    assert r_imp.json()["vouchers_added"] == 1
    assert r_imp.json()["expense_rows_imported"] == 1

    # 3. Months list & reconcile
    r_months = client.get(f"/workspaces/{soc_id}/months")
    assert r_months.status_code == 200
    assert "2026-04" in [m["month_key"] for m in r_months.json()["months"]]

    r_rec = client.post(f"/workspaces/{soc_id}/months/2026-04/reconcile")
    assert r_rec.status_code == 200

    r_detail = client.get(f"/workspaces/{soc_id}/months/2026-04")
    assert r_detail.status_code == 200
    detail = r_detail.json()
    assert all(f["remediation"] and "target_tab" in f for f in detail["findings"])
    assert len(detail["vouchers"]) == 1
    voucher_id = detail["vouchers"][0]["id"]
    expense_id = detail["unmatched_expenses"][0]["id"]

    # 4. Stream voucher file
    r_file = client.get(f"/workspaces/{soc_id}/vouchers/{voucher_id}/file")
    assert r_file.status_code == 200
    assert r_file.content.startswith(b"\xff\xd8")

    # 5. Link voucher via override
    r_ov = client.post(
        f"/workspaces/{soc_id}/overrides",
        json={
            "month_key": "2026-04",
            "target_type": "EXPENSE_VOUCHER",
            "target_id": expense_id,
            "resolution_type": "VOUCHED",
            "linked_id": voucher_id,
            "note": "Verified receipt visually",
        },
    )
    assert r_ov.status_code == 200

    # 6. Export Audit Pack
    r_exp = client.post(f"/workspaces/{soc_id}/export", json={"months": ["2026-04"]})
    assert r_exp.status_code == 200
    assert Path(r_exp.json()["excel_path"]).exists()
    assert Path(r_exp.json()["report_path"]).exists()

    r_agm = client.post(f"/workspaces/{soc_id}/agm-budget-insights")
    assert r_agm.status_code == 200
    agm_data = r_agm.json()
    assert Path(agm_data["excel_path"]).exists()
    assert Path(agm_data["report_path"]).exists()
    assert "AGM Budget & Expense Insights" in agm_data["report_markdown"]
    assert agm_data["analysis"]["expense_entry_count"] == 1


def test_voucher_only_override_stays_in_unmatched_expenses(tmp_path: Path):
    ws_dir = tmp_path / "voucher_only_ws"
    (ws_dir / "All Bills" / "April").mkdir(parents=True)
    (ws_dir / "All Bills" / "April" / "receipt.jpg").write_bytes(b"\xff\xd8\xff\xe0testjpg")
    (ws_dir / "Expense_tracker_2026.csv").write_text(
        "date,Category,Description,Amount,Payment Method,Vendor Name,Approved By\n"
        "2026-04-05,Utilities,Repair,500,UPI,Local Repair,\n",
        encoding="utf-8",
    )
    client = TestClient(create_app(data_dir=tmp_path / "appdata"))
    opened = client.post(
        "/workspaces/open",
        json={
            "workspace_dir": str(ws_dir),
            "society_name": "Example",
            "financial_year": "FY 2026-27",
        },
    )
    society_id = opened.json()["society_id"]
    imported = client.post(f"/workspaces/{society_id}/import", json={})
    assert imported.status_code == 200
    assert client.post(f"/workspaces/{society_id}/months/2026-04/reconcile").status_code == 200

    before = client.get(f"/workspaces/{society_id}/months/2026-04").json()
    expense = before["unmatched_expenses"][0]
    voucher_id = before["vouchers"][0]["id"]
    linked = client.post(
        f"/workspaces/{society_id}/overrides",
        json={
            "month_key": "2026-04",
            "target_type": "EXPENSE_VOUCHER",
            "target_id": expense["id"],
            "resolution_type": "VOUCHED",
            "linked_id": voucher_id,
            "note": "Receipt checked",
        },
    )
    assert linked.status_code == 200

    detail = client.get(f"/workspaces/{society_id}/months/2026-04").json()
    assert any(row["id"] == expense["id"] and row["voucher_id"] == voucher_id
               for row in detail["unmatched_expenses"])
    assert all(row["bank_txn_id"] is not None for row in detail["matched"])


def test_vouchers_include_cross_month_expense_allocations_and_fy_scope(tmp_path: Path):
    ws_dir = tmp_path / "cross_month_ws"
    for month in ("April", "May"):
        bills_dir = ws_dir / "All Bills" / month
        bills_dir.mkdir(parents=True)
        (bills_dir / f"bill_{month.lower()}.jpg").write_bytes(
            b"\xff\xd8\xff\xe0testjpg" + month.encode()
        )
    (ws_dir / "Expense_tracker_2026.csv").write_text(
        "date,Category,Description,Amount,Payment Method,Vendor Name,Approved By\n"
        "2026-04-05,Utilities,Advance payment,40000,UPI,Local Repair,\n"
        "2026-05-05,Utilities,Final payment,60000,UPI,Local Repair,\n",
        encoding="utf-8",
    )
    client = TestClient(create_app(data_dir=tmp_path / "appdata"))
    opened = client.post(
        "/workspaces/open",
        json={
            "workspace_dir": str(ws_dir),
            "society_name": "Example",
            "financial_year": "FY 2026-27",
        },
    )
    society_id = opened.json()["society_id"]
    imported = client.post(f"/workspaces/{society_id}/import", json={})
    assert imported.status_code == 200
    assert imported.json()["vouchers_added"] == 2
    for month_key in ("2026-04", "2026-05"):
        assert client.post(
            f"/workspaces/{society_id}/months/{month_key}/reconcile"
        ).status_code == 200

    april = client.get(f"/workspaces/{society_id}/months/2026-04").json()
    may = client.get(f"/workspaces/{society_id}/months/2026-05").json()
    assert april["vouchers"] and may["vouchers"], (april["vouchers"], may["vouchers"])
    vouchers_by_month = {v["month_key"]: v for v in april["vouchers"] + may["vouchers"]}
    april_voucher = vouchers_by_month["2026-04"]
    april_expense = april["unmatched_expenses"][0]
    may_expense = may["unmatched_expenses"][0]

    for month_key, expense in (("2026-04", april_expense), ("2026-05", may_expense)):
        linked = client.post(
            f"/workspaces/{society_id}/overrides",
            json={
                "month_key": month_key,
                "target_type": "EXPENSE_VOUCHER",
                "target_id": expense["id"],
                "resolution_type": "VOUCHED",
                "linked_id": april_voucher["id"],
            },
        )
        assert linked.status_code == 200

    may_after_link = client.get(f"/workspaces/{society_id}/months/2026-05").json()
    cross_month_voucher = next(
        v for v in may_after_link["vouchers"] if v["id"] == april_voucher["id"]
    )
    assert cross_month_voucher["is_other_month"] is True
    assert cross_month_voucher["linked_paise"] == 10_000_000
    assert len(cross_month_voucher["linked_expenses"]) == 2
    assert {row["month_key"] for row in cross_month_voucher["linked_expenses"]} == {
        "2026-04",
        "2026-05",
    }

    fy_vouchers = client.get(f"/workspaces/{society_id}/vouchers?scope=fy")
    assert fy_vouchers.status_code == 200
    assert {v["id"] for v in fy_vouchers.json()} == {
        v["id"] for v in vouchers_by_month.values()
    }
    assert next(v for v in fy_vouchers.json() if v["id"] == april_voucher["id"])[
        "linked_paise"
    ] == 10_000_000

    assert client.post(
        f"/workspaces/{society_id}/vouchers/unlink",
        json={"expense_entry_id": may_expense["id"]},
    ).status_code == 200
    april_after_unlink = client.get(f"/workspaces/{society_id}/months/2026-04").json()
    remaining = next(v for v in april_after_unlink["vouchers"] if v["id"] == april_voucher["id"])
    assert remaining["linked_paise"] == 4_000_000
    assert len(remaining["linked_expenses"]) == 1


def test_selected_fiscal_year_scopes_workspace_and_exports(tmp_path: Path):
    ws_dir = tmp_path / "scoped_ws"
    ws_dir.mkdir()
    tracker = ws_dir / "Expense_tracker_2026.csv"
    tracker.write_text(
        "date,Category,Description,Amount,Payment Method,Vendor Name,Approved By\n"
        "2026-03-31,Utilities,Prior FY,100,NEFT,Vendor,\n"
        "2026-04-01,Utilities,FY start,200,NEFT,Vendor,\n"
        "2027-03-31,Utilities,FY end,300,NEFT,Vendor,\n"
        "2027-04-01,Utilities,Next FY,400,NEFT,Vendor,\n",
        encoding="utf-8",
    )
    statement = ws_dir / "statement.csv"
    statement.write_text(
        "Account Number,123456789\n"
        "Date,Narration,Debit,Credit,Balance\n"
        "2026-03-31,Before FY,10.00,0,990.00\n"
        "2026-04-01,Start FY,20.00,0,970.00\n"
        "2027-03-31,End FY,0,5.00,975.00\n"
        "2027-04-01,After FY,5.00,0,970.00\n",
        encoding="utf-8",
    )

    client = TestClient(create_app(data_dir=tmp_path / "appdata"))
    opened = client.post(
        "/workspaces/open",
        json={
            "workspace_dir": str(ws_dir),
            "society_name": "Scoped RWA",
            "financial_year": "FY 2026-27",
        },
    )
    assert opened.status_code == 200
    society_id = opened.json()["society_id"]
    assert set(opened.json()["created_folders"]) == {
        "statements",
        "register",
        "All Bills",
        "audit_output",
        "audit_output/consolidated",
        "All Bills/April 2026",
        "All Bills/May 2026",
        "All Bills/June 2026",
        "All Bills/July 2026",
        "All Bills/August 2026",
        "All Bills/September 2026",
        "All Bills/October 2026",
        "All Bills/November 2026",
        "All Bills/December 2026",
        "All Bills/January 2027",
        "All Bills/February 2027",
        "All Bills/March 2027",
    }
    assert (ws_dir / "All Bills").is_dir()
    assert (ws_dir / "All Bills" / "April 2026").is_dir()
    assert (ws_dir / "All Bills" / "March 2027").is_dir()
    assert len(list((ws_dir / "All Bills").iterdir())) == 12
    assert (ws_dir / "audit_output" / "consolidated").is_dir()
    reopened = client.post(
        "/workspaces/open",
        json={
            "workspace_dir": str(ws_dir),
            "society_name": "Scoped RWA",
            "financial_year": "FY 2026-27",
        },
    )
    assert reopened.status_code == 200
    assert reopened.json()["created_folders"] == []

    imported = client.post(
        f"/workspaces/{society_id}/import",
        json={
            "fy_start_year": 2026,
            "bank_pdf_paths": [str(statement)],
            "tracker_paths": [str(tracker)],
        },
    )
    assert imported.status_code == 200
    import_data = imported.json()
    assert import_data["bank_statements"][0]["balance_verified"] is True
    assert import_data["expense_rows_imported"] == 4
    assert import_data["audit_scope"]["out_of_scope"] == {
        "bank_transactions": 2,
        "expense_entries": 2,
        "vouchers": 0,
    }

    months = client.get(f"/workspaces/{society_id}/months")
    assert [m["month_key"] for m in months.json()["months"]] == ["2026-04", "2027-03"]

    reconciled = client.post(f"/workspaces/{society_id}/reconcile-all")
    assert reconciled.json()["months_reconciled"] == ["2026-04", "2027-03"]
    assert client.post(f"/workspaces/{society_id}/months/2026-03/reconcile").status_code == 400
    assert client.get(f"/workspaces/{society_id}/months/2027-04").status_code == 400
    listed_expenses = client.get(f"/workspaces/{society_id}/expenses").json()["expenses"]
    assert len(listed_expenses) == 2
    assert client.get(
        f"/workspaces/{society_id}/expenses",
        params={"month_key": "2026-03"},
    ).status_code == 400
    assert client.post(
        f"/workspaces/{society_id}/export",
        json={"months": ["2026-03"]},
    ).status_code == 400

    register = client.post(f"/workspaces/{society_id}/expenses/export-xlsx")
    assert register.status_code == 200
    workbook = openpyxl.load_workbook(register.json()["excel_path"], data_only=True)
    try:
        dates = [
            str(row[0])
            for row in workbook["Expense Entry FY 2026-27"].iter_rows(min_row=2, values_only=True)
        ]
    finally:
        workbook.close()
    assert dates == ["2026-04-01", "2027-03-31"]

    audit_export = client.post(
        f"/workspaces/{society_id}/export",
        json={"months": ["2026-04", "2027-03"]},
    )
    assert audit_export.status_code == 200
    audit_data = audit_export.json()
    audit_workbook = openpyxl.load_workbook(audit_data["excel_path"], data_only=True)
    try:
        summary = audit_workbook["Executive Summary & Tie-Out"]
        assert summary["D5"].value == 990.0
        assert summary["G5"].value == 975.0
    finally:
        audit_workbook.close()
    assert "₹990.00" in audit_data["report_markdown"]
    assert "₹975.00" in audit_data["report_markdown"]
    assert "full imported source statement" in audit_data["report_markdown"]

    mismatch = client.post(
        f"/workspaces/{society_id}/import",
        json={"fy_start_year": 2025, "tracker_paths": [str(tracker)]},
    )
    assert mismatch.status_code == 400


def test_findings_summary_counts_months_per_area(tmp_path: Path):
    client, soc_id = findings_workspace(
        tmp_path,
        [
            "2026-04-05,April,Q2,Utilities,Power,Power bill,30000,NEFT,BESCOM,,",
            "2026-05-05,May,Q2,Utilities,Power,Power bill,40000,NEFT,BESCOM,,",
        ],
    )
    assert client.post(f"/workspaces/{soc_id}/reconcile-all").status_code == 200
    r = client.get(f"/workspaces/{soc_id}/findings/summary")
    assert r.status_code == 200
    areas = {a["area"]: a for a in r.json()["areas"]}
    appr = areas["Approval Control"]
    assert appr["months"] == 2
    assert appr["month_keys"] == ["2026-04", "2026-05"]
    assert appr["total_impact_paise"] == 7_000_000
    assert appr["severity"] == "High"
    ordered = r.json()["areas"]
    assert [a["months"] for a in ordered] == sorted((a["months"] for a in ordered), reverse=True)


def test_findings_summary_empty(tmp_path: Path):
    client, soc_id = findings_workspace(
        tmp_path, ["2026-04-05,April,Q2,Utilities,Power,Power bill,1000,Cash,BESCOM,,"]
    )
    r = client.get(f"/workspaces/{soc_id}/findings/summary")
    assert r.status_code == 200
    assert r.json() == {"areas": []}


def test_detect_workspace_skips_app_export_xlsx_in_register_and_root(tmp_path: Path):
    import openpyxl

    ws_dir = tmp_path / "app_export_ws"
    reg_dir = ws_dir / "register"
    reg_dir.mkdir(parents=True)

    def _make_xlsx(path: Path) -> None:
        wb = openpyxl.Workbook()
        ws = wb.active
        ws.append(["Date", "Category", "Description", "Amount", "Payment Method", "Vendor Name"])
        ws.append(["2026-04-05", "Utilities", "Power bill", 1000, "NEFT", "BESCOM"])
        wb.save(path)

    real_tracker = reg_dir / "Expense_tracker_2026.xlsx"
    reg_app_export = reg_dir / "Expense_tracker_FY_2026-27_AppExport.xlsx"
    root_app_export = ws_dir / "Sanvi_FY_2026-27_AppExport.xlsx"
    _make_xlsx(real_tracker)
    _make_xlsx(reg_app_export)
    _make_xlsx(root_app_export)

    client = TestClient(create_app(data_dir=tmp_path / "appdata"))
    opened = client.post(
        "/workspaces/open",
        json={
            "workspace_dir": str(ws_dir),
            "society_name": "Sanvi RWA",
            "financial_year": "FY 2026-27",
        },
    )
    assert opened.status_code == 200
    body = opened.json()
    assert body["detected_files"]["trackers"] == [str(real_tracker)]
    joined_warnings = " ".join(body["detected_files"]["warnings"])
    assert "Expense_tracker_FY_2026-27_AppExport.xlsx" in joined_warnings
    assert "Sanvi_FY_2026-27_AppExport.xlsx" in joined_warnings


def test_list_expenses_returns_fy_bounds_and_source_counts(tmp_path: Path):
    ws_dir = tmp_path / "counts_ws"
    ws_dir.mkdir()
    tracker = ws_dir / "Expense_tracker_2026.csv"
    tracker.write_text(
        "date,Category,Description,Amount,Payment Method,Vendor Name,Approved By\n"
        "2026-04-10,Utilities,April power,1500,NEFT,BESCOM,Treasurer\n"
        "2026-05-12,Housekeeping,May cleaning,2500,NEFT,Swachha,Treasurer\n"
        "2026-03-31,Utilities,Out of FY prior,999,NEFT,BESCOM,Treasurer\n",
        encoding="utf-8",
    )

    client = TestClient(create_app(data_dir=tmp_path / "appdata"))
    opened = client.post(
        "/workspaces/open",
        json={
            "workspace_dir": str(ws_dir),
            "society_name": "Counts RWA",
            "financial_year": "FY 2026-27",
        },
    )
    assert opened.status_code == 200
    soc_id = opened.json()["society_id"]

    imp = client.post(
        f"/workspaces/{soc_id}/import",
        json={"fy_start_year": 2026, "tracker_paths": [str(tracker)]},
    )
    assert imp.status_code == 200

    logged = client.post(
        f"/workspaces/{soc_id}/expenses",
        data={
            "txn_date": "2027-01-18",
            "category": "Utilities",
            "description": "Jan water tanker",
            "amount_inr": "4000",
            "payment_method": "UPI",
            "vendor_name": "Om Shakthi",
        },
    )
    assert logged.status_code == 200

    # Even when filtered by source=APP_LOGGED, imported_count and app_logged_count reflect full active FY.
    resp = client.get(f"/workspaces/{soc_id}/expenses", params={"source": "APP_LOGGED"})
    assert resp.status_code == 200
    body = resp.json()
    assert len(body["expenses"]) == 1
    assert body["financial_year"] == "FY 2026-27"
    assert body["fy_start_date"] == "2026-04-01"
    assert body["fy_end_date"] == "2027-03-31"
    assert body["imported_count"] == 2
    assert body["app_logged_count"] == 1
    assert body["tracker_sync"]["file_exists"] is True


def test_import_workspace_skips_explicit_app_export_tracker_path_and_warns(tmp_path: Path):
    import openpyxl

    ws_dir = tmp_path / "explicit_app_export_ws"
    ws_dir.mkdir()
    app_export = ws_dir / "Expense_tracker_FY_2026-27_AppExport (1).xlsx"
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.append(["Date", "Category", "Description", "Amount", "Payment Method", "Vendor Name"])
    ws.append(["2026-04-05", "Utilities", "Power bill", 1000, "NEFT", "BESCOM"])
    wb.save(app_export)

    client = TestClient(create_app(data_dir=tmp_path / "appdata"))
    opened = client.post(
        "/workspaces/open",
        json={
            "workspace_dir": str(ws_dir),
            "society_name": "Explicit Guard RWA",
            "financial_year": "FY 2026-27",
        },
    )
    assert opened.status_code == 200
    soc_id = opened.json()["society_id"]

    # Before any app-logged save, tracker_sync.file_exists must be False
    pre_expenses = client.get(f"/workspaces/{soc_id}/expenses").json()
    assert pre_expenses["tracker_sync"]["file_exists"] is False

    imp = client.post(
        f"/workspaces/{soc_id}/import",
        json={"fy_start_year": 2026, "tracker_paths": [str(app_export)]},
    )
    assert imp.status_code == 200
    body = imp.json()
    assert body["expense_rows_imported"] == 0
    assert body["expense_rows_updated"] == 0
    assert any("Expense_tracker_FY_2026-27_AppExport (1).xlsx" in w for w in body["warnings"])



