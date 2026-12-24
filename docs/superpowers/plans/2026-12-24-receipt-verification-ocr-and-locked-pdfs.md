# Receipt Verification, OCR and Locked PDFs Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking. The user previously requested SDD; retain that method unless they change it.

**Goal:** Keep useful automatic receipt mappings, but require a person to verify each one; improve unreliable OCR and locked-PDF handling; then repeat the April 2026 browser journey on an isolated copy.

**Architecture:** Keep bank reconciliation independent of receipt review. Persist a confirmation for the specific expense/receipt pair using stable content keys, and derive all unconfirmed automatic mappings as suggestions. Improve OCR without allowing an OCR value to imply human verification; process passwords only in memory for the current session, while preserving legacy data until the user explicitly chooses what to do with it.

**Tech Stack:** FastAPI, SQLite, pdfplumber, optional RapidOCR/ONNX, React 18, TypeScript, PDF.js, pytest, Vitest, Playwright, Electron.

**Spec:** Conversation decisions captured below; there is no separate approved design document. The user approved the session-only password and legacy-backup policy.

## Execution status

- Tasks 1–4: implemented and tested.
- Task 5: implemented and verified after approval of the session-only password and legacy-backup policy, including synthetic protected-PDF browser coverage.
- Task 6: the private April replay, real protected-PDF unlock and preview, and synthetic browser journeys passed. One handwritten receipt still has an incorrect OCR estimate requiring review. The replay was a private one-off rather than a reusable opt-in test.
- Final implementation review was performed; merge, push and build trigger remain pending.

## Scope and decisions

- An automatic mapping remains attached and useful but is **Suggested · Needs review**, not verified. If there is no reasonable candidate, leave the expense unlinked.
- A user inspects the receipt and either confirms that exact expense/receipt link or explicitly selects the correct receipt. Either action verifies that link. Editing an OCR amount alone does not verify a link.
- Persist confirmations across refresh, re-import, restart and reconciliation. Changing or unlinking an expense's receipt invalidates the old confirmation without affecting sibling expenses sharing the bill.
- Conservatively treat existing links as needing review unless a new explicit confirmation exists. Keep all existing links, overrides and source files; do not silently relink or delete them.
- Verification, allocation and bank reconciliation are separate concepts. A fully allocated or bank-matched bill is not automatically verified.
- Exports remain available; show suggested/unlinked items as needing review rather than describing them as verified.
- OCR output is an estimate, never a human confirmation. Handle the observed payment screenshot, quantity-versus-total and handwritten/rotated cases; when evidence conflicts or is insufficient, expose uncertainty instead of asserting a total.
- Users can enter a PDF password locally for processing and in-app preview. Recommended default: keep newly entered passwords only in memory until the app/browser session ends; no new plaintext database or log entries. Preserve legacy stored passwords until the user explicitly authorizes removing them, and explain that old backups can still contain them.
- Keep original statements, trackers and receipts unchanged. April test data is private and is used only via a temporary local copy, never committed, uploaded, or sent to external services.

## Global Constraints

- Monetary values remain integer paise; use `to_paise()` and existing formatting helpers.
- Preserve `month_key` (`YYYY-MM`), fiscal-year boundaries, per-expense overrides, split payments, cross-month links, idempotent imports and SQLite `db_lock`/commit conventions.
- The backend is Python `>=3.11,<3.14`; the existing frontend uses React 18, TypeScript, Vite and PDF.js. Preserve optional offline OCR and local-first operation.
- Never infer human verification from an OCR source label, a manually corrected amount, an allocation total, or a bank match.
- Do not treat unknown or unreliable OCR as a reliable total. Do not promise that heuristics catch every incorrect read.
- Never store or print real PDF passwords, OCR text, receipts, bank details or personal data in tests, fixtures, logs, screenshots intended for sharing, or commits.
- No git commits, dependency installation or unrelated cleanup unless expressly authorized. Add a test-only dependency only if necessary to generate a valid synthetic encrypted PDF; never add a production crypto implementation.
- Existing user changes are uncommitted. Integrate with them and do not overwrite or reset them.

