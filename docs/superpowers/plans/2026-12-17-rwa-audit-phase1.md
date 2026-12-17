# RWA Statutory Audit Desktop App (Phase 1) Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Build a one-click, cross-platform (macOS & Windows) local-first desktop application that deterministically reconciles Indian RWA bank statements against `Expense_tracker_2026` month-by-month, provides a zero-cost side-by-side receipt vouching workbench for human auditors, and exports an 8-tab Statutory Audit Pack & Management Report — verified end-to-end on Sowparnika Sanvi Phase-1's FY 2026–27 (01 Apr – 24 Nov 2026) data.

**Architecture:** An Electron desktop shell manages a bundled Python FastAPI sidecar (compiled via PyInstaller) bound to an ephemeral `127.0.0.1` port and serves a React + TypeScript + Tailwind UI. All workspace state lives in a single local SQLite database using exact integer paise for currency and content-based hashes for idempotent re-imports; original PDFs, Excel trackers, and receipt photos are strictly read-only.

**Tech Stack:** Python 3.11+ (FastAPI, Uvicorn, `pdfplumber`, `openpyxl`, `sqlite3`, `pytest`, PyInstaller), React 18 + TypeScript + Vite + Tailwind CSS + TanStack Table + Vitest, Electron + `electron-builder`, GitHub Actions (macOS `.dmg` + Windows `.exe`).

**Spec:** `/Users/uttamkumar_barik/Documents/Sanvi/docs/2026-12-17-rwa-audit-desktop-app-design.md`

## Global Constraints

- One-click install & launch: end user never installs Python, Node.js, Tesseract, or edits config files.
- OS-agnostic (macOS & Windows): use `pathlib.Path` and UTF-8 everywhere; no OS-specific shell scripts in runtime code.
- Local-first & zero ongoing cost: **no online LLM or paid cloud OCR APIs**; original `.xlsx`, `.pdf`, and receipt photos are strictly read-only.
- Exact currency math: store all amounts in SQLite as integer **paise** and compute in `Decimal` — zero floating-point drift.
- Running-balance proof: bank statement parsing MUST prove `prev_balance + credit - debit == running_balance` to `₹0.00` (0 paise) on every row before reconciliation proceeds.
- Standard Indian RWA defaults: cash-anchored bank tie-out with accrual Cut-Off Bridge (March-paid-in-April & Nov-unpaid CC payables), Corpus vs. Operating fund separation, Petty Cash Imprest Roll-Forward, TDS-aware matching (1%, 2%, 10% under Sec 194C/194J), and ≥ ₹25,000 approval control flagging.

## Review Focus

1. **Multi-line wrapped narrations & page headers in 243-page ICICI Bank PDFs:** Parser must stitch wrapped descriptions across lines and ignore repeated page headers/legends without dropping a row or breaking the 0-paise running-balance check (pinned in Task 2).
2. **Re-importing an updated `Expense_tracker_2026` after rows are inserted/shifted:** Content-based deduplication hashes must preserve existing `monthly_overrides` without creating duplicate entries (pinned in Task 3 & Task 6).
3. **Misspelled monthly bill folder names & password-protected CC PDFs (`Novenber`, `Feb bills`, encrypted PDF):** Scanner must normalize month keys cleanly and return a structured `password_required` flag instead of crashing ingestion (pinned in Task 4).
4. **Credit-card double counting & net-of-TDS contractor payments:** Individual card swipes + card bill payment must never both count as expenses, and net-of-TDS debits (1%/2%/10%) must reconcile cleanly against gross invoices and NSDL challans (pinned in Task 5).
5. **Ephemeral port binding & sidecar cleanup on Mac/Windows:** Sidecar must bind `127.0.0.1:0` (or free port), emit `READY:<port>`, pass `/health`, and exit cleanly when Electron quits (pinned in Task 7 & Task 9).

---

## File Structure Map

