"""Evidence-based credit-card statement reconciliation."""

from __future__ import annotations

from calendar import monthrange
from datetime import date
from pathlib import Path
import json
import re
import sqlite3

from rwa_audit.db import content_hash
from rwa_audit.engine.card_common import CC_BANK_RE
from rwa_audit.engine.reconciler import _has_token_overlap, _is_cc_method
from rwa_audit.parsers.bills_scanner import _sha256_file


class CardConflictError(ValueError):
    """A card review decision conflicts with the current evidence."""


class CardNotFoundError(LookupError):
    """A requested card record does not belong to this workspace."""


def _statements(conn: sqlite3.Connection, society_id: int) -> list[dict]:
    records = [dict(row) for row in conn.execute(
        "SELECT * FROM card_statements WHERE society_id = ? ORDER BY period_end, id",
        (society_id,),
    )]
    for statement in records:
        statement["lines"] = [dict(row) for row in conn.execute(
            "SELECT * FROM card_statement_lines WHERE statement_id = ? ORDER BY page, line",
            (statement["id"],),
        )]
        statement["issues"] = json.loads(statement.pop("issues_json"))
        statement["complete"] = bool(statement["complete"])
        statement["balance_status"] = _balance_status(statement)
    return records


def _balance_status(statement: dict) -> str:
    opening, purchases, credits, due = (
        statement["opening_paise"], statement["purchases_paise"],
        statement["payments_credits_paise"], statement["total_due_paise"],
    )
    if any(value is None for value in (opening, purchases, credits, due)):
        return "unknown"
    if opening + purchases - credits != due:
        return "unbalanced"
    debits = sum(line["amount_paise"] for line in statement["lines"] if line["kind"] in ("purchase", "fee"))
    credits_in_lines = sum(
        line["amount_paise"] for line in statement["lines"]
        if line["kind"] in ("payment", "refund", "credit_unknown")
    )
    if not statement["complete"] or debits != purchases or credits_in_lines != credits:
        return "unknown"
    if any(line["kind"] == "credit_unknown" for line in statement["lines"]):
        return "unknown"
    return "balanced"


def _payments(conn: sqlite3.Connection, society_id: int) -> list[dict]:
    rows = conn.execute(
        """SELECT bt.id, bt.txn_date, bt.month_key, bt.narration, bt.debit_paise,
                  bt.classification
           FROM bank_transactions bt JOIN bank_accounts ba ON ba.id = bt.account_id
           WHERE ba.society_id = ? AND bt.debit_paise > 0""",
        (society_id,),
    )
    return [
        dict(row) for row in rows
        if row["classification"] == "CC_BILL_PAYMENT"
        or (row["classification"] == "UNMATCHED" and CC_BANK_RE.search(row["narration"]))
    ]


def _eligible(statement: dict, payment: dict) -> bool:
    if not statement["active"] or statement["balance_status"] != "balanced":
        return False
    if not statement["period_end"] or not statement["total_due_paise"] or statement["total_due_paise"] < 0:
        return False
    try:
        days = (date.fromisoformat(payment["txn_date"]) - date.fromisoformat(statement["period_end"])).days
    except ValueError:
        return False
    return 0 <= days <= 60 and payment["debit_paise"] == statement["total_due_paise"]


def _candidate_maps(
    statements: list[dict], payments: list[dict], rejected: set[tuple[int, int]],
) -> tuple[dict[int, list[int]], dict[int, list[int]]]:
    by_statement: dict[int, list[int]] = {}
    by_payment: dict[int, list[int]] = {}
    for statement in statements:
        for payment in payments:
            if (statement["id"], payment["id"]) not in rejected and _eligible(statement, payment):
                by_statement.setdefault(statement["id"], []).append(payment["id"])
                by_payment.setdefault(payment["id"], []).append(statement["id"])
    return by_statement, by_payment


def _rejected_settlements(conn: sqlite3.Connection, society_id: int) -> set[tuple[int, int]]:
    return {(row[0], row[1]) for row in conn.execute(
        """SELECT target_id, linked_id FROM card_decisions WHERE society_id = ?
           AND action = 'reject_settlement_suggestion' AND stale = 0""",
        (society_id,),
    )}


def _card_identity_ambiguous(statement: dict, statements: list[dict]) -> bool:
    active = [item for item in statements if item["active"] and item["id"] != statement["id"]]
    known_refs = {item["card_ref"] for item in [statement, *active] if item["card_ref"]}
    if len(known_refs) > 1 or (active and any(not item["card_ref"] for item in [statement, *active])):
        return True
    if not statement["period_start"] or not statement["period_end"]:
        return True
    return any(
        item["period_start"] and item["period_end"]
        and item["period_start"] <= statement["period_end"]
        and item["period_end"] >= statement["period_start"]
        for item in active
    )


def _expenses(conn: sqlite3.Connection, society_id: int) -> list[dict]:
    return [
        dict(row) for row in conn.execute(
            "SELECT * FROM expense_entries WHERE society_id = ? AND is_non_expense_transfer = 0",
            (society_id,),
        ) if _is_cc_method(row["payment_method"])
    ]


