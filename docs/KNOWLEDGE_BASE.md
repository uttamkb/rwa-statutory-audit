# Project Knowledge Base — Sanvi RWA Statutory Audit

> **Auto-generated** by `scripts/generate_kb.py` via Antigravity (`Stop` hook) and Git (`post-commit` hook).
> Do not hand-edit this file; update source files or docs and it will refresh automatically.

- **Updated:** 2026-12-18 11:48:42 UTC
- **Branch / Commit:** `feat/phase3-multibank-support` @ `354d071` — test: add Playwright E2E spec for Multi-Bank CSV, 1-time Column Mapper, and Fund Toggle

---

## 1. Architecture Summary

- **Desktop Shell (`desktop/`):** Electron main process (`desktop/main.js`) spawns a local PyInstaller/Python FastAPI sidecar on an ephemeral `127.0.0.1` port, waits for `/health`, and loads the React UI same-origin.
- **Frontend (`frontend/src/`):** React + Vite SPA served by the local sidecar (`1. Workspace`, `2. Monthly Audit`, `3. Export Pack`).
- **Backend (`backend/rwa_audit/`):** Local-first FastAPI server + SQLite (`userData/rwa_audit.db`), strictly read-only on user workspace folders (`statements/`, `register/`, `All Bills/`).
- **Outputs:** Writes 8-tab `Statutory_Audit_Pack_<FY>.xlsx` and `Statutory_Audit_Report_<FY>.md` to `<workspace>/audit_output/consolidated/`.

## 2. Electron IPC Channels (`desktopBridge`)

- `get-api-base-url`
- `open-path`
- `pick-files`
- `pick-folder`

## 3. Backend Modules (`backend/rwa_audit/`)

| Module | Summary |
|---|---|
| `backend/rwa_audit/api/app.py` | FastAPI REST server for the local-first RWA Statutory Audit desktop app. |
| `backend/rwa_audit/api/entry.py` | PyInstaller / Electron sidecar entrypoint binding an ephemeral localhost port. |
| `backend/rwa_audit/db.py` | SQLite database initialization, schema migrations, and content-hash helpers. |
| `backend/rwa_audit/engine/controls.py` | Standard Indian RWA statutory audit control checks. |
| `backend/rwa_audit/engine/reconciler.py` | Month-by-month deterministic Bank <-> Expense Tracker reconciler. |
| `backend/rwa_audit/engine/stitcher.py` | Cross-month timing stitcher and persistent auditor override management. |
| `backend/rwa_audit/engine/transfers.py` | Corpus<->Operating internal transfer and debit+credit auto-reversal pairing. |
| `backend/rwa_audit/expenses/logger.py` | Expense logger service: SQLite persistence, receipt filing, and Expense_tracker_2026 Excel export. |
| `backend/rwa_audit/exporters/excel_pack.py` | 8-tab Statutory Audit Pack Excel exporter using openpyxl. |
| `backend/rwa_audit/exporters/report_md.py` | Statutory Auditor Management-Letter Markdown Report exporter. |
| `backend/rwa_audit/money.py` | Exact integer-paise / Decimal currency helpers for Indian Rupees. |
| `backend/rwa_audit/parsers/balance_check.py` | Shared 0-paise running-balance proof for all Indian bank statement parsers. |
| `backend/rwa_audit/parsers/base.py` | Abstract base classes and dataclasses for pluggable RWA parsers. |
| `backend/rwa_audit/parsers/bills_scanner.py` | All Bills folder scanner, month normalizer, and safe digital PDF / CC statement extractor. |
| `backend/rwa_audit/parsers/expense_tracker.py` | Expense tracker importer for Expense_tracker_2026 (.xlsx/.csv) and Society_Expense_Register.xlsx. |
| `backend/rwa_audit/parsers/generic_bank_tabular.py` | Universal CSV & Excel (.xlsx) bank statement parser for all Indian banks. |
| `backend/rwa_audit/parsers/hdfc_bank.py` | HDFC Bank PDF statement parser with 0-paise running-balance proof. |
| `backend/rwa_audit/parsers/icici_bank.py` | ICICI Bank PDF account statement parser with 0-paise running-balance proof. |
| `backend/rwa_audit/parsers/registry.py` | Unified pluggable Multi-Bank Parser Registry & spreadsheet classifier. |
| `backend/rwa_audit/parsers/sbi_bank.py` | State Bank of India (SBI) PDF statement parser with 0-paise running-balance proof. |
| `backend/rwa_audit/sync/auth.py` | OAuth2 Desktop credential and token store for Society Google Drive backup. |
| `backend/rwa_audit/sync/drive_client.py` | Google Drive API v3 transport layer with a clean testable protocol. |
| `backend/rwa_audit/sync/engine.py` | Atomic SQLite snapshot, incremental SHA-256 Drive backup, and DB restore. |
| `backend/rwa_audit/sync/url_parser.py` | Parse and validate Google Drive folder URLs or bare folder IDs. |

