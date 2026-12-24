# Multi-Payment Bills, Collapsible Workbench & Receipt Inspector Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Let one bill be linked to several payment rows (also across months), stop the ghost "BANK" row, and give every bill (image, PDF, rotated, in Log Expense) a proper zoom/magnifier/full-window inspector on a workbench whose panes collapse.

**Architecture:** Backend first (F2, F3, allocation data), then pure-logic in `receiptMatch.ts` (F1, F9, F10, F16), then one shared `ReceiptInspector` component replacing the inline/`bigOpen`/LogExpense previews (F4, F6, F8, F11, F12), then layout collapse + staging tray (F5, F7, F13, F14). Each phase ships independently and leaves the suite green.

## Execution status — updated 2026-12-24

- **Implemented & Verified:** Tasks 1–17 and Phase 6 (F17, F18 WAI-ARIA tablist + `≥32px` targets, F21 jargon cleanup) are complete.
- **Validation:** Backend `202 passed` at `90.37%` coverage (`>= 87%` floor); frontend `63` unit tests (`14` files) passed; `tsc && vite build` passed (`0` errors); all `9` Playwright E2E browser tests passed (including cross-month April/May ₹40k+₹60k → ₹1L PDF bill with Magnifier & Full Window).
- **Remaining:** Commits on `feat/multi-payment-bills` (kept uncommitted for user review) and optional machine-local `APRIL_DATA_DIR` run.

**Tech Stack:** FastAPI + SQLite (pytest), React + Vite + Tailwind (vitest, Playwright), Electron `desktopBridge.openPath`; new dependency `pdfjs-dist` for PDF rasterising.

**Spec:** the pasted dual-agent UX critique (findings F1–F21, 21/40). Decisions below take the critique's **recommended** option for each of its 4 questions; change them before executing if you disagree:
1. Architecture = **Option 1 hybrid** (collapsible split workbench + staging tray + universal inspector).
2. Inspection = **in-app inspector + "Open in System Viewer"**.
3. Shared-bill status = **amber "Partly linked · ₹X of ₹Y (₹Z remaining)"** until sums match.
4. Scope = **F1–F16** (Phases 1–5). F17–F21 are Phase 6, optional.

## Global Constraints

- Money is integer paise everywhere; display via existing `formatInrFromPaise`.
- Never create a new reconciliation tier; use existing `MANUAL_OVERRIDE` / `AUTO_VOUCHER` rows. No schema migration unless a task says so.
- Link/unlink must stay per expense entry (`monthly_overrides.content_key`) so unlinking one sibling never breaks others.
- Tests: backend `cd backend && pytest tests -q`; frontend `cd frontend && npx vitest run && npx tsc --noEmit`; e2e `npx playwright test`.
- Follow the project's commit style (`fix:` / `feat:`), one commit per task, branch `feat/multi-payment-bills`.

## Review Focus

- Bill linked to 2 rows where one is in April and one in May: both months show the bill and its allocation.
- Bill total ≠ sum of linked rows (TDS net vs gross, ₹1 rounding): shows "Partly linked"/"Over-allocated", never silently green.
- Unlinking one of two sharing rows leaves the other linked and the bill still visible.
- Rotated image at 90/180/270 and zoom >100%: magnifier lens still lands on the pixel under the cursor.
- Password-locked or corrupt PDF: inspector shows a clear error and still offers "Open in System Viewer".

## File Structure

| File | Responsibility |
|---|---|
| `backend/rwa_audit/api/app.py` (`get_month_detail` ~L856-1060) | matched filter, cross-month vouchers, per-voucher allocation |
| `frontend/src/lib/receiptMatch.ts` | ranking, split suggestions, candidates |
| `frontend/src/lib/allocation.ts` (new) | pure bill-allocation math + status label |
| `frontend/src/components/ReceiptInspector.tsx` (new) | one viewer: image/PDF canvas, zoom, rotate, magnifier, full-window, OS open |
| `frontend/src/components/ReceiptViewer.tsx` | list/filter/link shell; embeds the inspector; collapsible drawers |
| `frontend/src/components/StagingTray.tsx` (new) | selected payments + "Link bill to all" |
| `frontend/src/components/Collapsible.tsx` (new) | shared collapse toggle used by rail, tie-out, drawers |
| `frontend/src/pages/MonthlyAudit.tsx`, `ExceptionTable.tsx`, `LogExpense.tsx` | wiring |

