"""Receipts & Payments and Income & Expenditure figures for the auditor / AGM pack."""

from __future__ import annotations

import hashlib
import json
import sqlite3
from typing import Any

from rwa_audit.engine.income import income_rows
from rwa_audit.exporters.period_balances import included_period_balances

BASIS = "Receipts & payments (cash) basis"
NON_INCOME = ("CORPUS_FUND", "REFUND")


def _next_month(mk: str) -> str:
    y, m = int(mk[:4]), int(mk[5:7])
    return f"{y + (m == 12)}-{1 if m == 12 else m + 1:02d}"


def _gap_months(conn: sqlite3.Connection, society_id: int, months: list[str]) -> list[str]:
    """Unselected months between the first and last selected month that still hold bank rows."""
    if len(months) < 2:
        return []
    have = {
        r[0]
        for r in conn.execute(
            """SELECT DISTINCT bt.month_key FROM bank_transactions bt
               JOIN bank_accounts ba ON ba.id = bt.account_id WHERE ba.society_id = ?""",
            (society_id,),
        )
    }
    gaps, mk = [], _next_month(months[0])
    while mk < months[-1]:
        if mk not in months and mk in have:
            gaps.append(mk)
        mk = _next_month(mk)
    return gaps


def _account_balances(conn: sqlite3.Connection, acct_id: int, months: list[str]) -> tuple[int | None, int | None]:
    """Period opening/closing; an account idle in the period keeps its last known balance."""
    opening, closing = included_period_balances(conn, acct_id, months)
    if opening is not None or not months:
        return opening, closing
    prior = conn.execute(
        """SELECT running_balance_paise FROM bank_transactions
           WHERE account_id = ? AND month_key < ? ORDER BY txn_date DESC, id DESC LIMIT 1""",
        (acct_id, months[0]),
    ).fetchone()
    if prior is not None:
        bal = int(prior[0])
        return bal, bal
    nxt = conn.execute(
        """SELECT running_balance_paise, credit_paise, debit_paise FROM bank_transactions
           WHERE account_id = ? AND month_key > ? ORDER BY txn_date, id LIMIT 1""",
        (acct_id, months[-1]),
    ).fetchone()
    if nxt is not None:
        bal = int(nxt["running_balance_paise"]) - int(nxt["credit_paise"]) + int(nxt["debit_paise"])
        return bal, bal
    return None, None