## Review Focus

1. A previously confirmed expense is changed to another receipt: the old confirmation cannot verify the new or reselected link (Tasks 1–2).
2. One receipt covers two payments in different months: confirming or unlinking one leaves the sibling and its review state untouched (Tasks 1–3).
3. OCR produces a plausible but wrong figure, or reads a payment without a total label: output stays an estimate and never becomes a verified link (Tasks 2–4).
4. An upgraded database has cached OCR, historical manual links and saved plaintext passwords: none are silently destroyed, trusted as newly verified, or re-uploaded as new secrets (Tasks 1, 4–5).
5. A password is wrong, a PDF is corrupt, or OCR is unavailable: report the specific failure without logging the password or blocking unrelated reconciliation (Tasks 4–5).

## File structure

| File | Responsibility |
| --- | --- |
| `backend/rwa_audit/db.py` | Idempotent durable receipt-review schema and legacy-safe migration. |
| `backend/rwa_audit/engine/reconciler.py`, `engine/stitcher.py` | Keep mappings and overrides stable; invalidate only the relevant confirmation when links change. |
| `backend/rwa_audit/api/app.py`, `sync/engine.py` | Review endpoints, OCR re-read, session-only PDF passwords and secret-free new Drive snapshots. |
| `backend/rwa_audit/engine/controls.py`, `exporters/excel_pack.py`, `exporters/report_md.py` | Count and label suggested, verified and unlinked receipts accurately. |
| `backend/rwa_audit/parsers/ocr.py`, `parsers/bills_scanner.py` | Safer amount extraction and explicit re-read without overwriting manual fields. |
| `frontend/src/api/client.ts`, `components/ExceptionTable.tsx`, `components/ReceiptViewer.tsx`, `lib/allocation.ts`, `pages/MonthlyAudit.tsx` | Typed review state, confirmation/change actions, distinct review and allocation labels. |
| `frontend/src/components/ReceiptInspector.tsx`, `pages/WorkspaceHome.tsx` | Accessible password entry, PDF.js preview and clear retry/error behavior. |
| `backend/tests/`, `frontend/tests/`, `frontend/e2e/` | Focused synthetic regressions and real-browser workflows. |
| `docs/USER_PLAYBOOK.md` | Explain review, OCR estimates, re-read, password lifetime and legacy-backup limitations. |

---

### Task 1: Persist per-expense receipt confirmation

**Files:** Modify `backend/rwa_audit/db.py`, `backend/rwa_audit/engine/reconciler.py`, `backend/rwa_audit/engine/stitcher.py`; test in `backend/tests/test_db_and_money.py` and `backend/tests/test_overrides_and_stitching.py`.

**Interfaces:** Add `receipt_reviews` with `society_id`, `expense_content_key`, `voucher_file_hash`, and `confirmed_at`; enforce one current confirmed receipt per `(society_id, expense_content_key)`. Reuse stable `expense_entries.content_key` and `vouchers.file_hash`, not transient reconciliation row IDs. The absence of a matching confirmation means `suggested`, not `verified`.

- [x] **Write failing tests:** create a legacy database containing an automatic link, an explicit override and a shared cross-month bill. Assert migration twice retains every existing row and creates no verification; explicitly confirm April, re-reconcile April/May and reopen the database: April remains verified, May remains suggested. Change or unlink April, then allow its original bill to be suggested again: the old confirmation no longer applies; May is unaffected. An explicit new selection verifies only the newly selected pair.
- [x] **Run red:** `backend/.venv/bin/pytest backend/tests/test_db_and_money.py backend/tests/test_overrides_and_stitching.py -q` — the new tests must fail because confirmation storage/invalidation does not exist.
- [x] **Implement:** create the table idempotently; keep suggestion generation and existing overrides. Upsert a confirmation only for the exact current link; atomically remove its record when the link changes or is unlinked. Never rewrite historical source data. Ensure reconciliation neither creates confirmations nor deletes them merely because transient matches are rebuilt.
- [x] **Run green:** repeat the command above; all tests pass, including the legacy-database migration and cross-month cases.