---

## Phase 1 — Backend correctness (F2, F3, F10 data)

### Task 1: Stop the ghost "BANK" row (F2)

**Files:** Modify `backend/rwa_audit/api/app.py` (matched_rows WHERE, ~L908); Test `backend/tests/test_overrides_and_stitching.py`

**Interfaces:** Produces: `matched` never contains rows with `bank_txn_id IS NULL`.

- [x] **Step 1: Failing test** added as a regression test in `backend/tests/test_api.py`; it verifies voucher-only rows stay unmatched.
- [x] **Step 2:** Reproduced the ghost-row behavior before the fix.
- [x] **Step 3:** Filtered matched rows to `bank_txn_id IS NOT NULL`; related totals/export queries reviewed.
- [x] **Step 4:** Full backend suite passed.
- [ ] **Step 5: Commit** `fix: voucher-only links stay in Unmatched, no ghost Matched row` — deferred to preserve the uncommitted worktree.

### Task 2: Cross-month vouchers + allocation data (F3, F10)

**Files:** Modify `app.py` `get_month_detail` vouchers block (~L986); Test `backend/tests/test_api.py`

**Interfaces:** Produces per voucher dict: `linked_expenses: list[{expense_entry_id, vendor_name, amount_paise, txn_date, month_key}]`, `linked_paise: int`, `is_other_month: bool`. `detail.vouchers` = this month's vouchers ∪ any voucher linked to an expense in this month (matched or unmatched).

- [x] **Step 1: Failing tests** cover April/May visibility, two-payment allocation totals, and unlinking one sibling.
- [x] **Step 2:** Regression tests failed before implementation.
- [x] **Step 3:** Added grouped linked-expense aggregation and cross-month voucher inclusion while preserving `linked_count`.
- [x] **Step 4:** Full backend suite passed.
- [ ] **Step 5: Commit** `feat: month detail returns cross-month linked vouchers and per-bill allocation` — deferred.

### Task 3: All-FY bills endpoint (F3)

**Files:** Modify `app.py` (new `GET /workspaces/{society_id}/vouchers?scope=fy`); `frontend/src/api/client.ts`; Test `test_api.py`

**Interfaces:** Produces `api.listFyVouchers(societyId): Promise<Voucher[]>` — same shape as month vouchers incl. allocation fields.

- [x] **Steps 1–4:** Added and passed coverage for the FY voucher endpoint and its allocation fields.
- [ ] **Step 5: Commit** — deferred.

---

## Phase 2 — Matching & allocation logic (F1, F9, F10, F16)

### Task 4: Allocation helper (F10, F16)

**Files:** Create `frontend/src/lib/allocation.ts`; Test `frontend/tests/allocation.test.ts`

**Interfaces:** Produces
```ts
export type AllocStatus = "unlinked" | "partial" | "complete" | "over";
export function allocationOf(v: {ocr_amount_paise:number; linked_paise:number}, tolerancePaise?: number /*=100*/): {status: AllocStatus; remainingPaise: number}
export function allocationLabel(v, fmt:(p:number)=>string): string   // "Partly linked · ₹40,000 of ₹1,00,000 (₹60,000 remaining)" | "Vouched" | "Over-linked by ₹X"
export function tdsBridge(grossPaise:number, bankPaise:number): {tdsPaise:number} | null // for "Gross − TDS = Bank"
```
- [x] **Steps 1–4:** Implemented `allocation.ts`; focused allocation and TDS-bridge tests pass, including tolerance and unparsed cases.
- [ ] **Step 5: Commit** — deferred.