def _purchase_candidates(conn: sqlite3.Connection, society_id: int, statements: list[dict]) -> tuple[dict, dict]:
    lines = [
        line for statement in statements if statement["active"]
        for line in statement["lines"] if line["kind"] in ("purchase", "fee")
    ]
    expenses = _expenses(conn, society_id)
    rejected = {(row[0], row[1]) for row in conn.execute(
        """SELECT target_id, linked_id FROM card_decisions
           WHERE society_id = ? AND action = 'reject_expense_suggestion' AND stale = 0""",
        (society_id,),
    )}
    by_line: dict[int, list[int]] = {}
    by_expense: dict[int, list[int]] = {}
    for line in lines:
        for expense in expenses:
            if (line["id"], expense["id"]) in rejected or line["amount_paise"] != expense["amount_paise"]:
                continue
            try:
                days = abs((date.fromisoformat(line["txn_date"]) - date.fromisoformat(expense["txn_date"])).days)
            except ValueError:
                continue
            if days > 7 or not _has_token_overlap(line["merchant"], expense["vendor_name"], ""):
                continue
            by_line.setdefault(line["id"], []).append(expense["id"])
            by_expense.setdefault(expense["id"], []).append(line["id"])
    return by_line, by_expense


def _receipt_candidates(conn: sqlite3.Connection, society_id: int, statements: list[dict]) -> tuple[dict, dict]:
    lines = [
        line for statement in statements if statement["active"]
        for line in statement["lines"] if line["kind"] in ("purchase", "fee")
    ]
    vouchers = [dict(row) for row in conn.execute(
        """SELECT * FROM vouchers v WHERE v.society_id = ?
           AND v.ocr_confidence NOT IN ('PASSWORD_REQUIRED', 'PDF_ERROR')
           AND NOT EXISTS (SELECT 1 FROM card_statements s
                           WHERE s.society_id = v.society_id AND s.file_hash = v.file_hash)""",
        (society_id,),
    ) if _receipt_file_current(row)]
    rejected = {(row[0], row[1]) for row in conn.execute(
        """SELECT target_id, linked_id FROM card_decisions
           WHERE society_id = ? AND action = 'reject_receipt_suggestion' AND stale = 0""",
        (society_id,),
    )}
    reservations: dict[int, set[int]] = {}
    for row in conn.execute(
        """SELECT voucher_id, expense_entry_id FROM reconciliation_matches
           WHERE society_id = ? AND voucher_id IS NOT NULL AND expense_entry_id IS NOT NULL""",
        (society_id,),
    ):
        reservations.setdefault(row["voucher_id"], set()).add(row["expense_entry_id"])
    line_expense = {row["line_id"]: row["expense_entry_id"] for row in conn.execute(
        """SELECT x.line_id, x.expense_entry_id FROM card_expense_links x
           JOIN card_statement_lines l ON l.id = x.line_id JOIN card_statements s ON s.id = l.statement_id
           WHERE s.society_id = ? AND x.stale = 0""",
        (society_id,),
    )}
    by_line: dict[int, list[int]] = {}
    by_voucher: dict[int, list[int]] = {}
    for line in lines:
        merchant = re.sub(r"[^a-z0-9]+", "", line["merchant"].lower())
        if not merchant:
            continue
        for voucher in vouchers:
            if (line["id"], voucher["id"]) in rejected or line["amount_paise"] != voucher["ocr_amount_paise"]:
                continue
            if reservations.get(voucher["id"], set()) - {line_expense.get(line["id"])}:
                continue
            vendor = re.sub(r"[^a-z0-9]+", "", voucher["ocr_vendor"].lower())
            if vendor != merchant:
                continue
            try:
                days = abs((date.fromisoformat(line["txn_date"]) - date.fromisoformat(voucher["ocr_date"])).days)
            except ValueError:
                continue
            if days > 7:
                continue
            by_line.setdefault(line["id"], []).append(voucher["id"])
            by_voucher.setdefault(voucher["id"], []).append(line["id"])
    return by_line, by_voucher


def _receipt_evidence_hash(voucher: sqlite3.Row) -> str:
    return content_hash(
        voucher["file_hash"], voucher["ocr_vendor"], voucher["ocr_date"],
        voucher["ocr_amount_paise"], voucher["ocr_confidence"], voucher["card_manual_details_verified"],
    )


def _receipt_file_current(voucher: sqlite3.Row | dict) -> bool:
    try:
        return _sha256_file(Path(voucher["file_path"])) == voucher["file_hash"]
    except OSError:
        return False


def _expense_evidence_hash(expense: sqlite3.Row | dict) -> str:
    return content_hash(*(expense[key] for key in (
        "content_key", "txn_date", "month_key", "amount_paise", "payment_method",
        "vendor_name", "description", "is_non_expense_transfer",
    )))


def _payment_evidence_hash(payment: sqlite3.Row | dict) -> str:
    return content_hash(*(payment[key] for key in ("txn_date", "month_key", "narration", "debit_paise")))


def _archive_stale_link(
    conn: sqlite3.Connection, society_id: int, link_type: str, target_id: int,
) -> None:
    table, target_column, linked_column = {
        "receipt": ("card_receipt_links", "line_id", "voucher_id"),
        "expense": ("card_expense_links", "line_id", "expense_entry_id"),
        "settlement": ("card_settlements", "statement_id", "bank_txn_id"),
    }[link_type]
    conn.execute(
        f"""INSERT INTO card_link_history (society_id, link_type, target_id, linked_id, origin, evidence_hash, note)
            SELECT ?, ?, {target_column}, {linked_column}, origin, evidence_hash, note
            FROM {table} WHERE {target_column} = ? AND stale = 1""",
        (society_id, link_type, target_id),
    )
    conn.execute(f"DELETE FROM {table} WHERE {target_column} = ? AND stale = 1", (target_id,))


