"""Expense tracker importer for Expense_tracker_2026 (.xlsx/.csv) and Society_Expense_Register.xlsx."""

from __future__ import annotations

from collections import defaultdict
import csv
from datetime import date, datetime, timedelta
from pathlib import Path
import sqlite3
from typing import Any

import openpyxl

from rwa_audit.db import content_hash
from rwa_audit.money import to_paise
from rwa_audit.parsers.base import ImportSummary, RegisterImporter

_EXCEL_EPOCH = date(1899, 12, 30)
_DATE_FORMATS = (
    "%Y-%m-%d",
    "%d-%m-%Y",
    "%d/%m/%Y",
    "%d.%m.%Y",
    "%d.%m.%y",
    "%d-%b-%Y",
    "%d %b %Y",
    "%m/%d/%Y",
    "%Y/%m/%d",
)


def _normalize_date(val: Any) -> str | None:
    if val is None:
        return None
    if isinstance(val, datetime):
        return val.date().strftime("%Y-%m-%d")
    if isinstance(val, date):
        return val.strftime("%Y-%m-%d")
    if isinstance(val, (int, float)) and val > 20000:
        return (_EXCEL_EPOCH + timedelta(days=int(val))).strftime("%Y-%m-%d")
    raw = str(val).strip()
    if not raw:
        return None
    if raw.replace(".", "", 1).isdigit():
        num = float(raw)
        if num > 20000:
            return (_EXCEL_EPOCH + timedelta(days=int(num))).strftime("%Y-%m-%d")
    # Strip trailing time component if present (e.g. "2026-04-02 10:30:00" or ISO "2026-04-02T10:30:00")
    date_part = raw.split("T")[0].split()[0].strip() if (" " in raw and not any(m in raw.lower() for m in ("jan","feb","mar","apr","may","jun","jul","aug","sep","oct","nov","dec"))) else raw
    for fmt in _DATE_FORMATS:
        try:
            return datetime.strptime(date_part, fmt).strftime("%Y-%m-%d")
        except ValueError:
            continue
    return None


def _clean_str(val: Any) -> str:
    if val is None:
        return ""
    return str(val).strip()


def _header_map(headers: list[Any]) -> dict[str, int]:
    mapping: dict[str, int] = {}
    for idx, h in enumerate(headers):
        key = _clean_str(h).lower()
        if key:
            mapping[key] = idx
    return mapping


def _get_col(row: tuple[Any, ...], hmap: dict[str, int], *names: str) -> Any:
    for name in names:
        idx = hmap.get(name.lower())
        if idx is not None and idx < len(row):
            return row[idx]
    return None


