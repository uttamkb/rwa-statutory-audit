"""All Bills folder scanner, month normalizer, and safe digital PDF / CC statement extractor."""

from __future__ import annotations

from dataclasses import dataclass, field
import hashlib
import json
from pathlib import Path
import re
import sqlite3

import pdfplumber
from pdfminer.pdfdocument import PDFPasswordIncorrect
from pdfminer.pdfparser import PDFException
from pdfplumber.utils.exceptions import PdfminerException

from rwa_audit.db import content_hash
from rwa_audit.money import to_paise
from rwa_audit.parsers.card_rows import parse_card_lines
from rwa_audit.parsers.card_statement import parse_card_statement
from rwa_audit.parsers.ocr import MAX_PLAUSIBLE_PAISE, ocr_image, ocr_pdf_first_page, parse_receipt_lines

_SUPPORTED_EXTS = {".jpg", ".jpeg", ".png", ".webp", ".pdf"}
_JUNK_NAMES = {"desktop.ini", ".ds_store", "thumbs.db"}

_MONTH_PATTERNS: list[tuple[re.Pattern[str], int]] = [
    (re.compile(r"(?<![a-z])jan(?:uary)?(?![a-z])", re.I), 1),
    (re.compile(r"(?<![a-z])feb(?:ruary)?(?![a-z])", re.I), 2),
    (re.compile(r"(?<![a-z])mar(?:ch)?(?![a-z])", re.I), 3),
    (re.compile(r"(?<![a-z])apr(?:il)?(?![a-z])", re.I), 4),
    (re.compile(r"(?<![a-z])may(?![a-z])", re.I), 5),
    (re.compile(r"(?<![a-z])jun(?:e)?(?![a-z])", re.I), 6),
    (re.compile(r"(?<![a-z])jul(?:y)?(?![a-z])", re.I), 7),
    (re.compile(r"(?<![a-z])aug(?:ust)?(?![a-z])", re.I), 8),
    (re.compile(r"(?<![a-z])sep(?:t(?:ember)?)?(?![a-z])", re.I), 9),
    (re.compile(r"(?<![a-z])oct(?:ober)?(?![a-z])", re.I), 10),
    (re.compile(r"(?<![a-z])nov(?:e[mn]ber)?(?![a-z])", re.I), 11),
    (re.compile(r"(?<![a-z])dec(?:ember)?(?![a-z])", re.I), 12),
]

_AMOUNT_RE = re.compile(
    r"(?:grand\s*total|total\s*amount|net\s*payable|amount\s*payable|total|₹|rs\.?)\s*[:\-]?\s*([0-9,]+\.\d{2}|[0-9,]{3,})",
    re.I,
)
_INV_RE = re.compile(r"(?:invoice|bill|receipt)\s*(?:no\.?|number|#)\s*[:\-]?\s*([A-Za-z0-9/\-_]+)", re.I)
@dataclass
class BillsScanResult:
    vouchers_added: int = 0
    vouchers_existing: int = 0
    pdf_texts_extracted: int = 0
    skipped_unsupported_files: int = 0
    cc_statements_found: list[str] = field(default_factory=list)
    password_required_files: list[str] = field(default_factory=list)
    unreadable_files: list[str] = field(default_factory=list)
    unlocked_passwords: dict[str, str] = field(default_factory=dict)  # file hash -> password that worked
    images_ocred: int = 0


_YEAR_RE = re.compile(r"(?<!\d)(20\d{2})(?!\d)")


def normalize_month_folder(folder_name: str, fy_start_year: int) -> str | None:
    """Normalize folder names like 'April', 'Novenber', '04_April', 'Feb bills', 'February 2026' into 'YYYY-MM'.

    An explicit 4-digit year in the folder name always wins (e.g. 'February 2026' -> 2026-02).
    Otherwise, for Indian Financial Years (Apr fy_start_year -> Mar fy_start_year+1),
    Jan/Feb/Mar map to fy_start_year + 1.
    """
    name = (folder_name or "").strip()
    m_ym = re.match(r"^(\d{4})-(\d{2})$", name)
    if m_ym:
        return f"{m_ym.group(1)}-{m_ym.group(2)}"
    m_year = _YEAR_RE.search(name)
    for pattern, month_num in _MONTH_PATTERNS:
        if pattern.search(name):
            if m_year:
                year = int(m_year.group(1))
            else:
                year = fy_start_year + 1 if month_num <= 3 else fy_start_year
            return f"{year}-{month_num:02d}"
    return None


