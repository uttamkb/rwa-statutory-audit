"""Standard Indian RWA statutory audit control checks."""

from __future__ import annotations

import re
import sqlite3

from rwa_audit.fiscal_year import FiscalYear
from rwa_audit.engine.receipt_reviews import reconciled_receipt_reviews
from rwa_audit.money import format_inr

# Matches the allocation tolerance shown in the receipt panel.
_BILL_TOLERANCE_PAISE = 100

_CORPUS_ALLOWED_KEYWORDS = (
    "capex",
    "capital",
    "equipment replacement",
    "fixed asset",
    "cfo",
    "license",
    "major",
    "renovation",
    "civil",
    "statutory",
)
# Capital assets whose routine upkeep is still an operating expense
_CAPITAL_EQUIPMENT_KEYWORDS = ("lift", "stp", "wtp")
_ROUTINE_UPKEEP_RE = re.compile(r"\b(amc|annual maintenance|monthly maintenance|maintenance contract|servicing)\b")


def _is_corpus_eligible(category: str, subcategory: str, description: str, narration: str = "", vendor: str = "") -> bool:
    blob = f"{category} {subcategory} {description} {narration} {vendor}".lower()
    if any(k in blob for k in _CORPUS_ALLOWED_KEYWORDS):
        return True
    return any(k in blob for k in _CAPITAL_EQUIPMENT_KEYWORDS) and not _ROUTINE_UPKEEP_RE.search(blob)


_REMEDIATION: dict[str, tuple[str, str | None]] = {
    "Fund Separation": (
        "Review the matched expense: move it to the Operating account, or document why Corpus funds may pay it.",
        "matched",
    ),
    "Approval Control": (
        "Fill in 'Approved By' for these rows in the Expense Tracker, then refresh.",
        "unmatched",
    ),
    "Completeness (Unrecorded Bank Outflows)": (
        "Enter each bank debit in the Expense Tracker, or click Resolve to mark it as a transfer or verified exception.",
        "unrecorded",
    ),
    "Double Counting (Credit Card)": (
        "Remove the card-settlement row from the register, or mark it as a non-expense transfer.",
        "unmatched",
    ),
    "Locked Corporate CC / Encrypted PDFs": (
        "Enter the PDF password when refreshing, or verify the card statement manually.",
        None,
    ),
    "Shared Bill": (
        "Check the split across these payments. Enter the bill total in the receipt panel, or unlink the payment the bill does not support.",
        None,
    ),
    "Petty Cash Imprest": (
        "Record the missing cash withdrawal, or correct the payment method or opening petty cash.",
        "bridges",
    ),
    "Receipt Verification (Manual Approval)": (
        "Inspect each suggested receipt and confirm it, or select the correct receipt for an unlinked expense.",
        "matched",
    ),
}

_GENERIC_REMEDIATION = "Review the evidence and resolve or document the exception."


def remediation_for(area: str) -> dict:
    """Fix guidance and the audit tab where the fix is made, for a finding area."""
    text, tab = _REMEDIATION.get(area, (_GENERIC_REMEDIATION, None))
    return {"remediation": text, "target_tab": tab}


def refresh_shared_bill_findings(conn: sqlite3.Connection, society_id: int) -> None:
    """Re-check bills used by several payments. Spans months, so every month is recomputed."""
    society = conn.execute(
        "SELECT financial_year FROM societies WHERE id = ?", (society_id,)
    ).fetchone()
    if not society:
        raise ValueError(f"Society id={society_id} not found")
    fiscal_year = FiscalYear.from_label(society["financial_year"])
    conn.execute(
        "DELETE FROM audit_findings WHERE society_id = ? AND area = 'Shared Bill'",
        (society_id,),
    )

    bills: dict[int, list[sqlite3.Row]] = {}
    for row in conn.execute(
        """
        SELECT DISTINCT v.id AS voucher_id, v.voucher_code, v.ocr_amount_paise,
               ee.id AS expense_id, ee.amount_paise, ee.month_key, ee.source_row_no
        FROM reconciliation_matches rm
        JOIN vouchers v ON v.id = rm.voucher_id AND v.society_id = rm.society_id
        JOIN expense_entries ee ON ee.id = rm.expense_entry_id AND ee.society_id = rm.society_id
        WHERE rm.society_id = ?
        ORDER BY v.id, ee.txn_date, ee.id
        """,
        (society_id,),
    ):
        bills.setdefault(row["voucher_id"], []).append(row)

    for payments in bills.values():
        if len(payments) < 2:
            continue
        code = payments[0]["voucher_code"]
        total = payments[0]["ocr_amount_paise"] or 0
        claimed = sum(p["amount_paise"] for p in payments)
        if total and claimed <= total + _BILL_TOLERANCE_PAISE:
            continue
        evidence = f"{code}: Register rows " + ", ".join(str(p["source_row_no"]) for p in payments)
        for month_key in sorted({p["month_key"] for p in payments}):
            if not fiscal_year.contains_month(month_key):
                continue
            in_month = sum(p["amount_paise"] for p in payments if p["month_key"] == month_key)
            if total:
                severity = "High"
                finding = (
                    f"Bill {code} is over-linked: {len(payments)} payments total "
                    f"{format_inr(claimed)} against a bill of {format_inr(total)}"
                )
                impact = min(claimed - total, in_month)
            else:
                severity = "Medium"
                finding = (
                    f"Bill {code} supports {len(payments)} payments totalling {format_inr(claimed)}, "
                    "but its total is unknown"
                )
                impact = in_month
            conn.execute(
                """
                INSERT INTO audit_findings (
                    society_id, month_key, severity, area, finding, impact_paise, evidence, status
                ) VALUES (?, ?, ?, 'Shared Bill', ?, ?, ?, 'Open')
                """,
                (society_id, month_key, severity, finding, impact, evidence),
            )
    conn.commit()