### Task 5: Rank already-linked bills for the next payment (F1)

**Files:** Modify `receiptMatch.ts` `rankVouchersForExpense` (remove `if (voucher.is_linked) continue`); Test `receipt_match.test.ts`

**Interfaces:** Consumes `allocationOf`. `VoucherRank` gains `shared: boolean`. A linked bill is ranked only when `allocationOf(...).status !== "complete"` and vendor matches; +40 score and reason `"Remaining ₹X matches this payment"` when `remainingPaise === expense.amountPaise`.

- [x] **Steps 1–4:** Shared-bill ranking and remaining-payment reason are implemented and covered by receipt-match tests.
- [ ] **Step 5: Commit** — deferred.

### Task 6: Keep split suggestions alive after payment #1 (F9)

**Files:** Modify `receiptMatch.ts` `buildExpenseCandidates`, `suggestSplitGroups`; Test `receipt_match.test.ts`

**Interfaces:** `ExpenseCandidate` gains `linkedVoucherId?: number`. `buildExpenseCandidates` keeps rows already linked and sets it. `suggestSplitGroups(voucher, candidates)` counts rows with `linkedVoucherId === voucher.id` as pre-selected members and also tries net-of-TDS (1% and 2%) and ±₹1 tolerance.

- [x] **Steps 1–4:** Split suggestions account for pre-linked rows, 1%/2% TDS, and ₹1 rounding; focused matching tests pass.
- [ ] **Step 5: Commit** — deferred.

### Task 7: ReceiptViewer uses them (F1, F14, F19)

**Files:** Modify `ReceiptViewer.tsx` (the `selectedExpense` effect ~L212-240, `handleLink` ~L244); Test `frontend/tests/receipt_viewer.test.tsx` (new, RTL pattern from `split_table.test.tsx`)

- [x] **Step 1:** Viewer tests cover a partially allocated shared bill, keeping it open, linked-bill discovery, and All-FY listing.
- [x] **Step 3:** Shared bills open in the all-bills scope; partial-allocation toggle, allocation badge, and TDS bridge are implemented.
- [x] **Step 4:** Focused viewer tests pass.
- [ ] **Step 5: Commit** `feat: attach a second payment to an already-linked bill` — deferred.

### Task 8: Allocation badge in tables (F10, F21)

**Files:** Modify `ExceptionTable.tsx` (~L398-405 "100% Green" badge); Test `split_table.test.tsx`

- [x] Allocation labels replace “100% Green” with semantic emerald/amber tone and a linked-payments tooltip (`voucher_linked_expenses`); tests cover partial, complete, and tooltip display (`split_table.test.tsx`, `monthly_audit.test.tsx`). Commit deferred.

---

## Phase 3 — Receipt Inspector (F4, F6, F8, F11, F12)

### Task 9: Rotation-aware magnifier math (F8)

**Files:** Create `frontend/src/lib/lens.ts`; Test `frontend/tests/lens.test.ts`

**Interfaces:** `export function lensSource(pointer:{x:number;y:number}, box:{w:number;h:number}, rotationDeg: 0|90|180|270): {x:number;y:number}` — maps a pointer in the rotated element to normalised source-image coordinates.

- [x] Rotation tests pass for 0/90/180/270 degrees and four-turn round-tripping.
- [ ] **Commit** — deferred.

### Task 10: ReceiptInspector component (F4, F6, F8)

**Files:** Create `ReceiptInspector.tsx`; add dep `pdfjs-dist` (worker via `?url` import so it works offline in Electron); Test `frontend/tests/receipt_inspector.test.tsx`

