# Phase 2 Implementation Plan: Daily Expense Logger (Excel Export) + One-Click Google Drive Backup

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Deliver Phase 2 of the RWA Statutory Audit Desktop App: (A) a zero-friction **Daily Expense Logger UI** where the society manager logs expenses, attaches receipt photos/PDFs directly into `All Bills/<Month>/`, and saves to both SQLite and a clean `.xlsx` register; and (B) **One-Click Google Drive Backup & Restore** using OAuth2 Desktop Sign-In with the Society's Gmail account.

**Architecture:** Extends the existing local FastAPI + SQLite + React + Electron stack. Logged expenses write atomically to `expense_entries` (`source = 'APP_LOGGED'`) + `vouchers` + `reconciliation_matches` (pre-vouched!) and export to an `Expense_tracker_<FY>.xlsx` workbook matching the exact `Expense Entry 2026` schema. The new `backend/rwa_audit/sync/` package handles Drive URL parsing, `0600` OAuth2 credentials/tokens, `conn.backup()` atomic SQLite snapshots, and SHA-256 incremental Drive uploads tracked in `sync_manifest`.

**Tech Stack:** Python 3.11+ (FastAPI, `sqlite3`, `openpyxl`, `google-api-python-client`, `google-auth-oauthlib`, `pytest`, PyInstaller), React 18 + TypeScript + Tailwind + Vitest + Playwright, Electron.

**Specs:**
- `/Users/uttamkumar_barik/Documents/Sanvi/docs/2026-12-17-rwa-audit-desktop-app-design.md` (Section 5: Phase 2 Roadmap)
- `/Users/uttamkumar_barik/Documents/Sanvi/docs/2026-12-17-gdrive-backup-sync-design.md`

## Global Constraints
- Zero AI tokens burned; zero hosted cloud server; 100% free on the Society's `@gmail.com` Drive.
- Exact integer-paise currency math everywhere (`to_paise` / `from_paise`).
- Never modify/corrupt the user's original imported `.xlsx`; app-logged expenses persist in SQLite and export cleanly to a standalone `Expense_tracker_<FY>_AppExport.xlsx` (or append to a dedicated app-managed register `.xlsx`).
- OAuth client secrets and refresh tokens live strictly in OS `userData` (`data_dir`) with `0600` permissions and are NEVER returned by any API endpoint or written into the workspace folder.
- Atomic SQLite snapshot via `conn.backup()` before every Drive upload (never upload a live WAL `.db`).

## Review Focus
1. **Receipt attachment into `All Bills/<Month>/` with duplicate filename collision** — attaching two different `photo.jpg` files in the same month must never overwrite the first file (disambiguate filename + deduplicate by SHA-256) (Task 1).
2. **App-logged expense + Excel export round-trip** — exporting to `.xlsx` and re-importing via `ExpenseTrackerImporter` must produce 0 duplicate rows (Task 1 & 2).
3. **Malformed/varied Google Drive URLs & secret redaction** — `/drive/u/1/folders/<ID>?usp=sharing`, bare IDs, invalid URLs (HTTP 400), and zero secret leakage in `/gdrive/status` (Task 4).
4. **Atomic SQLite snapshot integrity & incremental SHA-256 Drive sync** — backed-up `.db` passes `PRAGMA integrity_check == 'ok'`; running Sync twice uploads 0 unchanged files (Task 5).

---

### Task 1: Expense Logger Backend Service (`expenses/logger.py`) & Excel Register Exporter

**Files:**
- Create: `backend/rwa_audit/expenses/__init__.py`
- Create: `backend/rwa_audit/expenses/logger.py`
- Test: `backend/tests/test_expense_logger.py`

**Interfaces:**
- Consumes: `to_paise`, `from_paise` (`money.py`); `content_hash` (`db.py`)
- Produces:
  - `DEFAULT_RWA_CATEGORIES: dict[str, list[str]]` (Utilities, Maintenance & Repairs, Security, Housekeeping, Equipment Replacement, Community & Events, Admin & Legal, Petty Cash)
  - `log_expense(conn, society_id, payload: dict, receipt_bytes: bytes | None = None, receipt_filename: str | None = None) -> dict` (inserts into `expense_entries` with `source='APP_LOGGED'`; if receipt provided, saves safely to `<workspace>/All Bills/<MonthName>/`, inserts into `vouchers`, and links via `reconciliation_matches`)
  - `update_logged_expense(conn, society_id, expense_id, payload: dict) -> dict`
  - `delete_logged_expense(conn, society_id, expense_id) -> None`
  - `export_expense_register_xlsx(conn, society_id, out_path: Path) -> Path` (writes exact `Expense Entry 2026` 11-column schema + `Non-Expense Transfers` tab)

