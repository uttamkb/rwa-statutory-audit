"""End-to-end statutory audit runner for Sowparnika Sanvi Phase-1 (FY 2026-27, Apr-Nov 2026)."""

from __future__ import annotations

from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))

from rwa_audit.db import init_db
from rwa_audit.engine.controls import run_rwa_controls
from rwa_audit.engine.reconciler import reconcile_month
from rwa_audit.engine.stitcher import stitch_period
from rwa_audit.exporters.excel_pack import export_excel_audit_pack
from rwa_audit.exporters.report_md import export_markdown_report
from rwa_audit.money import format_inr
from rwa_audit.parsers.bills_scanner import scan_bills_folder
from rwa_audit.parsers.expense_tracker import import_expense_tracker
from rwa_audit.parsers.icici_bank import import_bank_statement

MONTHS = [
    "2026-04", "2026-05", "2026-06", "2026-07",
    "2026-08", "2026-09", "2026-10", "2026-11",
]


def main():
    repo_root = Path(__file__).resolve().parents[1]
    ws_dir = repo_root / "data" / "sanvi_fy26_27"
    out_dir = repo_root / "audit_output" / "consolidated"
    out_dir.mkdir(parents=True, exist_ok=True)

    db_path = ws_dir / "rwa_audit.db"
    if db_path.exists():
        db_path.unlink()
    conn = init_db(db_path)

    soc_id = conn.execute(
        """
        INSERT INTO societies (name, financial_year, workspace_dir, opening_petty_cash_paise)
        VALUES (?, ?, ?, 0)
        """,
        ("Sowparnika Sanvi Ph-1 Owners Association", "FY 2026-27 (Apr-Nov 2026)", str(ws_dir)),
    ).lastrowid
    conn.commit()

    print("=== STEP 0: Parsing & Verifying Bank Statements (0-Paise Proof) ===")
    for pdf in sorted((ws_dir / "statements").glob("*.pdf")):
        res = import_bank_statement(conn, soc_id, pdf)
        print(
            f"  {res.account.fund_type:9s} | {res.account.account_no} | "
            f"{len(res.transactions):4d} txns | Open: {format_inr(res.opening_balance_paise)} | "
            f"Close: {format_inr(res.closing_balance_paise)} | Variance: {format_inr(res.variance_paise)}"
        )

    print("\n=== STEP 0B: Importing Expense_tracker_2026 ===")
    for tr in sorted((ws_dir / "register").glob("*")):
        if tr.suffix.lower() in {".xlsx", ".csv"} and not tr.name.startswith("~$"):
            s = import_expense_tracker(conn, soc_id, tr)
            print(f"  {tr.name}: imported={s.rows_imported}, updated={s.rows_updated}, non_expense={s.non_expense_rows}")

    bills_dir = ws_dir / "All Bills"
    if bills_dir.exists():
        print("\n=== STEP 0C: Indexing All Bills ===")
        b_res = scan_bills_folder(conn, soc_id, bills_dir, fy_start_year=2026)
        print(
            f"  Vouchers indexed: {b_res.vouchers_added}, PDF texts: {b_res.pdf_texts_extracted}, "
            f"Encrypted PDFs: {len(b_res.password_required_files)}"
        )

    print("\n=== MONTHLY RECONCILIATION (Apr -> Nov 2026) ===")
    for mk in MONTHS:
        rec = reconcile_month(conn, soc_id, mk)
        findings = run_rwa_controls(conn, soc_id, mk)
        print(
            f"  {mk} | Bank Debits: {rec['total_bank_debits_count']:3d} ({format_inr(rec['total_bank_debits_paise']):>14s}) "
            f"| Matched: {rec['matched_bank_debits_count']:3d} | Unrecorded: {rec['unrecorded_bank_debits_count']:3d} "
            f"({format_inr(rec['unrecorded_bank_debits_paise']):>13s}) | Findings: {len(findings)}"
        )

    print("\n=== FINAL STITCH & EXPORT ===")
    stitched = stitch_period(conn, soc_id, MONTHS)
    xlsx_path = export_excel_audit_pack(
        conn, soc_id, MONTHS, out_dir / "Statutory_Audit_Pack_FY26-27_Apr-Nov.xlsx"
    )
    md_path = export_markdown_report(
        conn, soc_id, MONTHS, out_dir / "Statutory_Audit_Report_FY26-27_Apr-Nov.md"
    )
    print(f"  Cross-month timing matches resolved: {stitched['cross_month_matches']}")
    print(f"  Total bank outflows: {stitched['total_bank_debits_count']} ({format_inr(stitched['total_bank_debits_paise'])})")
    print(f"  Remaining unrecorded outflows: {stitched['unrecorded_bank_debits_count']} ({format_inr(stitched['unrecorded_bank_debits_paise'])})")
    print(f"  Excel Audit Pack : {xlsx_path}")
    print(f"  Audit Report (MD): {md_path}")
    conn.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