### Task 2: Expose and confirm review state

**Files:** Modify `backend/rwa_audit/api/app.py`, `frontend/src/api/client.ts`, `frontend/src/components/ExceptionTable.tsx`, `frontend/src/components/ReceiptViewer.tsx`, `frontend/src/pages/MonthlyAudit.tsx`, `frontend/src/lib/allocation.ts`; test in `backend/tests/test_api.py`, `frontend/tests/monthly_audit.test.tsx`, `frontend/tests/receipt_viewer.test.tsx`, `frontend/tests/allocation.test.ts`.

**Interfaces:** Add `POST /workspaces/{society_id}/receipt-reviews` with `{expense_entry_id: number, voucher_id: number}`; return `{status: \"verified\"}` only when the expense, current link and voucher belong to the society and fiscal year. A stale/non-current link returns 409; a missing or cross-society record returns 404. Expose `receipt_review_status: \"unlinked\" | \"suggested\" | \"verified\"` on each expense/payment row and each linked-expense allocation. Add `api.confirmReceiptReview(societyId, expenseEntryId, voucherId): Promise<void>`.

- [x] **Write failing backend tests:** an automatic link returns `suggested`; confirm it and assert `verified`; retry confirmation idempotently; a mismatched voucher returns 409 without changing the prior confirmation; cross-society IDs return 404. Selecting a different receipt through the existing explicit link action verifies the new pair and invalidates the old one.
- [x] **Write failing UI tests:** the suggestion shows **Suggested · Needs review** with **Confirm** and **Change receipt**; confirmation changes only that row to **Verified**; unlinked stays unlinked; editing OCR data alone leaves the link suggested. A shared bill with one verified and one suggested payment shows both states. Unknown total and arithmetic completion must not display **Verified** without confirmation.
- [x] **Run red:** `backend/.venv/bin/pytest backend/tests/test_api.py -q` and `npm --prefix frontend test -- --run tests/monthly_audit.test.tsx tests/receipt_viewer.test.tsx tests/allocation.test.ts` — new assertions fail on missing endpoint/status.
- [x] **Implement:** validate the link under `db_lock`, persist confirmation with Task 1's stable keys and return typed states in month/FY responses. Keep `is_linked` and allocation amounts for compatibility, but remove any `Vouched` implication from allocation-only labels. Keep bank match indicators separate.
- [x] **Run green:** repeat both commands; all tests pass and existing multi-payment, unlink and undo behavior remains intact.

### Task 3: Make controls and exports reflect verification

**Files:** Modify `backend/rwa_audit/engine/controls.py`, `backend/rwa_audit/exporters/excel_pack.py`, `backend/rwa_audit/exporters/report_md.py`; test in `backend/tests/test_reconciler_and_controls.py` and `backend/tests/test_stitcher_and_exporters.py`.

**Interfaces:** Controls and exports consume Task 2's per-expense review semantics. Count one receipt-review state per distinct eligible expense, not per duplicate bank-match row or shared voucher; preserve the existing workbook sheets and output endpoints.

- [x] **Write failing tests:** seed one verified, one suggested and one unlinked eligible expense, including two expenses sharing a bill across months. Assert suggested and unlinked both require review; only the verified expense is called verified. The Excel ledger and Markdown report show all three distinct states and do not label a suggestion `100% GREEN`. Unrelated bank totals and TDS/cash/card classifications stay unchanged.
- [x] **Run red:** `backend/.venv/bin/pytest backend/tests/test_reconciler_and_controls.py backend/tests/test_stitcher_and_exporters.py -q` — the suggestion is currently counted as linked/green.
- [x] **Implement:** update finding queries, workbook status labels and report counts using stable expense/voucher confirmation keys. Keep an export available with pending review clearly disclosed; do not equate allocation completion with audit verification.
- [x] **Run green:** repeat the command; test pending/verified counts before and after confirmation, and verify shared bills are not double-counted.

