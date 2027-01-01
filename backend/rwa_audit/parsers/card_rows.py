"""Shared parsing helpers for transaction rows in card statements."""

import re

from rwa_audit.money import to_paise

CARD_DATE_PATTERN = r"(?:\d{1,2}[/\-.]\d{1,2}[/\-.]\d{2,4}|\d{1,2}[\s\-]+[A-Za-z]{3,9}[\s\-,]+\d{2,4})"
CARD_ROW_RE = re.compile(
    rf"^\s*({CARD_DATE_PATTERN})"
    r"\s+(.+?)\s+(?:₹|Rs\.?|INR)?\s*([0-9][0-9,]*\.\d{2})\s*(CR|DR|Cr|Dr)?\s*$",
)
_MONTHS = {m: i for i, m in enumerate(
    ["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"], 1)}
_SERIAL_RE = re.compile(r"^\d{8,}\s+")
_TRAILING_POINTS_RE = re.compile(r"(?:\s+-?\d{1,6})+$")


def parse_card_date(raw: str) -> str:
    raw = raw.strip()
    m = re.match(r"(\d{1,2})[/\-.](\d{1,2})[/\-.](\d{2,4})$", raw)
    if m:
        d, mo, y = (int(x) for x in m.groups())
    else:
        m = re.match(r"(\d{1,2})[\s\-]+([A-Za-z]{3,9})[\s\-,]+(\d{2,4})$", raw)
        if not m or m.group(2)[:3].lower() not in _MONTHS:
            raise ValueError(raw)
        d, mo, y = int(m.group(1)), _MONTHS[m.group(2)[:3].lower()], int(m.group(3))
    if y < 100:
        y += 2000
    return f"{y:04d}-{mo:02d}-{d:02d}"


def card_merchant(value: str) -> str:
    return _TRAILING_POINTS_RE.sub("", _SERIAL_RE.sub("", value.strip())).strip()


def parse_card_lines(text: str) -> list[dict]:
    """Return debit rows in the legacy card-item representation."""
    items: list[dict] = []
    for line in text.splitlines():
        m = CARD_ROW_RE.search(line.strip())
        if not m:
            continue
        d_raw, raw_merchant, amt_raw, crdr = m.groups()
        if (crdr or "").upper() == "CR":
            continue
        merchant = card_merchant(raw_merchant)
        try:
            txn_date = parse_card_date(d_raw)
            amount = to_paise(amt_raw)
        except ValueError:
            continue
        if not merchant or amount <= 0:
            continue
        items.append({"txn_date": txn_date, "merchant": merchant, "amount_paise": amount})
    return items