def refresh_card_reconciliation(conn: sqlite3.Connection, society_id: int) -> None:
    """Recompute automatic settlements without committing or replacing human decisions."""
    previous_allocations = {(row["expense_entry_id"], row["line_id"]) for row in conn.execute(
        """SELECT x.expense_entry_id, x.line_id FROM card_expense_links x
           JOIN card_statement_lines l ON l.id = x.line_id JOIN card_statements s ON s.id = l.statement_id
           WHERE s.society_id = ? AND x.stale = 0""", (society_id,),
    )}
    for row in conn.execute(
        """SELECT x.line_id, x.evidence_hash, v.* FROM card_receipt_links x
           JOIN card_statement_lines l ON l.id = x.line_id
           JOIN card_statements s ON s.id = l.statement_id
           JOIN vouchers v ON v.id = x.voucher_id WHERE s.society_id = ? AND x.stale = 0""",
        (society_id,),
    ).fetchall():
        if row["evidence_hash"] != _receipt_evidence_hash(row) or not _receipt_file_current(row):
            conn.execute("UPDATE card_receipt_links SET stale = 1 WHERE line_id = ?", (row["line_id"],))
    conn.execute(
        """UPDATE card_receipt_links SET stale = 1
           WHERE stale = 0 AND line_id IN (
             SELECT r.line_id FROM card_receipt_links r
             JOIN card_statement_lines l ON l.id = r.line_id
             JOIN card_statements s ON s.id = l.statement_id
             LEFT JOIN card_expense_links x ON x.line_id = l.id AND x.stale = 0
             WHERE s.society_id = ? AND EXISTS (
               SELECT 1 FROM reconciliation_matches rm
               WHERE rm.society_id = s.society_id AND rm.voucher_id = r.voucher_id
                 AND rm.expense_entry_id IS NOT NULL AND rm.expense_entry_id IS NOT x.expense_entry_id
             )
           )""", (society_id,),
    )
    for row in conn.execute(
        """SELECT x.line_id, x.expense_entry_id, x.evidence_hash, e.* FROM card_expense_links x
           JOIN card_statement_lines l ON l.id = x.line_id
           JOIN card_statements s ON s.id = l.statement_id
           JOIN expense_entries e ON e.id = x.expense_entry_id WHERE s.society_id = ? AND x.stale = 0""",
        (society_id,),
    ).fetchall():
        if row["evidence_hash"] != _expense_evidence_hash(row):
            conn.execute("UPDATE card_expense_links SET stale = 1 WHERE line_id = ?", (row["line_id"],))
            conn.execute(
                """UPDATE card_decisions SET stale = 1 WHERE society_id = ?
                   AND action = 'confirm_allocation' AND target_type = 'expense' AND target_id = ?""",
                (society_id, row["expense_entry_id"]),
            )
    for row in conn.execute(
        """SELECT x.statement_id, x.evidence_hash, b.* FROM card_settlements x
           JOIN card_statements s ON s.id = x.statement_id
           JOIN bank_transactions b ON b.id = x.bank_txn_id
           WHERE s.society_id = ? AND x.stale = 0 AND x.origin = 'human'""",
        (society_id,),
    ).fetchall():
        if row["evidence_hash"] != _payment_evidence_hash(row):
            conn.execute("UPDATE card_settlements SET stale = 1 WHERE statement_id = ?", (row["statement_id"],))
    conn.execute(
        """DELETE FROM card_settlements WHERE origin = 'automatic' AND statement_id IN
           (SELECT id FROM card_statements WHERE society_id = ?)""",
        (society_id,),
    )
    statements = _statements(conn, society_id)
    reserved = {row[0] for row in conn.execute(
        """SELECT bank_txn_id FROM card_settlements
           WHERE stale = 0 AND origin = 'human'""",
    )}
    payments = [payment for payment in _payments(conn, society_id) if payment["id"] not in reserved]
    by_statement, by_payment = _candidate_maps(statements, payments, _rejected_settlements(conn, society_id))
    unpaid = {row[0] for row in conn.execute(
        "SELECT target_id FROM card_decisions WHERE society_id = ? AND action = 'mark_unpaid' AND stale = 0",
        (society_id,),
    )}
    occupied_statements = {row[0] for row in conn.execute(
        "SELECT statement_id FROM card_settlements",
    )}
    for statement in statements:
        candidates = by_statement.get(statement["id"], [])
        if (
            statement["id"] not in occupied_statements
            and statement["id"] not in unpaid
            and len(candidates) == 1
            and len(by_payment[candidates[0]]) == 1
            and not _card_identity_ambiguous(statement, statements)
        ):
            conn.execute(
                "INSERT INTO card_settlements (statement_id, bank_txn_id, origin, evidence_hash) VALUES (?, ?, 'automatic', ?)",
                (statement["id"], candidates[0], _payment_evidence_hash(next(p for p in payments if p["id"] == candidates[0]))),
            )
    conn.execute(
        """DELETE FROM card_expense_links WHERE origin = 'automatic' AND stale = 0
           AND line_id IN (SELECT l.id FROM card_statement_lines l
                           JOIN card_statements s ON s.id = l.statement_id WHERE s.society_id = ?)""",
        (society_id,),
    )
    by_line, by_expense = _purchase_candidates(conn, society_id, statements)
    occupied_lines = {row[0] for row in conn.execute("SELECT line_id FROM card_expense_links")}
    occupied_expenses = {row[0] for row in conn.execute("SELECT expense_entry_id FROM card_expense_links WHERE stale = 0")}
    expenses = {item["id"]: item for item in _expenses(conn, society_id)}
    for line_id, candidates in by_line.items():
        if (
            line_id not in occupied_lines and len(candidates) == 1
            and candidates[0] not in occupied_expenses and len(by_expense[candidates[0]]) == 1
        ):
            conn.execute(
                "INSERT INTO card_expense_links (line_id, expense_entry_id, origin, evidence_hash) VALUES (?, ?, 'automatic', ?)",
                (line_id, candidates[0], _expense_evidence_hash(expenses[candidates[0]])),
            )
    current_allocations = {(row["expense_entry_id"], row["line_id"]) for row in conn.execute(
        """SELECT x.expense_entry_id, x.line_id FROM card_expense_links x
           JOIN card_statement_lines l ON l.id = x.line_id JOIN card_statements s ON s.id = l.statement_id
           WHERE s.society_id = ? AND x.stale = 0""", (society_id,),
    )}
    for expense_id in {expense_id for expense_id, _ in previous_allocations ^ current_allocations}:
        conn.execute(
            """UPDATE card_decisions SET stale = 1 WHERE society_id = ? AND action = 'confirm_allocation'
               AND target_type = 'expense' AND target_id = ?""", (society_id, expense_id),
        )
    conn.execute(
        """DELETE FROM card_receipt_links WHERE origin = 'automatic' AND stale = 0
           AND line_id IN (SELECT l.id FROM card_statement_lines l
                           JOIN card_statements s ON s.id = l.statement_id WHERE s.society_id = ?)""",
        (society_id,),
    )
    by_line, by_voucher = _receipt_candidates(conn, society_id, statements)
    occupied_lines = {row[0] for row in conn.execute("SELECT line_id FROM card_receipt_links")}
    occupied_vouchers = {row[0] for row in conn.execute("SELECT voucher_id FROM card_receipt_links WHERE stale = 0")}
    reliable = {row["id"]: row for row in conn.execute(
        """SELECT * FROM vouchers WHERE society_id = ? AND ocr_confidence = 'MANUAL'
           AND card_manual_details_verified = 1""", (society_id,),
    )}
    for line_id, candidates in by_line.items():
        if (
            line_id not in occupied_lines and len(candidates) == 1
            and candidates[0] in reliable and candidates[0] not in occupied_vouchers
            and len(by_voucher[candidates[0]]) == 1
        ):
            conn.execute(
                "INSERT INTO card_receipt_links (line_id, voucher_id, origin, evidence_hash) VALUES (?, ?, 'automatic', ?)",
                (line_id, candidates[0], _receipt_evidence_hash(reliable[candidates[0]])),
            )


