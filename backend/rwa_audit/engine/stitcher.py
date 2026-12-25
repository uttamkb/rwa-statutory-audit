"""Cross-month timing stitcher and persistent auditor override management."""

from __future__ import annotations

from datetime import datetime
import sqlite3

from rwa_audit.engine.controls import run_rwa_controls
from rwa_audit.engine.reconciler import is_petty_row
from rwa_audit.fiscal_year import FiscalYear


def _days_between(d1: str, d2: str) -> int:
    return abs((datetime.strptime(d1, "%Y-%m-%d") - datetime.strptime(d2, "%Y-%m-%d")).days)


def apply_override(
    conn: sqlite3.Connection,
    society_id: int,
    month_key: str,
    target_type: str,
    target_id: int,
    resolution_type: str,
    note: str,
    linked_id: int | None = None,
    resolved_by: str = "Auditor",
    verify_receipt: bool = True,
) -> int:
    """Persist a content-keyed monthly override and apply it immediately to matches."""
    if target_type == "BANK_TXN":
        row = conn.execute("SELECT content_key FROM bank_transactions WHERE id = ?", (target_id,)).fetchone()
    elif target_type in {"EXPENSE_VOUCHER", "EXPENSE_ENTRY"}:
        row = conn.execute(
            "SELECT content_key FROM expense_entries WHERE id = ? AND society_id = ?",
            (target_id, society_id),
        ).fetchone()
    else:
        raise ValueError(f"Unsupported target_type: {target_type}")
    if not row:
        raise ValueError(f"Target {target_type} id={target_id} not found")
    target_ckey = row["content_key"]

    linked_ckey = ""
    if linked_id is not None:
        if target_type == "EXPENSE_VOUCHER":
            v = conn.execute(
                "SELECT file_hash FROM vouchers WHERE id = ? AND society_id = ?", (linked_id, society_id)
            ).fetchone()
            if not v:
                raise ValueError(f"Voucher id={linked_id} not found")
            linked_ckey = v["file_hash"]
        elif target_type == "BANK_TXN":
            e = conn.execute("SELECT content_key FROM expense_entries WHERE id = ?", (linked_id,)).fetchone()
            if e:
                linked_ckey = e["content_key"]
            else:
                v = conn.execute("SELECT file_hash FROM vouchers WHERE id = ?", (linked_id,)).fetchone()
                if v:
                    linked_ckey = v["file_hash"]

    conn.execute(
        """
        INSERT INTO monthly_overrides (
            society_id, month_key, target_type, target_content_key,
            resolution_type, linked_content_key, note, resolved_by
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
        ON CONFLICT(society_id, target_type, target_content_key, resolution_type) DO UPDATE SET
            linked_content_key = excluded.linked_content_key,
            note = excluded.note,
            resolved_by = excluded.resolved_by
        """,
        (society_id, month_key, target_type, target_ckey, resolution_type, linked_ckey, note, resolved_by),
    )

    if target_type == "BANK_TXN":
        conn.execute(
            "DELETE FROM reconciliation_matches WHERE society_id = ? AND bank_txn_id = ?",
            (society_id, target_id),
        )
        conn.execute(
            "UPDATE bank_transactions SET classification = ? WHERE id = ?",
            (resolution_type, target_id),
        )
        conn.execute(
            """
            INSERT INTO reconciliation_matches (
                society_id, month_key, bank_txn_id, expense_entry_id,
                match_tier, status, notes
            ) VALUES (?, ?, ?, ?, 'MANUAL_OVERRIDE', ?, ?)
            """,
            (society_id, month_key, target_id, linked_id, resolution_type, note),
        )
    elif target_type == "EXPENSE_VOUCHER" and linked_id is not None:
        updated = conn.execute(
            """
            UPDATE reconciliation_matches SET voucher_id = ?
            WHERE society_id = ? AND expense_entry_id = ?
            """,
            (linked_id, society_id, target_id),
        ).rowcount
        if updated == 0:
            conn.execute(
                """
                INSERT INTO reconciliation_matches (
                    society_id, month_key, expense_entry_id, voucher_id,
                    match_tier, status, notes
                ) VALUES (?, ?, ?, ?, 'MANUAL_OVERRIDE', 'VOUCHED', ?)
                """,
                (society_id, month_key, target_id, linked_id, note),
            )
        if verify_receipt:
            conn.execute(
                """
                INSERT INTO receipt_reviews (society_id, expense_content_key, voucher_file_hash)
                VALUES (?, ?, ?)
                ON CONFLICT(society_id, expense_content_key) DO UPDATE SET
                    voucher_file_hash = excluded.voucher_file_hash,
                    confirmed_at = datetime('now')
                """,
                (society_id, target_ckey, linked_ckey),
            )
        else:
            # Linking without review keeps an earlier confirmation of this same bill
            conn.execute(
                "DELETE FROM receipt_reviews WHERE society_id = ? AND expense_content_key = ? "
                "AND voucher_file_hash != ?",
                (society_id, target_ckey, linked_ckey),
            )

    ov_id = conn.execute(
        """
        SELECT id FROM monthly_overrides
        WHERE society_id = ? AND target_type = ? AND target_content_key = ? AND resolution_type = ?
        """,
        (society_id, target_type, target_ckey, resolution_type),
    ).fetchone()[0]
    conn.commit()
    return int(ov_id)


