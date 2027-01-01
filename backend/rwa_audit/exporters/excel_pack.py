"""8-tab Statutory Audit Pack Excel exporter using openpyxl."""

from __future__ import annotations

from pathlib import Path
import sqlite3

import openpyxl
from openpyxl.styles import Alignment, Font, PatternFill

from rwa_audit.branding import COPYRIGHT_LINE
from rwa_audit.engine.receipt_reviews import reconciled_receipt_reviews
from rwa_audit.engine.card_reconciliation import get_card_period
from rwa_audit.licensing import DRAFT_BANNER
from rwa_audit.exporters.period_balances import included_period_balances
from rwa_audit.exporters.safe_cells import store_formulas_as_text
from rwa_audit.exporters.statements import SIGNATORIES, build_statements, signoff_facts
from rwa_audit.money import format_inr, from_paise

_HEADER_FILL = PatternFill(start_color="1F4E78", end_color="1F4E78", fill_type="solid")
_HEADER_FONT = Font(color="FFFFFF", bold=True, size=10)
_TITLE_FONT = Font(bold=True, size=13, color="1F4E78")
_INR_FMT = '₹#,##,##0.00'


def _style_headers(ws, row_idx: int, col_count: int):
    for c in range(1, col_count + 1):
        cell = ws.cell(row=row_idx, column=c)
        cell.fill = _HEADER_FILL
        cell.font = _HEADER_FONT
        cell.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
    ws.freeze_panes = f"A{row_idx + 1}"


def _auto_widths(ws):
    for col in ws.columns:
        max_len = 10
        col_letter = col[0].column_letter
        for cell in col[:200]:
            val = str(cell.value or "")
            if len(val) > max_len:
                max_len = min(len(val), 48)
        ws.column_dimensions[col_letter].width = max_len + 3


