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


def _save_receipt_file(
    ws_dir: Path, month_name: str, filename: str, data: bytes
) -> tuple[Path, str]:
    fhash = hashlib.sha256(data).hexdigest()
    clean_name = _SAFE_NAME_RE.sub("_", Path(filename or "receipt.jpg").name).strip("._") or "receipt.jpg"
    dest_dir = ws_dir / "All Bills" / month_name
    dest_dir.mkdir(parents=True, exist_ok=True)
    candidate = dest_dir / clean_name
    stem = candidate.stem
    suffix = candidate.suffix or ".jpg"
    counter = 1
    while candidate.exists():
        # If identical bytes already exist on disk, reuse that path
        if hashlib.sha256(candidate.read_bytes()).hexdigest() == fhash:
            return candidate, fhash
        candidate = dest_dir / f"{stem}_{counter}{suffix}"
        counter += 1
    candidate.write_bytes(data)
    return candidate, fhash


def log_expense(
    conn: sqlite3.Connection,
    society_id: int,
    payload: dict[str, Any],
    receipt_bytes: bytes | None = None,
    receipt_filename: str | None = None,
) -> dict[str, Any]:
    """Log a daily expense into SQLite, optionally filing its receipt into All Bills/<Month>/."""
    soc = conn.execute("SELECT * FROM societies WHERE id = ?", (society_id,)).fetchone()
    if not soc:
        raise ValueError(f"Society id={society_id} not found")

    txn_date = str(payload.get("txn_date", "")).strip()
    if not re.match(r"^\d{4}-\d{2}-\d{2}$", txn_date):
        raise ValueError("txn_date must be YYYY-MM-DD")

    amount_paise = to_paise(payload.get("amount_inr"))
    if amount_paise <= 0:
        raise ValueError("amount_inr must be greater than 0")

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

    exp_id = conn.execute(
        """
        INSERT INTO expense_entries (
            society_id, content_key, source, source_sheet, source_row_no,
            txn_date, month_key, quarter, category, subcategory,
            description, amount_paise, payment_method, vendor_name,
            receipt_no, approved_by, is_non_expense_transfer
        ) VALUES (?, ?, 'APP_LOGGED', 'Expense Entry 2026', ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            society_id, ckey, next_row, txn_date, month_key, quarter,
            category, subcategory, description, amount_paise,
            payment_method, vendor_name, receipt_no, approved_by, is_nt,
        ),
    ).lastrowid

    voucher_dict = None
    if receipt_bytes:
        ws_dir = Path(soc["workspace_dir"])
        saved_path, fhash = _save_receipt_file(
            ws_dir, month_name, receipt_filename or "receipt.jpg", receipt_bytes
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

    conn.commit()
    exp_dict = dict(
        conn.execute("SELECT * FROM expense_entries WHERE id = ?", (exp_id,)).fetchone()
    )
    return {"expense": exp_dict, "voucher": voucher_dict}


def update_logged_expense(
    conn: sqlite3.Connection, society_id: int, expense_id: int, payload: dict[str, Any]
) -> dict[str, Any]:
    existing = conn.execute(
        "SELECT * FROM expense_entries WHERE id = ? AND society_id = ?",
        (expense_id, society_id),
    ).fetchone()
    if not existing:
        raise ValueError(f"Expense entry id={expense_id} not found")

    allowed = {
        "category": payload.get("category", existing["category"]),
        "subcategory": payload.get("subcategory", existing["subcategory"]),
        "description": payload.get("description", existing["description"]),
        "payment_method": payload.get("payment_method", existing["payment_method"]),
        "vendor_name": payload.get("vendor_name", existing["vendor_name"]),
        "receipt_no": payload.get("receipt_no", existing["receipt_no"]),
        "approved_by": payload.get("approved_by", existing["approved_by"]),
    }
    amount_paise = (
        to_paise(payload["amount_inr"])
        if "amount_inr" in payload and payload["amount_inr"] not in (None, "")
        else existing["amount_paise"]
    )
    conn.execute(
        """
        UPDATE expense_entries
        SET category = ?, subcategory = ?, description = ?, amount_paise = ?,
            payment_method = ?, vendor_name = ?, receipt_no = ?, approved_by = ?
        WHERE id = ? AND society_id = ?
        """,
        (
            str(allowed["category"]).strip(),
            str(allowed["subcategory"]).strip(),
            str(allowed["description"]).strip(),
            amount_paise,
            str(allowed["payment_method"]).strip(),
            str(allowed["vendor_name"]).strip(),
            str(allowed["receipt_no"]).strip(),
            str(allowed["approved_by"]).strip(),
            expense_id,
            society_id,
        ),
    )
    conn.commit()
    return dict(
        conn.execute("SELECT * FROM expense_entries WHERE id = ?", (expense_id,)).fetchone()
    )


def delete_logged_expense(conn: sqlite3.Connection, society_id: int, expense_id: int) -> None:
    existing = conn.execute(
        "SELECT content_key FROM expense_entries WHERE id = ? AND society_id = ?",
        (expense_id, society_id),
    ).fetchone()
    if not existing:
        raise ValueError(f"Expense entry id={expense_id} not found")
    conn.execute(
        "DELETE FROM monthly_overrides WHERE society_id = ? AND target_content_key = ?",
        (society_id, existing["content_key"]),
    )
    conn.execute("DELETE FROM expense_entries WHERE id = ? AND society_id = ?", (expense_id, society_id))
    conn.commit()


def export_expense_register_xlsx(
    conn: sqlite3.Connection, society_id: int, out_path: Path
) -> Path:
    """Export all society expenses in the exact Expense_tracker_2026 (.xlsx) format."""
    out_path = Path(out_path)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    wb = openpyxl.Workbook()

    ws = wb.active
    ws.title = "Expense Entry 2026"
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
        WHERE society_id = ? AND is_non_expense_transfer = 0
        ORDER BY txn_date, id
        """,
        (society_id,),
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
        WHERE society_id = ? AND is_non_expense_transfer = 1
        ORDER BY txn_date, id
        """,
        (society_id,),
    ).fetchall()
    if nt_rows:
        ws2 = wb.create_sheet("Non-Expense Transfers")
        ws2.append(["Date", "Type", "Amount (₹)", "Payment Method", "Vendor / Bank", "Original Description"])
        for r in nt_rows:
            ws2.append([
                r["txn_date"], r["category"], float(from_paise(r["amount_paise"])),
                r["payment_method"], r["vendor_name"], r["description"],
            ])

    wb.save(out_path)
    return out_path
