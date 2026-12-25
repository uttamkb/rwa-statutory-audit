# Mid-Year FY Adoption & Unified Expense Register

## Objective

Make mid-year adoption (importing historical Apr–Dec Excel expenses and then
logging Jan–Mar daily expenses inside the app) transparent, error-proof, and
frictionless across Workspace, Log Expense, Monthly Audit, and Export Pack.

## Constraints (Constitution v1.0.0)

- Monetary values remain exact integer paise end-to-end (`*_paise`).
- Source workspace files (`statements/`, `register/`, `All Bills/` existing files)
  remain strictly read-only; new daily entries are never written into the
  user's original imported Excel file.
- Existing REST API fields, SQLite schema, `content_hash()` rules, and
  `window.desktopBridge` IPC contracts remain strictly backward-compatible
  (additive response fields only; no schema migration required).
- Core workflows remain 100% offline.
- Backend coverage floor `>= 87%` (`pytest --cov`), zero TypeScript errors,
  all Vitest and Playwright E2E tests green.

## Functional Requirements

1. **Double-import & overwrite protection (`F3`):**
   - `_detect_workspace_files` ignores any `*_AppExport.xlsx` file accidentally
     placed in workspace root or `register/` and emits a plain-English warning
     telling the user to keep `_AppExport.xlsx` inside `audit_output/consolidated/`.
   - Excel re-imports (`expense_tracker.py`) never overwrite `source = 'APP_LOGGED'`
     rows even if a `content_key` matches.
2. **Dynamic FY Excel tab naming (`F7`):**
   - `export_expense_register_xlsx` names the main sheet from the society's
     active financial year (e.g. `Expense Entry FY 2026-27`, capped to Excel's
     31-character sheet-name limit) instead of hardcoding `Expense Entry 2026`.
   - New `APP_LOGGED` rows record `source_sheet` using that same FY label.
3. **Full-FY autocomplete & duplicate protection in `2. Log Expense` (`F2`):**
   - `GET /workspaces/{id}/expenses` returns additive metadata:
     `financial_year`, `fy_start_date`, `fy_end_date`, `imported_count`, and
     `app_logged_count`.
   - `LogExpense.tsx` loads all in-scope FY expenses (`IMPORTED_XLSX` +
     `APP_LOGGED`) so vendor autocomplete, approver autocomplete, and
     duplicate-entry warnings always check both historical Excel and app-logged
     entries.
   - The table defaults to `"ALL"` with clear count pills (`All (N)` ·
     `Excel (X)` · `App (Y)`) and a Newest/Oldest sort toggle (`F9`).
4. **Plain-language storage clarity & Open Folder (`F1`, `F10`):**
   - `TrackerSyncStatus` in `frontend/src/api/client.ts` exposes `output_path`
     and `output_dir`.
   - Remove internal `"SQLite"` / `"app-managed workbook"` jargon from
     `LogExpense.tsx`; show the combined register relative path
     (`audit_output/consolidated/Expense_tracker_<FY>_AppExport.xlsx`) with
     direct `Download .xlsx` and `Open Folder` (`desktopBridge.openPath`)
     actions.
   - Show healthy sync status compactly in the header; reserve full amber/rose
     banners for pending/failed syncs.
5. **Clear source badges, read-only guidance & FY date guardrail (`F4`, `F8`):**
   - Every row in `2. Log Expense` shows an `Excel` or `App` source pill;
     imported rows show `Locked (Excel)` with a `HelpTip` explaining how to edit
     in Excel + `Refresh & Reconcile` or override in `3. Monthly Audit`.
   - When `imported_count > 0 && app_logged_count === 0`, show a dismissible
     one-line Mid-Year Cutover guide explaining how old + new rows combine.
   - Clamp default `txnDate` into `[fy_start_date, fy_end_date]` and show an
     inline amber warning whenever the entered date falls outside the active FY.
6. **Seamless cross-screen continuity (`F5`, `F6`, `F7`):**
   - `1. Workspace` offers a secondary `Log Daily Expenses →` action after import.
   - `3. Monthly Audit` shows a concise hint explaining where to drop new monthly
     bank PDFs (`statements/`) and reassuring that `Refresh & Reconcile`
     preserves app-logged expenses.
   - `4. Export Pack` shows combined FY provenance (`X Excel + Y App = Z total
     expenses`) above the month checkboxes.
   - `App.tsx` Quick Guide uses consistent terminology (`Expense Register`,
     `All Bills/<Month YYYY>/`).

## Acceptance Criteria

- Importing an Apr–Dec 2026 Excel file and opening `2. Log Expense` immediately
  displays all imported rows (`All (N)` · `Excel (N)` · `App (0)`), populates
  vendor autocomplete with Apr–Dec vendors, and warns if a Dec 2026 Excel row
  is re-entered.
- Logging a Jan 2027 expense saves its receipt into `All Bills/January 2027/`,
  rebuilds `audit_output/consolidated/Expense_tracker_FY_2026-27_AppExport.xlsx`
  with sheet `Expense Entry FY 2026-27` containing both Apr–Dec and Jan rows,
  and never modifies the original `register/Expense_tracker_2026.xlsx`.
- Copying `Expense_tracker_FY_2026-27_AppExport.xlsx` into `register/` and
  re-scanning skips it with a clear warning and does not overwrite `APP_LOGGED`
  rows.
- `4. Export Pack` displays combined Excel + App counts before export.
- Backend `pytest --cov` (`>= 87%`), Vitest, `tsc && vite build`, and
  Playwright E2E tests all pass.