- [ ] **Step 1:** Write failing tests in `backend/tests/test_expense_logger.py` covering logging an expense with a receipt image, filename collision handling (`photo.jpg` twice), editing/deleting an app-logged expense, and exporting to `.xlsx` + round-trip re-importing with 0 duplicates.
- [ ] **Step 2:** Run `pytest backend/tests/test_expense_logger.py -v` (RED).
- [ ] **Step 3:** Implement `backend/rwa_audit/expenses/logger.py`.
- [ ] **Step 4:** Run `pytest backend/tests/test_expense_logger.py -v` (GREEN) and commit.

---

### Task 2: FastAPI Expense Logger Endpoints (`POST/GET/PUT/DELETE /workspaces/{id}/expenses`)

**Files:**
- Modify: `backend/rwa_audit/api/app.py`
- Test: `backend/tests/test_expense_logger.py` (add FastAPI `TestClient` multipart upload + export download tests)

**Interfaces:**
- Produces:
  - `GET /workspaces/{id}/expenses` (optional `?month_key=YYYY-MM&source=APP_LOGGED`) → `{expenses, categories}`
  - `POST /workspaces/{id}/expenses` (`multipart/form-data`: expense fields + optional `receipt` file upload) → `{expense, voucher?}`
  - `PUT /workspaces/{id}/expenses/{expense_id}` → updated expense
  - `DELETE /workspaces/{id}/expenses/{expense_id}` → `{status: "deleted"}`
  - `POST /workspaces/{id}/expenses/export-xlsx` → writes `<workspace>/audit_output/Expense_tracker_<FY>_AppExport.xlsx` and returns `{excel_path, filename}`

- [ ] **Step 1:** Write failing API tests for multipart expense logging with receipt upload, listing, deleting, and exporting `.xlsx`.
- [ ] **Step 2:** Run `pytest backend/tests/test_expense_logger.py -v` (RED).
- [ ] **Step 3:** Add endpoints to `app.py` (all guarded by `with db_lock:`).
- [ ] **Step 4:** Run `pytest backend/tests/test_expense_logger.py -v` (GREEN) and commit.

---

### Task 3: Schema Migration (`sync_manifest`), Drive URL Parser & OAuth2 Credential Store

**Files:**
- Modify: `backend/pyproject.toml` (add `google-api-python-client`, `google-auth-oauthlib`, `google-auth-httplib2`)
- Modify: `backend/rwa_audit/db.py` (add `sync_manifest` table)
- Create: `backend/rwa_audit/sync/__init__.py`
- Create: `backend/rwa_audit/sync/url_parser.py`
- Create: `backend/rwa_audit/sync/auth.py`
- Test: `backend/tests/test_gdrive_auth_and_url.py`

**Interfaces:**
- Produces:
  - `extract_drive_folder_id(url_or_id: str) -> str`
  - `GDriveAuthManager(data_dir: Path)` (`save_client_config`, `status` with redacted secrets, `start_oauth_flow`, `get_credentials`, `disconnect`)

- [ ] **Step 1:** Install Google Drive Python deps into `backend/.venv`.
- [ ] **Step 2:** Write failing tests in `backend/tests/test_gdrive_auth_and_url.py` (Drive URL variants, invalid URL error, secret redaction, `0600` file permissions).
- [ ] **Step 3:** Run `pytest backend/tests/test_gdrive_auth_and_url.py -v` (RED).
- [ ] **Step 4:** Implement `sync_manifest` in `db.py`, `url_parser.py`, and `auth.py`.
- [ ] **Step 5:** Run `pytest backend/tests/test_gdrive_auth_and_url.py -v` (GREEN) and commit.

---

### Task 4: Atomic SQLite Snapshot & Incremental Google Drive Sync / Restore Engine

**Files:**
- Create: `backend/rwa_audit/sync/drive_client.py` (`DriveTransport` protocol + `GoogleDriveTransport` using Drive API v3)
- Create: `backend/rwa_audit/sync/engine.py` (`create_atomic_db_snapshot`, `sync_workspace_to_drive`, `restore_db_from_drive`)
- Test: `backend/tests/test_gdrive_sync_engine.py`

