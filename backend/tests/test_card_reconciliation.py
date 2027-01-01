from pathlib import Path
import hashlib

import pytest

from helpers import add_bank_txn, add_expense, seed_society
from rwa_audit.db import init_db


@pytest.fixture
def card_case(tmp_path: Path):
    conn = init_db(tmp_path / "card.db")
    society_id, _, account_id = seed_society(conn, tmp_path)
    conn.execute(
        "UPDATE bank_accounts SET statement_start = '2026-03-01', statement_end = '2026-06-30' WHERE id = ?",
        (account_id,),
    )
    statement_id = conn.execute(
        """INSERT INTO card_statements
           (society_id, file_hash, source_path, period_start, period_end,
            opening_paise, purchases_paise, payments_credits_paise, total_due_paise, complete)
           VALUES (?, 'hash', '/synthetic.pdf', '2026-03-17', '2026-04-16',
                   50000, 30000, 55000, 25000, 1)""",
        (society_id,),
    ).lastrowid
    for number, (kind, amount) in enumerate(
        [("purchase", 10000), ("purchase", 10000), ("purchase", 10000),
         ("refund", 5000), ("payment", 50000)], 1
    ):
        conn.execute(
            """INSERT INTO card_statement_lines
               (statement_id, source_key, page, line, txn_date, merchant, amount_paise, kind)
               VALUES (?, ?, 1, ?, '2026-04-01', 'Synthetic merchant', ?, ?)""",
            (statement_id, f"line-{number}", number, amount, kind),
        )
    bank_id = add_bank_txn(
        conn, account_id, "2026-05-01", "payment", "ICICI CREDIT CARD BILL", debit_p=25000,
    )
    yield conn, society_id, account_id, statement_id, bank_id
    conn.close()


def test_settlement_uses_unique_exact_payment_in_following_month(card_case):
    from rwa_audit.engine.card_reconciliation import get_card_month, refresh_card_reconciliation

    conn, society_id, _, _, bank_id = card_case
    refresh_card_reconciliation(conn, society_id)
    statement = get_card_month(conn, society_id, "2026-04")["statements"][0]
    assert statement["balance_status"] == "balanced"
    assert statement["settlement_status"] == "settled"
    assert statement["bank_txn_id"] == bank_id


@pytest.mark.parametrize(
    "change, expected_balance, expected_settlement",
    [
        ("UPDATE card_statements SET total_due_paise = NULL, complete = 0", "unknown", "unknown"),
        ("UPDATE card_statements SET total_due_paise = 26000, complete = 0", "unbalanced", "review"),
        ("UPDATE card_statements SET complete = 0", "unknown", "unknown"),
    ],
)
def test_settlement_never_proves_incomplete_or_unbalanced_statement(
    card_case, change, expected_balance, expected_settlement
):
    from rwa_audit.engine.card_reconciliation import get_card_month, refresh_card_reconciliation

    conn, society_id, _, _, _ = card_case
    conn.execute(change)
    refresh_card_reconciliation(conn, society_id)
    statement = get_card_month(conn, society_id, "2026-04")["statements"][0]
    assert statement["balance_status"] == expected_balance
    assert statement["settlement_status"] == expected_settlement
    assert statement["bank_txn_id"] is None


def test_settlement_duplicate_payments_and_statements_require_review(card_case):
    from rwa_audit.engine.card_reconciliation import get_card_month, refresh_card_reconciliation

    conn, society_id, account_id, _, bank_id = card_case
    other_bank = add_bank_txn(conn, account_id, "2026-05-02", "payment2", "CREDIT CARD BILL", debit_p=25000)
    refresh_card_reconciliation(conn, society_id)
    assert get_card_month(conn, society_id, "2026-04")["statements"][0]["settlement_status"] == "review"
    conn.execute("DELETE FROM bank_transactions WHERE id = ?", (other_bank,))
    other_statement = conn.execute(
        """INSERT INTO card_statements
           (society_id, file_hash, source_path, period_start, period_end,
            opening_paise, purchases_paise, payments_credits_paise, total_due_paise, complete)
           VALUES (?, 'other-hash', '/other.pdf', '2026-03-17', '2026-04-16',
                   50000, 30000, 55000, 25000, 1)""",
        (society_id,),
    ).lastrowid
    conn.execute(
        """INSERT INTO card_statement_lines
           (statement_id, source_key, page, line, txn_date, merchant, amount_paise, kind)
           SELECT ?, source_key, page, line, txn_date, merchant, amount_paise, kind
           FROM card_statement_lines WHERE statement_id = ?""",
        (other_statement, card_case[3]),
    )
    refresh_card_reconciliation(conn, society_id)
    statements = get_card_month(conn, society_id, "2026-04")["statements"]
    assert all(statement["settlement_status"] == "review" for statement in statements)
    assert all(statement["bank_txn_id"] is None for statement in statements)
    assert bank_id is not None


