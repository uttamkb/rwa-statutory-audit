from pathlib import Path

import pytest

from helpers import add_bank_txn, add_expense, seed_society
from rwa_audit.db import init_db, content_hash
from rwa_audit.engine.transfers import pair_internal_transfers_and_reversals
from rwa_audit.engine.reconciler import near_split_hint, reconcile_month
from rwa_audit.engine.controls import _is_corpus_eligible, run_rwa_controls


def _society(db, tmp_path: Path, name: str):
    soc_id, corp_id, oper_id = seed_society(db, tmp_path)
    db.execute("UPDATE societies SET name = ? WHERE id = ?", (name, soc_id))
    db.execute("UPDATE bank_accounts SET account_no = '111122223333' WHERE id = ?", (corp_id,))
    db.execute("UPDATE bank_accounts SET account_no = '111122224444' WHERE id = ?", (oper_id,))
    return soc_id, corp_id, oper_id


@pytest.mark.parametrize("debit, credit, paired", [
    ("NEFT/TO LAKEVIEW", "NEFT/FROM LAKEVIEW", 1),  # the society's own name
    ("NEFT/DR/111122224444", "NEFT/CR/111122223333", 1),  # its own account numbers
    ("NEFT/PAINTER", "NEFT/RESIDENT", 0),
    ("NEFT/OWNERS LEDGER", "NEFT/RESIDENT", 0),
])
def test_own_transfers_are_recognised_from_this_societys_name_and_accounts(
    tmp_path: Path, debit: str, credit: str, paired: int
):
    db = init_db(tmp_path / "own.db")
    soc_id, corp_id, oper_id = _society(db, tmp_path, "Lakeview Owners Association")
    add_bank_txn(db, corp_id, "2026-04-05", "T1", debit, debit_p=5000000)
    add_bank_txn(db, oper_id, "2026-04-05", "T2", credit, credit_p=5000000)
    db.commit()
    assert pair_internal_transfers_and_reversals(db, soc_id, "2026-04")["internal_transfers"] == paired


def test_the_societys_own_name_is_not_evidence_that_a_payee_matches(tmp_path: Path):
    db = init_db(tmp_path / "name.db")
    soc_id, _, oper_id = _society(db, tmp_path, "Lakeview Residents")
    add_bank_txn(db, oper_id, "2026-04-05", "T1", "NEFT/LAKEVIEW/SOMEONE", debit_p=9800000)
    add_expense(db, soc_id, "2026-04-05", 10000000, "Acme", "Lakeview gate repair")
    db.commit()
    assert reconcile_month(db, soc_id, "2026-04")["tds_matches"] == 0


def test_internal_transfers_and_reversals_are_paired(tmp_path: Path):
    db = init_db(tmp_path / "t1.db")
    soc_id, corp_id, oper_id = seed_society(db, tmp_path)

    # Corpus -> Operating internal transfer of ₹50,000
    add_bank_txn(db, corp_id, "2026-04-05", "T1", "INF/INTERNAL TRF", debit_p=5000000)
    add_bank_txn(db, oper_id, "2026-04-05", "T2", "INF/INTERNAL TRF", credit_p=5000000)

    # Failed payment auto-reversal on Operating of ₹12,000
    add_bank_txn(db, oper_id, "2026-04-08", "T3", "IMPS/FAILED", debit_p=1200000)
    add_bank_txn(db, oper_id, "2026-04-09", "T4", "IMPS/REVERSAL", credit_p=1200000)
    db.commit()

    res = pair_internal_transfers_and_reversals(db, soc_id, "2026-04")
    assert res["internal_transfers"] == 1
    assert res["reversals"] == 1

    # Neither debit should be left as UNMATCHED
    unmatched = db.execute(
        "SELECT COUNT(*) FROM bank_transactions WHERE debit_paise > 0 AND classification = 'UNMATCHED'"
    ).fetchone()[0]
    assert unmatched == 0
    db.close()


