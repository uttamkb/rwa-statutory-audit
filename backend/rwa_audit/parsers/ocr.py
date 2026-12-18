"""Offline receipt OCR (RapidOCR / ONNX) with Indian-invoice field extraction.

RapidOCR is optional: when it is not installed (or fails to load) every function degrades
gracefully and callers keep the receipt as VISUAL_ONLY, exactly like before.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
import logging
from pathlib import Path
import re
import threading

from rwa_audit.money import to_paise

log = logging.getLogger(__name__)

_engine = None
_engine_failed = False
_engine_lock = threading.Lock()

# Labels that introduce the payable total on Indian invoices, strongest first.
_TOTAL_LABELS = [
    "grand total",
    "total payable",
    "net payable",
    "amount payable",
    "net amount",
    "total amount",
    "invoice total",
    "bill amount",
    "amount due",
    "gross total",
    "total",
]
_TOTAL_LABEL_RE = re.compile(r"(" + "|".join(re.escape(lbl) for lbl in _TOTAL_LABELS) + r")", re.I)
_NUM_RE = re.compile(r"(?<![\d.])(\d{1,3}(?:,\d{2,3})+(?:\.\d{1,2})?|\d{2,8}(?:\.\d{1,2})?)(?![\d,])")
_DATE_NUM_RE = re.compile(r"(?<!\d)(\d{1,2})[/\-.](\d{1,2})[/\-.](20\d{2}|\d{2})(?!\d)")
_DATE_TXT_RE = re.compile(
    r"(?<!\d)(\d{1,2})[\s\-/.]*(jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*[\s\-/.,]*(20\d{2})", re.I
)
_MONTHS = {m: i for i, m in enumerate(["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"], 1)}
_INV_RE = re.compile(r"(?:invoice|bill|receipt|inv)\s*(?:no\.?|number|#)\s*[:\-.]?\s*([A-Za-z0-9/\-_]{3,})", re.I)
_VENDOR_SKIP_RE = re.compile(
    r"(tax\s*invoice|invoice|bill|receipt|original|duplicate|gst|pan|address|mob|ph|phone|email|e-mail|www|to,?$|date)",
    re.I,
)


@dataclass
class OcrResult:
    raw_text: str = ""
    amount_paise: int = 0
    txn_date: str = ""
    vendor: str = ""
    invoice_no: str = ""


def ocr_available() -> bool:
    return _get_engine() is not None


def _get_engine():
    global _engine, _engine_failed
    if _engine is not None or _engine_failed:
        return _engine
    with _engine_lock:
        if _engine is None and not _engine_failed:
            try:
                from rapidocr import RapidOCR  # type: ignore

                _engine = RapidOCR()
            except Exception as exc:  # ImportError, missing models, onnxruntime issues
                log.warning("RapidOCR unavailable, receipts stay VISUAL_ONLY: %s", exc)
                _engine_failed = True
    return _engine


def _run_engine(source) -> list[str]:
    engine = _get_engine()
    if engine is None:
        return []
    try:
        res = engine(source)
    except Exception as exc:
        log.warning("OCR failed: %s", exc)
        return []
    return [str(t).strip() for t in (getattr(res, "txts", None) or []) if str(t).strip()]


def ocr_image(path: Path) -> OcrResult | None:
    """OCR a receipt image. Returns None when OCR is unavailable or reads nothing."""
    lines = _run_engine(str(path))
    return parse_receipt_lines(lines) if lines else None


def ocr_pdf_first_page(path: Path, password: str | None = None) -> OcrResult | None:
    """OCR the first page of a scanned (image-only) PDF."""
    if _get_engine() is None:
        return None
    try:
        import pdfplumber
        import numpy as np

        with pdfplumber.open(path, password=password or "") as pdf:
            if not pdf.pages:
                return None
            img = pdf.pages[0].to_image(resolution=200).original.convert("RGB")
            lines = _run_engine(np.array(img))
    except Exception as exc:
        log.warning("Scanned PDF OCR failed for %s: %s", path.name, exc)
        return None
    return parse_receipt_lines(lines) if lines else None


def _parse_amount(token: str) -> int:
    try:
        return to_paise(token)
    except (ValueError, ArithmeticError):
        return 0


def _extract_amount(lines: list[str]) -> int:
    """Pick the payable total: numbers on/after a total label beat any free-floating number."""
    labelled: list[tuple[int, int]] = []  # (label_rank, paise)
    for i, line in enumerate(lines):
        m = _TOTAL_LABEL_RE.search(line)
        if not m:
            continue
        rank = _TOTAL_LABELS.index(m.group(1).lower())
        tail = line[m.end():]
        window = [tail] + lines[i + 1 : i + 3]
        for chunk in window:
            nums = [n for n in _NUM_RE.findall(chunk) if not _DATE_NUM_RE.search(chunk)]
            vals = [_parse_amount(n) for n in nums]
            vals = [v for v in vals if v >= 100_00]  # ignore < ₹100 (serials, qty)
            if vals:
                labelled.append((rank, max(vals)))
                break
    if labelled:
        best_rank = min(r for r, _ in labelled)
        return max(v for r, v in labelled if r == best_rank)
    return 0


def _extract_date(text: str) -> str:
    for m in _DATE_NUM_RE.finditer(text):
        d, mo, y = int(m.group(1)), int(m.group(2)), m.group(3)
        year = int(y) if len(y) == 4 else 2000 + int(y)
        try:
            return date(year, mo, d).isoformat()  # Indian dd/mm/yyyy
        except ValueError:
            continue
    m = _DATE_TXT_RE.search(text)
    if m:
        try:
            return date(int(m.group(3)), _MONTHS[m.group(2).lower()[:3]], int(m.group(1))).isoformat()
        except ValueError:
            pass
    return ""


def _extract_vendor(lines: list[str]) -> str:
    for line in lines[:8]:
        letters = re.sub(r"[^A-Za-z]", "", line)
        if len(letters) < 4 or _VENDOR_SKIP_RE.search(line):
            continue
        return line.strip()[:80]
    return ""


def parse_receipt_lines(lines: list[str]) -> OcrResult:
    text = "\n".join(lines)
    inv = _INV_RE.search(text)
    return OcrResult(
        raw_text=text[:8000],
        amount_paise=_extract_amount(lines),
        txn_date=_extract_date(text),
        vendor=_extract_vendor(lines),
        invoice_no=inv.group(1).strip() if inv else "",
    )
