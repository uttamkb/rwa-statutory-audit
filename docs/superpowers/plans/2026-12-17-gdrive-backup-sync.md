# Phase 2A: One-Click Google Drive Backup & Restore Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Add one-click incremental Google Drive backup (atomic SQLite snapshot + audit reports + optional full society vault) and restore to the RWA Statutory Audit Desktop App using OAuth2 Desktop Sign-In with the Society's Gmail account.

**Architecture:** A new `backend/rwa_audit/sync/` module parses Drive folder URLs, manages local `0600` OAuth2 credentials/tokens (`google-api-python-client`, `google-auth-oauthlib`), takes atomic SQLite snapshots via `conn.backup()`, and performs SHA-256 incremental uploads tracked in a `sync_manifest` table. FastAPI exposes `/gdrive/*` endpoints consumed by a new **Drive Backup** panel in React + top-bar **Sync** status indicator.

**Tech Stack:** Python (`google-api-python-client`, `google-auth-oauthlib`, `sqlite3`, FastAPI), React + TypeScript + Tailwind, Vitest, Playwright, PyInstaller + Electron.

**Spec:** `/Users/uttamkumar_barik/Documents/Sanvi/docs/2026-12-17-gdrive-backup-sync-design.md`

## Global Constraints
- Zero AI tokens burned; zero hosted server required; 100% free on the Society's `@gmail.com` Drive.
- Credentials & tokens MUST live in OS `userData` (`data_dir`) with `0600` permissions — NEVER inside the society's workspace folder or git repo.
- Atomic SQLite snapshot via `conn.backup()` before every upload (never upload a live WAL `.db`).
- All sync unit tests use a clean `DriveClient` protocol/fake so tests run 100% offline with zero live Google API calls.

## Review Focus
1. **Malformed or varied Google Drive URLs** (`https://drive.google.com/drive/u/0/folders/<ID>?usp=sharing`, bare `<ID>`, invalid URL) — must parse cleanly or return a clear 400 error (Task 1).
2. **Atomic SQLite snapshot integrity** — backed-up `.db` must pass `PRAGMA integrity_check == 'ok'` even while WAL transactions are open (Task 2).
3. **Incremental SHA-256 deduplication** — running Sync twice with no file changes must upload 0 files on the second run; modifying 1 file must update only that file in place (Task 2).
4. **OAuth token security & missing-credentials UX** — never leak `client_secret` or `refresh_token` in API responses; show clear setup instructions if Drive isn't connected yet (Task 3 & 4).

---

### Task 1: Schema Migration (`sync_manifest`), Drive URL Parser & Credential Store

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
  - `GDriveAuthManager(data_dir: Path)` with `save_client_config(client_id, client_secret)`, `status() -> dict` (never returns secrets!), `start_oauth_flow(port=0) -> dict`, `get_credentials()`, `disconnect()`

- [ ] **Step 1:** Add Google Drive libraries to `backend/pyproject.toml` and install in `backend/.venv`.
- [ ] **Step 2:** Write failing tests in `backend/tests/test_gdrive_auth_and_url.py` testing Drive URL variants (`/drive/folders/<ID>`, `/drive/u/1/folders/<ID>?usp=drive_link`, bare ID, invalid URL raising `ValueError`) and `GDriveAuthManager.status()` hiding `client_secret`.
- [ ] **Step 3:** Run `pytest backend/tests/test_gdrive_auth_and_url.py -v` (RED).
- [ ] **Step 4:** Implement `sync_manifest` table in `db.py`, `url_parser.py`, and `auth.py`.
- [ ] **Step 5:** Run `pytest backend/tests/test_gdrive_auth_and_url.py -v` (GREEN) and commit.

---

### Task 2: Atomic SQLite Snapshot & Incremental Drive Sync / Restore Engine

**Files:**
- Create: `backend/rwa_audit/sync/drive_client.py` (`DriveTransport` protocol + `GoogleDriveTransport` using Drive API v3)
- Create: `backend/rwa_audit/sync/engine.py` (`create_atomic_db_snapshot`, `sync_workspace_to_drive`, `restore_db_from_drive`)
- Test: `backend/tests/test_gdrive_sync_engine.py`

