# Google Drive Restore Confirmation Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Replace the inline Google Drive restore prompt with a focused, accessible confirmation dialog that identifies the restore target and consequences.

**Architecture:** Keep the existing status and restore API unchanged. Add society/FY fields to the status payload, pass society identity into `DriveBackup`, and add a local modal state with a ref-driven keyboard/focus lifecycle. Add a focused component test and a Playwright journey assertion.

**Tech Stack:** React 18, TypeScript, Tailwind, Vitest, Testing Library, Playwright, FastAPI.

**Spec:** `docs/superpowers/specs/2026-12-24-gdrive-restore-confirmation-design.md`

## Global Constraints

- Preserve the existing atomic restore, integrity check, and pre-restore database backup behavior.
- No API schema field may be removed or renamed.
- Modal copy must be factual and must not imply a backup exists unless successful sync history proves it.
- Use existing error/status alert patterns and existing busy state.
- Keyboard: Escape closes, Cancel closes, backdrop closes, focus returns to the Restore button.

## Review Focus

- No successful sync history: timestamp is `No successful backup timestamp available`, never blank or fabricated.
- Keyboard-only restore: opening, canceling, confirming, and focus return work without mouse input.
- Busy restore: confirm button is disabled and labelled "Restoring..." during the request.
- Failed restore: dialog closes only after success or remains consistent with existing error handling; existing error alert remains visible.
- Mobile viewport: dialog fits the viewport and has no horizontal overflow.

---

### Task 1: Expose restore identity in status

**Files:**
- Modify: `backend/rwa_audit/api/app.py`
- Modify: `frontend/src/api/client.ts`
- Test: `backend/tests/test_gdrive_api.py`
- Test: `frontend/tests/api_client.test.ts`

**Interfaces:**
- `GET /workspaces/{society_id}/gdrive/status` produces `society_name: string`, `financial_year: string`.
- `AuditApiClient.getGDriveStatus` and `saveGDriveConfig` response types include `society_name: string`, `financial_year: string`.

- [ ] **Step 1: Write failing status assertions**

In `backend/tests/test_gdrive_api.py`, extend the status assertions to require `society_name == "Greenwood RWA"` and `financial_year == "FY 2026-27"` after workspace creation.

- [ ] **Step 2: Run the backend test and verify it fails**

Run: `backend/.venv/bin/pytest backend/tests/test_gdrive_api.py::test_gdrive_api_config_status_sync_and_restore -v`

Expected: FAIL because the status payload does not yet include society name/FY.

- [ ] **Step 3: Add status fields**

In `backend/rwa_audit/api/app.py`, add `society_name: soc["name"]` and `financial_year: soc["financial_year"]` to `_gdrive_status_payload`.

- [ ] **Step 4: Update frontend response types**

In `frontend/src/api/client.ts`, add `society_name: string` and `financial_year: string` to both GDrive status response types.

- [ ] **Step 5: Add frontend type-level/status coverage**

In `frontend/tests/api_client.test.ts`, add a request test for `getGDriveStatus(17)` that asserts the endpoint and that the method's mocked JSON shape can include `society_name` and `financial_year`.

- [ ] **Step 6: Run focused backend and frontend tests**

Run:
- `backend/.venv/bin/pytest backend/tests/test_gdrive_api.py::test_gdrive_api_config_status_sync_and_restore -v`
- `npm --prefix frontend test -- --run tests/api_client.test.ts`

Expected: both pass.

### Task 2: Add modal behavior test

**Files:**
- Create: `frontend/tests/drive_backup.test.tsx`
- Modify: `frontend/src/pages/DriveBackup.tsx`

**Interfaces:**
- `DriveBackupProps` accepts `societyName?: string` optionally; `societyName` is displayed from prop with status society name as fallback.
- Modal state is controlled by `confirmRestore`.

- [ ] **Step 1: Write the failing Vitest test**

Create `frontend/tests/drive_backup.test.tsx` using `render`, `fireEvent`, `screen`, and a mocked `AuditApiClient`.

Test:
1. Mock status with `society_name: "Greenwood RWA"`, `financial_year: "FY 2026-27"`, `drive_folder_id`, `connected: true`, and latest successful history row `synced_at: "2026-12-24 10:30:00"`.
2. Render `<DriveBackup api={api} societyId={17} />`.
3. Click "Restore Latest DB from Drive".
4. Assert `role="dialog"` is visible and contains society, FY, folder ID, timestamp, replacement warning, and local backup retention.
5. Click "Cancel" and assert the dialog disappears and focus returns to the restore button.
6. Open again and press Escape; assert the dialog disappears.

