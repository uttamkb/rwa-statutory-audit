from pathlib import Path

from helpers import add_bank_txn, add_expense, findings_workspace, seed_society
from rwa_audit.db import init_db
from rwa_audit.exporters.statements import build_statements


def _setup(tmp_path):
    db = init_db(tmp_path / "s.db")
    soc, corp, oper = seed_society(db, tmp_path)
    return db, soc, corp, oper


def test_receipts_exclude_internal_transfer_both_legs(tmp_path: Path):
    db, soc, corp, oper = _setup(tmp_path)
    add_bank_txn(db, oper, "2026-04-02", "M1", "UPI/1/A-101", credit_p=300000, bal_p=1300000)
    t_out = add_bank_txn(db, corp, "2026-04-03", "X1", "INF/INFT/to operating", debit_p=50000, bal_p=950000)
    t_in = add_bank_txn(db, oper, "2026-04-03", "X2", "INF/INFT/from corpus", credit_p=50000, bal_p=1350000)
    db.execute("UPDATE bank_transactions SET classification='INTERNAL_TRANSFER' WHERE id IN (?,?)", (t_out, t_in))
    db.commit()
    st = build_statements(db, soc, ["2026-04"])
    assert st["receipts"] == [{"category": "MAINTENANCE", "amount_paise": 300000}]
    assert st["total_receipts_paise"] == 300000


def test_payments_by_category_exclude_non_expense_transfers(tmp_path: Path):
    db, soc, corp, oper = _setup(tmp_path)
    add_expense(db, soc, "2026-04-05", 100000, "BESCOM", "power", cat="Utilities")
    add_expense(db, soc, "2026-04-06", 40000, "Surya", "diesel", cat="Utilities")
    add_expense(db, soc, "2026-04-07", 70000, "Guard Co", "security", cat="Security")
    add_expense(db, soc, "2026-04-08", 999900, "Sweep", "fd", cat="Transfer", is_nt=1)
    st = build_statements(db, soc, ["2026-04"])
    assert st["payments"] == [
        {"category": "Utilities", "amount_paise": 140000},
        {"category": "Security", "amount_paise": 70000},
    ]
    assert st["total_payments_paise"] == 210000


def test_reconciling_difference_is_exposed_not_hidden(tmp_path: Path):
    db, soc, corp, oper = _setup(tmp_path)
    add_bank_txn(db, oper, "2026-04-05", "D1", "NEFT unknown payee", debit_p=5000, bal_p=95000)
    st = build_statements(db, soc, ["2026-04"])
    assert (st["opening_total_paise"], st["closing_total_paise"]) == (100000, 95000)
    assert st["total_payments_paise"] == 0
    assert st["reconciling_difference_paise"] == -5000
    assert st["surplus_paise"] == 0


def test_empty_months_return_zeros(tmp_path: Path):
    db, soc, *_ = _setup(tmp_path)
    st = build_statements(db, soc, ["2026-04"])
    assert st["receipts"] == [] and st["payments"] == []
    assert st["total_receipts_paise"] == st["total_payments_paise"] == st["reconciling_difference_paise"] == 0
    assert build_statements(db, soc, [])["closing_total_paise"] == 0


def test_fingerprint_changes_when_amount_changes_and_is_stable_otherwise(tmp_path: Path):
    db, soc, corp, oper = _setup(tmp_path)
    add_expense(db, soc, "2026-04-05", 100000, "BESCOM", "power")
    a = build_statements(db, soc, ["2026-04"])["fingerprint"]
    assert a == build_statements(db, soc, ["2026-04"])["fingerprint"] and len(a) == 64
    add_expense(db, soc, "2026-04-09", 100, "Tea", "tea")
    assert build_statements(db, soc, ["2026-04"])["fingerprint"] != a


def test_statements_endpoint_rejects_out_of_scope_month(tmp_path: Path):
    client, soc_id = findings_workspace(tmp_path, ["2026-04-05,April,Q2,Utilities,Diesel,Diesel,1000,NEFT,Surya,,"])
    assert client.get(f"/workspaces/{soc_id}/statements?months=2027-05").status_code == 400
    ok = client.get(f"/workspaces/{soc_id}/statements?months=2026-04")
    assert ok.status_code == 200
    assert ok.json()["payments"] == [{"category": "Utilities", "amount_paise": 100000}]
