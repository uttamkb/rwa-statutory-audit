from pathlib import Path

import pytest

from helpers import add_bank_txn, add_expense, seed_society
from rwa_audit.db import content_hash, init_db
from rwa_audit.engine.reconciler import reconcile_month
from rwa_audit.engine.stitcher import apply_override, delete_override, stitch_period, unlink_voucher


def _db(tmp_path: Path):
    db = init_db(tmp_path / "t.db")
    soc, corp, oper = seed_society(db, tmp_path)
    return db, soc, corp, oper


def _voucher(db, soc, code="V1", month="2026-04"):
    return db.execute(
        """
        INSERT INTO vouchers (society_id, voucher_code, month_key, file_path, file_name, file_hash, file_type)
        VALUES (?, ?, ?, 'p', ?, ?, 'jpg')
        """,
        (soc, code, month, f"{code}.jpg", content_hash(code)),
    ).lastrowid


def _match_rows(db, **where):
    cond = " AND ".join(f"{k} = ?" for k in where) or "1=1"
    return db.execute(f"SELECT * FROM reconciliation_matches WHERE {cond}", tuple(where.values())).fetchall()


def test_apply_override_rejects_unknown_target_type(tmp_path: Path):
    db, soc, *_ = _db(tmp_path)
    with pytest.raises(ValueError, match="Unsupported target_type"):
        apply_override(db, soc, "2026-04", "NOPE", 1, "X", "")


def test_apply_override_rejects_missing_target(tmp_path: Path):
    db, soc, *_ = _db(tmp_path)
    with pytest.raises(ValueError, match="not found"):
        apply_override(db, soc, "2026-04", "BANK_TXN", 999, "VERIFIED_EXCEPTION", "")


def test_delete_bank_override_restores_unmatched(tmp_path: Path):
    db, soc, _, oper = _db(tmp_path)
    bt = add_bank_txn(db, oper, "2026-04-10", "T1", "MYSTERY PAYMENT", debit_p=123400)
    db.commit()
    reconcile_month(db, soc, "2026-04")
    ov = apply_override(db, soc, "2026-04", "BANK_TXN", bt, "VERIFIED_EXCEPTION", "checked")
    assert db.execute("SELECT classification FROM bank_transactions WHERE id=?", (bt,)).fetchone()[0] == "VERIFIED_EXCEPTION"
    assert len(_match_rows(db, bank_txn_id=bt, match_tier="MANUAL_OVERRIDE")) == 1

    assert delete_override(db, soc, ov) == "2026-04"
    assert db.execute("SELECT classification FROM bank_transactions WHERE id=?", (bt,)).fetchone()[0] == "UNMATCHED"
    assert _match_rows(db, bank_txn_id=bt, match_tier="MANUAL_OVERRIDE") == []
    assert db.execute("SELECT COUNT(*) FROM monthly_overrides").fetchone()[0] == 0


def test_delete_voucher_override_detaches_voucher(tmp_path: Path):
    db, soc, *_ = _db(tmp_path)
    exp = add_expense(db, soc, "2026-04-05", 50000, "Shop", "Supplies")
    v = _voucher(db, soc)
    db.commit()
    ov = apply_override(db, soc, "2026-04", "EXPENSE_VOUCHER", exp, "VOUCHED", "", linked_id=v)
    assert len(_match_rows(db, expense_entry_id=exp, voucher_id=v)) == 1
    delete_override(db, soc, ov)
    assert _match_rows(db, expense_entry_id=exp) == []  # override-only row removed


def test_delete_override_unknown_id_raises(tmp_path: Path):
    db, soc, *_ = _db(tmp_path)
    with pytest.raises(ValueError, match="not found"):
        delete_override(db, soc, 12345)


def test_unlink_voucher_clears_voucher_and_override(tmp_path: Path):
    db, soc, *_ = _db(tmp_path)
    exp = add_expense(db, soc, "2026-04-05", 50000, "Shop", "Supplies")
    v = _voucher(db, soc)
    db.commit()
    apply_override(db, soc, "2026-04", "EXPENSE_VOUCHER", exp, "VOUCHED", "", linked_id=v)
    unlink_voucher(db, soc, exp)
    assert _match_rows(db, voucher_id=v) == []
    assert db.execute("SELECT COUNT(*) FROM monthly_overrides").fetchone()[0] == 0


def test_unlink_voucher_unknown_expense_raises(tmp_path: Path):
    db, soc, *_ = _db(tmp_path)
    with pytest.raises(ValueError, match="not found"):
        unlink_voucher(db, soc, 999)


def test_stitch_period_empty_months_returns_zero_summary(tmp_path: Path):
    db, soc, *_ = _db(tmp_path)
    assert stitch_period(db, soc, []) == {"months": [], "cross_month_matches": 0, "unrecorded_bank_debits_count": 0}


