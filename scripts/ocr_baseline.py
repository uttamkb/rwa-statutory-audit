"""Measure receipt-OCR parse rates over a real All Bills tree.

Usage:  python scripts/ocr_baseline.py "Sanvi_FY26_27/All Bills" [--json out.json]

Reports, per month folder and overall, how many bills yielded text and how many
yielded each extracted field. Run it before and after a parser change to see
whether the change actually moved the number.
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))

from rwa_audit.parsers.bills_scanner import extract_pdf_hints  # noqa: E402
from rwa_audit.parsers.ocr import ocr_available, ocr_image, ocr_pdf_first_page  # noqa: E402

IMAGE_EXTS = {".jpg", ".jpeg", ".png", ".webp"}
SUPPORTED = IMAGE_EXTS | {".pdf"}


def read_one(path: Path) -> dict:
    """Mirror bills_scanner's decision order: PDF text layer first, then OCR."""
    ext = path.suffix.lower()
    started = time.perf_counter()
    kind, res = "VISUAL_ONLY", None
    if ext == ".pdf":
        hints = extract_pdf_hints(path)
        if hints.get("password_required"):
            kind = "PASSWORD_REQUIRED"
        elif (hints.get("raw_text") or "").strip():
            kind = "PDF_TEXT"
            res = {
                "raw_text": hints.get("raw_text", ""),
                "amount_paise": int(hints.get("amount_paise", 0)),
                "invoice_no": hints.get("invoice_no", ""),
                "vendor": hints.get("vendor", ""),
                "txn_date": hints.get("txn_date", ""),
            }
        else:
            o = ocr_pdf_first_page(path)
            if o:
                kind, res = "SCANNED_PDF_OCR", vars(o)
    else:
        o = ocr_image(path)
        if o:
            kind, res = "IMAGE_OCR", vars(o)
    res = res or {}
    return {
        "file": path.name,
        "month": path.parent.name,
        "ext": ext.lstrip("."),
        "kind": kind,
        "seconds": round(time.perf_counter() - started, 2),
        "chars": len((res.get("raw_text") or "").strip()),
        "amount_paise": int(res.get("amount_paise") or 0),
        "vendor": res.get("vendor") or "",
        "txn_date": res.get("txn_date") or "",
        "invoice_no": res.get("invoice_no") or "",
    }


def pct(n: int, d: int) -> str:
    return f"{(100 * n / d):3.0f}%" if d else "  -"


def summarize(rows: list[dict], label: str) -> str:
    n = len(rows)
    got = lambda key: sum(1 for r in rows if r[key])  # noqa: E731
    text = sum(1 for r in rows if r["chars"] > 0)
    amt = sum(1 for r in rows if r["amount_paise"] > 0)
    return (
        f"{label:22} n={n:4}  text={pct(text, n)}  amount={pct(amt, n)}  "
        f"vendor={pct(got('vendor'), n)}  date={pct(got('txn_date'), n)}  inv={pct(got('invoice_no'), n)}"
    )


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("root", help="path to an 'All Bills' folder")
    ap.add_argument("--json", dest="json_out", help="write per-file results here")
    ap.add_argument("--limit", type=int, default=0, help="stop after N files (smoke run)")
    args = ap.parse_args()

    root = Path(args.root)
    if not root.is_dir():
        print(f"Not a folder: {root}", file=sys.stderr)
        return 2
    if not ocr_available():
        print("WARNING: OCR engine unavailable - images will all read as VISUAL_ONLY.\n", file=sys.stderr)

    files = sorted(p for p in root.rglob("*") if p.is_file() and p.suffix.lower() in SUPPORTED
                   and not p.name.startswith("."))
    if args.limit:
        files = files[: args.limit]
    print(f"Reading {len(files)} bill(s) under {root}\n")

    rows = []
    for i, path in enumerate(files, 1):
        row = read_one(path)
        rows.append(row)
        print(f"  [{i:3}/{len(files)}] {row['kind']:18} {row['chars']:5}ch "
              f"{row['amount_paise'] / 100:12,.2f}  {row['file'][:46]}", flush=True)

    print("\n" + "=" * 96)
    print(summarize(rows, "OVERALL"))
    print("-" * 96)
    for month in sorted({r["month"] for r in rows}):
        print(summarize([r for r in rows if r["month"] == month], month))
    print("-" * 96)
    for ext in sorted({r["ext"] for r in rows}):
        print(summarize([r for r in rows if r["ext"] == ext], f".{ext}"))
    print("-" * 96)
    print("read kinds:", dict(Counter(r["kind"] for r in rows)))
    total_s = sum(r["seconds"] for r in rows)
    print(f"time: {total_s:.0f}s total, {total_s / max(1, len(rows)):.2f}s per bill")

    if args.json_out:
        Path(args.json_out).write_text(json.dumps(rows, indent=1))
        print(f"per-file results -> {args.json_out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
