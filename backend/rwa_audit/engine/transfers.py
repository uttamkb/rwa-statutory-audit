"""Corpus<->Operating internal transfer and debit+credit auto-reversal pairing."""

from __future__ import annotations

from datetime import datetime
import re
import sqlite3
from typing import Iterable

_REVERSAL_HINT_RE = re.compile(r"\b(rev|reversal|refund|return|bounce|failed|reject)\b", re.I)
_FD_HINT_RE = re.compile(r"\b(fd|fixed\s*deposit|term\s*deposit|tdr)\b", re.I)
_INTERNAL_TRF_HINT_RE = re.compile(r"(inf/inft|internal\s*trf|self\s*trf|corpus|owners\s*assoc)", re.I)
_EXTERNAL_UPI_RE = re.compile(r"^upi/", re.I)
_OWN_TRF_NARRATION_RE = re.compile(r"(internal\s*trf|self\s*trf|own\s*account)", re.I)
# ICICI writes INF/INFT for every intra-bank credit, including collector settlements,
# so on its own it says nothing about who the sender was.
_INTRA_BANK_RE = re.compile(r"inf/inft", re.I)
_CORPUS_RE = re.compile(r"corpus", re.I)  # banks squash words: "CorpusFund", "corpus_trf"
# Words most society names share, so they identify no particular society
_GENERIC_NAME_WORDS = frozenset(
    "apartment apartments association block cooperative flat flats housing operative owner owners "
    "phase resident residents residency rwa society the and tower towers welfare".split()
)


def society_words(name: str) -> frozenset[str]:
    """The distinctive words of a society's name, as they can appear in a narration or on a bill."""
    return frozenset(re.findall(r"[a-z0-9]{3,}", (name or "").lower())) - _GENERIC_NAME_WORDS


def looks_like_internal_transfer(narration: str, own_accounts: Iterable[str] = ()) -> bool:
    """Narration-only test for an own-account transfer the reconciler could not pair (non-UPI)."""
    text = narration or ""
    if _EXTERNAL_UPI_RE.search(text):
        return False
    # Accounts without a readable number are named after their file ("SBI"), which would match anything
    if _OWN_TRF_NARRATION_RE.search(text) or any(
        len(re.sub(r"\D", "", number)) >= 6 and number in text for number in own_accounts
    ):
        return True
    return bool(_INTRA_BANK_RE.search(text) and _CORPUS_RE.search(text))


def _days_between(d1: str, d2: str) -> int:
    return abs((datetime.strptime(d1, "%Y-%m-%d") - datetime.strptime(d2, "%Y-%m-%d")).days)