def test_stitch_period_is_idempotent(tmp_path: Path):
    db, soc, _, oper = _db(tmp_path)
    add_bank_txn(db, oper, "2026-04-30", "T1", "PAYMENT TO ABC", debit_p=250000)
    add_expense(db, soc, "2026-05-03", 250000, "ABC Services", "Service")
    db.commit()
    for mk in ("2026-04", "2026-05"):
        reconcile_month(db, soc, mk)
    first = stitch_period(db, soc, ["2026-04", "2026-05"])
    rows_first = len(_match_rows(db, match_tier="CROSS_MONTH_TIMING"))
    second = stitch_period(db, soc, ["2026-04", "2026-05"])
    assert first["cross_month_matches"] == second["cross_month_matches"] == 1
    assert len(_match_rows(db, match_tier="CROSS_MONTH_TIMING")) == rows_first == 1


def test_receipt_review_survives_reconciliation_and_reopening(tmp_path: Path):
    db, soc, *_ = _db(tmp_path)
    april = add_expense(db, soc, "2026-04-05", 50000, "Shop", "Supplies")
    bill = _voucher(db, soc, "Shop")
    db.commit()
    reconcile_month(db, soc, "2026-04")
    assert _match_rows(db, expense_entry_id=april, voucher_id=bill)
    db.execute(
        "INSERT INTO receipt_reviews (society_id, expense_content_key, voucher_file_hash) "
        "SELECT e.society_id, e.content_key, v.file_hash FROM expense_entries e, vouchers v "
        "WHERE e.id = ? AND v.id = ?",
        (april, bill),
    )
    db.commit()
    reconcile_month(db, soc, "2026-04")
    db.close()
    db = init_db(tmp_path / "t.db")
    assert db.execute(
        "SELECT COUNT(*) FROM receipt_reviews rr "
        "JOIN expense_entries e ON e.content_key = rr.expense_content_key "
        "JOIN vouchers v ON v.file_hash = rr.voucher_file_hash "
        "JOIN reconciliation_matches m ON m.expense_entry_id = e.id AND m.voucher_id = v.id "
        "WHERE rr.society_id = ? AND e.id = ?",
        (soc, april),
    ).fetchone()[0] == 1
    db.close()


def test_receipt_review_change_and_unlink_leave_shared_sibling_untouched(tmp_path: Path):
    db, soc, *_ = _db(tmp_path)
    april = add_expense(db, soc, "2026-04-05", 50000, "Shop", "April")
    may = add_expense(db, soc, "2026-05-05", 50000, "Shop", "May")
    shared = _voucher(db, soc, "Shared")
    replacement = _voucher(db, soc, "Replacement")
    db.commit()
    apply_override(db, soc, "2026-04", "EXPENSE_VOUCHER", april, "VOUCHED", "", linked_id=shared)
    apply_override(db, soc, "2026-05", "EXPENSE_VOUCHER", may, "VOUCHED", "", linked_id=shared)
    apply_override(db, soc, "2026-04", "EXPENSE_VOUCHER", april, "VOUCHED", "", linked_id=replacement)

    reviews = dict(db.execute(
        "SELECT e.id, rr.voucher_file_hash FROM receipt_reviews rr "
        "JOIN expense_entries e ON e.content_key = rr.expense_content_key "
        "WHERE rr.society_id = ?",
        (soc,),
    ).fetchall())
    assert reviews == {april: content_hash("Replacement"), may: content_hash("Shared")}

    unlink_voucher(db, soc, april)
    reviews = dict(db.execute(
        "SELECT e.id, rr.voucher_file_hash FROM receipt_reviews rr "
        "JOIN expense_entries e ON e.content_key = rr.expense_content_key "
        "WHERE rr.society_id = ?",
        (soc,),
    ).fetchall())
    assert reviews == {may: content_hash("Shared")}
    assert _match_rows(db, expense_entry_id=may, voucher_id=shared)


def test_confirmed_auto_link_survives_reconciliation_when_bill_is_shared(tmp_path: Path):
    db, soc, *_ = _db(tmp_path)
    april = add_expense(db, soc, "2026-04-05", 50000, "Shop", "April")
    may = add_expense(db, soc, "2026-05-05", 50000, "Shop", "May")
    shared = _voucher(db, soc, "Shop")
    db.commit()
    reconcile_month(db, soc, "2026-04")
    assert _match_rows(db, expense_entry_id=april, voucher_id=shared)
    db.execute(
        "INSERT INTO reconciliation_matches (society_id, month_key, expense_entry_id, voucher_id, match_tier) "
        "VALUES (?, '2026-05', ?, ?, 'MANUAL_OVERRIDE')",
        (soc, may, shared),
    )
    db.execute(
        "INSERT INTO receipt_reviews (society_id, expense_content_key, voucher_file_hash) "
        "SELECT e.society_id, e.content_key, v.file_hash FROM expense_entries e, vouchers v "
        "WHERE e.id = ? AND v.id = ?",
        (april, shared),
    )
    db.commit()

    reconcile_month(db, soc, "2026-04")
    reconcile_month(db, soc, "2026-05")
    assert _match_rows(db, expense_entry_id=april, voucher_id=shared)
    assert _match_rows(db, expense_entry_id=may, voucher_id=shared)
    assert db.execute("SELECT COUNT(*) FROM receipt_reviews").fetchone()[0] == 1
