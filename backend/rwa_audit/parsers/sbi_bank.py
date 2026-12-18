"""State Bank of India (SBI) PDF statement parser with 0-paise running-balance proof."""

from __future__ import annotations

from datetime import datetime
from pathlib import Path
import re

import pdfplumber

from rwa_audit.money import to_paise
from rwa_audit.parsers.balance_check import verify_running_balances
from rwa_audit.parsers.base import (
    BankParser,
    BankStatementResult,
    ParsedAccountMeta,
    ParsedBankTxn,
)

_ACCT_NO_RE = re.compile(r"Account\s*(?:No|Number)\s*[:\-]?\s*(\d{8,20})", re.IGNORECASE)
_ACCT_NAME_RE = re.compile(r"Account\s*Name\s*[:\-]?\s*([^\n]+)", re.IGNORECASE)
_PERIOD_RE = re.compile(
    r"Account\s+Statement\s+from\s+(.+?)\s+to\s+(.+?)(?:\n|$)", re.IGNORECASE
)


def _parse_sbi_date(raw: str) -> str | None:
    cleaned = re.sub(r"\s+", " ", (raw or "").strip())
    for fmt in ("%d %b %Y", "%d-%b-%Y", "%d/%m/%Y", "%d/%m/%y", "%d-%m-%Y"):
        try:
            return datetime.strptime(cleaned, fmt).strftime("%Y-%m-%d")
        except ValueError:
            continue
    return None


def _clean_text(raw: str) -> str:
    return re.sub(r"\s+", " ", (raw or "").replace("\n", " ")).strip()


class SbiBankParser(BankParser):
    """Parser for State Bank of India (SBI) NetBanking PDF statements."""

    def can_parse(self, pdf_path: Path) -> bool:
        if pdf_path.suffix.lower() != ".pdf":
            return False
        try:
            with pdfplumber.open(pdf_path) as pdf:
                if not pdf.pages:
                    return False
                first_text = (pdf.pages[0].extract_text() or "").lower()
                return ("state bank of india" in first_text or "sbin0" in first_text) and (
                    "account number" in first_text or "account no" in first_text
                )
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
                account_name = _clean_text(m_name.group(1))
            m_per = _PERIOD_RE.search(p1_text)
            if m_per:
                statement_start = m_per.group(1).strip()
                statement_end = m_per.group(2).strip()

            sno = 0
            for page_idx, page in enumerate(pdf.pages, start=1):
                for table in page.extract_tables() or []:
                    for row in table:
                        if not row or len(row) < 7:
                            continue
                        dt = _parse_sbi_date(row[0] or "")
                        if not dt:
                            continue
                        sno += 1
                        narration = _clean_text(row[2] or "")
                        ref_no = _clean_text(row[3] or "")
                        debit_paise = to_paise(row[4])
                        credit_paise = to_paise(row[5])
                        bal_paise = to_paise(row[6])
                        txns.append(
                            ParsedBankTxn(
                                sno=sno,
                                txn_id=ref_no or f"SBI-{sno}",
                                txn_date=dt,
                                cheque_no=ref_no,
                                narration=narration,
                                debit_paise=debit_paise,
                                credit_paise=credit_paise,
                                running_balance_paise=bal_paise,
                                source_page=page_idx,
                            )
                        )

        opening, closing, total_debits, total_credits, ordered = verify_running_balances(
            txns, pdf_path.name
        )
        if not account_no:
            account_no = re.sub(r"[^A-Za-z0-9]", "", pdf_path.stem)[:20] or "SBI-ACCOUNT"
        if not account_name:
            account_name = f"SBI ({account_no})"
        fund_type = (
            "CORPUS"
            if ("CORPUS" in account_name.upper() or "CORPUS" in pdf_path.name.upper())
            else "OPERATING"
        )
        meta = ParsedAccountMeta(
            account_no=account_no,
            account_name=account_name,
            fund_type=fund_type,
            bank_name="SBI",
            statement_start=statement_start,
            statement_end=statement_end,
        )
        return BankStatementResult(
            account=meta,
            transactions=ordered,
            opening_balance_paise=opening,
            closing_balance_paise=closing,
            total_debits_paise=total_debits,
            total_credits_paise=total_credits,
            balance_verified=True,
            variance_paise=0,
            source_file=pdf_path.name,
        )