def export_excel_audit_pack(
    conn: sqlite3.Connection,
    society_id: int,
    months: list[str],
    out_path: Path,
    draft: bool = False,
) -> Path:
    """Export the 8-tab Statutory Audit Pack Excel workbook."""
    out_path = Path(out_path)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    placeholders = ",".join("?" for _ in months) if months else "''"
    month_args = tuple(months) if months else ()

    soc = conn.execute("SELECT * FROM societies WHERE id = ?", (society_id,)).fetchone()
    soc_name = soc["name"] if soc else "RWA Society"
    fy = soc["financial_year"] if soc else "FY 2026-27"

    wb = openpyxl.Workbook()

    # Tab 1: Executive Summary & Tie-Out
    ws1 = wb.active
    ws1.title = "Executive Summary & Tie-Out"
    ws1["A1"] = f"{soc_name} — Statutory Expense Audit Pack ({fy})"
    ws1["A1"].font = _TITLE_FONT
    ws1["A2"] = f"Audit Period Months: {', '.join(months)}"
    ws1["A3"] = (
        "Balances are measured immediately before the first and after the last included "
        "transaction; source-statement verification covers the full imported statement."
    )
    ws1.append([
        "Fund Type", "Account Number", "Account Name",
        "Opening Balance (₹)", "Total Credits (₹)", "Total Debits (₹)",
        "Closing Balance (₹)", "Source Statement Verified (₹0.00)",
    ])
    _style_headers(ws1, 4, 8)
    for acct in conn.execute("SELECT * FROM bank_accounts WHERE society_id = ? ORDER BY fund_type", (society_id,)):
        period_opening, period_closing = included_period_balances(conn, acct["id"], months)
        sums = conn.execute(
            f"""
            SELECT COALESCE(SUM(credit_paise), 0) as cr, COALESCE(SUM(debit_paise), 0) as dr
            FROM bank_transactions
            WHERE account_id = ? AND month_key IN ({placeholders})
            """,
            (acct["id"], *month_args),
        ).fetchone()
        ws1.append([
            acct["fund_type"],
            acct["account_no"],
            acct["account_name"],
            float(from_paise(period_opening)) if period_opening is not None else None,
            float(from_paise(sums["cr"])),
            float(from_paise(sums["dr"])),
            float(from_paise(period_closing)) if period_closing is not None else None,
            "YES (0.00 variance)" if acct["balance_verified"] else "NO",
        ])
        for col_i in (4, 5, 6, 7):
            ws1.cell(row=ws1.max_row, column=col_i).number_format = _INR_FMT
    ws1.append([])
    ws1.append([COPYRIGHT_LINE])
    _auto_widths(ws1)

    # Tab 2: Bank-to-Book Ledger
    ws2 = wb.create_sheet("Bank-to-Book Ledger")
    ws2.append([
        "Month", "Fund", "Bank Date", "Txn ID", "Narration",
        "Bank Debit (₹)", "Allocated Expense (₹)", "Classification", "Match Tier", "TDS (₹)",
        "Register Row#", "Vendor", "Category", "Voucher Code", "Audit Status", "Notes",
    ])
    _style_headers(ws2, 1, 16)
    ledger_rows = conn.execute(
        f"""
        SELECT bt.id as bank_id, bt.month_key, ba.fund_type, bt.txn_date, bt.txn_id, bt.narration,
               bt.debit_paise, bt.classification,
               COALESCE(rm.match_tier, 'UNMATCHED') as match_tier,
               COALESCE(rm.tds_paise, 0) as tds_paise,
               ee.id AS expense_entry_id, ee.source_row_no, ee.vendor_name, ee.category, ee.amount_paise as exp_amount_paise,
               v.voucher_code, rm.notes
        FROM bank_transactions bt
        JOIN bank_accounts ba ON ba.id = bt.account_id
        LEFT JOIN reconciliation_matches rm ON rm.bank_txn_id = bt.id
        LEFT JOIN expense_entries ee ON ee.id = rm.expense_entry_id
        LEFT JOIN vouchers v ON v.id = rm.voucher_id
        WHERE ba.society_id = ? AND bt.month_key IN ({placeholders}) AND bt.debit_paise > 0
        ORDER BY bt.txn_date, bt.id, rm.id
        """,
        (society_id, *month_args),
    ).fetchall()
    reviews = {row["id"]: row for row in reconciled_receipt_reviews(conn, society_id, months)}
    seen_bank_ids: set[int] = set()
    for r in ledger_rows:
        is_first_leg = r["bank_id"] not in seen_bank_ids
        seen_bank_ids.add(r["bank_id"])
        bank_debit_val = float(from_paise(r["debit_paise"])) if is_first_leg else 0.0
        alloc_val = (
            float(from_paise(r["exp_amount_paise"])) if r["exp_amount_paise"] is not None
            else 0.0 if r["classification"] == "CC_BILL_PAYMENT" else bank_debit_val
        )
        if r["classification"] == "UNMATCHED":
            audit_status = "UNRECORDED BANK OUTFLOW"
        elif r["expense_entry_id"] in reviews:
            review_status = reviews[r["expense_entry_id"]]["receipt_review_status"]
            audit_status = {
                "verified": "RECONCILED — RECEIPT VERIFIED",
                "suggested": "RECONCILED — SUGGESTED RECEIPT NEEDS REVIEW",
                "unlinked": "RECONCILED — RECEIPT UNLINKED; NEEDS REVIEW",
            }[review_status]
        else:
            audit_status = f"RECONCILED ({r['classification']})"
        ws2.append([
            r["month_key"], r["fund_type"], r["txn_date"], r["txn_id"], r["narration"],
            bank_debit_val, alloc_val, r["classification"], r["match_tier"],
            float(from_paise(r["tds_paise"])) if is_first_leg else 0.0,
            r["source_row_no"] or "",
            r["vendor_name"] or "", r["category"] or "",
            (reviews[r["expense_entry_id"]]["voucher_code"] if r["expense_entry_id"] in reviews else r["voucher_code"]) or "",
            audit_status, r["notes"] or "",
        ])
        ws2.cell(row=ws2.max_row, column=6).number_format = _INR_FMT
        ws2.cell(row=ws2.max_row, column=7).number_format = _INR_FMT
        ws2.cell(row=ws2.max_row, column=10).number_format = _INR_FMT
    _auto_widths(ws2)

    # Tab 3: Unrecorded Bank Outflows
    ws3 = wb.create_sheet("Unrecorded Bank Outflows")
    ws3.append(["Month", "Fund", "Bank Date", "Txn ID", "Debit (₹)", "Narration", "Source Page"])
    _style_headers(ws3, 1, 7)
    for r in conn.execute(
        f"""
        SELECT bt.month_key, ba.fund_type, bt.txn_date, bt.txn_id,
               bt.debit_paise, bt.narration, bt.source_page
        FROM bank_transactions bt
        JOIN bank_accounts ba ON ba.id = bt.account_id
        WHERE ba.society_id = ? AND bt.month_key IN ({placeholders})
          AND bt.debit_paise > 0 AND bt.classification = 'UNMATCHED'
        ORDER BY bt.txn_date, bt.id
        """,
        (society_id, *month_args),
    ):
        ws3.append([
            r["month_key"], r["fund_type"], r["txn_date"], r["txn_id"],
            float(from_paise(r["debit_paise"])), r["narration"], r["source_page"],
        ])
        ws3.cell(row=ws3.max_row, column=5).number_format = _INR_FMT
    _auto_widths(ws3)

    # Tab 4: Unmatched Register Entries
    ws4 = wb.create_sheet("Unmatched Register Entries")
    ws4.append([
        "Month", "Row#", "Date", "Category", "Vendor", "Description",
        "Payment Method", "Amount (₹)", "Approved By", "Likely Reason",
    ])
    _style_headers(ws4, 1, 10)
    matched_e = {
        r[0]
        for r in conn.execute(
            "SELECT expense_entry_id FROM reconciliation_matches WHERE society_id = ? AND expense_entry_id IS NOT NULL AND bank_txn_id IS NOT NULL",
            (society_id,),
        )
    }
    for e in conn.execute(
        f"""
        SELECT * FROM expense_entries
        WHERE society_id = ? AND month_key IN ({placeholders}) AND is_non_expense_transfer = 0
        ORDER BY txn_date, source_row_no
        """,
        (society_id, *month_args),
    ):
        if e["id"] in matched_e:
            continue
        pm = (e["payment_method"] or "").lower()
        reason = "Credit Card Swipe (see CC Bridge)" if "credit" in pm else (
            "Cash Expense (see Petty Cash)" if "cash" in pm else "No matching bank debit"
        )
        ws4.append([
            e["month_key"], e["source_row_no"], e["txn_date"], e["category"],
            e["vendor_name"], e["description"], e["payment_method"],
            float(from_paise(e["amount_paise"])), e["approved_by"], reason,
        ])
        ws4.cell(row=ws4.max_row, column=8).number_format = _INR_FMT
    _auto_widths(ws4)

    # Tab 5: Credit Card & Cut-Off Bridge
    ws5 = wb.create_sheet("Credit Card & Cut-Off Bridge")
    ws5.append([
        "Evidence", "Period / date", "Reference", "Amount (₹)", "Allocation / summary",
        "Review status", "Receipt status", "Bank evidence", "Issues",
    ])
    _style_headers(ws5, 1, 9)
    card = get_card_period(conn, society_id, months)
    for statement in card["statements"]:
        due = statement["total_due_paise"]
        payment = statement["bank_payment"]
        summary = "; ".join(
            f"{label}: {format_inr(statement[key]) if statement[key] is not None else 'unknown'}"
            for label, key in (("Opening", "opening_paise"), ("Purchases", "purchases_paise"),
                               ("Payments and credits", "payments_credits_paise"))
        )
        ws5.append([
            "Statement", f"{statement['period_start'] or 'unknown'} – {statement['period_end'] or 'unknown'}",
            f"#{statement['id']}", float(from_paise(due)) if due is not None else "unknown", summary,
            f"balance: {statement['balance_status']}; settlement: {statement['settlement_status']}",
            "", f"#{payment['id']} {payment['txn_date']} {format_inr(payment['debit_paise'])}" if payment else "",
            "; ".join(statement["issues"]),
        ])
    for purchase in card["purchases"]:
        ws5.append([
            "Purchase", purchase["txn_date"], purchase["merchant"], float(from_paise(purchase["amount_paise"])),
            f"Tracker #{purchase['expense_entry_id']}" if purchase["expense_entry_id"] is not None else "",
            purchase["purchase_status"], purchase["receipt_status"],
            f"Receipt #{purchase['voucher_id']}" if purchase["voucher_id"] is not None else "", "",
        ])
    for allocation in card["allocations"]:
        distribution = "; ".join(f"{key}: {format_inr(value)}" for key, value in sorted(allocation["months"].items()))
        ws5.append([
            "Allocation", allocation["txn_date"], f"Tracker #{allocation['expense_entry_id']}",
            float(from_paise(allocation["amount_paise"])), distribution, allocation["review_status"],
            "", "", "Proposed allocations are not accounting adjustments.",
        ])
    for payment in card["unmatched_bank_payments"]:
        ws5.append([
            "Unmatched payment", payment["txn_date"], f"#{payment['id']}", float(from_paise(payment["debit_paise"])),
            "", "review", "", payment["narration"], "",
        ])
    for row in ws5.iter_rows(min_row=2, min_col=4, max_col=4):
        row[0].number_format = _INR_FMT
    _auto_widths(ws5)

    # Tab 6: Petty Cash Roll-Forward
    ws6 = wb.create_sheet("Petty Cash Roll-Forward")
    ws6.append(["Month", "Opening Cash (₹)", "Bank Cash Withdrawals (₹)", "Cash Expenses (₹)", "Closing Cash (₹)"])
    _style_headers(ws6, 1, 5)
    running_pc = int(soc["opening_petty_cash_paise"]) if soc else 0
    for mk in months:
        wd = conn.execute(
            """
            SELECT COALESCE(SUM(bt.debit_paise), 0)
            FROM bank_transactions bt
            JOIN bank_accounts ba ON ba.id = bt.account_id
            WHERE ba.society_id = ? AND bt.month_key = ? AND bt.classification = 'PETTY_CASH_WITHDRAWAL'
            """,
            (society_id, mk),
        ).fetchone()[0]
        ce = conn.execute(
            """
            SELECT COALESCE(SUM(amount_paise), 0)
            FROM expense_entries
            WHERE society_id = ? AND month_key = ? AND is_non_expense_transfer = 0
              AND LOWER(payment_method) LIKE '%cash%'
            """,
            (society_id, mk),
        ).fetchone()[0]
        closing = running_pc + wd - ce
        ws6.append([
            mk,
            float(from_paise(running_pc)),
            float(from_paise(wd)),
            float(from_paise(ce)),
            float(from_paise(closing)),
        ])
        for c in (2, 3, 4, 5):
            ws6.cell(row=ws6.max_row, column=c).number_format = _INR_FMT
        running_pc = closing
    _auto_widths(ws6)

    # Tab 7: Voucher Index
    ws7 = wb.create_sheet("Voucher Index")
    ws7.append([
        "Voucher Code", "Month", "File Name", "Type", "Extraction Mode",
        "PDF Invoice #", "PDF Amount (₹)", "Linked Status", "Local Path / Drive Link",
    ])
    _style_headers(ws7, 1, 9)
    linked_v = {
        r[0]
        for r in conn.execute(
            "SELECT voucher_id FROM reconciliation_matches WHERE society_id = ? AND voucher_id IS NOT NULL",
            (society_id,),
        )
    }
    for v in conn.execute(
        f"""
        SELECT * FROM vouchers
        WHERE society_id = ? AND month_key IN ({placeholders})
        ORDER BY month_key, voucher_code
        """,
        (society_id, *month_args),
    ):
        link_val = v["drive_url"] or v["file_path"]
        if v["ocr_confidence"] == "PASSWORD_REQUIRED":
            v_status = "LOCKED PDF — VERIFY MANUALLY"
        elif v["id"] in linked_v:
            v_status = "LINKED"
        else:
            v_status = "ORPHAN / UNLINKED"
        ws7.append([
            v["voucher_code"], v["month_key"], v["file_name"], v["file_type"],
            v["ocr_confidence"], v["ocr_invoice_no"], float(from_paise(v["ocr_amount_paise"])),
            v_status,
            link_val,
        ])
        ws7.cell(row=ws7.max_row, column=7).number_format = _INR_FMT
    _auto_widths(ws7)

    # Tab 8: Audit Findings & Controls
    ws8 = wb.create_sheet("Audit Findings & Controls")
    ws8.append(["Month", "Severity", "Area", "Finding", "Impact (₹)", "Evidence", "Status"])
    _style_headers(ws8, 1, 7)
    for f in conn.execute(
        f"""
        SELECT * FROM audit_findings
        WHERE society_id = ? AND month_key IN ({placeholders})
        ORDER BY month_key, severity, id
        """,
        (society_id, *month_args),
    ):
        ws8.append([
            f["month_key"], f["severity"], f["area"], f["finding"],
            float(from_paise(f["impact_paise"])), f["evidence"], f["status"],
        ])
        ws8.cell(row=ws8.max_row, column=5).number_format = _INR_FMT
    _auto_widths(ws8)

    _add_statement_sheets(wb, conn, society_id, months, draft)

    store_formulas_as_text(wb)
    wb.save(out_path)
    return out_path


