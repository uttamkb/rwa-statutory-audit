"""FastAPI REST server for the local-first RWA Statutory Audit desktop app."""

from __future__ import annotations

import calendar
import re
from datetime import date as _date
from pathlib import Path
import sqlite3
import threading
from typing import Any, Callable, Literal

from fastapi import FastAPI, File, Form, HTTPException, Query, Request, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from rwa_audit import __version__
from rwa_audit.api.guards import LOOPBACK_ORIGIN_REGEX
from rwa_audit.branding import COPYRIGHT_LINE, OWNER_NAME, PRODUCT_NAME, SUPPORT_EMAIL
from rwa_audit.db import init_db
from rwa_audit.engine.controls import refresh_shared_bill_findings, remediation_for, run_rwa_controls
from rwa_audit.engine.card_reconciliation import (
    CardConflictError, CardNotFoundError, get_card_month, refresh_card_reconciliation, set_card_decision,
)
from rwa_audit.engine.income import CATEGORIES as INCOME_CATEGORIES, income_rows, set_income_category
from rwa_audit.engine.reconciler import near_split_hint, reconcile_month
from rwa_audit.engine.stitcher import apply_override, delete_override, stitch_period, unlink_voucher, unstitch
from rwa_audit.expenses.logger import (
    DEFAULT_RWA_CATEGORIES,
    attach_logged_expense_receipt,
    delete_logged_expense,
    entered_paise,
    log_expense,
    update_logged_expense,
)
from rwa_audit.expenses.tracker_sync import (
    enqueue_tracker_export,
    sync_pending_tracker_writes,
    tracker_sync_status,
)
from rwa_audit.exporters.agm_budget import (
    build_agm_budget_analysis,
    export_agm_budget_markdown,
    export_agm_budget_workbook,
)
from rwa_audit.exporters.excel_pack import export_excel_audit_pack
from rwa_audit.exporters.report_md import export_markdown_report
from rwa_audit.exporters.statements import build_statements
from rwa_audit.fiscal_year import FiscalYear
from rwa_audit.licensing import canonical_fy, verify_licence
from rwa_audit.money import to_paise
from rwa_audit.parsers.ocr import MAX_PLAUSIBLE_PAISE, OcrPdfReadError, ocr_available, ocr_image, ocr_installed, ocr_pdf_first_page
from rwa_audit.parsers.balance_check import BalanceMismatchError as SharedBalanceMismatchError
from rwa_audit.parsers.bills_scanner import _sha256_file, extract_pdf_hints, scan_bills_folder
from rwa_audit.parsers.expense_tracker import import_expense_tracker
from rwa_audit.parsers.generic_bank_tabular import UnrecognizedBankFormatError, save_bank_csv_profile
from rwa_audit.parsers.icici_bank import BalanceMismatchError
from rwa_audit.parsers.registry import (
    can_parse_bank_pdf,
    import_any_bank_statement,
    is_bank_statement_spreadsheet,
)
from rwa_audit.sync.auth import GDriveAuthManager
from rwa_audit.sync.drive_client import GoogleDriveTransport
from rwa_audit.sync.engine import (
    download_and_verify_db_from_drive,
    sync_workspace_to_drive,
)
from rwa_audit.sync.url_parser import extract_drive_folder_id


class WorkspaceOpenRequest(BaseModel):
    workspace_dir: str
    financial_year: str = "FY 2026-27"
    # Omitted settings keep their saved values when an existing workspace is re-opened.
    society_name: str | None = None
    opening_petty_cash_inr: float | None = None
    approval_threshold_inr: float | None = None
    # True when workspace_dir was inferred from individually picked source files.
    from_source_files: bool = False
    # Set once the user has agreed to re-scope a saved audit to another year.
    confirm_financial_year_change: bool = False


class ImportRequest(BaseModel):
    pdf_passwords: dict[str, str] = {}
    fy_start_year: int | None = None
    bank_pdf_paths: list[str] = []
    tracker_paths: list[str] = []
    bills_dir: str | None = None


class FundTypeRequest(BaseModel):
    fund_type: str


class BankCsvProfileRequest(BaseModel):
    header_signature: str
    bank_name: str = "Bank"
    account_no: str = ""
    fund_type: str = "OPERATING"
    mapping: dict[str, str]


class OverrideRequest(BaseModel):
    month_key: str
    target_type: str
    target_id: int
    resolution_type: str
    linked_id: int | None = None
    note: str = ""
    resolved_by: str = "Auditor"
    verify_receipt: bool = True
    preserve_existing_receipt: bool = False


class ExportRequest(BaseModel):
    months: list[str] = []


class UnlinkVoucherRequest(BaseModel):
    expense_entry_id: int


class ReceiptReviewRequest(BaseModel):
    expense_entry_id: int
    voucher_id: int


class CardDecisionRequest(BaseModel):
    month_key: str
    action: Literal[
        "link_expense", "unlink_expense", "reject_expense_suggestion", "restore_expense_suggestion",
        "link_receipt", "unlink_receipt", "reject_receipt_suggestion", "restore_receipt_suggestion",
        "link_settlement", "unlink_settlement", "mark_unpaid", "confirm_allocation", "reopen_allocation",
    ]
    target_id: int
    linked_ids: list[int] = []
    note: str = ""


class VoucherCorrectionRequest(BaseModel):
    """Human fix for what OCR read wrong. Omitted fields are left as they are; "" clears a field."""

    amount_inr: float | str | None = None
    vendor: str | None = None
    date: str | None = None


class ExpenseUpdateRequest(BaseModel):
    txn_date: str | None = None
    category: str | None = None
    subcategory: str | None = None
    description: str | None = None
    amount_inr: float | str | None = None
    payment_method: str | None = None
    vendor_name: str | None = None
    receipt_no: str | None = None
    approved_by: str | None = None
    notes: str | None = None
    is_advance: bool | None = None
    agreed_total_inr: str | None = None


class GDriveConfigRequest(BaseModel):
    folder_url: str | None = None
    client_id: str | None = None
    client_secret: str | None = None


class GDriveSyncRequest(BaseModel):
    include_source_files: bool = True


_APP_EXPORT_RE = re.compile(r"_appexport(?:\s*\(\d+\)|\s*-\s*copy)?\.xlsx$", re.IGNORECASE)


def _is_app_export_tracker(name: str) -> bool:
    return bool(_APP_EXPORT_RE.search(name))


def _workspace_root(source_dir: Path) -> Path:
    """The society folder that owns a picked statements/ or register/ folder."""
    parent = source_dir.parent
    if (
        source_dir.name.lower() not in {"statements", "register"}
        or parent == parent.parent
        or parent == Path.home().resolve()
        or parent.name.lower() in {"downloads", "desktop", "documents"}
    ):
        return source_dir
    return parent


def _detect_workspace_files(ws_dir: Path, saved_signatures: set[str] | None = None) -> dict[str, Any]:
    bank_pdfs: list[str] = []
    trackers: list[str] = []
    bills_dir: str | None = None
    warnings: list[str] = []

    if ws_dir.name.lower() in {"downloads", "desktop"}:
        warnings.append(
            f"'{ws_dir.name}' contains unrelated personal files. Prefer selecting your exact Bank Statements, Expense Sheet, and Receipts Folder directly."
        )

    bill_candidates: list[Path] = []
    for p in sorted(ws_dir.glob("*")):
        if p.is_dir():
            lname = p.name.lower()
            if lname == "all bills":
                bill_candidates.insert(0, p)
            elif any(k in lname for k in ("bill", "receipt", "voucher")):
                bill_candidates.append(p)
            elif lname == "saved pictures" and (p / "All Bills").is_dir():
                bill_candidates.insert(0, p / "All Bills")
        elif p.is_file():
            ext = p.suffix.lower()
            if ext == ".pdf" and can_parse_bank_pdf(p):
                bank_pdfs.append(str(p))
            elif ext in {".xlsx", ".xlsm", ".csv"} and not p.name.startswith("~$") and not p.name.startswith("Statutory_Audit_Pack_"):
                if _is_app_export_tracker(p.name):
                    warnings.append(
                        f"Skipped '{p.name}' (app-generated combined export). Keep it in audit_output/consolidated/ — do not place it in register/."
                    )
                elif is_bank_statement_spreadsheet(p, saved_signatures=saved_signatures):
                    bank_pdfs.append(str(p))
                else:
                    trackers.append(str(p))

    if bill_candidates:
        bills_dir = str(bill_candidates[0])

    # Also check standard subfolders (statements/, register/)
    if (ws_dir / "statements").is_dir():
        for p in sorted((ws_dir / "statements").iterdir()):
            if not p.is_file() or p.name.startswith("~$") or p.name.startswith("."):
                continue
            ext = p.suffix.lower()
            if str(p) in bank_pdfs:
                continue
            if ext == ".pdf" and can_parse_bank_pdf(p):
                bank_pdfs.append(str(p))
            elif ext in {".xlsx", ".xlsm", ".csv"}:
                bank_pdfs.append(str(p))
    if (ws_dir / "register").is_dir():
        for p in sorted((ws_dir / "register").iterdir()):
            if (
                p.is_file()
                and p.suffix.lower() in {".xlsx", ".csv"}
                and not p.name.startswith("~$")
                and str(p) not in trackers
            ):
                if _is_app_export_tracker(p.name):
                    warnings.append(
                        f"Skipped '{p.name}' (app-generated combined export). Keep it in audit_output/consolidated/ — do not place it in register/."
                    )
                    continue
                trackers.append(str(p))

    if len(trackers) > 1:
        warnings.append(
            f"Found {len(trackers)} spreadsheet files ({', '.join(Path(t).name for t in trackers[:3])}). Make sure only your active Expense Tracker is selected."
        )

    return {
        "bank_pdfs": bank_pdfs,
        "trackers": trackers,
        "bills_dir": bills_dir,
        "warnings": warnings,
    }


def _ensure_workspace_folders(ws_dir: Path, fiscal_year: FiscalYear) -> list[str]:
    required = ["statements", "register", "All Bills", "audit_output", "audit_output/consolidated"]
    for offset in range(12):
        month_index = fiscal_year.start_date.month - 1 + offset
        month = month_index % 12 + 1
        year = fiscal_year.start_year + month_index // 12
        required.append(f"All Bills/{calendar.month_name[month]} {year}")

    created: list[str] = []
    for relative_path in required:
        folder = ws_dir / relative_path
        if folder.exists():
            if not folder.is_dir():
                raise HTTPException(
                    status_code=400,
                    detail=f"Cannot create workspace folder because '{folder}' is a file.",
                )
            continue
        try:
            folder.mkdir(parents=True, exist_ok=True)
        except OSError as exc:
            raise HTTPException(
                status_code=400,
                detail=f"Could not create workspace folder '{folder}': {exc}",
            ) from exc
        created.append(relative_path)
    return created


class LicenceRequest(BaseModel):
    key: str


class IncomeCategoryRequest(BaseModel):
    category: str


