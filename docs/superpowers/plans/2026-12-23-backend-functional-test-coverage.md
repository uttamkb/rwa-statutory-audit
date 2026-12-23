# Backend Functional Test Coverage Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Raise backend line coverage from 84% to at least 93% by testing the behaviours that are untested today (Drive sync, OAuth, override/unlink, API error paths, startup), and lock the gain with a coverage floor.

**Architecture:** Test-only plan. Fakes replace Google services (no network); real SQLite and the real FastAPI app are used everywhere else. A coverage floor in `pyproject.toml` stops regression. Production code changes only if a test exposes a real bug (ledger it).

**Tech Stack:** pytest, pytest-cov, FastAPI `TestClient`, `monkeypatch`.

**Spec:** Coverage measured 2026-12-23 (84% total, 3,845 statements, 624 missed). Lowest modules: `api/entry.py` 0%, `sync/drive_client.py` 25%, `sync/auth.py` 55%, `engine/stitcher.py` 60%, `parsers/registry.py` 66%, `api/app.py` 84%. Not in scope: frontend component tests (separate plan), OCR (76%, depends on optional onnxruntime), Electron/Playwright.

## Global Constraints

- Python `>=3.11,<3.14`; run from `backend/`: `pytest tests -q`.
- No network or real Google calls in any test; no real browser.
- Money is integer paise.
- Tests use `tmp_path`; never touch real app data.
- Measure with: `pytest tests -q --cov=rwa_audit --cov-report=term-missing` (needs `pytest-cov`, added in Task 1).

## Review Focus

- Drive folder link points at a file, or at a trashed folder: user gets a clear `ValueError`, not a Google stack trace (Task 2).
- Expired token whose refresh is revoked: API answers 401 "expired or revoked … sign in again", not 500 (Task 3).
- OAuth sign-in succeeds but the "who am I" call fails: login still succeeds, email blank (Task 3).
- Corrupted client-config or account JSON on disk: status reports "not configured", does not crash (Task 3).
- Same tracker/bank file imported twice: no duplicate rows; an auditor override survives re-import and re-reconcile (Task 6).

---

### Task 1: Coverage tooling and baseline floor

**Files:**
- Modify: `backend/pyproject.toml` (`dev` extra gains `pytest-cov>=5.0`; add `[tool.coverage.run] source = ["rwa_audit"]`, no omissions)
- Modify: `backend/pyproject.toml` `[tool.pytest.ini_options]`: `addopts = "--cov=rwa_audit --cov-report=term-missing:skip-covered --cov-fail-under=84"`
- Create: `backend/tests/helpers.py`
- Modify: `backend/tests/test_reconciler_and_controls.py` (import helpers instead of defining them)

**Interfaces:**
- Produces (`tests/helpers.py`, moved verbatim from `test_reconciler_and_controls.py`): `seed_society(db, tmp_path) -> (soc_id, corp_id, oper_id)`, `add_bank_txn(db, acct_id, txn_date, txn_id, narration, debit_p=0, credit_p=0, bal_p=10000000) -> int`, `add_expense(db, soc_id, txn_date, amount_p, vendor, desc, cat="Utilities", method="NEFT", approved="", is_nt=0) -> int`. Public names (no leading underscore).