def build_statements(conn: sqlite3.Connection, society_id: int, months: list[str]) -> dict[str, Any]:
    """Statement figures (integer paise) for the months, with an explicit reconciling difference.

    Receipts come from bank credits (own-account transfers excluded). Payments come from the
    expense register, so any bank debit missing from the register shows up in
    ``reconciling_difference_paise`` instead of being hidden.
    """
    months = sorted(set(months))
    receipts_by_cat: dict[str, int] = {}
    for row in income_rows(conn, society_id, months):
        if row["category"] == "TRANSFER":
            continue
        receipts_by_cat[row["category"]] = receipts_by_cat.get(row["category"], 0) + row["amount_paise"]
    receipts = [
        {"category": c, "amount_paise": a}
        for c, a in sorted(receipts_by_cat.items(), key=lambda kv: (-kv[1], kv[0]))
    ]

    payments: list[dict[str, Any]] = []
    if months:
        marks = ",".join("?" for _ in months)
        payments = [
            {"category": (r["category"] or "").strip() or "Uncategorised", "amount_paise": int(r["total"])}
            for r in conn.execute(
                f"""
                SELECT category, SUM(amount_paise) AS total FROM expense_entries
                WHERE society_id = ? AND is_non_expense_transfer = 0 AND month_key IN ({marks})
                GROUP BY category ORDER BY total DESC, category
                """,
                (society_id, *months),
            )
        ]
        # Merge blank-category rows that GROUP BY kept separate from "Uncategorised"
        merged: dict[str, int] = {}
        for p in payments:
            merged[p["category"]] = merged.get(p["category"], 0) + p["amount_paise"]
        payments = [
            {"category": c, "amount_paise": a}
            for c, a in sorted(merged.items(), key=lambda kv: (-kv[1], kv[0]))
        ]

    accounts: list[dict[str, Any]] = []
    incomplete: list[str] = []
    for acct in conn.execute(
        "SELECT id, fund_type, account_no FROM bank_accounts WHERE society_id = ? ORDER BY fund_type, account_no",
        (society_id,),
    ):
        opening, closing = _account_balances(conn, acct["id"], months)
        if months and opening is None:
            incomplete.append(acct["account_no"])
        accounts.append(
            {
                "fund_type": acct["fund_type"],
                "account_no": acct["account_no"],
                "opening_paise": opening,
                "closing_paise": closing,
            }
        )

    income = [r for r in receipts if r["category"] not in NON_INCOME]
    non_income_receipts = [r for r in receipts if r["category"] in NON_INCOME]
    total_income = sum(r["amount_paise"] for r in income)
    total_receipts = sum(r["amount_paise"] for r in receipts)
    total_payments = sum(p["amount_paise"] for p in payments)
    opening_total = sum(a["opening_paise"] or 0 for a in accounts)
    closing_total = sum(a["closing_paise"] or 0 for a in accounts)
    body: dict[str, Any] = {
        "basis": BASIS,
        "months": list(months),
        "receipts": receipts,
        "total_receipts_paise": total_receipts,
        "payments": payments,
        "total_payments_paise": total_payments,
        "income": income,
        "non_income_receipts": non_income_receipts,
        "total_income_paise": total_income,
        "surplus_paise": total_income - total_payments,
        "gap_months": _gap_months(conn, society_id, months),
        "incomplete_accounts": incomplete,
        "accounts": accounts,
        "opening_total_paise": opening_total,
        "closing_total_paise": closing_total,
        "reconciling_difference_paise": closing_total - (opening_total + total_receipts - total_payments),
    }
    facts = signoff_facts(conn, society_id, months)
    body["signoff"] = {k: facts[k] for k in ("society", "financial_year", "bills_total", "bills_linked", "open_findings")}
    canonical = json.dumps(body, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    body["fingerprint"] = hashlib.sha256(canonical.encode("utf-8")).hexdigest()
    return body


def signoff_facts(conn: sqlite3.Connection, society_id: int, months: list[str]) -> dict[str, Any]:
    """Facts printed on the sign-off page: scope, bill coverage and open findings."""
    from datetime import date

    soc = conn.execute("SELECT name, financial_year FROM societies WHERE id = ?", (society_id,)).fetchone()
    findings = {"High": 0, "Medium": 0, "Low": 0}
    bills_total = bills_linked = 0
    if months:
        marks = ",".join("?" for _ in months)
        for r in conn.execute(
            f"""SELECT severity, COUNT(*) AS n FROM audit_findings
                WHERE society_id = ? AND status = 'Open' AND month_key IN ({marks}) GROUP BY severity""",
            (society_id, *months),
        ):
            findings[r["severity"]] = findings.get(r["severity"], 0) + int(r["n"])
        bills_total = conn.execute(
            f"SELECT COUNT(*) FROM vouchers WHERE society_id = ? AND month_key IN ({marks})",
            (society_id, *months),
        ).fetchone()[0]
        bills_linked = conn.execute(
            f"""SELECT COUNT(DISTINCT v.id) FROM vouchers v
                JOIN reconciliation_matches rm ON rm.voucher_id = v.id
                WHERE v.society_id = ? AND v.month_key IN ({marks})""",
            (society_id, *months),
        ).fetchone()[0]
    return {
        "society": soc["name"] if soc else "",
        "financial_year": soc["financial_year"] if soc else "",
        "months": sorted(months),
        "generated_on": date.today().isoformat(),
        "bills_total": int(bills_total),
        "bills_linked": int(bills_linked),
        "open_findings": findings,
    }


SIGNATORIES = (
    ("Treasurer", "Prepared by"),
    ("Secretary", "Reviewed by"),
    ("President", "Approved by"),
    ("Statutory Auditor", "Audited by"),
)