**Interfaces:**
- Consumes: `db.py` (`sync_manifest`, `sync_log`), `url_parser.py`
- Produces:
  - `create_atomic_db_snapshot(conn: sqlite3.Connection, dest_path: Path) -> Path`
  - `sync_workspace_to_drive(conn, society_id, folder_id, transport, include_source_files=True) -> SyncResult`
  - `restore_db_from_drive(folder_id, transport, dest_db_path: Path) -> dict`

- [ ] **Step 1:** Write failing tests in `backend/tests/test_gdrive_sync_engine.py` with an in-memory `FakeDriveTransport`:
  - Verify `create_atomic_db_snapshot` passes `PRAGMA integrity_check == 'ok'`.
  - Verify first sync uploads `rwa_audit_backup.db` + `audit_output/` + `statements/` + `All Bills/` creating Drive subfolders cleanly.
  - Verify second sync with unchanged files uploads **0** source files (only updates DB if changed).
  - Verify modifying 1 file updates only that Drive file ID in place.
  - Verify `restore_db_from_drive` downloads and verifies `rwa_audit_backup.db`.
- [ ] **Step 2:** Run `pytest backend/tests/test_gdrive_sync_engine.py -v` (RED).
- [ ] **Step 3:** Implement `drive_client.py` and `engine.py`.
- [ ] **Step 4:** Run `pytest backend/tests/test_gdrive_sync_engine.py -v` (GREEN) and commit.

---

### Task 3: FastAPI `/gdrive/*` Endpoints

**Files:**
- Modify: `backend/rwa_audit/api/app.py`
- Test: `backend/tests/test_gdrive_api.py`

**Interfaces:**
- Produces:
  - `GET /workspaces/{id}/gdrive/status` → `{configured, connected, email, folder_id, folder_url, last_sync}`
  - `POST /workspaces/{id}/gdrive/config` → `{folder_url, client_id?, client_secret?}` (parses URL, persists `societies.drive_folder_id` and OAuth client config)
  - `POST /workspaces/{id}/gdrive/connect` → runs local loopback OAuth2 browser sign-in, saves refresh token
  - `POST /workspaces/{id}/gdrive/disconnect` → revokes/deletes local token
  - `POST /workspaces/{id}/gdrive/sync` → `{include_source_files: bool}` → runs `sync_workspace_to_drive`, logs to `sync_log`
  - `POST /workspaces/{id}/gdrive/restore` → downloads & validates `rwa_audit_backup.db` from Drive

- [ ] **Step 1:** Write failing API tests in `backend/tests/test_gdrive_api.py` (testing config URL parsing, secret redaction in `/status`, sync with injected `FakeDriveTransport`, and 400 on invalid URL).
- [ ] **Step 2:** Run `pytest backend/tests/test_gdrive_api.py -v` (RED).
- [ ] **Step 3:** Add endpoints to `app.py` (all guarded by `with db_lock:`).
- [ ] **Step 4:** Run `pytest backend/tests -v` (GREEN) and commit.

---

### Task 4: Frontend Drive Backup UI, Playwright E2E, User Manual & `.dmg` Rebuild

**Files:**
- Modify: `frontend/src/api/client.ts` (typed `/gdrive/*` methods)
- Create: `frontend/src/pages/DriveBackup.tsx` (Folder URL input, 1-time Client ID/Secret collapsible setup, Connect Society Gmail button, Scope toggle, 1-Click **Sync Backup Now**, Sync History table, Restore button)
- Modify: `frontend/src/App.tsx` (add `4. Drive Backup` step in top nav)
- Modify: `frontend/e2e/audit-journey.spec.ts` (add E2E test verifying Drive Backup screen, Folder URL validation & save)
- Modify: `docs/RWA_Statutory_Audit_User_Manual.html` & re-render `docs/RWA_Statutory_Audit_User_Manual.pdf` (add Section on setting up Society Google Drive Backup)

- [ ] **Step 1:** Implement `client.ts` methods, `DriveBackup.tsx`, and wire into `App.tsx`.
- [ ] **Step 2:** Run `npm --prefix frontend test -- --run && npm --prefix frontend run build && npm --prefix frontend run test:e2e`.
- [ ] **Step 3:** Update User Manual PDF, rebuild PyInstaller sidecar (`build_sidecar.py`), rebuild macOS `.dmg` (`npm --prefix desktop run dist:mac`), verify all suites pass, and commit.
