# Project Knowledge Base — Sanvi RWA Statutory Audit

> **Auto-generated** by `scripts/generate_kb.py` via Antigravity (`Stop` hook) and Git (`post-commit` hook).
> Do not hand-edit this file; update source files or docs and it will refresh automatically.

- **Updated:** 2026-12-23 03:25:39 UTC
- **Branch / Commit:** `test/backend-coverage` @ `3e9c621` — test: address review — portable coverage floor, Windows guards, stronger assertions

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
| `backend/rwa_audit/expenses/tracker_sync.py` | — |
| `backend/rwa_audit/exporters/agm_budget.py` | Local AGM expense analysis and shareable budget-planning exports. |
| `backend/rwa_audit/exporters/excel_pack.py` | 8-tab Statutory Audit Pack Excel exporter using openpyxl. |
| `backend/rwa_audit/exporters/period_balances.py` | — |
| `backend/rwa_audit/exporters/report_md.py` | Statutory Auditor Management-Letter Markdown Report exporter. |
| `backend/rwa_audit/fiscal_year.py` | Financial-year boundaries used to scope an RWA audit workspace. |
| `backend/rwa_audit/money.py` | Exact integer-paise / Decimal currency helpers for Indian Rupees. |
| `backend/rwa_audit/parsers/balance_check.py` | Shared 0-paise running-balance proof for all Indian bank statement parsers. |
| `backend/rwa_audit/parsers/base.py` | Abstract base classes and dataclasses for pluggable RWA parsers. |
| `backend/rwa_audit/parsers/bills_scanner.py` | All Bills folder scanner, month normalizer, and safe digital PDF / CC statement extractor. |
| `backend/rwa_audit/parsers/expense_tracker.py` | Expense tracker importer for Expense_tracker_2026 (.xlsx/.csv) and Society_Expense_Register.xlsx. |
| `backend/rwa_audit/parsers/generic_bank_tabular.py` | Universal CSV & Excel (.xlsx) bank statement parser for all Indian banks. |
| `backend/rwa_audit/parsers/hdfc_bank.py` | HDFC Bank PDF statement parser with 0-paise running-balance proof. |
| `backend/rwa_audit/parsers/icici_bank.py` | ICICI Bank PDF account statement parser with 0-paise running-balance proof. |
| `backend/rwa_audit/parsers/ocr.py` | Offline receipt OCR (RapidOCR / ONNX) with Indian-invoice field extraction. |
| `backend/rwa_audit/parsers/registry.py` | Unified pluggable Multi-Bank Parser Registry & spreadsheet classifier. |
| `backend/rwa_audit/parsers/sbi_bank.py` | State Bank of India (SBI) PDF statement parser with 0-paise running-balance proof. |
| `backend/rwa_audit/sync/auth.py` | OAuth2 Desktop credential and token store for Society Google Drive backup. |
| `backend/rwa_audit/sync/drive_client.py` | Google Drive API v3 transport layer with a clean testable protocol. |
| `backend/rwa_audit/sync/engine.py` | Atomic SQLite snapshot, incremental SHA-256 Drive backup, and DB restore. |
| `backend/rwa_audit/sync/url_parser.py` | Parse and validate Google Drive folder URLs or bare folder IDs. |

## 4. FastAPI REST Endpoints (`backend/rwa_audit/api/app.py`)

| Method | Route | Handler | Line |
|---|---|---|---|
| `GET` | `/health` | `health` | L348 |
| `GET` | `/workspaces` | `list_workspaces` | L352 |
| `POST` | `/workspaces/open` | `open_workspace` | L358 |
| `POST` | `/workspaces/{society_id}/import` | `import_workspace` | L405 |
| `POST` | `/workspaces/{society_id}/bank-csv-profiles` | `create_bank_csv_profile` | L524 |
| `POST` | `/workspaces/{society_id}/accounts/{account_id}/fund-type` | `update_account_fund_type` | L542 |
| `GET` | `/workspaces/{society_id}/findings/summary` | `findings_summary` | L570 |
| `GET` | `/workspaces/{society_id}/months` | `list_months` | L601 |
| `POST` | `/workspaces/{society_id}/reconcile-all` | `run_reconcile_all` | L674 |
| `POST` | `/workspaces/{society_id}/months/{month_key}/reconcile` | `run_month_reconcile` | L698 |
| `GET` | `/workspaces/{society_id}/months/{month_key}` | `get_month_detail` | L707 |
| `POST` | `/workspaces/{society_id}/overrides` | `save_override` | L924 |
| `DELETE` | `/workspaces/{society_id}/overrides/{override_id}` | `remove_override` | L994 |
| `POST` | `/workspaces/{society_id}/vouchers/unlink` | `unlink_expense_voucher` | L1013 |
| `PATCH` | `/workspaces/{society_id}/vouchers/{voucher_id}` | `correct_voucher` | L1029 |
| `GET` | `/workspaces/{society_id}/vouchers/{voucher_id}/file` | `get_voucher_file` | L1082 |
| `POST` | `/workspaces/{society_id}/export` | `export_pack` | L1100 |
| `POST` | `/workspaces/{society_id}/agm-budget-insights` | `export_agm_budget_insights` | L1151 |
| `GET` | `/workspaces/{society_id}/exports/{filename}` | `download_export_file` | L1172 |
| `GET` | `/workspaces/{society_id}/expenses` | `list_expenses` | L1186 |
| `POST` | `/workspaces/{society_id}/expenses` | `create_expense` | L1244 |
| `PUT` | `/workspaces/{society_id}/expenses/{expense_id}` | `edit_expense` | L1297 |
| `POST` | `/workspaces/{society_id}/expenses/{expense_id}/receipt` | `attach_expense_receipt` | L1330 |
| `DELETE` | `/workspaces/{society_id}/expenses/{expense_id}` | `remove_expense` | L1364 |
| `POST` | `/workspaces/{society_id}/expenses/sync-tracker` | `retry_expense_tracker_sync` | L1396 |
| `POST` | `/workspaces/{society_id}/expenses/export-xlsx` | `export_expenses_xlsx` | L1402 |
| `GET` | `/workspaces/{society_id}/gdrive/status` | `gdrive_status` | L1422 |
| `POST` | `/workspaces/{society_id}/gdrive/config` | `gdrive_save_config` | L1427 |
| `POST` | `/workspaces/{society_id}/gdrive/connect` | `gdrive_connect` | L1449 |
| `POST` | `/workspaces/{society_id}/gdrive/disconnect` | `gdrive_disconnect` | L1462 |
| `POST` | `/workspaces/{society_id}/gdrive/sync` | `gdrive_sync` | L1469 |
| `POST` | `/workspaces/{society_id}/gdrive/restore` | `gdrive_restore` | L1497 |