**Interfaces:** Produces
```tsx
<ReceiptInspector fileUrl:string fileType:"pdf"|"jpg"|"png"|… filePath?:string
  mode:"inline"|"window" onModeChange(m) pinned?:ReactNode  onPrev?():void onNext?():void />
```
Behavior: toolbar (zoom −/+/fit-width 50–500%, rotate, magnifier 3×, page n/N for PDFs, Open in full window, Open in System Viewer) shown for **all** file types; PDFs rendered page-by-page to `<canvas>`; magnifier uses `lensSource`, works rotated; `[`/`]` step bills, `←/→` only when zoom is fit (F17 folded in); error state with OS-viewer button for failed PDFs; "window" mode is a fixed full-viewport overlay with `pinned` content (expense details/Link button) on top.

- [x] **Steps 1–4:** Shared inspector, PDF.js worker, image/PDF controls, rotated magnifier, error fallback, and system-viewer behavior are implemented and covered by focused tests.
- [ ] **Step 5: Commit** — deferred.

### Task 11: Replace the old viewers (F4, F6, F11, F12)

**Files:** Modify `ReceiptViewer.tsx` (delete `!isPdf` toolbar, `bigOpen` modal, inline lens), `LogExpense.tsx` (~L1161-1202 preview); update `e2e/receipt-correction.spec.ts` selectors

- [x] Migrated Monthly Audit and Log Expense previews to `ReceiptInspector`; browser coverage verifies Log Expense magnifier/full-window controls and Monthly Audit inspection.
- [x] Frontend unit tests, production build, and Playwright suite pass.
- [x] Added real-backend PDF-voucher browser assertion in `e2e/receipt-correction.spec.ts` (PDF canvas, `Page 1 of 1`, Magnifier, Full Window); commit deferred.

---

## Phase 4 — Collapsible workbench (F7, F13)

### Task 12: Collapsible primitives + persisted state

**Files:** Create `Collapsible.tsx`, `frontend/src/lib/useUiPref.ts` (`useUiPref<T>(key, default): [T, (v:T)=>void]` backed by `localStorage`); Test `frontend/tests/collapsible.test.tsx`

- [x] Toggle hides children and sets `aria-expanded`; persisted preferences survive remount tests.
- [ ] **Commit** — deferred.

### Task 13: Apply to rail, tie-out, viewer drawers, split presets (F7)

**Files:** Modify `MonthlyAudit.tsx` (rail L284 `w-64` ↔ `w-11`; tie-out cards L419 → 36px verified bar; grid L594 → preset `60/40 | 50/50 | 30/70 | 0/100` via `useUiPref("pane-split")`), `ReceiptViewer.tsx` (suggestions / read-text / thumbnail drawers; auto-collapse when opened via "View / Change Bill", i.e. `focusVoucherId` set)

- [x] Implemented collapsible rail/tie-out/viewer drawers and persisted pane-split presets; Playwright verified the rail at 44px and bill pane at ≥500px at 1360×860.
- [x] Added `frontend/tests/monthly_audit.test.tsx` covering collapsed tie-out `Verified ₹0.00` summary, persisted `month-tieout-collapsed` / `pane-split` (`0/100`, `60/40`) states, and shared-bill tooltips.
- [ ] **Commit** — deferred.

### Task 14: No unmount on refresh; tab-origin chip (F13)

**Files:** Modify `MonthlyAudit.tsx` refresh path (L62-82, tabpanels L562-607)

- [x] Refresh keeps the current month detail mounted; switching tabs shows the origin chip with a Clear action. The browser journey covers correction state across refresh and tab-origin clearing.
- [x] Added focused RTL test in `frontend/tests/monthly_audit.test.tsx` asserting `scrollTop`, `Missing Receipt only`, and search query survive a receipt-link refresh on the same mounted container.
- [ ] **Commit** — deferred.

---

## Phase 5 — Multi-payment staging (F5, F3 UI)

### Task 15: Row checkboxes + staging tray (F5)

**Files:** Create `StagingTray.tsx`; Modify `MonthlyAudit.tsx` (state `selectedRows: Map<expenseId, ExpenseCandidate>` replacing single `selectedExp` for batch only; keep `selectedExp` for single "Attach Bill"), `ExceptionTable.tsx` (checkbox column on Matched + Unmatched), a "Show Matched + Unmatched together" filter; Test `frontend/tests/staging_tray.test.tsx`

