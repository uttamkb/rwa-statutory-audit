from pathlib import Path

import pytest

from rwa_audit.db import init_db, content_hash
from rwa_audit.engine.transfers import pair_internal_transfers_and_reversals
from rwa_audit.engine.reconciler import reconcile_month
from rwa_audit.engine.controls import run_rwa_controls


def _seed_society(db, tmp_path: Path):
    soc_id = db.execute(
        "INSERT INTO societies (name, financial_year, workspace_dir, opening_petty_cash_paise) VALUES (?, ?, ?, ?)",
        ("Sanvi", "FY 2026-27", str(tmp_path), 500000),  # ₹5,000 opening petty cash
    ).lastrowid
    corp_id = db.execute(
        "INSERT INTO bank_accounts (society_id, account_no, account_name, fund_type) VALUES (?, ?, ?, ?)",
        (soc_id, "743001000468", "SANVI CORPUS", "CORPUS"),
    ).lastrowid
    oper_id = db.execute(
        "INSERT INTO bank_accounts (society_id, account_no, account_name, fund_type) VALUES (?, ?, ?, ?)",
        (soc_id, "743001000469", "SANVI OPERATING", "OPERATING"),
    ).lastrowid
    return soc_id, corp_id, oper_id


def _add_bank_txn(db, acct_id, txn_date, txn_id, narration, debit_p=0, credit_p=0, bal_p=10000000):
    ck = content_hash(acct_id, txn_date, txn_id, debit_p, credit_p, bal_p)
    return db.execute(
        """
        INSERT INTO bank_transactions (
            account_id, content_key, sno, txn_date, txn_id, narration,
            debit_paise, credit_paise, running_balance_paise, month_key
        ) VALUES (?, ?, 1, ?, ?, ?, ?, ?, ?, ?)
        """,
        (acct_id, ck, txn_date, txn_id, narration, debit_p, credit_p, bal_p, txn_date[:7]),
    ).lastrowid


