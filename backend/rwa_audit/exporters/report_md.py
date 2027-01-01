"""Statutory Auditor Management-Letter Markdown Report exporter."""

from __future__ import annotations

from pathlib import Path
import sqlite3

from rwa_audit.exporters.period_balances import included_period_balances
from rwa_audit.branding import COPYRIGHT_LINE
from rwa_audit.engine.receipt_reviews import reconciled_receipt_reviews
from rwa_audit.engine.card_reconciliation import get_card_period
from rwa_audit.licensing import DRAFT_BANNER
from rwa_audit.exporters.statements import SIGNATORIES, build_statements, signoff_facts
from rwa_audit.money import format_inr


def export_markdown_report(
    conn: sqlite3.Connection,
    society_id: int,
    months: list[str],
    out_path: Path,
    draft: bool = False,
) -> Path:
    """Generate Statutory_Audit_Report_<FY>.md management letter."""
    out_path = Path(out_path)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    placeholders = ",".join("?" for _ in months) if months else "''"
    month_args = tuple(months) if months else ()

    soc = conn.execute("SELECT * FROM societies WHERE id = ?", (society_id,)).fetchone()
    soc_name = soc["name"] if soc else "RWA Society"
    fy = soc["financial_year"] if soc else "FY 2026-27"

    accounts = conn.execute(
        "SELECT * FROM bank_accounts WHERE society_id = ? ORDER BY fund_type", (society_id,)
    ).fetchall()

    tot = conn.execute(
        f"""
        SELECT COUNT(*) as cnt, COALESCE(SUM(bt.debit_paise), 0) as total
        FROM bank_transactions bt
        JOIN bank_accounts ba ON ba.id = bt.account_id
        WHERE ba.society_id = ? AND bt.month_key IN ({placeholders}) AND bt.debit_paise > 0
        """,
        (society_id, *month_args),
    ).fetchone()

    unrec = conn.execute(
        f"""
        SELECT COUNT(*) as cnt, COALESCE(SUM(bt.debit_paise), 0) as total
        FROM bank_transactions bt
        JOIN bank_accounts ba ON ba.id = bt.account_id
        WHERE ba.society_id = ? AND bt.month_key IN ({placeholders})
          AND bt.debit_paise > 0 AND bt.classification = 'UNMATCHED'
        """,
        (society_id, *month_args),
    ).fetchone()

    vouchers_total = conn.execute(
        f"SELECT COUNT(*) FROM vouchers WHERE society_id = ? AND month_key IN ({placeholders})",
        (society_id, *month_args),
    ).fetchone()[0]

    receipt_reviews = reconciled_receipt_reviews(conn, society_id, months)
    review_counts = {
        status: [row for row in receipt_reviews if row["receipt_review_status"] == status]
        for status in ("verified", "suggested", "unlinked")
    }

    locked_pdfs = conn.execute(
        f"""
        SELECT month_key, file_name FROM vouchers
        WHERE society_id = ? AND month_key IN ({placeholders})
          AND ocr_confidence = 'PASSWORD_REQUIRED'
        ORDER BY month_key, file_name
        """,
        (society_id, *month_args),
    ).fetchall()

    findings = conn.execute(
        f"""
        SELECT * FROM audit_findings
        WHERE society_id = ? AND month_key IN ({placeholders})
        ORDER BY month_key, id
        """,
        (society_id, *month_args),
    ).fetchall()

    matched_cnt = int(tot["cnt"]) - int(unrec["cnt"])
    match_pct = (matched_cnt / tot["cnt"] * 100.0) if tot["cnt"] else 100.0

    lines = ([f"> {DRAFT_BANNER}", ""] if draft else []) + [
        f"# Statutory Expense Audit Report — {soc_name} ({fy})",
        "",
        f"**Period Covered:** {', '.join(months)}",
        "",
        "## Executive Summary & Included-Period Balance Snapshot",
        "",
        "Opening and closing balances are measured immediately before the first and after the last included transaction. "
        "Running-balance verification refers to the full imported source statement.",
        "",
        "| Fund | Account No | Opening Balance | Closing Balance | Source Statement Verified |",
        "|---|---|---:|---:|---|",
    ]
    for a in accounts:
        period_opening, period_closing = included_period_balances(conn, a["id"], months)
        lines.append(
            f"| {a['fund_type']} | `{a['account_no']}` | "
            f"{format_inr(period_opening) if period_opening is not None else 'N/A'} "
            f"| {format_inr(period_closing) if period_closing is not None else 'N/A'} "
            f"| {'YES (₹0.00 variance)' if a['balance_verified'] else 'NO'} |"
        )

    lines.extend([
        "",
        "## Reconciliation Completeness (Golden Rule Audit Status)",
        "",
        f"- **Total Bank Outflows Reviewed:** {tot['cnt']} transactions totaling **{format_inr(tot['total'])}**",
        f"- **Reconciled / Accounted For:** {matched_cnt} transactions (**{match_pct:.1f}%**)",
        *[
            f"- **{label} receipts:** {len(review_counts[status])} expense(s) totaling "
            f"**{format_inr(sum(row['amount_paise'] for row in review_counts[status]))}**"
            for status, label in (("verified", "Verified"), ("suggested", "Suggested"), ("unlinked", "Unlinked"))
        ],
        "- Suggested and unlinked receipts need review; counts cover distinct reconciled expenses.",
        f"- **Unrecorded Bank Outflows (Action Required):** {unrec['cnt']} transactions totaling **{format_inr(unrec['total'])}**",
        f"- **Receipts / Bills Indexed for Human Auditor Review:** {vouchers_total} files",
    ])
    if locked_pdfs:
        locked_list = ", ".join(f"`{r['month_key']}/{r['file_name']}`" for r in locked_pdfs)
        lines.append(
            f"- **Locked Corporate CC / Encrypted PDFs Flagged for Human Check ({len(locked_pdfs)}):** {locked_list} "
            "*(unlock and review statement evidence before drawing conclusions)*"
        )
    lines.extend([
        "",
        "## Key Audit Findings & Controls",
        "",
    ])

    if findings:
        lines.append("| Month | Severity | Area | Finding | Impact |")
        lines.append("|---|---|---|---|---:|")
        for f in findings[:40]:
            lines.append(
                f"| {f['month_key']} | {f['severity']} | {f['area']} | {f['finding']} | {format_inr(f['impact_paise'])} |"
            )
    else:
        lines.append("No open control exceptions flagged for this period.")

    lines.extend([
        "",
        "## Treasurer Pre-Audit Action Checklist",
        "",
        "1. Review every item on the **Unrecorded Bank Outflows** tab and either record the missing expense or classify it as a non-expense transfer/refund.",
        "2. Review **Credit Card & Cut-Off Bridge** evidence, proposed allocations, and any unknown or unmatched settlements.",
        "3. Verify **Fund Separation** findings where routine operating expenses were paid from the Corpus account.",
        "4. Obtain missing MC/Treasurer sign-off for high-value payments (≥ ₹25,000) flagged under **Approval Control**.",
        "5. Hand over the organized **Voucher Index** and monthly receipt folders to the statutory auditor for physical/visual vouching.",
        "",
    ])
    lines.extend(_card_sections(conn, society_id, months))
    lines.extend(_statement_sections(conn, society_id, months))
    lines.extend([
        "---",
        COPYRIGHT_LINE,
    ])

    out_path.write_text("\n".join(lines), encoding="utf-8")
    return out_path


