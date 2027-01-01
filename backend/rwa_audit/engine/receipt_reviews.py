"""Receipt review state for distinct reconciled expenses."""

from __future__ import annotations

import sqlite3


def reconciled_receipt_reviews(
    conn: sqlite3.Connection, society_id: int, months: list[str]
) -> list[dict]:
    if not months:
        return []
    placeholders = ",".join("?" for _ in months)
    rows = [dict(row) for row in conn.execute(
        f"""
        WITH eligible AS (
            SELECT DISTINCT ee.id, ee.society_id, ee.content_key, ee.source_row_no,
                   ee.vendor_name, ee.amount_paise
            FROM reconciliation_matches rm
            JOIN expense_entries ee ON ee.id = rm.expense_entry_id AND ee.society_id = rm.society_id
            WHERE rm.society_id = ? AND rm.month_key IN ({placeholders})
              AND rm.bank_txn_id IS NOT NULL AND ee.is_non_expense_transfer = 0
              AND rm.match_tier != 'PETTY_CASH'  -- an imprest top-up has no vendor bill
        )
        SELECT e.*, v.voucher_code,
               CASE WHEN v.id IS NULL THEN 'unlinked'
                    WHEN rr.expense_content_key IS NOT NULL THEN 'verified'
                    ELSE 'suggested' END AS receipt_review_status
        FROM eligible e
        LEFT JOIN vouchers v ON v.id = (
            SELECT rm.voucher_id FROM reconciliation_matches rm
            WHERE rm.society_id = e.society_id AND rm.expense_entry_id = e.id
              AND rm.voucher_id IS NOT NULL
            ORDER BY rm.id DESC LIMIT 1
        ) AND v.society_id = e.society_id
        LEFT JOIN receipt_reviews rr ON rr.society_id = e.society_id
            AND rr.expense_content_key = e.content_key AND rr.voucher_file_hash = v.file_hash
        ORDER BY e.source_row_no, e.id
        """,
        (society_id, *months),
    ).fetchall()]
    by_id = {row["id"]: row for row in rows}
    card_expenses = conn.execute(
        f"""
        SELECT e.id, e.society_id, e.content_key, e.source_row_no, e.vendor_name, e.amount_paise,
               COALESCE(SUM(l.amount_paise), 0) AS linked_paise,
               COUNT(*) AS charge_count,
               SUM(CASE WHEN r.line_id IS NULL OR r.stale != 0 THEN 1 ELSE 0 END) AS missing_charge_receipts
        FROM expense_entries e
        JOIN card_expense_links x ON x.expense_entry_id = e.id AND x.stale = 0
        JOIN card_statement_lines l ON l.id = x.line_id
        JOIN card_statements s ON s.id = l.statement_id AND s.active = 1 AND s.society_id = e.society_id
        LEFT JOIN card_receipt_links r ON r.line_id = l.id AND r.stale = 0
        WHERE e.society_id = ? AND e.month_key IN ({placeholders})
        GROUP BY e.id
        """,
        (society_id, *months),
    ).fetchall()
    for row in card_expenses:
        review = dict(row)
        review["voucher_code"] = None
        if review["missing_charge_receipts"] == 0 and review["linked_paise"] == review["amount_paise"]:
            review["receipt_review_status"] = "verified"
        elif review["missing_charge_receipts"] < review["charge_count"]:
            review["receipt_review_status"] = "suggested"
        else:
            review["receipt_review_status"] = "unlinked"
        by_id[review["id"]] = review
    return sorted(by_id.values(), key=lambda row: (row["source_row_no"], row["id"]))
