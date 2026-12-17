# Statutory Expense Audit Design — Sowparnika Sanvi Phase-1 Owners Association (FY 2026–27, Apr–Nov 2026)

**Date:** 2026-12-17  
**Status:** Ready for Approval  
**Workspace:** `/Users/uttamkumar_barik/Documents/Sanvi`

---

## 1. Intent & Why

Prepare a **statutory-auditor-ready expense audit** for Sowparnika Sanvi Phase-1 Owners Association covering **FY 2026–27 (01 Apr 2026 – 24 Nov 2026)**.

The core question the audit must answer with documentary proof:
> *Has every single rupee leaving the society's bank accounts been accurately tracked in `Society_Expense_Register.xlsx`, properly classified, and backed by a verifiable bill/receipt?*

---

## 2. Scope, Goals, Non-Goals & Anti-Goals

### Goals
1. **100% Deterministic Bank Extraction & Balance Tie-Out:** Parse every transaction from both ICICI Bank statements (01 Apr – 24 Nov 2026) and mathematically prove `Opening Balance + Total Credits − Total Debits = Closing Balance` to the exact paisa on every page and for each month.
   - **Corpus Account** (`743001000468`, `Statement_1795504250348005.pdf`, 9 pages)
   - **Operating / Main Account** (`743001000469`, `Statement_1795504373889487.pdf`, 243 pages)
2. **Month-by-Month Sequential Execution (Apr → Nov 2026):** Audit each month in order (`2026-04` through `2026-11`), verifying accuracy before moving to the next month, then stitch all 8 months into a single consolidated FY 2026–27 (Apr–Nov) Statutory Audit Pack.
3. **Phase 1 (Bank ↔ Register Reconciliation):** For each month, match every bank debit (both Corpus and Operating) against `Society_Expense_Register.xlsx` (`2026` sheet + `Non-Expense Transfers` sheet). Identify:
   - **Matched expenses** (bank debit ↔ register row)
   - **Unrecorded bank outflows** (money left the bank, missing from the register)
   - **Unmatched register entries** (booked in register, no bank debit — e.g., credit card swipes, cash payments, duplicates, or wrong dates/amounts)
   - **Non-expense transfers & credit card bridge** (FDs, inter-account transfers, credit card bill payments reconciled against corporate credit card statements found in `All Bills`)
   - **Classification & control exceptions** (Corpus vs. Operating misclassifications, split payments, duplicate bookings, missing approvers)
4. **Phase 2 (Three-Way Bill Vouching via `All Bills`):** For each month, download and OCR/read all bills (`photo_*.jpg` Telegram exports, vendor invoice PDFs, credit card statement PDFs) in Google Drive's `All Bills/<Month>` folder, extract vendor/date/invoice#/amount, match them to that month's register & bank rows, assign sequential Voucher IDs with clickable Drive links, and flag:
   - **Unvouched expenses** (paid from bank / booked in register, no supporting bill found)
   - **Orphan bills** (bill exists in `All Bills`, no corresponding payment/register entry)
   - **Amount/vendor mismatches** (bill amount differs from bank debit or register entry)
   - **Unreadable/blurry bills** (explicitly flagged for human review)
5. **Consolidated Statutory Audit Pack:** Stitch all 8 monthly reconciliations together, resolving cross-month timing differences (e.g., bill dated late April paid in early May, or bank debit on the 30th booked on the 1st), and produce:
   - A standalone Excel workbook (`Statutory_Audit_Pack_FY26-27_Apr-Nov.xlsx`)
   - A concise Executive Statutory Audit Report (`Statutory_Audit_Report_FY26-27_Apr-Nov.md`)

### Non-Goals
- **Jan–Mar 2026 (FY 2025–26):** Outside the bank statement period (01 Apr – 24 Nov 2026). Excluded from bank reconciliation (only referenced if an April bank debit settles a March bill/invoice).
- **Detailed Income / Flat-wise Maintenance Collection Audit:** Bank credits will be totaled and tied out to prove closing balances (and any vendor refunds/reversals or inter-account transfers identified), but resident-by-resident dues reconciliation is out of scope.
- **Editing the Original Register:** `Society_Expense_Register.xlsx` is treated as read-only evidence (and per its User Guide, must never be opened/resaved in Google Sheets). All audit outputs are written to new standalone files.
- **Telegram API Integration:** Confirmed unnecessary because all corresponding Telegram receipt photos and PDFs are already stored in Google Drive under `All Bills`.

### Anti-Goals (Failure Conditions)
- **Guessing blurry receipt numbers or amounts:** Any receipt image that cannot be read with high confidence MUST be marked `LOW_CONFIDENCE` or `UNREADABLE` for human verification — never fabricated.
- **Double-counting credit card spend:** Individual credit card purchases AND the bank payment settling the credit card bill must never both be counted as expenses.
- **Unverified PDF parsing:** Proceeding with reconciliation if parsed bank transactions do not tie out to the statement's running balance to ₹0.00.
- **Rushing past anomalies:** Moving to the next month without documenting every unmatched debit and major exception.

---

## 3. Data Sources & Constraints

