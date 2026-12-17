# Product Design: RWA Statutory Audit & Expense Manager (Desktop App)

**Date:** 2026-12-17  
**Status:** Ready for Approval  
**Workspace:** `/Users/uttamkumar_barik/Documents/Sanvi`

---

## 1. Intent & Vision

Build a **reusable, local-first, cross-platform desktop application (macOS & Windows)** for Indian Resident Welfare Associations (RWAs) and Cooperative Housing Societies.

It solves two linked annual problems:
- **Phase 1 (Build First — Statutory Audit Engine & Review UI):** A society manager or treasurer points the app at a local folder containing bank statement PDFs, the society's expense register (`.xlsx`), and monthly receipt/bill folders. The app deterministically reconciles bank outflows against the register and bills **month-by-month**, lets the user review and resolve exceptions side-by-side with receipt images, and exports a **statutory-auditor-ready Excel Audit Pack & Executive Report**.
  - *Immediate validation:* Phase 1 will be proved end-to-end on Sowparnika Sanvi Phase-1 Owners Association's real FY 2026–27 data (01 Apr – 24 Nov 2026).
- **Phase 2 (Build Second — Daily Expense Logger & One-Click Google Drive Backup):** Replaces fragile manual Excel editing for next year. The society manager logs daily expenses and attaches bill photos directly in the app (stored in a local SQLite database with `.xlsx` export on demand), and clicks a single **Sync** button to back up the database, receipts, and reports to a user-chosen Google Drive folder.

---

## 2. Core Product Principles (Non-Negotiables)

1. **One-Click Install & Launch (Zero Config):**
   - Distributed as a standard macOS `.dmg` and Windows `.exe` installer.
   - The Python backend is bundled inside the Electron app. The end user **never** installs Python, Node.js, Tesseract, or edits config files.
   - Double-clicking the app icon starts the local engine automatically on a free `127.0.0.1` port and opens the desktop UI immediately.
2. **OS-Agnostic (macOS & Windows):**
   - All file paths use Python `pathlib` and UTF-8 encoding.
   - No heavy local OCR binaries or ONNX models required (keeps installers lean, fast to start, and 100% consistent across Apple Silicon Mac, Intel Mac, and Windows).
   - App state and SQLite DB live in the OS-standard application data directory (`~/Library/Application Support/RWAudit` on macOS, `%APPDATA%\RWAudit` on Windows) or inside the user's chosen workspace folder.
3. **Local-First, Zero Ongoing Cost & Private:**
   - **No online LLM / paid cloud OCR APIs** — zero per-receipt API cost.
   - All bank statements, expense ledgers, and receipt images remain strictly on the society's machine.
   - Original source files (`.xlsx`, `.pdf`, receipt photos) are **read-only** — never overwritten.
4. **Auditor-Grade Accuracy (Indian RWA Standards):**
   - Exact `Decimal` arithmetic everywhere (zero floating-point rounding drift).
   - Bank statement parsing must prove `Opening + Credits − Debits == Closing` and row-by-row running balance to **₹0.00** before reconciliation proceeds.
   - Blurry or unreadable receipts are explicitly marked `LOW_CONFIDENCE` or `UNREADABLE` for human review — never fabricated.

---

## 3. Tech Stack (Approved — Option A)

| Layer | Technology | Rationale |
|---|---|---|
| **Desktop Shell** | Electron + `electron-builder` | Mature cross-platform `.dmg` (Mac) & `.exe` (Windows) packaging; auto-manages local backend lifecycle (start on free port, health check, clean shutdown on quit). |
| **Frontend UI** | React 18 + TypeScript + Vite + Tailwind CSS + TanStack Table | Fast, clean accounting tables, side-by-side receipt/PDF viewer, monthly review workflows, and Phase 2 expense entry forms. |
| **Backend / Audit Engine** | Python 3.11+ + FastAPI + Uvicorn (packaged via PyInstaller sidecar) | Best-in-class ecosystem for Indian bank PDFs (`pdfplumber`/`pypdf`), exact `Decimal` math, and formatted Excel (`openpyxl`). No brittle local OCR needed. |
| **Local Storage** | SQLite (single `.db` file per society workspace, versioned SQL migrations) | Zero-setup, ACID-safe, portable across Mac/Windows, easily backed up to Google Drive in Phase 2, and exports clean `.xlsx` anytime. |
| **Phase 2 Drive Sync** | Google Drive API v3 (`google-api-python-client` + desktop OAuth2 PKCE) | User signs in once via browser, selects a Drive folder, and clicks **Sync** to back up DB + bills + exports incrementally. |

---

## 4. Phase 1 Detailed Design (Audit Engine + Desktop UI)

