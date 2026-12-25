from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from helpers import add_bank_txn, findings_workspace, seed_society
from rwa_audit.db import init_db
from rwa_audit.engine.income import CATEGORIES, classify_credit, income_rows, set_income_category


@pytest.mark.parametrize(
    "narration, fund, bank_cls, expected",
    [
        ("INT.PD:01-04-2026 TO 30-06-2026", "OPERATING", "UNMATCHED", "INTEREST"),
        ("Interest credit for the quarter", "CORPUS", "UNMATCHED", "INTEREST"),
        ("REFUND OF FAILED NEFT", "OPERATING", "UNMATCHED", "REFUND"),
        ("anything", "OPERATING", "REVERSAL", "TRANSFER"),
        ("anything", "CORPUS", "INTERNAL_TRANSFER", "TRANSFER"),
        ("FD MATURITY PROCEEDS", "CORPUS", "UNMATCHED", "TRANSFER"),
        ("UPI/123/A-101 Maintenance", "OPERATING", "UNMATCHED", "MAINTENANCE"),
        ("mystery credit", "OPERATING", "UNMATCHED", "MAINTENANCE"),
        ("mystery credit", "CORPUS", "UNMATCHED", "CORPUS_FUND"),
        ("", "OPERATING", "UNMATCHED", "MAINTENANCE"),
    ],
)
def test_classify_credit(narration, fund, bank_cls, expected):
    assert classify_credit(narration, fund, bank_cls) == expected
    assert expected in CATEGORIES


@pytest.mark.parametrize("narration, expected", [
    ("INF/INFT/0123456789/A101/COLLECTOR", "MAINTENANCE"),
    ("INF/INFT/0012 from corpus", "TRANSFER"),
    ("INF/INFT/0012/CorpusFund", "TRANSFER"),
    ("NEFT/SBIN0001/A101 maintenance", "MAINTENANCE"),
    ("INF/INFT/0012/000111222333", "TRANSFER"),
    ("SELF TRF sweep", "TRANSFER"),
])
def test_inft_credit_is_transfer_only_with_own_account_evidence(narration, expected):
    # A statement with no readable account number is named after its file, e.g. "SBI"
    assert classify_credit(narration, "OPERATING", own_accounts=("000111222333", "SBI")) == expected


def test_income_rows_treats_credit_naming_another_own_account_as_transfer(tmp_path: Path):
    db = init_db(tmp_path / "i.db")
    soc, _, oper = seed_society(db, tmp_path)
    own = add_bank_txn(db, oper, "2026-05-01", "C1", "INF/INFT/9/743001000468", credit_p=300000)
    flat = add_bank_txn(db, oper, "2026-05-02", "C2", "INF/INFT/10/A101/743001000469", credit_p=200000)
    db.commit()
    categories = {r["txn_id"]: r["category"] for r in income_rows(db, soc, ["2026-05"])}
    assert categories == {own: "TRANSFER", flat: "MAINTENANCE"}


def _db_with_credits(tmp_path):
    db = init_db(tmp_path / "i.db")
    soc, corp, oper = seed_society(db, tmp_path)
    t1 = add_bank_txn(db, oper, "2026-04-05", "C1", "UPI/1/A-101", credit_p=300000)
    t2 = add_bank_txn(db, oper, "2026-04-30", "C2", "INT.PD quarterly", credit_p=12000)
    t3 = add_bank_txn(db, oper, "2026-04-07", "D1", "debit", debit_p=5000)
    db.commit()
    return db, soc, t1, t2, t3


def test_income_rows_lists_credits_only_with_auto_category(tmp_path: Path):
    db, soc, t1, t2, _ = _db_with_credits(tmp_path)
    rows = income_rows(db, soc, ["2026-04"])
    assert {r["txn_id"]: (r["category"], r["source"], r["amount_paise"]) for r in rows} == {
        t1: ("MAINTENANCE", "AUTO", 300000),
        t2: ("INTEREST", "AUTO", 12000),
    }


def test_override_wins_and_is_keyed_by_content(tmp_path: Path):
    db, soc, t1, _, _ = _db_with_credits(tmp_path)
    set_income_category(db, soc, t1, "OTHER")
    row = next(r for r in income_rows(db, soc, ["2026-04"]) if r["txn_id"] == t1)
    assert (row["category"], row["source"]) == ("OTHER", "MANUAL")
    # re-importing creates a new row id but the same content key: override must still apply
    old_key = row["content_key"]
    db.execute("UPDATE bank_transactions SET id = 9999 WHERE id = ?", (t1,))
    again = next(r for r in income_rows(db, soc, ["2026-04"]) if r["content_key"] == old_key)
    assert again["category"] == "OTHER"


def test_set_category_rejects_unknown_and_debit(tmp_path: Path):
    db, soc, t1, _, t3 = _db_with_credits(tmp_path)
    with pytest.raises(ValueError):
        set_income_category(db, soc, t1, "BOGUS")
    with pytest.raises(ValueError):
        set_income_category(db, soc, t3, "MAINTENANCE")


def test_income_endpoints(tmp_path: Path):
    client, soc_id = findings_workspace(tmp_path, ["2026-04-05,April,Q2,Utilities,Diesel,Diesel,1000,NEFT,Surya,,"])
    assert client.get(f"/workspaces/{soc_id}/income?months=2027-05").status_code == 400
    ok = client.get(f"/workspaces/{soc_id}/income?months=2026-04")
    assert ok.status_code == 200 and ok.json() == {"rows": [], "categories": list(CATEGORIES)}
    assert client.put(f"/workspaces/{soc_id}/income/99999", json={"category": "OTHER"}).status_code == 404