**Interfaces:** `<StagingTray rows onClear onLinkAll(voucherId)/>` shows `N rows · ₹Sum`; "Link bill to all" enabled when a bill is active in the viewer; calls existing `onLinkVoucher` per row sequentially, aborting with a message on the first failure.

- [x] Staging checkboxes/tray and combined matched/unmatched view implemented; focused tests cover row totals, link-all, and partial-failure reporting.
- [ ] **Commit** — deferred.

### Task 16: "All FY bills" scope (F3 UI)

**Files:** Modify `ReceiptViewer.tsx` (scope toggle "This month / All FY"; calls `api.listFyVouchers`), `MonthlyAudit.tsx` (cross-month `focusVoucherId` resolves because Task 2 returns it)

- [x] All-FY toggle swaps the receipt list; backend integration tests cover cross-month voucher visibility and allocation.
- [x] Added real-backend Playwright E2E test in `e2e/receipt-correction.spec.ts` linking an April ₹1L PDF invoice to April ₹40k Advance (`Partly linked`) and May ₹60k Final Due (`Vouched`) via `All FY`, plus `View / Change Bill` cross-month preview on a temporary workspace.
- [ ] **Commit** — deferred.

### Task 17: Confirm destructive actions, update help (F15, F20)

**Files:** `ExceptionTable.tsx` unlink (add Undo to toast by re-posting the override), fund-type switch confirm, `HelpTip` copy covering multi-payment + full-window.

- [x] Browser tests verify Undo restores a receipt link and the account-fund switch requires confirmation; help copy updated for multi-payment and full-window inspection.
- [ ] **Commit** — deferred.

---

## Phase 6 (optional) — F17 (done in Task 10), F18 ARIA tablist + ≥32px buttons, F21 remaining jargon (`IMAGE_OCR`→"Auto-read", `Hint:`→"Bill total:").

- [x] F17 keyboard navigation is supported by the shared inspector.
- [x] F21 allocation labels use “Vouched”/“Partly linked” and “Bill total”; no stale `IMAGE_OCR`, `Hint:`, or “100% Green” labels were found in the frontend.
- [x] Audited tab/control target sizes (`min-h-8` / `≥32px` on tabs and `.inspector-button`) and completed WAI-ARIA `tablist`/`tabpanel` (`id`, `aria-controls`, `aria-labelledby`, `ArrowRight`/`ArrowLeft`/`Home`/`End` roving focus) covered in `frontend/tests/monthly_audit.test.tsx` (F18).

## Final verification

- [x] `backend/.venv312/bin/python -m pytest backend/tests -q --cov=rwa_audit --cov-config=backend/pyproject.toml` — `202 passed`; `90.37%` coverage (`>= 87%` floor).
- [x] Frontend unit tests — `63 passed` (`14` test files); `tsc && vite build` passed (`0` errors).
- [x] `npm --prefix frontend run test:e2e` — all `9` Playwright browser tests passed (including cross-month Apr ₹40k + May ₹60k → ₹1L PDF bill).
- [ ] Optional: run `playwright.april.config.ts` with a safe copied workspace if `APRIL_DATA_DIR` is configured.

## Self-review notes

- Coverage: F1→T5,7; F2→T1; F3→T2,3,16; F4,F6,F11,F12→T10,11; F5→T15; F7→T13; F8→T9,10; F9→T6; F10→T2,4,8; F13→T14; F14→T7; F15→T17; F16→T4,7; F17→T10; F20→T17; F18/F21→Phase 6; F19→T7.
- Risks: `pdfjs-dist` adds ~1 MB and needs the worker bundled for the Electron build (verify in `desktop` build); Task 2 query cost on large societies (one grouped query, no per-voucher loops); Task 15 is the largest UI change and can be deferred without blocking Phases 1–4.