def test_receipt_control_counts_suggestions_and_unlinked_once_per_expense(tmp_path: Path):
    db = init_db(tmp_path / "reviews.db")
    soc, _, account = seed_society(db, tmp_path)
    suggested = add_expense(db, soc, "2026-04-04", 50000, "Shop", "Suggestion")
    unlinked = add_expense(db, soc, "2026-04-05", 70000, "Other", "No receipt")
    bill = db.execute(
        "INSERT INTO vouchers (society_id, voucher_code, month_key, file_path, file_name, file_hash) "
        "VALUES (?, 'bill', '2026-04', '/bill', 'bill.jpg', 'hash')",
        (soc,),
    ).lastrowid
    for expense, amount, voucher in ((suggested, 50000, bill), (unlinked, 70000, None)):
        bank = add_bank_txn(db, account, "2026-04-04", f"B-{expense}", "Shop", debit_p=amount)
        db.execute(
            "INSERT INTO reconciliation_matches (society_id, month_key, bank_txn_id, expense_entry_id, voucher_id, match_tier) "
            "VALUES (?, '2026-04', ?, ?, ?, 'TIER1_EXACT')",
            (soc, bank, expense, voucher),
        )
        if expense == suggested:
            db.execute(
                "INSERT INTO reconciliation_matches (society_id, month_key, bank_txn_id, expense_entry_id, voucher_id, match_tier) "
                "VALUES (?, '2026-04', ?, ?, ?, 'TIER1_EXACT')",
                (soc, bank, expense, voucher),
            )
    db.commit()
    findings = run_rwa_controls(db, soc, "2026-04")
    receipt = next(f for f in findings if f["area"] == "Receipt Verification (Manual Approval)")
    assert receipt["impact_paise"] == 120000
    assert "2 reconciled expense(s)" in receipt["finding"]
    db.close()


def test_reconciler_tiered_tds_cc_petty_cash_and_controls(tmp_path: Path):
    db = init_db(tmp_path / "t2.db")
    soc_id, corp_id, oper_id = seed_society(db, tmp_path)

    # 1. Exact Tier 1 match (Operating)
    add_bank_txn(db, oper_id, "2026-04-04", "B1", "NEFT/BESCOM ELECTRICITY", debit_p=9255700)
    add_expense(db, soc_id, "2026-04-04", 9255700, "BESCOM", "Electricity", cat="Utilities", approved="")

    # 2. TDS-Net 2% match: ₹1,00,000 gross register vs ₹98,000 bank debit
    add_bank_txn(db, oper_id, "2026-04-10", "B2", "NEFT/AS SECURITY SOLUTIONS", debit_p=9800000)
    add_expense(db, soc_id, "2026-04-10", 10000000, "AS Security", "Security AMC", cat="Security", approved="President")

    # 3. Credit card bill payment (₹35,000) + individual CC swipes in register (must NOT double count)
    add_bank_txn(db, oper_id, "2026-04-15", "B3", "BIL/ONL/ICICI CREDIT CARD BILL", debit_p=3500000)
    add_expense(db, soc_id, "2026-04-03", 2000000, "Amazon", "Plumbing parts", cat="Maintenance", method="Credit Card")
    add_expense(db, soc_id, "2026-04-06", 1500000, "Flipkart", "Bulbs", cat="Maintenance", method="Credit Card")

    # 4. Petty cash ATM withdrawal ₹10,000 + Cash expense ₹4,000
    add_bank_txn(db, oper_id, "2026-04-12", "B4", "VAT/ATM CASH WITHDRAWAL", debit_p=1000000)
    add_expense(db, soc_id, "2026-04-14", 400000, "Local Hardware", "Nails", cat="Maintenance", method="Cash")

    # 5. Routine Housekeeping paid from CORPUS (Fund separation violation!)
    add_bank_txn(db, corp_id, "2026-04-18", "B5", "NEFT/BLUE MART CLEANING", debit_p=800000)
    add_expense(db, soc_id, "2026-04-18", 800000, "Blue Mart", "Cleaning supplies", cat="Housekeeping")

    # 6. Unrecorded bank debit (₹15,000)
    add_bank_txn(db, oper_id, "2026-04-22", "B6", "IMPS/UNKNOWN VENDOR", debit_p=1500000)
    db.commit()

    rec = reconcile_month(db, soc_id, "2026-04")
    assert rec["unrecorded_bank_debits_count"] == 1
    assert rec["unrecorded_bank_debits_paise"] == 1500000
    assert rec["tds_matches"] == 1
    assert rec["cc_bill_payments_paise"] == 3500000
    assert rec["cc_register_swipes_paise"] == 3500000
    # Petty cash: opening 5000 + withdrawal 10000 - cash_exp 4000 = 11000 (1100000 paise)
    assert rec["petty_cash"]["closing_paise"] == 1100000

    findings = run_rwa_controls(db, soc_id, "2026-04", approval_threshold_paise=2500000)
    areas = {f["area"] for f in findings}
    assert "Fund Separation" in areas  # Housekeeping paid from Corpus
    assert "Approval Control" in areas  # BESCOM ₹92,557 missing Approved By
    db.close()