## 4. FastAPI REST Endpoints (`backend/rwa_audit/api/app.py`)

| Method | Route | Handler | Line |
|---|---|---|---|
| `GET` | `/health` | `health` | L252 |
| `GET` | `/workspaces` | `list_workspaces` | L256 |
| `POST` | `/workspaces/open` | `open_workspace` | L262 |
| `POST` | `/workspaces/{society_id}/import` | `import_workspace` | L295 |
| `POST` | `/workspaces/{society_id}/bank-csv-profiles` | `create_bank_csv_profile` | L377 |
| `POST` | `/workspaces/{society_id}/accounts/{account_id}/fund-type` | `update_account_fund_type` | L395 |
| `GET` | `/workspaces/{society_id}/months` | `list_months` | L421 |
| `POST` | `/workspaces/{society_id}/reconcile-all` | `run_reconcile_all` | L493 |
| `POST` | `/workspaces/{society_id}/months/{month_key}/reconcile` | `run_month_reconcile` | L516 |
| `GET` | `/workspaces/{society_id}/months/{month_key}` | `get_month_detail` | L524 |
| `POST` | `/workspaces/{society_id}/overrides` | `save_override` | L702 |
| `DELETE` | `/workspaces/{society_id}/overrides/{override_id}` | `remove_override` | L722 |
| `POST` | `/workspaces/{society_id}/vouchers/unlink` | `unlink_expense_voucher` | L734 |
| `GET` | `/workspaces/{society_id}/vouchers/{voucher_id}/file` | `get_voucher_file` | L744 |
| `POST` | `/workspaces/{society_id}/export` | `export_pack` | L761 |
| `GET` | `/workspaces/{society_id}/exports/{filename}` | `download_export_file` | L808 |
| `GET` | `/workspaces/{society_id}/expenses` | `list_expenses` | L822 |
| `POST` | `/workspaces/{society_id}/expenses` | `create_expense` | L864 |
| `PUT` | `/workspaces/{society_id}/expenses/{expense_id}` | `edit_expense` | L909 |
| `DELETE` | `/workspaces/{society_id}/expenses/{expense_id}` | `remove_expense` | L922 |
| `POST` | `/workspaces/{society_id}/expenses/export-xlsx` | `export_expenses_xlsx` | L934 |
| `GET` | `/workspaces/{society_id}/gdrive/status` | `gdrive_status` | L948 |
| `POST` | `/workspaces/{society_id}/gdrive/config` | `gdrive_save_config` | L953 |
| `POST` | `/workspaces/{society_id}/gdrive/connect` | `gdrive_connect` | L975 |
| `POST` | `/workspaces/{society_id}/gdrive/disconnect` | `gdrive_disconnect` | L988 |
| `POST` | `/workspaces/{society_id}/gdrive/sync` | `gdrive_sync` | L995 |
| `POST` | `/workspaces/{society_id}/gdrive/restore` | `gdrive_restore` | L1023 |

## 5. SQLite Database Schema (`backend/rwa_audit/db.py`)

