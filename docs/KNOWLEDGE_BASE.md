# Project Knowledge Base — Sanvi RWA Statutory Audit

> **Auto-generated** by `scripts/generate_kb.py` via Antigravity (`Stop` hook) and Git (`post-commit` hook).
> Do not hand-edit this file; update source files or docs and it will refresh automatically.

- **Updated:** 2027-01-01 20:18:00 UTC
- **Branch / Commit:** `feat/credit-card-cycle-reconciliation` @ `167a65d` — feat: polish audit UI and add safe desktop setup choices

---

## 1. Architecture Summary

- **Desktop Shell (`desktop/`):** Electron main process (`desktop/main.js`) spawns a local PyInstaller/Python FastAPI sidecar on an ephemeral `127.0.0.1` port, waits for `/health`, and loads the React UI same-origin.
- **Frontend (`frontend/src/`):** React + Vite SPA served by the local sidecar (`1. Workspace`, `2. Monthly Audit`, `3. Export Pack`).
- **Backend (`backend/rwa_audit/`):** Local-first FastAPI server + SQLite (`userData/rwa_audit.db`), strictly read-only on user workspace folders (`statements/`, `register/`, `All Bills/`).
- **Outputs:** Writes 8-tab `Statutory_Audit_Pack_<FY>.xlsx` and `Statutory_Audit_Report_<FY>.md` to `<workspace>/audit_output/consolidated/`.

## 2. Electron IPC Channels (`desktopBridge`)

- `get-api-base-url`
- `open-google-cloud-console`
- `open-path`
- `pick-files`
- `pick-folder`
- `setup-choice`

## 3. Backend Modules (`backend/rwa_audit/`)