## 5. SQLite Database Schema (`backend/rwa_audit/db.py`)

| Table | Columns |
|---|---|
| `societies` | `id`, `name`, `financial_year`, `workspace_dir`, `corpus_account_no`, `operating_account_no`, `opening_petty_cash_paise`, `approval_threshold_paise`, `drive_folder_id`, `created_at` |
| `bank_accounts` | `id`, `society_id`, `account_no`, `account_name`, `fund_type`, `bank_name`, `opening_balance_paise`, `closing_balance_paise`, `statement_start`, `statement_end`, `balance_verified` |
| `bank_transactions` | `id`, `account_id`, `content_key`, `sno`, `txn_date`, `txn_id`, `cheque_no`, `narration`, `debit_paise`, `credit_paise`, `running_balance_paise`, `source_file`, `source_page`, `month_key`, `classification` |
| `expense_entries` | `id`, `society_id`, `content_key`, `source`, `source_sheet`, `source_row_no`, `txn_date`, `month_key`, `quarter`, `category`, `subcategory`, `description`, `amount_paise`, `payment_method`, `vendor_name`, `receipt_no`, `approved_by`, `is_non_expense_transfer` |
| `pdf_passwords` | `society_id`, `file_name`, `password` |
| `credit_card_items` | `id`, `society_id`, `content_key`, `statement_file`, `statement_month`, `txn_date`, `merchant`, `amount_paise`, `linked_bank_txn_id` |
| `vouchers` | `id`, `society_id`, `voucher_code`, `month_key`, `file_path`, `file_name`, `file_hash`, `file_type`, `drive_url`, `ocr_vendor`, `ocr_date`, `ocr_invoice_no`, `ocr_amount_paise`, `ocr_confidence`, `ocr_raw_text` |
| `reconciliation_matches` | `id`, `society_id`, `month_key`, `bank_txn_id`, `expense_entry_id`, `voucher_id`, `paired_bank_txn_id`, `match_tier`, `tds_paise`, `status`, `notes`, `created_at` |
| `monthly_overrides` | `id`, `society_id`, `month_key`, `target_type`, `target_content_key`, `resolution_type`, `linked_content_key`, `note`, `resolved_by`, `created_at` |
| `audit_findings` | `id`, `society_id`, `month_key`, `severity`, `area`, `finding`, `impact_paise`, `evidence`, `status`, `created_at` |
| `sync_log` | `id`, `society_id`, `synced_at`, `drive_folder_id`, `files_uploaded`, `status` |
| `sync_manifest` | `id`, `society_id`, `relative_path`, `sha256`, `drive_file_id`, `drive_folder_id`, `size_bytes`, `synced_at` |
| `bank_csv_profiles` | `id`, `society_id`, `header_signature`, `bank_name`, `account_no`, `fund_type`, `mapping_json`, `created_at` |
| `expense_tracker_sync_queue` | `society_id`, `last_error`, `queued_at` |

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

- `3e9c621` 2026-12-23 — test: address review — portable coverage floor, Windows guards, stronger assertions
- `e7c1baa` 2026-12-23 — test: raise coverage floor to measured level
- `6271f7f` 2026-12-23 — test: cover desktop sidecar entrypoint
- `bbc8694` 2026-12-23 — test: cover API error paths, import idempotency and override durability
- `ad40119` 2026-12-23 — test: cover bank format detection and unsupported-file errors
- `6a080a7` 2026-12-23 — test: cover override deletion, voucher unlink and re-stitching
- `d85ad87` 2026-12-23 — test: cover Google OAuth manager and revoked-session handling
- `6b5ca5b` 2026-12-23 — test: cover Google Drive transport with a fake service
- `dfc97ad` 2026-12-23 — test: add coverage tooling, floor and shared test helpers
- `00a5258` 2026-12-23 — fix: clear recurring findings when switching society
