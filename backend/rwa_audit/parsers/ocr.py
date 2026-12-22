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
_TOTAL_LABEL_RE = re.compile(r"\b(" + "|".join(re.escape(lbl) for lbl in _TOTAL_LABELS) + r")\b", re.I)
# Lines that look like a total but never carry the payable figure.
_AMOUNT_SKIP_RE = re.compile(
    r"(\bsub\s*-?\s*total\b|\bin\s*words?\b|\btotal\s*(?:qty|quantity|items?|nos?|pcs?|units?|days?|hours?|hrs?)\b"
    r"|\b(?:previous|opening|closing)\s+balance\b|\bbalance\s+b/?f\b)",
    re.I,
)
_NUM_RE = re.compile(r"(?<![\d,])(?<!\d\.)(\d{1,3}(?:,\d{2,3})+(?:\.\d{1,2})?|\d{2,8}(?:\.\d{1,2})?)(?![\d,])")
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


def ocr_installed() -> bool:
    """Cheap check (no model load) that the OCR packages are present; safe to call from /health."""
    import importlib.util

    return all(importlib.util.find_spec(m) is not None for m in ("rapidocr", "onnxruntime"))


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


def _run_engine_items(source) -> list[dict]:
    """OCR a path/array into positioned text boxes: {t, cx, cy, h, s}. [] when OCR is unavailable."""
    engine = _get_engine()
    if engine is None:
        return []
    try:
        res = engine(source)
    except Exception as exc:
        log.warning("OCR failed: %s", exc)
        return []
    txts = getattr(res, "txts", None)
    if not txts:
        return []
    boxes = getattr(res, "boxes", None)
    scores = getattr(res, "scores", None)
    items: list[dict] = []
    for i, raw in enumerate(txts):
        text = str(raw).strip()
        if not text:
            continue
        item = {"t": text, "cx": 0.0, "cy": 0.0, "h": 0.0, "s": 1.0, "placed": False}
        try:
            xs = [float(pt[0]) for pt in boxes[i]]
            ys = [float(pt[1]) for pt in boxes[i]]
            item.update(
                cx=sum(xs) / len(xs),
                cy=sum(ys) / len(ys),
                # min side ~ text height even when the photo is rotated 90 degrees
                h=max(1.0, min(max(xs) - min(xs), max(ys) - min(ys))),
                placed=True,
            )
        except (TypeError, IndexError, ValueError):
            pass
        try:
            item["s"] = float(scores[i])
        except (TypeError, IndexError, ValueError):
            pass
        items.append(item)
    return items


def _run_engine(source) -> list[str]:
    return [it["t"] for it in _run_engine_items(source)]


def ocr_image(path: Path) -> OcrResult | None:
    """OCR a receipt image. Returns None when OCR is unavailable or reads nothing."""
    items = _run_engine_items(str(path))
    return parse_receipt_lines([it["t"] for it in items], items) if items else None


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
            items = _run_engine_items(np.array(img))
    except Exception as exc:
        log.warning("Scanned PDF OCR failed for %s: %s", path.name, exc)
        return None
    return parse_receipt_lines([it["t"] for it in items], items) if items else None


def _parse_amount(token: str) -> int:
    try:
        return to_paise(token)
    except (ValueError, ArithmeticError):
        return 0


def _numbers_outside_dates(chunk: str) -> list[int]:
    """Amounts in a chunk, skipping digits that belong to a date (1/2/2026, 30 Jan 2026)."""
    date_spans = [m.span() for m in _DATE_NUM_RE.finditer(chunk)]
    date_spans += [m.span() for m in _DATE_TXT_RE.finditer(chunk)]
    out: list[int] = []
    for m in _NUM_RE.finditer(chunk):
        start, end = m.span(1)
        if any(start < d_end and d_start < end for d_start, d_end in date_spans):
            continue  # this number is part of a date, not money
        paise = _parse_amount(m.group(1))
        if paise:
            out.append(paise)
    return out


def _chunk_amount(chunk: str) -> int:
    """First plausible money figure in reading order; sub-₹100 values only as a fallback."""
    vals = _numbers_outside_dates(chunk)
    if not vals:
        return 0
    big = [v for v in vals if v >= 100_00]  # serials and quantities are usually small
    return (big or vals)[0]


def _extract_amount(lines: list[str]) -> int:
    """Pick the payable total: numbers on/after a total label beat any free-floating number."""
    labelled: list[tuple[int, int]] = []  # (label_rank, paise)
    for i, line in enumerate(lines):
        if _AMOUNT_SKIP_RE.search(line):
            continue
        m = _TOTAL_LABEL_RE.search(line)
        if not m:
            continue
        rank = _TOTAL_LABELS.index(m.group(1).lower())
        window = [line[m.end():]] + lines[i + 1 : i + 3]
        for chunk in window:
            value = _chunk_amount(chunk)
            if value:
                labelled.append((rank, value))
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


# A single society receipt above this is an OCR/regex artefact (phone numbers, GSTINs run together).
MAX_PLAUSIBLE_PAISE = 1_00_00_000 * 100  # Rs 1 crore


_SPATIAL_MAX_DY = 3.0  # text-heights


def _spatial_amount(items: list[dict]) -> int:
    """Amount from box geometry, for photos where reading order is scrambled by rotation or skew.

    For each total label, take money on the label's own text, else the nearest money box within a
    few text-heights in *either* direction. Stronger labels win; then own-text; then proximity.
    """
    placed = [it for it in items if it.get("placed")]
    best: tuple[int, int, float, int] | None = None  # (label_rank, kind, distance, paise)
    for label in placed:
        if _AMOUNT_SKIP_RE.search(label["t"]):
            continue
        m = _TOTAL_LABEL_RE.search(label["t"])
        if not m:
            continue
        rank = _TOTAL_LABELS.index(re.sub(r"\s+", " ", m.group(1).lower()))
        own = _numbers_outside_dates(label["t"][m.end():])
        own = [v for v in own if v >= 100_00]
        if own:
            cand = (rank, 0, 0.0, own[0])
        else:
            cand = None
            for other in placed:
                if other is label:
                    continue
                vals = [v for v in _numbers_outside_dates(other["t"]) if v >= 100_00]
                if not vals:
                    continue
                dy = abs(other["cy"] - label["cy"]) / label["h"]
                dx = abs(other["cx"] - label["cx"]) / label["h"]
                if dy > _SPATIAL_MAX_DY or dx > 14.0:
                    continue
                dist = dy + dx * 0.25
                if cand is None or dist < cand[2]:
                    cand = (rank, 1, dist, vals[0])
        if cand and (best is None or cand[:3] < best[:3]):
            best = cand
    return best[3] if best else 0


def parse_receipt_lines(lines: list[str], items: list[dict] | None = None) -> OcrResult:
    """Parse OCR text. `items` (positioned boxes) enables the geometry fallback for amounts."""
    text = "\n".join(lines)
    inv = _INV_RE.search(text)
    amount = _extract_amount(lines)
    if not amount and items:
        amount = _spatial_amount(items)
    if amount > MAX_PLAUSIBLE_PAISE:
        amount = 0
    return OcrResult(
        raw_text=text[:8000],
        amount_paise=amount,
        txn_date=_extract_date(text),
        vendor=_extract_vendor(lines),
        invoice_no=inv.group(1).strip() if inv else "",
    )