| Module | Summary |
|---|---|
| `backend/rwa_audit/api/app.py` | FastAPI REST server for the local-first RWA Statutory Audit desktop app. |
| `backend/rwa_audit/api/entry.py` | PyInstaller / Electron sidecar entrypoint binding an ephemeral localhost port. |
| `backend/rwa_audit/api/guards.py` | Keep the local engine reachable only from this computer's own app pages. |
| `backend/rwa_audit/branding.py` | Product identity, owner and support contact shown in the app and on every exported report. |
| `backend/rwa_audit/db.py` | SQLite database initialization, schema migrations, and content-hash helpers. |
| `backend/rwa_audit/engine/card_common.py` | Shared credit-card payment classification. |
| `backend/rwa_audit/engine/card_reconciliation.py` | Evidence-based credit-card statement reconciliation. |
| `backend/rwa_audit/engine/controls.py` | Standard Indian RWA statutory audit control checks. |
| `backend/rwa_audit/engine/income.py` | Classify bank credits into income categories for the receipts statements. |
| `backend/rwa_audit/engine/receipt_reviews.py` | Receipt review state for distinct reconciled expenses. |
| `backend/rwa_audit/engine/reconciler.py` | Month-by-month deterministic Bank <-> Expense Tracker reconciler. |
| `backend/rwa_audit/engine/stitcher.py` | Cross-month timing stitcher and persistent auditor override management. |
| `backend/rwa_audit/engine/transfers.py` | Corpus<->Operating internal transfer and debit+credit auto-reversal pairing. |
| `backend/rwa_audit/expenses/logger.py` | Expense logger service: SQLite persistence, receipt filing, and Expense_tracker_2026 Excel export. |
| `backend/rwa_audit/expenses/tracker_sync.py` | — |
| `backend/rwa_audit/exporters/agm_budget.py` | Local AGM expense analysis and shareable budget-planning exports. |
| `backend/rwa_audit/exporters/excel_pack.py` | 8-tab Statutory Audit Pack Excel exporter using openpyxl. |
| `backend/rwa_audit/exporters/period_balances.py` | — |
| `backend/rwa_audit/exporters/report_md.py` | Statutory Auditor Management-Letter Markdown Report exporter. |
| `backend/rwa_audit/exporters/safe_cells.py` | Keep imported and typed text from executing as formulas in exported workbooks. |
| `backend/rwa_audit/exporters/statements.py` | Receipts & Payments and Income & Expenditure figures for the auditor / AGM pack. |
| `backend/rwa_audit/fiscal_year.py` | Financial-year boundaries used to scope an RWA audit workspace. |
| `backend/rwa_audit/licensing.py` | Offline per-society, per-financial-year licence keys (Ed25519 signatures). |
| `backend/rwa_audit/money.py` | Exact integer-paise / Decimal currency helpers for Indian Rupees. |
| `backend/rwa_audit/parsers/balance_check.py` | Shared 0-paise running-balance proof for all Indian bank statement parsers. |
| `backend/rwa_audit/parsers/base.py` | Abstract base classes and dataclasses for pluggable RWA parsers. |
| `backend/rwa_audit/parsers/bills_scanner.py` | All Bills folder scanner, month normalizer, and safe digital PDF / CC statement extractor. |
| `backend/rwa_audit/parsers/card_rows.py` | Shared parsing helpers for transaction rows in card statements. |
| `backend/rwa_audit/parsers/card_statement.py` | Conservative parsing of explicitly labelled credit-card statements. |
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
| `GET` | `/health` | `health` | L587 |
| `GET` | `/workspaces/{society_id}/income` | `get_income` | L664 |
| `GET` | `/workspaces/{society_id}/statements` | `get_statements` | L675 |
| `PUT` | `/workspaces/{society_id}/income/{txn_id}` | `put_income_category` | L683 |
| `GET` | `/workspaces/{society_id}/licence` | `get_licence` | L709 |
| `POST` | `/workspaces/{society_id}/licence` | `post_licence` | L715 |
| `GET` | `/about` | `about` | L732 |
| `GET` | `/workspaces` | `list_workspaces` | L742 |
| `POST` | `/workspaces/open` | `open_workspace` | L748 |
| `GET` | `/workspaces/{society_id}/pdf-passwords` | `legacy_pdf_password_count` | L829 |
| `DELETE` | `/workspaces/{society_id}/pdf-passwords` | `remove_legacy_pdf_passwords` | L838 |
| `POST` | `/workspaces/{society_id}/import` | `import_workspace` | L846 |
| `POST` | `/workspaces/{society_id}/bank-csv-profiles` | `create_bank_csv_profile` | L974 |
| `POST` | `/workspaces/{society_id}/accounts/{account_id}/fund-type` | `update_account_fund_type` | L992 |
| `GET` | `/workspaces/{society_id}/findings/summary` | `findings_summary` | L1020 |
| `GET` | `/workspaces/{society_id}/months` | `list_months` | L1055 |
| `POST` | `/workspaces/{society_id}/reconcile-all` | `run_reconcile_all` | L1128 |
| `POST` | `/workspaces/{society_id}/months/{month_key}/reconcile` | `run_month_reconcile` | L1153 |
| `GET` | `/workspaces/{society_id}/months/{month_key}/card-reconciliation` | `card_reconciliation_month` | L1171 |
| `POST` | `/workspaces/{society_id}/card-reconciliation/decisions` | `card_reconciliation_decision` | L1181 |
| `GET` | `/workspaces/{society_id}/months/{month_key}` | `get_month_detail` | L1204 |
| `GET` | `/workspaces/{society_id}/vouchers` | `list_fy_vouchers` | L1436 |
| `POST` | `/workspaces/{society_id}/overrides` | `save_override` | L1444 |
| `DELETE` | `/workspaces/{society_id}/overrides/{override_id}` | `remove_override` | L1529 |
| `POST` | `/workspaces/{society_id}/receipt-reviews` | `confirm_receipt_review` | L1547 |
| `POST` | `/workspaces/{society_id}/vouchers/unlink` | `unlink_expense_voucher` | L1587 |
| `POST` | `/workspaces/{society_id}/vouchers/{voucher_id}/reread` | `reread_voucher` | L1604 |
| `PATCH` | `/workspaces/{society_id}/vouchers/{voucher_id}` | `correct_voucher` | L1657 |
| `GET` | `/workspaces/{society_id}/vouchers/{voucher_id}/file` | `get_voucher_file` | L1714 |
| `POST` | `/workspaces/{society_id}/export` | `export_pack` | L1734 |
| `POST` | `/workspaces/{society_id}/agm-budget-insights` | `export_agm_budget_insights` | L1804 |
| `GET` | `/workspaces/{society_id}/exports/{filename}` | `download_export_file` | L1825 |
| `GET` | `/workspaces/{society_id}/expenses` | `list_expenses` | L1839 |
| `POST` | `/workspaces/{society_id}/expenses` | `create_expense` | L1933 |
| `PUT` | `/workspaces/{society_id}/expenses/{expense_id}` | `edit_expense` | L1990 |
| `POST` | `/workspaces/{society_id}/expenses/{expense_id}/receipt` | `attach_expense_receipt` | L2022 |
| `DELETE` | `/workspaces/{society_id}/expenses/{expense_id}` | `remove_expense` | L2056 |
| `POST` | `/workspaces/{society_id}/expenses/sync-tracker` | `retry_expense_tracker_sync` | L2088 |
| `POST` | `/workspaces/{society_id}/expenses/export-xlsx` | `export_expenses_xlsx` | L2094 |
| `GET` | `/workspaces/{society_id}/gdrive/status` | `gdrive_status` | L2114 |
| `POST` | `/workspaces/{society_id}/gdrive/config` | `gdrive_save_config` | L2119 |
| `POST` | `/workspaces/{society_id}/gdrive/connect` | `gdrive_connect` | L2141 |
| `POST` | `/workspaces/{society_id}/gdrive/disconnect` | `gdrive_disconnect` | L2154 |
| `POST` | `/workspaces/{society_id}/gdrive/sync` | `gdrive_sync` | L2161 |
| `POST` | `/workspaces/{society_id}/gdrive/restore` | `gdrive_restore` | L2189 |