def test_settlement_missing_payment_is_not_proof_of_nonpayment(card_case):
    from rwa_audit.engine.card_reconciliation import get_card_month, refresh_card_reconciliation

    conn, society_id, account_id, _, bank_id = card_case
    conn.execute("DELETE FROM bank_transactions WHERE id = ?", (bank_id,))
    refresh_card_reconciliation(conn, society_id)
    statement = get_card_month(conn, society_id, "2026-04")["statements"][0]
    assert statement["settlement_status"] == "review"
    assert any("payment not found" in issue.lower() for issue in statement["issues"])

    conn.execute("UPDATE bank_accounts SET statement_start = '', statement_end = '' WHERE id = ?", (account_id,))
    refresh_card_reconciliation(conn, society_id)
    assert get_card_month(conn, society_id, "2026-04")["statements"][0]["settlement_status"] == "unknown"


def test_settlement_manual_undo_and_as_of_nonpayment_are_reversible(card_case):
    from rwa_audit.engine.card_reconciliation import (
        CardConflictError, get_card_month, refresh_card_reconciliation, set_card_decision,
    )

    conn, society_id, _, statement_id, bank_id = card_case
    refresh_card_reconciliation(conn, society_id)
    set_card_decision(conn, society_id, "unlink_settlement", statement_id, [], "Not this payment")
    refresh_card_reconciliation(conn, society_id)
    assert get_card_month(conn, society_id, "2026-04")["statements"][0]["bank_txn_id"] is None
    with pytest.raises(CardConflictError):
        set_card_decision(conn, society_id, "mark_unpaid", statement_id, [], "No date")
    set_card_decision(conn, society_id, "mark_unpaid", statement_id, [], "2026-06-01: Bank evidence reviewed")
    assert get_card_month(conn, society_id, "2026-04")["statements"][0]["settlement_status"] == "unpaid"
    set_card_decision(conn, society_id, "unlink_settlement", statement_id, [], "Reopen")
    assert get_card_month(conn, society_id, "2026-04")["statements"][0]["settlement_status"] != "unpaid"
    set_card_decision(conn, society_id, "link_settlement", statement_id, [bank_id], "Verified")
    assert get_card_month(conn, society_id, "2026-04")["statements"][0]["settlement_status"] == "settled"


def test_purchase_group_allocation_is_proposed_then_confirmed_and_reopened(card_case):
    from rwa_audit.engine.card_reconciliation import get_card_month, refresh_card_reconciliation, set_card_decision

    conn, society_id, _, statement_id, _ = card_case
    lines = [row[0] for row in conn.execute(
        "SELECT id FROM card_statement_lines WHERE statement_id = ? AND kind = 'purchase' ORDER BY id",
        (statement_id,),
    )]
    conn.execute("UPDATE card_statement_lines SET txn_date = '2026-03-20' WHERE id IN (?, ?)", lines[:2])
    expense = add_expense(conn, society_id, "2026-04-04", 30000, "Synthetic merchant", "Grouped", method="Credit Card")
    set_card_decision(conn, society_id, "link_expense", expense, lines, "Grouped charges")
    refresh_card_reconciliation(conn, society_id)
    allocation = get_card_month(conn, society_id, "2026-04")["allocations"][0]
    assert allocation["amount_paise"] == 30000
    assert allocation["months"] == {"2026-03": 20000, "2026-04": 10000}
    assert allocation["review_status"] == "proposed"
    assert conn.execute("SELECT amount_paise FROM expense_entries WHERE id = ?", (expense,)).fetchone()[0] == 30000

    set_card_decision(conn, society_id, "confirm_allocation", expense, [], "Reviewed")
    assert get_card_month(conn, society_id, "2026-04")["allocations"][0]["review_status"] == "confirmed"
    set_card_decision(conn, society_id, "unlink_expense", lines[0], [], "Undo")
    assert get_card_month(conn, society_id, "2026-04")["allocations"][0]["review_status"] == "proposed"