### Task 4: Safer OCR amounts and explicit re-read

**Files:** Modify `backend/rwa_audit/parsers/ocr.py`, `backend/rwa_audit/parsers/bills_scanner.py`, `backend/rwa_audit/api/app.py`, `frontend/src/components/ReceiptViewer.tsx`, `frontend/src/api/client.ts`; test in `backend/tests/test_ocr_and_year_folders.py`, `backend/tests/test_bills_scanner.py`, `backend/tests/test_api.py`, `frontend/tests/receipt_viewer.test.tsx`.

**Interfaces:** Preserve existing `parse_receipt_lines(lines, items=None) -> OcrResult`; add `POST /workspaces/{society_id}/vouchers/{voucher_id}/reread` returning the refreshed voucher and an explicit outcome (`updated`, `ambiguous`, `manual_preserved`, or `ocr_unavailable`). A manual voucher's amount/vendor/date are never replaced. Re-read is opt-in and does not change confirmation state.

- [x] **Write failing parser tests using synthetic text/boxes:** `Paid to Mobile\\n₹891.75` yields `89175` paise; `Total 55 loads` followed by an unambiguous payable `97,050` yields `9705000` paise, never `5500`; an ambiguous handwritten-like `Total` with competing amounts returns no asserted total rather than selecting the larger number. Include date/phone/quantity decoys and rotated box ordering.
- [x] **Write failing scanner/API/UI tests:** a cached automatic OCR result is re-read only when requested; an existing `MANUAL` correction is unchanged; unavailable OCR reports `ocr_unavailable` rather than success and leaves cached data and links unchanged; an uncertain result is visibly an estimate/needs review, with raw text and manual correction still usable. No OCR correction automatically confirms a link.
- [x] **Run red:** `backend/.venv/bin/pytest backend/tests/test_ocr_and_year_folders.py backend/tests/test_bills_scanner.py backend/tests/test_api.py -q` and `npm --prefix frontend test -- --run tests/receipt_viewer.test.tsx`.
- [x] **Implement:** improve amount selection using receipt context and existing positioned text; distinguish quantity/date/phone from payable values and recognize a single explicit payment amount. Abstain on conflicting evidence. Surface the outcome, retain cached/manual data safely, preserve optional OCR behavior and keep OCR values labelled as estimates even when parsed.
- [x] **Run green:** repeat both commands. Confirm the three synthetic regressions and existing OCR tests pass; do not claim a measured accuracy rate from these samples.

### Task 5: Session-only PDF unlock and in-app preview

**Files:** Modify `backend/rwa_audit/api/app.py`, `backend/rwa_audit/parsers/bills_scanner.py`, `backend/rwa_audit/sync/engine.py`, `frontend/src/pages/WorkspaceHome.tsx`, `frontend/src/pages/MonthlyAudit.tsx`, `frontend/src/components/ReceiptInspector.tsx`, `frontend/src/api/client.ts`; add a test-only PDF fixture helper/dependency only if required. Test in `backend/tests/test_bills_scanner.py`, `backend/tests/test_api.py`, `backend/tests/test_gdrive_sync_engine.py`, `frontend/tests/receipt_inspector.test.tsx`, `frontend/e2e/audit-journey.spec.ts`.

**Interfaces:** Continue accepting `ImportRequest.pdf_passwords` for the targeted PDFs; retain successfully entered passwords only in process memory keyed by society and file hash for this app session. For preview, PDF.js supplies the password through its `onPassword` callback from an accessible local password prompt; do not place secrets in URLs, logs, database, screenshots, or browser storage. Clearing a session/restarting removes new in-memory passwords.

