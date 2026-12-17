"""ICICI Bank PDF account statement parser with 0-paise running-balance proof."""

from __future__ import annotations

from datetime import datetime
from pathlib import Path
import re
import sqlite3

import pdfplumber

from rwa_audit.db import content_hash
from rwa_audit.money import format_inr, to_paise
from rwa_audit.parsers.base import (
    BankParser,
    BankStatementResult,
    ParsedAccountMeta,
    ParsedBankTxn,
)

_ACCT_NO_RE = re.compile(r"Account\s*number:\s*(\d+)", re.IGNORECASE)
_ACCT_NAME_RE = re.compile(
    r"Account\s*name:\s*(.+?)Account\s*number:", re.IGNORECASE | re.DOTALL
)
_PERIOD_RE = re.compile(
    r"Statement\s+of\s+transactions\s+from\s+(.+?)\s*-\s*(.+?)(?:\n|$)", re.IGNORECASE
)
_DATE_CLEAN_RE = re.compile(r"[\s\u00ad\ufffd]+")
_DATE_RE = re.compile(r"^(\d{1,2})-([A-Za-z]{3})-(\d{4})$")


class BalanceMismatchError(ValueError):
    """Raised when a bank statement's running balance fails 0-paise verification."""


def _parse_icici_date(raw: str) -> str:
    cleaned = _DATE_CLEAN_RE.sub("", (raw or "").strip())
    # Handle hyphen-wrapped dates like "02-Apr-2026" or "02-Apr2026"
    m = _DATE_RE.match(cleaned)
    if not m:
        m2 = re.match(r"^(\d{1,2})-([A-Za-z]{3})(\d{4})$", cleaned)
        if not m2:
            raise ValueError(f"Unrecognized ICICI transaction date: {raw!r}")
        day, mon, year = m2.groups()
    else:
        day, mon, year = m.groups()
    dt = datetime.strptime(f"{day}-{mon}-{year}", "%d-%b-%Y")
    return dt.strftime("%Y-%m-%d")


def _clean_narration(raw: str) -> str:
    if not raw:
        return ""
    # ICICI wraps long UPI/IMPS tokens mid-word with newlines; collapse newlines cleanly
    lines = [line.strip() for line in raw.splitlines() if line.strip()]
    joined = "".join(
        part if (i == 0 or part.startswith("/") or lines[i - 1].endswith("/") or lines[i - 1].endswith("-"))
        else (" " + part if len(part) > 2 and " " in raw else part)
        for i, part in enumerate(lines)
    )
    return re.sub(r"\s+", " ", joined).strip()


def verify_running_balances(txns: list[ParsedBankTxn], source_name: str = "") -> tuple[int, int, int, int]:
    """Verify every consecutive transaction row to 0 paise.

    Returns (opening_balance_paise, closing_balance_paise, total_debits_paise, total_credits_paise).
    Raises BalanceMismatchError on any variance != 0.
    """
    prefix = f"[{source_name}] " if source_name else ""
    if not txns:
        raise BalanceMismatchError(
            f"{prefix}No transactions could be read from this PDF. "
            "Ensure it is an original ICICI Bank digital statement PDF (not a scanned image)."
        )

    first = txns[0]
    opening = first.running_balance_paise - first.credit_paise + first.debit_paise
    expected_bal = opening
    total_debits = 0
    total_credits = 0

    for txn in txns:
        expected_bal = expected_bal + txn.credit_paise - txn.debit_paise
        if expected_bal != txn.running_balance_paise:
            diff = txn.running_balance_paise - expected_bal
            raise BalanceMismatchError(
                f"{prefix}Running balance mismatch at row #{txn.sno} (page {txn.source_page}, "
                f"date {txn.txn_date}): expected {format_inr(expected_bal)}, got "
                f"{format_inr(txn.running_balance_paise)} (diff {format_inr(diff)}). "
                "Re-download the original PDF directly from ICICI NetBanking."
            )
        total_debits += txn.debit_paise
        total_credits += txn.credit_paise

    closing = txns[-1].running_balance_paise
    if opening + total_credits - total_debits != closing:
        raise BalanceMismatchError(f"{prefix}Summary opening + credits - debits != closing")
    return opening, closing, total_debits, total_credits


