"""Unified pluggable Multi-Bank Parser Registry & spreadsheet classifier."""

from __future__ import annotations

import csv
from pathlib import Path
import sqlite3
from typing import Iterable

import openpyxl

from rwa_audit.db import content_hash
from rwa_audit.parsers.base import BankParser, BankStatementResult
from rwa_audit.parsers.icici_bank import IciciBankParser

_BANK_HEADER_SIGNALS = {
    "withdrawal",
    "withdrawal amt",
    "withdrawal amt.",
    "withdrawal amount",
    "withdrawal amount(inr)",
    "debit",
    "debit amount",
    "dr",
    "deposit",
    "deposit amt",
    "deposit amt.",
    "deposit amount",
    "deposit amount(inr)",
    "credit",
    "credit amount",
    "cr",
    "closing balance",
    "running balance",
    "balance",
    "balance(inr)",
    "narration",
    "transaction remarks",
    "particulars",
    "chq./ref.no.",
    "cheque number",
    "value dt",
    "value date",
    "transaction date",
    "txn date",
    "tran date",
    "ref no",
    "ref no.",
    "dr/cr",
    "dr / cr",
    "cr/dr",
    "cr / dr",
    "txn type",
    "transaction type",
    "d/c",
}

_EXPENSE_TRACKER_SIGNALS = {
    "category",
    "subcategory",
    "payment method",
    "payment mode",
    "vendor name",
    "vendor",
    "approved by",
    "receipt number",
    "quarter",
}


def _scan_first_rows(file_path: Path, max_rows: int = 35) -> list[list[str]]:
    ext = file_path.suffix.lower()
    rows: list[list[str]] = []
    if ext == ".csv":
        with file_path.open("r", encoding="utf-8-sig", errors="replace", newline="") as fh:
            reader = csv.reader(fh)
            for idx, row in enumerate(reader):
                if idx >= max_rows:
                    break
                rows.append([str(c or "").strip() for c in row])
    elif ext in {".xlsx", ".xlsm"}:
        wb = openpyxl.load_workbook(file_path, read_only=True, data_only=True)
        try:
            ws = wb.active
            for idx, row in enumerate(ws.iter_rows(values_only=True)):
                if idx >= max_rows:
                    break
                rows.append([str(c or "").strip() for c in row])
        finally:
            wb.close()
    return rows


def is_bank_statement_spreadsheet(
    file_path: Path, saved_signatures: set[str] | None = None
) -> bool:
    """Distinguish a bank statement .csv/.xlsx from an Expense Tracker spreadsheet."""
    file_path = Path(file_path)
    if file_path.suffix.lower() not in {".csv", ".xlsx", ".xlsm"}:
        return False
    try:
        rows = _scan_first_rows(file_path, max_rows=40)
    except Exception:
        return False

    for row in rows:
        if saved_signatures:
            sig = content_hash(*[c.lower().strip() for c in row])
            if sig in saved_signatures:
                return True
        norm_cells = {c.lower().strip() for c in row if c and c.strip()}
        if len(norm_cells) < 3:
            continue
        exp_hits = sum(1 for c in norm_cells if c in _EXPENSE_TRACKER_SIGNALS)
        if exp_hits >= 2:
            return False
        bank_hits = sum(
            1
            for c in norm_cells
            if c in _BANK_HEADER_SIGNALS
            or any(
                k in c
                for k in (
                    "withdrawal",
                    "closing balance",
                    "running balance",
                    "narration",
                    "transaction remarks",
                    "dr/cr",
                    "dr / cr",
                    "cr/dr",
                    "cr / dr",
                    "debit",
                    "credit",
                    "deposit",
                    "particular",
                )
            )
        )
        has_date = any("date" in c or c in {"dt", "value dt"} for c in norm_cells)
        has_money = any(
            k in c
            for c in norm_cells
            for k in ("debit", "credit", "withdrawal", "deposit", "balance", "dr/cr", "dr / cr", "cr/dr", "amount")
        )
        if has_date and has_money and bank_hits >= 2:
            return True
    return False


def get_pdf_bank_parsers() -> list[BankParser]:
    """Return all registered PDF BankParsers in priority order."""
    parsers: list[BankParser] = [IciciBankParser()]
    try:
        from rwa_audit.parsers.hdfc_bank import HdfcBankParser

        parsers.append(HdfcBankParser())
    except ImportError:
        pass
    try:
        from rwa_audit.parsers.sbi_bank import SbiBankParser

        parsers.append(SbiBankParser())
    except ImportError:
        pass
    return parsers


def can_parse_bank_pdf(pdf_path: Path) -> bool:
    """Return True if any registered PDF bank parser recognizes pdf_path."""
    if pdf_path.suffix.lower() != ".pdf":
        return False
    return any(p.can_parse(pdf_path) for p in get_pdf_bank_parsers())