def test_purchase_auto_matching_requires_unique_candidates_and_respects_rejection(card_case):
    from rwa_audit.engine.card_reconciliation import get_card_month, refresh_card_reconciliation, set_card_decision

    conn, society_id, _, statement_id, _ = card_case
    conn.execute("UPDATE card_statement_lines SET merchant = 'Different' WHERE statement_id = ? AND line IN (2, 3)", (statement_id,))
    expense = add_expense(conn, society_id, "2026-04-02", 10000, "Synthetic merchant", "Purchase", method="Credit Card")
    line = conn.execute("SELECT id FROM card_statement_lines WHERE statement_id = ? AND line = 1", (statement_id,)).fetchone()[0]
    refresh_card_reconciliation(conn, society_id)
    purchases = get_card_month(conn, society_id, "2026-04")["purchases"]
    assert next(item for item in purchases if item["line_id"] == line)["expense_entry_id"] == expense
    set_card_decision(conn, society_id, "unlink_expense", line, [], "Not this charge")
    refresh_card_reconciliation(conn, society_id)
    assert next(item for item in get_card_month(conn, society_id, "2026-04")["purchases"] if item["line_id"] == line)["expense_entry_id"] is None


def test_purchase_pending_without_covering_statement_and_group_must_not_overallocate(card_case):
    from rwa_audit.engine.card_reconciliation import (
        CardConflictError, get_card_month, refresh_card_reconciliation, set_card_decision,
    )

    conn, society_id, _, statement_id, _ = card_case
    pending = add_expense(conn, society_id, "2026-05-01", 10000, "Merchant", "Pending", method="Credit Card")
    expense = add_expense(conn, society_id, "2026-04-03", 15000, "Merchant", "Group", method="Credit Card")
    lines = [row[0] for row in conn.execute(
        "SELECT id FROM card_statement_lines WHERE statement_id = ? AND kind = 'purchase' ORDER BY id",
        (statement_id,),
    )]
    with pytest.raises(CardConflictError):
        set_card_decision(conn, society_id, "link_expense", expense, lines[:2], "Invalid sum")
    refresh_card_reconciliation(conn, society_id)
    purchases = get_card_month(conn, society_id, "2026-05")["purchases"]
    assert next(item for item in purchases if item["expense_entry_id"] == pending)["purchase_status"] == "pending"


def _voucher(conn, society_id, name, vendor, confidence, amount=10000, txn_date="2026-04-01"):
    database_path = Path(conn.execute("PRAGMA database_list").fetchone()[2])
    receipt = database_path.parent / f"{name}.pdf"
    receipt.write_bytes(f"synthetic {name}".encode())
    return conn.execute(
        """INSERT INTO vouchers
           (society_id, voucher_code, month_key, file_path, file_name, file_hash,
            ocr_vendor, ocr_date, ocr_amount_paise, ocr_confidence)
           VALUES (?, ?, '2026-04', ?, ?, ?, ?, ?, ?, ?)""",
        (society_id, name, str(receipt), f"{name}.pdf", hashlib.sha256(receipt.read_bytes()).hexdigest(), vendor, txn_date, amount, confidence),
    ).lastrowid