class IciciBankParser(BankParser):
    """Parser for ICICI Bank Special Savings / Current Account PDF statements."""

    def can_parse(self, pdf_path: Path) -> bool:
        if pdf_path.suffix.lower() != ".pdf":
            return False
        try:
            with pdfplumber.open(pdf_path) as pdf:
                if not pdf.pages:
                    return False
                first_text = pdf.pages[0].extract_text() or ""
                return (
                    "icic0" in first_text.lower()
                    or "icici bank" in first_text.lower()
                    or "account statement" in first_text.lower()
                ) and "account number:" in first_text.lower()
        except Exception:
            return False

    def parse(self, pdf_path: Path) -> BankStatementResult:
        pdf_path = Path(pdf_path)
        txns: list[ParsedBankTxn] = []
        account_no = ""
        account_name = ""
        statement_start = ""
        statement_end = ""

        with pdfplumber.open(pdf_path) as pdf:
            if not pdf.pages:
                raise ValueError(f"Empty PDF: {pdf_path}")

            p1_text = pdf.pages[0].extract_text() or ""
            m_no = _ACCT_NO_RE.search(p1_text)
            if m_no:
                account_no = m_no.group(1).strip()

            m_name = _ACCT_NAME_RE.search(p1_text)
            if m_name:
                raw_name = m_name.group(1)
                # Strip any side-by-side column labels like "Account currency: INR"
                lines = []
                for ln in raw_name.splitlines():
                    ln = re.split(r"Account\s+(?:type|currency):|IFSC\s+code:", ln, flags=re.I)[0].strip()
                    if ln:
                        lines.append(ln)
                account_name = " ".join(lines).strip()

            m_per = _PERIOD_RE.search(p1_text)
            if m_per:
                statement_start = m_per.group(1).strip()
                statement_end = m_per.group(2).strip()

            for page_idx, page in enumerate(pdf.pages, start=1):
                tables = page.extract_tables() or []
                for table in tables:
                    for row in table:
                        if not row or len(row) < 8:
                            continue
                        sno_raw = (row[0] or "").strip()
                        if not sno_raw.isdigit():
                            continue
                        sno = int(sno_raw)
                        txn_id = re.sub(r"\s+", "", (row[1] or "").strip())
                        txn_date = _parse_icici_date(row[2] or "")
                        cheque_no = re.sub(r"\s+", "", (row[3] or "").strip())
                        narration = _clean_narration(row[4] or "")
                        debit_paise = to_paise(row[5])
                        credit_paise = to_paise(row[6])
                        running_balance_paise = to_paise(row[7])
                        txns.append(
                            ParsedBankTxn(
                                sno=sno,
                                txn_id=txn_id,
                                txn_date=txn_date,
                                cheque_no=cheque_no,
                                narration=narration,
                                debit_paise=debit_paise,
                                credit_paise=credit_paise,
                                running_balance_paise=running_balance_paise,
                                source_page=page_idx,
                            )
                        )

        opening, closing, total_debits, total_credits = verify_running_balances(txns, pdf_path.name)
        fund_type = "CORPUS" if "CORPUS" in account_name.upper() else "OPERATING"
        meta = ParsedAccountMeta(
            account_no=account_no,
            account_name=account_name,
            fund_type=fund_type,
            bank_name="ICICI Bank",
            statement_start=statement_start,
            statement_end=statement_end,
        )
        return BankStatementResult(
            account=meta,
            transactions=txns,
            opening_balance_paise=opening,
            closing_balance_paise=closing,
            total_debits_paise=total_debits,
            total_credits_paise=total_credits,
            balance_verified=True,
            variance_paise=0,
            source_file=pdf_path.name,
        )


def import_bank_statement(
    conn: sqlite3.Connection,
    society_id: int,
    pdf_path: Path,
    fund_type_override: str | None = None,
) -> BankStatementResult:
    """Parse an ICICI Bank PDF and idempotently upsert account + transactions into SQLite."""
    parser = IciciBankParser()
    result = parser.parse(pdf_path)
    fund_type = (fund_type_override or result.account.fund_type).upper()

    conn.execute(
        """
        INSERT INTO bank_accounts (
            society_id, account_no, account_name, fund_type, bank_name,
            opening_balance_paise, closing_balance_paise,
            statement_start, statement_end, balance_verified
        )
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        ON CONFLICT(society_id, account_no) DO UPDATE SET
            account_name = excluded.account_name,
            fund_type = excluded.fund_type,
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
    account_id = conn.execute(
        "SELECT id FROM bank_accounts WHERE society_id = ? AND account_no = ?",
        (society_id, result.account.account_no),
    ).fetchone()[0]

    # Update society corpus/operating account number pointers
    if fund_type == "CORPUS":
        conn.execute(
            "UPDATE societies SET corpus_account_no = ? WHERE id = ?",
            (result.account.account_no, society_id),
        )
    else:
        conn.execute(
            "UPDATE societies SET operating_account_no = ? WHERE id = ?",
            (result.account.account_no, society_id),
        )

    for txn in result.transactions:
        ckey = content_hash(
            society_id,
            result.account.account_no,
            txn.txn_date,
            txn.txn_id,
            txn.debit_paise,
            txn.credit_paise,
            txn.running_balance_paise,
        )
        conn.execute(
            """
            INSERT INTO bank_transactions (
                account_id, content_key, sno, txn_date, txn_id, cheque_no,
                narration, debit_paise, credit_paise, running_balance_paise,
                source_file, source_page, month_key
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(account_id, content_key) DO UPDATE SET
                sno = excluded.sno,
                narration = excluded.narration,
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
    return result