def _card_sections(conn: sqlite3.Connection, society_id: int, months: list[str]) -> list[str]:
    card = get_card_period(conn, society_id, months)
    lines = [
        "## Credit Card Cycle Evidence",
        "",
        "A bank card payment is a settlement, not another expense. Proposed month allocations do not change the tracker or post accounting adjustments; prior-FY treatment requires review.",
        "",
    ]

    def safe(value: object) -> str:
        return str(value).replace("|", "\\|").replace("\n", " ").replace("\r", " ")

    def money(value: int | None) -> str:
        return format_inr(value) if value is not None else "unknown"

    if not card["statements"]:
        lines.extend(["No statement evidence was available for the selected period.", ""])
    for statement in card["statements"]:
        payment = statement["bank_payment"]
        lines.extend([
            f"### Statement #{statement['id']}",
            "",
            f"- Period: {safe(statement['period_start'] or 'unknown')} to {safe(statement['period_end'] or 'unknown')}",
            f"- Opening: {money(statement['opening_paise'])}; purchases/fees: {money(statement['purchases_paise'])}; payments/credits: {money(statement['payments_credits_paise'])}; due: {money(statement['total_due_paise'])}",
            f"- Balance: {statement['balance_status']}; settlement: {statement['settlement_status']}",
            f"- Bank evidence: #{payment['id']} on {payment['txn_date']} for {money(payment['debit_paise'])}" if payment else "- Bank evidence: not linked",
            *[f"- Issue: {safe(issue)}" for issue in statement["issues"]],
            "",
        ])
    if card["purchases"]:
        lines.extend(["| Purchase date | Merchant | Amount | Purchase | Receipt |", "|---|---|---:|---|---|"])
        for purchase in card["purchases"]:
            lines.append(
                f"| {safe(purchase['txn_date'])} | {safe(purchase['merchant'])} | {money(purchase['amount_paise'])} "
                f"| {purchase['purchase_status']} | {purchase['receipt_status']} |"
            )
        lines.append("")
    for allocation in card["allocations"]:
        distribution = "; ".join(f"{key}: {money(value)}" for key, value in sorted(allocation["months"].items()))
        lines.append(
            f"- Tracker #{allocation['expense_entry_id']} original {money(allocation['amount_paise'])}; "
            f"{allocation['review_status']} allocation: {distribution}"
        )
    for payment in card["unmatched_bank_payments"]:
        lines.append(
            f"- Unmatched bank payment #{payment['id']} on {payment['txn_date']}: {money(payment['debit_paise'])} — review required."
        )
    lines.append("")
    return lines