| Table | Columns |
|---|---|
| `societies` | `id`, `name`, `financial_year`, `workspace_dir`, `corpus_account_no`, `operating_account_no`, `opening_petty_cash_paise`, `approval_threshold_paise`, `drive_folder_id`, `created_at` |
| `bank_accounts` | `id`, `society_id`, `account_no`, `account_name`, `fund_type`, `bank_name`, `opening_balance_paise`, `closing_balance_paise`, `statement_start`, `statement_end`, `balance_verified` |
| `bank_transactions` | `id`, `account_id`, `content_key`, `sno`, `txn_date`, `txn_id`, `cheque_no`, `narration`, `debit_paise`, `credit_paise`, `running_balance_paise`, `source_file`, `source_page`, `month_key`, `classification` |
| `expense_entries` | `id`, `society_id`, `content_key`, `source`, `source_sheet`, `source_row_no`, `txn_date`, `month_key`, `quarter`, `category`, `subcategory`, `description`, `amount_paise`, `payment_method`, `vendor_name`, `receipt_no`, `approved_by`, `is_non_expense_transfer` |
| `credit_card_items` | `id`, `society_id`, `content_key`, `statement_file`, `statement_month`, `txn_date`, `merchant`, `amount_paise`, `linked_bank_txn_id` |
| `vouchers` | `id`, `society_id`, `voucher_code`, `month_key`, `file_path`, `file_name`, `file_hash`, `file_type`, `drive_url`, `ocr_vendor`, `ocr_date`, `ocr_invoice_no`, `ocr_amount_paise`, `ocr_confidence`, `ocr_raw_text` |
| `reconciliation_matches` | `id`, `society_id`, `month_key`, `bank_txn_id`, `expense_entry_id`, `voucher_id`, `paired_bank_txn_id`, `match_tier`, `tds_paise`, `status`, `notes`, `created_at` |
| `monthly_overrides` | `id`, `society_id`, `month_key`, `target_type`, `target_content_key`, `resolution_type`, `linked_content_key`, `note`, `resolved_by`, `created_at` |
| `audit_findings` | `id`, `society_id`, `month_key`, `severity`, `area`, `finding`, `impact_paise`, `evidence`, `status`, `created_at` |
| `sync_log` | `id`, `society_id`, `synced_at`, `drive_folder_id`, `files_uploaded`, `status` |
| `sync_manifest` | `id`, `society_id`, `relative_path`, `sha256`, `drive_file_id`, `drive_folder_id`, `size_bytes`, `synced_at` |
| `bank_csv_profiles` | `id`, `society_id`, `header_signature`, `bank_name`, `account_no`, `fund_type`, `mapping_json`, `created_at` |

## 6. Frontend UI (`frontend/src/`)

**Pages:**
- `frontend/src/pages/ConsolidatedExport.tsx`
- `frontend/src/pages/DriveBackup.tsx`
- `frontend/src/pages/LogExpense.tsx`
- `frontend/src/pages/MonthlyAudit.tsx`
- `frontend/src/pages/WorkspaceHome.tsx`

**Components:**
- `frontend/src/components/ExceptionTable.tsx`
- `frontend/src/components/HelpTip.tsx`
- `frontend/src/components/ReceiptViewer.tsx`

## 7. Documentation & Visual Diagrams

**Docs (`docs/`):**
- `docs/2026-12-17-gdrive-backup-sync-design.md`
- `docs/2026-12-17-rwa-audit-desktop-app-design.md`
- `docs/2026-12-17-statutory-expense-audit-design.md`
- `docs/DEVELOPER_GUIDE.md`
- `docs/RWA_Statutory_Audit_User_Manual.html`
- `docs/RWA_Statutory_Audit_User_Manual.pdf`
- `docs/USER_PLAYBOOK.md`

**Archify Interactive Diagrams (`.archify/`):**
- `.archify/architecture-sanvi-app-20261217-133400/current-state.html`
- `.archify/architecture-sanvi-app-20261217-133400/future-state-gdrive.html`
- `.archify/workflow-user-setup-guide-20261217-131700/user-setup-guide.html`

## 8. Recent Commits

- `354d071` 2026-12-18 — test: add Playwright E2E spec for Multi-Bank CSV, 1-time Column Mapper, and Fund Toggle
- `c51bda6` 2026-12-18 — feat: add Multi-Bank UI badges, 1-time CSV Column Mapper, and 1-click Operating/Corpus toggle
- `84216cd` 2026-12-18 — feat: wire Multi-Bank detection, 1-time CSV profile API, and Fund Separation auto-refresh
- `0b1a3f8` 2026-12-18 — feat: add universal Indian bank CSV/Excel parser with Dr/Cr, reverse-order, and saved mappings
- `72d8080` 2026-12-18 — feat: add dedicated HDFC Bank and SBI PDF parsers with 0-paise verification
- `5819594` 2026-12-18 — feat: add shared 0-paise balance verifier, bank_csv_profiles table, and ParserRegistry
- `f1dcc51` 2026-12-18 — docs: add Phase 3 Multi-Bank Support implementation plan
- `0bc3a4a` 2026-12-18 — fix(workspace): auto-reconcile even when optional All Bills PDFs are password-locked and show relative folder paths
- `8c63c71` 2026-12-18 — feat(ux): add accessible HelpTip tooltips and contextual guidance across all 5 tabs
- `0820aa9` 2026-12-18 — test(desktop): add Playwright Electron functional test suite for IPC, controls, and export