def upsert_bank_statement_result(
    conn: sqlite3.Connection,
    society_id: int,
    result: BankStatementResult,
    fund_type_override: str | None = None,
) -> tuple[BankStatementResult, int]:
    """Idempotently persist a parsed BankStatementResult and return (result, account_id)."""
    fund_type = (fund_type_override or result.account.fund_type).upper()
    conn.execute(
        """
        INSERT INTO bank_accounts (
            society_id, account_no, account_name, fund_type, bank_name,
            opening_balance_paise, closing_balance_paise,
            statement_start, statement_end, balance_verified
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        ON CONFLICT(society_id, account_no) DO UPDATE SET
            account_name = excluded.account_name,
            bank_name = excluded.bank_name,
            opening_balance_paise = excluded.opening_balance_paise,
            closing_balance_paise = excluded.closing_balance_paise,
            statement_start = excluded.statement_start,
            statement_end = excluded.statement_end,
            balance_verified = excluded.balance_verified
        """,
        (
            society_id,
            result.account.account_no,
            result.account.account_name,
            fund_type,
            result.account.bank_name,
            result.opening_balance_paise,
            result.closing_balance_paise,
            result.account.statement_start,
            result.account.statement_end,
            1 if result.balance_verified else 0,
        ),
    )
    acc_row = conn.execute(
        "SELECT id, fund_type FROM bank_accounts WHERE society_id = ? AND account_no = ?",
        (society_id, result.account.account_no),
    ).fetchone()
    account_id = int(acc_row["id"])

    seen_counts: dict[str, int] = {}
    for txn in result.transactions:
        base_sig = content_hash(
            result.account.account_no,
            txn.txn_date,
            txn.txn_id,
            txn.debit_paise,
            txn.credit_paise,
            txn.running_balance_paise,
            txn.narration,
        )
        occ = seen_counts.get(base_sig, 0) + 1
        seen_counts[base_sig] = occ
        ckey = content_hash(base_sig, occ)
        # Preserve backwards compatibility with pre-Phase-3 ICICI content_key to avoid duplicates on re-scan
        if result.account.bank_name == "ICICI Bank" and occ == 1:
            legacy_ckey = content_hash(
                society_id,
                result.account.account_no,
                txn.txn_date,
                txn.txn_id,
                txn.debit_paise,
                txn.credit_paise,
                txn.running_balance_paise,
            )
            has_legacy = conn.execute(
                "SELECT 1 FROM bank_transactions WHERE account_id = ? AND content_key = ?",
                (account_id, legacy_ckey),
            ).fetchone()
            if has_legacy:
                ckey = legacy_ckey
        conn.execute(
            """
            INSERT INTO bank_transactions (
                account_id, content_key, sno, txn_date, txn_id, cheque_no,
                narration, debit_paise, credit_paise, running_balance_paise,
                source_file, source_page, month_key
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(account_id, content_key) DO UPDATE SET
                sno = excluded.sno,
                source_file = excluded.source_file,
                source_page = excluded.source_page
            """,
            (
                account_id,
                ckey,
                txn.sno,
                txn.txn_date,
                txn.txn_id,
                txn.cheque_no,
                txn.narration,
                txn.debit_paise,
                txn.credit_paise,
                txn.running_balance_paise,
                result.source_file,
                txn.source_page,
                txn.month_key,
            ),
        )

    conn.commit()
    return result, account_id


def import_any_bank_statement(
    conn: sqlite3.Connection,
    society_id: int,
    file_path: Path,
    fund_type_override: str | None = None,
) -> tuple[BankStatementResult, int]:
    """Auto-detect bank format (ICICI/HDFC/SBI PDF or Universal Bank CSV/Excel) and import."""
    file_path = Path(file_path)
    ext = file_path.suffix.lower()

    if ext == ".pdf":
        for parser in get_pdf_bank_parsers():
            if parser.can_parse(file_path):
                res = parser.parse(file_path)
                return upsert_bank_statement_result(conn, society_id, res, fund_type_override)
        raise ValueError(
            f"[{file_path.name}] Unsupported bank PDF format. Currently supported PDFs: ICICI, HDFC, SBI. "
            "Tip: Download your bank statement as CSV or Excel (.xlsx) from NetBanking for universal support."
        )

    if ext in {".csv", ".xlsx", ".xlsm"}:
        from rwa_audit.parsers.generic_bank_tabular import GenericBankTabularParser

        parser = GenericBankTabularParser(conn=conn, society_id=society_id)
        res = parser.parse(file_path)
        return upsert_bank_statement_result(conn, society_id, res, fund_type_override)

    raise ValueError(f"[{file_path.name}] Unsupported bank statement file type: {ext}")