def _add_expense(db, soc_id, txn_date, amount_p, vendor, desc, cat="Utilities", method="NEFT", approved="", is_nt=0):
    ck = content_hash(soc_id, txn_date, amount_p, method, vendor, desc, is_nt)
    return db.execute(
        """
        INSERT INTO expense_entries (
            society_id, content_key, source_row_no, txn_date, month_key,
            category, description, amount_paise, payment_method, vendor_name,
            approved_by, is_non_expense_transfer
        ) VALUES (?, ?, 2, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (soc_id, ck, txn_date, txn_date[:7], cat, desc, amount_p, method, vendor, approved, is_nt),
    ).lastrowid


def test_internal_transfers_and_reversals_are_paired(tmp_path: Path):
    db = init_db(tmp_path / "t1.db")
    soc_id, corp_id, oper_id = _seed_society(db, tmp_path)

    # Corpus -> Operating internal transfer of ₹50,000
    _add_bank_txn(db, corp_id, "2026-04-05", "T1", "INF/INTERNAL TRF", debit_p=5000000)
    _add_bank_txn(db, oper_id, "2026-04-05", "T2", "INF/INTERNAL TRF", credit_p=5000000)

    # Failed payment auto-reversal on Operating of ₹12,000
    _add_bank_txn(db, oper_id, "2026-04-08", "T3", "IMPS/FAILED", debit_p=1200000)
    _add_bank_txn(db, oper_id, "2026-04-09", "T4", "IMPS/REVERSAL", credit_p=1200000)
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


def test_reconciler_tiered_tds_cc_petty_cash_and_controls(tmp_path: Path):
    db = init_db(tmp_path / "t2.db")
    soc_id, corp_id, oper_id = _seed_society(db, tmp_path)

    # 1. Exact Tier 1 match (Operating)
    _add_bank_txn(db, oper_id, "2026-04-04", "B1", "NEFT/BESCOM ELECTRICITY", debit_p=9455900)
    _add_expense(db, soc_id, "2026-04-04", 9455900, "BESCOM", "Electricity", cat="Utilities", approved="")

    # 2. TDS-Net 2% match: ₹1,00,000 gross register vs ₹98,000 bank debit
    _add_bank_txn(db, oper_id, "2026-04-10", "B2", "NEFT/AS SECURITY SOLUTIONS", debit_p=9800000)
    _add_expense(db, soc_id, "2026-04-10", 10000000, "AS Security", "Security AMC", cat="Security", approved="President")

    # 3. Credit card bill payment (₹35,000) + individual CC swipes in register (must NOT double count)
    _add_bank_txn(db, oper_id, "2026-04-15", "B3", "BIL/ONL/ICICI CREDIT CARD BILL", debit_p=3500000)
    _add_expense(db, soc_id, "2026-04-03", 2000000, "Amazon", "Plumbing parts", cat="Maintenance", method="Credit Card")
    _add_expense(db, soc_id, "2026-04-06", 1500000, "Flipkart", "Bulbs", cat="Maintenance", method="Credit Card")

    # 4. Petty cash ATM withdrawal ₹10,000 + Cash expense ₹4,000
    _add_bank_txn(db, oper_id, "2026-04-12", "B4", "VAT/ATM CASH WITHDRAWAL", debit_p=1000000)
    _add_expense(db, soc_id, "2026-04-14", 400000, "Local Hardware", "Nails", cat="Maintenance", method="Cash")

    # 5. Routine Housekeeping paid from CORPUS (Fund separation violation!)
    _add_bank_txn(db, corp_id, "2026-04-18", "B5", "NEFT/BLUE MART CLEANING", debit_p=800000)
    _add_expense(db, soc_id, "2026-04-18", 800000, "Blue Mart", "Cleaning supplies", cat="Housekeeping")

    # 6. Unrecorded bank debit (₹15,000)
    _add_bank_txn(db, oper_id, "2026-04-22", "B6", "IMPS/UNKNOWN VENDOR", debit_p=1500000)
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
    assert "Approval Control" in areas  # BESCOM ₹94,559 missing Approved By
    db.close()


def test_fiscal_year_bounds_reconcile_month_and_petty_cash_rollforward(tmp_path: Path):
    db = init_db(tmp_path / "fy_bounds.db")
    soc_id, _, oper_id = _seed_society(db, tmp_path)
    _add_bank_txn(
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
    _add_expense(db, soc_id, "2026-03-31", 50000, "Local Shop", "Prior year cash", method="Cash")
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


def test_card_statement_items_link_unique_card_expenses_only(tmp_path: Path):
    db = init_db(tmp_path / "cc.db")
    soc_id, _corp, oper_id = _seed_society(db, tmp_path)
    pay_id = _add_bank_txn(db, oper_id, "2026-04-15", "CC1", "BIL/BPAY/001/I CICI BANK CRED/001", debit_p=2000000)
    amazon = _add_expense(db, soc_id, "2026-04-06", 1420300, "Amazon", "Monitors", method="Credit Card")
    swiggy = _add_expense(db, soc_id, "2026-04-06", 280500, "Swiggy Instamart", "Induction", method="Credit Card")
    # two identical-amount rows, two identical statement lines -> ambiguous, must stay unlinked
    twin_a = _add_expense(db, soc_id, "2026-04-11", 19200, "Flipkart", "Tools A", method="Credit Card")
    twin_b = _add_expense(db, soc_id, "2026-04-11", 19200, "Flipkart", "Tools B", method="Credit Card")
    lonely = _add_expense(db, soc_id, "2026-04-13", 22219, "Zomato", "Tea", method="Credit Card")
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
    assert linked == {amazon: pay_id, swiggy: pay_id}
    assert twin_a not in linked and twin_b not in linked and lonely not in linked
    assert rec["cc_items_linked"] == 2
    assert rec["cc_items_ambiguous"] == 2  # the two Flipkart statement lines
    # idempotent: a second run gives the same links
    assert reconcile_month(db, soc_id, "2026-04")["cc_items_linked"] == 2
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