**Interfaces:**
- Produces:
  - `create_atomic_db_snapshot(conn: sqlite3.Connection, dest_path: Path) -> Path`
  - `sync_workspace_to_drive(conn, society_id, folder_id, transport, include_source_files=True) -> SyncResult`
  - `restore_db_from_drive(folder_id, transport, dest_db_path: Path) -> dict`

- [ ] **Step 1:** Write failing tests in `backend/tests/test_gdrive_sync_engine.py` using an offline `FakeDriveTransport` verifying `PRAGMA integrity_check == 'ok'`, folder creation, SHA-256 incremental deduplication (0 uploads on unchanged 2nd sync), in-place update on modified file, and restore verification.
- [ ] **Step 2:** Run `pytest backend/tests/test_gdrive_sync_engine.py -v` (RED).
- [ ] **Step 3:** Implement `drive_client.py` and `engine.py`.
- [ ] **Step 4:** Run `pytest backend/tests/test_gdrive_sync_engine.py -v` (GREEN) and commit.

---

### Task 5: FastAPI `/gdrive/*` Endpoints

**Files:**
- Modify: `backend/rwa_audit/api/app.py`
- Test: `backend/tests/test_gdrive_api.py`

**Interfaces:**
- Produces:
  - `GET /workspaces/{id}/gdrive/status`
  - `POST /workspaces/{id}/gdrive/config` (`{folder_url, client_id?, client_secret?}`)
  - `POST /workspaces/{id}/gdrive/connect`
  - `POST /workspaces/{id}/gdrive/disconnect`
  - `POST /workspaces/{id}/gdrive/sync` (`{include_source_files: bool}`)
  - `POST /workspaces/{id}/gdrive/restore`

- [ ] **Step 1:** Write failing API tests in `backend/tests/test_gdrive_api.py` (URL validation, secret redaction, sync with injected `FakeDriveTransport`, sync history).
- [ ] **Step 2:** Run `pytest backend/tests/test_gdrive_api.py -v` (RED).
- [ ] **Step 3:** Implement `/gdrive/*` routes in `app.py` (guarded by `with db_lock:`).
- [ ] **Step 4:** Run `pytest backend/tests -v` (GREEN) and commit.

---

### Task 6: Frontend UI — Daily Expense Logger (`LogExpense.tsx`) & Drive Backup (`DriveBackup.tsx`)

**Files:**
- Modify: `frontend/src/api/client.ts` (add typed Expense Logger + Drive Backup API methods)
- Create: `frontend/src/pages/LogExpense.tsx` (clean daily entry form with Category/Subcategory dropdowns, Payment Method, Vendor, Amount ₹, Approved By, drag-and-drop/file receipt attachment, recent logged expenses table, Delete, and 1-click **Export Updated Excel Register**)
- Create: `frontend/src/pages/DriveBackup.tsx` (Google Drive Backup Folder URL input, 1-time Society OAuth Client ID/Secret collapsible card, **Connect Society Google Drive** button, Scope toggle, 1-click **Sync Backup Now**, Sync History log, and **Restore Latest DB**)
- Modify: `frontend/src/App.tsx` (5-step top nav: `1. Workspace · 2. Log Expense · 3. Monthly Audit · 4. Export Pack · 5. Drive Backup`)

- [ ] **Step 1:** Implement `client.ts`, `LogExpense.tsx`, `DriveBackup.tsx`, and wire into `App.tsx`.
- [ ] **Step 2:** Run `npm --prefix frontend test -- --run && npm --prefix frontend run build` (0 TS errors, clean Vite build) and commit.

---

### Task 7: Playwright E2E Suite, Updated PDF User Manual & Rebuilt macOS `.dmg`

**Files:**
- Modify: `frontend/e2e/audit-journey.spec.ts` (add E2E assertions for logging an expense + attaching a receipt + exporting Excel register + configuring Google Drive Folder URL)
- Modify: `docs/RWA_Statutory_Audit_User_Manual.html` & re-render `docs/RWA_Statutory_Audit_User_Manual.pdf` (add Daily Expense Logger + Society Google Drive Backup sections)
- Rebuild: `desktop/resources/backend/rwa-audit-backend` & `desktop/dist/RWA Statutory Audit-1.0.0-arm64.dmg`

- [ ] **Step 1:** Extend `audit-journey.spec.ts` and run `npm --prefix frontend run test:e2e` (GREEN).
- [ ] **Step 2:** Update PDF User Manual, rebuild PyInstaller sidecar + macOS `.dmg`, and run full verification (`pytest`, `vitest`, `playwright`, `.dmg` smoke test).
- [ ] **Step 3:** Commit cleanly and verify `git status`.