def run_rwa_controls(
    conn: sqlite3.Connection,
    society_id: int,
    month_key: str,
    approval_threshold_paise: int = 2500000,
    *,
    commit: bool = True,
) -> list[dict]:
    """Run Indian RWA statutory controls for a month and persist into audit_findings."""
    society = conn.execute(
        "SELECT financial_year, opening_petty_cash_paise FROM societies WHERE id = ?",
        (society_id,),
    ).fetchone()
    if not society:
        raise ValueError(f"Society id={society_id} not found")
    fiscal_year = FiscalYear.from_label(society["financial_year"])
    if not fiscal_year.contains_month(month_key):
        raise ValueError(f"Month {month_key!r} is outside {society['financial_year']}.")

    conn.execute(
        "DELETE FROM audit_findings WHERE society_id = ? AND month_key = ?",
        (society_id, month_key),
    )
    findings: list[dict] = []

    def _add(severity: str, area: str, finding: str, impact_paise: int, evidence: str):
        item = {
            "month_key": month_key,
            "severity": severity,
            "area": area,
            "finding": finding,
            "impact_paise": impact_paise,
            "evidence": evidence,
            "status": "Open",
        }
        findings.append(item)
        conn.execute(
            """
            INSERT INTO audit_findings (
                society_id, month_key, severity, area, finding, impact_paise, evidence, status
            ) VALUES (?, ?, ?, ?, ?, ?, ?, 'Open')
            """,
            (society_id, month_key, severity, area, finding, impact_paise, evidence),
        )

    # 1. Fund Separation: routine operating expense paid from CORPUS account
    corpus_matches = conn.execute(
        """
        SELECT bt.txn_date, bt.txn_id, bt.debit_paise, bt.narration,
               ee.category, ee.subcategory, ee.description, ee.vendor_name, ee.source_row_no
        FROM reconciliation_matches rm
        JOIN bank_transactions bt ON bt.id = rm.bank_txn_id
        JOIN bank_accounts ba ON ba.id = bt.account_id
        JOIN expense_entries ee ON ee.id = rm.expense_entry_id
        WHERE rm.society_id = ? AND rm.month_key = ? AND ba.fund_type = 'CORPUS'
          AND ee.is_non_expense_transfer = 0
        """,
        (society_id, month_key),
    ).fetchall()
    for row in corpus_matches:
        if not _is_corpus_eligible(
            row["category"], row["subcategory"], row["description"], row["narration"], row["vendor_name"]
        ):
            _add(
                "High",
                "Fund Separation",
                f"Routine operating expense ({row['category']} — {row['description']}) paid from Corpus account",
                row["debit_paise"],
                f"Bank Txn {row['txn_id']} ({row['txn_date']}) / Register row {row['source_row_no']}",
            )

    # 2. Approval Control: payments >= ₹25,000 missing Approved By
    unapproved = conn.execute(
        """
        SELECT source_row_no, txn_date, vendor_name, description, amount_paise
        FROM expense_entries
        WHERE society_id = ? AND month_key = ? AND is_non_expense_transfer = 0
          AND amount_paise >= ? AND TRIM(COALESCE(approved_by, '')) = ''
        """,
        (society_id, month_key, approval_threshold_paise),
    ).fetchall()
    if unapproved:
        total_imp = sum(r["amount_paise"] for r in unapproved)
        sample_rows = ", ".join(str(r["source_row_no"]) for r in unapproved[:5])
        _add(
            "High",
            "Approval Control",
            f"{len(unapproved)} expense(s) >= ₹{approval_threshold_paise // 100:,} have blank 'Approved By'",
            total_imp,
            f"Register rows: {sample_rows}" + ("..." if len(unapproved) > 5 else ""),
        )

    # 3. Unrecorded Bank Outflows (completeness gap)
    unrec = conn.execute(
        """
        SELECT bt.txn_date, bt.txn_id, bt.debit_paise, ba.fund_type
        FROM bank_transactions bt
        JOIN bank_accounts ba ON ba.id = bt.account_id
        WHERE ba.society_id = ? AND bt.month_key = ?
          AND bt.debit_paise > 0 AND bt.classification = 'UNMATCHED'
        """,
        (society_id, month_key),
    ).fetchall()
    if unrec:
        total_imp = sum(r["debit_paise"] for r in unrec)
        _add(
            "High",
            "Completeness (Unrecorded Bank Outflows)",
            f"{len(unrec)} bank debit(s) in {month_key} have no matching entry in Expense Tracker",
            total_imp,
            f"Sample Txn IDs: {', '.join(r['txn_id'] for r in unrec[:5])}",
        )

    # 4. Credit Card Double-Counting Check (register entry booked as expense for CC bill payment)
    cc_dups = conn.execute(
        """
        SELECT source_row_no, description, amount_paise
        FROM expense_entries
        WHERE society_id = ? AND month_key = ? AND is_non_expense_transfer = 0
          AND (
              LOWER(description) LIKE '%credit card bill%'
              OR LOWER(description) LIKE '%add on%credit card%'
              OR LOWER(description) LIKE '%credit card charges%'
          )
        """,
        (society_id, month_key),
    ).fetchall()
    for dup in cc_dups:
        _add(
            "High",
            "Double Counting (Credit Card)",
            f"Credit card settlement '{dup['description']}' booked as expense alongside line-item card swipes",
            dup["amount_paise"],
            f"Register row {dup['source_row_no']}",
        )

    # 5. Locked Corporate Credit Card / Encrypted PDFs in All Bills/ (advisory flag for Final Report)
    locked_pdfs = conn.execute(
        """
        SELECT file_name FROM vouchers
        WHERE society_id = ? AND month_key = ? AND ocr_confidence = 'PASSWORD_REQUIRED'
        ORDER BY file_name
        """,
        (society_id, month_key),
    ).fetchall()
    if locked_pdfs:
        names = ", ".join(r["file_name"] for r in locked_pdfs[:5])
        if len(locked_pdfs) > 5:
            names += f" (+{len(locked_pdfs) - 5} more)"
        _add(
            "Medium",
            "Locked Corporate CC / Encrypted PDFs",
            f"{len(locked_pdfs)} password-protected PDF(s) in All Bills/ could not be opened automatically — individual card expenses are tracked in the register; verify statement manually if required",
            0,
            names,
        )

    # 6. Petty cash imprest cannot go below zero
    withdrawals = conn.execute(
        """
        SELECT COALESCE(SUM(bt.debit_paise), 0)
        FROM bank_transactions bt
        JOIN bank_accounts ba ON ba.id = bt.account_id
        WHERE ba.society_id = ? AND bt.month_key >= ? AND bt.month_key <= ?
          AND bt.classification = 'PETTY_CASH_WITHDRAWAL'
        """,
        (society_id, fiscal_year.start_month_key, month_key),
    ).fetchone()[0]
    cash_spent = conn.execute(
        """
        SELECT COALESCE(SUM(amount_paise), 0) FROM expense_entries
        WHERE society_id = ? AND month_key >= ? AND month_key <= ? AND is_non_expense_transfer = 0
          AND LOWER(payment_method) LIKE '%cash%'
        """,
        (society_id, fiscal_year.start_month_key, month_key),
    ).fetchone()[0]
    opening = int(society["opening_petty_cash_paise"])
    closing = opening + withdrawals - cash_spent
    if closing < 0:
        _add(
            "High",
            "Petty Cash Imprest",
            f"Petty cash closing balance is {format_inr(closing)}: cash expenses exceed the imprest",
            -closing,
            f"Opening {format_inr(opening)} + withdrawals {format_inr(withdrawals)} "
            f"- cash expenses {format_inr(cash_spent)}",
        )

    # 7. Receipt review is separate from matching a bank transaction.
    unvouched = [
        row for row in reconciled_receipt_reviews(conn, society_id, [month_key])
        if row["receipt_review_status"] != "verified"
    ]
    if unvouched:
        total_imp = sum(r["amount_paise"] for r in unvouched)
        sample_rows = ", ".join(f"Row {r['source_row_no']}" for r in unvouched[:5])
        if len(unvouched) > 5:
            sample_rows += "..."
        missing_charge_receipts = sum(r.get("missing_charge_receipts", 0) for r in unvouched)
        if missing_charge_receipts:
            sample_rows += f"; {missing_charge_receipts} card charge receipt(s) missing"
        _add(
            "Low",
            "Receipt Verification (Manual Approval)",
            f"{len(unvouched)} reconciled expense(s) in {month_key} have a suggested or unlinked receipt needing review",
            total_imp,
            sample_rows,
        )

    if commit:
        conn.commit()
    refresh_shared_bill_findings(conn, society_id)
    return [
        dict(row)
        for row in conn.execute(
            "SELECT month_key, severity, area, finding, impact_paise, evidence, status "
            "FROM audit_findings WHERE society_id = ? AND month_key = ? ORDER BY id",
            (society_id, month_key),
        )
    ]