def test_fiscal_year_bounds_reconcile_month_and_petty_cash_rollforward(tmp_path: Path):
    db = init_db(tmp_path / "fy_bounds.db")
    soc_id, _, oper_id = seed_society(db, tmp_path)
    add_bank_txn(
        db,
        oper_id,
        "2026-03-31",
        "PRIOR-WITHDRAWAL",
        "ATM CASH WITHDRAWAL",
        debit_p=100000,
    )
    db.execute(
        "UPDATE bank_transactions SET classification = 'PETTY_CASH_WITHDRAWAL' WHERE txn_id = ?",
        ("PRIOR-WITHDRAWAL",),
    )
    add_expense(db, soc_id, "2026-03-31", 50000, "Local Shop", "Prior year cash", method="Cash")
    db.commit()

    result = reconcile_month(db, soc_id, "2026-04")
    assert result["petty_cash"]["opening_paise"] == 500000
    with pytest.raises(ValueError, match="outside FY 2026-27"):
        reconcile_month(db, soc_id, "2026-03")
    with pytest.raises(ValueError, match="outside FY 2026-27"):
        run_rwa_controls(db, soc_id, "2026-03")
    db.close()


def _add_cc_item(db, soc_id, txn_date, merchant, amount_p, key):
    db.execute(
        """
        INSERT INTO credit_card_items (society_id, content_key, statement_file, statement_month,
                                       txn_date, merchant, amount_paise)
        VALUES (?, ?, 'card.pdf', ?, ?, ?, ?)
        """,
        (soc_id, key, txn_date[:7], txn_date, merchant, amount_p),
    )


def test_legacy_card_items_do_not_prove_a_statement_settlement(tmp_path: Path):
    db = init_db(tmp_path / "cc.db")
    soc_id, _corp, oper_id = seed_society(db, tmp_path)
    pay_id = add_bank_txn(db, oper_id, "2026-04-15", "CC1", "BIL/BPAY/001/I CICI BANK CRED/001", debit_p=2000000)
    amazon = add_expense(db, soc_id, "2026-04-06", 1420300, "Amazon", "Monitors", method="Credit Card")
    swiggy = add_expense(db, soc_id, "2026-04-06", 280500, "Swiggy Instamart", "Induction", method="Credit Card")
    # two identical-amount rows, two identical statement lines -> ambiguous, must stay unlinked
    twin_a = add_expense(db, soc_id, "2026-04-11", 19200, "Flipkart", "Tools A", method="Credit Card")
    twin_b = add_expense(db, soc_id, "2026-04-11", 19200, "Flipkart", "Tools B", method="Credit Card")
    lonely = add_expense(db, soc_id, "2026-04-13", 22219, "Zomato", "Tea", method="Credit Card")
    _add_cc_item(db, soc_id, "2026-04-07", "AMAZON PAY INDIA", 1420300, "k1")
    _add_cc_item(db, soc_id, "2026-04-06", "SWIGGY INSTAMART BANGALORE", 280500, "k2")
    _add_cc_item(db, soc_id, "2026-04-11", "FLIPKART INTERNET", 19200, "k3")
    _add_cc_item(db, soc_id, "2026-04-11", "FLIPKART INTERNET", 19200, "k4")
    db.commit()

    rec = reconcile_month(db, soc_id, "2026-04")

    linked = {
        r[0]: r[1]
        for r in db.execute(
            "SELECT expense_entry_id, bank_txn_id FROM reconciliation_matches "
            "WHERE society_id = ? AND expense_entry_id IS NOT NULL AND bank_txn_id IS NOT NULL",
            (soc_id,),
        )
    }
    assert not linked
    assert rec["cc_items_linked"] == 0
    assert db.execute("SELECT classification FROM bank_transactions WHERE id = ?", (pay_id,)).fetchone()[0] == "CC_BILL_PAYMENT"
    assert reconcile_month(db, soc_id, "2026-04")["cc_items_linked"] == 0
    db.close()