- [x] **Write failing tests with a synthetic protected PDF and dummy test-only password:** no password and a wrong password produce a clear locked/retry state; the correct password permits scan and in-app preview; unrelated files still import; re-scan during the session does not duplicate card items; restart requires re-entry. Assert the new password is absent from SQLite and captured logs.
- [x] **Write failing legacy tests:** an existing `pdf_passwords` row survives upgrade untouched and is not silently uploaded, deleted, or reported migrated. A new Drive snapshot omits legacy password rows and contains no bytes of the synthetic password, without changing the live database; the snapshot can still be restored. The UI warns that old local databases/backups can contain plaintext and offers an explicit removal action. Removal is user-triggered, scoped to the current society, and does not claim secure erasure or alter existing backups.
- [x] **Run red:** `backend/.venv/bin/pytest backend/tests/test_bills_scanner.py backend/tests/test_api.py backend/tests/test_gdrive_sync_engine.py -q` and `npm --prefix frontend test -- --run tests/receipt_inspector.test.tsx tests/workspace_home.test.tsx`.
- [x] **Implement:** replace automatic persistence of new passwords with the session-only store; preserve and clearly flag legacy entries until the user opts to remove them. In a new temporary Drive snapshot, enable SQLite `secure_delete`, delete legacy password rows, compact the snapshot and check its integrity before upload; never upload its WAL/journal. Leave the live database and earlier backups untouched. Feed user-entered passwords to PDF.js without writing decrypted files. Show retry/cancel and retain the system-viewer fallback. Document the intentional change from remembered passwords to session-only behavior.
- [x] **Run green:** repeat both commands; add a Playwright test using the synthetic PDF to verify wrong-password retry and successful rendering. No real password is needed or requested in chat.

### Task 6: Browser regression, real-data replay and handover

**Files:** Modify `frontend/e2e/receipt-correction.spec.ts`, `frontend/e2e/audit-journey.spec.ts`, `docs/USER_PLAYBOOK.md`; optionally create `frontend/e2e/april-local-ocr.spec.ts` as an opt-in local test. Do not add actual society files, captured OCR text or real screenshots to the repository.

**Interfaces:** Normal CI uses generated/anonymized fixtures. The real-data replay used a private one-off script, a copy of the input directory and a separate app-data directory. It did not create files in the original folder; its results do not establish fixed financial truth or an OCR accuracy rate.

- [x] **Browser coverage:** synthetic journeys exercise suggested and confirmed receipts, manual correction, shared-link replacement, refresh/reload, and protected-PDF retry and preview. The OCR-unavailable UI is tested with a simulated API outcome; the real unavailable backend outcome and report labels are covered by backend tests.
- [x] **Run focused coverage:** `npm --prefix frontend run build` then `npm --prefix frontend run test:e2e -- e2e/receipt-correction.spec.ts e2e/audit-journey.spec.ts`. After Tasks 1–5, investigate any new failure rather than assuming it is expected.
- [x] **Run the isolated replay:** use a private one-off script instead of a reusable `SANVI_TEST_WORKSPACE` harness; copy inputs, keep generated data outside the source, and compare original file hashes before and after. Keep passwords out of logs and report only aggregate results.
- [x] **Run green:** rerun the synthetic Playwright command and the private local replay. OCR results remain estimates and require human review. Report any remaining limitations rather than declaring the audit complete.
- [x] **Update the playbook:** describe Suggested/Verified, manual correction versus confirmation, shared payments, re-read, the session password lifetime, legacy plaintext and backups, and the difference between bank tie-out and completed receipt review.
- [x] **Final verification:** backend tests with coverage, frontend tests, production build, focused Playwright journeys, and CodeGraph sync and strict status passed on the release candidate.

## Self-review and execution handoff

- The plan covers receipt review, durable decisions, OCR and cached data, password processing and preview, controls/exports, documentation, privacy, and browser validation. Each review-focus case has a named owning task.
- Tests use synthetic values and dummy passwords; the optional real-data replay remains local and does not establish a general OCR accuracy rate.
- The user requested SDD and subsequently authorized implementation, integration and release.