def _sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def extract_pdf_hints(pdf_path: Path, password: str | None = None) -> dict:
    """Extract selectable text hints from a digital vendor PDF or Corporate CC statement."""
    try:
        with pdfplumber.open(pdf_path, password=password or "") as pdf:
            texts = [(p.extract_text() or "") for p in pdf.pages[:10]]
            pages_truncated = len(pdf.pages) > 10
            full_text = "\n".join(texts).strip()
    except PDFPasswordIncorrect:
        return {"password_required": True, "is_cc_statement": False, "raw_text": ""}
    except PdfminerException as exc:
        if exc.args and isinstance(exc.args[0], PDFPasswordIncorrect):
            return {"password_required": True, "is_cc_statement": False, "raw_text": ""}
        return {"password_required": False, "error": "PDF is damaged or unsupported", "is_cc_statement": False, "raw_text": ""}
    except (PDFException, OSError, ValueError, TypeError, EOFError):
        return {"password_required": False, "error": "PDF is damaged or unsupported", "is_cc_statement": False, "raw_text": ""}

    is_cc = (
        "credit card" in full_text.lower()
        or "card statement" in full_text.lower()
        or "corporate" in pdf_path.name.lower()
        or bool(re.search(r"\d{4}X{4,}\d{4}", pdf_path.name, re.I))
    )
    inv_match = _INV_RE.search(full_text)
    amt_matches = _AMOUNT_RE.findall(full_text)
    best_amt = 0
    for candidate in amt_matches:
        try:
            val = to_paise(candidate)
            if val > best_amt:
                best_amt = val
        except ValueError:
            pass

    cc_items = parse_card_lines(full_text) if is_cc and full_text else []

    # The keyword regex stays primary for digital PDFs (measured better than the photo parser on
    # them: the line parser mistook quantities/SAC codes for totals). It is capped so run-together
    # digits cannot become crores; when it finds nothing plausible, the label-aware parser steps in.
    parsed = parse_receipt_lines([ln for ln in full_text.splitlines() if ln.strip()]) if full_text else None
    if best_amt > MAX_PLAUSIBLE_PAISE:
        best_amt = 0
    fallback = parsed.amount_paise if parsed and not is_cc and parsed.amount_paise >= 100_00 else 0
    amount = best_amt or fallback
    return {
        "password_required": False,
        "is_cc_statement": is_cc,
        "raw_text": full_text[:8000],
        "invoice_no": inv_match.group(1).strip() if inv_match else "",
        "amount_paise": amount,
        "vendor": parsed.vendor if parsed and not is_cc else "",
        "txn_date": parsed.txn_date if parsed and not is_cc else "",
        "cc_items": cc_items,
        "page_texts": texts,
        "pages_truncated": pages_truncated,
    }


