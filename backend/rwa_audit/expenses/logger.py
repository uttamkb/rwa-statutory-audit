"""Expense logger service: SQLite persistence, receipt filing, and Expense_tracker_2026 Excel export."""

from __future__ import annotations

from datetime import datetime
import hashlib
from pathlib import Path
import re
import sqlite3
from typing import Any

import openpyxl
from openpyxl.styles import Alignment, Font, PatternFill

from rwa_audit.db import content_hash
from rwa_audit.exporters.safe_cells import store_formulas_as_text
from rwa_audit.fiscal_year import FiscalYear
from rwa_audit.money import from_paise, to_paise

DEFAULT_RWA_CATEGORIES: dict[str, list[str]] = {
    "Utilities": [
        "Electricity - Common Areas",
        "Water Tankers",
        "Generator Fuel (Diesel)",
        "STP Operations",
        "Water Tank Cleaning",
        "Internet / Intercom",
    ],
    "Maintenance & Repairs": [
        "Civil Works",
        "Plumbing",
        "Electrical Repairs",
        "Lift Maintenance / AMC",
        "Parking Area Maintenance",
        "Painting & Waterproofing",
    ],
    "Security": [
        "Security Agency AMC",
        "CCTV & Access Control",
        "Gate Barriers",
    ],
    "Housekeeping": [
        "Housekeeping Staff",
        "Garbage Collection",
        "Cleaning Supplies",
        "Gardening / Landscaping",
        "Pest Control",
    ],
    "Equipment Replacement": [
        "Equipment Replacement",
        "WTP / STP Pumps",
        "DG Set Overhaul",
        "Lift Parts",
    ],
    "Community & Events": [
        "Festivals & Celebrations",
        "GBM / Meeting Expenses",
        "Clubhouse & Gym",
    ],
    "Admin & Legal": [
        "Statutory Audit / CA Fees",
        "Bank Charges",
        "Stationery & Printing",
        "Legal & Compliance (CFO/License)",
        "Software / MyGate / NoBrokerHood",
    ],
    "Petty Cash": [
        "Petty Cash Imprest",
        "Miscellaneous Cash Expense",
    ],
}

_MONTH_NAMES = [
    "January", "February", "March", "April", "May", "June",
    "July", "August", "September", "October", "November", "December",
]
_SAFE_NAME_RE = re.compile(r"[^A-Za-z0-9._-]+")
_HEADER_FILL = PatternFill(start_color="1F4E78", end_color="1F4E78", fill_type="solid")
_HEADER_FONT = Font(color="FFFFFF", bold=True, size=10)


def _month_name_and_quarter(iso_date: str) -> tuple[str, str]:
    dt = datetime.strptime(iso_date, "%Y-%m-%d")
    m_name = _MONTH_NAMES[dt.month - 1]
    q = f"Q{((dt.month - 1) // 3) + 1}"
    return m_name, q


def _next_occurrence_key(conn: sqlite3.Connection, base_sig: str) -> str:
    idx = 1
    while True:
        ckey = content_hash(base_sig, idx)
        exists = conn.execute(
            "SELECT 1 FROM expense_entries WHERE content_key = ?", (ckey,)
        ).fetchone()
        if not exists:
            return ckey
        idx += 1


_ALLOWED_RECEIPT_EXTS = {".jpg", ".jpeg", ".png", ".webp", ".pdf"}


def _save_receipt_file(
    ws_dir: Path, month_name: str, filename: str, data: bytes
) -> tuple[Path, str]:
    fhash = hashlib.sha256(data).hexdigest()
    raw_name = Path(filename or "receipt.jpg").name
    ext = Path(raw_name).suffix.lower()
    if ext not in _ALLOWED_RECEIPT_EXTS:
        raise ValueError(
            f"Unsupported receipt file type '{ext or '(none)'}'. Upload a JPG, PNG, WebP, or PDF receipt."
        )
    clean_stem = _SAFE_NAME_RE.sub("_", Path(raw_name).stem).strip("._") or "receipt"
    clean_name = f"{clean_stem}{ext}"
    dest_dir = ws_dir / "All Bills" / month_name
    dest_dir.mkdir(parents=True, exist_ok=True)
    candidate = dest_dir / clean_name
    counter = 1
    while candidate.exists():
        # If identical bytes already exist on disk, reuse that path
        if hashlib.sha256(candidate.read_bytes()).hexdigest() == fhash:
            return candidate, fhash
        candidate = dest_dir / f"{clean_stem}_{counter}{ext}"
        counter += 1
    candidate.write_bytes(data)
    return candidate, fhash


