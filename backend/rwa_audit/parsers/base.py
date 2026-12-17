"""Abstract base classes and dataclasses for pluggable RWA parsers."""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from pathlib import Path
import sqlite3


@dataclass(frozen=True)
class ParsedAccountMeta:
    account_no: str
    account_name: str
    fund_type: str  # 'CORPUS' | 'OPERATING'
    bank_name: str = "ICICI Bank"
    statement_start: str = ""
    statement_end: str = ""


@dataclass(frozen=True)
class ParsedBankTxn:
    sno: int
    txn_id: str
    txn_date: str  # YYYY-MM-DD
    cheque_no: str
    narration: str
    debit_paise: int
    credit_paise: int
    running_balance_paise: int
    source_page: int

    @property
    def month_key(self) -> str:
        return self.txn_date[:7]


@dataclass
class BankStatementResult:
    account: ParsedAccountMeta
    transactions: list[ParsedBankTxn] = field(default_factory=list)
    opening_balance_paise: int = 0
    closing_balance_paise: int = 0
    total_debits_paise: int = 0
    total_credits_paise: int = 0
    balance_verified: bool = False
    variance_paise: int = 0
    source_file: str = ""


@dataclass(frozen=True)
class ImportSummary:
    rows_imported: int
    rows_updated: int
    non_expense_rows: int
    categories_loaded: int


class BankParser(ABC):
    @abstractmethod
    def can_parse(self, pdf_path: Path) -> bool: ...

    @abstractmethod
    def parse(self, pdf_path: Path) -> BankStatementResult: ...


class RegisterImporter(ABC):
    @abstractmethod
    def can_import(self, file_path: Path) -> bool: ...

    @abstractmethod
    def import_file(
        self, conn: sqlite3.Connection, society_id: int, file_path: Path
    ) -> ImportSummary: ...