def _expense(conn: sqlite3.Connection, society_id: int, expense_id: int) -> sqlite3.Row:
    row = conn.execute(
        "SELECT * FROM expense_entries WHERE society_id = ? AND id = ?", (society_id, expense_id),
    ).fetchone()
    if row is None:
        raise CardNotFoundError("Expense not found in workspace")
    if row["is_non_expense_transfer"] or not _is_cc_method(row["payment_method"]):
        raise CardConflictError("Expense is not a card purchase")
    return row


def _line(conn: sqlite3.Connection, society_id: int, line_id: int) -> sqlite3.Row:
    row = conn.execute(
        """SELECT l.*, s.active FROM card_statement_lines l
           JOIN card_statements s ON s.id = l.statement_id WHERE s.society_id = ? AND l.id = ?""",
        (society_id, line_id),
    ).fetchone()
    if row is None:
        raise CardNotFoundError("Card charge not found in workspace")
    if not row["active"] or row["kind"] not in ("purchase", "fee"):
        raise CardConflictError("Card charge is stale or not a purchase")
    return row


def _decision(conn: sqlite3.Connection, society_id: int, action: str, target_type: str, target_id: int, linked_id: int, note: str) -> None:
    conn.execute(
        """INSERT INTO card_decisions (society_id, action, target_type, target_id, linked_id, note)
           VALUES (?, ?, ?, ?, ?, ?)
           ON CONFLICT(society_id, action, target_type, target_id, linked_id)
           DO UPDATE SET note = excluded.note, stale = 0, created_at = datetime('now')""",
        (society_id, action, target_type, target_id, linked_id, note),
    )


def _voucher(conn: sqlite3.Connection, society_id: int, voucher_id: int) -> sqlite3.Row:
    row = conn.execute("SELECT * FROM vouchers WHERE society_id = ? AND id = ?", (society_id, voucher_id)).fetchone()
    if row is None:
        raise CardNotFoundError("Receipt not found in workspace")
    if not _receipt_file_current(row) or row["ocr_confidence"] in ("PASSWORD_REQUIRED", "PDF_ERROR") or conn.execute(
        "SELECT 1 FROM card_statements WHERE society_id = ? AND file_hash = ?",
        (society_id, row["file_hash"]),
    ).fetchone():
        raise CardConflictError("Receipt evidence is unavailable or is a card statement")
    return row


