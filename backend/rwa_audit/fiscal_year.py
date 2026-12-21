"""Financial-year boundaries used to scope an RWA audit workspace."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, timedelta
import re

_FY_LABEL_RE = re.compile(r"^(?:FY\s*)?(\d{4})\s*[-/]\s*(\d{2}|\d{4})$", re.IGNORECASE)
_MONTH_KEY_RE = re.compile(r"^(\d{4})-(\d{2})$")


@dataclass(frozen=True)
class FiscalYear:
    start_year: int

    @classmethod
    def from_label(cls, label: str) -> FiscalYear:
        match = _FY_LABEL_RE.fullmatch((label or "").strip())
        if not match:
            raise ValueError(f"Invalid financial year {label!r}; expected a label such as 'FY 2026-27'.")

        start_year = int(match.group(1))
        end_part = match.group(2)
        end_year = int(end_part) if len(end_part) == 4 else (start_year // 100) * 100 + int(end_part)
        if end_year < start_year:
            end_year += 100
        if end_year != start_year + 1:
            raise ValueError(f"Invalid financial year range {label!r}; the end year must follow the start year.")
        return cls(start_year)

    @property
    def start_date(self) -> date:
        return date(self.start_year, 4, 1)

    @property
    def end_date_exclusive(self) -> date:
        return date(self.start_year + 1, 4, 1)

    @property
    def end_date(self) -> date:
        return self.end_date_exclusive - timedelta(days=1)

    @property
    def start_month_key(self) -> str:
        return f"{self.start_year}-04"

    @property
    def end_month_key(self) -> str:
        return f"{self.start_year + 1}-03"

    def contains_date(self, value: str | date) -> bool:
        if isinstance(value, str):
            try:
                value = date.fromisoformat(value)
            except ValueError:
                return False
        return self.start_date <= value < self.end_date_exclusive

    def contains_month(self, month_key: str) -> bool:
        match = _MONTH_KEY_RE.fullmatch(month_key or "")
        if not match or not 1 <= int(match.group(2)) <= 12:
            return False
        return self.start_month_key <= month_key <= self.end_month_key