def delete_override(conn: sqlite3.Connection, society_id: int, override_id: int) -> str:
    """Remove a manual override and return its month_key so the caller can re-reconcile."""
    ov = conn.execute(
        "SELECT * FROM monthly_overrides WHERE id = ? AND society_id = ?",
        (override_id, society_id),
    ).fetchone()
    if not ov:
        raise ValueError(f"Override id={override_id} not found")
    month_key = ov["month_key"]
    if ov["target_type"] == "BANK_TXN":
        b = conn.execute(
            """
            SELECT bt.id FROM bank_transactions bt
            JOIN bank_accounts ba ON ba.id = bt.account_id
            WHERE ba.society_id = ? AND bt.content_key = ?
            """,
            (society_id, ov["target_content_key"]),
        ).fetchone()
        if b:
            conn.execute(
                "DELETE FROM reconciliation_matches WHERE society_id = ? AND bank_txn_id = ? AND match_tier = 'MANUAL_OVERRIDE'",
                (society_id, b["id"]),
            )
            conn.execute(
                "UPDATE bank_transactions SET classification = 'UNMATCHED' WHERE id = ?",
                (b["id"],),
            )
    elif ov["target_type"] == "EXPENSE_VOUCHER":
        conn.execute(
            "DELETE FROM receipt_reviews WHERE society_id = ? AND expense_content_key = ?",
            (society_id, ov["target_content_key"]),
        )
        e = conn.execute(
            "SELECT id FROM expense_entries WHERE society_id = ? AND content_key = ?",
            (society_id, ov["target_content_key"]),
        ).fetchone()
        if e:
            conn.execute(
                "UPDATE reconciliation_matches SET voucher_id = NULL WHERE society_id = ? AND expense_entry_id = ?",
                (society_id, e["id"]),
            )
            conn.execute(
                "DELETE FROM reconciliation_matches WHERE society_id = ? AND expense_entry_id = ? AND bank_txn_id IS NULL AND voucher_id IS NULL",
                (society_id, e["id"]),
            )
    conn.execute("DELETE FROM monthly_overrides WHERE id = ?", (override_id,))
    conn.commit()
    return month_key


def unlink_voucher(conn: sqlite3.Connection, society_id: int, expense_entry_id: int) -> None:
    """Unlink any voucher attached to an expense entry and remove its EXPENSE_VOUCHER override."""
    e = conn.execute(
        "SELECT content_key FROM expense_entries WHERE id = ? AND society_id = ?",
        (expense_entry_id, society_id),
    ).fetchone()
    if not e:
        raise ValueError(f"Expense entry id={expense_entry_id} not found")
    conn.execute(
        "DELETE FROM receipt_reviews WHERE society_id = ? AND expense_content_key = ?",
        (society_id, e["content_key"]),
    )
    conn.execute(
        "DELETE FROM monthly_overrides WHERE society_id = ? AND target_type = 'EXPENSE_VOUCHER' AND target_content_key = ?",
        (society_id, e["content_key"]),
    )
    conn.execute(
        "UPDATE reconciliation_matches SET voucher_id = NULL WHERE society_id = ? AND expense_entry_id = ?",
        (society_id, expense_entry_id),
    )
    conn.execute(
        "DELETE FROM reconciliation_matches WHERE society_id = ? AND expense_entry_id = ? AND bank_txn_id IS NULL AND voucher_id IS NULL",
        (society_id, expense_entry_id),
    )
    conn.commit()


