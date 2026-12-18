"""Shared 0-paise running-balance proof for all Indian bank statement parsers."""

from __future__ import annotations

from rwa_audit.money import format_inr
from rwa_audit.parsers.base import ParsedBankTxn


class BalanceMismatchError(ValueError):
    """Raised when a bank statement's running balance fails 0-paise verification."""


def _check_sequence(txns: list[ParsedBankTxn]) -> tuple[int, int, int, int] | tuple[None, ParsedBankTxn, int]:
    """Return (opening, closing, total_debits, total_credits) if valid, else (None, bad_txn, expected_bal)."""
    first = txns[0]
    opening = first.running_balance_paise - first.credit_paise + first.debit_paise
    expected_bal = opening
    total_debits = 0
    total_credits = 0
    for txn in txns:
        expected_bal = expected_bal + txn.credit_paise - txn.debit_paise
        if expected_bal != txn.running_balance_paise:
            return (None, txn, expected_bal)
        total_debits += txn.debit_paise
        total_credits += txn.credit_paise
    closing = txns[-1].running_balance_paise
    if opening + total_credits - total_debits != closing:
        return (None, txns[-1], opening + total_credits - total_debits)
    return (opening, closing, total_debits, total_credits)


def verify_running_balances(
    txns: list[ParsedBankTxn],
    source_name: str = "",
) -> tuple[int, int, int, int, list[ParsedBankTxn]]:
    """Verify every consecutive transaction row to 0 paise.

    Automatically handles reverse-chronological (newest-first) bank exports by
    checking reversed order when forward order fails, returning the verified
    oldest-first list.
    """
    prefix = f"[{source_name}] " if source_name else ""
    if not txns:
        raise BalanceMismatchError(
            f"{prefix}No transactions could be read from this bank statement. "
            "Ensure it is an original digital PDF or CSV/Excel export from NetBanking."
        )

    res = _check_sequence(txns)
    if res[0] is not None:
        opening, closing, debits, credits = res
        return opening, closing, debits, credits, list(txns)

    # Try reverse-chronological order (many Indian banks export newest-first CSVs)
    if len(txns) > 1:
        rev = list(reversed(txns))
        rev_res = _check_sequence(rev)
        if rev_res[0] is not None:
            opening, closing, debits, credits = rev_res
            # Re-number sno sequentially in chronological order
            reordered = [
                ParsedBankTxn(
                    sno=i,
                    txn_id=t.txn_id,
                    txn_date=t.txn_date,
                    cheque_no=t.cheque_no,
                    narration=t.narration,
                    debit_paise=t.debit_paise,
                    credit_paise=t.credit_paise,
                    running_balance_paise=t.running_balance_paise,
                    source_page=t.source_page,
                )
                for i, t in enumerate(rev, start=1)
            ]
            return opening, closing, debits, credits, reordered

    _, bad_txn, expected_bal = res
    diff = bad_txn.running_balance_paise - expected_bal
    raise BalanceMismatchError(
        f"{prefix}Running balance mismatch at row #{bad_txn.sno} (page {bad_txn.source_page}, "
        f"date {bad_txn.txn_date}): expected {format_inr(expected_bal)}, got "
        f"{format_inr(bad_txn.running_balance_paise)} (diff {format_inr(diff)}). "
        "Re-download the original statement directly from NetBanking."
    )