def test_receipt_per_charge_verification_and_aggregate_review(card_case):
    from rwa_audit.engine.card_reconciliation import get_card_month, refresh_card_reconciliation, set_card_decision
    from rwa_audit.engine.receipt_reviews import reconciled_receipt_reviews

    conn, society_id, _, statement_id, _ = card_case
    lines = [row[0] for row in conn.execute(
        "SELECT id FROM card_statement_lines WHERE statement_id = ? AND kind = 'purchase' ORDER BY id",
        (statement_id,),
    )]
    for line, merchant in zip(lines, ("Grocery Shop", "Bakery Shop", "Cafe House")):
        conn.execute("UPDATE card_statement_lines SET merchant = ? WHERE id = ?", (merchant, line))
    expense = add_expense(conn, society_id, "2026-04-04", 30000, "Various", "Grouped", method="Credit Card")
    set_card_decision(conn, society_id, "link_expense", expense, lines, "Grouped charges")
    grocery = _voucher(conn, society_id, "grocery", "Grocery Shop", "MANUAL")
    conn.execute("UPDATE vouchers SET card_manual_details_verified = 1 WHERE id = ?", (grocery,))
    bakery = _voucher(conn, society_id, "bakery", "Bakery Shop", "IMAGE_OCR")
    _voucher(conn, society_id, "cafe-one", "Cafe House", "PDF_TEXT")
    _voucher(conn, society_id, "cafe-two", "Cafe House", "PDF_TEXT")

    refresh_card_reconciliation(conn, society_id)
    purchases = {p["line_id"]: p for p in get_card_month(conn, society_id, "2026-04")["purchases"] if p["line_id"]}
    assert purchases[lines[0]]["receipt_status"] == "auto_verified"
    assert purchases[lines[1]]["receipt_status"] == "suggested"
    assert purchases[lines[2]]["receipt_status"] == "suggested"
    set_card_decision(conn, society_id, "link_receipt", lines[1], [bakery], "Inspected")
    set_card_decision(conn, society_id, "reject_receipt_suggestion", lines[2], purchases[lines[2]]["candidate_voucher_ids"][:1], "Not this")
    set_card_decision(conn, society_id, "reject_receipt_suggestion", lines[2], purchases[lines[2]]["candidate_voucher_ids"][1:], "Not this")
    refresh_card_reconciliation(conn, society_id)

    purchases = {p["line_id"]: p for p in get_card_month(conn, society_id, "2026-04")["purchases"] if p["line_id"]}
    assert [purchases[line]["receipt_status"] for line in lines] == ["auto_verified", "human_verified", "unlinked"]
    review = next(row for row in reconciled_receipt_reviews(conn, society_id, ["2026-04"]) if row["id"] == expense)
    assert review["receipt_review_status"] == "suggested"
    assert review["missing_charge_receipts"] == 1


def test_receipt_undo_prevents_automatic_relink_and_reuse(card_case):
    from rwa_audit.engine.card_reconciliation import (
        CardConflictError, get_card_month, refresh_card_reconciliation, set_card_decision,
    )

    conn, society_id, _, statement_id, _ = card_case
    lines = [row[0] for row in conn.execute(
        "SELECT id FROM card_statement_lines WHERE statement_id = ? AND kind = 'purchase' ORDER BY id",
        (statement_id,),
    )]
    voucher = _voucher(conn, society_id, "receipt", "Synthetic merchant", "MANUAL")
    set_card_decision(conn, society_id, "link_receipt", lines[0], [voucher], "Checked")
    with pytest.raises(CardConflictError):
        set_card_decision(conn, society_id, "link_receipt", lines[1], [voucher], "Already used")
    set_card_decision(conn, society_id, "unlink_receipt", lines[0], [], "Undo")
    refresh_card_reconciliation(conn, society_id)
    purchase = next(p for p in get_card_month(conn, society_id, "2026-04")["purchases"] if p["line_id"] == lines[0])
    assert purchase["voucher_id"] is None