```text
/Users/uttamkumar_barik/Documents/Sanvi/
├── backend/
│   ├── pyproject.toml
│   ├── rwa_audit/
│   │   ├── __init__.py
│   │   ├── money.py                         # Decimal <-> integer paise conversion, INR formatting
│   │   ├── db.py                            # SQLite connection, 10-table migrations, content hashes
│   │   ├── parsers/
│   │   │   ├── __init__.py
│   │   │   ├── base.py                      # BankParser, RegisterImporter, CCStatementParser ABCs & dataclasses
│   │   │   ├── icici_bank.py                # ICICI PDF parser + 0-paise running-balance proof
│   │   │   ├── expense_tracker.py           # Expense_tracker_2026 (.xlsx/.csv) & Society_Expense_Register importer
│   │   │   └── bills_scanner.py             # All Bills scanner, month normalizer, PDF text + CC detector
│   │   ├── engine/
│   │   │   ├── __init__.py
│   │   │   ├── transfers.py                 # Corpus<->Operating internal transfer & debit+credit reversal pairing
│   │   │   ├── reconciler.py                # Tier 1/2/3 matching, TDS-net (1/2/10%), CC bridge, Petty Cash roll-forward
│   │   │   ├── controls.py                  # Fund separation, >=₹25k approval check, Cut-Off Bridge
│   │   │   └── stitcher.py                  # Cross-month timing resolution (Apr->Nov) & override merging
│   │   ├── exporters/
│   │   │   ├── __init__.py
│   │   │   ├── excel_pack.py                # 8-tab Statutory_Audit_Pack_<FY>.xlsx builder
│   │   │   └── report_md.py                 # Statutory_Audit_Report_<FY>.md management-letter builder
│   │   └── api/
│   │       ├── __init__.py
│   │       ├── app.py                       # FastAPI REST endpoints + static receipt file serving
│   │       └── entry.py                     # PyInstaller sidecar entrypoint (free port + READY:<port>)
│   └── tests/
│       ├── test_db_and_money.py
│       ├── test_icici_parser.py
│       ├── test_expense_tracker.py
│       ├── test_bills_scanner.py
│       ├── test_reconciler_and_controls.py
│       ├── test_stitcher_and_exporters.py
│       └── test_api.py
├── frontend/
│   ├── package.json
│   ├── vite.config.ts
│   ├── src/
│   │   ├── api/client.ts                    # Typed API client for localhost FastAPI sidecar
│   │   ├── pages/WorkspaceHome.tsx          # Zero-config folder picker, Opening Petty Cash, Import & Verify
│   │   ├── pages/MonthlyAudit.tsx           # Apr->Nov rail, 0.00 tie-out cards, tabbed Workbench
│   │   ├── components/ExceptionTable.tsx    # Filterable TanStack Table + inline Resolve/Override modal
│   │   ├── components/ReceiptViewer.tsx     # Side-by-side thumbnail gallery + zoomable image/PDF viewer + 1-click Link
│   │   ├── pages/ConsolidatedExport.tsx     # Cross-month stitch summary + 1-click Export Excel & Report
│   │   └── App.tsx
│   └── tests/api_client.test.ts
├── desktop/
│   ├── package.json                         # Electron + electron-builder (macOS .dmg + Windows .exe NSIS)
│   ├── main.js                              # Spawns PyInstaller sidecar, polls /health, opens window, cleans up on quit
│   ├── preload.js                           # Safe IPC bridge (pickFolder, openPath, getApiBaseUrl)
│   └── scripts/build_sidecar.py             # Cross-platform PyInstaller build helper
├── .github/workflows/build.yml              # CI matrix: macos-latest (.dmg) + windows-latest (.exe)
└── scripts/run_sanvi_audit.py               # End-to-end validation runner on Sanvi's real Apr-Nov 2026 data
```

---

### Task 1: Project Scaffold, Exact Money Utilities & SQLite Schema

**Files:**
- Create: `.gitignore`
- Create: `backend/pyproject.toml`
- Create: `backend/rwa_audit/__init__.py`
- Create: `backend/rwa_audit/money.py`
- Create: `backend/rwa_audit/db.py`
- Test: `backend/tests/test_db_and_money.py`

**Interfaces:**
- Consumes: none (foundation layer)
- Produces:
  - `to_paise(value: str | int | float | Decimal | None) -> int`
  - `from_paise(paise: int) -> Decimal`
  - `format_inr(paise: int) -> str`
  - `content_hash(*parts: str | int | None) -> str`
  - `init_db(db_path: Path) -> sqlite3.Connection` (creates all 10 spec tables idempotently: `societies`, `bank_accounts`, `bank_transactions`, `expense_entries`, `credit_card_items`, `vouchers`, `reconciliation_matches`, `monthly_overrides`, `audit_findings`, `sync_log`, with unique content-hash columns)

- [ ] **Step 1: Initialize git repo, `.gitignore`, and Python virtual environment**
  - Run `git init` in `/Users/uttamkumar_barik/Documents/Sanvi`, add `.gitignore` (ignoring `.venv/`, `node_modules/`, `dist/`, `build/`, `*.db`, `data/`, `audit_output/`), create `backend/pyproject.toml` with dependencies `fastapi`, `uvicorn`, `pdfplumber`, `openpyxl`, `python-multipart`, `httpx`, `pytest`, `pyinstaller`, and install into `backend/.venv`.

- [ ] **Step 2: Write failing tests in `backend/tests/test_db_and_money.py`**

```python
from decimal import Decimal
from pathlib import Path
from rwa_audit.money import to_paise, from_paise, format_inr
from rwa_audit.db import init_db, content_hash

def test_money_exact_paise_conversion():
    assert to_paise("109217.00") == 10921700
    assert to_paise("5,00,011.80") == 50001180
    assert to_paise(None) == 0
    assert from_paise(50001180) == Decimal("500011.80")
    assert format_inr(10921700) == "₹1,09,217.00"

def test_init_db_creates_all_ten_tables_idempotently(tmp_path: Path):
    db_file = tmp_path / "rwa_audit.db"
    conn = init_db(db_file)
    conn.close()
    conn = init_db(db_file)
    tables = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    expected = {
        "societies", "bank_accounts", "bank_transactions", "expense_entries",
        "credit_card_items", "vouchers", "reconciliation_matches",
        "monthly_overrides", "audit_findings", "sync_log",
    }
    assert expected.issubset(tables)
    assert content_hash("2026-04-02", 1000000, "CCTV") == content_hash("2026-04-02", "1000000", "cctv ")
```