def set_card_decision(
    conn: sqlite3.Connection, society_id: int, action: str, target_id: int, linked_ids: list[int], note: str,
) -> None:
    """Apply a validated, reversible decision; the caller owns the transaction."""
    if action == "link_expense":
        expense = _expense(conn, society_id, target_id)
        if not linked_ids or len(set(linked_ids)) != len(linked_ids):
            raise CardConflictError("Select distinct charges")
        lines = [_line(conn, society_id, line_id) for line_id in linked_ids]
        if sum(line["amount_paise"] for line in lines) != expense["amount_paise"]:
            raise CardConflictError("Charges must equal the tracker amount")
        for line in lines:
            existing = conn.execute("SELECT * FROM card_expense_links WHERE line_id = ?", (line["id"],)).fetchone()
            if existing and not existing["stale"] and existing["expense_entry_id"] != target_id:
                raise CardConflictError("Charge is already linked")
        existing_ids = {row[0] for row in conn.execute(
            "SELECT line_id FROM card_expense_links WHERE expense_entry_id = ? AND stale = 0", (target_id,),
        )}
        if existing_ids - set(linked_ids):
            raise CardConflictError("Unlink existing charges before changing the group")
        for line in lines:
            _archive_stale_link(conn, society_id, "expense", line["id"])
            conn.execute(
                """INSERT INTO card_expense_links (line_id, expense_entry_id, origin, evidence_hash, note)
                   VALUES (?, ?, 'human', ?, ?) ON CONFLICT(line_id) DO UPDATE SET
                   origin = 'human', evidence_hash = excluded.evidence_hash, note = excluded.note""",
                (line["id"], target_id, _expense_evidence_hash(expense), note),
            )
        conn.execute(
            "DELETE FROM card_decisions WHERE society_id = ? AND action = 'confirm_allocation' AND target_id = ?",
            (society_id, target_id),
        )
    elif action == "unlink_expense":
        if linked_ids:
            raise CardConflictError("Unlink does not accept linked IDs")
        _line(conn, society_id, target_id)
        link = conn.execute("SELECT * FROM card_expense_links WHERE line_id = ? AND stale = 0", (target_id,)).fetchone()
        if link is None:
            raise CardConflictError("Charge has no current expense link")
        conn.execute("DELETE FROM card_expense_links WHERE line_id = ?", (target_id,))
        _decision(conn, society_id, "reject_expense_suggestion", "line", target_id, link["expense_entry_id"], note)
        conn.execute(
            "DELETE FROM card_decisions WHERE society_id = ? AND action = 'confirm_allocation' AND target_id = ?",
            (society_id, link["expense_entry_id"]),
        )
    elif action in ("reject_expense_suggestion", "restore_expense_suggestion"):
        _line(conn, society_id, target_id)
        if len(linked_ids) != 1:
            raise CardConflictError("Select one expense")
        _expense(conn, society_id, linked_ids[0])
        if action == "reject_expense_suggestion":
            _decision(conn, society_id, action, "line", target_id, linked_ids[0], note)
        else:
            conn.execute(
                """DELETE FROM card_decisions WHERE society_id = ? AND action = 'reject_expense_suggestion'
                   AND target_type = 'line' AND target_id = ? AND linked_id = ?""",
                (society_id, target_id, linked_ids[0]),
            )
    elif action in ("confirm_allocation", "reopen_allocation"):
        expense = _expense(conn, society_id, target_id)
        if linked_ids:
            raise CardConflictError("Allocation review does not accept linked IDs")
        if action == "confirm_allocation":
            total = conn.execute(
                """SELECT COALESCE(SUM(l.amount_paise), 0) FROM card_expense_links x
                   JOIN card_statement_lines l ON l.id = x.line_id
                   WHERE x.expense_entry_id = ? AND x.stale = 0""",
                (target_id,),
            ).fetchone()[0]
            if total != expense["amount_paise"] or not note.strip():
                raise CardConflictError("Complete allocation and review note are required")
            _decision(conn, society_id, action, "expense", target_id, 0, note)
        else:
            conn.execute(
                "DELETE FROM card_decisions WHERE society_id = ? AND action = 'confirm_allocation' AND target_id = ?",
                (society_id, target_id),
            )
    elif action in ("link_receipt", "reject_receipt_suggestion", "restore_receipt_suggestion"):
        line = _line(conn, society_id, target_id)
        if len(linked_ids) != 1:
            raise CardConflictError("Select one receipt")
        voucher = _voucher(conn, society_id, linked_ids[0])
        if action == "link_receipt":
            if voucher["ocr_amount_paise"] and voucher["ocr_amount_paise"] != line["amount_paise"]:
                raise CardConflictError("Receipt amount does not match the charge")
            existing = conn.execute(
                "SELECT * FROM card_receipt_links WHERE line_id = ? OR (voucher_id = ? AND stale = 0)",
                (target_id, voucher["id"]),
            ).fetchall()
            if any(not row["stale"] and (row["line_id"] != target_id or row["voucher_id"] != voucher["id"]) for row in existing):
                raise CardConflictError("Receipt or charge is already linked")
            expense_link = conn.execute(
                "SELECT expense_entry_id FROM card_expense_links WHERE line_id = ? AND stale = 0", (target_id,),
            ).fetchone()
            expense_id = expense_link[0] if expense_link else None
            if conn.execute(
                """SELECT 1 FROM reconciliation_matches WHERE society_id = ? AND voucher_id = ?
                   AND expense_entry_id IS NOT NULL AND expense_entry_id IS NOT ? LIMIT 1""",
                (society_id, voucher["id"], expense_id),
            ).fetchone():
                raise CardConflictError("Receipt is attached to another expense")
            _archive_stale_link(conn, society_id, "receipt", target_id)
            conn.execute(
                """INSERT INTO card_receipt_links (line_id, voucher_id, origin, evidence_hash, note)
                   VALUES (?, ?, 'human', ?, ?) ON CONFLICT(line_id) DO UPDATE SET
                   origin = 'human', evidence_hash = excluded.evidence_hash, note = excluded.note""",
                (target_id, voucher["id"], _receipt_evidence_hash(voucher), note),
            )
        elif action == "reject_receipt_suggestion":
            _decision(conn, society_id, action, "line", target_id, voucher["id"], note)
        else:
            conn.execute(
                """DELETE FROM card_decisions WHERE society_id = ? AND action = 'reject_receipt_suggestion'
                   AND target_type = 'line' AND target_id = ? AND linked_id = ?""",
                (society_id, target_id, voucher["id"]),
            )
    elif action == "unlink_receipt":
        if linked_ids:
            raise CardConflictError("Unlink does not accept linked IDs")
        _line(conn, society_id, target_id)
        link = conn.execute("SELECT * FROM card_receipt_links WHERE line_id = ? AND stale = 0", (target_id,)).fetchone()
        if link is None:
            raise CardConflictError("Charge has no current receipt link")
        conn.execute("DELETE FROM card_receipt_links WHERE line_id = ?", (target_id,))
        _decision(conn, society_id, "reject_receipt_suggestion", "line", target_id, link["voucher_id"], note)
    elif action in ("link_settlement", "unlink_settlement", "mark_unpaid"):
        statement = next((item for item in _statements(conn, society_id) if item["id"] == target_id), None)
        if statement is None:
            raise CardNotFoundError("Statement not found in workspace")
        if not statement["active"]:
            raise CardConflictError("Statement evidence is stale")
        link = conn.execute("SELECT * FROM card_settlements WHERE statement_id = ? AND stale = 0", (target_id,)).fetchone()
        unpaid = conn.execute(
            """SELECT 1 FROM card_decisions WHERE society_id = ? AND action = 'mark_unpaid'
               AND target_id = ? AND stale = 0""",
            (society_id, target_id),
        ).fetchone()
        if action == "link_settlement":
            if len(linked_ids) != 1:
                raise CardConflictError("Select one bank payment")
            payment = next((item for item in _payments(conn, society_id) if item["id"] == linked_ids[0]), None)
            if payment is None:
                exists = conn.execute(
                    """SELECT 1 FROM bank_transactions b JOIN bank_accounts a ON a.id = b.account_id
                       WHERE a.society_id = ? AND b.id = ?""",
                    (society_id, linked_ids[0]),
                ).fetchone()
                if exists is None:
                    raise CardNotFoundError("Bank payment not found in workspace")
                raise CardConflictError("Bank transaction is not an available card payment")
            if not _eligible(statement, payment):
                raise CardConflictError("Payment does not match the complete statement")
            if unpaid or (link and link["bank_txn_id"] != payment["id"]):
                raise CardConflictError("Undo the existing settlement decision first")
            if conn.execute(
                "SELECT 1 FROM card_settlements WHERE bank_txn_id = ? AND statement_id != ? AND stale = 0",
                (payment["id"], target_id),
            ).fetchone():
                raise CardConflictError("Bank payment is already linked")
            _archive_stale_link(conn, society_id, "settlement", target_id)
            conn.execute(
                """INSERT INTO card_settlements (statement_id, bank_txn_id, origin, evidence_hash, note)
                   VALUES (?, ?, 'human', ?, ?) ON CONFLICT(statement_id) DO UPDATE SET
                   origin = 'human', evidence_hash = excluded.evidence_hash, note = excluded.note""",
                (target_id, payment["id"], _payment_evidence_hash(payment), note),
            )
        elif action == "mark_unpaid":
            if linked_ids or link or statement["balance_status"] != "balanced":
                raise CardConflictError("Only a complete, unlinked statement can be marked unpaid")
            match = re.search(r"\b\d{4}-\d{2}-\d{2}\b", note)
            try:
                as_of = date.fromisoformat(match.group()) if match else None
            except ValueError as exc:
                raise CardConflictError("A valid as-of date is required") from exc
            if not as_of or not note.replace(match.group(), "").strip(" :,-") or as_of.isoformat() < statement["period_end"]:
                raise CardConflictError("An as-of date and explanation are required")
            _decision(conn, society_id, "mark_unpaid", "statement", target_id, 0, note)
        else:
            if linked_ids or (link is None and not unpaid):
                raise CardConflictError("No current settlement decision to undo")
            if link:
                conn.execute("DELETE FROM card_settlements WHERE statement_id = ?", (target_id,))
                _decision(conn, society_id, "reject_settlement_suggestion", "statement", target_id, link["bank_txn_id"], note)
            conn.execute(
                "DELETE FROM card_decisions WHERE society_id = ? AND action = 'mark_unpaid' AND target_id = ?",
                (society_id, target_id),
            )
    else:
        raise CardConflictError("Unsupported card decision")