def test_receipt_review_becomes_stale_when_corrected_evidence_changes(card_case):
    from rwa_audit.engine.card_reconciliation import get_card_month, refresh_card_reconciliation, set_card_decision

    conn, society_id, _, statement_id, _ = card_case
    line = conn.execute(
        "SELECT id FROM card_statement_lines WHERE statement_id = ? AND kind = 'purchase' ORDER BY id LIMIT 1",
        (statement_id,),
    ).fetchone()[0]
    voucher = _voucher(conn, society_id, "corrected", "Synthetic merchant", "MANUAL")
    set_card_decision(conn, society_id, "link_receipt", line, [voucher], "Inspected")
    conn.execute("UPDATE vouchers SET ocr_amount_paise = 15000 WHERE id = ?", (voucher,))
    refresh_card_reconciliation(conn, society_id)
    purchase = next(p for p in get_card_month(conn, society_id, "2026-04")["purchases"] if p["line_id"] == line)
    assert purchase["receipt_status"] == "stale"
    assert purchase["voucher_id"] is None
    assert any(item["link_type"] == "receipt" and item["linked_id"] == voucher and item["note"] == "Inspected" for item in purchase["stale_links"])
    assert conn.execute("SELECT stale FROM card_receipt_links WHERE line_id = ?", (line,)).fetchone()[0] == 1


def test_stale_receipt_can_be_replaced_without_losing_review_history(card_case):
    from rwa_audit.engine.card_reconciliation import get_card_month, refresh_card_reconciliation, set_card_decision

    conn, society_id, _, statement_id, _ = card_case
    line = conn.execute(
        "SELECT id FROM card_statement_lines WHERE statement_id = ? AND kind = 'purchase' LIMIT 1", (statement_id,),
    ).fetchone()[0]
    original = _voucher(conn, society_id, "original", "Synthetic merchant", "MANUAL")
    replacement = _voucher(conn, society_id, "replacement", "Synthetic merchant", "MANUAL")
    set_card_decision(conn, society_id, "link_receipt", line, [original], "Original review")
    conn.execute("UPDATE vouchers SET ocr_amount_paise = 15000 WHERE id = ?", (original,))
    refresh_card_reconciliation(conn, society_id)
    set_card_decision(conn, society_id, "link_receipt", line, [replacement], "Replacement review")
    purchase = next(p for p in get_card_month(conn, society_id, "2026-04")["purchases"] if p["line_id"] == line)
    assert purchase["voucher_id"] == replacement
    assert purchase["receipt_status"] == "human_verified"
    assert any(item["link_type"] == "receipt" and item["linked_id"] == original and item["note"] == "Original review" for item in purchase["stale_links"])
    history = conn.execute(
        "SELECT linked_id FROM card_link_history WHERE link_type = 'receipt' AND target_id = ?", (line,),
    ).fetchall()
    assert [row["linked_id"] for row in history] == [original]


def test_changed_tracker_evidence_invalidates_manual_link_and_allocation(card_case):
    from rwa_audit.engine.card_reconciliation import get_card_month, refresh_card_reconciliation, set_card_decision

    conn, society_id, _, statement_id, _ = card_case
    line = conn.execute(
        "SELECT id FROM card_statement_lines WHERE statement_id = ? AND kind = 'purchase' LIMIT 1", (statement_id,),
    ).fetchone()[0]
    expense = add_expense(conn, society_id, "2026-04-01", 10000, "Synthetic merchant", "Purchase", method="Credit Card")
    set_card_decision(conn, society_id, "link_expense", expense, [line], "Reviewed")
    set_card_decision(conn, society_id, "confirm_allocation", expense, [], "Reviewed")
    conn.execute("UPDATE expense_entries SET amount_paise = 9000 WHERE id = ?", (expense,))
    refresh_card_reconciliation(conn, society_id)
    purchase = next(p for p in get_card_month(conn, society_id, "2026-04")["purchases"] if p["line_id"] == line)
    assert purchase["purchase_status"] == "stale"
    assert purchase["expense_entry_id"] is None
    assert purchase["receipt_status"] != "stale"
    assert purchase["statement_active"] is True
    decision = conn.execute(
        "SELECT stale FROM card_decisions WHERE action = 'confirm_allocation' AND target_id = ?", (expense,),
    ).fetchone()
    assert decision["stale"] == 1