def _fy_sheet_title(financial_year: str) -> str:
    label = (financial_year or "").strip()
    try:
        fy = FiscalYear.from_label(label)
        canonical = f"FY {fy.start_year}-{(fy.start_year + 1) % 100:02d}"
    except ValueError:
        canonical = re.sub(r"[\[\]:*?/\\]", "-", label) or "FY"
    return f"Expense Entry {canonical}"[:31]


_PLAIN_AMOUNT_RE = re.compile(r"-?(\d+(\.\d*)?|\.\d+)")
_MAX_ENTRY_PAISE = 100_00_00_000 * 100  # ₹100 crore


def _entered_paise(value: Any) -> int:
    """Paise for an amount a person typed: plain digits only, within a plausible size."""
    if isinstance(value, str):
        cleaned = re.sub(r"[₹,\s]", "", value)
        if cleaned and (len(cleaned) > 20 or not _PLAIN_AMOUNT_RE.fullmatch(cleaned)):
            raise ValueError("Enter a valid amount as a plain number, for example 1500.50.")
    paise = to_paise(value)
    if paise > _MAX_ENTRY_PAISE:
        raise ValueError("Enter a valid amount: it cannot exceed ₹100 crore.")
    return paise


def log_expense(
    conn: sqlite3.Connection,
    society_id: int,
    payload: dict[str, Any],
    receipt_bytes: bytes | None = None,
    receipt_filename: str | None = None,
    commit: bool = True,
) -> dict[str, Any]:
    """Log a daily expense into SQLite, optionally filing its receipt into All Bills/<Month>/."""
    soc = conn.execute("SELECT * FROM societies WHERE id = ?", (society_id,)).fetchone()
    if not soc:
        raise ValueError(f"Society id={society_id} not found")

    txn_date = str(payload.get("txn_date", "")).strip()
    if not re.match(r"^\d{4}-\d{2}-\d{2}$", txn_date):
        raise ValueError("txn_date must be YYYY-MM-DD")
    fiscal_year = FiscalYear.from_label(soc["financial_year"])
    if not fiscal_year.contains_date(txn_date):
        raise ValueError(f"Expense date {txn_date} is outside {soc['financial_year']}.")

    amount_paise = _entered_paise(payload.get("amount_inr"))
    if amount_paise <= 0:
        raise ValueError("amount_inr must be greater than 0")

    agreed_total_paise = None
    if payload.get("is_advance"):
        agreed_raw = payload.get("agreed_total_inr")
        if agreed_raw in (None, ""):
            raise ValueError("An advance requires an agreed total.")
        agreed_total_paise = _entered_paise(agreed_raw)
        if agreed_total_paise < amount_paise:
            raise ValueError("Agreed total cannot be less than the advance.")

    month_key = txn_date[:7]
    month_name, quarter = _month_name_and_quarter(txn_date)
    category = str(payload.get("category", "")).strip() or "Maintenance & Repairs"
    subcategory = str(payload.get("subcategory", "")).strip()
    description = str(payload.get("description", "")).strip()
    payment_method = str(payload.get("payment_method", "")).strip() or "NEFT"
    vendor_name = str(payload.get("vendor_name", "")).strip()
    receipt_no = str(payload.get("receipt_no", "")).strip()
    approved_by = str(payload.get("approved_by", "")).strip()
    is_nt = 1 if payload.get("is_non_expense_transfer") else 0

    base_sig = content_hash(
        society_id, txn_date, amount_paise, payment_method, vendor_name, description, is_nt
    )
    ckey = _next_occurrence_key(conn, base_sig)

    next_row = conn.execute(
        "SELECT COALESCE(MAX(source_row_no), 1) + 1 FROM expense_entries WHERE society_id = ?",
        (society_id,),
    ).fetchone()[0]

    sheet_title = _fy_sheet_title(soc["financial_year"])
    exp_id = conn.execute(
        """
        INSERT INTO expense_entries (
            society_id, content_key, source, source_sheet, source_row_no,
            txn_date, month_key, quarter, category, subcategory,
            description, amount_paise, payment_method, vendor_name,
            receipt_no, approved_by, is_non_expense_transfer
        ) VALUES (?, ?, 'APP_LOGGED', ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            society_id, ckey, sheet_title, next_row, txn_date, month_key, quarter,
            category, subcategory, description, amount_paise,
            payment_method, vendor_name, receipt_no, approved_by, is_nt,
        ),
    ).lastrowid

    if agreed_total_paise is not None:
        conn.execute(
            "INSERT INTO expense_advances (expense_entry_id, agreed_total_paise) VALUES (?, ?)",
            (exp_id, agreed_total_paise),
        )

    voucher_dict = None
    if receipt_bytes:
        ws_dir = Path(soc["workspace_dir"])
        saved_path, fhash = _save_receipt_file(
            ws_dir, f"{month_name} {txn_date[:4]}", receipt_filename or "receipt.jpg", receipt_bytes
        )
        existing_v = conn.execute(
            "SELECT * FROM vouchers WHERE society_id = ? AND file_hash = ?",
            (society_id, fhash),
        ).fetchone()
        if existing_v:
            v_id = existing_v["id"]
        else:
            seq = conn.execute(
                "SELECT COUNT(*) + 1 FROM vouchers WHERE society_id = ? AND month_key = ?",
                (society_id, month_key),
            ).fetchone()[0]
            vcode = f"VCH-{month_key}-{int(seq):03d}"
            v_id = conn.execute(
                """
                INSERT INTO vouchers (
                    society_id, voucher_code, month_key, file_path, file_name,
                    file_hash, file_type, ocr_confidence
                ) VALUES (?, ?, ?, ?, ?, ?, ?, 'APP_UPLOADED')
                """,
                (
                    society_id, vcode, month_key, str(saved_path),
                    saved_path.name, fhash, saved_path.suffix.lstrip(".").lower(),
                ),
            ).lastrowid
            if not receipt_no:
                conn.execute(
                    "UPDATE expense_entries SET receipt_no = ? WHERE id = ?",
                    (vcode, exp_id),
                )

        # Pre-link voucher via persistent override + reconciliation_matches
        conn.execute(
            """
            INSERT OR REPLACE INTO monthly_overrides (
                society_id, month_key, target_type, target_content_key,
                resolution_type, linked_content_key, note, resolved_by
            ) VALUES (?, ?, 'EXPENSE_VOUCHER', ?, 'VOUCHED', ?, 'Attached at expense entry', 'Manager')
            """,
            (society_id, month_key, ckey, fhash),
        )
        conn.execute(
            """
            INSERT INTO reconciliation_matches (
                society_id, month_key, expense_entry_id, voucher_id,
                match_tier, status, notes
            ) VALUES (?, ?, ?, ?, 'MANUAL_OVERRIDE', 'VOUCHED', 'Attached at expense entry')
            """,
            (society_id, month_key, exp_id, v_id),
        )
        voucher_dict = dict(
            conn.execute("SELECT * FROM vouchers WHERE id = ?", (v_id,)).fetchone()
        )

    if commit:
        conn.commit()
    exp_dict = dict(
        conn.execute("SELECT * FROM expense_entries WHERE id = ?", (exp_id,)).fetchone()
    )
    return {"expense": exp_dict, "voucher": voucher_dict}


def update_logged_expense(
    conn: sqlite3.Connection,
    society_id: int,
    expense_id: int,
    payload: dict[str, Any],
    commit: bool = True,
) -> dict[str, Any]:
    existing = conn.execute(
        "SELECT * FROM expense_entries WHERE id = ? AND society_id = ?",
        (expense_id, society_id),
    ).fetchone()
    if not existing:
        raise LookupError(f"Expense entry id={expense_id} not found")
    if existing["source"] != "APP_LOGGED":
        raise ValueError("Only expenses logged in the app can be edited here.")

    txn_date = str(payload.get("txn_date", existing["txn_date"])).strip()
    if not re.match(r"^\d{4}-\d{2}-\d{2}$", txn_date):
        raise ValueError("txn_date must be YYYY-MM-DD")
    society = conn.execute(
        "SELECT financial_year FROM societies WHERE id = ?",
        (society_id,),
    ).fetchone()
    if not society:
        raise ValueError(f"Society id={society_id} not found")
    fiscal_year = FiscalYear.from_label(society["financial_year"])
    if not fiscal_year.contains_date(txn_date):
        raise ValueError(f"Expense date {txn_date} is outside {society['financial_year']}.")
    month_key = txn_date[:7]
    _, quarter = _month_name_and_quarter(txn_date)

    allowed = {
        "category": str(payload.get("category", existing["category"])).strip(),
        "subcategory": str(payload.get("subcategory", existing["subcategory"])).strip(),
        "description": str(payload.get("description", existing["description"])).strip(),
        "payment_method": str(payload.get("payment_method", existing["payment_method"])).strip(),
        "vendor_name": str(payload.get("vendor_name", existing["vendor_name"])).strip(),
        "receipt_no": str(payload.get("receipt_no", existing["receipt_no"])).strip(),
        "approved_by": str(payload.get("approved_by", existing["approved_by"])).strip(),
    }
    amount_paise = (
        _entered_paise(payload["amount_inr"])
        if "amount_inr" in payload and payload["amount_inr"] not in (None, "")
        else existing["amount_paise"]
    )
    if amount_paise <= 0:
        raise ValueError("amount_inr must be greater than 0")

    advance = conn.execute(
        "SELECT agreed_total_paise FROM expense_advances WHERE expense_entry_id = ?",
        (expense_id,),
    ).fetchone()
    agreed_total_paise = advance["agreed_total_paise"] if advance else None
    if "is_advance" in payload:
        if payload["is_advance"]:
            agreed_raw = payload.get("agreed_total_inr")
            if agreed_raw in (None, ""):
                raise ValueError("An advance requires an agreed total.")
            agreed_total_paise = _entered_paise(agreed_raw)
        else:
            agreed_total_paise = None
    elif "agreed_total_inr" in payload:
        raise ValueError("Specify whether this payment is an advance.")
    if agreed_total_paise is not None and amount_paise > agreed_total_paise:
        raise ValueError("Advance cannot exceed its agreed total.")

    base_sig = content_hash(
        society_id,
        txn_date,
        amount_paise,
        allowed["payment_method"],
        allowed["vendor_name"],
        allowed["description"],
        existing["is_non_expense_transfer"],
    )
    idx = 1
    while True:
        new_ckey = content_hash(base_sig, idx)
        conflict = conn.execute(
            "SELECT 1 FROM expense_entries WHERE content_key = ? AND id != ?",
            (new_ckey, expense_id),
        ).fetchone()
        if not conflict:
            break
        idx += 1

    old_ckey = existing["content_key"]
    conn.execute(
        """
        UPDATE expense_entries
        SET content_key = ?, txn_date = ?, month_key = ?, quarter = ?,
            category = ?, subcategory = ?, description = ?, amount_paise = ?,
            payment_method = ?, vendor_name = ?, receipt_no = ?, approved_by = ?
        WHERE id = ? AND society_id = ?
        """,
        (
            new_ckey,
            txn_date,
            month_key,
            quarter,
            allowed["category"],
            allowed["subcategory"],
            allowed["description"],
            amount_paise,
            allowed["payment_method"],
            allowed["vendor_name"],
            allowed["receipt_no"],
            allowed["approved_by"],
            expense_id,
            society_id,
        ),
    )
    if "is_advance" in payload:
        if agreed_total_paise is None:
            conn.execute("DELETE FROM expense_advances WHERE expense_entry_id = ?", (expense_id,))
        else:
            conn.execute(
                """INSERT INTO expense_advances (expense_entry_id, agreed_total_paise) VALUES (?, ?)
                   ON CONFLICT(expense_entry_id) DO UPDATE SET agreed_total_paise = excluded.agreed_total_paise""",
                (expense_id, agreed_total_paise),
            )
    if new_ckey != old_ckey or month_key != existing["month_key"]:
        conn.execute(
            """
            UPDATE monthly_overrides
            SET target_content_key = ?, month_key = ?
            WHERE society_id = ? AND target_content_key = ?
            """,
            (new_ckey, month_key, society_id, old_ckey),
        )
    if commit:
        conn.commit()
    return dict(
        conn.execute("SELECT * FROM expense_entries WHERE id = ?", (expense_id,)).fetchone()
    )


def attach_logged_expense_receipt(
    conn: sqlite3.Connection,
    society_id: int,
    expense_id: int,
    receipt_bytes: bytes,
    receipt_filename: str,
    commit: bool = True,
) -> dict[str, Any]:
    """Attach or replace a receipt for an app-logged expense."""
    if not receipt_bytes:
        raise ValueError("Receipt file is empty.")

    expense = conn.execute(
        "SELECT * FROM expense_entries WHERE id = ? AND society_id = ?",
        (expense_id, society_id),
    ).fetchone()
    if not expense:
        raise LookupError(f"Expense entry id={expense_id} not found")
    if expense["source"] != "APP_LOGGED":
        raise ValueError("Only expenses logged in the app can have receipts attached here.")

    society = conn.execute(
        "SELECT financial_year, workspace_dir FROM societies WHERE id = ?",
        (society_id,),
    ).fetchone()
    if not society:
        raise ValueError(f"Society id={society_id} not found")
    fiscal_year = FiscalYear.from_label(society["financial_year"])
    if not fiscal_year.contains_date(expense["txn_date"]):
        raise ValueError(
            f"Expense date {expense['txn_date']} is outside {society['financial_year']}."
        )

    month_key = expense["month_key"]
    month_name, _ = _month_name_and_quarter(expense["txn_date"])
    month_folder = f"{month_name} {expense['txn_date'][:4]}"
    file_hash = hashlib.sha256(receipt_bytes).hexdigest()
    voucher = conn.execute(
        "SELECT * FROM vouchers WHERE society_id = ? AND file_hash = ?",
        (society_id, file_hash),
    ).fetchone()
    if not voucher:
        saved_path, file_hash = _save_receipt_file(
            Path(society["workspace_dir"]), month_folder, receipt_filename, receipt_bytes
        )
        sequence = conn.execute(
            "SELECT COUNT(*) + 1 FROM vouchers WHERE society_id = ? AND month_key = ?",
            (society_id, month_key),
        ).fetchone()[0]
        voucher_code = f"VCH-{month_key}-{int(sequence):03d}"
        voucher_id = conn.execute(
            """
            INSERT INTO vouchers (
                society_id, voucher_code, month_key, file_path, file_name,
                file_hash, file_type, ocr_confidence
            ) VALUES (?, ?, ?, ?, ?, ?, ?, 'APP_UPLOADED')
            """,
            (
                society_id,
                voucher_code,
                month_key,
                str(saved_path),
                saved_path.name,
                file_hash,
                saved_path.suffix.lstrip(".").lower(),
            ),
        ).lastrowid
        voucher = conn.execute("SELECT * FROM vouchers WHERE id = ?", (voucher_id,)).fetchone()

    conn.execute(
        """
        INSERT OR REPLACE INTO monthly_overrides (
            society_id, month_key, target_type, target_content_key,
            resolution_type, linked_content_key, note, resolved_by
        ) VALUES (?, ?, 'EXPENSE_VOUCHER', ?, 'VOUCHED', ?, 'Receipt attached to expense', 'Manager')
        """,
        (society_id, month_key, expense["content_key"], file_hash),
    )
    existing_match = conn.execute(
        """
        SELECT id FROM reconciliation_matches
        WHERE society_id = ? AND expense_entry_id = ? AND bank_txn_id IS NULL
        ORDER BY id DESC LIMIT 1
        """,
        (society_id, expense_id),
    ).fetchone()
    if existing_match:
        conn.execute(
            """
            UPDATE reconciliation_matches
            SET month_key = ?, voucher_id = ?, match_tier = 'MANUAL_OVERRIDE',
                status = 'VOUCHED', notes = 'Receipt attached to expense'
            WHERE id = ?
            """,
            (month_key, voucher["id"], existing_match["id"]),
        )
    else:
        conn.execute(
            """
            INSERT INTO reconciliation_matches (
                society_id, month_key, expense_entry_id, voucher_id,
                match_tier, status, notes
            ) VALUES (?, ?, ?, ?, 'MANUAL_OVERRIDE', 'VOUCHED', 'Receipt attached to expense')
            """,
            (society_id, month_key, expense_id, voucher["id"]),
        )
    if not expense["receipt_no"]:
        conn.execute(
            "UPDATE expense_entries SET receipt_no = ? WHERE id = ?",
            (voucher["voucher_code"], expense_id),
        )

    if commit:
        conn.commit()
    return {
        "expense": dict(
            conn.execute("SELECT * FROM expense_entries WHERE id = ?", (expense_id,)).fetchone()
        ),
        "voucher": dict(voucher),
    }


def delete_logged_expense(
    conn: sqlite3.Connection, society_id: int, expense_id: int, commit: bool = True
) -> None:
    existing = conn.execute(
        "SELECT content_key, source, txn_date FROM expense_entries WHERE id = ? AND society_id = ?",
        (expense_id, society_id),
    ).fetchone()
    if not existing:
        raise LookupError(f"Expense entry id={expense_id} not found")
    if existing["source"] != "APP_LOGGED":
        raise ValueError("Only expenses logged in the app can be deleted here.")
    society = conn.execute(
        "SELECT financial_year FROM societies WHERE id = ?",
        (society_id,),
    ).fetchone()
    if not society:
        raise ValueError(f"Society id={society_id} not found")
    fiscal_year = FiscalYear.from_label(society["financial_year"])
    if not fiscal_year.contains_date(existing["txn_date"]):
        raise ValueError(f"Expense date {existing['txn_date']} is outside {society['financial_year']}.")
    matched_bank_ids = [
        r[0]
        for r in conn.execute(
            "SELECT bank_txn_id FROM reconciliation_matches WHERE society_id = ? AND expense_entry_id = ? AND bank_txn_id IS NOT NULL",
            (society_id, expense_id),
        )
    ]
    conn.execute(
        "DELETE FROM monthly_overrides WHERE society_id = ? AND target_content_key = ?",
        (society_id, existing["content_key"]),
    )
    conn.execute("DELETE FROM expense_entries WHERE id = ? AND society_id = ?", (expense_id, society_id))
    for bid in matched_bank_ids:
        still_matched = conn.execute(
            "SELECT 1 FROM reconciliation_matches WHERE bank_txn_id = ? LIMIT 1", (bid,)
        ).fetchone()
        if not still_matched:
            conn.execute("UPDATE bank_transactions SET classification = 'UNMATCHED' WHERE id = ?", (bid,))
    if commit:
        conn.commit()


def export_expense_register_xlsx(
    conn: sqlite3.Connection, society_id: int, out_path: Path
) -> Path:
    """Export in-scope society expenses in the Expense_tracker_2026 (.xlsx) format."""
    society = conn.execute(
        "SELECT financial_year FROM societies WHERE id = ?",
        (society_id,),
    ).fetchone()
    if not society:
        raise ValueError(f"Society id={society_id} not found")
    fiscal_year = FiscalYear.from_label(society["financial_year"])

    out_path = Path(out_path)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    wb = openpyxl.Workbook()

    ws = wb.active
    ws.title = _fy_sheet_title(society["financial_year"])
    headers = [
        "date", "Month", "Quarter", "Category", "Subcategory",
        "Description", "Amount", "Payment Method", "Vendor Name",
        "Receipt Number", "Approved By",
    ]
    ws.append(headers)
    for c in range(1, len(headers) + 1):
        cell = ws.cell(row=1, column=c)
        cell.fill = _HEADER_FILL
        cell.font = _HEADER_FONT
        cell.alignment = Alignment(horizontal="center", vertical="center")
    ws.freeze_panes = "A2"

    rows = conn.execute(
        """
        SELECT * FROM expense_entries
        WHERE society_id = ? AND txn_date >= ? AND txn_date < ? AND is_non_expense_transfer = 0
        ORDER BY txn_date, id
        """,
        (society_id, fiscal_year.start_date.isoformat(), fiscal_year.end_date_exclusive.isoformat()),
    ).fetchall()
    for r in rows:
        m_name, q = _month_name_and_quarter(r["txn_date"])
        ws.append([
            r["txn_date"],
            m_name,
            r["quarter"] or q,
            r["category"],
            r["subcategory"],
            r["description"],
            float(from_paise(r["amount_paise"])),
            r["payment_method"],
            r["vendor_name"],
            r["receipt_no"],
            r["approved_by"],
        ])
        ws.cell(row=ws.max_row, column=7).number_format = "₹#,##,##0.00"

    # Non-Expense Transfers sheet
    nt_rows = conn.execute(
        """
        SELECT * FROM expense_entries
        WHERE society_id = ? AND txn_date >= ? AND txn_date < ? AND is_non_expense_transfer = 1
        ORDER BY txn_date, id
        """,
        (society_id, fiscal_year.start_date.isoformat(), fiscal_year.end_date_exclusive.isoformat()),
    ).fetchall()
    if nt_rows:
        ws2 = wb.create_sheet("Non-Expense Transfers")
        ws2.append(["Date", "Type", "Amount (₹)", "Payment Method", "Vendor / Bank", "Original Description"])
        for r in nt_rows:
            ws2.append([
                r["txn_date"], r["category"], float(from_paise(r["amount_paise"])),
                r["payment_method"], r["vendor_name"], r["description"],
            ])

    store_formulas_as_text(wb)
    wb.save(out_path)
    return out_path