def unstitch(conn: sqlite3.Connection, society_id: int) -> set[str]:
    """Drop every automatic cross-month pairing so months can be reconciled afresh.

    Returns the bank months that lost a pair, so the caller can stitch them again.
    """
    months = {
        r[0]
        for r in conn.execute(
            "SELECT DISTINCT month_key FROM reconciliation_matches "
            "WHERE society_id = ? AND match_tier = 'CROSS_MONTH_TIMING'",
            (society_id,),
        )
    }
    # A receipt linked while paired may sit only on the pair row: keep it, so it is neither lost
    # nor offered to another payment before the register month is reconciled again.
    conn.execute(
        """
        INSERT INTO reconciliation_matches (
            society_id, month_key, expense_entry_id, voucher_id, match_tier, status, notes
        )
        SELECT rm.society_id, ee.month_key, rm.expense_entry_id, rm.voucher_id,
               'AUTO_VOUCHER', 'VOUCHED', 'Receipt held while re-pairing cross-month timing'
        FROM reconciliation_matches rm
        JOIN expense_entries ee ON ee.id = rm.expense_entry_id
        WHERE rm.society_id = ? AND rm.match_tier = 'CROSS_MONTH_TIMING' AND rm.voucher_id IS NOT NULL
          AND NOT EXISTS (
              SELECT 1 FROM reconciliation_matches held
              WHERE held.society_id = rm.society_id AND held.expense_entry_id = rm.expense_entry_id
                AND held.voucher_id IS NOT NULL AND held.match_tier != 'CROSS_MONTH_TIMING'
          )
        """,
        (society_id,),
    )
    conn.execute(
        """
        UPDATE bank_transactions SET classification = 'UNMATCHED'
        WHERE id IN (
            SELECT bank_txn_id FROM reconciliation_matches
            WHERE society_id = ? AND match_tier = 'CROSS_MONTH_TIMING'
        )
        """,
        (society_id,),
    )
    conn.execute(
        "DELETE FROM reconciliation_matches WHERE society_id = ? AND match_tier = 'CROSS_MONTH_TIMING'",
        (society_id,),
    )
    return months


def _fiscal_year(conn: sqlite3.Connection, society_id: int) -> FiscalYear:
    society = conn.execute("SELECT financial_year FROM societies WHERE id = ?", (society_id,)).fetchone()
    return FiscalYear.from_label(society["financial_year"])


def _reconciled_months(conn: sqlite3.Connection, society_id: int) -> set[str]:
    """Months whose controls can be refreshed: reconciled before, or with no debits to reconcile."""
    fiscal_year = _fiscal_year(conn, society_id)
    return {
        r[0]
        for r in conn.execute(
            """
            SELECT month_key FROM reconciliation_matches
            WHERE society_id = ?1 AND (bank_txn_id IS NOT NULL OR match_tier != 'MANUAL_OVERRIDE')
            UNION
            SELECT month_key FROM audit_findings WHERE society_id = ?1
            UNION
            SELECT month_key FROM expense_entries WHERE society_id = ?1 AND month_key NOT IN (
                SELECT bt.month_key FROM bank_transactions bt
                JOIN bank_accounts ba ON ba.id = bt.account_id
                WHERE ba.society_id = ?1 AND bt.debit_paise > 0
            )
            """,
            (society_id,),
        )
        if fiscal_year.contains_month(r[0])
    }