def _record_card_source(
    conn: sqlite3.Connection,
    society_id: int,
    file_path: Path,
    file_hash: str,
    state: str,
    pages: list[str] | None = None,
    pages_truncated: bool = False,
) -> None:
    source_path = str(file_path)
    previous = conn.execute(
        "SELECT statement_id FROM card_statement_sources WHERE society_id = ? AND source_path = ?",
        (society_id, source_path),
    ).fetchone()
    old_id = previous[0] if previous else None
    statement_id = old_id
    parsed = parse_card_statement(pages, file_hash) if pages is not None else None
    if parsed and pages_truncated:
        parsed["issues"].append("Statement has pages beyond extraction limit")
        parsed["complete"] = False

    conn.execute("SAVEPOINT card_source")
    try:
        if parsed is not None:
            conn.execute(
                """
                INSERT OR IGNORE INTO card_statements
                  (society_id, file_hash, source_path, period_start, period_end, opening_paise,
                   purchases_paise, payments_credits_paise, total_due_paise, card_ref, issues_json, complete)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    society_id, file_hash, source_path, parsed["period_start"], parsed["period_end"],
                    parsed["opening_paise"], parsed["purchases_paise"], parsed["payments_credits_paise"],
                    parsed["total_due_paise"], parsed["card_ref"], json.dumps(parsed["issues"]), int(parsed["complete"]),
                ),
            )
            statement_id = conn.execute(
                "SELECT id FROM card_statements WHERE society_id = ? AND file_hash = ?",
                (society_id, file_hash),
            ).fetchone()[0]
            for line in parsed["lines"]:
                conn.execute(
                    """
                    INSERT OR IGNORE INTO card_statement_lines
                      (statement_id, source_key, page, line, txn_date, merchant, amount_paise, kind, reference)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        statement_id, line["source_key"], line["page"], line["line"], line["txn_date"],
                        line["merchant"], line["amount_paise"], line["kind"], line["reference"],
                    ),
                )
        elif old_id is None:
            conn.execute("RELEASE SAVEPOINT card_source")
            return

        conn.execute(
            """
            INSERT INTO card_statement_sources (society_id, source_path, statement_id, observed_hash, state)
            VALUES (?, ?, ?, ?, ?)
            ON CONFLICT(society_id, source_path) DO UPDATE SET
              statement_id = excluded.statement_id, observed_hash = excluded.observed_hash, state = excluded.state
            """,
            (society_id, source_path, statement_id, file_hash, state),
        )
        if statement_id is not None and state == "readable":
            conn.execute("UPDATE card_statements SET active = 1 WHERE id = ?", (statement_id,))
        if old_id is not None and (old_id != statement_id or state != "readable"):
            still_readable = conn.execute(
                "SELECT 1 FROM card_statement_sources WHERE statement_id = ? AND state = 'readable' LIMIT 1",
                (old_id,),
            ).fetchone()
            if not still_readable:
                conn.execute("UPDATE card_statements SET active = 0 WHERE id = ?", (old_id,))
                conn.execute(
                    """UPDATE card_decisions SET stale = 1 WHERE society_id = ? AND
                       ((target_type = 'statement' AND target_id = ?) OR
                        (target_type = 'line' AND target_id IN
                          (SELECT id FROM card_statement_lines WHERE statement_id = ?)))""",
                    (society_id, old_id, old_id),
                )
                conn.execute(
                    """UPDATE card_decisions SET stale = 1
                       WHERE society_id = ? AND target_type = 'expense' AND action = 'confirm_allocation'
                         AND target_id IN (
                             SELECT x.expense_entry_id FROM card_expense_links x
                             JOIN card_statement_lines l ON l.id = x.line_id WHERE l.statement_id = ?
                         )""",
                    (society_id, old_id),
                )
                conn.execute(
                    "UPDATE card_expense_links SET stale = 1 WHERE line_id IN (SELECT id FROM card_statement_lines WHERE statement_id = ?)",
                    (old_id,),
                )
                conn.execute(
                    "UPDATE card_receipt_links SET stale = 1 WHERE line_id IN (SELECT id FROM card_statement_lines WHERE statement_id = ?)",
                    (old_id,),
                )
                conn.execute("UPDATE card_settlements SET stale = 1 WHERE statement_id = ?", (old_id,))
        conn.execute("RELEASE SAVEPOINT card_source")
    except sqlite3.Error:
        conn.execute("ROLLBACK TO SAVEPOINT card_source")
        conn.execute("RELEASE SAVEPOINT card_source")
        raise


def _mark_missing_card_sources(conn: sqlite3.Connection, society_id: int, bills_root: Path) -> None:
    root = bills_root.resolve()
    sources = conn.execute(
        "SELECT source_path, observed_hash FROM card_statement_sources WHERE society_id = ? AND state = 'readable'",
        (society_id,),
    ).fetchall()
    for source in sources:
        path = Path(source["source_path"])
        if path.resolve().is_relative_to(root) and not path.exists():
            _record_card_source(conn, society_id, path, source["observed_hash"], "unreadable")