- [ ] **Step 1:** Run `pytest tests -q` before any change. Expected: 80 passed (baseline).
- [ ] **Step 2:** Move the three helpers into `tests/helpers.py` under the public names above; update `test_reconciler_and_controls.py` to `from helpers import seed_society, add_bank_txn, add_expense` and rename call sites. (pytest's `pythonpath = ["."]` plus rootdir `tests/` insertion makes `import helpers` work; if it does not, use `from tests.helpers import` with an empty `tests/__init__.py`.)
- [ ] **Step 3:** Edit `pyproject.toml` as listed. Install: `uv pip install --python .venv/bin/python pytest-cov` (or `pip install -e ".[dev]"`).
- [ ] **Step 4:** Run `pytest tests -q`. Expected: 80 passed, coverage table printed, `Required test coverage of 84% reached`.
- [ ] **Step 5: Commit** `test: add coverage tooling, floor and shared test helpers`

### Task 2: Google Drive transport (fake service)

**Files:**
- Create: `backend/tests/test_drive_transport.py`

**Interfaces:**
- Consumes: `GoogleDriveTransport(credentials)` in `rwa_audit/sync/drive_client.py` — builds its service via `googleapiclient.discovery.build("drive","v3",credentials=...,cache_discovery=False)`.
- Produces: fixture `drive(monkeypatch)` returning `(transport, fake)`, where `fake` is a recording stand-in for the Drive `files()` resource with scripted `execute()` results (queue per call: `get`, `list`, `create`, `update`, `get_media`). Monkeypatch `googleapiclient.discovery.build` to return it; monkeypatch `googleapiclient.http.MediaFileUpload` and `MediaIoBaseDownload` with minimal fakes.

- [ ] **Step 1: Write tests** (all fail only because the fixture is new; production code exists, so they should pass on first run — a test that passes immediately must be checked by temporarily breaking one assertion):
  - `test_verify_folder_access_ok` → returns `{"id": "F1", "name": "Society"}`.
  - `test_verify_folder_access_rejects_trashed` → `ValueError`, message contains `"Trash"`.
  - `test_verify_folder_access_rejects_file_link` → `ValueError`, message contains `"file, not a folder"`.
  - `test_ensure_subfolder_returns_existing_without_creating` → returns existing id, `create` never called.
  - `test_ensure_subfolder_creates_when_missing` → returns created id; create body has `mimeType == FOLDER_MIME` and `parents == [parent]`.
  - `test_find_file_escapes_quotes_and_returns_none` → name `O'Brien.pdf`: recorded query contains `O\'Brien.pdf`; empty list → `None`.
  - `test_upload_creates_when_absent_and_updates_when_present` → absent: `create` called, returns new id; present (via `find_file`): `update` called with that id; with `existing_file_id` given, `find_file` is not called.
  - `test_upload_guesses_mime_from_extension` → `.pdf` path with default mime → `MediaFileUpload` receives `application/pdf`.
  - `test_download_file_writes_chunks_and_creates_parent_dirs` → dest in a not-yet-existing subdir exists after the call; loop runs until `done`.
- [ ] **Step 2:** `pytest tests/test_drive_transport.py -q`. Expected: all pass. For each of the first three tests, flip one asserted value, confirm FAIL, revert.
- [ ] **Step 3:** Run `pytest tests -q`. Expected: pass; `sync/drive_client.py` ≥ 95%.
- [ ] **Step 4: Commit** `test: cover Google Drive transport with a fake service`

### Task 3: OAuth manager and Drive session errors

**Files:**
- Create: `backend/tests/test_gdrive_oauth_flow.py` (existing `test_gdrive_auth_and_url.py` stays)
- Modify: `backend/tests/test_gdrive_api.py` (one API test)

**Interfaces:**
- Consumes: `GDriveAuthManager(data_dir)` with `save_client_config`, `get_credentials() -> Credentials | None`, `start_oauth_flow(open_browser=True) -> dict`, `disconnect()`, `status() -> dict`; `_write_secure_json(path, data)`.

- [ ] **Step 1: Write tests:**
  - `test_get_credentials_none_without_token_file`.
  - `test_get_credentials_refreshes_expired_token_and_rewrites_file` — monkeypatch `google.oauth2.credentials.Credentials.from_authorized_user_file` to return a fake (`expired=True`, `refresh_token="r"`, `valid` flips True after `refresh()`, `to_json()` returns a JSON string); token file ends with mode `0o600` and new content.
  - `test_get_credentials_returns_none_when_invalid` — fake with `expired=False, valid=False`.
  - `test_start_oauth_flow_requires_client_config` → `ValueError` containing `"not configured"`.
  - `test_start_oauth_flow_saves_token_and_account` — monkeypatch `InstalledAppFlow.from_client_config` to a fake whose `run_local_server(...)` returns fake creds, and `googleapiclient.discovery.build` to a fake `about().get().execute()` returning `{"user": {"emailAddress": "a@b.c", "displayName": "A"}}`; result of `status()` has `connected` true; token file mode `0o600`.
  - `test_start_oauth_flow_survives_about_failure` — fake `execute()` raises; flow still succeeds, account email `""`. (Review Focus)
  - `test_status_ignores_corrupted_json` — write `"{not json"` to client-config and account files: `status()["client_configured"] is False`, no exception. (Review Focus)
  - `test_disconnect_removes_token_and_account_but_keeps_client_config`.
  - `test_write_secure_json_survives_chmod_failure` — monkeypatch `os.chmod` to raise `OSError`; file still written (covers lines 29-35).
- [ ] **Step 2:** In `test_gdrive_api.py` add `test_drive_session_revoked_returns_401`: app built without `drive_transport_factory`, `GDriveAuthManager.get_credentials` monkeypatched to raise `RuntimeError("invalid_grant")`, then call a Drive endpoint that builds a transport (use the one already used by an existing test there). Expect status 401 and `"expired or revoked"` in `detail`. (Review Focus)
- [ ] **Step 3:** Run both files. Expected: pass; `sync/auth.py` ≥ 95%. Sanity-check RED by flipping one assertion in two tests.
- [ ] **Step 4: Commit** `test: cover Google OAuth manager and revoked-session handling`

### Task 4: Override, unlink and stitching engine

**Files:**
- Create: `backend/tests/test_overrides_and_stitching.py`

**Interfaces:**
- Consumes: `apply_override(conn, society_id, month_key, target_type, target_id, resolution_type, note, linked_id=None, resolved_by="Auditor") -> int`, `delete_override(conn, society_id, override_id) -> str`, `unlink_voucher(conn, society_id, expense_entry_id) -> None`, `stitch_period(conn, society_id, months) -> dict`; helpers from Task 1.

- [ ] **Step 1: Write tests** (seed with `seed_society`, `add_bank_txn`, `add_expense`, then `reconcile_month`):
  - `test_apply_override_rejects_unknown_target_type` → `ValueError("Unsupported target_type")`; `test_apply_override_rejects_missing_target` → `ValueError("not found")`.
  - `test_delete_bank_override_restores_unmatched`: apply `MATCH_REGISTER` override on an unrecorded debit, then `delete_override` returns the month key, the bank txn `classification == 'UNMATCHED'` and no `MANUAL_OVERRIDE` match row remains.
  - `test_delete_voucher_override_detaches_voucher` (EXPENSE_VOUCHER path).
  - `test_delete_override_unknown_id_raises`.
  - `test_unlink_voucher_clears_voucher_and_override`; `test_unlink_voucher_unknown_expense_raises`.
  - `test_stitch_period_empty_months_returns_zero_summary` → `{"months": [], "cross_month_matches": 0, "unrecorded_bank_debits_count": 0}`.
  - `test_stitch_period_is_idempotent`: run twice on a debit on 30 Apr with the expense on 3 May; `cross_month_matches` equal both times and match-row count unchanged.
- [ ] **Step 2:** `pytest tests/test_overrides_and_stitching.py -q`. Expected: pass; flip one assertion to confirm RED, revert.
- [ ] **Step 3:** Run `pytest tests -q`. Expected: pass; `engine/stitcher.py` ≥ 92%.
- [ ] **Step 4: Commit** `test: cover override deletion, voucher unlink and re-stitching`

### Task 5: Bank statement registry and format detection

**Files:**
- Create: `backend/tests/test_bank_registry_errors.py`

**Interfaces:**
- Consumes: `import_any_bank_statement(conn, society_id, file_path, fund_type_override=None)`, `is_bank_statement_spreadsheet(file_path, saved_signatures=None) -> bool`, `get_pdf_bank_parsers() -> list[BankParser]`, `can_parse_bank_pdf(pdf_path) -> bool`.

- [ ] **Step 1: Write tests:** unsupported PDF (a text-only PDF written with a minimal PDF header, or monkeypatch `get_pdf_bank_parsers` to `[]`) → `ValueError` containing `"Unsupported bank PDF format"` and `"CSV"`; `.txt` file → `ValueError` containing `"Unsupported bank statement file type"`; `is_bank_statement_spreadsheet` is `False` for `.txt`, `False` for an unreadable/corrupt `.xlsx` (bytes `b"junk"`), `True` when the first row's `content_hash` of lowercased cells is in `saved_signatures`; `can_parse_bank_pdf` is `False` for a non-bank PDF; `get_pdf_bank_parsers()` returns ICICI, HDFC and SBI parsers (assert the three class names are present).
- [ ] **Step 2:** Run the file. Expected: pass (flip one assertion to confirm RED).
- [ ] **Step 3:** Run `pytest tests -q`. Expected: pass; `parsers/registry.py` ≥ 85%.
- [ ] **Step 4: Commit** `test: cover bank format detection and unsupported-file errors`

### Task 6: API error paths and import/override durability

**Files:**
- Create: `backend/tests/test_api_error_paths.py`

**Interfaces:**
- Consumes: `create_app(data_dir=...)`, `TestClient`; routes `POST /workspaces/{id}/overrides`, `DELETE /workspaces/{id}/overrides/{override_id}`, `POST /workspaces/{id}/vouchers/unlink`, `PATCH /workspaces/{id}/vouchers/{voucher_id}`, `GET /workspaces/{id}/vouchers/{voucher_id}/file`, `POST /workspaces/{id}/import`, `POST /workspaces/{id}/months/{mk}/reconcile`. Reuse `_findings_workspace` from `test_api.py` by moving it to `tests/helpers.py` as `findings_workspace(tmp_path, rows) -> (client, soc_id)`.

- [ ] **Step 1: Write tests** (each asserts status code and `detail` text):
  - override with unknown `target_id` → 404 `"Override target not found"`; with `month_key` outside FY (`2026-03`) → 400; with unknown `linked_id` → 404 `"Override link not found"`.
  - `DELETE` unknown override id → 404; `POST /vouchers/unlink` unknown expense → 404; `PATCH` unknown voucher → 404; `GET .../file` unknown voucher → 404.
  - `test_reimport_same_tracker_is_idempotent`: import the same tracker file twice; `GET /expenses` length unchanged. (Review Focus)
  - `test_override_survives_reimport_and_reconcile`: create an unrecorded bank debit (bank CSV import), save a `VERIFIED_EXCEPTION` override, import the same CSV again, reconcile the month; the debit is still resolved, exactly one override row exists (query `GET /months/{mk}`: `unrecorded_debits` empty, matched row has `override_id`). (Review Focus)
- [ ] **Step 2:** Run the file. Expected: error-path tests pass; if either Review Focus test fails, treat as a real bug: use superpowers:systematic-debugging, fix in production code with a ledgered ruling.
- [ ] **Step 3:** Run `pytest tests -q`. Expected: pass; `api/app.py` ≥ 90%.
- [ ] **Step 4: Commit** `test: cover API error paths, import idempotency and override durability`

### Task 7: Desktop sidecar entrypoint

**Files:**
- Create: `backend/tests/test_entry.py`

**Interfaces:**
- Consumes: `_find_free_port(preferred: int = 0) -> int`, `main() -> None` in `rwa_audit/api/entry.py` (prints `READY:{port}` then calls `uvicorn.run(app, host="127.0.0.1", port=port, log_level="warning")`).

- [ ] **Step 1: Write tests:** `test_find_free_port_returns_preferred_when_given` (`_find_free_port(8123) == 8123`); `test_find_free_port_zero_returns_bindable_port` (result > 0 and a socket can bind it); `test_main_announces_port_and_runs_server_on_localhost` — monkeypatch `sys.argv = ["x", "--port", "8123", "--data-dir", str(tmp_path)]`, `entry.uvicorn.run` to a recorder, and assert captured stdout starts with `READY:8123` and the recorder got `host="127.0.0.1"`, `port=8123`; `test_main_passes_static_dir_to_create_app` (monkeypatch `entry.create_app` to a recorder; `--static-dir` becomes a `Path`).
- [ ] **Step 2:** Run the file. Expected: pass.
- [ ] **Step 3:** Run `pytest tests -q`. Expected: `api/entry.py` ≥ 90% (the `__main__` guard line may stay uncovered).
- [ ] **Step 4: Commit** `test: cover desktop sidecar entrypoint`

### Task 8: Ratchet the coverage floor

**Files:**
- Modify: `backend/pyproject.toml` (`--cov-fail-under`)

- [ ] **Step 1:** Run `pytest tests -q`; read the TOTAL line. Expected: ≥ 93%.
- [ ] **Step 2:** Set `--cov-fail-under` to the measured total rounded down to a whole number minus 1.
- [ ] **Step 3:** Run `pytest tests -q`. Expected: pass with the new floor; temporarily set the floor to 99 and confirm the run fails, then restore.
- [ ] **Step 4: Commit** `test: raise coverage floor to measured level`

---

## Self-Review

- **Coverage of the gaps:** Drive transport (T2), OAuth (T3), override/unlink/stitch (T4), registry (T5), `app.py` error paths (T6), entry (T7), floor (T1, T8). Not planned: OCR (optional dependency), frontend components, e2e.
- **Why 93% and not 100%:** the remaining lines are OCR model paths, `if __name__ == "__main__"` and defensive `except OSError` branches. Chasing them adds brittle tests with no functional value.
- **Types:** helper names introduced in Task 1 (`seed_society`, `add_bank_txn`, `add_expense`, `findings_workspace`) are the only names later tasks import.
- **Risk:** Tasks 2–3 patch third-party modules (`googleapiclient`, `google_auth_oauthlib`); if an import path differs from the code under test, patch where `drive_client.py` / `auth.py` import it (they import inside methods).
