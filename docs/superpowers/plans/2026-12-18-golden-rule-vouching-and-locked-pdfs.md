# Golden Rule Vouching & Locked CC PDF Reporting Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Implement deterministic offline receipt auto-matching for unlocked PDFs/named bills, explicit Golden Rule statuses (`100% GREEN` vs `Receipt to Verify Manually & Approve`) across UI and exported reports, non-blocking final-report flagging of locked Corporate Credit Card PDFs, and an on-demand `scripts/release-build.sh`.

**Architecture:** Extend `reconciler.py` with a deterministic 1-to-1 voucher auto-matcher that runs before manual `EXPENSE_VOUCHER` override re-application so manual links always win. Extend `controls.py`, `excel_pack.py`, and `report_md.py` to report locked PDFs and unlinked receipts explicitly. Streamline `WorkspaceHome.tsx` (collapsed optional password drawer + 1-line note) and `MonthlyAudit.tsx` (explicit `100% Green` vs `Verify Receipt Manually` badges).

**Tech Stack:** Python 3 (FastAPI, SQLite, openpyxl, pytest), React + TypeScript + Tailwind (Vite, Playwright E2E), POSIX shell (`scripts/release-build.sh`).

**Spec:** `docs/superpowers/specs/2026-12-18-golden-rule-vouching-and-locked-pdfs-design.md`

## Global Constraints
- Zero cloud/LLM/OCR calls; never guess-match generic `photo_<digits>.jpg`, `img_*.jpg`, `whatsapp*`, or `scanned*` files.
- Preserve manual `EXPENSE_VOUCHER` overrides across re-reconciliations; keep integer-paise math.
- **No desktop installer builds (`.dmg`, PyInstaller, `.exe`, CI release) during development** — run fast local tests only.

## Review Focus
- Generic phone-photo filenames (`photo_6136358598_y.jpg`) must NEVER be auto-linked to expenses.
- Locked PDFs (`ocr_confidence = 'PASSWORD_REQUIRED'`) must NEVER be auto-linked and must appear as `LOCKED PDF — VERIFY MANUALLY` in Voucher Index + flagged in `audit_findings` and `Statutory_Audit_Report_<FY>.md`.
- A manual `EXPENSE_VOUCHER` override must always take precedence over auto-matching when `reconcile_month` reruns.
- One voucher must never be auto-assigned to two different expenses in the same month.
- `WorkspaceHome` must show a calm 1-line note for locked `All Bills/` PDFs with password inputs hidden behind an optional toggle.

---

### Task 1: Deterministic Receipt Auto-Matcher (`reconciler.py`)
**Files:**
- Modify: `backend/rwa_audit/engine/reconciler.py`
- Test: `backend/tests/test_golden_rule_vouching.py`

- [ ] Write failing pytest tests covering: (1) invoice/receipt # auto-match, (2) exact PDF amount + vendor token auto-match, (3) descriptive vendor filename auto-match, (4) generic `photo_12345_y.jpg` NOT auto-matched, (5) `PASSWORD_REQUIRED` PDF NOT auto-matched, (6) manual `EXPENSE_VOUCHER` override winning over auto-match, and (7) 1-to-1 voucher exclusivity.
- [ ] Run pytest to verify RED.
- [ ] Add `_auto_match_vouchers(conn, society_id, month_key)` in `backend/rwa_audit/engine/reconciler.py` called right before manual `EXPENSE_VOUCHER` override re-application.
- [ ] Run pytest to verify GREEN.

### Task 2: Controls, Excel Audit Pack & Final Report Golden Rule Flags (`controls.py`, `excel_pack.py`, `report_md.py`)
**Files:**
- Modify: `backend/rwa_audit/engine/controls.py`
- Modify: `backend/rwa_audit/exporters/excel_pack.py`
- Modify: `backend/rwa_audit/exporters/report_md.py`
- Test: `backend/tests/test_golden_rule_vouching.py`

- [ ] Write failing pytest tests verifying:
  - `run_rwa_controls()` emits a `Manual Verification` (`Medium`) finding for `PASSWORD_REQUIRED` PDFs and a `Receipt Verification` (`Low`) finding for reconciled expenses missing a linked receipt.
  - `export_excel_audit_pack()` adds an `Audit Status` column in Tab 2 (`100% GREEN (Reconciled + Receipt Linked)` vs `GREEN (Reconciled — Receipt to Verify Manually & Approve)`) and marks `PASSWORD_REQUIRED` rows in Tab 7 (`Voucher Index`) as `LOCKED PDF — VERIFY MANUALLY`.
  - `export_markdown_report()` includes the Golden Rule Summary (`100% Green`, `Reconciled — Receipt to Verify Manually & Approve`, `Locked PDFs Flagged for Human Check`, `Unrecorded Bank Outflows`).
- [ ] Run pytest to verify RED.
- [ ] Implement updates in `controls.py`, `excel_pack.py`, and `report_md.py`.
- [ ] Run full `pytest backend/tests -q` to verify GREEN.

### Task 3: UI Polish (`WorkspaceHome.tsx`, `MonthlyAudit.tsx`) & On-Demand Release Script (`scripts/release-build.sh`)
**Files:**
- Modify: `frontend/src/pages/WorkspaceHome.tsx`
- Modify: `frontend/src/pages/MonthlyAudit.tsx`
- Modify: `frontend/e2e/audit-journey.spec.ts`
- Create: `scripts/release-build.sh`

- [ ] Update `frontend/e2e/audit-journey.spec.ts` locked-PDF test to assert: (1) WorkspaceHome shows calm 1-line note pointing to Final Report with password inputs collapsed behind an optional toggle until clicked, and (2) `MonthlyAudit` shows `100% Green` badge for linked receipts and `Verify Receipt Manually` for unlinked ones.
- [ ] Update `WorkspaceHome.tsx` and `MonthlyAudit.tsx`.
- [ ] Create `scripts/release-build.sh` (executable, builds macOS `.dmg` + pushes/triggers & downloads Windows `.exe` ONLY when explicitly invoked).
- [ ] Run `npm --prefix frontend run build`, `vitest`, `pytest`, and `npm --prefix frontend run test:e2e` to verify ALL green (no installer build).