def stitch_period(
    conn: sqlite3.Connection, society_id: int, months: list[str]
) -> dict:
    """Pair cross-month timing differences (<=7 days) and compute totals for ``months``.

    Bank debits come from ``months`` plus every month already reconciled, and register rows
    from the whole year, so the result does not depend on what the caller is looking at.
    """
    if not months:
        return {"months": [], "cross_month_matches": 0, "unrecorded_bank_debits_count": 0}

    scope = sorted(set(months) | _reconciled_months(conn, society_id))
    fiscal_year = _fiscal_year(conn, society_id)
    placeholders = ",".join("?" for _ in scope)
    unstitch(conn, society_id)

    unmatched_debits = conn.execute(
        f"""
        SELECT bt.id, bt.txn_date, bt.month_key, bt.debit_paise, bt.narration
        FROM bank_transactions bt
        JOIN bank_accounts ba ON ba.id = bt.account_id
        WHERE ba.society_id = ? AND bt.month_key IN ({placeholders})
          AND bt.debit_paise > 0 AND bt.classification = 'UNMATCHED'
        ORDER BY bt.txn_date, bt.id
        """,
        (society_id, *scope),
    ).fetchall()

    matched_exp_ids = {
        r[0]
        for r in conn.execute(
            "SELECT expense_entry_id FROM reconciliation_matches WHERE society_id = ? AND expense_entry_id IS NOT NULL AND bank_txn_id IS NOT NULL",
            (society_id,),
        )
    }

    unmatched_expenses = [
        r
        for r in conn.execute(
            """
            SELECT * FROM expense_entries
            WHERE society_id = ? AND month_key BETWEEN ? AND ?
              AND is_non_expense_transfer = 0
              AND LOWER(payment_method) NOT LIKE '%credit%'
              AND LOWER(payment_method) NOT LIKE '%cash%'
            ORDER BY txn_date, id
            """,
            (society_id, fiscal_year.start_month_key, fiscal_year.end_month_key),
        ).fetchall()
        if r["id"] not in matched_exp_ids
        # Imprest top-ups are paired with petty-cash withdrawals only, never with another debit
        and not is_petty_row(r)
    ]

    used_exp: set[int] = set()

    for d in unmatched_debits:
        candidates = [
            e
            for e in unmatched_expenses
            if e["id"] not in used_exp
            and e["month_key"] != d["month_key"]
            and e["amount_paise"] == d["debit_paise"]
            and _days_between(d["txn_date"], e["txn_date"]) <= 7
        ]
        if candidates:
            candidates.sort(key=lambda e: _days_between(d["txn_date"], e["txn_date"]))
            chosen = candidates[0]
            used_exp.add(chosen["id"])
            conn.execute(
                "UPDATE bank_transactions SET classification = 'CROSS_MONTH_MATCHED' WHERE id = ?",
                (d["id"],),
            )
            # Carry over any voucher linked to chosen expense
            existing_v = conn.execute(
                "SELECT voucher_id FROM reconciliation_matches WHERE expense_entry_id = ? AND voucher_id IS NOT NULL",
                (chosen["id"],),
            ).fetchone()
            v_id = existing_v["voucher_id"] if existing_v else None
            conn.execute(
                """
                INSERT INTO reconciliation_matches (
                    society_id, month_key, bank_txn_id, expense_entry_id, voucher_id,
                    match_tier, status, notes
                ) VALUES (?, ?, ?, ?, ?, 'CROSS_MONTH_TIMING', 'MATCHED', ?)
                """,
                (
                    society_id,
                    d["month_key"],
                    d["id"],
                    chosen["id"],
                    v_id,
                    f"Cross-month timing: bank {d['txn_date']} <-> register {chosen['txn_date']}",
                ),
            )

    conn.commit()

    # Refresh RWA controls for each month after cross-month stitch using society's configured threshold
    soc_row = conn.execute(
        "SELECT approval_threshold_paise FROM societies WHERE id = ?", (society_id,)
    ).fetchone()
    threshold_paise = int(soc_row["approval_threshold_paise"]) if soc_row else 2500000
    for mk in scope:
        run_rwa_controls(conn, society_id, mk, approval_threshold_paise=threshold_paise)

    placeholders = ",".join("?" for _ in months)
    cross_month_matches = conn.execute(
        f"SELECT COUNT(*) FROM reconciliation_matches WHERE society_id = ? "
        f"AND match_tier = 'CROSS_MONTH_TIMING' AND month_key IN ({placeholders})",
        (society_id, *months),
    ).fetchone()[0]

    rem_unrec = conn.execute(
        f"""
        SELECT COUNT(*) as cnt, COALESCE(SUM(bt.debit_paise), 0) as total
        FROM bank_transactions bt
        JOIN bank_accounts ba ON ba.id = bt.account_id
        WHERE ba.society_id = ? AND bt.month_key IN ({placeholders})
          AND bt.debit_paise > 0 AND bt.classification = 'UNMATCHED'
        """,
        (society_id, *months),
    ).fetchone()

    total_debits = conn.execute(
        f"""
        SELECT COUNT(*) as cnt, COALESCE(SUM(bt.debit_paise), 0) as total
        FROM bank_transactions bt
        JOIN bank_accounts ba ON ba.id = bt.account_id
        WHERE ba.society_id = ? AND bt.month_key IN ({placeholders})
          AND bt.debit_paise > 0
        """,
        (society_id, *months),
    ).fetchone()

    return {
        "months": months,
        "cross_month_matches": cross_month_matches,
        "total_bank_debits_count": int(total_debits["cnt"]),
        "total_bank_debits_paise": int(total_debits["total"]),
        "unrecorded_bank_debits_count": int(rem_unrec["cnt"]),
        "unrecorded_bank_debits_paise": int(rem_unrec["total"]),
    }