def pair_internal_transfers_and_reversals(
    conn: sqlite3.Connection, society_id: int, month_key: str
) -> dict[str, int]:
    """Pair inter-account transfers, debit+credit auto-reversals, and FD movements for a month."""
    rows = conn.execute(
        """
        SELECT bt.id, bt.account_id, ba.fund_type, bt.txn_date, bt.narration,
               bt.debit_paise, bt.credit_paise
        FROM bank_transactions bt
        JOIN bank_accounts ba ON ba.id = bt.account_id
        WHERE ba.society_id = ? AND bt.month_key = ? AND bt.classification = 'UNMATCHED'
        ORDER BY bt.txn_date, bt.id
        """,
        (society_id, month_key),
    ).fetchall()

    debits = [r for r in rows if r["debit_paise"] > 0]
    credits = [r for r in rows if r["credit_paise"] > 0]
    used_debits: set[int] = set()
    used_credits: set[int] = set()

    internal_count = 0
    reversal_count = 0
    fd_count = 0

    society = conn.execute("SELECT name FROM societies WHERE id = ?", (society_id,)).fetchone()
    own_marks = [w for w in society_words(society["name"] if society else "") if len(w) >= 4]
    own_marks += [
        r["account_no"]
        for r in conn.execute("SELECT account_no FROM bank_accounts WHERE society_id = ?", (society_id,))
        if len(re.sub(r"\D", "", r["account_no"])) >= 6
    ]

    def _names_own_side(narration: str) -> bool:
        text = (narration or "").lower()
        return bool(_INTERNAL_TRF_HINT_RE.search(text)) or any(mark in text for mark in own_marks)

    # 1. Corpus <-> Operating internal transfers (different accounts, exact amount, <=2 days, internal transfer indicator)
    for d in debits:
        if _EXTERNAL_UPI_RE.search(d["narration"] or ""):
            continue
        for c in credits:
            if c["id"] in used_credits or c["account_id"] == d["account_id"]:
                continue
            if _EXTERNAL_UPI_RE.search(c["narration"] or ""):
                continue
            if not (_names_own_side(d["narration"]) and _names_own_side(c["narration"])):
                continue
            if c["credit_paise"] == d["debit_paise"] and _days_between(d["txn_date"], c["txn_date"]) <= 2:
                used_debits.add(d["id"])
                used_credits.add(c["id"])
                conn.execute(
                    "UPDATE bank_transactions SET classification = 'INTERNAL_TRANSFER' WHERE id IN (?, ?)",
                    (d["id"], c["id"]),
                )
                conn.execute(
                    """
                    INSERT INTO reconciliation_matches (
                        society_id, month_key, bank_txn_id, paired_bank_txn_id,
                        match_tier, status, notes
                    ) VALUES (?, ?, ?, ?, 'INTERNAL_TRANSFER', 'MATCHED', 'Corpus <-> Operating internal transfer')
                    """,
                    (society_id, month_key, d["id"], c["id"]),
                )
                internal_count += 1
                break

    # 2. Same-account failed-payment auto-reversals / refunds (exact amount, <=5 days, credit >= debit date)
    for d in debits:
        if d["id"] in used_debits:
            continue
        for c in credits:
            if c["id"] in used_credits or c["account_id"] != d["account_id"]:
                continue
            if c["credit_paise"] != d["debit_paise"]:
                continue
            if c["txn_date"] < d["txn_date"] or _days_between(d["txn_date"], c["txn_date"]) > 5:
                continue
            if _REVERSAL_HINT_RE.search(c["narration"]) or _REVERSAL_HINT_RE.search(d["narration"]):
                used_debits.add(d["id"])
                used_credits.add(c["id"])
                conn.execute(
                    "UPDATE bank_transactions SET classification = 'REVERSAL' WHERE id IN (?, ?)",
                    (d["id"], c["id"]),
                )
                conn.execute(
                    """
                    INSERT INTO reconciliation_matches (
                        society_id, month_key, bank_txn_id, paired_bank_txn_id,
                        match_tier, status, notes
                    ) VALUES (?, ?, ?, ?, 'REVERSAL', 'MATCHED', 'Debit auto-reversed / refunded')
                    """,
                    (society_id, month_key, d["id"], c["id"]),
                )
                reversal_count += 1
                break

    # 3. Fixed deposit creations
    for d in debits:
        if d["id"] in used_debits:
            continue
        if _FD_HINT_RE.search(d["narration"]):
            used_debits.add(d["id"])
            conn.execute(
                "UPDATE bank_transactions SET classification = 'NON_EXPENSE_FD' WHERE id = ?",
                (d["id"],),
            )
            conn.execute(
                """
                INSERT INTO reconciliation_matches (
                    society_id, month_key, bank_txn_id, match_tier, status, notes
                ) VALUES (?, ?, ?, 'NON_EXPENSE_FD', 'MATCHED', 'Fixed Deposit creation / transfer')
                """,
                (society_id, month_key, d["id"]),
            )
            fd_count += 1

    conn.commit()
    return {
        "internal_transfers": internal_count,
        "reversals": reversal_count,
        "fd_transfers": fd_count,
    }