class ExpenseTrackerImporter(RegisterImporter):
    """Imports Expense_tracker_2026 (.xlsx / .csv) and Society_Expense_Register.xlsx."""

    def can_import(self, file_path: Path) -> bool:
        return file_path.suffix.lower() in {".xlsx", ".csv"}

    def import_file(
        self, conn: sqlite3.Connection, society_id: int, file_path: Path
    ) -> ImportSummary:
        file_path = Path(file_path)
        if file_path.suffix.lower() == ".csv":
            return self._import_csv(conn, society_id, file_path)
        return self._import_xlsx(conn, society_id, file_path)

    def _upsert_rows(
        self,
        conn: sqlite3.Connection,
        society_id: int,
        records: list[dict[str, Any]],
        source_label: str,
    ) -> tuple[int, int]:
        inserted = 0
        updated = 0
        occ_counter: dict[str, int] = defaultdict(int)

        for rec in records:
            base_sig = content_hash(
                society_id,
                rec["txn_date"],
                rec["amount_paise"],
                rec["payment_method"],
                rec["vendor_name"],
                rec["description"],
                rec["is_non_expense_transfer"],
            )
            occ_counter[base_sig] += 1
            ckey = content_hash(base_sig, occ_counter[base_sig])

            existing = conn.execute(
                "SELECT id, source FROM expense_entries WHERE content_key = ?", (ckey,)
            ).fetchone()

            if existing:
                if existing["source"] == "APP_LOGGED":
                    continue
                conn.execute(
                    """
                    UPDATE expense_entries
                    SET source_row_no = ?, source_sheet = ?, category = ?,
                        subcategory = ?, receipt_no = ?, approved_by = ?
                    WHERE content_key = ? AND source != 'APP_LOGGED'
                    """,
                    (
                        rec["source_row_no"],
                        rec["source_sheet"],
                        rec["category"],
                        rec["subcategory"],
                        rec["receipt_no"],
                        rec["approved_by"],
                        ckey,
                    ),
                )
                updated += 1
            else:
                conn.execute(
                    """
                    INSERT INTO expense_entries (
                        society_id, content_key, source, source_sheet, source_row_no,
                        txn_date, month_key, quarter, category, subcategory,
                        description, amount_paise, payment_method, vendor_name,
                        receipt_no, approved_by, is_non_expense_transfer
                    )
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        society_id,
                        ckey,
                        source_label,
                        rec["source_sheet"],
                        rec["source_row_no"],
                        rec["txn_date"],
                        rec["txn_date"][:7],
                        rec["quarter"],
                        rec["category"],
                        rec["subcategory"],
                        rec["description"],
                        rec["amount_paise"],
                        rec["payment_method"],
                        rec["vendor_name"],
                        rec["receipt_no"],
                        rec["approved_by"],
                        rec["is_non_expense_transfer"],
                    ),
                )
                inserted += 1
        conn.commit()
        return inserted, updated

    def _import_csv(
        self, conn: sqlite3.Connection, society_id: int, file_path: Path
    ) -> ImportSummary:
        records: list[dict[str, Any]] = []
        with file_path.open("r", encoding="utf-8-sig", newline="") as f:
            reader = csv.DictReader(f)
            for row_idx, raw in enumerate(reader, start=2):
                norm = {k.strip().lower(): v for k, v in raw.items() if k}
                txn_date = _normalize_date(norm.get("date"))
                amt_raw = norm.get("amount") if norm.get("amount") not in (None, "") else norm.get("amount (₹)")
                try:
                    amt = to_paise(amt_raw)
                except ValueError:
                    continue
                if not txn_date or amt == 0:
                    continue
                records.append(
                    {
                        "source_sheet": file_path.name,
                        "source_row_no": row_idx,
                        "txn_date": txn_date,
                        "quarter": _clean_str(norm.get("quarter")),
                        "category": _clean_str(norm.get("category")),
                        "subcategory": _clean_str(norm.get("subcategory")),
                        "description": _clean_str(norm.get("description")),
                        "amount_paise": amt,
                        "payment_method": _clean_str(norm.get("payment method")),
                        "vendor_name": _clean_str(norm.get("vendor name")),
                        "receipt_no": _clean_str(norm.get("receipt number")),
                        "approved_by": _clean_str(norm.get("approved by")),
                        "is_non_expense_transfer": 0,
                    }
                )
        ins, upd = self._upsert_rows(conn, society_id, records, "IMPORTED_CSV")
        return ImportSummary(rows_imported=ins, rows_updated=upd, non_expense_rows=0, categories_loaded=0)

    def _import_xlsx(
        self, conn: sqlite3.Connection, society_id: int, file_path: Path
    ) -> ImportSummary:
        wb = openpyxl.load_workbook(file_path, data_only=True, read_only=True)
        try:
            sheet_names = wb.sheetnames
            main_sheet = next(
                (s for s in ("Expense Entry 2026", "2026", "Expense Entry 2025") if s in sheet_names),
                sheet_names[0],
            )
            expense_records: list[dict[str, Any]] = []
            ws = wb[main_sheet]
            hmap: dict[str, int] = {}
            for row_idx, row in enumerate(ws.iter_rows(values_only=True), start=1):
                if not hmap:
                    candidate = _header_map(list(row))
                    if "date" in candidate and ("amount" in candidate or "amount (₹)" in candidate):
                        hmap = candidate
                    continue
                txn_date = _normalize_date(_get_col(row, hmap, "date"))
                try:
                    amt = to_paise(_get_col(row, hmap, "amount", "amount (₹)"))
                except ValueError:
                    continue
                if not txn_date or amt == 0:
                    continue
                expense_records.append(
                    {
                        "source_sheet": main_sheet,
                        "source_row_no": row_idx,
                        "txn_date": txn_date,
                        "quarter": _clean_str(_get_col(row, hmap, "quarter")),
                        "category": _clean_str(_get_col(row, hmap, "category")),
                        "subcategory": _clean_str(_get_col(row, hmap, "subcategory")),
                        "description": _clean_str(_get_col(row, hmap, "description")),
                        "amount_paise": amt,
                        "payment_method": _clean_str(_get_col(row, hmap, "payment method")),
                        "vendor_name": _clean_str(_get_col(row, hmap, "vendor name")),
                        "receipt_no": _clean_str(_get_col(row, hmap, "receipt number")),
                        "approved_by": _clean_str(_get_col(row, hmap, "approved by")),
                        "is_non_expense_transfer": 0,
                    }
                )

            ins, upd = self._upsert_rows(conn, society_id, expense_records, "IMPORTED_XLSX")

            non_exp_count = 0
            if "Non-Expense Transfers" in sheet_names:
                ws_nt = wb["Non-Expense Transfers"]
                nt_hmap: dict[str, int] = {}
                nt_records: list[dict[str, Any]] = []
                for row_idx, row in enumerate(ws_nt.iter_rows(values_only=True), start=1):
                    if not nt_hmap:
                        candidate = _header_map(list(row))
                        if "date" in candidate and ("amount (₹)" in candidate or "amount" in candidate):
                            nt_hmap = candidate
                        continue
                    txn_date = _normalize_date(_get_col(row, nt_hmap, "date"))
                    amt = to_paise(_get_col(row, nt_hmap, "amount (₹)", "amount"))
                    if not txn_date or amt == 0:
                        continue
                    nt_records.append(
                        {
                            "source_sheet": "Non-Expense Transfers",
                            "source_row_no": row_idx,
                            "txn_date": txn_date,
                            "quarter": "",
                            "category": _clean_str(_get_col(row, nt_hmap, "type", "original category")),
                            "subcategory": "",
                            "description": _clean_str(_get_col(row, nt_hmap, "original description", "type")),
                            "amount_paise": amt,
                            "payment_method": _clean_str(_get_col(row, nt_hmap, "payment method")),
                            "vendor_name": _clean_str(_get_col(row, nt_hmap, "vendor / bank", "vendor name")),
                            "receipt_no": "",
                            "approved_by": "",
                            "is_non_expense_transfer": 1,
                        }
                    )
                nt_ins, nt_upd = self._upsert_rows(conn, society_id, nt_records, "IMPORTED_XLSX")
                non_exp_count = nt_ins + nt_upd

            cats_loaded = 0
            for cat_sheet in ("Categories Reference", "Category Map"):
                if cat_sheet in sheet_names:
                    ws_c = wb[cat_sheet]
                    cats_loaded = sum(1 for r in ws_c.iter_rows(values_only=True) if any(r))
                    break

            return ImportSummary(
                rows_imported=ins,
                rows_updated=upd,
                non_expense_rows=non_exp_count,
                categories_loaded=cats_loaded,
            )
        finally:
            wb.close()


def import_expense_tracker(
    conn: sqlite3.Connection, society_id: int, file_path: Path
) -> ImportSummary:
    return ExpenseTrackerImporter().import_file(conn, society_id, file_path)