| Source | Location | Notes / Constraints |
|---|---|---|
| Corpus Bank Statement | Drive (`14wr3qKMrYDnQ9A-jgvpJbvxkgYrOt0Fj`) | ICICI `743001000468`, 01 Apr – 24 Nov 2026, 9 pages, 58 txns |
| Operating Bank Statement | Drive (`1EJSQoU9kYPk8abfSp5BzGfXx0bMglcxV`) | ICICI `743001000469`, 01 Apr – 24 Nov 2026, 243 pages |
| Expense Register | Drive (`1Mu8QvVsJlYCgfybJSOFGoUC5cIlQf1nJ`) | `Society_Expense_Register.xlsx` — sheets `2026`, `Non-Expense Transfers`, `Audit Findings` (prior audit dated 21-Nov-2026) |
| Bills & Receipts | Drive `All Bills` (`1GxjyWYYAdri9exEYqTKppxBHyneyyO9N`) | Monthly folders `April` through `Novenber` (note typo in folder name). Contains Telegram `photo_*.jpg`, vendor PDFs, and Corporate Credit Card statement PDFs. Generic filenames require OCR/vision extraction. |

**Period Constraint:** Both bank statements end on **24 Nov 2026**, so November 2026 is audited as a partial month (`01 Nov – 24 Nov 2026`). Register entries dated after 24 Nov 2026 (if any) are explicitly separated as "Post-Statement Cutoff".

---

## 4. Approaches Considered

1. **Option 1 — Two-Way Bank-to-Book Only:** Parse both statements and reconcile debits against `Society_Expense_Register.xlsx`. Fast and deterministic, but leaves `All Bills` unvouched and does not close the missing-receipts finding for the statutory auditor.
2. **Option 2 — Phased Three-Way Audit, Month-by-Month *(Selected)*:** Establish a verified bank-to-book foundation (Phase 1) and bill vouching (Phase 2) sequentially for each month from April to November 2026, verifying accuracy at each month before stitching into the consolidated Statutory Audit Pack.
3. **Option 3 — All-at-Once Three-Way Audit:** Download and OCR every file across all 8 months upfront before producing any reconciliation. Rejected because it delays visibility into core bank-to-book gaps and makes error isolation harder.

---

## 5. Audit Workflow & Architecture

### Workspace Layout (`/Users/uttamkumar_barik/Documents/Sanvi/`)
- `data/statements/` — Downloaded bank statement PDFs + verified parsed CSV/JSON ledgers.
- `data/register/` — Read-only snapshot of `Society_Expense_Register.xlsx` + normalized CSV/JSON tables.
- `data/bills/2026-04/` … `2026-11/` — Monthly bills downloaded from `All Bills/<Month>` + Drive file ID/URL manifest + extracted OCR metadata JSON.
- `scripts/` — Reusable Python scripts for bank PDF extraction & balance verification, register normalization, reconciliation engine, and Excel/Markdown report generation.
- `audit_output/months/2026-04/` … `2026-11/` — Per-month reconciliation workbooks/CSVs, voucher index, and monthly audit summary memo.
- `audit_output/consolidated/` — Final stitched `Statutory_Audit_Pack_FY26-27_Apr-Nov.xlsx` and `Statutory_Audit_Report_FY26-27_Apr-Nov.md`.

### Step 0: Foundation Parsing & Mathematical Verification (One-Time)
- Extract every transaction row from both ICICI PDFs (Corpus + Operating) into structured CSV/JSON.
- Verify on **every single row**: `prev_balance + credit − debit == running_balance` (tolerance: `0.00`).
- Verify total transaction count, opening balance, total credits, total debits, and closing balance against the PDF header/footer.
- Normalize `Society_Expense_Register.xlsx` (`2026` + `Non-Expense Transfers`) preserving exact Excel row numbers as audit references.

### Monthly Sequence (`2026-04` → `2026-11`)
For each month in chronological order:
1. **Phase 1 — Bank ↔ Register Reconciliation:**
   - Filter Corpus & Operating debits for that month.
   - Match against register rows (`2026` + `Non-Expense Transfers`) using tiered rules:
     - **Tier 1 (Exact):** Exact amount + date within ±3 days + vendor/description token match.
     - **Tier 2 (Amount + Window):** Exact amount + date within ±7 days (flagged for description check).
     - **Tier 3 (Split / Consolidated / TDS-Net):** Multiple bank debits summing to one register entry, one bank debit covering multiple register rows (e.g., credit card bill payment ↔ credit card statement line items), or **TDS-net matches** (`bank_debit == gross_invoice − TDS` at standard Indian contractor/professional rates 1%, 2%, 10% under Sec 194C/194J, cross-checked against government/NSDL TDS challan debits).
   - Segregate **Petty Cash / Cash Withdrawals** into a monthly Petty Cash Imprest Roll-Forward (`Opening Cash + Bank Cash Withdrawals − Cash Register Expenses = Closing Cash`).
   - Separate and classify **Unrecorded Bank Debits** and **Unmatched Register Entries**.
