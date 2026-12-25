# Mid-Year FY Adoption & Unified Expense Register Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Make mid-year adoption (importing Apr–Dec Excel history and logging Jan–Mar daily expenses in-app) transparent, duplicate-proof, and free of `_AppExport.xlsx` round-trip hazards across all 5 screens.

**Architecture:** Harden backend import/export guardrails and additive FY provenance metadata first (Tasks 1–2), then update `AuditApiClient` types and `LogExpense.tsx` so full-FY autocomplete, duplicate detection, plain-language sync controls, `Excel`/`App` source badges, and FY date warnings work seamlessly (Tasks 3–5), then connect `WorkspaceHome`, `MonthlyAudit`, `ConsolidatedExport`, and `App` Quick Guide copy (Tasks 6–7), and verify the entire mid-year journey end-to-end in Playwright (Task 8).

**Tech Stack:** FastAPI + SQLite + openpyxl (`pytest --cov`), React 18 + TypeScript strict + Tailwind (`vitest`, `tsc && vite build`, Playwright), Electron `desktopBridge.openPath`.

**Spec:** [.specify/specs/mid-year-adoption/spec.md](file:///Users/uttamkumar_barik/Documents/Sanvi/.specify/specs/mid-year-adoption/spec.md) (addressing dual-agent Impeccable critique findings `F1`–`F10`).

## Global Constraints

- Exact integer paise (`*_paise`) everywhere; format via `format_inr` / `formatInrFromPaise`.
- Source workspace folders (`statements/`, `register/`, existing `All Bills/` files) remain strictly read-only; never write into the user's original Excel tracker.
- Zero SQLite schema migrations and zero breaking API changes (additive JSON fields only).
- 100% offline execution; no new runtime dependencies.
- Required verification: `backend/.venv312/bin/python -m pytest backend/tests -q --cov=rwa_audit --cov-config=backend/pyproject.toml` (`>= 87%`), `npm --prefix frontend test -- --run`, `npm --prefix frontend run build`, `npm --prefix frontend run test:e2e`.

## Review Focus

1. **Copying `Expense_tracker_FY_2026-27_AppExport.xlsx` into `register/` or workspace root:** `_detect_workspace_files` MUST skip it and emit a plain-English warning; `import_workspace` MUST NOT import it or overwrite `APP_LOGGED` rows (pinned in Task 1).
2. **Duplicate entry across Excel vs App boundary:** Logging a Dec 2026 expense that already exists as `IMPORTED_XLSX` MUST trigger the duplicate warning even before the user switches any filter pill (pinned in Tasks 4 & 8).
3. **Out-of-FY date entry (e.g., typing `2026-01-15` in a `FY 2026-27` workspace):** Default date MUST clamp inside `[fy_start_date, fy_end_date]`, and manually entering an out-of-FY date MUST show an inline amber warning before submit (pinned in Task 5).
4. **Long financial year label in Excel sheet title:** Sheet name derived from `financial_year` MUST never exceed Excel's 31-character tab-name limit (pinned in Task 2).
5. **Mid-year cutover with 0 app-logged rows and >0 imported rows:** `2. Log Expense` MUST show the imported rows immediately (`All (N)`), populate recurring vendor autocomplete from them, and display the dismissible mid-year cutover guide (pinned in Tasks 4, 5, & 8).

## File Structure

| File | Responsibility |
|---|---|
| `backend/rwa_audit/api/app.py` | Skip `*_AppExport.xlsx` in `_detect_workspace_files`; add `financial_year`, `fy_start_date`, `fy_end_date`, `imported_count`, `app_logged_count` to `GET /workspaces/{id}/expenses` |
| `backend/rwa_audit/parsers/expense_tracker.py` | Guard `UPDATE expense_entries` with `AND source = 'IMPORTED_XLSX'` so Excel re-imports never overwrite `APP_LOGGED` rows |
| `backend/rwa_audit/expenses/logger.py` | Derive Excel sheet title (`Expense Entry FY 2026-27`, ≤31 chars) from `society.financial_year` |
| `frontend/src/api/client.ts` | Expose `output_path`, `output_dir` on `TrackerSyncStatus` and additive FY/count fields on `listExpenses` |
| `frontend/src/pages/LogExpense.tsx` | Unified full-FY load for autocomplete & duplicate guard, `All` default + `Excel`/`App` pills & sort, plain-language compact sync strip + Open Folder, `Locked (Excel)` tooltip, Mid-Year Cutover banner, inline FY date clamp & warning |
| `frontend/src/pages/WorkspaceHome.tsx` | Secondary `Log Daily Expenses →` CTA after import; `onGoLogExpense` callback from `App.tsx` |
| `frontend/src/pages/MonthlyAudit.tsx` | Compact `"New month's bank PDF? Drop in statements/ & Refresh (app-logged expenses stay intact)"` guidance |
| `frontend/src/pages/ConsolidatedExport.tsx` | Combined FY provenance strip (`X Excel + Y App = Z total expenses`) above month checkboxes |
| `frontend/src/App.tsx` | Wire `onGoLogExpense` to `WorkspaceHome`; align Quick Guide copy (`Expense Register`, `All Bills/<Month YYYY>/`) |
| `frontend/e2e/mid-year-adoption.spec.ts` (new) | Real-backend Playwright E2E covering the complete Apr–Dec Excel + Jan 2027 App adoption journey |

---

## Phase 1 — Backend Guardrails & Dynamic FY Metadata (`F3`, `F6`, `F7`, `F8`)

### Task 1: Ignore `*_AppExport.xlsx` on scan & protect `APP_LOGGED` rows on Excel re-import (`F3`)

**Files:**
- Modify: `backend/rwa_audit/api/app.py` (`_detect_workspace_files`, ~L175–L220)
- Modify: `backend/rwa_audit/parsers/expense_tracker.py` (`_upsert_records`, ~L118–L140)
- Test: `backend/tests/test_expense_logger.py` and `backend/tests/test_api.py`

**Interfaces:**
- Produces: `_detect_workspace_files` excludes any file matching `*_AppExport.xlsx` (case-insensitive) in workspace root and `register/`, appending a warning naming the skipped file; `ExpenseTrackerParser._upsert_records` only updates rows where `source = 'IMPORTED_XLSX'`.

- [ ] **Step 1: Write failing backend tests**
  - In `backend/tests/test_api.py`: `test_detect_workspace_skips_app_export_xlsx_in_register_and_root` — places `Expense_tracker_2026.xlsx` and `Expense_tracker_FY_2026-27_AppExport.xlsx` in `register/`, opens workspace, asserts `detected_files["trackers"]` contains ONLY `Expense_tracker_2026.xlsx` and `warnings` mentions `_AppExport.xlsx`.
  - In `backend/tests/test_expense_logger.py`: `test_excel_reimport_never_overwrites_app_logged_row` — logs an `APP_LOGGED` expense (`category="Utilities"`, `approved_by="Secretary"`), then imports a CSV with the exact same `content_key` fields (`category="Other"`, `approved_by=""`), asserts the `APP_LOGGED` row retains `category="Utilities"` and `approved_by="Secretary"`.

- [ ] **Step 2: Run tests to verify they fail**
  - Run: `backend/.venv312/bin/python -m pytest backend/tests/test_api.py -k app_export -q && backend/.venv312/bin/python -m pytest backend/tests/test_expense_logger.py -k never_overwrites -q`
  - Expected: FAIL.

- [ ] **Step 3: Implement guardrails**
  - In `backend/rwa_audit/api/app.py`: add helper `_is_app_export_tracker(name: str) -> bool` (`name.lower().endswith("_appexport.xlsx")`); skip matching files in both root and `register/` loops and append a warning: `"Skipped '<name>' (app-generated combined export). Keep it in audit_output/consolidated/ — do not place it in register/."`
  - In `backend/rwa_audit/parsers/expense_tracker.py`: query `SELECT id, source FROM expense_entries WHERE content_key = ?`; if `existing` and `existing["source"] != "IMPORTED_XLSX"`, skip the `UPDATE` (never mutate `APP_LOGGED` rows).

- [ ] **Step 4: Run tests to verify they pass**
  - Run: `backend/.venv312/bin/python -m pytest backend/tests/test_api.py backend/tests/test_expense_logger.py -q`
  - Expected: PASS.

- [ ] **Step 5: Commit**
  - `git commit -m "fix: skip _AppExport.xlsx during workspace scan and protect app-logged rows on re-import"`

---

### Task 2: Dynamic FY Excel sheet title & additive FY/source counts in `GET /expenses` (`F6`, `F7`, `F8`)

**Files:**
- Modify: `backend/rwa_audit/expenses/logger.py` (`log_expense` ~L178, `export_expense_register_xlsx` ~L592)
- Modify: `backend/rwa_audit/api/app.py` (`list_expenses` ~L1599–L1667)
- Test: `backend/tests/test_expense_logger.py` and `backend/tests/test_api.py`

**Interfaces:**
- Produces helper `_fy_sheet_title(financial_year: str) -> str` returning `f"Expense Entry {canonical}"[:31]` (e.g., `"Expense Entry FY 2026-27"`).
- Produces additive keys on `GET /workspaces/{society_id}/expenses`:
  - `financial_year: str`
  - `fy_start_date: str` (`YYYY-MM-DD`, e.g., `"2026-04-01"`)
  - `fy_end_date: str` (`YYYY-MM-DD`, e.g., `"2027-03-31"`)
  - `imported_count: int` (in-scope `IMPORTED_XLSX` count, independent of `?source=` filter)
  - `app_logged_count: int` (in-scope `APP_LOGGED` count, independent of `?source=` filter)

- [ ] **Step 1: Write failing backend tests**
  - In `backend/tests/test_expense_logger.py`: `test_export_sheet_title_uses_society_fy_and_respects_31_char_limit` — verifies `FY 2026-27` produces `"Expense Entry FY 2026-27"` and an overlong label is truncated to `<= 31` chars.
  - In `backend/tests/test_api.py`: `test_list_expenses_returns_fy_bounds_and_source_counts` — imports 2 Excel rows + logs 1 App row in `FY 2026-27`, calls `GET /workspaces/{id}/expenses?source=APP_LOGGED`, asserts `fy_start_date == "2026-04-01"`, `fy_end_date == "2027-03-31"`, `imported_count == 2`, `app_logged_count == 1`.

- [ ] **Step 2: Run tests to verify they fail**
  - Run: `backend/.venv312/bin/python -m pytest backend/tests/test_expense_logger.py -k sheet_title -q && backend/.venv312/bin/python -m pytest backend/tests/test_api.py -k source_counts -q`
  - Expected: FAIL.

- [ ] **Step 3: Implement `_fy_sheet_title` and additive `list_expenses` fields**
  - Update `logger.py` (`log_expense` and `export_expense_register_xlsx`) to use `_fy_sheet_title(society["financial_year"])`.
  - Update `list_expenses` in `app.py` to compute `imported_count` and `app_logged_count` across the active FY (`month_key BETWEEN start AND end`) and return `financial_year`, `fy_start_date`, `fy_end_date`, `imported_count`, `app_logged_count`.

- [ ] **Step 4: Run tests to verify they pass**
  - Run: `backend/.venv312/bin/python -m pytest backend/tests/test_expense_logger.py backend/tests/test_api.py -q`
  - Expected: PASS.

- [ ] **Step 5: Commit**
  - `git commit -m "feat: dynamic FY Excel sheet title and FY/source provenance counts on /expenses"`

---

## Phase 2 — Frontend API Contract & Unified `2. Log Expense` (`F1`, `F2`, `F4`, `F8`, `F9`, `F10`)

### Task 3: Expose sync paths and FY provenance fields in `AuditApiClient` (`F1`, `F8`)

**Files:**
- Modify: `frontend/src/api/client.ts` (`TrackerSyncStatus` ~L11–L16, `listExpenses` return type)
- Test: `frontend/tests/api_client.test.ts`

**Interfaces:**
- Produces: `TrackerSyncStatus` gains `output_path?: string; output_dir?: string;`.
- Produces: `listExpenses` return type gains `financial_year?: string; fy_start_date?: string; fy_end_date?: string; imported_count?: number; app_logged_count?: number;`.

- [ ] **Step 1: Write failing unit test** in `frontend/tests/api_client.test.ts` verifying `listExpenses` passes through `output_dir`, `fy_start_date`, `fy_end_date`, `imported_count`, `app_logged_count`.
- [ ] **Step 2: Run test** (`npm --prefix frontend test -- --run tests/api_client.test.ts`).
- [ ] **Step 3: Update TypeScript interfaces** in `frontend/src/api/client.ts`.
- [ ] **Step 4: Re-run** `npm --prefix frontend test -- --run tests/api_client.test.ts && npm --prefix frontend run build`.
- [ ] **Step 5: Commit** `feat: expose tracker sync paths and FY provenance counts in AuditApiClient`.

---

### Task 4: Unified full-FY load, duplicate guard, vendor autocomplete, and sort in `LogExpense.tsx` (`F2`, `F9`)

**Files:**
- Modify: `frontend/src/pages/LogExpense.tsx` (`filterSource`, `loadExpenses`, `vendorSuggestions`, `approverSuggestions`, duplicate guard, table sort)
- Test: `frontend/tests/log_expense.test.tsx`

**Interfaces:**
- Consumes: `api.listExpenses(societyId)` (called **without** `source` filter so full FY is always loaded into `allExpenses`; table filtering by `"ALL" | "APP_LOGGED" | "IMPORTED_XLSX"` happens client-side).
- Produces: Default `filterSource = "ALL"`, pill counts `All (N)` · `Excel (X)` · `App (Y)`, Newest/Oldest sort toggle, full-FY autocomplete and duplicate guard spanning both `IMPORTED_XLSX` and `APP_LOGGED`.

- [ ] **Step 1: Write failing RTL tests** in `frontend/tests/log_expense.test.tsx`:
  - `shows imported Excel rows by default, populates vendor autocomplete from them, and warns on duplicate against an imported Excel row`
  - `filters cleanly between All, Excel, and App pills and toggles Newest/Oldest sort`
- [ ] **Step 2: Run test to verify failure** (`npm --prefix frontend test -- --run tests/log_expense.test.tsx`).
- [ ] **Step 3: Implement unified load & client-side source filter + sort** in `frontend/src/pages/LogExpense.tsx`.
- [ ] **Step 4: Run test to verify pass** (`npm --prefix frontend test -- --run tests/log_expense.test.tsx`).
- [ ] **Step 5: Commit** `feat: default Log Expense to unified FY register with full autocomplete and duplicate checks`.

---

### Task 5: Plain-language sync strip + Open Folder, `Excel`/`App` badges, Mid-Year Cutover guide & FY date guardrail (`F1`, `F4`, `F8`, `F9`, `F10`)

**Files:**
- Modify: `frontend/src/pages/LogExpense.tsx`
- Test: `frontend/tests/log_expense.test.tsx`

**Interfaces:**
- Consumes: `trackerSync.output_dir`, `trackerSync.target_name`, `fy_start_date`, `fy_end_date`, `imported_count`, `app_logged_count`, `window.desktopBridge?.openPath`.
- Produces:
  - Compact healthy sync status inline in header (`Combined FY Register: audit_output/consolidated/<target_name>`) with `Download .xlsx` and `Open Folder` buttons; zero `"SQLite"` or `"app-managed workbook"` jargon.
  - Dismissible Mid-Year Cutover banner when `imported_count > 0 && app_logged_count === 0` explaining where old vs new expenses live and not to copy `_AppExport.xlsx` into `register/`.
  - Row source pills (`Excel` vs `App`) and `Locked (Excel)` + `HelpTip` explaining edit-in-Excel or Monthly Audit override.
  - Clamped initial `txnDate` inside `[fy_start_date, fy_end_date]` + inline amber warning when user types an out-of-FY date (e.g., `2026-01-15` in `FY 2026-27`).

- [ ] **Step 1: Write failing RTL tests** in `frontend/tests/log_expense.test.tsx`:
  - `renders plain-language Combined FY Register strip with Open Folder button and no SQLite jargon`
  - `shows dismissible mid-year cutover banner when imported_count > 0 and app_logged_count === 0`
  - `shows Excel badge and Locked (Excel) guidance on imported rows`
  - `shows inline amber warning when entered date falls outside active FY`
- [ ] **Step 2: Run test to verify failure** (`npm --prefix frontend test -- --run tests/log_expense.test.tsx`).
- [ ] **Step 3: Implement UI updates** in `frontend/src/pages/LogExpense.tsx`.
- [ ] **Step 4: Run tests & build** (`npm --prefix frontend test -- --run && npm --prefix frontend run build`).
- [ ] **Step 5: Commit** `feat: plain-language combined register status, Excel/App badges, cutover guide, and FY date warning`.

---

## Phase 3 — Cross-Screen Mid-Year Continuity (`F5`, `F6`, `F7`)

### Task 6: Post-import `Log Daily Expenses →`, Monthly Audit new-PDF hint, and Quick Guide copy alignment (`F5`, `F7`)

**Files:**
- Modify: `frontend/src/App.tsx` (pass `onGoLogExpense` to `WorkspaceHome`; update Quick Guide copy to `Expense Register` & `All Bills/<Month YYYY>/`)
- Modify: `frontend/src/pages/WorkspaceHome.tsx` (add secondary `Log Daily Expenses →` button alongside `Open Monthly Audit Workbench →`)
- Modify: `frontend/src/pages/MonthlyAudit.tsx` (add compact hint near `Refresh & Reconcile` reassuring that app-logged expenses stay intact when dropping new monthly bank PDFs in `statements/`)
- Test: `frontend/tests/monthly_audit.test.tsx`

- [ ] **Step 1: Write failing test** asserting the `Refresh & Reconcile` guidance note mentions `statements/` and preserving app-logged expenses.
- [ ] **Step 2: Run test to verify failure**.
- [ ] **Step 3: Implement updates** in `App.tsx`, `WorkspaceHome.tsx`, and `MonthlyAudit.tsx`.
- [ ] **Step 4: Run tests & build** (`npm --prefix frontend test -- --run && npm --prefix frontend run build`).
- [ ] **Step 5: Commit** `feat: connect mid-year handoff across Workspace, Log Expense, and Monthly Audit`.

---

### Task 7: Combined Excel + App provenance strip in `4. Export Pack` (`F6`)

**Files:**
- Modify: `frontend/src/pages/ConsolidatedExport.tsx`
- Test: `frontend/tests/consolidated_export.test.tsx` (new)

**Interfaces:**
- Consumes: `api.listExpenses(societyId)` (`imported_count`, `app_logged_count`, `financial_year`).
- Produces: Provenance banner above month checkboxes: `"Combined {FY} Register: {imported} imported from Excel + {app} logged in app = {total} total expenses"`.

- [ ] **Step 1: Write failing RTL test** in `frontend/tests/consolidated_export.test.tsx` verifying the combined Excel + App provenance counts render cleanly.
- [ ] **Step 2: Run test to verify failure**.
- [ ] **Step 3: Fetch provenance counts in `ConsolidatedExport.tsx`** and render the strip cleanly.
- [ ] **Step 4: Run tests & build** (`npm --prefix frontend test -- --run && npm --prefix frontend run build`).
- [ ] **Step 5: Commit** `feat: show combined Excel and app-logged provenance counts in Export Pack`.

---

## Phase 4 — End-to-End Verification

### Task 8: Real-backend Playwright E2E for mid-year FY 2026-27 adoption

**Files:**
- Create: `frontend/e2e/mid-year-adoption.spec.ts`

- [ ] **Step 1: Write Playwright E2E test** exercising the complete mid-year adoption flow against a clean temp workspace:
  1. Import Apr–Dec 2026 Excel (`Expense_tracker_2026.csv`) in `1. Workspace` (`FY 2026-27`).
  2. Click `Log Daily Expenses →` → verify `All` shows imported rows, Mid-Year Cutover banner is visible, vendor autocomplete includes imported vendors, and re-entering a Dec 2026 imported expense triggers the duplicate warning.
  3. Log a Jan 2027 (`2027-01-15`) expense with a receipt → verify receipt saved under `All Bills/January 2027/`, `audit_output/consolidated/Expense_tracker_FY_2026-27_AppExport.xlsx` created with sheet `Expense Entry FY 2026-27`, and original CSV unchanged.
  4. Copy `_AppExport.xlsx` into `register/`, re-open workspace in `1. Workspace`, and verify it is skipped with a warning and `APP_LOGGED` row is untouched.
  5. Open `4. Export Pack` and verify the combined Excel + App provenance counts display before export.
- [ ] **Step 2: Run full verification suite:**
  - `backend/.venv312/bin/python -m pytest backend/tests -q --cov=rwa_audit --cov-config=backend/pyproject.toml`
  - `npm --prefix frontend test -- --run`
  - `npm --prefix frontend run build`
  - `npm --prefix frontend run test:e2e`
- [ ] **Step 3: Commit** `test: add mid-year FY 2026-27 adoption E2E suite`.