def test_changed_bank_evidence_invalidates_manual_settlement(card_case):
    from rwa_audit.engine.card_reconciliation import get_card_month, refresh_card_reconciliation, set_card_decision

    conn, society_id, _, statement, bank_id = card_case
    set_card_decision(conn, society_id, "link_settlement", statement, [bank_id], "Reviewed")
    conn.execute("UPDATE bank_transactions SET debit_paise = 24000 WHERE id = ?", (bank_id,))
    refresh_card_reconciliation(conn, society_id)
    view = get_card_month(conn, society_id, "2026-04")["statements"][0]
    assert view["settlement_status"] != "settled"
    assert view["bank_txn_id"] is None
    assert view["stale_settlements"][0]["linked_id"] == bank_id
    assert view["stale_settlements"][0]["note"] == "Reviewed"
    assert conn.execute("SELECT stale FROM card_settlements WHERE statement_id = ?", (statement,)).fetchone()[0] == 1


def test_stale_statement_discloses_nonpayment_decision(card_case):
    from rwa_audit.engine.card_reconciliation import get_card_month, set_card_decision

    conn, society_id, _, statement, _ = card_case
    set_card_decision(conn, society_id, "mark_unpaid", statement, [], "2026-06-01: Reviewed bank records")
    conn.execute("UPDATE card_statements SET active = 0 WHERE id = ?", (statement,))
    conn.execute("UPDATE card_decisions SET stale = 1 WHERE target_type = 'statement' AND target_id = ?", (statement,))
    view = get_card_month(conn, society_id, "2026-04")["statements"][0]
    assert view["settlement_status"] == "unknown"
    assert any(item["action"] == "mark_unpaid" and "2026-06-01" in item["note"] for item in view["stale_decisions"])


def test_stale_charge_discloses_rejected_suggestion(card_case):
    from rwa_audit.engine.card_reconciliation import get_card_month, set_card_decision

    conn, society_id, _, statement, _ = card_case
    line = conn.execute("SELECT id FROM card_statement_lines WHERE statement_id = ? AND kind = 'purchase' LIMIT 1", (statement,)).fetchone()[0]
    expense = add_expense(conn, society_id, "2026-04-01", 10000, "Synthetic merchant", "Purchase", method="Credit Card")
    set_card_decision(conn, society_id, "reject_expense_suggestion", line, [expense], "Not this charge")
    conn.execute("UPDATE card_statements SET active = 0 WHERE id = ?", (statement,))
    conn.execute("UPDATE card_decisions SET stale = 1 WHERE target_type = 'line' AND target_id = ?", (line,))
    purchase = next(p for p in get_card_month(conn, society_id, "2026-04")["purchases"] if p["line_id"] == line)
    assert any(item["action"] == "reject_expense_suggestion" and item["note"] == "Not this charge" for item in purchase["stale_decisions"])


def test_unidentified_nonoverlapping_statements_do_not_auto_settle(card_case):
    from rwa_audit.engine.card_reconciliation import get_card_month, refresh_card_reconciliation

    conn, society_id, _, _, _ = card_case
    conn.execute(
        """INSERT INTO card_statements
           (society_id, file_hash, source_path, period_start, period_end,
            opening_paise, purchases_paise, payments_credits_paise, total_due_paise, complete)
           VALUES (?, 'second', '/second.pdf', '2026-04-17', '2026-05-16', 0, 0, 0, 0, 1)""",
        (society_id,),
    )
    refresh_card_reconciliation(conn, society_id)
    statement = get_card_month(conn, society_id, "2026-04")["statements"][0]
    assert statement["settlement_status"] == "review"
    assert statement["bank_txn_id"] is None


def test_automatic_reallocation_does_not_inherit_confirmation(card_case):
    from rwa_audit.engine.card_reconciliation import get_card_month, refresh_card_reconciliation, set_card_decision

    conn, society_id, _, statement_id, _ = card_case
    lines = [r[0] for r in conn.execute(
        "SELECT id FROM card_statement_lines WHERE statement_id = ? AND kind = 'purchase' ORDER BY id", (statement_id,),
    )]
    conn.execute("UPDATE card_statement_lines SET merchant = 'Different' WHERE id IN (?, ?)", lines[1:])
    conn.execute("UPDATE card_statement_lines SET txn_date = '2026-03-30' WHERE id = ?", (lines[0],))
    expense = add_expense(conn, society_id, "2026-04-01", 10000, "Synthetic merchant", "Purchase", method="Credit Card")
    refresh_card_reconciliation(conn, society_id)
    set_card_decision(conn, society_id, "confirm_allocation", expense, [], "Reviewed March allocation")
    conn.execute("UPDATE card_statement_lines SET merchant = 'Synthetic merchant' WHERE id = ?", (lines[1],))
    set_card_decision(conn, society_id, "reject_expense_suggestion", lines[0], [expense], "Wrong charge")
    refresh_card_reconciliation(conn, society_id)
    allocation = get_card_month(conn, society_id, "2026-04")["allocations"][0]
    assert allocation["months"] == {"2026-04": 10000}
    assert allocation["review_status"] == "proposed"


