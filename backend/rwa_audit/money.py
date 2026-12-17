"""Exact integer-paise / Decimal currency helpers for Indian Rupees."""

from __future__ import annotations

from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
import re

_CLEAN_RE = re.compile(r"[₹,\s]")


def to_paise(value: str | int | float | Decimal | None) -> int:
    """Convert any INR value to exact integer paise (1 INR = 100 paise)."""
    if value is None:
        return 0
    if isinstance(value, bool):
        raise ValueError(f"Boolean is not a valid monetary amount: {value!r}")
    if isinstance(value, int):
        return value * 100
    if isinstance(value, Decimal):
        dec = value
    elif isinstance(value, float):
        dec = Decimal(str(value))
    else:
        cleaned = _CLEAN_RE.sub("", str(value).strip())
        if not cleaned or cleaned in {"-", "--", "NA", "N/A"}:
            return 0
        try:
            dec = Decimal(cleaned)
        except InvalidOperation as exc:
            raise ValueError(f"Invalid monetary amount: {value!r}") from exc
    quantized = (dec * Decimal("100")).quantize(Decimal("1"), rounding=ROUND_HALF_UP)
    return int(quantized)


def from_paise(paise: int) -> Decimal:
    """Convert integer paise to exact Decimal rupees with 2 decimal places."""
    return (Decimal(int(paise)) / Decimal("100")).quantize(Decimal("0.01"))


def format_inr(paise: int) -> str:
    """Format integer paise using Indian numbering (e.g. ₹1,09,217.00)."""
    sign = "-" if paise < 0 else ""
    abs_paise = abs(int(paise))
    rupees, rem = divmod(abs_paise, 100)
    s = str(rupees)
    if len(s) <= 3:
        grouped = s
    else:
        last3 = s[-3:]
        rest = s[:-3]
        parts = []
        while len(rest) > 2:
            parts.append(rest[-2:])
            rest = rest[:-2]
        if rest:
            parts.append(rest)
        grouped = ",".join(reversed(parts)) + "," + last3
    return f"{sign}₹{grouped}.{rem:02d}"