- [ ] **Step 3: Run test to verify it fails**
  - Run: `backend/.venv/bin/pytest backend/tests/test_db_and_money.py -v`
  - Expected: FAIL (`ModuleNotFoundError: No module named 'rwa_audit'`)

- [ ] **Step 4: Implement `money.py` and `db.py`**
  - `money.py`: strip commas/₹/whitespace, parse via `Decimal` quantized to `0.01`, convert to `int` paise; Indian numbering formatter (`1,09,217.00`).
  - `db.py`: enable `PRAGMA foreign_keys = ON`, `PRAGMA journal_mode = WAL`, execute idempotent `CREATE TABLE IF NOT EXISTS` for all 10 tables from Section 4.2 of the spec (including `content_key TEXT UNIQUE` on `bank_transactions` and `expense_entries`, and `file_hash TEXT UNIQUE` on `vouchers`), plus `content_hash()` using normalized lowercase trimmed SHA-256.

- [ ] **Step 5: Run tests to verify pass and commit**
  - Run: `backend/.venv/bin/pytest backend/tests/test_db_and_money.py -v`
  - Expected: PASS (2 passed)
  - Commit: `git add .gitignore backend/ && git commit -m "feat: scaffold backend, exact paise utilities, and SQLite schema"`

---

### Task 2: Pluggable Parser Interfaces & ICICI Bank PDF Parser with ₹0.00 Running-Balance Proof

**Files:**
- Create: `backend/rwa_audit/parsers/__init__.py`
- Create: `backend/rwa_audit/parsers/base.py`
- Create: `backend/rwa_audit/parsers/icici_bank.py`
- Test: `backend/tests/test_icici_parser.py`

**Interfaces:**
- Consumes: `to_paise`, `content_hash` from Task 1
- Produces:
  - Dataclasses in `base.py`: `ParsedAccountMeta`, `ParsedBankTxn`, `BankStatementResult` (includes `opening_balance_paise`, `closing_balance_paise`, `total_debits_paise`, `total_credits_paise`, `balance_verified: bool`, `variance_paise: int`)
  - ABC `BankParser` (`can_parse(pdf_path: Path) -> bool`, `parse(pdf_path: Path) -> BankStatementResult`)
  - `IciciBankParser(BankParser)` + `BalanceMismatchError(Exception)`
  - `import_bank_statement(conn: sqlite3.Connection, society_id: int, pdf_path: Path, fund_type_override: str | None = None) -> BankStatementResult`

- [ ] **Step 1: Write failing tests in `backend/tests/test_icici_parser.py`**
  - Unit test for `parse_icici_rows()` handling multi-line wrapped narrations, repeated page headers, legends on last page, and `BalanceMismatchError` when a row's running balance is off by 1 paisa.
  - Integration test (skipped only if scratch PDF absent) verifying **real** `Statement_1795504250348005.pdf` (Corpus, 9 pages, 58 txns, `account_no == "743001000468"`, `fund_type == "CORPUS"`, `closing_balance_paise == 10921700`, `variance_paise == 0`) and `Statement_1795504373889487.pdf` (Operating, 243 pages, `account_no == "743001000469"`, `fund_type == "OPERATING"`, `closing_balance_paise == 100172592`, `variance_paise == 0`).

- [ ] **Step 2: Run test to verify it fails**
  - Run: `backend/.venv/bin/pytest backend/tests/test_icici_parser.py -v`
  - Expected: FAIL (`ModuleNotFoundError`)

- [ ] **Step 3: Implement `parsers/base.py` and `parsers/icici_bank.py`**
  - Use `pdfplumber` table/word extraction to parse Account Name, Account Number, Statement Period, Available Balance, and every transaction row (`S.no`, `Transaction ID`, `Transaction date`, `Cheque No`, `Description`, `Withdrawal (Dr)`, `Deposit (Cr)`, `Available Balance`), normalizing dates to `YYYY-MM-DD` and `month_key` (`YYYY-MM`).
  - Auto-tag `fund_type = "CORPUS"` if `"CORPUS"` in account name (case-insensitive), else `"OPERATING"`.
  - Verify `prev_balance + credit - debit == running_balance` on every consecutive row (0-paise tolerance); raise `BalanceMismatchError` with page & S.no if any row fails.
  - Upsert into `bank_accounts` and `bank_transactions` using `content_key = content_hash(account_no, txn_date, txn_id, debit_paise, credit_paise)` so re-importing overlapping statements is idempotent.