def test_reconcile_removes_old_automatic_card_links_across_months_but_preserves_manual(tmp_path: Path):
    db = init_db(tmp_path / "legacy-links.db")
    soc_id, _, account = seed_society(db, tmp_path)
    bank = add_bank_txn(db, account, "2026-05-10", "CC2", "CREDIT CARD BILL", debit_p=10000)
    expense = add_expense(db, soc_id, "2026-05-01", 10000, "Shop", "Goods", method="Credit Card")
    _add_cc_item(db, soc_id, "2026-05-01", "SHOP", 10000, "old-card")
    db.execute("UPDATE credit_card_items SET linked_bank_txn_id = ? WHERE society_id = ?", (bank, soc_id))
    db.execute(
        """INSERT INTO reconciliation_matches
           (society_id, month_key, bank_txn_id, expense_entry_id, match_tier)
           VALUES (?, '2026-05', ?, ?, 'TIER3_SPLIT_CC')""",
        (soc_id, bank, expense),
    )
    db.execute(
        """INSERT INTO reconciliation_matches
           (society_id, month_key, bank_txn_id, expense_entry_id, match_tier)
           VALUES (?, '2026-05', ?, ?, 'MANUAL_OVERRIDE')""",
        (soc_id, bank, expense),
    )
    db.commit()

    reconcile_month(db, soc_id, "2026-04")
    tiers = [row[0] for row in db.execute(
        "SELECT match_tier FROM reconciliation_matches WHERE month_key = '2026-05'"
    )]
    assert tiers == ["MANUAL_OVERRIDE"]
    assert db.execute("SELECT linked_bank_txn_id FROM credit_card_items").fetchone()[0] is None
    db.close()


def test_remediation_for_known_areas():
    from rwa_audit.engine.controls import remediation_for

    expected = {
        "Completeness (Unrecorded Bank Outflows)": "unrecorded",
        "Receipt Verification (Manual Approval)": "matched",
        "Double Counting (Credit Card)": "unmatched",
        "Fund Separation": "matched",
        "Approval Control": "unmatched",
        "Locked Corporate CC / Encrypted PDFs": None,
    }
    for area, tab in expected.items():
        r = remediation_for(area)
        assert r["target_tab"] == tab, area
        assert r["remediation"].strip(), area


def test_remediation_for_unknown_area_is_generic():
    from rwa_audit.engine.controls import remediation_for

    r = remediation_for("Brand New Control")
    assert r["remediation"].strip()
    assert r["target_tab"] is None


def _bill(db, soc_id, code, file_name, amount_p, bill_date, month_key="2026-04"):
    return db.execute(
        "INSERT INTO vouchers (society_id, voucher_code, month_key, file_path, file_name, file_hash, "
        "ocr_amount_paise, ocr_date) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
        (soc_id, code, month_key, f"/{code}", file_name, code, amount_p, bill_date),
    ).lastrowid


