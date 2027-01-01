"""Conservative parsing of explicitly labelled credit-card statements."""

from __future__ import annotations

from datetime import datetime
import re
from typing import Literal, TypedDict

from rwa_audit.db import content_hash
from rwa_audit.money import to_paise
from rwa_audit.parsers.card_rows import CARD_DATE_PATTERN, CARD_ROW_RE, card_merchant, parse_card_date


class CardLine(TypedDict):
    source_key: str
    page: int
    line: int
    txn_date: str
    merchant: str
    amount_paise: int
    kind: Literal["purchase", "fee", "payment", "refund", "credit_unknown"]
    reference: str | None


class ParsedCardStatement(TypedDict):
    period_start: str | None
    period_end: str | None
    opening_paise: int | None
    purchases_paise: int | None
    payments_credits_paise: int | None
    total_due_paise: int | None
    card_ref: str | None
    lines: list[CardLine]
    issues: list[str]
    complete: bool


_DATE = r"\d{1,2}[/.-]\d{1,2}[/.-]\d{4}"
_PERIOD = re.compile(rf"^\s*statement\s+period\s*:\s*({_DATE})\s+to\s+({_DATE})\s*$", re.I)
_SUMMARY = re.compile(
    r"^\s*(opening balance|purchases and fees|payments and credits|total amount due)"
    r"\s*:\s*([0-9][0-9,]*\.\d{2})\s*$",
    re.I,
)
_TABLE_HEADER = re.compile(r"\bdate\b.*\b(?:transaction|details)\b.*\bamount\b", re.I)
_ROW_DATE = re.compile(rf"(?<!\w){CARD_DATE_PATTERN}(?!\w)", re.I)
_FIELDS = {
    "opening balance": "opening_paise",
    "purchases and fees": "purchases_paise",
    "payments and credits": "payments_credits_paise",
    "total amount due": "total_due_paise",
}


def _date(value: str) -> str:
    return datetime.strptime(re.sub(r"[.-]", "/", value), "%d/%m/%Y").date().isoformat()


def parse_card_statement(pages: list[str], file_hash: str) -> ParsedCardStatement:
    result: ParsedCardStatement = {
        "period_start": None,
        "period_end": None,
        "opening_paise": None,
        "purchases_paise": None,
        "payments_credits_paise": None,
        "total_due_paise": None,
        "card_ref": None,
        "lines": [],
        "issues": [],
        "complete": False,
    }
    summaries: dict[str, int] = {}
    period_seen = False
    for page_number, page in enumerate(pages, 1):
        in_table = False
        for line_number, text in enumerate(page.splitlines(), 1):
            if _TABLE_HEADER.search(text):
                in_table = True
                continue
            period = _PERIOD.fullmatch(text)
            summary = _SUMMARY.fullmatch(text)
            row = CARD_ROW_RE.fullmatch(text)
            if row is None and in_table:
                date_matches = list(_ROW_DATE.finditer(text))
                if len(date_matches) == 1 and not re.search(r"\d", text[:date_matches[0].start()]):
                    row = CARD_ROW_RE.fullmatch(text[date_matches[0].start():])
            if period:
                if period_seen:
                    result["issues"].append("Multiple statement periods")
                    continue
                period_seen = True
                try:
                    result["period_start"], result["period_end"] = map(_date, period.groups())
                except ValueError:
                    result["issues"].append("Invalid statement period")
            elif summary:
                name = _FIELDS[summary.group(1).lower()]
                if name in summaries:
                    result["issues"].append(f"Repeated summary: {name}")
                else:
                    summaries[name] = to_paise(summary.group(2))
            elif row:
                try:
                    txn_date = parse_card_date(row.group(1))
                    datetime.fromisoformat(txn_date)
                except ValueError:
                    result["issues"].append(f"Invalid transaction date on page {page_number}")
                    continue
                merchant = card_merchant(row.group(2))
                amount = to_paise(row.group(3))
                if not merchant or amount <= 0:
                    result["issues"].append(f"Invalid transaction amount on page {page_number}")
                    continue
                if (row.group(4) or "").upper() == "CR":
                    upper = merchant.upper()
                    has_payment = bool(re.search(r"\bPAYMENT\b", upper))
                    has_refund = bool(re.search(r"\bREFUND\b", upper))
                    kind = (
                        "payment" if has_payment and not has_refund
                        else "refund" if has_refund and not has_payment
                        else "credit_unknown"
                    )
                else:
                    kind = "fee" if re.search(r"\bFEE\b", merchant, re.I) else "purchase"
                result["lines"].append({
                    "source_key": content_hash(file_hash, page_number, line_number),
                    "page": page_number,
                    "line": line_number,
                    "txn_date": txn_date,
                    "merchant": merchant,
                    "amount_paise": amount,
                    "kind": kind,
                    "reference": None,
                })
            elif re.search(rf"\b{CARD_DATE_PATTERN}\b.*\b\d[\d,]*\.\d{{2}}\s*(?:DR|CR)?\s*$", text, re.I):
                result["issues"].append(f"Unrecognized transaction on page {page_number}")

    result["opening_paise"] = summaries.get("opening_paise")
    result["purchases_paise"] = summaries.get("purchases_paise")
    result["payments_credits_paise"] = summaries.get("payments_credits_paise")
    result["total_due_paise"] = summaries.get("total_due_paise")
    if not result["period_start"] or not result["period_end"] or result["period_start"] > result["period_end"]:
        result["issues"].append("Missing or invalid statement period")
    if len(summaries) != len(_FIELDS):
        result["issues"].append("Incomplete statement summary")
    if any(line["kind"] == "credit_unknown" for line in result["lines"]):
        result["issues"].append("Unclassified credit")
    if len(summaries) == len(_FIELDS):
        opening = summaries["opening_paise"]
        purchases = summaries["purchases_paise"]
        credits = summaries["payments_credits_paise"]
        total = summaries["total_due_paise"]
        debits_in_lines = sum(line["amount_paise"] for line in result["lines"] if line["kind"] in ("purchase", "fee"))
        credits_in_lines = sum(line["amount_paise"] for line in result["lines"] if line["kind"] in ("payment", "refund", "credit_unknown"))
        if opening + purchases - credits != total or debits_in_lines != purchases or credits_in_lines != credits:
            result["issues"].append("Statement totals do not reconcile")
    result["complete"] = not result["issues"]
    return result