## 5. SQLite Database Schema (`backend/rwa_audit/db.py`)

| Table | Columns |
|---|---|
| `societies` | `id`, `name`, `financial_year`, `workspace_dir`, `corpus_account_no`, `operating_account_no`, `opening_petty_cash_paise`, `approval_threshold_paise`, `drive_folder_id`, `created_at` |
| `bank_accounts` | `id`, `society_id`, `account_no`, `account_name`, `fund_type`, `bank_name`, `opening_balance_paise`, `closing_balance_paise`, `statement_start`, `statement_end`, `balance_verified` |
| `bank_transactions` | `id`, `account_id`, `content_key`, `sno`, `txn_date`, `txn_id`, `cheque_no`, `narration`, `debit_paise`, `credit_paise`, `running_balance_paise`, `source_file`, `source_page`, `month_key`, `classification` |
| `expense_entries` | `id`, `society_id`, `content_key`, `source`, `source_sheet`, `source_row_no`, `txn_date`, `month_key`, `quarter`, `category`, `subcategory`, `description`, `amount_paise`, `payment_method`, `vendor_name`, `receipt_no`, `approved_by`, `is_non_expense_transfer` |
| `expense_advances` | `expense_entry_id`, `agreed_total_paise` |
| `pdf_passwords` | `society_id`, `file_name`, `password` |
| `credit_card_items` | `id`, `society_id`, `content_key`, `statement_file`, `statement_month`, `txn_date`, `merchant`, `amount_paise`, `linked_bank_txn_id` |
| `vouchers` | `id`, `society_id`, `voucher_code`, `month_key`, `file_path`, `file_name`, `file_hash`, `file_type`, `drive_url`, `ocr_vendor`, `ocr_date`, `ocr_invoice_no`, `ocr_amount_paise`, `ocr_confidence`, `ocr_raw_text`, `card_manual_details_verified` |
| `receipt_reviews` | `society_id`, `expense_content_key`, `voucher_file_hash`, `confirmed_at` |
| `card_statements` | `id`, `society_id`, `file_hash`, `source_path`, `period_start`, `period_end`, `opening_paise`, `purchases_paise`, `payments_credits_paise`, `total_due_paise`, `card_ref`, `issues_json`, `complete`, `active` |
| `card_statement_sources` | `society_id`, `source_path`, `statement_id`, `observed_hash`, `state` |
| `card_statement_lines` | `id`, `statement_id`, `source_key`, `page`, `line`, `txn_date`, `merchant`, `amount_paise`, `kind`, `reference` |
| `card_expense_links` | `line_id`, `expense_entry_id`, `origin`, `stale`, `evidence_hash`, `note` |
| `card_receipt_links` | `line_id`, `voucher_id`, `origin`, `stale`, `evidence_hash`, `note` |
| `card_settlements` | `statement_id`, `bank_txn_id`, `origin`, `stale`, `evidence_hash`, `note` |
| `card_link_history` | `id`, `society_id`, `link_type`, `target_id`, `linked_id`, `origin`, `evidence_hash`, `note`, `archived_at` |
| `card_decisions` | `id`, `society_id`, `action`, `target_type`, `target_id`, `linked_id`, `note`, `stale`, `created_at` |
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
- `frontend/src/components/CardReconciliation.tsx`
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
- `docs/RELEASE_QA_CHECKLIST.md`
- `docs/RWA_Statutory_Audit_User_Manual.html`
- `docs/RWA_Statutory_Audit_User_Manual.pdf`
- `docs/USER_PLAYBOOK.md`

**Archify Interactive Diagrams (`.archify/`):**
- `.archify/architecture-sanvi-app-20261217-133400/current-state.html`
- `.archify/architecture-sanvi-app-20261217-133400/future-state-gdrive.html`
- `.archify/workflow-user-setup-guide-20261217-131700/user-setup-guide.html`

## 8. Recent Commits

- `167a65d` 2027-01-02 — feat: polish audit UI and add safe desktop setup choices
- `5a4f22a` 2027-01-01 — feat: add credit card cycle reconciliation
- `67fcd98` 2026-12-31 — fix(ui): repair MonthlyAudit split grid, add full-width Stacked layout, and polish contrast and a11y for v1.0.1
- `a443c2c` 2026-12-26 — ci: build Apple Silicon on macos-26
- `4df9f99` 2026-12-25 — release: version 1.0.1 and install notes
- `f19fcbd` 2026-12-25 — build: seal the macOS app so downloads are not reported as damaged
- `a578b0b` 2026-12-25 — fix: take transfer and name matching from each workspace, not one society
- `676174c` 2026-12-25 — test: compare desktop paths with Windows short names expanded
- `c3b8541` 2026-12-25 — ci: find the Windows app where the one-click installer puts it
- `5c3a4b6` 2026-12-25 — fix: poll the parent pipe on Windows so library loads are not stalled