@pytest.mark.parametrize("month_key", ["2026-04", "2026-03"])
def test_equal_bills_prefer_the_one_dated_nearest_before_the_payment(tmp_path: Path, month_key: str):
    db = init_db(tmp_path / "bills.db")
    soc, *_ = seed_society(db, tmp_path)
    add_expense(db, soc, "2026-04-14", 1800000, "Temple Trust", "Contribution")
    _bill(db, soc, "older", "Temple Trust jan.pdf", 1800000, "2026-01-31", month_key)
    _bill(db, soc, "later", "Temple Trust may.pdf", 1800000, "2026-05-02", month_key)
    nearest = _bill(db, soc, "march", "Temple Trust mar.pdf", 1800000, "2026-03-31", month_key)
    db.commit()
    reconcile_month(db, soc, "2026-04")
    linked = db.execute("SELECT voucher_id FROM reconciliation_matches WHERE voucher_id IS NOT NULL").fetchall()
    assert [r[0] for r in linked] == [nearest]


def test_petty_cash_top_up_is_matched_to_its_register_row_without_needing_a_receipt(tmp_path: Path):
    db = init_db(tmp_path / "pc.db")
    soc, _, account = seed_society(db, tmp_path)
    bank = add_bank_txn(db, account, "2026-04-19", "P1", "NEFT/pettycash/CARETAKER", debit_p=500000)
    other = add_expense(db, soc, "2026-04-19", 500000, "Painter", "Wall work", cat="Repairs")
    top_up = add_expense(db, soc, "2026-04-18", 500000, "Caretaker", "Imprest", cat="Petty Cash")
    db.commit()
    summary = reconcile_month(db, soc, "2026-04")
    matches = db.execute(
        "SELECT expense_entry_id FROM reconciliation_matches WHERE bank_txn_id = ? AND match_tier = 'PETTY_CASH'",
        (bank,),
    ).fetchall()
    assert [r[0] for r in matches] == [top_up]
    assert summary["unmatched_register_count"] == 1  # only the painter row
    assert summary["petty_cash"]["withdrawals_paise"] == 500000
    findings = run_rwa_controls(db, soc, "2026-04")
    assert not [f for f in findings if f["area"] == "Receipt Verification (Manual Approval)"]
    assert other != top_up


@pytest.mark.parametrize("description, eligible", [
    ("5 Lifts Annual maintenance", False),
    ("Lift AMC", False),
    ("STP monthly maintenance", False),
    ("Lift replacement", True),
    ("Lift license renewal", True),
    ("STP major repair", True),
    ("Lift motor", True),
])
def test_routine_equipment_maintenance_is_not_capital_spending(description: str, eligible: bool):
    assert _is_corpus_eligible("Maintenance & Repairs", "", description) is eligible


def test_near_split_hint_names_same_vendor_rows_that_almost_add_up():
    row = {"vendor_name": "Guard Co", "payment_method": "NEFT", "txn_date": "2026-04-10"}
    rows = [
        {**row, "source_row_no": 11, "amount_paise": 10000},
        {**row, "source_row_no": 12, "amount_paise": 10100},
        {**row, "source_row_no": 13, "amount_paise": 999, "vendor_name": "Other Trader"},
    ]
    debit = {"narration": "NEFT/GUARD CO/PAY", "txn_date": "2026-04-10", "debit_paise": 20000}
    hint = near_split_hint(debit, rows)
    assert "rows 11, 12" in hint and "₹1.00 more" in hint
    assert near_split_hint({**debit, "debit_paise": 40000}, rows) is None
    assert near_split_hint(debit, rows[:1]) is None

    # Banks often run the payee into one truncated word
    squashed = {**debit, "narration": "IMPS/1/abwatcheries/X/SBIN"}
    named = [{**r, "vendor_name": "AB WATCHERY SERVICES"} for r in rows[:2]]
    assert near_split_hint(squashed, named) is not None
    assert near_split_hint(squashed, rows[:2]) is None


def test_negative_petty_cash_closing_balance_is_a_finding(tmp_path: Path):
    db = init_db(tmp_path / "neg.db")
    soc, *_ = seed_society(db, tmp_path)  # opening imprest ₹5,000
    add_expense(db, soc, "2026-04-07", 623456, "Corner Shop", "Tea", method="Cash")
    db.commit()
    for month in ("2026-04", "2026-05"):
        reconcile_month(db, soc, month)
        finding = next(f for f in run_rwa_controls(db, soc, month) if f["area"] == "Petty Cash Imprest")
        assert (finding["severity"], finding["impact_paise"]) == ("High", 123456)