def test_card_receipt_becomes_stale_if_linked_to_another_expense(card_case):
    from rwa_audit.engine.card_reconciliation import get_card_month, refresh_card_reconciliation, set_card_decision

    conn, society_id, _, statement_id, _ = card_case
    line = conn.execute("SELECT id FROM card_statement_lines WHERE statement_id = ? AND kind = 'purchase' LIMIT 1", (statement_id,)).fetchone()[0]
    voucher = _voucher(conn, society_id, "conflict", "Synthetic merchant", "MANUAL")
    set_card_decision(conn, society_id, "link_receipt", line, [voucher], "Reviewed")
    expense = add_expense(conn, society_id, "2026-04-02", 10000, "Different", "Expense")
    conn.execute(
        """INSERT INTO reconciliation_matches (society_id, month_key, expense_entry_id, voucher_id, match_tier, status)
           VALUES (?, '2026-04', ?, ?, 'MANUAL_OVERRIDE', 'VOUCHED')""",
        (society_id, expense, voucher),
    )
    refresh_card_reconciliation(conn, society_id)
    purchase = next(p for p in get_card_month(conn, society_id, "2026-04")["purchases"] if p["line_id"] == line)
    assert purchase["receipt_status"] == "stale"


def test_replaced_receipt_file_invalidates_review_on_rescan(card_case, tmp_path):
    from rwa_audit.engine.card_reconciliation import CardConflictError, get_card_month, refresh_card_reconciliation, set_card_decision
    from rwa_audit.parsers.bills_scanner import scan_bills_folder

    conn, society_id, _, statement_id, _ = card_case
    line = conn.execute("SELECT id FROM card_statement_lines WHERE statement_id = ? AND kind = 'purchase' LIMIT 1", (statement_id,)).fetchone()[0]
    root = tmp_path / "Bills"
    receipt = root / "April" / "receipt.jpg"
    receipt.parent.mkdir(parents=True)
    receipt.write_bytes(b"synthetic original")
    voucher = _voucher(conn, society_id, "original-receipt", "Synthetic merchant", "MANUAL")
    conn.execute(
        "UPDATE vouchers SET file_path = ?, file_hash = ? WHERE id = ?",
        (str(receipt), hashlib.sha256(receipt.read_bytes()).hexdigest(), voucher),
    )
    set_card_decision(conn, society_id, "link_receipt", line, [voucher], "Reviewed original")
    receipt.write_bytes(b"synthetic replacement")
    scan_bills_folder(conn, society_id, root, run_ocr=False)
    refresh_card_reconciliation(conn, society_id)
    purchase = next(p for p in get_card_month(conn, society_id, "2026-04")["purchases"] if p["line_id"] == line)
    assert purchase["receipt_status"] == "stale"
    with pytest.raises(CardConflictError):
        set_card_decision(conn, society_id, "link_receipt", line, [voucher], "Review old evidence")


def test_partially_corrected_receipt_is_not_automatically_verified(card_case):
    from rwa_audit.engine.card_reconciliation import get_card_month, refresh_card_reconciliation

    conn, society_id, _, statement_id, _ = card_case
    conn.execute(
        "UPDATE card_statement_lines SET merchant = 'Different' WHERE statement_id = ? AND line IN (2, 3)",
        (statement_id,),
    )
    _voucher(conn, society_id, "partial", "Synthetic merchant", "MANUAL")
    refresh_card_reconciliation(conn, society_id)
    purchase = next(p for p in get_card_month(conn, society_id, "2026-04")["purchases"] if p["merchant"] == "Synthetic merchant")
    assert purchase["receipt_status"] == "suggested"
