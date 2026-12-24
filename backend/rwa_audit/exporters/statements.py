"""Receipts & Payments and Income & Expenditure figures for the auditor / AGM pack."""

from __future__ import annotations

import hashlib
import json
import sqlite3
from typing import Any

from rwa_audit.engine.income import income_rows
from rwa_audit.exporters.period_balances import included_period_balances

BASIS = "Receipts & payments (cash) basis"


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
    for acct in conn.execute(
        "SELECT id, fund_type, account_no FROM bank_accounts WHERE society_id = ? ORDER BY fund_type, account_no",
        (society_id,),
    ):
        opening, closing = included_period_balances(conn, acct["id"], months)
        accounts.append(
            {
                "fund_type": acct["fund_type"],
                "account_no": acct["account_no"],
                "opening_paise": opening,
                "closing_paise": closing,
            }
        )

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
        "surplus_paise": total_receipts - total_payments if (receipts or payments) else 0,
        "accounts": accounts,
        "opening_total_paise": opening_total,
        "closing_total_paise": closing_total,
        "reconciling_difference_paise": closing_total - (opening_total + total_receipts - total_payments),
    }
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