def create_app(
    data_dir: Path | None = None,
    static_dir: Path | None = None,
    drive_transport_factory: Callable[[Any], Any] | None = None,
) -> FastAPI:
    app = FastAPI(title="RWA Statutory Audit API", version=__version__)
    app.add_middleware(
        CORSMiddleware,
        allow_origin_regex=LOOPBACK_ORIGIN_REGEX,
        allow_credentials=False,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    @app.exception_handler(OSError)
    def file_error(_request: Request, exc: OSError) -> JSONResponse:
        target = f": {exc.filename}" if exc.filename else ""
        return JSONResponse(
            status_code=400,
            content={"detail": f"Could not read or write a file ({exc.strerror or exc}){target}"},
        )

    @app.exception_handler(sqlite3.Error)
    def database_error(_request: Request, exc: sqlite3.Error) -> JSONResponse:
        return JSONResponse(
            status_code=500,
            content={"detail": f"The audit database could not complete the request: {exc}"},
        )

    root_data = Path(data_dir) if data_dir else Path.home() / ".rwa_audit"
    db_path = root_data / "rwa_audit.db"
    conn = init_db(db_path)
    db_lock = threading.RLock()
    session_pdf_passwords: dict[int, dict[str, str]] = {}
    auth_mgr = GDriveAuthManager(root_data)

    def _build_drive_transport() -> Any:
        if drive_transport_factory is not None:
            return drive_transport_factory(None)
        try:
            creds = auth_mgr.get_credentials()
        except Exception as exc:
            raise HTTPException(
                status_code=401,
                detail=f"Google Drive session expired or revoked ({exc}). Click 'Connect Society Google Drive' to sign in again.",
            ) from exc
        if not creds:
            raise HTTPException(
                status_code=401,
                detail="Not connected to Society Google Drive. Click 'Connect Society Google Drive' first.",
            )
        return GoogleDriveTransport(creds)

    def _gdrive_status_payload(society_id: int) -> dict[str, Any]:
        soc = _get_society(society_id)
        st = auth_mgr.status()
        history = [
            dict(r)
            for r in conn.execute(
                "SELECT * FROM sync_log WHERE society_id = ? ORDER BY id DESC LIMIT 15",
                (society_id,),
            )
        ]
        manifest_count = conn.execute(
            "SELECT COUNT(*) FROM sync_manifest WHERE society_id = ?",
            (society_id,),
        ).fetchone()[0]
        return {
            **st,
            "society_name": soc["name"] or "",
            "financial_year": soc["financial_year"] or "",
            "drive_folder_id": soc["drive_folder_id"] or "",
            "tracked_files_count": int(manifest_count),
            "sync_history": history,
        }

    def _get_society(society_id: int) -> sqlite3.Row:
        soc = conn.execute("SELECT * FROM societies WHERE id = ?", (society_id,)).fetchone()
        if not soc:
            raise HTTPException(status_code=404, detail="Society workspace not found")
        return soc

    def _require_workspace_dir(soc: sqlite3.Row) -> Path:
        """Never recreate a folder the user has moved: report it instead."""
        path = Path(soc["workspace_dir"])
        if not path.is_dir():
            raise HTTPException(
                status_code=409,
                detail=(
                    f"The workspace folder is no longer at {path}. "
                    "Move it back, or open it from its new location."
                ),
            )
        return path

    def _fiscal_year_for(soc: sqlite3.Row) -> FiscalYear:
        try:
            return FiscalYear.from_label(soc["financial_year"])
        except ValueError as exc:
            raise HTTPException(
                status_code=500,
                detail=f"Workspace has an invalid financial year: {soc['financial_year']!r}",
            ) from exc

    def _require_in_scope_month(soc: sqlite3.Row, month_key: str) -> FiscalYear:
        fiscal_year = _fiscal_year_for(soc)
        if not fiscal_year.contains_month(month_key):
            raise HTTPException(
                status_code=400,
                detail=f"Month {month_key!r} is outside {soc['financial_year']}.",
            )
        return fiscal_year

    def _confirmed_receipt_pairs(society_id: int) -> set[tuple[int, int]]:
        return {
            (int(row["expense_id"]), int(row["voucher_id"]))
            for row in conn.execute(
                """
                SELECT e.id AS expense_id, v.id AS voucher_id
                FROM receipt_reviews rr
                JOIN expense_entries e ON e.society_id = rr.society_id AND e.content_key = rr.expense_content_key
                JOIN vouchers v ON v.society_id = rr.society_id AND v.file_hash = rr.voucher_file_hash
                WHERE rr.society_id = ?
                """,
                (society_id,),
            )
        }

    def _refresh_receipt_findings(soc: sqlite3.Row, expense_id: int) -> None:
        fiscal_year = _fiscal_year_for(soc)
        months = conn.execute(
            "SELECT DISTINCT month_key FROM reconciliation_matches "
            "WHERE society_id = ? AND expense_entry_id = ? AND bank_txn_id IS NOT NULL",
            (soc["id"], expense_id),
        ).fetchall()
        for row in months:
            if fiscal_year.contains_month(row["month_key"]):
                run_rwa_controls(conn, soc["id"], row["month_key"], soc["approval_threshold_paise"])
        refresh_shared_bill_findings(conn, soc["id"])

    def _approval_tab(
        soc: sqlite3.Row, month_key: str, unmatched_ids: set[int], matched_ids: set[int]
    ) -> str | None:
        """The audit tab(s) holding the rows the Approval Control finding is about.

        None when none of them is on this month's screen (paired with a debit in another month).
        """
        flagged = {
            r[0]
            for r in conn.execute(
                """
                SELECT id FROM expense_entries
                WHERE society_id = ? AND month_key = ? AND is_non_expense_transfer = 0
                  AND amount_paise >= ? AND TRIM(COALESCE(approved_by, '')) = ''
                """,
                (soc["id"], month_key, soc["approval_threshold_paise"]),
            )
        }
        if flagged & unmatched_ids:
            return "combined" if flagged & matched_ids else "unmatched"
        return "matched" if flagged & matched_ids else None

    def _voucher_rows(society_id: int, month_key: str | None = None) -> list[dict[str, Any]]:
        if month_key is None:
            fiscal_year = _fiscal_year_for(_get_society(society_id))
            vouchers = conn.execute(
                """
                SELECT * FROM vouchers
                WHERE society_id = ? AND month_key BETWEEN ? AND ?
                ORDER BY voucher_code, id
                """,
                (society_id, fiscal_year.start_month_key, fiscal_year.end_month_key),
            ).fetchall()
        else:
            vouchers = conn.execute(
                """
                SELECT v.* FROM vouchers v
                WHERE v.society_id = ? AND (
                    v.month_key = ? OR EXISTS (
                        SELECT 1
                        FROM reconciliation_matches rm
                        JOIN expense_entries ee ON ee.id = rm.expense_entry_id
                            AND ee.society_id = rm.society_id
                        WHERE rm.society_id = v.society_id
                          AND rm.voucher_id = v.id
                          AND ee.month_key = ?
                    )
                )
                ORDER BY v.voucher_code, v.id
                """,
                (society_id, month_key, month_key),
            ).fetchall()

        linked_expenses: dict[int, list[dict[str, Any]]] = {}
        linked_expense_ids: dict[int, set[int]] = {}
        linked_voucher_ids: set[int] = set()
        confirmed_pairs = _confirmed_receipt_pairs(society_id)
        linked_rows = conn.execute(
            """
            SELECT DISTINCT rm.voucher_id, ee.id AS expense_entry_id, ee.vendor_name,
                   ee.amount_paise, ee.txn_date, ee.month_key
            FROM reconciliation_matches rm
            LEFT JOIN expense_entries ee ON ee.id = rm.expense_entry_id
                AND ee.society_id = rm.society_id
            WHERE rm.society_id = ? AND rm.voucher_id IS NOT NULL
            ORDER BY rm.voucher_id, ee.txn_date, ee.id
            """,
            (society_id,),
        ).fetchall()
        for row in linked_rows:
            voucher_id = int(row["voucher_id"])
            linked_voucher_ids.add(voucher_id)
            expense_id = row["expense_entry_id"]
            if expense_id is None:
                continue
            expense_id = int(expense_id)
            seen = linked_expense_ids.setdefault(voucher_id, set())
            if expense_id in seen:
                continue
            seen.add(expense_id)
            linked_expenses.setdefault(voucher_id, []).append(
                {
                    "expense_entry_id": expense_id,
                    "vendor_name": row["vendor_name"],
                    "amount_paise": int(row["amount_paise"]),
                    "txn_date": row["txn_date"],
                    "month_key": row["month_key"],
                    "receipt_review_status": (
                        "verified" if (expense_id, voucher_id) in confirmed_pairs else "suggested"
                    ),
                }
            )

        result = []
        for voucher in vouchers:
            voucher_data = dict(voucher)
            voucher_id = int(voucher_data["id"])
            allocations = linked_expenses.get(voucher_id, [])
            voucher_data["is_linked"] = voucher_id in linked_voucher_ids
            voucher_data["linked_count"] = len(allocations)
            voucher_data["linked_expenses"] = allocations
            voucher_data["linked_paise"] = sum(row["amount_paise"] for row in allocations)
            voucher_data["is_other_month"] = (
                month_key is not None and voucher_data["month_key"] != month_key
            )
            result.append(voucher_data)
        return result

    def _out_of_scope_counts(society_id: int, fiscal_year: FiscalYear) -> dict[str, int]:
        outside = (
            f"month_key < ? OR month_key > ?"
        )
        bank_count = conn.execute(
            f"""
            SELECT COUNT(*)
            FROM bank_transactions bt
            JOIN bank_accounts ba ON ba.id = bt.account_id
            WHERE ba.society_id = ? AND ({outside})
            """,
            (society_id, fiscal_year.start_month_key, fiscal_year.end_month_key),
        ).fetchone()[0]
        expense_count = conn.execute(
            f"SELECT COUNT(*) FROM expense_entries WHERE society_id = ? AND ({outside})",
            (society_id, fiscal_year.start_month_key, fiscal_year.end_month_key),
        ).fetchone()[0]
        voucher_count = conn.execute(
            f"SELECT COUNT(*) FROM vouchers WHERE society_id = ? AND ({outside})",
            (society_id, fiscal_year.start_month_key, fiscal_year.end_month_key),
        ).fetchone()[0]
        return {
            "bank_transactions": int(bank_count),
            "expense_entries": int(expense_count),
            "vouchers": int(voucher_count),
        }

    @app.get("/health")
    def health():
        return {"status": "ok", "version": __version__, "ocr": "installed" if ocr_installed() else "missing"}

    def _months_param(soc: sqlite3.Row, months: str | None) -> list[str]:
        """Comma-separated month keys; blank means every in-scope month that has bank rows."""
        fiscal_year = _fiscal_year_for(soc)
        keys = sorted({m.strip() for m in (months or "").split(",") if m.strip()})
        if keys:
            for mk in keys:
                if not re.fullmatch(r"\d{4}-\d{2}", mk):
                    raise HTTPException(status_code=400, detail=f"{mk!r} is not a valid month key (use YYYY-MM).")
                _require_in_scope_month(soc, mk)
            return keys
        return [
            r[0]
            for r in conn.execute(
                """
                SELECT DISTINCT bt.month_key FROM bank_transactions bt
                JOIN bank_accounts ba ON ba.id = bt.account_id
                WHERE ba.society_id = ? ORDER BY bt.month_key
                """,
                (soc["id"],),
            )
            if fiscal_year.contains_month(r[0])
        ]

    recon_seen: dict[tuple[int, str], tuple] = {}

    def _reconcile_months(soc: sqlite3.Row, months: list[str]) -> list[dict[str, Any]]:
        """Reconcile the months, then re-pair cross-month timing and refresh controls."""
        fiscal_year = _fiscal_year_for(soc)
        unpaired = {mk for mk in unstitch(conn, soc["id"]) if fiscal_year.contains_month(mk)}
        results = [reconcile_month(conn, soc["id"], mk) for mk in months]
        refresh_card_reconciliation(conn, soc["id"])
        stitch_period(conn, soc["id"], sorted(unpaired.union(months)))
        return results

    def _findings(society_id: int, month_key: str) -> list[dict[str, Any]]:
        return [
            dict(row)
            for row in conn.execute(
                "SELECT month_key, severity, area, finding, impact_paise, evidence, status "
                "FROM audit_findings WHERE society_id = ? AND month_key = ? ORDER BY id",
                (society_id, month_key),
            )
        ]

    def _ensure_reconciled(society_id: int, keys: list[str]) -> None:
        """Transfers and reversals are only tagged by reconciliation, so run it for fresh months."""
        def signature(mk: str) -> tuple:
            return tuple(conn.execute(
                """
                SELECT
                  (SELECT COUNT(*) FROM bank_transactions bt JOIN bank_accounts ba ON ba.id = bt.account_id
                    WHERE ba.society_id = ?1 AND bt.month_key = ?2),
                  (SELECT COUNT(*) FROM expense_entries WHERE society_id = ?1 AND month_key = ?2),
                  (SELECT COUNT(*) FROM reconciliation_matches WHERE society_id = ?1 AND month_key = ?2),
                  (SELECT COALESCE(MAX(id), 0) FROM monthly_overrides WHERE society_id = ?1 AND month_key = ?2)
                """,
                (society_id, mk),
            ).fetchone())

        stale = [
            mk for mk in keys
            if conn.execute(
                "SELECT 1 FROM reconciliation_matches WHERE society_id = ? AND month_key = ? LIMIT 1",
                (society_id, mk),
            ).fetchone() is None
            and recon_seen.get((society_id, mk)) != signature(mk)
        ]
        if not stale:
            return
        _reconcile_months(_get_society(society_id), stale)
        for mk in stale:
            recon_seen[(society_id, mk)] = signature(mk)

    @app.get("/workspaces/{society_id}/income")
    def get_income(society_id: int, months: str | None = Query(default=None)):
        with db_lock:
            soc = _get_society(society_id)
            keys = _months_param(soc, months)
            _ensure_reconciled(society_id, keys)
            return {
                "rows": income_rows(conn, society_id, keys),
                "categories": list(INCOME_CATEGORIES),
            }

    @app.get("/workspaces/{society_id}/statements")
    def get_statements(society_id: int, months: str | None = Query(default=None)):
        with db_lock:
            soc = _get_society(society_id)
            keys = _months_param(soc, months)
            _ensure_reconciled(society_id, keys)
            return build_statements(conn, society_id, keys)

    @app.put("/workspaces/{society_id}/income/{txn_id}")
    def put_income_category(society_id: int, txn_id: int, req: IncomeCategoryRequest):
        with db_lock:
            soc = _get_society(society_id)
            row = conn.execute(
                "SELECT month_key FROM bank_transactions WHERE id = ?", (txn_id,)
            ).fetchone()
            if row is not None:
                _require_in_scope_month(soc, row["month_key"])
            try:
                set_income_category(conn, society_id, txn_id, req.category)
            except LookupError as exc:
                raise HTTPException(status_code=404, detail=str(exc))
            except ValueError as exc:
                raise HTTPException(status_code=422, detail=str(exc))
            return {"txn_id": txn_id, "category": req.category}

    def _licence_status(soc: sqlite3.Row) -> tuple[bool, str]:
        row = conn.execute(
            "SELECT key FROM licences WHERE society_id = ? AND fy = ?",
            (soc["id"], canonical_fy(soc["financial_year"])),
        ).fetchone()
        if row is None:
            return False, "No licence key entered"
        return verify_licence(row["key"], soc["name"], soc["financial_year"])

    @app.get("/workspaces/{society_id}/licence")
    def get_licence(society_id: int):
        with db_lock:
            licensed, reason = _licence_status(_get_society(society_id))
            return {"licensed": licensed, "reason": reason}

    @app.post("/workspaces/{society_id}/licence")
    def post_licence(society_id: int, req: LicenceRequest):
        with db_lock:
            soc = _get_society(society_id)
            ok, reason = verify_licence(req.key, soc["name"], soc["financial_year"])
            if not ok:
                raise HTTPException(status_code=400, detail=reason)
            conn.execute(
                """
                INSERT INTO licences (society_id, fy, key) VALUES (?, ?, ?)
                ON CONFLICT(society_id, fy) DO UPDATE SET key = excluded.key
                """,
                (society_id, canonical_fy(soc["financial_year"]), "".join(req.key.split())),
            )
            conn.commit()
            return {"licensed": True, "reason": reason}

    @app.get("/about")
    def about():
        return {
            "product": PRODUCT_NAME,
            "version": __version__,
            "owner": OWNER_NAME,
            "support_email": SUPPORT_EMAIL,
            "copyright": COPYRIGHT_LINE,
        }

    @app.get("/workspaces")
    def list_workspaces():
        with db_lock:
            rows = [dict(r) for r in conn.execute("SELECT * FROM societies ORDER BY id DESC")]
            return {"workspaces": rows}

    @app.post("/workspaces/open")
    def open_workspace(req: WorkspaceOpenRequest):
        with db_lock:
            try:
                fiscal_year = FiscalYear.from_label(req.financial_year)
            except ValueError as exc:
                raise HTTPException(status_code=400, detail=str(exc)) from exc

            ws_dir = Path(req.workspace_dir).expanduser().resolve()
            if not ws_dir.exists() or not ws_dir.is_dir():
                raise HTTPException(status_code=400, detail=f"Workspace folder does not exist: {ws_dir}")

            def _saved_workspace(path: Path) -> sqlite3.Row | None:
                return conn.execute(
                    "SELECT * FROM societies WHERE workspace_dir = ?", (str(path),)
                ).fetchone()

            if req.from_source_files and not _saved_workspace(ws_dir):
                ws_dir = _workspace_root(ws_dir)
            existing = _saved_workspace(ws_dir)
            if existing and not req.confirm_financial_year_change:
                try:
                    saved_start = FiscalYear.from_label(existing["financial_year"]).start_year
                except ValueError:
                    saved_start = None
                if saved_start is not None and saved_start != fiscal_year.start_year:
                    raise HTTPException(
                        status_code=409,
                        detail={
                            "code": "financial_year_change",
                            "saved_financial_year": existing["financial_year"],
                            "message": (
                                f"This folder is saved as {existing['financial_year']}. Changing it to "
                                f"{req.financial_year} re-scopes the whole audit."
                            ),
                        },
                    )
            created_folders = _ensure_workspace_folders(ws_dir, fiscal_year)

            saved = _saved_workspace(ws_dir)
            name = (req.society_name or "").strip() or (saved["name"] if saved else "RWA Society")
            if req.opening_petty_cash_inr is not None:
                opening_pc = to_paise(req.opening_petty_cash_inr)
            else:
                opening_pc = saved["opening_petty_cash_paise"] if saved else 0
            if req.approval_threshold_inr is not None:
                threshold = to_paise(req.approval_threshold_inr)
            else:
                threshold = saved["approval_threshold_paise"] if saved else 2500000

            conn.execute(
                """
                INSERT INTO societies (
                    name, financial_year, workspace_dir,
                    opening_petty_cash_paise, approval_threshold_paise
                ) VALUES (?, ?, ?, ?, ?)
                ON CONFLICT(workspace_dir) DO UPDATE SET
                    name = excluded.name,
                    financial_year = excluded.financial_year,
                    opening_petty_cash_paise = excluded.opening_petty_cash_paise,
                    approval_threshold_paise = excluded.approval_threshold_paise
                """,
                (name, req.financial_year, str(ws_dir), opening_pc, threshold),
            )
            conn.commit()
            soc = conn.execute("SELECT * FROM societies WHERE workspace_dir = ?", (str(ws_dir),)).fetchone()
            saved_sigs = {
                r[0]
                for r in conn.execute(
                    "SELECT header_signature FROM bank_csv_profiles WHERE society_id = ?",
                    (soc["id"],),
                )
            }
            detected = _detect_workspace_files(ws_dir, saved_signatures=saved_sigs)
            return {
                "society_id": soc["id"],
                "society": dict(soc),
                "detected_files": detected,
                "created_folders": created_folders,
            }

    @app.get("/workspaces/{society_id}/pdf-passwords")
    def legacy_pdf_password_count(society_id: int):
        with db_lock:
            _get_society(society_id)
            count = conn.execute(
                "SELECT COUNT(*) FROM pdf_passwords WHERE society_id = ?", (society_id,)
            ).fetchone()[0]
            return {"legacy_count": count}

    @app.delete("/workspaces/{society_id}/pdf-passwords")
    def remove_legacy_pdf_passwords(society_id: int):
        with db_lock:
            _get_society(society_id)
            cursor = conn.execute("DELETE FROM pdf_passwords WHERE society_id = ?", (society_id,))
            conn.commit()
            return {"removed": cursor.rowcount}

    @app.post("/workspaces/{society_id}/import")
    def import_workspace(society_id: int, req: ImportRequest):
        with db_lock:
            soc = _get_society(society_id)
            fiscal_year = _fiscal_year_for(soc)
            if req.fy_start_year is not None and req.fy_start_year != fiscal_year.start_year:
                raise HTTPException(
                    status_code=400,
                    detail=(
                        f"Import FY start year {req.fy_start_year} does not match "
                        f"workspace financial year {soc['financial_year']}."
                    ),
                )
            ws_dir = _require_workspace_dir(soc)
            saved_sigs = {
                r[0]
                for r in conn.execute(
                    "SELECT header_signature FROM bank_csv_profiles WHERE society_id = ?",
                    (society_id,),
                )
            }
            detected = _detect_workspace_files(ws_dir, saved_signatures=saved_sigs)

            pdf_list = req.bank_pdf_paths if req.bank_pdf_paths else detected["bank_pdfs"]
            tracker_list = req.tracker_paths if req.tracker_paths else detected["trackers"]
            target_bills_dir = req.bills_dir if req.bills_dir is not None else detected["bills_dir"]

            bank_results = []
            unmapped_bank_files: list[dict[str, Any]] = []
            for stmt_str in pdf_list:
                try:
                    res, account_id = import_any_bank_statement(conn, society_id, Path(stmt_str))
                except (BalanceMismatchError, SharedBalanceMismatchError) as exc:
                    raise HTTPException(status_code=422, detail=str(exc)) from exc
                except UnrecognizedBankFormatError as exc:
                    unmapped_bank_files.append(
                        {
                            "file_path": exc.file_path,
                            "file_name": exc.file_name,
                            "header_signature": exc.header_signature,
                            "headers": exc.headers,
                            "sample_rows": exc.sample_rows,
                        }
                    )
                    continue
                except ValueError as exc:
                    raise HTTPException(status_code=400, detail=str(exc)) from exc
                bank_results.append(
                    {
                        "account_id": account_id,
                        "bank_name": res.account.bank_name,
                        "file": res.source_file,
                        "account_no": res.account.account_no,
                        "fund_type": res.account.fund_type,
                        "txns": len(res.transactions),
                        "opening_balance_paise": res.opening_balance_paise,
                        "closing_balance_paise": res.closing_balance_paise,
                        "balance_verified": res.balance_verified,
                        "variance_paise": res.variance_paise,
                    }
                )

            exp_imported = 0
            exp_updated = 0
            warnings = list(detected.get("warnings", []))
            for tr_str in tracker_list:
                tr_path = Path(tr_str)
                if _is_app_export_tracker(tr_path.name):
                    msg = (
                        f"Skipped '{tr_path.name}' (app-generated combined export). "
                        "Keep it in audit_output/consolidated/ — do not place it in register/."
                    )
                    if msg not in warnings:
                        warnings.append(msg)
                    continue
                s = import_expense_tracker(conn, society_id, tr_path)
                exp_imported += s.rows_imported
                exp_updated += s.rows_updated
            vouchers_added = 0
            vouchers_existing = 0
            skipped_unsupported = 0
            pw_required: list[str] = []
            unreadable_pdfs: list[str] = []
            if target_bills_dir:
                # Legacy saved passwords remain available until explicitly removed.
                known_pw = {
                    r[0]: r[1]
                    for r in conn.execute(
                        "SELECT file_name, password FROM pdf_passwords WHERE society_id = ?", (society_id,)
                    )
                }
                known_pw.update(session_pdf_passwords.get(society_id, {}))
                known_pw.update({k: v for k, v in req.pdf_passwords.items() if v and v.strip()})
                b_res = scan_bills_folder(
                    conn,
                    society_id,
                    Path(target_bills_dir),
                    fy_start_year=fiscal_year.start_year,
                    pdf_passwords=known_pw,
                )
                session_pdf_passwords.setdefault(society_id, {}).update(b_res.unlocked_passwords)
                conn.commit()
                vouchers_added = b_res.vouchers_added
                vouchers_existing = b_res.vouchers_existing
                skipped_unsupported = b_res.skipped_unsupported_files
                pw_required = b_res.password_required_files
                unreadable_pdfs = b_res.unreadable_files

            return {
                "bank_statements": bank_results,
                "unmapped_bank_files": unmapped_bank_files,
                "expense_rows_imported": exp_imported,
                "expense_rows_updated": exp_updated,
                "expense_tracker": tracker_sync_status(conn, society_id),
                "vouchers_added": vouchers_added,
                "vouchers_existing": vouchers_existing,
                "skipped_unsupported_files": skipped_unsupported,
                "password_required_files": pw_required,
                "unreadable_pdf_files": unreadable_pdfs,
                "warnings": warnings,
                "audit_scope": {
                    "financial_year": soc["financial_year"],
                    "start_date": fiscal_year.start_date.isoformat(),
                    "end_date": fiscal_year.end_date.isoformat(),
                    "out_of_scope": _out_of_scope_counts(society_id, fiscal_year),
                },
            }

    @app.post("/workspaces/{society_id}/bank-csv-profiles")
    def create_bank_csv_profile(society_id: int, req: BankCsvProfileRequest):
        with db_lock:
            _get_society(society_id)
            try:
                profile = save_bank_csv_profile(
                    conn,
                    society_id,
                    header_signature=req.header_signature,
                    bank_name=req.bank_name,
                    account_no=req.account_no,
                    fund_type=req.fund_type,
                    mapping=req.mapping,
                )
            except ValueError as exc:
                raise HTTPException(status_code=400, detail=str(exc)) from exc
            return {"status": "saved", "profile": profile}

    @app.post("/workspaces/{society_id}/accounts/{account_id}/fund-type")
    def update_account_fund_type(society_id: int, account_id: int, req: FundTypeRequest):
        with db_lock:
            soc = _get_society(society_id)
            fiscal_year = _fiscal_year_for(soc)
            ft = req.fund_type.upper()
            if ft not in {"CORPUS", "OPERATING"}:
                raise HTTPException(status_code=400, detail="fund_type must be CORPUS or OPERATING")
            updated = conn.execute(
                "UPDATE bank_accounts SET fund_type = ? WHERE id = ? AND society_id = ?",
                (ft, account_id, society_id),
            ).rowcount
            if updated == 0:
                raise HTTPException(status_code=404, detail="Bank account not found")
            conn.commit()
            # Refresh statutory Fund Separation & RWA controls for all months on this account
            months = [
                r[0]
                for r in conn.execute(
                    "SELECT DISTINCT month_key FROM bank_transactions WHERE account_id = ? ORDER BY month_key",
                    (account_id,),
                )
                if fiscal_year.contains_month(r[0])
            ]
            for mk in months:
                run_rwa_controls(conn, society_id, mk, soc["approval_threshold_paise"])
            return {"status": "updated", "fund_type": ft, "months_refreshed": months}

    @app.get("/workspaces/{society_id}/findings/summary")
    def findings_summary(society_id: int):
        """Control findings grouped by area across all in-scope months (recurring issues)."""
        rank = {"High": 3, "Medium": 2, "Low": 1}
        with db_lock:
            soc = _get_society(society_id)
            fiscal_year = _fiscal_year_for(soc)
            areas: dict[str, dict] = {}
            for r in conn.execute(
                "SELECT month_key, severity, area, impact_paise FROM audit_findings "
                "WHERE society_id = ? ORDER BY month_key, id",
                (society_id,),
            ):
                if not fiscal_year.contains_month(r["month_key"]):
                    continue
                a = areas.setdefault(
                    r["area"],
                    {"area": r["area"], "severity": r["severity"], "month_keys": [], "total_impact_paise": 0},
                )
                if rank.get(r["severity"], 0) > rank.get(a["severity"], 0):
                    a["severity"] = r["severity"]
                if r["month_key"] not in a["month_keys"]:
                    a["month_keys"].append(r["month_key"])
                if r["area"] == "Petty Cash Imprest":
                    # A carried balance: the same shortfall is reported every month until fixed
                    a["total_impact_paise"] = max(a["total_impact_paise"], int(r["impact_paise"]))
                else:
                    a["total_impact_paise"] += int(r["impact_paise"])
            items = []
            for a in areas.values():
                a["months"] = len(a["month_keys"])
                items.append(a)
            items.sort(key=lambda a: (-a["months"], -a["total_impact_paise"], a["area"]))
            return {"areas": items}

    @app.get("/workspaces/{society_id}/months")
    def list_months(society_id: int):
        with db_lock:
            soc = _get_society(society_id)
            fiscal_year = _fiscal_year_for(soc)
            month_set: set[str] = set()
            for r in conn.execute(
                """
                SELECT DISTINCT bt.month_key FROM bank_transactions bt
                JOIN bank_accounts ba ON ba.id = bt.account_id WHERE ba.society_id = ?
                """,
                (society_id,),
            ):
                month_set.add(r[0])
            for r in conn.execute(
                "SELECT DISTINCT month_key FROM expense_entries WHERE society_id = ?", (society_id,)
            ):
                month_set.add(r[0])
            for r in conn.execute(
                "SELECT DISTINCT month_key FROM vouchers WHERE society_id = ?", (society_id,)
            ):
                month_set.add(r[0])

            items = []
            for mk in sorted(m for m in month_set if fiscal_year.contains_month(m)):
                dr = conn.execute(
                    """
                    SELECT COUNT(*) as cnt, COALESCE(SUM(bt.debit_paise), 0) as total,
                           SUM(CASE WHEN bt.classification = 'UNMATCHED' THEN 1 ELSE 0 END) as unrec,
                           COALESCE(SUM(CASE WHEN bt.classification = 'UNMATCHED' THEN bt.debit_paise ELSE 0 END), 0) as unrec_paise
                    FROM bank_transactions bt
                    JOIN bank_accounts ba ON ba.id = bt.account_id
                    WHERE ba.society_id = ? AND bt.month_key = ? AND bt.debit_paise > 0
                    """,
                    (society_id, mk),
                ).fetchone()
                v_cnt = conn.execute(
                    "SELECT COUNT(*) FROM vouchers WHERE society_id = ? AND month_key = ?",
                    (society_id, mk),
                ).fetchone()[0]
                vouched_cnt = conn.execute(
                    "SELECT COUNT(DISTINCT voucher_id) FROM reconciliation_matches WHERE society_id = ? AND month_key = ? AND voucher_id IS NOT NULL",
                    (society_id, mk),
                ).fetchone()[0]
                f_cnt = conn.execute(
                    "SELECT COUNT(*) FROM audit_findings WHERE society_id = ? AND month_key = ?",
                    (society_id, mk),
                ).fetchone()[0]
                has_matches = conn.execute(
                    """
                    SELECT 1 FROM reconciliation_matches
                    WHERE society_id = ? AND month_key = ?
                      AND (bank_txn_id IS NOT NULL OR match_tier != 'MANUAL_OVERRIDE')
                    LIMIT 1
                    """,
                    (society_id, mk),
                ).fetchone() is not None
                reconciled = has_matches or (f_cnt > 0) or (int(dr["cnt"]) == 0)
                items.append(
                    {
                        "month_key": mk,
                        "bank_debits_count": int(dr["cnt"]),
                        "bank_debits_paise": int(dr["total"]),
                        "unrecorded_count": int(dr["unrec"] or 0),
                        "unrecorded_paise": int(dr["unrec_paise"] or 0),
                        "vouchers_count": int(v_cnt),
                        "vouched_count": int(vouched_cnt),
                        "findings_count": int(f_cnt),
                        "reconciled": reconciled,
                    }
                )
            return {"months": items}

    @app.post("/workspaces/{society_id}/reconcile-all")
    def run_reconcile_all(society_id: int):
        with db_lock:
            soc = _get_society(society_id)
            fiscal_year = _fiscal_year_for(soc)
            month_rows = conn.execute(
                """
                SELECT DISTINCT month_key FROM (
                    SELECT bt.month_key FROM bank_transactions bt
                    JOIN bank_accounts ba ON ba.id = bt.account_id WHERE ba.society_id = ?
                    UNION
                    SELECT month_key FROM expense_entries WHERE society_id = ?
                ) ORDER BY month_key
                """,
                (society_id, society_id),
            ).fetchall()
            months = [r[0] for r in month_rows if fiscal_year.contains_month(r[0])]
            results = [
                {"month_key": mk, "reconciliation": rec, "findings_count": 0}
                for mk, rec in zip(months, _reconcile_months(soc, months))
            ]
            for result in results:
                result["findings_count"] = len(_findings(society_id, result["month_key"]))
            return {"months_reconciled": months, "results": results}

    @app.post("/workspaces/{society_id}/months/{month_key}/reconcile")
    def run_month_reconcile(society_id: int, month_key: str):
        with db_lock:
            soc = _get_society(society_id)
            _require_in_scope_month(soc, month_key)
            rec = _reconcile_months(soc, [month_key])[0]
            return {"reconciliation": rec, "findings": _findings(society_id, month_key)}

    def _refresh_card_controls(soc: sqlite3.Row, months: set[str]) -> None:
        fiscal_year = _fiscal_year_for(soc)
        months.update(row[0] for row in conn.execute(
            """SELECT DISTINCT e.month_key FROM card_expense_links x
               JOIN expense_entries e ON e.id = x.expense_entry_id WHERE e.society_id = ?""",
            (soc["id"],),
        ))
        for month in sorted(month for month in months if fiscal_year.contains_month(month)):
            run_rwa_controls(conn, soc["id"], month, soc["approval_threshold_paise"], commit=False)

    @app.get("/workspaces/{society_id}/months/{month_key}/card-reconciliation")
    def card_reconciliation_month(society_id: int, month_key: str):
        with db_lock:
            soc = _get_society(society_id)
            _require_in_scope_month(soc, month_key)
            with conn:
                refresh_card_reconciliation(conn, society_id)
                _refresh_card_controls(soc, {month_key})
                return get_card_month(conn, society_id, month_key)

    @app.post("/workspaces/{society_id}/card-reconciliation/decisions")
    def card_reconciliation_decision(society_id: int, req: CardDecisionRequest):
        with db_lock:
            soc = _get_society(society_id)
            _require_in_scope_month(soc, req.month_key)
            try:
                with conn:
                    refresh_card_reconciliation(conn, society_id)
                    months = {req.month_key}
                    months.update(row[0] for row in conn.execute(
                        """SELECT DISTINCT e.month_key FROM card_expense_links x
                           JOIN expense_entries e ON e.id = x.expense_entry_id WHERE e.society_id = ?""",
                        (society_id,),
                    ))
                    set_card_decision(conn, society_id, req.action, req.target_id, req.linked_ids, req.note)
                    refresh_card_reconciliation(conn, society_id)
                    _refresh_card_controls(soc, months)
                    return get_card_month(conn, society_id, req.month_key)
            except CardNotFoundError as exc:
                raise HTTPException(status_code=404, detail=str(exc)) from exc
            except CardConflictError as exc:
                raise HTTPException(status_code=409, detail=str(exc)) from exc

    @app.get("/workspaces/{society_id}/months/{month_key}")
    def get_month_detail(society_id: int, month_key: str):
        with db_lock:
            soc = _get_society(society_id)
            _require_in_scope_month(soc, month_key)
            accounts = []
            for r in conn.execute("SELECT * FROM bank_accounts WHERE society_id = ?", (society_id,)):
                a = dict(r)
                m_sum = conn.execute(
                    """
                    SELECT COALESCE(SUM(debit_paise), 0) as m_dr, COALESCE(SUM(credit_paise), 0) as m_cr
                    FROM bank_transactions WHERE account_id = ? AND month_key = ?
                    """,
                    (a["id"], month_key),
                ).fetchone()
                a["month_debits_paise"] = int(m_sum["m_dr"])
                a["month_credits_paise"] = int(m_sum["m_cr"])
                accounts.append(a)
            unrecorded_debits = [
                dict(r)
                for r in conn.execute(
                    """
                    SELECT bt.*, ba.fund_type, ba.account_no
                    FROM bank_transactions bt
                    JOIN bank_accounts ba ON ba.id = bt.account_id
                    WHERE ba.society_id = ? AND bt.month_key = ?
                      AND bt.debit_paise > 0 AND bt.classification = 'UNMATCHED'
                    ORDER BY bt.txn_date, bt.id
                    """,
                    (society_id, month_key),
                )
            ]
            matched_rows = [
                dict(r)
                for r in conn.execute(
                    """
                    SELECT rm.id as match_id, rm.match_tier, rm.tds_paise, rm.status, rm.notes,
                           rm.voucher_id, v.voucher_code, v.file_name as voucher_file_name,
                           bt.id as bank_txn_id, bt.txn_date as bank_date, bt.txn_id,
                           bt.narration, bt.debit_paise, ba.fund_type,
                           ee.id as expense_entry_id, ee.month_key as expense_month_key,
                           ee.txn_date as expense_date, ee.source_row_no, ee.vendor_name,
                           ee.category, ee.description, ee.amount_paise, ee.approved_by,
                           ov.id as override_id
                    FROM reconciliation_matches rm
                    LEFT JOIN bank_transactions bt ON bt.id = rm.bank_txn_id
                    LEFT JOIN bank_accounts ba ON ba.id = bt.account_id
                    LEFT JOIN expense_entries ee ON ee.id = rm.expense_entry_id
                    LEFT JOIN vouchers v ON v.id = rm.voucher_id
                    LEFT JOIN monthly_overrides ov ON ov.society_id = rm.society_id
                        AND ov.target_type = 'BANK_TXN' AND ov.target_content_key = bt.content_key
                        AND rm.match_tier = 'MANUAL_OVERRIDE'
                    WHERE rm.society_id = ? AND rm.month_key = ?
                      AND rm.bank_txn_id IS NOT NULL
                    ORDER BY COALESCE(bt.txn_date, ee.txn_date), rm.id
                    """,
                    (society_id, month_key),
                )
            ]
            matched_exp_ids = {
                r[0]
                for r in conn.execute(
                    "SELECT expense_entry_id FROM reconciliation_matches WHERE society_id = ? AND expense_entry_id IS NOT NULL AND bank_txn_id IS NOT NULL",
                    (society_id,),
                )
            }
            unmatched_expenses = [
                dict(e)
                for e in conn.execute(
                    """
                    SELECT ee.*,
                           (SELECT rm.voucher_id FROM reconciliation_matches rm
                            WHERE rm.expense_entry_id = ee.id AND rm.voucher_id IS NOT NULL
                            ORDER BY rm.id DESC LIMIT 1) AS voucher_id,
                           (SELECT v.voucher_code FROM reconciliation_matches rm
                            JOIN vouchers v ON v.id = rm.voucher_id
                            WHERE rm.expense_entry_id = ee.id AND rm.voucher_id IS NOT NULL
                            ORDER BY rm.id DESC LIMIT 1) AS voucher_code,
                           (SELECT v.file_name FROM reconciliation_matches rm
                            JOIN vouchers v ON v.id = rm.voucher_id
                            WHERE rm.expense_entry_id = ee.id AND rm.voucher_id IS NOT NULL
                            ORDER BY rm.id DESC LIMIT 1) AS voucher_file_name
                    FROM expense_entries ee
                    WHERE ee.society_id = ? AND ee.month_key = ? AND ee.is_non_expense_transfer = 0
                    ORDER BY ee.txn_date, ee.source_row_no
                    """,
                    (society_id, month_key),
                )
                if e["id"] not in matched_exp_ids
            ]
            for debit in unrecorded_debits:
                debit["near_match_hint"] = near_split_hint(debit, unmatched_expenses)
            card_items = [
                dict(i)
                for i in conn.execute(
                    "SELECT txn_date, merchant, amount_paise FROM credit_card_items WHERE society_id = ?",
                    (society_id,),
                )
            ]
            for e in unmatched_expenses:
                if "credit" not in (e.get("payment_method") or "").lower():
                    continue
                e["card_statement_loaded"] = bool(card_items)
                e["card_candidates"] = [
                    i for i in card_items
                    if i["amount_paise"] == e["amount_paise"]
                    and abs((_date.fromisoformat(i["txn_date"]) - _date.fromisoformat(e["txn_date"])).days) <= 7
                ]
            vouchers = _voucher_rows(society_id, month_key)
            voucher_by_id = {int(v["id"]): v for v in vouchers}
            confirmed_pairs = _confirmed_receipt_pairs(society_id)
            for row in matched_rows:
                row["receipt_review_status"] = (
                    "unlinked" if not row["voucher_id"] or not row["expense_entry_id"]
                    else "verified" if (row["expense_entry_id"], row["voucher_id"]) in confirmed_pairs
                    else "suggested"
                )
                voucher = voucher_by_id.get(row["voucher_id"])
                if voucher:
                    row["voucher_ocr_amount_paise"] = int(voucher["ocr_amount_paise"])
                    row["voucher_linked_paise"] = int(voucher["linked_paise"])
            for row in unmatched_expenses:
                row["receipt_review_status"] = (
                    "unlinked" if not row["voucher_id"]
                    else "verified" if (row["id"], row["voucher_id"]) in confirmed_pairs
                    else "suggested"
                )
                voucher = voucher_by_id.get(row["voucher_id"])
                if voucher:
                    row["voucher_ocr_amount_paise"] = int(voucher["ocr_amount_paise"])
                    row["voucher_linked_paise"] = int(voucher["linked_paise"])
            findings = [
                dict(f)
                for f in conn.execute(
                    "SELECT * FROM audit_findings WHERE society_id = ? AND month_key = ? ORDER BY id",
                    (society_id, month_key),
                )
            ]
            for f in findings:
                f.update(remediation_for(f["area"]))
                if f["area"] == "Approval Control":
                    f["target_tab"] = _approval_tab(
                        soc,
                        month_key,
                        {e["id"] for e in unmatched_expenses},
                        {r["expense_entry_id"] for r in matched_rows},
                    )

            # Build Indian RWA Bridges summary (Credit Card, Petty Cash, TDS)
            cc_bank = conn.execute(
                """
                SELECT COALESCE(SUM(bt.debit_paise), 0)
                FROM bank_transactions bt JOIN bank_accounts ba ON ba.id = bt.account_id
                WHERE ba.society_id = ? AND bt.month_key = ? AND bt.classification = 'CC_BILL_PAYMENT'
                """,
                (society_id, month_key),
            ).fetchone()[0]
            cc_reg = conn.execute(
                """
                SELECT COALESCE(SUM(amount_paise), 0) FROM expense_entries
                WHERE society_id = ? AND month_key = ? AND is_non_expense_transfer = 0
                  AND LOWER(payment_method) LIKE '%credit%'
                """,
                (society_id, month_key),
            ).fetchone()[0]
            pc_wd = conn.execute(
                """
                SELECT COALESCE(SUM(bt.debit_paise), 0)
                FROM bank_transactions bt JOIN bank_accounts ba ON ba.id = bt.account_id
                WHERE ba.society_id = ? AND bt.month_key = ? AND bt.classification = 'PETTY_CASH_WITHDRAWAL'
                """,
                (society_id, month_key),
            ).fetchone()[0]
            pc_exp = conn.execute(
                """
                SELECT COALESCE(SUM(amount_paise), 0) FROM expense_entries
                WHERE society_id = ? AND month_key = ? AND is_non_expense_transfer = 0
                  AND LOWER(payment_method) LIKE '%cash%'
                """,
                (society_id, month_key),
            ).fetchone()[0]
            prior_wd = conn.execute(
                """
                SELECT COALESCE(SUM(bt.debit_paise), 0)
                FROM bank_transactions bt JOIN bank_accounts ba ON ba.id = bt.account_id
                WHERE ba.society_id = ? AND bt.month_key < ? AND bt.classification = 'PETTY_CASH_WITHDRAWAL'
                """,
                (society_id, month_key),
            ).fetchone()[0]
            prior_ce = conn.execute(
                """
                SELECT COALESCE(SUM(amount_paise), 0) FROM expense_entries
                WHERE society_id = ? AND month_key < ? AND is_non_expense_transfer = 0
                  AND LOWER(payment_method) LIKE '%cash%'
                """,
                (society_id, month_key),
            ).fetchone()[0]
            pc_open = int(soc["opening_petty_cash_paise"]) + int(prior_wd) - int(prior_ce)
            tds_ded = conn.execute(
                "SELECT COALESCE(SUM(tds_paise), 0) FROM reconciliation_matches WHERE society_id = ? AND month_key = ?",
                (society_id, month_key),
            ).fetchone()[0]
            tds_chal = conn.execute(
                """
                SELECT COALESCE(SUM(bt.debit_paise), 0)
                FROM bank_transactions bt JOIN bank_accounts ba ON ba.id = bt.account_id
                WHERE ba.society_id = ? AND bt.month_key = ? AND bt.classification = 'TDS_CHALLAN'
                """,
                (society_id, month_key),
            ).fetchone()[0]

            return {
                "month_key": month_key,
                "accounts": accounts,
                "matched": matched_rows,
                "unrecorded_debits": unrecorded_debits,
                "unmatched_expenses": unmatched_expenses,
                "vouchers": vouchers,
                "findings": findings,
                "bridges": {
                    "cc_bill_payments_paise": int(cc_bank),
                    "cc_register_swipes_paise": int(cc_reg),
                    "cc_variance_paise": int(cc_bank) - int(cc_reg),
                    "petty_cash_opening_paise": pc_open,
                    "petty_cash_withdrawals_paise": int(pc_wd),
                    "petty_cash_expenses_paise": int(pc_exp),
                    "petty_cash_closing_paise": pc_open + int(pc_wd) - int(pc_exp),
                    "tds_deducted_paise": int(tds_ded),
                    "tds_challans_paise": int(tds_chal),
                },
            }

    @app.get("/workspaces/{society_id}/vouchers")
    def list_fy_vouchers(society_id: int, scope: str = Query("fy")):
        with db_lock:
            _get_society(society_id)
            if scope != "fy":
                raise HTTPException(status_code=400, detail="Voucher scope must be 'fy'.")
            return _voucher_rows(society_id)

    @app.post("/workspaces/{society_id}/overrides")
    def save_override(society_id: int, req: OverrideRequest):
        with db_lock:
            soc = _get_society(society_id)
            fiscal_year = _require_in_scope_month(soc, req.month_key)
            if req.target_type == "BANK_TXN":
                target = conn.execute(
                    """
                    SELECT bt.month_key
                    FROM bank_transactions bt
                    JOIN bank_accounts ba ON ba.id = bt.account_id
                    WHERE bt.id = ? AND ba.society_id = ?
                    """,
                    (req.target_id, society_id),
                ).fetchone()
            elif req.target_type in {"EXPENSE_VOUCHER", "EXPENSE_ENTRY"}:
                target = conn.execute(
                    "SELECT month_key FROM expense_entries WHERE id = ? AND society_id = ?",
                    (req.target_id, society_id),
                ).fetchone()
            else:
                target = None
            if not target:
                raise HTTPException(status_code=404, detail="Override target not found")
            if not fiscal_year.contains_month(target["month_key"]):
                raise HTTPException(
                    status_code=400,
                    detail="Override target is outside the selected financial year.",
                )

            if req.linked_id is not None:
                linked = None
                if req.target_type == "EXPENSE_VOUCHER":
                    linked = conn.execute(
                        "SELECT month_key FROM vouchers WHERE id = ? AND society_id = ?",
                        (req.linked_id, society_id),
                    ).fetchone()
                elif req.target_type == "BANK_TXN":
                    linked = conn.execute(
                        "SELECT month_key FROM expense_entries WHERE id = ? AND society_id = ?",
                        (req.linked_id, society_id),
                    ).fetchone()
                    if not linked:
                        linked = conn.execute(
                            "SELECT month_key FROM vouchers WHERE id = ? AND society_id = ?",
                            (req.linked_id, society_id),
                        ).fetchone()
                if req.target_type in {"BANK_TXN", "EXPENSE_VOUCHER"} and not linked:
                    raise HTTPException(status_code=404, detail="Override link not found")
                if linked and not fiscal_year.contains_month(linked["month_key"]):
                    raise HTTPException(
                        status_code=400,
                        detail="Override link is outside the selected financial year.",
                    )
            if req.target_type == "EXPENSE_VOUCHER" and req.linked_id is not None and req.preserve_existing_receipt:
                existing = conn.execute(
                    "SELECT 1 FROM reconciliation_matches "
                    "WHERE society_id = ? AND expense_entry_id = ? AND voucher_id IS NOT NULL "
                    "AND voucher_id != ? LIMIT 1",
                    (society_id, req.target_id, req.linked_id),
                ).fetchone()
                if existing:
                    raise HTTPException(
                        status_code=409,
                        detail="This payment already has a receipt. Refresh and review it before linking.",
                    )
            try:
                ov_id = apply_override(
                    conn,
                    society_id,
                    req.month_key,
                    req.target_type,
                    req.target_id,
                    req.resolution_type,
                    req.note,
                    linked_id=req.linked_id,
                    resolved_by=req.resolved_by,
                    verify_receipt=req.verify_receipt,
                )
            except ValueError as exc:
                raise HTTPException(status_code=400, detail=str(exc)) from exc
            if req.target_type == "EXPENSE_VOUCHER":
                _refresh_receipt_findings(soc, req.target_id)
            return {"override_id": ov_id, "status": "saved"}

    @app.delete("/workspaces/{society_id}/overrides/{override_id}")
    def remove_override(society_id: int, override_id: int):
        with db_lock:
            soc = _get_society(society_id)
            override = conn.execute(
                "SELECT month_key FROM monthly_overrides WHERE id = ? AND society_id = ?",
                (override_id, society_id),
            ).fetchone()
            if not override:
                raise HTTPException(status_code=404, detail=f"Override id={override_id} not found")
            _require_in_scope_month(soc, override["month_key"])
            try:
                mk = delete_override(conn, society_id, override_id)
            except ValueError as exc:
                raise HTTPException(status_code=404, detail=str(exc)) from exc
            _reconcile_months(soc, [mk])
            return {"status": "reverted", "month_key": mk}

    @app.post("/workspaces/{society_id}/receipt-reviews")
    def confirm_receipt_review(society_id: int, req: ReceiptReviewRequest):
        with db_lock:
            soc = _get_society(society_id)
            expense = conn.execute(
                "SELECT content_key, month_key FROM expense_entries WHERE id = ? AND society_id = ?",
                (req.expense_entry_id, society_id),
            ).fetchone()
            voucher = conn.execute(
                "SELECT file_hash, month_key FROM vouchers WHERE id = ? AND society_id = ?",
                (req.voucher_id, society_id),
            ).fetchone()
            if not expense or not voucher:
                raise HTTPException(status_code=404, detail="Expense or receipt not found")
            _require_in_scope_month(soc, expense["month_key"])
            _require_in_scope_month(soc, voucher["month_key"])
            current = conn.execute(
                """
                SELECT voucher_id FROM reconciliation_matches
                WHERE society_id = ? AND expense_entry_id = ? AND voucher_id IS NOT NULL
                ORDER BY id DESC LIMIT 1
                """,
                (society_id, req.expense_entry_id),
            ).fetchone()
            if not current or current["voucher_id"] != req.voucher_id:
                raise HTTPException(status_code=409, detail="Receipt link has changed; reload and review it again")
            conn.execute(
                """
                INSERT INTO receipt_reviews (society_id, expense_content_key, voucher_file_hash)
                VALUES (?, ?, ?)
                ON CONFLICT(society_id, expense_content_key) DO UPDATE SET
                    voucher_file_hash = excluded.voucher_file_hash,
                    confirmed_at = datetime('now')
                """,
                (society_id, expense["content_key"], voucher["file_hash"]),
            )
            conn.commit()
            _refresh_receipt_findings(soc, req.expense_entry_id)
            return {"status": "verified"}

    @app.post("/workspaces/{society_id}/vouchers/unlink")
    def unlink_expense_voucher(society_id: int, req: UnlinkVoucherRequest):
        with db_lock:
            soc = _get_society(society_id)
            expense = conn.execute(
                "SELECT month_key FROM expense_entries WHERE id = ? AND society_id = ?",
                (req.expense_entry_id, society_id),
            ).fetchone()
            if expense:
                _require_in_scope_month(soc, expense["month_key"])
            try:
                unlink_voucher(conn, society_id, req.expense_entry_id)
            except ValueError as exc:
                raise HTTPException(status_code=404, detail=str(exc)) from exc
            _refresh_receipt_findings(soc, req.expense_entry_id)
            return {"status": "unlinked"}

    @app.post("/workspaces/{society_id}/vouchers/{voucher_id}/reread")
    def reread_voucher(society_id: int, voucher_id: int):
        with db_lock:
            soc = _get_society(society_id)
            voucher = conn.execute(
                "SELECT * FROM vouchers WHERE id = ? AND society_id = ?",
                (voucher_id, society_id),
            ).fetchone()
            if not voucher:
                raise HTTPException(status_code=404, detail="Voucher not found")
            _require_in_scope_month(soc, voucher["month_key"])
            if voucher["ocr_confidence"] == "MANUAL":
                return {"outcome": "manual_preserved", "voucher": dict(voucher)}
            if voucher["ocr_confidence"] == "PASSWORD_REQUIRED":
                raise HTTPException(status_code=423, detail="Unlock this PDF before re-reading it")
            path = Path(voucher["file_path"])
            if not path.is_file():
                raise HTTPException(status_code=404, detail="Voucher file missing on disk")
            ext = path.suffix.lower()
            if ext not in {".jpg", ".jpeg", ".png", ".webp", ".pdf"}:
                raise HTTPException(status_code=400, detail="Unsupported voucher file type")
            password = None
            if ext == ".pdf":
                password = session_pdf_passwords.get(society_id, {}).get(voucher["file_hash"])
                hints = extract_pdf_hints(path, password=password)
                if hints.get("password_required"):
                    raise HTTPException(status_code=423, detail="Unlock this PDF before re-reading it")
                if hints.get("error"):
                    raise HTTPException(status_code=422, detail="PDF is damaged or unsupported")
            if not ocr_available():
                return {"outcome": "ocr_unavailable", "voucher": dict(voucher)}
            try:
                result = ocr_pdf_first_page(path, password=password, raise_on_error=True) if ext == ".pdf" else ocr_image(path)
            except OcrPdfReadError as exc:
                raise HTTPException(status_code=422, detail="PDF could not be rendered for OCR") from exc
            if result is None:
                return {"outcome": "ambiguous", "voucher": dict(voucher)}
            conn.execute(
                """
                UPDATE vouchers SET ocr_raw_text = ?, ocr_invoice_no = ?, ocr_amount_paise = ?,
                    ocr_vendor = ?, ocr_date = ?, ocr_confidence = ?
                WHERE id = ? AND society_id = ?
                """,
                (
                    result.raw_text, result.invoice_no, result.amount_paise, result.vendor, result.txn_date,
                    "SCANNED_PDF_OCR" if ext == ".pdf" else "IMAGE_OCR", voucher_id, society_id,
                ),
            )
            conn.commit()
            refresh_shared_bill_findings(conn, society_id)
            refreshed = conn.execute("SELECT * FROM vouchers WHERE id = ?", (voucher_id,)).fetchone()
            return {"outcome": "updated" if result.amount_paise else "ambiguous", "voucher": dict(refreshed)}

    @app.patch("/workspaces/{society_id}/vouchers/{voucher_id}")
    def correct_voucher(society_id: int, voucher_id: int, req: VoucherCorrectionRequest):
        """Record what a person read off a bill. Locks the voucher (MANUAL) against re-scan overwrites."""
        with db_lock:
            soc = _get_society(society_id)
            v = conn.execute(
                "SELECT month_key FROM vouchers WHERE id = ? AND society_id = ?",
                (voucher_id, society_id),
            ).fetchone()
            if not v:
                raise HTTPException(status_code=404, detail="Voucher not found")
            _require_in_scope_month(soc, v["month_key"])

            sets: list[str] = []
            params: list[Any] = []
            if req.amount_inr is not None:
                try:
                    paise = entered_paise(req.amount_inr)
                except (ValueError, ArithmeticError) as exc:
                    raise HTTPException(status_code=400, detail="Amount is not a valid number.") from exc
                if paise < 0 or paise > MAX_PLAUSIBLE_PAISE:
                    raise HTTPException(status_code=400, detail="Amount is out of range.")
                sets.append("ocr_amount_paise = ?")
                params.append(paise)
            if req.vendor is not None:
                sets.append("ocr_vendor = ?")
                params.append(req.vendor.strip()[:120])
            if req.date is not None:
                d = req.date.strip()
                if d:
                    try:
                        d = _date.fromisoformat(d).isoformat()
                    except ValueError as exc:
                        raise HTTPException(status_code=400, detail="Date must be YYYY-MM-DD.") from exc
                sets.append("ocr_date = ?")
                params.append(d)
            if not sets:
                raise HTTPException(status_code=400, detail="Nothing to correct.")
            verified_details = int(
                req.amount_inr is not None and paise > 0
                and req.vendor is not None and bool(req.vendor.strip())
                and req.date is not None and bool(req.date.strip())
            )
            conn.execute(
                f"UPDATE vouchers SET {', '.join(sets)}, ocr_confidence = 'MANUAL', card_manual_details_verified = ? "
                "WHERE id = ? AND society_id = ?",
                (*params, verified_details, voucher_id, society_id),
            )
            conn.commit()
            # A corrected amount/vendor can unlock an auto-match: re-reconcile just this month
            _reconcile_months(soc, [v["month_key"]])
            row = conn.execute(
                "SELECT id, ocr_amount_paise, ocr_vendor, ocr_date, ocr_confidence FROM vouchers WHERE id = ?",
                (voucher_id,),
            ).fetchone()
            return {"status": "corrected", "voucher": dict(row)}

    @app.get("/workspaces/{society_id}/vouchers/{voucher_id}/file")
    def get_voucher_file(society_id: int, voucher_id: int):
        with db_lock:
            soc = _get_society(society_id)
            v = conn.execute(
                "SELECT file_path, file_name, file_hash, month_key FROM vouchers WHERE id = ? AND society_id = ?",
                (voucher_id, society_id),
            ).fetchone()
            if not v:
                raise HTTPException(status_code=404, detail="Voucher not found")
            _require_in_scope_month(soc, v["month_key"])
            fpath = Path(v["file_path"]).resolve()
            if fpath.suffix.lower() not in {".jpg", ".jpeg", ".png", ".webp", ".pdf"}:
                raise HTTPException(status_code=403, detail="Unsupported voucher file type")
            if not fpath.is_file():
                raise HTTPException(status_code=404, detail="Voucher file missing on disk")
            if _sha256_file(fpath) != v["file_hash"]:
                raise HTTPException(status_code=409, detail="Receipt file changed; refresh the workspace and review it again")
            return FileResponse(fpath, filename=v["file_name"], content_disposition_type="inline")

    @app.post("/workspaces/{society_id}/export")
    def export_pack(society_id: int, req: ExportRequest):
        with db_lock:
            soc = _get_society(society_id)
            fiscal_year = _fiscal_year_for(soc)
            months = req.months
            if not months:
                months = [
                    r[0]
                    for r in conn.execute(
                        """
                        SELECT DISTINCT bt.month_key FROM bank_transactions bt
                        JOIN bank_accounts ba ON ba.id = bt.account_id
                        WHERE ba.society_id = ? ORDER BY bt.month_key
                        """,
                        (society_id,),
                    )
                    if fiscal_year.contains_month(r[0])
                ]
            for month_key in months:
                _require_in_scope_month(soc, month_key)
            ledger_months = {
                r[0]
                for r in conn.execute(
                    """
                    SELECT bt.month_key FROM bank_transactions bt
                    JOIN bank_accounts ba ON ba.id = bt.account_id WHERE ba.society_id = ?
                    UNION
                    SELECT month_key FROM expense_entries WHERE society_id = ?
                    """,
                    (society_id, society_id),
                )
            }
            # A month holding nothing but a stray bill must not stretch the audit period
            months = [mk for mk in months if mk in ledger_months] or months
            out_dir = _require_workspace_dir(soc) / "audit_output" / "consolidated"
            # Auto-reconcile any month that has not been reconciled yet (fixes F3!)
            stale = [
                mk for mk in months
                if conn.execute(
                    """
                    SELECT 1 FROM reconciliation_matches
                    WHERE society_id = ? AND month_key = ?
                      AND (bank_txn_id IS NOT NULL OR match_tier != 'MANUAL_OVERRIDE')
                    LIMIT 1
                    """,
                    (society_id, mk),
                ).fetchone() is None
            ]
            if stale:
                _reconcile_months(soc, stale)
            refresh_card_reconciliation(conn, society_id)
            stitched = stitch_period(conn, society_id, months)
            safe_fy = soc["financial_year"].replace(" ", "_").replace("/", "-")
            xlsx_name = f"Statutory_Audit_Pack_{safe_fy}.xlsx"
            md_name = f"Statutory_Audit_Report_{safe_fy}.md"
            licensed, _ = _licence_status(soc)
            xlsx_path = export_excel_audit_pack(conn, society_id, months, out_dir / xlsx_name, draft=not licensed)
            md_path = export_markdown_report(conn, society_id, months, out_dir / md_name, draft=not licensed)
            return {
                "licensed": licensed,
                "stitched": stitched,
                "excel_path": str(xlsx_path),
                "report_path": str(md_path),
                "excel_filename": xlsx_name,
                "report_filename": md_name,
                "report_markdown": md_path.read_text(encoding="utf-8"),
                "output_dir": str(out_dir),
            }

    @app.post("/workspaces/{society_id}/agm-budget-insights")
    def export_agm_budget_insights(society_id: int):
        with db_lock:
            soc = _get_society(society_id)
            analysis = build_agm_budget_analysis(conn, society_id)
            out_dir = _require_workspace_dir(soc) / "audit_output" / "consolidated"
            safe_fy = soc["financial_year"].replace(" ", "_").replace("/", "-")
            excel_name = f"AGM_Budget_Insights_{safe_fy}.xlsx"
            report_name = f"AGM_Budget_Insights_{safe_fy}.md"
            excel_path = export_agm_budget_workbook(analysis, out_dir / excel_name)
            report_path = export_agm_budget_markdown(analysis, out_dir / report_name)
            return {
                "analysis": analysis,
                "excel_path": str(excel_path),
                "report_path": str(report_path),
                "excel_filename": excel_name,
                "report_filename": report_name,
                "report_markdown": report_path.read_text(encoding="utf-8"),
                "output_dir": str(out_dir),
            }

    @app.get("/workspaces/{society_id}/exports/{filename}")
    def download_export_file(society_id: int, filename: str):
        with db_lock:
            soc = _get_society(society_id)
            out_dir = (Path(soc["workspace_dir"]) / "audit_output" / "consolidated").resolve()
            target = (out_dir / Path(filename).name).resolve()
            try:
                target.relative_to(out_dir)
            except ValueError:
                raise HTTPException(status_code=403, detail="Invalid export path")
            if not target.is_file():
                raise HTTPException(status_code=404, detail="Export file not found")
            return FileResponse(target, filename=target.name)

    @app.get("/workspaces/{society_id}/expenses")
    def list_expenses(
        society_id: int,
        month_key: str | None = None,
        source: str | None = None,
    ):
        with db_lock:
            soc = _get_society(society_id)
            fiscal_year = _fiscal_year_for(soc)
            if month_key and not fiscal_year.contains_month(month_key):
                raise HTTPException(
                    status_code=400,
                    detail=f"Month {month_key!r} is outside {soc['financial_year']}.",
                )
            clauses = ["ee.society_id = ?"]
            params: list[Any] = [
                society_id,
                fiscal_year.start_date.isoformat(),
                fiscal_year.end_date_exclusive.isoformat(),
            ]
            clauses.extend(["ee.txn_date >= ?", "ee.txn_date < ?"])
            if month_key:
                clauses.append("ee.month_key = ?")
                params.append(month_key)
            if source:
                clauses.append("ee.source = ?")
                params.append(source)
            where_sql = " AND ".join(clauses)
            rows = [
                dict(r)
                for r in conn.execute(
                    f"""
                    SELECT ee.*,
                           (SELECT ea.agreed_total_paise FROM expense_advances ea
                            WHERE ea.expense_entry_id = ee.id) AS agreed_total_paise,
                           (SELECT rm.voucher_id FROM reconciliation_matches rm
                            WHERE rm.expense_entry_id = ee.id AND rm.voucher_id IS NOT NULL
                            ORDER BY rm.id DESC LIMIT 1) AS voucher_id,
                           (SELECT v.voucher_code FROM reconciliation_matches rm
                            JOIN vouchers v ON v.id = rm.voucher_id
                            WHERE rm.expense_entry_id = ee.id AND rm.voucher_id IS NOT NULL
                            ORDER BY rm.id DESC LIMIT 1) AS voucher_code,
                           (SELECT v.file_name FROM reconciliation_matches rm
                            JOIN vouchers v ON v.id = rm.voucher_id
                            WHERE rm.expense_entry_id = ee.id AND rm.voucher_id IS NOT NULL
                            ORDER BY rm.id DESC LIMIT 1) AS voucher_file_name,
                           (SELECT v.file_path FROM reconciliation_matches rm
                            JOIN vouchers v ON v.id = rm.voucher_id
                            WHERE rm.expense_entry_id = ee.id AND rm.voucher_id IS NOT NULL
                            ORDER BY rm.id DESC LIMIT 1) AS voucher_file_path
                    FROM expense_entries ee
                    WHERE {where_sql}
                    ORDER BY ee.txn_date DESC, ee.id DESC
                    """,
                    params,
                )
            ]
            confirmed_pairs = _confirmed_receipt_pairs(society_id)
            for row in rows:
                row["receipt_review_status"] = (
                    "unlinked" if not row["voucher_id"]
                    else "verified" if (row["id"], row["voucher_id"]) in confirmed_pairs
                    else "suggested"
                )
            source_counts = {
                r["source"]: int(r["cnt"])
                for r in conn.execute(
                    """
                    SELECT source, COUNT(*) AS cnt
                    FROM expense_entries
                    WHERE society_id = ? AND txn_date >= ? AND txn_date < ?
                    GROUP BY source
                    """,
                    (
                        society_id,
                        fiscal_year.start_date.isoformat(),
                        fiscal_year.end_date_exclusive.isoformat(),
                    ),
                )
            }
            return {
                "expenses": rows,
                "categories": DEFAULT_RWA_CATEGORIES,
                "approval_threshold_paise": int(soc["approval_threshold_paise"]),
                "tracker_sync": tracker_sync_status(conn, society_id),
                "financial_year": soc["financial_year"],
                "fy_start_date": fiscal_year.start_date.isoformat(),
                "fy_end_date": fiscal_year.end_date.isoformat(),
                "imported_count": sum(
                    cnt for src, cnt in source_counts.items() if src != "APP_LOGGED"
                ),
                "app_logged_count": source_counts.get("APP_LOGGED", 0),
            }

    @app.post("/workspaces/{society_id}/expenses")
    def create_expense(
        society_id: int,
        txn_date: str = Form(...),
        category: str = Form(...),
        subcategory: str = Form(""),
        description: str = Form(""),
        amount_inr: str = Form(...),
        payment_method: str = Form("UPI"),
        vendor_name: str = Form(""),
        receipt_no: str = Form(""),
        approved_by: str = Form(""),
        notes: str = Form(""),
        is_advance: bool = Form(False),
        agreed_total_inr: str = Form(""),
        receipt: UploadFile | None = File(default=None),
    ):
        with db_lock:
            soc = _get_society(society_id)
            _require_workspace_dir(soc)
            receipt_bytes: bytes | None = None
            receipt_filename: str | None = None
            if receipt is not None and receipt.filename:
                receipt_bytes = receipt.file.read()
                receipt_filename = receipt.filename
            try:
                result = log_expense(
                    conn,
                    society_id,
                    {
                        "txn_date": txn_date,
                        "category": category,
                        "subcategory": subcategory,
                        "description": description,
                        "amount_inr": amount_inr,
                        "payment_method": payment_method,
                        "vendor_name": vendor_name,
                        "receipt_no": receipt_no,
                        "approved_by": approved_by,
                        "notes": notes,
                        "is_advance": is_advance,
                        "agreed_total_inr": agreed_total_inr,
                    },
                    receipt_bytes=receipt_bytes,
                    receipt_filename=receipt_filename,
                    commit=False,
                )
                enqueue_tracker_export(conn, society_id)
                conn.commit()
            except ValueError as exc:
                conn.rollback()
                raise HTTPException(status_code=400, detail=str(exc)) from exc
            mk = result["expense"]["month_key"]
            _reconcile_months(soc, [mk])
            result["tracker_sync"] = sync_pending_tracker_writes(conn, society_id)
            return result

    @app.put("/workspaces/{society_id}/expenses/{expense_id}")
    def edit_expense(society_id: int, expense_id: int, req: ExpenseUpdateRequest):
        with db_lock:
            soc = _get_society(society_id)
            _require_workspace_dir(soc)
            fiscal_year = _fiscal_year_for(soc)
            old_row = conn.execute(
                "SELECT month_key FROM expense_entries WHERE id = ? AND society_id = ?",
                (expense_id, society_id),
            ).fetchone()
            old_mk = old_row["month_key"] if old_row else None
            payload = {k: v for k, v in req.model_dump().items() if v is not None}
            try:
                updated = update_logged_expense(
                    conn, society_id, expense_id, payload, commit=False
                )
                enqueue_tracker_export(conn, society_id)
                conn.commit()
            except LookupError as exc:
                conn.rollback()
                raise HTTPException(status_code=404, detail=str(exc)) from exc
            except ValueError as exc:
                conn.rollback()
                raise HTTPException(status_code=400, detail=str(exc)) from exc
            _reconcile_months(soc, sorted(
                {m for m in (old_mk, updated["month_key"]) if m and fiscal_year.contains_month(m)}
            ))
            return {
                "expense": updated,
                "tracker_sync": sync_pending_tracker_writes(conn, society_id),
            }

    @app.post("/workspaces/{society_id}/expenses/{expense_id}/receipt")
    def attach_expense_receipt(
        society_id: int,
        expense_id: int,
        receipt: UploadFile = File(...),
    ):
        with db_lock:
            soc = _get_society(society_id)
            _require_workspace_dir(soc)
            if not receipt.filename:
                raise HTTPException(status_code=400, detail="Choose a receipt file to attach.")
            receipt_bytes = receipt.file.read()
            try:
                result = attach_logged_expense_receipt(
                    conn,
                    society_id,
                    expense_id,
                    receipt_bytes,
                    receipt.filename,
                    commit=False,
                )
            except LookupError as exc:
                conn.rollback()
                raise HTTPException(status_code=404, detail=str(exc)) from exc
            except ValueError as exc:
                conn.rollback()
                raise HTTPException(status_code=400, detail=str(exc)) from exc
            enqueue_tracker_export(conn, society_id)
            conn.commit()
            month_key = result["expense"]["month_key"]
            _reconcile_months(soc, [month_key])
            result["tracker_sync"] = sync_pending_tracker_writes(conn, society_id)
            return result

    @app.delete("/workspaces/{society_id}/expenses/{expense_id}")
    def remove_expense(society_id: int, expense_id: int):
        with db_lock:
            soc = _get_society(society_id)
            _require_workspace_dir(soc)
            old_row = conn.execute(
                "SELECT month_key FROM expense_entries WHERE id = ? AND society_id = ?",
                (expense_id, society_id),
            ).fetchone()
            old_mk = old_row["month_key"] if old_row else None
            if old_mk:
                _require_in_scope_month(soc, old_mk)
            try:
                delete_logged_expense(
                    conn, society_id, expense_id, commit=False
                )
                enqueue_tracker_export(conn, society_id)
                conn.commit()
            except LookupError as exc:
                conn.rollback()
                raise HTTPException(status_code=404, detail=str(exc)) from exc
            except ValueError as exc:
                conn.rollback()
                raise HTTPException(status_code=400, detail=str(exc)) from exc
            if old_mk:
                _reconcile_months(soc, [old_mk])
            return {
                "status": "deleted",
                "expense_id": expense_id,
                "tracker_sync": sync_pending_tracker_writes(conn, society_id),
            }

    @app.post("/workspaces/{society_id}/expenses/sync-tracker")
    def retry_expense_tracker_sync(society_id: int):
        with db_lock:
            _require_workspace_dir(_get_society(society_id))
            return sync_pending_tracker_writes(conn, society_id)

    @app.post("/workspaces/{society_id}/expenses/export-xlsx")
    def export_expenses_xlsx(society_id: int):
        with db_lock:
            _require_workspace_dir(_get_society(society_id))
            enqueue_tracker_export(conn, society_id)
            conn.commit()
            sync_status = sync_pending_tracker_writes(conn, society_id)
            if sync_status["pending_count"] > 0:
                raise HTTPException(
                    status_code=503,
                    detail=sync_status["last_error"] or "Excel register export is still pending.",
                )
            out_path = Path(sync_status["output_path"])
            return {
                "excel_path": str(out_path),
                "filename": out_path.name,
                "output_dir": str(out_path.parent),
                "tracker_sync": sync_status,
            }

    @app.get("/workspaces/{society_id}/gdrive/status")
    def gdrive_status(society_id: int):
        with db_lock:
            return _gdrive_status_payload(society_id)

    @app.post("/workspaces/{society_id}/gdrive/config")
    def gdrive_save_config(society_id: int, req: GDriveConfigRequest):
        with db_lock:
            _get_society(society_id)
            if req.folder_url is not None:
                raw_url = req.folder_url.strip()
                if raw_url:
                    try:
                        fid = extract_drive_folder_id(raw_url)
                    except ValueError as exc:
                        raise HTTPException(status_code=400, detail=str(exc)) from exc
                else:
                    fid = ""
                conn.execute("UPDATE societies SET drive_folder_id = ? WHERE id = ?", (fid, society_id))
                conn.commit()
            if req.client_id is not None or req.client_secret is not None:
                try:
                    auth_mgr.save_client_config(req.client_id or "", req.client_secret or "")
                except ValueError as exc:
                    raise HTTPException(status_code=400, detail=str(exc)) from exc
            return _gdrive_status_payload(society_id)

    @app.post("/workspaces/{society_id}/gdrive/connect")
    def gdrive_connect(society_id: int):
        with db_lock:
            _get_society(society_id)
        try:
            auth_mgr.start_oauth_flow(open_browser=True)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        except Exception as exc:
            raise HTTPException(status_code=500, detail=f"Google sign-in failed: {exc}") from exc
        with db_lock:
            return _gdrive_status_payload(society_id)

    @app.post("/workspaces/{society_id}/gdrive/disconnect")
    def gdrive_disconnect(society_id: int):
        with db_lock:
            _get_society(society_id)
            auth_mgr.disconnect()
            return _gdrive_status_payload(society_id)

    @app.post("/workspaces/{society_id}/gdrive/sync")
    def gdrive_sync(society_id: int, req: GDriveSyncRequest):
        with db_lock:
            soc = _get_society(society_id)
            folder_id = (soc["drive_folder_id"] or "").strip()
            if not folder_id:
                raise HTTPException(
                    status_code=400,
                    detail="Paste your Society Google Drive backup folder URL and click Save Settings first.",
                )
            transport = _build_drive_transport()
            try:
                result = sync_workspace_to_drive(
                    conn,
                    society_id,
                    folder_id,
                    transport,
                    include_source_files=req.include_source_files,
                )
            except Exception as exc:
                conn.execute(
                    "INSERT INTO sync_log (society_id, drive_folder_id, files_uploaded, status) VALUES (?, ?, 0, ?)",
                    (society_id, folder_id, f"FAILED: {str(exc)[:180]}"),
                )
                conn.commit()
                raise HTTPException(status_code=502, detail=f"Google Drive backup failed: {exc}") from exc
            return result

    @app.post("/workspaces/{society_id}/gdrive/restore")
    def gdrive_restore(society_id: int):
        nonlocal conn
        import os
        import shutil

        with db_lock:
            soc = _get_society(society_id)
            folder_id = (soc["drive_folder_id"] or "").strip()
            if not folder_id:
                raise HTTPException(
                    status_code=400,
                    detail="No Google Drive backup folder URL configured for this society.",
                )
            soc_name = soc["name"]
            soc_fy = soc["financial_year"]
            transport = _build_drive_transport()

            # 1. Download & verify PRAGMA integrity_check BEFORE touching live DB or WAL sidecars
            tmp_restore = db_path.with_suffix(".restore.tmp")
            try:
                verified_path, file_id = download_and_verify_db_from_drive(
                    folder_id=folder_id,
                    transport=transport,
                    staging_path=tmp_restore,
                    society_name=soc_name,
                    financial_year=soc_fy,
                )
            except FileNotFoundError as exc:
                raise HTTPException(status_code=404, detail=str(exc)) from exc
            except Exception as exc:
                raise HTTPException(status_code=502, detail=f"Restore failed: {exc}") from exc

            # 2. Checkpoint & close live DB, remove WAL sidecars, backup previous DB, swap atomically
            try:
                conn.execute("PRAGMA wal_checkpoint(TRUNCATE);")
            except Exception:
                pass
            conn.close()
            for suffix in ("-wal", "-shm"):
                Path(str(db_path) + suffix).unlink(missing_ok=True)
            backup_path: Path | None = None
            if db_path.exists():
                backup_path = db_path.with_suffix(".pre_restore.bak")
                shutil.copy2(db_path, backup_path)
            os.replace(verified_path, db_path)
            conn = init_db(db_path)
            restored_workspaces = [dict(r) for r in conn.execute("SELECT * FROM societies ORDER BY id DESC")]
            return {
                "status": "RESTORED",
                "integrity_ok": True,
                "restored_to": str(db_path),
                "previous_backup": str(backup_path) if backup_path else "",
                "drive_file_id": file_id,
                "workspaces": restored_workspaces,
            }

    if static_dir and Path(static_dir).is_dir():
        app.mount("/", StaticFiles(directory=str(static_dir), html=True), name="frontend")

    return app