2. **Phase 2 — Bill Vouching (`All Bills/<Month>`):**
   - List all files in the month's Drive folder (capturing Drive File ID and web URL) and download them locally.
   - Identify any **Corporate Credit Card Statements** first (to reconcile credit card register entries against the card bill payment; if any CC statement PDF is password-protected, pause and request the password).
   - Extract metadata (date, vendor, invoice/receipt number, total amount, confidence level: `HIGH` / `MEDIUM` / `LOW` / `UNREADABLE`) from every PDF and `photo_*.jpg` bill using local PDF extraction and direct multimodal inspection (no external third-party OCR APIs).
   - Match bills to that month's register/bank rows, assign Voucher IDs (e.g., `VCH-2026-04-001`), and record **Unvouched Payments**, **Orphan Bills**, and **Amount Discrepancies**.
3. **Monthly Accuracy Checkpoint & Override Loop:**
   - Present a concise **in-chat Monthly Audit Brief** (Bank Tie-Out, Match Rate, Unrecorded Bank Debits, Unmatched Register Rows, Vouching Coverage, and items needing human judgment) alongside saved files under `audit_output/months/2026-MM/`.
   - Record any resolutions or clarifications provided by the user into `audit_output/months/2026-MM/overrides.json` so re-runs and the final stitch merge them cleanly without losing prior work.

### Final Stitch (Apr–Nov 2026 Consolidation)
- Cross-match any remaining **Unrecorded Bank Debits** and **Unmatched Register Entries** across adjacent months (catching month-end timing differences, e.g., paid 30 Apr / booked 01 May, or bill filed in adjacent month's folder).
- Apply **Standard Indian RWA Statutory Audit Standards**:
  - **Cash-Anchored Tie-Out with Accrual Cut-Off Disclosures:** Prove bank cash flows to ₹0.00, while explicitly separating FY 2025–26 prior-period settlements (e.g., March bills/card swipes paid in April) and FY 2026–27 unpaid payables (e.g., Nov 1–24 card swipes unpaid as of 24 Nov) in a dedicated Cut-Off & Credit Card Bridge.
  - **Fund Separation (Corpus vs. Operating):** Flag any routine operating expense paid from Corpus (`743001000468`) and note any major CapEx/statutory compliance spend paid from Operating (`743001000469`).
  - **Approval Controls:** Check the register's `Approved By` column and flag high-value payments **≥ ₹25,000** lacking dual/MC sign-off evidence.
- Build `Statutory_Audit_Pack_FY26-27_Apr-Nov.xlsx` with 8 auditor-ready tabs:
  1. `Executive Summary & Tie-Out` (Corpus + Operating monthly & cumulative opening/credits/debits/closing)
  2. `Bank-to-Book Ledger` (every bank debit with match status, register row#, voucher ID, Drive link)
  3. `Unrecorded Bank Outflows` (action list for Treasurer/Committee)
  4. `Unmatched Register Entries` (credit card swipes, duplicates, timing items)
  5. `Credit Card & Cut-Off Bridge` (card bill payments vs. card statements vs. register CC rows + FY boundary cut-off)
  6. `Petty Cash Roll-Forward` (bank cash withdrawals vs. cash register expenses)
  7. `Voucher Index` (all `All Bills` files with extracted vendor/date/amount, linked transaction, and clickable Drive URL)
  8. `Audit Findings & Controls` (building on the existing 21-Nov-2026 `Audit Findings` tab)
- Write `Statutory_Audit_Report_FY26-27_Apr-Nov.md` (statutory auditor's management letter format: Scope & Tie-Out, Materiality & Key Gaps, Corpus vs. Operating Separation, Vouching Coverage, TDS & Control Observations, and Pre-Audit Action Checklist).

---

## 6. Design Calls Locked In (Standard Indian RWA Defaults + Agent Calls)

1. **Accounting Basis:** Cash-anchored bank tie-out (₹0.00 variance) with explicit Accrual Cut-Off & Credit Card Payable disclosures for March-paid-in-April and Nov-unpaid boundary items.
2. **Fund Separation & Approval Rules:** Corpus strictly for CapEx/major statutory compliance; Operating for routine OpEx; flag missing approvals and highlight payments **≥ ₹25,000** for dual/MC sign-off review.
3. **Petty Cash Roll-Forward:** Track cash withdrawals vs. cash register expenses in an imprest roll-forward schedule.
4. **TDS-Aware Matching:** Recognize 1%/2%/10% contractor/professional TDS nets against gross invoices and cross-check TDS challan debits.
5. **Local/Direct Bill Extraction:** Local PDF parsing + direct multimodal vision inspection of `All Bills` (no external third-party OCR APIs; pause if any CC PDF is password-protected).
6. **Iterative Monthly Overrides:** Save monthly checkpoint decisions in `overrides.json` per month so the final stitch automatically incorporates every confirmed resolution.
7. **Complete Vouching & Read-Only Register:** Vouch all Apr–Nov bills in `All Bills`; keep original `Society_Expense_Register.xlsx` untouched and deliver standalone audit files locally under `/Users/uttamkumar_barik/Documents/Sanvi/audit_output/` (uploading to Drive only if requested).
8. **What is left to the implementation plan:** Specific Python libraries and exact script decomposition.