- [ ] **Step 2: Run the test and verify it fails**

Run: `npm --prefix frontend test -- --run tests/drive_backup.test.tsx`

Expected: FAIL because the inline confirmation or modal contract is absent.

- [ ] **Step 3: Implement the modal shell**

In `frontend/src/pages/DriveBackup.tsx`, replace the inline confirmation branch with a fixed overlay dialog:
- `aria-label="Confirm database restore"`
- close on Escape and backdrop click
- `autoFocus` Cancel or dialog title focus
- restore-button ref for focus return
- visible copy for backup identity and consequences
- Cancel and "Restore Latest DB" buttons

- [ ] **Step 4: Run the modal test**

Run: `npm --prefix frontend test -- --run tests/drive_backup.test.tsx`

Expected: PASS.

### Task 3: Wire state, copy, and API behavior

**Files:**
- Modify: `frontend/src/pages/DriveBackup.tsx`
- Modify: `frontend/src/App.tsx`

**Interfaces:**
- App passes `societyName` to `DriveBackup`.
- Status refresh updates modal identity fields.
- A successful restore closes the dialog and existing success alert remains.
- A failed restore keeps existing error alert behavior and leaves modal state consistent with the existing busy lifecycle.

- [ ] **Step 1: Add identity and timestamp helpers**

In `DriveBackup.tsx`, derive:
- society name from `status?.society_name || societyName || "This society"`
- FY from `status?.financial_year || "Financial year unavailable"`
- latest successful row with `h.status === "SUCCESS"` from `sync_history`
- timestamp fallback `No successful backup timestamp available`

- [ ] **Step 2: Replace inline confirmation markup**

Keep the Restore button as the trigger. Render the dialog when `confirmRestore` is true. Confirm calls `handleRestore`; cancel calls `closeRestoreConfirm`.

- [ ] **Step 3: Implement focus lifecycle**

Store the trigger ref and cancel ref. On open, focus Cancel after the modal mounts. On close/cancel/Escape/backdrop, close and queue focus restoration to the trigger.

- [ ] **Step 4: Pass society name from App**

Update `frontend/src/App.tsx` to pass `societyName={societyName}` to `DriveBackup`.

- [ ] **Step 5: Run frontend unit and build validation**

Run:
- `npm --prefix frontend test -- --run tests/drive_backup.test.tsx`
- `npm --prefix frontend run build`

Expected: modal test passes and TypeScript/Vite build passes.

### Task 4: Add browser journey coverage

**Files:**
- Modify: `frontend/e2e/mock-rwa-full-ui.spec.ts`

**Interfaces:**
- Browser journey verifies dialog opening and cancellation.
- Browser journey verifies Escape and backdrop behavior if the test infrastructure exposes one.

- [ ] **Step 1: Add failing Playwright assertions**

At the end of the Drive Backup step, mock a connected status through the existing mock routing if available, or assert the dialog contract after enabling the mock restore state.

Assertions:
- "Restore Latest DB from Drive" opens `role=dialog`
- dialog contains "Replace this local database?"
- Cancel closes it
- Escape closes it after reopening

- [ ] **Step 2: Run focused Playwright test**

Run: `npm --prefix frontend run build && npm --prefix frontend run test:e2e -- e2e/mock-rwa-full-ui.spec.ts`

Expected: PASS.

- [ ] **Step 3: Run desktop-sized and 390px visual checks**

Use the existing Playwright viewport configuration or add no more than two screenshots at 1360×860 and 390×844.

Expected: dialog fits viewport, backdrop visible, no horizontal overflow.

### Task 5: Final verification

**Files:** No new files.

- [ ] **Step 1: Run targeted tests**

Run:
- `backend/.venv/bin/pytest backend/tests/test_gdrive_api.py::test_gdrive_api_config_status_sync_and_restore -v`
- `npm --prefix frontend test -- --run tests/drive_backup.test.tsx tests/api_client.test.ts`
- `npm --prefix frontend run build`

- [ ] **Step 2: Run browser journey**

Run: `npm --prefix frontend run test:e2e -- e2e/mock-rwa-full-ui.spec.ts`

- [ ] **Step 3: Review diff**

Verify only status identity fields and restore modal UI changed. Confirm no restore API behavior changed.