def _statement_sections(conn: sqlite3.Connection, society_id: int, months: list[str]) -> list[str]:
    st = build_statements(conn, society_id, months)
    facts = signoff_facts(conn, society_id, months)
    names = lambda c: c.replace("_", " ").title()  # noqa: E731
    lines = ["## Receipts & Payments", "", f"*{st['basis']}*", "", "| Particulars | Amount |", "|---|---:|"]
    lines.append(f"| **Opening bank balance** | {format_inr(st['opening_total_paise'])} |")
    for r in st["receipts"]:
        lines.append(f"| Receipt: {names(r['category'])} | {format_inr(r['amount_paise'])} |")
    lines.append(f"| **Total receipts** | {format_inr(st['total_receipts_paise'])} |")
    for p in st["payments"]:
        lines.append(f"| Payment: {p['category']} | {format_inr(p['amount_paise'])} |")
    lines.append(f"| **Total payments** | {format_inr(st['total_payments_paise'])} |")
    lines.append(f"| Reconciling difference = closing − (opening + receipts − payments) | {format_inr(st['reconciling_difference_paise'])} |")
    lines.append(f"| **Closing bank balance** | {format_inr(st['closing_total_paise'])} |")
    lines += ["", "*Positive: the bank holds more than the register explains; negative: the bank paid out more. "
              "Causes: bank debits missing from the register, fixed-deposit movements, card/petty-cash timing, months left out of the selection.*"]
    if st["gap_months"]:
        lines.append(f"\n**WARNING:** months not selected but between the selected months: {', '.join(st['gap_months'])}.")
    if st["incomplete_accounts"]:
        lines.append(f"\n**WARNING:** no balance history for account(s) {', '.join(st['incomplete_accounts'])}; counted as ₹0.")
    lines += ["", "## Income & Expenditure", "", "| Particulars | Amount |", "|---|---:|"]
    for r in st["income"]:
        lines.append(f"| Income: {names(r['category'])} | {format_inr(r['amount_paise'])} |")
    lines.append(f"| **Total income** | {format_inr(st['total_income_paise'])} |")
    for p in st["payments"]:
        lines.append(f"| Expenditure: {p['category']} | {format_inr(p['amount_paise'])} |")
    lines.append(f"| **Total expenditure** | {format_inr(st['total_payments_paise'])} |")
    lines.append(f"| **Surplus / (deficit)** | {format_inr(st['surplus_paise'])} |")
    if st["non_income_receipts"]:
        lines.append("")
        lines.append("Received but **not income** (corpus contributions, refunds): " + "; ".join(
            f"{names(r['category'])} {format_inr(r['amount_paise'])}" for r in st["non_income_receipts"]
        ))
    f = facts["open_findings"]
    lines += [
        "",
        "## Sign-off",
        "",
        f"- Bills linked: {facts['bills_linked']} of {facts['bills_total']}",
        f"- Open findings: High {f.get('High', 0)} · Medium {f.get('Medium', 0)} · Low {f.get('Low', 0)}",
        f"- Generated on: {facts['generated_on']}",
        f"- Statement figures fingerprint (SHA-256): `{st['fingerprint']}`",
        "",
        "| Role | Name | Signature | Date |",
        "|---|---|---|---|",
    ]
    for role, verb in SIGNATORIES:
        lines.append(f"| {role} ({verb}) | | | |")
    lines += ["", "Statutory Auditor — Membership No: ____________  Firm: ______________________", ""]
    return lines
