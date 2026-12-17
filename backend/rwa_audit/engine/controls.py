"""Standard Indian RWA statutory audit control checks."""

from __future__ import annotations

import sqlite3

_CORPUS_ALLOWED_KEYWORDS = (
    "capex",
    "capital",
    "equipment replacement",
    "fixed asset",
    "lift",
    "stp",
    "wtp",
    "cfo",
    "license",
    "major",
    "renovation",
    "civil",
    "statutory",
)


def _is_corpus_eligible(category: str, subcategory: str, description: str, narration: str = "", vendor: str = "") -> bool:
    blob = f"{category} {subcategory} {description} {narration} {vendor}".lower()
    return any(k in blob for k in _CORPUS_ALLOWED_KEYWORDS)


def run_rwa_controls(
    conn: sqlite3.Connection,
    society_id: int,
    month_key: str,
    approval_threshold_paise: int = 2500000,
) -> list[dict]:
    """Run Indian RWA statutory controls for a month and persist into audit_findings."""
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

    conn.commit()
    return findings