- [ ] **Step 4: Run tests to verify pass (including 243-page real Operating PDF!) and commit**
  - Run: `backend/.venv/bin/pytest backend/tests/test_icici_parser.py -v`
  - Expected: PASS with 0-paise variance on both Corpus (9 pages) and Operating (243 pages) statements.
  - Commit: `git add backend/rwa_audit/parsers/ backend/tests/test_icici_parser.py && git commit -m "feat: add ICICI bank PDF parser with 0-paise running balance proof"`

---

### Task 3: Expense Tracker Importer (`Expense_tracker_2026` + `Society_Expense_Register.xlsx`)

**Files:**
- Create: `backend/rwa_audit/parsers/expense_tracker.py`
- Test: `backend/tests/test_expense_tracker.py`

**Interfaces:**
- Consumes: `to_paise`, `content_hash` from Task 1; `RegisterImporter` ABC from Task 2
- Produces:
  - `ImportSummary(rows_imported: int, rows_updated: int, non_expense_rows: int, categories_loaded: int)`
  - `ExpenseTrackerImporter(RegisterImporter)` supporting `.xlsx` (auto-detecting `Expense Entry 2026` or `2026`, `Non-Expense Transfers`, `Categories Reference` / `Category Map`) and `.csv` (`Expense Entry 2026` export)
  - `import_expense_tracker(conn: sqlite3.Connection, society_id: int, file_path: Path) -> ImportSummary`

- [ ] **Step 1: Write failing tests in `backend/tests/test_expense_tracker.py`**
  - Test importing a fixture `.xlsx` matching `Expense_tracker_2026`'s exact columns (`date, Month, Quarter, Category, Subcategory, Description, Amount, Payment Method, Vendor Name, Receipt Number, Approved By`) and verifying paise conversion, `month_key`, and trimmed strings.
  - Test **Review Focus #2 (Shifted Rows Re-Import):** Insert a row at the top of the fixture `.xlsx` so all subsequent `source_row_no` shift by +1, re-import into the same DB, and assert total row count increases by exactly 1 (no duplicates) and existing `expense_entries.id` stays intact for shifted rows (preserving foreign-key overrides).
  - Test importing `Non-Expense Transfers` rows with `is_non_expense_transfer = 1`.

- [ ] **Step 2: Run test to verify it fails**
  - Run: `backend/.venv/bin/pytest backend/tests/test_expense_tracker.py -v`
  - Expected: FAIL (`ImportError`)

- [ ] **Step 3: Implement `parsers/expense_tracker.py`**
  - Read `.xlsx` with `openpyxl(..., data_only=True, read_only=True)` (never writing back to the file) and `.csv` with `csv.DictReader`.
  - Compute stable `content_key = content_hash(txn_date, amount_paise, payment_method, vendor_name, description, occurrence_index)` (where `occurrence_index` disambiguates legitimate identical-day same-vendor expenses).
  - Upsert via `ON CONFLICT(content_key) DO UPDATE SET source_row_no = excluded.source_row_no, receipt_no = excluded.receipt_no, approved_by = excluded.approved_by` so row IDs and attached overrides never break on re-import.

- [ ] **Step 4: Run tests to verify pass and commit**
  - Run: `backend/.venv/bin/pytest backend/tests/test_expense_tracker.py -v`
  - Expected: PASS
  - Commit: `git add backend/rwa_audit/parsers/expense_tracker.py backend/tests/test_expense_tracker.py && git commit -m "feat: add Expense_tracker_2026 importer with shift-safe re-import"`

---

### Task 4: Bills Scanner, Month Normalizer & Digital PDF / CC Statement Detector

**Files:**
- Create: `backend/rwa_audit/parsers/bills_scanner.py`
- Test: `backend/tests/test_bills_scanner.py`