def get_card_month(conn: sqlite3.Connection, society_id: int, month_key: str) -> dict:
    """Return card evidence relevant to a calendar month."""
    try:
        if len(month_key) != 7 or month_key[4] != "-":
            raise ValueError(month_key)
        year, month = int(month_key[:4]), int(month_key[5:])
        start = date(year, month, 1)
        end = date(year, month, monthrange(year, month)[1])
    except (ValueError, OverflowError) as exc:
        raise ValueError(f"Invalid month: {month_key}") from exc
    if conn.execute("SELECT 1 FROM societies WHERE id = ?", (society_id,)).fetchone() is None:
        raise ValueError(f"Society id={society_id} not found")
    statements = _statements(conn, society_id)
    payments = _payments(conn, society_id)
    by_statement, _ = _candidate_maps(statements, payments, _rejected_settlements(conn, society_id))
    unpaid = {row[0] for row in conn.execute(
        "SELECT target_id FROM card_decisions WHERE society_id = ? AND action = 'mark_unpaid' AND stale = 0",
        (society_id,),
    )}
    settlements = {
        row["statement_id"]: dict(row) for row in conn.execute(
            """SELECT cs.* FROM card_settlements cs JOIN card_statements s ON s.id = cs.statement_id
               WHERE s.society_id = ? AND cs.stale = 0""",
            (society_id,),
        )
    }
    stale_settlements: dict[int, list[dict]] = {}
    for row in conn.execute(
        """SELECT statement_id AS target_id, bank_txn_id AS linked_id, origin, note
           FROM card_settlements WHERE stale = 1 AND statement_id IN
             (SELECT id FROM card_statements WHERE society_id = ?)
           UNION ALL
           SELECT target_id, linked_id, origin, note FROM card_link_history
           WHERE society_id = ? AND link_type = 'settlement'""", (society_id, society_id),
    ):
        stale_settlements.setdefault(row["target_id"], []).append(dict(row))
    stale_statement_decisions: dict[int, list[dict]] = {}
    for row in conn.execute(
        """SELECT target_id, action, linked_id, note FROM card_decisions
           WHERE society_id = ? AND target_type = 'statement' AND stale = 1 ORDER BY id""", (society_id,),
    ):
        stale_statement_decisions.setdefault(row["target_id"], []).append(dict(row))
    accounts = conn.execute(
        "SELECT statement_start, statement_end FROM bank_accounts WHERE society_id = ?",
        (society_id,),
    ).fetchall()
    visible = []
    for statement in statements:
        if (
            statement["period_start"] and statement["period_end"]
            and (statement["period_start"] > end.isoformat() or statement["period_end"] < start.isoformat())
        ):
            continue
        link = settlements.get(statement["id"])
        statement["stale_settlements"] = stale_settlements.get(statement["id"], [])
        statement["stale_decisions"] = stale_statement_decisions.get(statement["id"], [])
        statement["bank_txn_id"] = link["bank_txn_id"] if link else None
        statement["bank_payment"] = None
        if link:
            payment_row = conn.execute(
                """SELECT bt.id, bt.txn_date, bt.month_key, bt.narration, bt.debit_paise
                   FROM bank_transactions bt JOIN bank_accounts ba ON ba.id = bt.account_id
                   WHERE ba.society_id = ? AND bt.id = ?""",
                (society_id, link["bank_txn_id"]),
            ).fetchone()
            statement["bank_payment"] = dict(payment_row) if payment_row else None
        statement["candidate_bank_payments"] = [
            payment for payment in payments if payment["id"] in by_statement.get(statement["id"], [])
        ]
        if not statement["active"]:
            statement["settlement_status"] = "unknown"
            statement["issues"].append("Statement evidence is stale")
        elif statement["balance_status"] == "unbalanced":
            statement["settlement_status"] = "review"
        elif statement["balance_status"] != "balanced":
            statement["settlement_status"] = "unknown"
        elif statement["id"] in unpaid:
            statement["settlement_status"] = "unpaid"
        elif link:
            statement["settlement_status"] = "settled"
        elif by_statement.get(statement["id"]) or _card_identity_ambiguous(statement, statements):
            statement["settlement_status"] = "review"
            if _card_identity_ambiguous(statement, statements):
                statement["issues"].append("Card identity or overlapping cycles require review")
        elif any(
            row["statement_start"] and row["statement_end"]
            and row["statement_start"] <= statement["period_end"] <= row["statement_end"]
            for row in accounts
        ):
            statement["settlement_status"] = "review"
            statement["issues"].append("Payment not found in available bank evidence")
        else:
            statement["settlement_status"] = "unknown"
            statement["issues"].append("Bank coverage unavailable")
        visible.append(statement)
    assigned = {link["bank_txn_id"] for link in settlements.values()}
    expenses = _expenses(conn, society_id)
    expense_map = {expense["id"]: expense for expense in expenses}
    expense_links = {
        row["line_id"]: dict(row) for row in conn.execute(
            """SELECT x.* FROM card_expense_links x
               JOIN card_statement_lines l ON l.id = x.line_id
               JOIN card_statements s ON s.id = l.statement_id WHERE s.society_id = ?""",
            (society_id,),
        )
    }
    all_lines = {
        line["id"]: line for statement in statements for line in statement["lines"]
        if line["kind"] in ("purchase", "fee")
    }
    by_line, _ = _purchase_candidates(conn, society_id, statements)
    receipt_candidates, _ = _receipt_candidates(conn, society_id, statements)
    receipt_links = {
        row["line_id"]: dict(row) for row in conn.execute(
            """SELECT x.* FROM card_receipt_links x
               JOIN card_statement_lines l ON l.id = x.line_id
               JOIN card_statements s ON s.id = l.statement_id WHERE s.society_id = ?""",
            (society_id,),
        )
    }
    link_history: dict[int, list[dict]] = {}
    for row in conn.execute(
        """SELECT link_type, target_id, linked_id, origin, note FROM card_link_history
           WHERE society_id = ? AND link_type IN ('expense', 'receipt') ORDER BY id""", (society_id,),
    ):
        link_history.setdefault(row["target_id"], []).append(dict(row))
    rejected_expenses: dict[int, list[int]] = {}
    rejected_receipts: dict[int, list[int]] = {}
    stale_line_decisions: dict[int, list[dict]] = {}
    for row in conn.execute(
        """SELECT target_id, action, linked_id, note FROM card_decisions
           WHERE society_id = ? AND target_type = 'line' AND stale = 1 ORDER BY id""", (society_id,),
    ):
        stale_line_decisions.setdefault(row["target_id"], []).append(dict(row))
    for row in conn.execute(
        """SELECT action, target_id, linked_id FROM card_decisions
           WHERE society_id = ? AND stale = 0 AND target_type = 'line'
             AND action IN ('reject_expense_suggestion', 'reject_receipt_suggestion')""",
        (society_id,),
    ):
        target = rejected_expenses if row["action"] == "reject_expense_suggestion" else rejected_receipts
        target.setdefault(row["target_id"], []).append(row["linked_id"])
    purchases = []
    for statement in visible:
        for line in statement["lines"]:
            if line["kind"] not in ("purchase", "fee"):
                continue
            link = expense_links.get(line["id"])
            receipt = receipt_links.get(line["id"])
            stale = not statement["active"] or (link is not None and link["stale"])
            receipt_stale = not statement["active"] or (receipt is not None and receipt["stale"])
            stale_links = list(link_history.get(line["id"], []))
            for kind, record, is_stale, linked_key in (
                ("expense", link, stale, "expense_entry_id"),
                ("receipt", receipt, receipt_stale, "voucher_id"),
            ):
                if record and is_stale:
                    stale_links.append({
                        "link_type": kind, "linked_id": record[linked_key],
                        "origin": record["origin"], "note": record["note"],
                    })
            purchases.append({
                **line,
                "line_id": line["id"],
                "statement_active": bool(statement["active"]),
                "expense_entry_id": link["expense_entry_id"] if link and not stale else None,
                "purchase_status": "stale" if stale else "matched" if link else "suggested" if by_line.get(line["id"]) else "unmatched",
                "candidate_expense_ids": by_line.get(line["id"], []),
                "rejected_expense_ids": rejected_expenses.get(line["id"], []),
                "voucher_id": receipt["voucher_id"] if receipt and not receipt_stale else None,
                "receipt_status": (
                    "stale" if receipt_stale else
                    "human_verified" if receipt and receipt["origin"] == "human" else
                    "auto_verified" if receipt else
                    "suggested" if receipt_candidates.get(line["id"]) else "unlinked"
                ),
                "candidate_voucher_ids": receipt_candidates.get(line["id"], []),
                "rejected_voucher_ids": rejected_receipts.get(line["id"], []),
                "stale_links": stale_links,
                "stale_decisions": stale_line_decisions.get(line["id"], []),
            })
    active_links = [link for link in expense_links.values() if not link["stale"]]
    linked_expense_ids = {link["expense_entry_id"] for link in active_links}
    for expense in expenses:
        if expense["month_key"] != month_key or expense["id"] in linked_expense_ids:
            continue
        covered = any(
            statement["active"] and statement["complete"] and statement["period_start"]
            and statement["period_end"]
            and statement["period_start"] <= expense["txn_date"] <= statement["period_end"]
            for statement in statements
        )
        purchases.append({
            "line_id": None,
            "statement_active": False,
            "expense_entry_id": expense["id"],
            "txn_date": expense["txn_date"],
            "merchant": expense["vendor_name"],
            "amount_paise": expense["amount_paise"],
            "purchase_status": "unmatched" if covered else "pending",
            "candidate_expense_ids": [],
            "rejected_expense_ids": [],
            "voucher_id": None,
            "receipt_status": "unlinked",
            "candidate_voucher_ids": [],
            "rejected_voucher_ids": [],
            "stale_links": [],
            "stale_decisions": [],
        })
    confirmations = {row[0] for row in conn.execute(
        """SELECT target_id FROM card_decisions
           WHERE society_id = ? AND action = 'confirm_allocation' AND stale = 0""",
        (society_id,),
    )}
    allocations = []
    for expense_id in linked_expense_ids:
        expense = expense_map.get(expense_id)
        if not expense:
            continue
        lines = [all_lines[link["line_id"]] for link in active_links if link["expense_entry_id"] == expense_id]
        if expense["month_key"] != month_key and not any(line["txn_date"][:7] == month_key for line in lines):
            continue
        months: dict[str, int] = {}
        for line in lines:
            key = line["txn_date"][:7]
            months[key] = months.get(key, 0) + line["amount_paise"]
        allocations.append({
            "expense_entry_id": expense_id,
            "txn_date": expense["txn_date"],
            "amount_paise": expense["amount_paise"],
            "months": months,
            "review_status": "confirmed" if expense_id in confirmations else "proposed",
        })
    return {
        "month_key": month_key,
        "statements": visible,
        "purchases": purchases,
        "allocations": allocations,
        "available_expenses": [
            {key: expense[key] for key in ("id", "txn_date", "month_key", "vendor_name", "description", "amount_paise")}
            for expense in expenses
        ],
        "available_receipts": [
            {key: row[key] for key in ("id", "voucher_code", "file_name", "file_type", "ocr_vendor",
                                       "ocr_date", "ocr_amount_paise", "ocr_confidence")} for row in conn.execute(
                """SELECT v.id, v.voucher_code, v.file_name, v.file_type, v.ocr_vendor,
                          v.ocr_date, v.ocr_amount_paise, v.ocr_confidence, v.file_path, v.file_hash
                   FROM vouchers v WHERE v.society_id = ?
                     AND v.ocr_confidence NOT IN ('PASSWORD_REQUIRED', 'PDF_ERROR')
                     AND NOT EXISTS (SELECT 1 FROM card_statements s
                                     WHERE s.society_id = v.society_id AND s.file_hash = v.file_hash)
                   ORDER BY v.id""",
                (society_id,),
            ) if _receipt_file_current(row)
        ],
        "unmatched_bank_payments": [
            payment for payment in payments if payment["month_key"] == month_key and payment["id"] not in assigned
        ],
    }


def get_card_period(conn: sqlite3.Connection, society_id: int, months: list[str]) -> dict:
    """Combine monthly read models without duplicating overlapping evidence."""
    statements: dict[int, dict] = {}
    purchases: dict[tuple[str, int], dict] = {}
    allocations: dict[int, dict] = {}
    payments: dict[int, dict] = {}
    for month in months:
        view = get_card_month(conn, society_id, month)
        statements.update((item["id"], item) for item in view["statements"])
        for item in view["purchases"]:
            key = ("line", item["line_id"]) if item["line_id"] is not None else ("expense", item["expense_entry_id"])
            purchases[key] = item
        allocations.update((item["expense_entry_id"], item) for item in view["allocations"])
        payments.update((item["id"], item) for item in view["unmatched_bank_payments"])
    return {
        "statements": list(statements.values()),
        "purchases": list(purchases.values()),
        "allocations": list(allocations.values()),
        "unmatched_bank_payments": list(payments.values()),
    }
