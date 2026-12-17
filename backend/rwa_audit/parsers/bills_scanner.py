"""All Bills folder scanner, month normalizer, and safe digital PDF / CC statement extractor."""

from __future__ import annotations

from dataclasses import dataclass, field
import hashlib
from pathlib import Path
import re
import sqlite3

import pdfplumber
from pdfminer.pdfdocument import PDFPasswordIncorrect

from rwa_audit.db import content_hash
from rwa_audit.money import to_paise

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
_CC_TXN_RE = re.compile(r"(\d{2}[/-]\d{2}[/-]\d{4})\s+(.+?)\s+([0-9,]+\.\d{2})\s*(CR|DR)?$", re.I)


@dataclass
class BillsScanResult:
    vouchers_added: int = 0
    vouchers_existing: int = 0
    pdf_texts_extracted: int = 0
    skipped_unsupported_files: int = 0
    cc_statements_found: list[str] = field(default_factory=list)
    password_required_files: list[str] = field(default_factory=list)


def normalize_month_folder(folder_name: str, fy_start_year: int) -> str | None:
    """Normalize folder names like 'April', 'Novenber', '04_April', 'Feb bills' into 'YYYY-MM'.

    For Indian Financial Years (Apr fy_start_year -> Mar fy_start_year+1), Jan/Feb/Mar map to fy_start_year + 1.
    """
    name = (folder_name or "").strip()
    m_ym = re.match(r"^(\d{4})-(\d{2})$", name)
    if m_ym:
        return f"{m_ym.group(1)}-{m_ym.group(2)}"
    for pattern, month_num in _MONTH_PATTERNS:
        if pattern.search(name):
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
            full_text = "\n".join(texts).strip()
    except PDFPasswordIncorrect:
        return {"password_required": True, "is_cc_statement": False, "raw_text": ""}
    except Exception as exc:
        if "password" in str(exc).lower() or "encrypted" in str(exc).lower():
            return {"password_required": True, "is_cc_statement": False, "raw_text": ""}
        return {"password_required": False, "is_cc_statement": False, "raw_text": ""}

    is_cc = (
        "credit card" in full_text.lower()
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

    cc_items: list[dict] = []
    if is_cc and full_text:
        for line in full_text.splitlines():
            m = _CC_TXN_RE.search(line.strip())
            if m:
                d_raw, merchant, amt_raw, crdr = m.groups()
                if (crdr or "").upper() == "CR":
                    continue
                parts = re.split(r"[/-]", d_raw)
                txn_date = f"{parts[2]}-{parts[1]}-{parts[0]}"
                cc_items.append(
                    {
                        "txn_date": txn_date,
                        "merchant": merchant.strip(),
                        "amount_paise": to_paise(amt_raw),
                    }
                )

    return {
        "password_required": False,
        "is_cc_statement": is_cc,
        "raw_text": full_text[:8000],
        "invoice_no": inv_match.group(1).strip() if inv_match else "",
        "amount_paise": best_amt,
        "cc_items": cc_items,
    }


def scan_bills_folder(
    conn: sqlite3.Connection,
    society_id: int,
    bills_root: Path,
    fy_start_year: int = 2026,
    pdf_passwords: dict[str, str] | None = None,
    drive_url_map: dict[str, str] | None = None,
) -> BillsScanResult:
    """Scan All Bills monthly subfolders, index images/PDFs idempotently, and extract PDF text hints."""
    bills_root = Path(bills_root)
    result = BillsScanResult()
    if not bills_root.exists():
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
            existing = conn.execute(
                "SELECT id FROM vouchers WHERE society_id = ? AND file_hash = ?", (society_id, fhash)
            ).fetchone()

            ocr_raw = ""
            ocr_inv = ""
            ocr_amt = 0
            ocr_conf = "VISUAL_ONLY"

            if ext == ".pdf":
                pw = passwords.get(file_path.name) or passwords.get(str(file_path))
                hints = extract_pdf_hints(file_path, password=pw)
                if hints.get("password_required"):
                    result.password_required_files.append(str(file_path))
                    ocr_conf = "PASSWORD_REQUIRED"
                else:
                    ocr_raw = hints.get("raw_text", "")
                    ocr_inv = hints.get("invoice_no", "")
                    ocr_amt = int(hints.get("amount_paise", 0))
                    if ocr_raw:
                        result.pdf_texts_extracted += 1
                        ocr_conf = "PDF_TEXT"
                    if hints.get("is_cc_statement"):
                        result.cc_statements_found.append(str(file_path))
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

            if existing:
                conn.execute(
                    """
                    UPDATE vouchers
                    SET file_path = ?, ocr_invoice_no = COALESCE(NULLIF(?, ''), ocr_invoice_no),
                        ocr_amount_paise = CASE WHEN ? > 0 THEN ? ELSE ocr_amount_paise END,
                        ocr_confidence = ?, ocr_raw_text = COALESCE(NULLIF(?, ''), ocr_raw_text)
                    WHERE society_id = ? AND file_hash = ?
                    """,
                    (str(file_path), ocr_inv, ocr_amt, ocr_amt, ocr_conf, ocr_raw, society_id, fhash),
                )
                result.vouchers_existing += 1
            else:
                month_seq[month_key] = month_seq.get(month_key, 0) + 1
                vcode = f"VCH-{month_key}-{month_seq[month_key]:03d}"
                conn.execute(
                    """
                    INSERT INTO vouchers (
                        society_id, voucher_code, month_key, file_path, file_name,
                        file_hash, file_type, drive_url, ocr_invoice_no,
                        ocr_amount_paise, ocr_confidence, ocr_raw_text
                    )
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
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
                        ocr_inv,
                        ocr_amt,
                        ocr_conf,
                        ocr_raw,
                    ),
                )
                result.vouchers_added += 1

    conn.commit()
    return result
