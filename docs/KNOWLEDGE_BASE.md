# Project Knowledge Base — Sanvi RWA Statutory Audit

> **Auto-generated** by `scripts/generate_kb.py` via Antigravity (`Stop` hook) and Git (`post-commit` hook).
> Do not hand-edit this file; update source files or docs and it will refresh automatically.

- **Updated:** 2026-12-24 11:59:52 UTC
- **Branch / Commit:** `feat/multi-payment-bills` @ `7b6b06b` — Merge pull request #6 from uttamkb/fix/split-match-row-amount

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
| `backend/rwa_audit/branding.py` | Product identity, owner and support contact shown in the app and on every exported report. |
| `backend/rwa_audit/db.py` | SQLite database initialization, schema migrations, and content-hash helpers. |
| `backend/rwa_audit/engine/controls.py` | Standard Indian RWA statutory audit control checks. |
| `backend/rwa_audit/engine/income.py` | Classify bank credits into income categories for the receipts statements. |
| `backend/rwa_audit/engine/reconciler.py` | Month-by-month deterministic Bank <-> Expense Tracker reconciler. |
| `backend/rwa_audit/engine/stitcher.py` | Cross-month timing stitcher and persistent auditor override management. |
| `backend/rwa_audit/engine/transfers.py` | Corpus<->Operating internal transfer and debit+credit auto-reversal pairing. |
| `backend/rwa_audit/expenses/logger.py` | Expense logger service: SQLite persistence, receipt filing, and Expense_tracker_2026 Excel export. |
| `backend/rwa_audit/expenses/tracker_sync.py` | — |
| `backend/rwa_audit/exporters/agm_budget.py` | Local AGM expense analysis and shareable budget-planning exports. |
| `backend/rwa_audit/exporters/excel_pack.py` | 8-tab Statutory Audit Pack Excel exporter using openpyxl. |
| `backend/rwa_audit/exporters/period_balances.py` | — |
| `backend/rwa_audit/exporters/report_md.py` | Statutory Auditor Management-Letter Markdown Report exporter. |
| `backend/rwa_audit/exporters/statements.py` | Receipts & Payments and Income & Expenditure figures for the auditor / AGM pack. |
| `backend/rwa_audit/fiscal_year.py` | Financial-year boundaries used to scope an RWA audit workspace. |
| `backend/rwa_audit/licensing.py` | Offline per-society, per-financial-year licence keys (Ed25519 signatures). |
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
| `GET` | `/health` | `health` | L443 |
| `GET` | `/workspaces/{society_id}/income` | `get_income` | L505 |
| `GET` | `/workspaces/{society_id}/statements` | `get_statements` | L516 |
| `PUT` | `/workspaces/{society_id}/income/{txn_id}` | `put_income_category` | L524 |
| `GET` | `/workspaces/{society_id}/licence` | `get_licence` | L550 |
| `POST` | `/workspaces/{society_id}/licence` | `post_licence` | L556 |
| `GET` | `/about` | `about` | L573 |
| `GET` | `/workspaces` | `list_workspaces` | L583 |
| `POST` | `/workspaces/open` | `open_workspace` | L589 |
| `POST` | `/workspaces/{society_id}/import` | `import_workspace` | L636 |
| `POST` | `/workspaces/{society_id}/bank-csv-profiles` | `create_bank_csv_profile` | L755 |
| `POST` | `/workspaces/{society_id}/accounts/{account_id}/fund-type` | `update_account_fund_type` | L773 |
| `GET` | `/workspaces/{society_id}/findings/summary` | `findings_summary` | L801 |
| `GET` | `/workspaces/{society_id}/months` | `list_months` | L832 |
| `POST` | `/workspaces/{society_id}/reconcile-all` | `run_reconcile_all` | L905 |
| `POST` | `/workspaces/{society_id}/months/{month_key}/reconcile` | `run_month_reconcile` | L929 |
| `GET` | `/workspaces/{society_id}/months/{month_key}` | `get_month_detail` | L938 |
| `GET` | `/workspaces/{society_id}/vouchers` | `list_fy_vouchers` | L1149 |
| `POST` | `/workspaces/{society_id}/overrides` | `save_override` | L1157 |
| `DELETE` | `/workspaces/{society_id}/overrides/{override_id}` | `remove_override` | L1227 |
| `POST` | `/workspaces/{society_id}/vouchers/unlink` | `unlink_expense_voucher` | L1246 |
| `PATCH` | `/workspaces/{society_id}/vouchers/{voucher_id}` | `correct_voucher` | L1262 |
| `GET` | `/workspaces/{society_id}/vouchers/{voucher_id}/file` | `get_voucher_file` | L1315 |
| `POST` | `/workspaces/{society_id}/export` | `export_pack` | L1333 |
| `POST` | `/workspaces/{society_id}/agm-budget-insights` | `export_agm_budget_insights` | L1386 |
| `GET` | `/workspaces/{society_id}/exports/{filename}` | `download_export_file` | L1407 |
| `GET` | `/workspaces/{society_id}/expenses` | `list_expenses` | L1421 |
| `POST` | `/workspaces/{society_id}/expenses` | `create_expense` | L1483 |
| `PUT` | `/workspaces/{society_id}/expenses/{expense_id}` | `edit_expense` | L1536 |
| `POST` | `/workspaces/{society_id}/expenses/{expense_id}/receipt` | `attach_expense_receipt` | L1569 |
| `DELETE` | `/workspaces/{society_id}/expenses/{expense_id}` | `remove_expense` | L1603 |
| `POST` | `/workspaces/{society_id}/expenses/sync-tracker` | `retry_expense_tracker_sync` | L1635 |
| `POST` | `/workspaces/{society_id}/expenses/export-xlsx` | `export_expenses_xlsx` | L1641 |
| `GET` | `/workspaces/{society_id}/gdrive/status` | `gdrive_status` | L1661 |
| `POST` | `/workspaces/{society_id}/gdrive/config` | `gdrive_save_config` | L1666 |
| `POST` | `/workspaces/{society_id}/gdrive/connect` | `gdrive_connect` | L1688 |
| `POST` | `/workspaces/{society_id}/gdrive/disconnect` | `gdrive_disconnect` | L1701 |
| `POST` | `/workspaces/{society_id}/gdrive/sync` | `gdrive_sync` | L1708 |
| `POST` | `/workspaces/{society_id}/gdrive/restore` | `gdrive_restore` | L1736 |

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
| `income_overrides` | `id`, `society_id`, `bank_content_key`, `category` |
| `licences` | `society_id`, `fy`, `key` |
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
- `frontend/src/components/AuditorPackPanel.tsx`
- `frontend/src/components/Collapsible.tsx`
- `frontend/src/components/ExceptionTable.tsx`
- `frontend/src/components/HelpTip.tsx`
- `frontend/src/components/ReceiptInspector.tsx`
- `frontend/src/components/ReceiptViewer.tsx`
- `frontend/src/components/StagingTray.tsx`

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

- `7b6b06b` 2026-12-24 — Merge pull request #6 from uttamkb/fix/split-match-row-amount
- `745e769` 2026-12-24 — fix: compact split row, matched tab count; add April real-data Playwright check
- `64d5e94` 2026-12-24 — fix: a split payment is one row in the Matched table, with its register entries inside
- `bd0ec8d` 2026-12-24 — fix: one bill behind a split payment can be found and linked to all its rows (up to 6)
- `4e2587e` 2026-12-24 — fix: split-match rows show their own amount, not the whole bank debit
- `88dc7cc` 2026-12-24 — Merge pull request #4 from uttamkb/feat/auditor-pack-and-licence
- `b657e28` 2026-12-24 — Merge pull request #5 from uttamkb/feat/expense-first-bill-finder
- `a345f49` 2026-12-24 — fix: switching expense moves the viewer off the previous bill when nothing ranks
- `5f57e4b` 2026-12-24 — fix: copyright on AGM exports, wider fingerprint, months param validation, no repeat reconcile on reads
- `5855bfa` 2026-12-24 — fix: statement balances, income categories, licence FY spelling and DRAFT banner from review
