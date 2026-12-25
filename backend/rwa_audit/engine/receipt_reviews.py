"""Receipt review state for distinct reconciled expenses."""

from __future__ import annotations

import sqlite3


def reconciled_receipt_reviews(
    conn: sqlite3.Connection, society_id: int, months: list[str]
) -> list[sqlite3.Row]:
    if not months:
        return []
    placeholders = ",".join("?" for _ in months)
    return conn.execute(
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
    ).fetchall()
