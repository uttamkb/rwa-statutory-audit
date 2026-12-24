"""Classify bank credits into income categories for the receipts statements."""

from __future__ import annotations

import re
import sqlite3
from typing import Any

from rwa_audit.engine.transfers import looks_like_internal_transfer

CATEGORIES = ("MAINTENANCE", "INTEREST", "CORPUS_FUND", "REFUND", "TRANSFER", "OTHER")

_INTEREST_RE = re.compile(r"\b(int\.?\s*pd|interest|int)\b", re.I)
_REFUND_RE = re.compile(r"\b(refund|reversal|reversed|rev)\b", re.I)
_FD_RE = re.compile(r"\b(fd|fixed\s*deposit|term\s*deposit|tdr)\b", re.I)


def classify_credit(narration: str, fund_type: str, bank_classification: str = "UNMATCHED") -> str:
    """Best-guess category for one credit. The reconciler's pairing wins over narration text."""
    if bank_classification in ("INTERNAL_TRANSFER", "REVERSAL"):
        # A bounced payment nets against its own debit, so neither leg is income.
        return "TRANSFER"
    text = narration or ""
    if looks_like_internal_transfer(text):
        return "TRANSFER"
    if _INTEREST_RE.search(text):
        return "INTEREST"
    if _FD_RE.search(text):
        return "TRANSFER"
    if _REFUND_RE.search(text):
        return "REFUND"
    return "CORPUS_FUND" if fund_type == "CORPUS" else "MAINTENANCE"


def income_rows(conn: sqlite3.Connection, society_id: int, months: list[str]) -> list[dict[str, Any]]:
    """Every credit in the months with its category and whether the manager set it."""
    if not months:
        return []
    marks = ",".join("?" for _ in months)
    rows = conn.execute(
        f"""
        SELECT bt.id, bt.content_key, bt.txn_date, bt.month_key, bt.narration,
               bt.credit_paise, bt.classification, ba.fund_type, io.category AS override
        FROM bank_transactions bt
        JOIN bank_accounts ba ON ba.id = bt.account_id
        LEFT JOIN income_overrides io
               ON io.society_id = ba.society_id AND io.bank_content_key = bt.content_key
        WHERE ba.society_id = ? AND bt.credit_paise > 0 AND bt.month_key IN ({marks})
        ORDER BY bt.txn_date, bt.id
        """,
        (society_id, *months),
    ).fetchall()
    return [
        {
            "txn_id": r["id"],
            "content_key": r["content_key"],
            "txn_date": r["txn_date"],
            "month_key": r["month_key"],
            "narration": r["narration"],
            "amount_paise": int(r["credit_paise"]),
            "category": r["override"]
            or classify_credit(r["narration"], r["fund_type"], r["classification"]),
            "source": "MANUAL" if r["override"] else "AUTO",
        }
        for r in rows
    ]


def set_income_category(conn: sqlite3.Connection, society_id: int, txn_id: int, category: str) -> None:
    if category not in CATEGORIES:
        raise ValueError(f"Unknown income category {category!r}")
    row = conn.execute(
        """
        SELECT bt.content_key, bt.credit_paise FROM bank_transactions bt
        JOIN bank_accounts ba ON ba.id = bt.account_id
        WHERE bt.id = ? AND ba.society_id = ?
        """,
        (txn_id, society_id),
    ).fetchone()
    if row is None:
        raise LookupError(f"Bank transaction {txn_id} not found")
    if int(row["credit_paise"]) <= 0:
        raise ValueError("Only credits can be given an income category")
    conn.execute(
        """
        INSERT INTO income_overrides (society_id, bank_content_key, category) VALUES (?, ?, ?)
        ON CONFLICT(society_id, bank_content_key) DO UPDATE SET category = excluded.category
        """,
        (society_id, row["content_key"], category),
    )
    conn.commit()