**Interfaces:**
- Consumes: `to_paise`, `content_hash` from Task 1
- Produces:
  - `normalize_month_folder(folder_name: str, fy_start_year: int) -> str | None` (maps `"April"` → `"2026-04"`, `"Novenber"` → `"2026-11"`, `"Feb bills"` → `"2026-02"`, `"January Bills"` → `"2026-01"`)
  - `BillsScanResult(vouchers_added: int, vouchers_existing: int, pdf_texts_extracted: int, cc_statements_found: list[str], password_required_files: list[str])`
  - `scan_bills_folder(conn: sqlite3.Connection, society_id: int, bills_root: Path, fy_start_year: int, pdf_passwords: dict[str, str] | None = None) -> BillsScanResult`
  - `extract_pdf_hints(pdf_path: Path, password: str | None = None) -> dict` (extracts selectable text, candidate amounts, invoice #, and flags `is_cc_statement` / `password_required`)

- [ ] **Step 1: Write failing tests in `backend/tests/test_bills_scanner.py`**
  - Test **Review Focus #3:** `normalize_month_folder("Novenber", 2026) == "2026-11"`, `normalize_month_folder("Feb bills", 2026) == "2026-02"`, `normalize_month_folder("October", 2026) == "2026-10"`.
  - Test scanning a temp folder with `.jpg` receipt photos, a readable vendor PDF, and a password-protected PDF: assert `.jpg` files are indexed with `file_hash` and `voucher_code` (`VCH-2026-04-001`), vendor PDF text hints are extracted, and the encrypted PDF is returned in `password_required_files` without raising an unhandled exception.
  - Test idempotency: scanning the same folder twice adds 0 duplicates.

- [ ] **Step 2: Run test to verify it fails**
  - Run: `backend/.venv/bin/pytest backend/tests/test_bills_scanner.py -v`
  - Expected: FAIL (`ImportError`)

- [ ] **Step 3: Implement `parsers/bills_scanner.py`**
  - Fuzzy month-name normalizer (handles common typos like `Novenber`, prefixes/suffixes like `Feb bills`, `January Bills`).
  - Ignore OS junk files (`desktop.ini`, `.DS_Store`, `Thumbs.db`).
  - SHA-256 `file_hash` deduplication; sequential `VCH-YYYY-MM-NNN` code assignment.
  - For `.pdf` files, extract selectable text with `pdfplumber` (catching `PDFPasswordIncorrect` / encryption errors and recording the file path in `password_required_files`), parse Corporate Credit Card statement line items into `credit_card_items` when detected, and store text hints for digital vendor invoices. Zero online LLM calls.

- [ ] **Step 4: Run tests to verify pass and commit**
  - Run: `backend/.venv/bin/pytest backend/tests/test_bills_scanner.py -v`
  - Expected: PASS
  - Commit: `git add backend/rwa_audit/parsers/bills_scanner.py backend/tests/test_bills_scanner.py && git commit -m "feat: add All Bills scanner with typo normalization and safe PDF extraction"`

---

### Task 5: Reconciliation Engine, Internal Transfers, TDS, CC Bridge, Petty Cash & RWA Controls

**Files:**
- Create: `backend/rwa_audit/engine/__init__.py`
- Create: `backend/rwa_audit/engine/transfers.py`
- Create: `backend/rwa_audit/engine/reconciler.py`
- Create: `backend/rwa_audit/engine/controls.py`
- Test: `backend/tests/test_reconciler_and_controls.py`

**Interfaces:**
- Consumes: SQLite tables populated by Tasks 2–4
- Produces:
  - `pair_internal_transfers_and_reversals(conn: sqlite3.Connection, society_id: int, month_key: str) -> dict`
  - `reconcile_month(conn: sqlite3.Connection, society_id: int, month_key: str) -> dict` (returns tie-out totals, match counts by tier, unrecorded bank debits, unmatched register rows, CC bridge summary, Petty Cash roll-forward)
  - `run_rwa_controls(conn: sqlite3.Connection, society_id: int, month_key: str, approval_threshold_paise: int = 2500000) -> list[dict]` (writes/updates `audit_findings` for Corpus/OpEx separation, missing approvals ≥ ₹25,000, CC double-counting, and Cut-Off boundary items)

- [ ] **Step 1: Write failing tests in `backend/tests/test_reconciler_and_controls.py`**
  - Test **Corpus ↔ Operating internal transfer pairing** and **failed-payment debit+credit auto-reversal pairing** (paired into `INTERNAL_TRANSFER` / `REVERSAL`, excluded from `Unrecorded Bank Outflows`).
  - Test **Tier 1 (Exact)**, **Tier 2 (±7 days)**, and **Tier 3 Split/Consolidated** bank ↔ register matching.
  - Test **Review Focus #4 (TDS-Aware & CC Double-Counting):**
    - A ₹1,00,000 gross register row vs. ₹98,000 bank debit (2% Sec 194C TDS) matches as `TIER3_TDS_NET` with `tds_paise = 200000` instead of an unmatched error.
    - Individual Credit Card register entries + a ₹35,000 Credit Card bill payment bank debit are bridged via `Credit Card Reconciliation` without double-counting the ₹35,000 as an expense.
  - Test **Petty Cash Imprest Roll-Forward** (`opening + bank_cash_withdrawals - cash_expenses == closing`) and **RWA Controls** (routine housekeeping paid from Corpus flagged `High`; payment of ₹30,000 with blank `Approved By` flagged).

- [ ] **Step 2: Run test to verify it fails**
  - Run: `backend/.venv/bin/pytest backend/tests/test_reconciler_and_controls.py -v`
  - Expected: FAIL (`ImportError`)

- [ ] **Step 3: Implement `transfers.py`, `reconciler.py`, and `controls.py`**
  - `transfers.py`: pair Corpus ↔ Operating exact-amount transfers within ±2 days, and same-account exact-amount debit+credit reversals/refunds within ±5 days.
  - `reconciler.py`: greedy deterministic matching in strict priority order: existing `MANUAL_OVERRIDE` → `TIER1_EXACT` (±3 days + vendor token) → `TIER2_WINDOW` (±7 days exact amount) → `TIER3_TDS_NET` (1%, 2%, 10% TDS rates, tolerance ±₹1 for rounding) → `TIER3_SPLIT_CC` (CC statement bridge & 1-to-many/many-to-1 exact sums). Compute Petty Cash roll-forward.
  - `controls.py`: check Corpus vs. Operating against category rules (CapEx / Equipment Replacement / Major Statutory Compliance = Corpus), check `Approved By` on payments ≥ `approval_threshold_paise` (default ₹25,000), and flag prior-FY/post-cutoff boundary entries.

- [ ] **Step 4: Run tests to verify pass and commit**
  - Run: `backend/.venv/bin/pytest backend/tests/test_reconciler_and_controls.py -v`
  - Expected: PASS
  - Commit: `git add backend/rwa_audit/engine/ backend/tests/test_reconciler_and_controls.py && git commit -m "feat: add month-by-month reconciler, TDS/CC bridge, and Indian RWA controls"`

---

### Task 6: Cross-Month Stitcher, Override Persistence & 8-Tab Auditor Exporters

**Files:**
- Create: `backend/rwa_audit/engine/stitcher.py`
- Create: `backend/rwa_audit/exporters/__init__.py`
- Create: `backend/rwa_audit/exporters/excel_pack.py`
- Create: `backend/rwa_audit/exporters/report_md.py`
- Test: `backend/tests/test_stitcher_and_exporters.py`

**Interfaces:**
- Consumes: `reconcile_month`, `run_rwa_controls` from Task 5; `from_paise`, `format_inr` from Task 1
- Produces:
  - `apply_override(conn: sqlite3.Connection, month_key: str, target_type: str, target_id: int, resolution_type: str, note: str, linked_id: int | None = None) -> int`
  - `stitch_period(conn: sqlite3.Connection, society_id: int, months: list[str]) -> dict` (resolves cross-month ±7-day timing differences, e.g., 30 Apr bank debit ↔ 01 May register row, and aggregates cumulative tie-outs)
  - `export_excel_audit_pack(conn: sqlite3.Connection, society_id: int, months: list[str], out_path: Path) -> Path`
  - `export_markdown_report(conn: sqlite3.Connection, society_id: int, months: list[str], out_path: Path) -> Path`

- [ ] **Step 1: Write failing tests in `backend/tests/test_stitcher_and_exporters.py`**
  - Test cross-month timing stitch: a bank debit on `2026-04-30` and an unmatched register entry for the same amount on `2026-05-01` are matched as `CROSS_MONTH_TIMING` during `stitch_period()`.
  - Test override persistence: `apply_override()` linking a voucher to an expense persists across a fresh `reconcile_month()` re-run.
  - Test `export_excel_audit_pack()` creates an `.xlsx` with the exact 8 spec tabs (`Executive Summary & Tie-Out`, `Bank-to-Book Ledger`, `Unrecorded Bank Outflows`, `Unmatched Register Entries`, `Credit Card & Cut-Off Bridge`, `Petty Cash Roll-Forward`, `Voucher Index`, `Audit Findings & Controls`) and `export_markdown_report()` includes Balance Tie-Out, Materiality, Corpus/Operating summary, and Treasurer Action Checklist.

- [ ] **Step 2: Run test to verify it fails**
  - Run: `backend/.venv/bin/pytest backend/tests/test_stitcher_and_exporters.py -v`
  - Expected: FAIL (`ImportError`)

- [ ] **Step 3: Implement `stitcher.py`, `excel_pack.py`, and `report_md.py`**
  - `excel_pack.py`: build styled `openpyxl` workbook with frozen headers, Indian currency number format (`₹#,##,##0.00`), clickable local/Drive voucher hyperlinks, and zero formula errors.
  - `report_md.py`: generate clean statutory auditor management-letter Markdown report.

- [ ] **Step 4: Run tests to verify pass and commit**
  - Run: `backend/.venv/bin/pytest backend/tests/test_stitcher_and_exporters.py -v`
  - Expected: PASS
  - Commit: `git add backend/rwa_audit/engine/stitcher.py backend/rwa_audit/exporters/ backend/tests/test_stitcher_and_exporters.py && git commit -m "feat: add cross-month stitcher and 8-tab statutory audit exporters"`

---

### Task 7: Local FastAPI Backend & PyInstaller Sidecar Entrypoint

**Files:**
- Create: `backend/rwa_audit/api/__init__.py`
- Create: `backend/rwa_audit/api/app.py`
- Create: `backend/rwa_audit/api/entry.py`
- Test: `backend/tests/test_api.py`

**Interfaces:**
- Consumes: Tasks 1–6
- Produces:
  - FastAPI app `create_app(data_dir: Path | None = None) -> FastAPI` with endpoints:
    - `GET /health` → `{"status": "ok", "version": "1.0.0"}`
    - `POST /workspaces/open` (body: `{workspace_dir, society_name, financial_year, opening_petty_cash_inr}`) → detects files & initializes SQLite
    - `POST /workspaces/{id}/import` (body: `{pdf_passwords?: dict}`) → runs bank parsers, expense tracker importer, bills scanner; returns tie-out proof & any `password_required_files`
    - `GET /workspaces/{id}/months` → list of months with status badges & summary metrics
    - `POST /workspaces/{id}/months/{month_key}/reconcile` → runs month-by-month reconciliation + controls
    - `GET /workspaces/{id}/months/{month_key}` → full monthly workbench payload (tie-out, matched, unrecorded debits, unmatched register, vouchers, findings)
    - `POST /workspaces/{id}/overrides` → saves manual resolution or 1-click voucher link
    - `GET /workspaces/{id}/vouchers/{voucher_id}/file` → streams original receipt `.jpg`/`.pdf` safely (path-traversal protected)
    - `POST /workspaces/{id}/export` → runs `stitch_period()` + exports Excel Audit Pack & Markdown Report, returning output file paths
  - Sidecar CLI `entry.py`: binds `127.0.0.1` on port `0` (or `--port`), flushes `READY:<port>` to stdout for Electron, handles `SIGTERM`/`SIGINT` cleanly.

- [ ] **Step 1: Write failing API tests in `backend/tests/test_api.py`**
  - Using FastAPI `TestClient`, test `/health`, workspace open → import → reconcile month → link voucher override → stream receipt file (plus 403/404 on path traversal) → export consolidated pack.
  - Test **Review Focus #5:** Launch `entry.py --port 0` as a subprocess, read `READY:<port>` from stdout, call `GET http://127.0.0.1:<port>/health`, send `SIGTERM`, and assert clean exit code 0 within 3 seconds.

- [ ] **Step 2: Run test to verify it fails**
  - Run: `backend/.venv/bin/pytest backend/tests/test_api.py -v`
  - Expected: FAIL (`ImportError`)

- [ ] **Step 3: Implement `api/app.py` and `api/entry.py`**
  - Add localhost-only CORS (`http://localhost:*`, `http://127.0.0.1:*`, `file://`).
  - Validate voucher file paths stay strictly inside the workspace root before streaming via `FileResponse`.

- [ ] **Step 4: Run tests to verify pass and commit**
  - Run: `backend/.venv/bin/pytest backend/tests/test_api.py -v`
  - Expected: PASS
  - Commit: `git add backend/rwa_audit/api/ backend/tests/test_api.py && git commit -m "feat: add FastAPI local backend and PyInstaller sidecar entrypoint"`

---

### Task 8: React + TypeScript Desktop UI (Audit Workbench & Side-by-Side Receipt Viewer)

**Files:**
- Create: `frontend/package.json`, `frontend/tsconfig.json`, `frontend/vite.config.ts`, `frontend/index.html`, `frontend/src/index.css`
- Create: `frontend/src/api/client.ts`
- Create: `frontend/src/pages/WorkspaceHome.tsx`
- Create: `frontend/src/pages/MonthlyAudit.tsx`
- Create: `frontend/src/components/ExceptionTable.tsx`
- Create: `frontend/src/components/ReceiptViewer.tsx`
- Create: `frontend/src/pages/ConsolidatedExport.tsx`
- Create: `frontend/src/App.tsx`
- Test: `frontend/tests/api_client.test.ts`

**Interfaces:**
- Consumes: REST API contract from Task 7; optional `window.desktopBridge` from Task 9 (gracefully falls back to `http://127.0.0.1:8000` in browser dev mode)
- Produces:
  - Production static bundle in `frontend/dist/` loaded directly by Electron
  - 4 spec screens: Workspace Home, Monthly Audit Dashboard (Apr → Nov rail + ₹0.00 tie-out strip), Exception & Side-by-Side Receipt Vouching Workbench (1-click Link + inline Resolve/Override), Consolidated Stitch & Export.

- [ ] **Step 1: Scaffold Vite + React + TypeScript + Tailwind + TanStack Table + Vitest in `frontend/`**
  - Install dependencies via `npm install` in `frontend/`.

- [ ] **Step 2: Write failing frontend tests in `frontend/tests/api_client.test.ts`**
  - Test `ApiClient` base URL resolution (reads `window.desktopBridge.getApiBaseUrl()` when inside Electron, falls back to dev URL otherwise), INR formatting helper, and typed `reconcileMonth()` / `saveOverride()` payload shapes.

- [ ] **Step 3: Run test to verify it fails**
  - Run: `cd frontend && npm test -- --run`
  - Expected: FAIL (`Cannot find module '../src/api/client'`)

- [ ] **Step 4: Implement `client.ts` and the 4 desktop screens**
  - `WorkspaceHome.tsx`: 1-click folder picker (`desktopBridge.pickFolder()`), optional Opening Petty Cash input, auto-detected file checklist, password prompt modal if an encrypted CC PDF is reported, and **Import & Verify Balances** button.
  - `MonthlyAudit.tsx` + `ExceptionTable.tsx` + `ReceiptViewer.tsx`: Left month rail (`2026-04` → `2026-11`) with status badges; top tie-out strip showing Corpus & Operating `₹0.00` verification badges; tabs for `Unrecorded Bank Debits`, `Unmatched Register`, `Receipt Vouching`, `Credit Card & Cash`, and `Controls`; split-pane `ReceiptViewer` showing zoomable `.jpg`/`.pdf` bills with 1-click **Link to Selected Expense** button.
  - `ConsolidatedExport.tsx`: Cross-month stitch summary + 1-click **Export Statutory Audit Pack (.xlsx & .md)** + **Open Output Folder** button.

- [ ] **Step 5: Run tests and production build, then commit**
  - Run: `cd frontend && npm test -- --run && npm run build`
  - Expected: Vitest PASS and `frontend/dist/index.html` built cleanly with 0 TypeScript errors.
  - Commit: `git add frontend/ && git commit -m "feat: add React + TypeScript Audit Workbench and Side-by-Side Receipt Viewer"`

---

### Task 9: Electron One-Click Packaging (Mac `.dmg` + Windows `.exe` CI) & Live Sanvi Apr–Nov 2026 Audit Verification

**Files:**
- Create: `desktop/package.json`
- Create: `desktop/main.js`
- Create: `desktop/preload.js`
- Create: `desktop/scripts/build_sidecar.py`
- Create: `.github/workflows/build.yml`
- Create: `scripts/run_sanvi_audit.py`

**Interfaces:**
- Consumes: `backend/rwa_audit/api/entry.py` (Task 7), `frontend/dist/` (Task 8)
- Produces:
  - One-click macOS `.dmg` / `.app` build (`npm run dist:mac` in `desktop/`)
  - GitHub Actions CI workflow producing both macOS `.dmg` and Windows `.exe` NSIS installers
  - Real verified FY 2026–27 (Apr–Nov 2026) Statutory Audit Pack for Sowparnika Sanvi Phase-1 in `audit_output/consolidated/`

- [ ] **Step 1: Implement `desktop/scripts/build_sidecar.py`, `desktop/main.js`, `desktop/preload.js`, and `desktop/package.json`**
  - `build_sidecar.py`: cross-platform PyInstaller invocation outputting `desktop/resources/backend/rwa-audit-backend` (`.exe` on Windows) with hidden imports for `uvicorn`, `pdfplumber`, `openpyxl`.
  - `main.js`: spawns sidecar (or `.venv` Python in dev mode) with `--port 0`, parses `READY:<port>` from stdout, waits for `GET /health`, loads `frontend/dist/index.html`, exposes safe IPC (`pickFolder`, `openPath`, `getApiBaseUrl`) via `preload.js`, and kills sidecar cleanly on `before-quit` / `window-all-closed`.
  - `package.json`: `electron-builder` targets for `mac` (`dmg`, universal/arm64) and `win` (`nsis` one-click `.exe`), bundling `desktop/resources/backend` as `extraResources`.

- [ ] **Step 2: Create `.github/workflows/build.yml`**
  - Matrix job on `macos-latest` and `windows-latest`: installs Python 3.11 + Node 20, runs `pytest`, builds `frontend/dist`, builds PyInstaller sidecar, runs `electron-builder`, and uploads `.dmg` / `.exe` artifacts.

- [ ] **Step 3: Build & smoke-test the bundled PyInstaller sidecar + macOS Electron package locally**
  - Run: `backend/.venv/bin/python desktop/scripts/build_sidecar.py`
  - Verify compiled binary starts cleanly and answers `/health` on an ephemeral port.
  - Run: `cd desktop && npm install && npm run dist:mac`
  - Expected: `desktop/dist/*.dmg` produced cleanly.

- [ ] **Step 4: Run end-to-end validation on Sanvi's real FY 2026–27 data (Apr–Nov 2026)**
  - Download `Expense_tracker_2026` (`.xlsx` via `gsheets readonly export`), both ICICI Bank PDFs, and `All Bills` folders into local `data/sanvi_fy26_27/` (gitignored).
  - Run `backend/.venv/bin/python scripts/run_sanvi_audit.py` to execute Step 0 + sequential month-by-month reconciliation (`2026-04` through `2026-11`) + consolidated stitch & export.
  - Verify:
    - Both Corpus (9 pages) and Operating (243 pages) bank statements tie out to **₹0.00 variance**.
    - All 8 tabs in `audit_output/consolidated/Statutory_Audit_Pack_FY26-27_Apr-Nov.xlsx` and `Statutory_Audit_Report_FY26-27_Apr-Nov.md` generate cleanly with real numbers.

- [ ] **Step 5: Run full test suite and commit**
  - Run: `backend/.venv/bin/pytest backend/tests -v` and `cd frontend && npm test -- --run`
  - Expected: 100% PASS
  - Commit: `git add desktop/ .github/ scripts/run_sanvi_audit.py && git commit -m "feat: add Electron one-click shell, Mac/Windows CI build, and Sanvi E2E audit runner"`
