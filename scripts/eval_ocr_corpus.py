#!/usr/bin/env python3
"""Local-only accuracy evaluator for offline RapidOCR against a private bill corpus.

Usage:
    backend/.venv/bin/python scripts/eval_ocr_corpus.py \
        --bills-dir "/path/to/All Bills" \
        --truth "/path/to/ground_truth.csv"

Ground-truth CSV columns:
    file_name,amount_inr,txn_date,vendor
    bescom_apr.jpg,36396.00,2026-04-15,BESCOM

Private bills stay strictly on your machine and are never committed to Git.
"""

from __future__ import annotations

import argparse
import csv
from pathlib import Path
import sys
import time

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT / "backend"))

from rwa_audit.money import to_paise
from rwa_audit.parsers.ocr import ocr_image, ocr_installed, ocr_pdf_first_page


def _index_files(bills_dir: Path) -> dict[str, Path]:
    found: dict[str, Path] = {}
    for p in sorted(bills_dir.rglob("*")):
        if p.is_file() and not p.name.startswith("."):
            found[p.name.lower()] = p
    return found


def main() -> int:
    parser = argparse.ArgumentParser(description="Evaluate offline RapidOCR accuracy on a local bills folder.")
    parser.add_argument("--bills-dir", required=True, type=Path, help="Folder containing real bill images/PDFs.")
    parser.add_argument("--truth", required=True, type=Path, help="CSV with file_name,amount_inr,txn_date,vendor.")
    args = parser.parse_args()

    if not ocr_installed():
        print("ERROR: rapidocr / onnxruntime is not installed in this Python environment.", file=sys.stderr)
        return 2

    files_by_name = _index_files(args.bills_dir)
    total = 0
    amount_ok = 0
    date_ok = 0
    misses: list[str] = []
    t0 = time.perf_counter()

    with args.truth.open("r", encoding="utf-8-sig", newline="") as f:
        for row in csv.DictReader(f):
            fname = (row.get("file_name") or "").strip()
            if not fname:
                continue
            target = files_by_name.get(fname.lower())
            if not target:
                misses.append(f"MISSING FILE: {fname}")
                continue

            total += 1
            expected_paise = to_paise(row.get("amount_inr") or 0)
            expected_date = (row.get("txn_date") or "").strip()

            res = ocr_pdf_first_page(target) if target.suffix.lower() == ".pdf" else ocr_image(target)
            got_paise = res.amount_paise if res else 0
            got_date = res.txn_date if res else ""

            if got_paise == expected_paise:
                amount_ok += 1
            else:
                misses.append(
                    f"AMOUNT MISS: {fname} | expected ₹{expected_paise / 100:,.2f} vs got ₹{got_paise / 100:,.2f}"
                )
            if expected_date and got_date == expected_date:
                date_ok += 1

    elapsed = time.perf_counter() - t0
    pct = (amount_ok / total * 100.0) if total else 0.0
    print(f"Evaluated {total} bill(s) in {elapsed:.1f}s")
    print(f"Exact amount match: {amount_ok}/{total} ({pct:.1f}%)")
    print(f"Exact date match:   {date_ok}/{total}")
    if misses:
        print("\nMisses:")
        for line in misses[:25]:
            print(f"  - {line}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
