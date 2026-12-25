"""Spreadsheet helpers for the real-data desktop suite. Only ever pointed at temp copies.

approve <register.xlsx> <YYYY-MM> <min_rupees> <approver>
    Act as the treasurer: fill a blank 'Approved By' for that month's rows at or above the
    limit. Prints the number of rows changed.
dump <workbook.xlsx>
    Print every sheet's cell values as JSON.
"""

from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal
import json
import sys

import openpyxl


def _header_map(sheet) -> dict[str, int]:
    return {
        str(cell.value).strip().lower(): cell.column
        for cell in sheet[1]
        if cell.value is not None
    }


def approve(path: str, month_key: str, min_rupees: str, approver: str) -> int:
    workbook = openpyxl.load_workbook(path)
    changed = 0
    for sheet in workbook.worksheets:
        cols = _header_map(sheet)
        if not {"date", "amount", "approved by"} <= cols.keys():
            continue
        for row in range(2, sheet.max_row + 1):
            when = sheet.cell(row, cols["date"]).value
            if isinstance(when, datetime):
                when = when.date()
            if not isinstance(when, date) or when.strftime("%Y-%m") != month_key:
                continue
            amount = sheet.cell(row, cols["amount"]).value
            try:
                rupees = Decimal(str(amount).replace(",", "").strip())
            except Exception:
                continue
            approved = sheet.cell(row, cols["approved by"])
            if rupees >= Decimal(min_rupees) and not str(approved.value or "").strip():
                approved.value = approver
                changed += 1
    workbook.save(path)
    return changed


def dump(path: str) -> dict:
    workbook = openpyxl.load_workbook(path, data_only=True)
    return {
        sheet.title: [list(row) for row in sheet.iter_rows(values_only=True)]
        for sheet in workbook.worksheets
    }


def _as_date(value) -> date | None:
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    text = str(value or "").strip()
    for fmt in ("%d.%m.%Y", "%d/%m/%Y", "%d-%m-%Y", "%Y-%m-%d"):
        try:
            return datetime.strptime(text, fmt).date()
        except ValueError:
            continue
    return None


def register_summary(path: str, fy_start_year: str) -> dict:
    """Independent oracle: what the register says for the FY, without using the app's parser."""
    start, end = date(int(fy_start_year), 4, 1), date(int(fy_start_year) + 1, 4, 1)
    workbook = openpyxl.load_workbook(path, data_only=True)
    months: dict[str, dict] = {}
    vendors: set[str] = set()
    total_rows = 0
    for sheet in workbook.worksheets:
        cols = _header_map(sheet)
        if not {"date", "amount"} <= cols.keys():
            continue
        for row in range(2, sheet.max_row + 1):
            when = _as_date(sheet.cell(row, cols["date"]).value)
            amount = sheet.cell(row, cols["amount"]).value
            if when is None or amount in (None, ""):
                continue
            total_rows += 1
            if not start <= when < end:
                continue
            paise = int((Decimal(str(amount).replace(",", "").strip()) * 100).to_integral_value())
            month = months.setdefault(when.strftime("%Y-%m"), {"count": 0, "paise": 0})
            month["count"] += 1
            month["paise"] += paise
            vendor = str(sheet.cell(row, cols["vendor name"]).value or "").strip() if "vendor name" in cols else ""
            if vendor:
                vendors.add(vendor)
    return {
        "rows": total_rows,
        "fyRows": sum(m["count"] for m in months.values()),
        "fyPaise": sum(m["paise"] for m in months.values()),
        "months": months,
        "vendors": sorted(vendors),
    }


if __name__ == "__main__":
    command, *args = sys.argv[1:]
    if command == "approve":
        print(approve(*args))
    elif command == "dump":
        print(json.dumps(dump(*args), default=str))
    elif command == "register-summary":
        print(json.dumps(register_summary(*args)))
    else:
        sys.exit(f"Unknown command {command!r}")