### 4.1 Zero-Config Workspace Ingestion & Incremental Re-Import
On first launch, the user creates or opens a **Society Workspace** (e.g., `Sowparnika Sanvi Ph-1 — FY 2026-27`), optionally enters an **Opening Petty Cash balance (01 Apr)** (defaults to ₹0 with explicit disclosure if unknown), and selects a local folder containing:
- **Bank Statement PDFs:** Auto-detected behind a pluggable `BankParser` interface (Phase 1 implements ICICI Bank; HDFC/SBI/Axis plug in later). Each statement is auto-tagged `CORPUS` if the account name contains "CORPUS" (otherwise `OPERATING`), with a one-click override toggle in the UI.
- **Expense Tracker (`.xlsx` or `.csv`):** Built behind a pluggable `RegisterImporter` interface. Phase 1 implements **`Expense_tracker_2026`** (`Expense Entry 2026` tab with columns `date, Month, Quarter, Category, Subcategory, Description, Amount, Payment Method, Vendor Name, Receipt Number, Approved By`, plus `Categories Reference` and `Incomes From other sources`; also supports `Society_Expense_Register.xlsx` if present). A generic column-mapping wizard is deferred until onboarding other RWAs.
- **Bills / Receipts Folder (`All Bills/`):** Scans monthly subfolders (handling common naming quirks like `Novenber` or `Feb bills`), cataloging all `.jpg`/`.png`/`.pdf` files and auto-identifying **Corporate Credit Card Statement PDFs** (Phase 1 implements the issuer format found in Sanvi's `All Bills`, pausing cleanly to prompt for a password if encrypted).
- **Safe Re-Import (Adding Dec–Mar Later Without Losing Overrides):** All imported records use **content-based stable keys** (`txn_date + txn_id + debit + credit` for bank rows; normalized `txn_date + amount + vendor + description` hash for register rows; SHA-256 `file_hash` for bills) in addition to `source_row_no`. Re-importing updated files or adding Dec–Mar statements merges new rows idempotently while preserving all existing `monthly_overrides`.

### 4.2 Shared SQLite Schema (Built for Phase 1 + Phase 2)
Core tables stored in `<workspace>/rwa_audit.db`:
- `societies` (id, name, financial_year, corpus_account_no, operating_account_no, approval_threshold_inr default 25000, drive_folder_id)
- `bank_accounts` (id, society_id, account_no, account_name, fund_type: `CORPUS` | `OPERATING`, bank_name)
- `bank_transactions` (id, account_id, txn_date, txn_id, cheque_no, narration, debit_paise, credit_paise, running_balance_paise, source_file, source_page, month_key)
- `expense_entries` (id, society_id, source: `IMPORTED_XLSX` | `APP_LOGGED`, source_row_no, txn_date, month_key, category, subcategory, description, amount_paise, payment_method, vendor_name, receipt_no, approved_by, is_non_expense_transfer)
- `credit_card_items` (id, society_id, statement_file, statement_month, txn_date, merchant, amount_paise, linked_bank_txn_id)
- `vouchers` (id, society_id, voucher_code, month_key, file_path, file_name, file_hash, drive_url, ocr_vendor, ocr_date, ocr_invoice_no, ocr_amount_paise, ocr_confidence: `HIGH` | `MEDIUM` | `LOW` | `UNREADABLE`, ocr_raw_text)
- `reconciliation_matches` (id, bank_txn_id, expense_entry_id, voucher_id, match_tier: `TIER1_EXACT` | `TIER2_WINDOW` | `TIER3_SPLIT_CC` | `TIER3_TDS_NET` | `MANUAL_OVERRIDE`, tds_paise, status, notes)
- `monthly_overrides` (id, month_key, target_type, target_id, resolution_type, note, resolved_by, created_at)
- `audit_findings` (id, month_key, severity, area, finding, impact_paise, evidence, status)
- `sync_log` *(Phase 2)* (id, synced_at, drive_folder_id, files_uploaded, status)

*(All monetary values stored as integer **paise** in SQLite and converted to `Decimal` rupees for display/export — guaranteeing zero floating-point error.)*

### 4.3 Month-by-Month Reconciliation & Statutory Audit Rules
Users can run and review **one month at a time in sequence** (e.g., Apr → May → … → Nov 2026) and then click **Stitch & Export Consolidated Audit Pack**:
1. **Bank Tie-Out Verification:** Verifies every row's running balance (`prev + credit − debit == balance`, ₹0.00 tolerance) for both Corpus and Operating accounts.
2. **Internal Transfers, Reversals & Non-Expense Pairing:**
   - Automatically detects and pairs **Corpus ↔ Operating inter-account transfers** (same amount, ±2 days across the two accounts), **failed-payment auto-reversals / vendor refunds** (matching debit + credit), **bounced cheques**, and **FD creations/maturities**.
   - These are **never silently dropped** — they are explicitly classified into `Internal Transfers & Reversals` on the `Bank-to-Book Ledger` so the statutory auditor sees every rupee without flooding `Unrecorded Bank Outflows` with false positives.
3. **Tiered Bank ↔ Register Matching:**
   - **Tier 1 (Exact):** Exact amount + date within ±3 days + vendor/narration token overlap.
   - **Tier 2 (Window):** Exact amount + date within ±7 days (surfaced for quick confirmation).
   - **Tier 3 (Split / Consolidated / CC / TDS-Net):**
     - Multiple debits summing to one register row, or one bank debit covering multiple register rows.
     - Bank credit-card bill payment bridged via Corporate Credit Card statements to individual card rows in the register (preventing double-counting).
     - **TDS-Aware Match:** Handles both gross-booked and net-booked register rows (`bank_debit == gross_amount − TDS` at standard Indian rates 1%, 2%, 10% under Sec 194C/194J), and aggregates monthly deducted TDS across vendors to cross-check consolidated NSDL/government TDS challan debits.
4. **Standard Indian RWA Audit Checks:**
   - **Cash-Anchored Tie-Out + Accrual Cut-Off Bridge:** Proves bank cash flows to ₹0.00 while explicitly separating prior-FY settlements (e.g., March bills/card swipes paid in April) and period-end unpaid credit card swipes.
   - **Fund Separation:** Uses the register's `Category Map` / `Category` rules (CapEx, Equipment Replacement, Major Statutory Compliance = Corpus; routine Utilities, Housekeeping, Security, Maintenance = Operating) to flag routine OpEx paid from Corpus and note major CapEx paid from Operating.
   - **Petty Cash Imprest Roll-Forward:** Ties Opening Petty Cash + bank ATM/cheque/reimbursement cash withdrawals − cash expense rows = Closing Petty Cash.
   - **Approval Control:** Flags missing `Approved By` entries, highlighting payments **≥ ₹25,000** for dual/MC sign-off review.
5. **Receipt Availability & Human-Auditor Vouching (`All Bills/<Month>` — 100% Offline, Zero Cost):**
   - **Primary Requirement:** Deterministic matching of **Bank Statement Outflows ↔ `Expense_tracker_2026` (`Expense Entry 2026`)** so every missed/untracked bank expense is caught with 100% certainty.
   - **Receipt Tagging (Best-Effort Bonus + Human Auditor Review):**
     - **No online LLM APIs** (zero ongoing cost).
     - **Digital Vendor PDFs:** Clean selectable text extraction (`pdfplumber`) to auto-suggest matching expense rows by vendor, invoice #, and amount.
     - **Receipt Photos (`photo_*.jpg`):** All monthly receipts are indexed and presented in a **Side-by-Side Receipt Gallery & Zoom Viewer** for the manager and human statutory auditor to inspect and link in 1 click (`Voucher ID` + `Receipt Available = YES`).
     - **Best-Effort Offline OCR (Optional Nice-to-Have):** Built behind an optional local OCR helper (e.g., lightweight offline OCR for printed receipts) that adds *suggestions only* (never treated as ground truth, never blocks reconciliation, and clearly skips handwritten/blurry slips for human visual inspection).
     - Any expense without a linked receipt is flagged **`Receipt Missing`**; any unlinked bill is surfaced as an **`Orphan Bill`** so the human statutory auditor can review every bill in one organized pack.
6. **Interactive Monthly Review & Override Loop:**
   - In the desktop UI, the user inspects each month's exceptions, views the original receipt image/PDF side-by-side, and records resolutions (e.g., "Mark as Non-Expense Transfer", "Link to Bank Txn #", "Enter manual amount from blurry bill"). Resolutions persist in `monthly_overrides` (keyed by content hash) and survive re-runs and re-imports.
7. **Consolidated Stitch & Export:**
   - Resolves cross-month timing differences (e.g., paid 30 Apr, booked 01 May; or bill filed in adjacent month).
   - Exports two auditor-ready files:
     - `Statutory_Audit_Pack_<FY>.xlsx` (8 tabs: `Executive Summary & Tie-Out`, `Bank-to-Book Ledger`, `Unrecorded Bank Outflows`, `Unmatched Register Entries`, `Credit Card & Cut-Off Bridge`, `Petty Cash Roll-Forward`, `Voucher Index`, `Audit Findings & Controls`).
     - `Statutory_Audit_Report_<FY>.md` (management-letter format with materiality, gaps, and Treasurer action checklist).

### 4.4 Desktop UI Screens (Phase 1)
1. **Workspace Home:** Pick/create society workspace folder, see auto-detected files (Bank PDFs, Expense Register, Bills folders), one-click **Import & Verify Balances**.
2. **Monthly Audit Dashboard (Apr → Nov Rail):** Left rail lists months with status badges (`Pending` / `In Review` / `Verified`). Top strip shows Corpus & Operating ₹0.00 tie-out cards, Match %, Unrecorded Debits count/₹, and Vouching %.
3. **Exception & Vouching Workbench:** Tabbed tables (`Unrecorded Bank Debits`, `Unmatched Register`, `Bill Vouching`, `Credit Card & Cash`, `Controls`) with a **side-by-side Receipt/PDF Viewer** and one-click override actions.
4. **Consolidated Stitch & Export:** Cross-month timing resolution view + one-click export of the 8-tab Excel Audit Pack & Executive Report.

---

## 5. Phase 2 Roadmap (Designed for Clean Extension, Planned After Phase 1)

- **Daily Expense Logger UI:** Clean form (Date, Category/Subcategory dropdowns, Vendor, Amount, Payment Mode, Approved By, drag-and-drop receipt photo/PDF) saving directly into the same `expense_entries` and `vouchers` SQLite tables + one-click export to Excel.
- **One-Click Google Drive Backup (`Sync` Button):** Strictly **one-way local → Drive backup** (plus an explicit **Restore from Drive** flow for handover to a new computer), avoiding two-way SQLite merge conflicts. User signs in via desktop OAuth2 PKCE, selects a Drive folder, and clicks **Sync** to upload incremental changes (`rwa_audit.db`, new receipt files, and exported reports).

---

## 6. Non-Goals & Anti-Goals

- **Non-Goals:** Cloud SaaS hosting, multi-user real-time concurrent editing, resident maintenance billing/dues collection, or editing the user's original `Society_Expense_Register.xlsx` in place.
- **Anti-Goals:** Requiring the society manager to install Python/Node/Tesseract; OS-specific shell scripts that break on Windows; silently ignoring bank balance mismatches; fabricating data from blurry receipts.

---

## 7. Design Calls Made by Agent (For User Review)

1. **Local SQLite instead of local Google Sheets:** Stores data reliably offline with ACID integrity, exports `.xlsx` anytime, and backs up cleanly to Google Drive in Phase 2 (one-way local → Drive backup + explicit Restore).
2. **Zero-Cost, 100% Offline Receipt Vouching (No Online LLM):** Core reconciliation is deterministic **Bank Statement ↔ `Expense_tracker_2026`**. Receipt vouching uses clean PDF text extraction + a fast Side-by-Side Receipt Gallery/Zoom Viewer for the human auditor, with optional best-effort offline OCR as a non-blocking *suggestion* helper (never trusted blindly on handwritten bills).
3. **One-Click Packaging Strategy (Mac + Windows):** Electron bundles the PyInstaller Python sidecar so users never install Python or Node. Phase 1 builds & verifies the macOS `.dmg` locally on your Mac and includes a GitHub Actions CI workflow (`.github/workflows/build.yml`) to build the Windows `.exe` installer on a Windows runner (unsigned initially; Apple notarization / Windows code-signing certificates can be added later if distributing publicly).
4. **Sanvi Importers Behind Pluggable Interfaces:** Phase 1 implements ICICI Bank, `Expense_tracker_2026` (`Expense Entry 2026` exported as `.xlsx`/`.csv`), and Sanvi's Corporate CC statement format cleanly behind pluggable interfaces so we prove the product on real FY 2026–27 data first, and add other banks/column-mapping wizards later.
5. **Content-Based Stable Keys:** Re-importing updated files (e.g., adding Dec–Mar statements later) preserves all existing `monthly_overrides`.
6. **Automatic Internal Transfer & Reversal Pairing:** Corpus ↔ Operating transfers, failed-payment reversals, and FD movements are automatically paired and shown explicitly in `Internal Transfers & Reversals` rather than cluttering `Unrecorded Bank Outflows`.
7. **Phase 1 Plan Scope First:** The upcoming implementation plan covers **Phase 1** end-to-end (Audit Engine + Desktop UI + Mac/Windows build pipeline + proving it on Sanvi's real Apr–Nov 2026 audit). Phase 2 (Daily Expense Logger + Drive Sync) follows cleanly right after Phase 1.
8. **What is left to the implementation plan:** Exact folder/module layout, API endpoint contracts, Electron IPC bridge details, and step-by-step build & verification tasks.
