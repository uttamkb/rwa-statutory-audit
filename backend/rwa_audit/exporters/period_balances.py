from __future__ import annotations

import sqlite3


def included_period_balances(
    conn: sqlite3.Connection,
    account_id: int,
    months: list[str],
) -> tuple[int | None, int | None]:
    """Return balances immediately before the first and after the last included transaction."""
    if not months:
        return None, None

    placeholders = ",".join("?" for _ in months)
    rows = conn.execute(
        f"""
        SELECT debit_paise, credit_paise, running_balance_paise
        FROM bank_transactions
        WHERE account_id = ? AND month_key IN ({placeholders})
        ORDER BY txn_date, id
        """,
        (account_id, *months),
    ).fetchall()
    if not rows:
        return None, None

    first = rows[0]
    opening = int(first["running_balance_paise"]) - int(first["credit_paise"]) + int(
        first["debit_paise"]
    )
    closing = int(rows[-1]["running_balance_paise"])
    return opening, closing