def _money_row(ws, label, paise, bold=False):
    ws.append([label, float(from_paise(paise))])
    ws.cell(row=ws.max_row, column=2).number_format = _INR_FMT
    if bold:
        ws.cell(row=ws.max_row, column=1).font = Font(bold=True)
        ws.cell(row=ws.max_row, column=2).font = Font(bold=True)


_NEW_SHEETS = ("Receipts & Payments", "Income & Expenditure", "Sign-off")


def _statement_warnings(st: dict) -> list[str]:
    notes = []
    if st["gap_months"]:
        notes.append(f"WARNING: months not selected but between the selected months: {', '.join(st['gap_months'])}. Their cash movement is inside the difference.")
    if st["incomplete_accounts"]:
        notes.append(f"WARNING: no balance history for account(s) {', '.join(st['incomplete_accounts'])}; their balance is counted as ₹0.")
    return notes


def _add_statement_sheets(wb, conn, society_id: int, months: list[str], draft: bool = False) -> None:
    st = build_statements(conn, society_id, months)
    facts = signoff_facts(conn, society_id, months)

    rp = wb.create_sheet("Receipts & Payments")
    rp["A1"] = f"Receipts & Payments — {facts['society']} ({facts['financial_year']})"
    rp["A1"].font = _TITLE_FONT
    rp.append([st["basis"]])
    rp.append([])
    rp.append(["Particulars", "Amount (₹)"])
    _style_headers(rp, 4, 2)
    _money_row(rp, "Opening bank balance (all accounts)", st["opening_total_paise"], bold=True)
    rp.append(["RECEIPTS"])
    for r in st["receipts"]:
        _money_row(rp, f"  {r['category'].replace('_', ' ').title()}", r["amount_paise"])
    _money_row(rp, "Total receipts", st["total_receipts_paise"], bold=True)
    rp.append(["PAYMENTS (per expense register)"])
    for p in st["payments"]:
        _money_row(rp, f"  {p['category']}", p["amount_paise"])
    _money_row(rp, "Total payments", st["total_payments_paise"], bold=True)
    _money_row(rp, "Reconciling difference = closing − (opening + receipts − payments)", st["reconciling_difference_paise"])
    rp.append(["  Positive: bank holds more than the register explains. Negative: bank paid out more. Causes: bank debits missing from the register (see 'Unrecorded Bank Outflows'), fixed-deposit movements, card/petty-cash timing, months left out of the selection."])
    for note in _statement_warnings(st):
        rp.append([note])
        rp.cell(row=rp.max_row, column=1).font = Font(bold=True, color="C00000")
    _money_row(rp, "Closing bank balance (all accounts)", st["closing_total_paise"], bold=True)
    for a in st["accounts"]:
        rp.append([
            f"  {a['fund_type']} {a['account_no']} closing",
            float(from_paise(a["closing_paise"])) if a["closing_paise"] is not None else None,
        ])
        rp.cell(row=rp.max_row, column=2).number_format = _INR_FMT
    _auto_widths(rp)

    ie = wb.create_sheet("Income & Expenditure")
    ie["A1"] = f"Income & Expenditure — {facts['society']} ({facts['financial_year']})"
    ie["A1"].font = _TITLE_FONT
    ie.append([st["basis"]])
    ie.append([])
    ie.append(["Particulars", "Amount (₹)"])
    _style_headers(ie, 4, 2)
    ie.append(["INCOME"])
    for r in st["income"]:
        _money_row(ie, f"  {r['category'].replace('_', ' ').title()}", r["amount_paise"])
    _money_row(ie, "Total income", st["total_income_paise"], bold=True)
    ie.append(["EXPENDITURE"])
    for p in st["payments"]:
        _money_row(ie, f"  {p['category']}", p["amount_paise"])
    _money_row(ie, "Total expenditure", st["total_payments_paise"], bold=True)
    _money_row(ie, "Surplus / (deficit) for the period", st["surplus_paise"], bold=True)
    if st["non_income_receipts"]:
        ie.append([])
        ie.append(["Received but NOT income (shown on Receipts & Payments only)"])
        for r in st["non_income_receipts"]:
            _money_row(ie, f"  {r['category'].replace('_', ' ').title()}", r["amount_paise"])
    _auto_widths(ie)

    so = wb.create_sheet("Sign-off")
    title = so.cell(row=1, column=1)
    title.value = f"Sign-off — {facts['society']} ({facts['financial_year']})"
    title.font = _TITLE_FONT
    so.append(["Months covered", ", ".join(facts["months"])])
    so.append(["Generated on", facts["generated_on"]])
    so.append(["Bills linked", f"{facts['bills_linked']} of {facts['bills_total']}"])
    f = facts["open_findings"]
    so.append(["Open findings", f"High {f.get('High', 0)} · Medium {f.get('Medium', 0)} · Low {f.get('Low', 0)}"])
    so.append(["Statement figures fingerprint (SHA-256)", st["fingerprint"]])
    so.append([])
    for role, verb in SIGNATORIES:
        so.append([role, f"{verb}: ______________________  Date: ____________"])
        if role == "Statutory Auditor":
            so.append(["", "Membership No: ______________  Firm: ______________________"])
            so.append(["", "Remarks: ______________________________________________"])
        so.append([])
    so.append([COPYRIGHT_LINE])
    _auto_widths(so)

    if draft:
        # New sheets take the banner as a first row. The original eight keep their cell layout
        # (downstream tools read fixed cells), so they get it beside row 1 and on the title.
        for sheet in wb.worksheets:
            sheet.sheet_properties.tabColor = "C00000"
            sheet.oddHeader.center.text = "DRAFT — UNLICENSED COPY"
            if sheet.title in _NEW_SHEETS:
                frozen = sheet.freeze_panes
                sheet.insert_rows(1)
                sheet["A1"] = DRAFT_BANNER
                sheet["A1"].font = Font(bold=True, color="C00000", size=12)
                if frozen:
                    stem = frozen.rstrip("0123456789")
                    sheet.freeze_panes = f"{stem}{int(frozen[len(stem):]) + 1}"
            else:
                cell = sheet.cell(row=1, column=sheet.max_column + 1, value=DRAFT_BANNER)
                cell.font = Font(bold=True, color="C00000", size=12)
        summary = wb["Executive Summary & Tie-Out"]
        summary["A1"] = f"DRAFT — UNLICENSED COPY · {summary['A1'].value}"