def scan_bills_folder(
    conn: sqlite3.Connection,
    society_id: int,
    bills_root: Path,
    fy_start_year: int = 2026,
    pdf_passwords: dict[str, str] | None = None,
    drive_url_map: dict[str, str] | None = None,
    run_ocr: bool = True,
) -> BillsScanResult:
    """Scan All Bills monthly subfolders, index images/PDFs idempotently, and extract PDF text hints."""
    bills_root = Path(bills_root)
    result = BillsScanResult()
    if not bills_root.exists():
        _mark_missing_card_sources(conn, society_id, bills_root)
        conn.commit()
        return result

    passwords = pdf_passwords or {}
    drive_urls = drive_url_map or {}

    # Track per-month sequence numbers for voucher codes
    month_seq: dict[str, int] = {}
    for row in conn.execute(
        "SELECT month_key, COUNT(*) FROM vouchers WHERE society_id = ? GROUP BY month_key",
        (society_id,),
    ):
        month_seq[row[0]] = int(row[1])

    # Auto-unwrap Google Drive double-nested zip folder (e.g. All Bills/All Bills/April/)
    subdirs = [d for d in sorted(bills_root.iterdir()) if d.is_dir() and not d.name.startswith(".")]
    if subdirs and not any(normalize_month_folder(d.name, fy_start_year) for d in subdirs):
        for candidate in subdirs:
            inner = [d for d in candidate.iterdir() if d.is_dir() and not d.name.startswith(".")]
            if any(normalize_month_folder(d.name, fy_start_year) for d in inner):
                bills_root = candidate
                break

    for entry in sorted(bills_root.iterdir()):
        if not entry.is_dir():
            continue
        month_key = normalize_month_folder(entry.name, fy_start_year)
        if not month_key:
            continue

        for file_path in sorted(entry.rglob("*")):
            if not file_path.is_file():
                continue
            if file_path.name.lower() in _JUNK_NAMES or file_path.name.startswith("."):
                continue
            ext = file_path.suffix.lower()
            if ext not in _SUPPORTED_EXTS:
                result.skipped_unsupported_files += 1
                continue

            fhash = _sha256_file(file_path)
            conn.execute(
                """UPDATE card_receipt_links SET stale = 1 WHERE stale = 0 AND voucher_id IN (
                     SELECT id FROM vouchers WHERE society_id = ? AND file_path = ? AND file_hash != ?
                   )""",
                (society_id, str(file_path), fhash),
            )
            existing = conn.execute(
                "SELECT id, month_key, ocr_confidence FROM vouchers WHERE society_id = ? AND file_hash = ?",
                (society_id, fhash),
            ).fetchone()

            ocr_raw = ""
            ocr_inv = ""
            ocr_amt = 0
            ocr_vendor = ""
            ocr_date = ""
            ocr_conf = "VISUAL_ONLY"
            manual = bool(existing) and existing[2] == "MANUAL"  # a person fixed this bill: never overwrite
            already_ocred = manual or (bool(existing) and existing[2] in ("IMAGE_OCR", "SCANNED_PDF_OCR"))

            if ext == ".pdf":
                pw = passwords.get(str(file_path)) or passwords.get(fhash) or passwords.get(file_path.name)
                hints = extract_pdf_hints(file_path, password=pw)
                if hints.get("password_required"):
                    # other statements usually share a password: try the ones we already know
                    for alt in dict.fromkeys(p for p in passwords.values() if p and p != pw):
                        trial = extract_pdf_hints(file_path, password=alt)
                        if not trial.get("password_required") and not trial.get("error"):
                            hints, pw = trial, alt
                            break
                if pw and not hints.get("password_required") and not hints.get("error"):
                    result.unlocked_passwords[fhash] = pw
                if hints.get("password_required"):
                    result.password_required_files.append(str(file_path))
                    ocr_conf = "PASSWORD_REQUIRED"
                    _record_card_source(conn, society_id, file_path, fhash, "locked")
                elif hints.get("error"):
                    result.unreadable_files.append(str(file_path))
                    ocr_conf = "PDF_ERROR"
                    _record_card_source(conn, society_id, file_path, fhash, "unreadable")
                else:
                    ocr_raw = hints.get("raw_text", "")
                    ocr_inv = hints.get("invoice_no", "")
                    ocr_amt = int(hints.get("amount_paise", 0))
                    ocr_vendor = hints.get("vendor", "")
                    ocr_date = hints.get("txn_date", "")
                    if ocr_raw:
                        result.pdf_texts_extracted += 1
                        ocr_conf = "PDF_TEXT"
                    if hints.get("is_cc_statement"):
                        result.cc_statements_found.append(str(file_path))
                        _record_card_source(
                            conn, society_id, file_path, fhash, "readable",
                            hints["page_texts"], hints["pages_truncated"],
                        )
                        for item in hints.get("cc_items", []):
                            ckey = content_hash(
                                society_id, file_path.name, item["txn_date"], item["merchant"], item["amount_paise"]
                            )
                            conn.execute(
                                """
                                INSERT OR IGNORE INTO credit_card_items (
                                    society_id, content_key, statement_file, statement_month,
                                    txn_date, merchant, amount_paise
                                ) VALUES (?, ?, ?, ?, ?, ?, ?)
                                """,
                                (
                                    society_id,
                                    ckey,
                                    file_path.name,
                                    month_key,
                                    item["txn_date"],
                                    item["merchant"],
                                    item["amount_paise"],
                                ),
                            )
                    else:
                        _record_card_source(conn, society_id, file_path, fhash, "not_statement")

            if ext != ".pdf" and run_ocr and not already_ocred:
                o = ocr_image(file_path)
                if o:
                    ocr_raw, ocr_inv, ocr_amt = o.raw_text, o.invoice_no, o.amount_paise
                    ocr_vendor, ocr_date = o.vendor, o.txn_date
                    ocr_conf = "IMAGE_OCR"
                    result.images_ocred += 1
            elif ext == ".pdf" and run_ocr and ocr_conf == "VISUAL_ONLY" and not already_ocred:
                # Scanned PDF with no selectable text layer -> OCR the first page
                o = ocr_pdf_first_page(file_path, password=pw)
                if o:
                    ocr_raw, ocr_inv, ocr_amt = o.raw_text, o.invoice_no, o.amount_paise
                    ocr_vendor, ocr_date = o.vendor, o.txn_date
                    ocr_conf = "SCANNED_PDF_OCR"
                    result.images_ocred += 1

            if manual:
                # blank values + COALESCE/CASE in the UPDATE below keep the human-entered ones
                ocr_raw = ocr_inv = ocr_vendor = ocr_date = ""
                ocr_amt = 0
                ocr_conf = "MANUAL"

            if existing:
                if already_ocred and ocr_conf == "VISUAL_ONLY":
                    ocr_conf = existing[2]  # never downgrade a cached OCR read
                month_moved = existing[1] != month_key
                if month_moved:
                    month_seq[month_key] = month_seq.get(month_key, 0) + 1
                new_code_sql = ", voucher_code = ?, month_key = ?" if month_moved else ""
                new_code_params = (
                    (f"VCH-{month_key}-{month_seq[month_key]:03d}", month_key) if month_moved else ()
                )
                conn.execute(
                    f"""
                    UPDATE vouchers
                    SET file_path = ?, file_name = ?, ocr_invoice_no = COALESCE(NULLIF(?, ''), ocr_invoice_no),
                        ocr_amount_paise = CASE WHEN ? > 0 THEN ? ELSE ocr_amount_paise END,
                        ocr_vendor = COALESCE(NULLIF(?, ''), ocr_vendor),
                        ocr_date = COALESCE(NULLIF(?, ''), ocr_date),
                        ocr_confidence = ?, ocr_raw_text = COALESCE(NULLIF(?, ''), ocr_raw_text)
                        {new_code_sql}
                    WHERE society_id = ? AND file_hash = ?
                    """,
                    (
                        str(file_path),
                        file_path.name,
                        ocr_inv,
                        ocr_amt,
                        ocr_amt,
                        ocr_vendor,
                        ocr_date,
                        ocr_conf,
                        ocr_raw,
                        *new_code_params,
                        society_id,
                        fhash,
                    ),
                )
                result.vouchers_existing += 1
            else:
                month_seq[month_key] = month_seq.get(month_key, 0) + 1
                vcode = f"VCH-{month_key}-{month_seq[month_key]:03d}"
                conn.execute(
                    """
                    INSERT INTO vouchers (
                        society_id, voucher_code, month_key, file_path, file_name,
                        file_hash, file_type, drive_url, ocr_vendor, ocr_date, ocr_invoice_no,
                        ocr_amount_paise, ocr_confidence, ocr_raw_text
                    )
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        society_id,
                        vcode,
                        month_key,
                        str(file_path),
                        file_path.name,
                        fhash,
                        ext.lstrip("."),
                        drive_urls.get(file_path.name, ""),
                        ocr_vendor,
                        ocr_date,
                        ocr_inv,
                        ocr_amt,
                        ocr_conf,
                        ocr_raw,
                    ),
                )
                result.vouchers_added += 1

    _mark_missing_card_sources(conn, society_id, bills_root)
    conn.commit()
    return result
