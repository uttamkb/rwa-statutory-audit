# QA Defect Backlog Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Fix DEF-SAN-001…011 and QA-SYN-01…10 with a regression test for each.

**Architecture:** Fix each defect where it originates (engine, API, then UI/Electron). No schema change. Desktop defect specs flip from expected failures to normal tests.

**Tech Stack:** Python 3.11+ / FastAPI / SQLite, React 18 / TypeScript / Vitest, Electron, Playwright.

**Spec:** [`../specs/2026-12-25-qa-defect-backlog-design.md`](../specs/2026-12-25-qa-defect-backlog-design.md)

## Global Constraints

- Money is integer paise; use `to_paise()`, `from_paise()`, `format_inr()`.
- Source files are read-only; no schema change; existing databases keep working.
- Public repo: no society data in code, tests, docs or commit messages.
- Commit on `fix/qa-defect-backlog`, by path. Never commit `docs/KNOWLEDGE_BASE.md` or `test-results/` changes already in the tree.
- Backend tests: `backend/.venv/bin/pytest backend/tests -q`. Frontend: `npm --prefix frontend test -- --run`.

## Review Focus

1. An own-account transfer that crosses a month end ("INF/INFT … corpus") stays a transfer — Task 1.
2. Re-linking a group keeps an already verified payment verified — Task 2.
3. Re-opening with the same FY spelled differently does not ask to change it — Task 3.
4. A petty-cash top-up matched to its register row is not reported as missing a receipt — Task 5.
5. Reconciling a month twice with a cross-month pair never double-matches the register row — Task 6.

---

### Task 1: Maintenance collections are income (DEF-SAN-001)

**Files:** Modify `backend/rwa_audit/engine/transfers.py`, `engine/income.py`; test `backend/tests/test_income.py`

**Interfaces:**
- Produces: `looks_like_internal_transfer(narration: str, own_accounts: Iterable[str] = ()) -> bool`, `classify_credit(narration, fund_type, bank_classification="UNMATCHED", own_accounts=()) -> str`

- [ ] **Step 1: Failing test**

```python
@pytest.mark.parametrize("narration, expected", [
    ("INF/INFT/0123456789/A101/COLLECTOR", "MAINTENANCE"),
    ("INF/INFT/0012 from corpus", "TRANSFER"),
    ("INF/INFT/0012/000111222333", "TRANSFER"),
    ("SELF TRF sweep", "TRANSFER"),
])
def test_inft_credit_is_transfer_only_with_own_account_evidence(narration, expected):
    assert classify_credit(narration, "OPERATING", own_accounts=("000111222333",)) == expected
```

- [ ] **Step 2:** `backend/.venv/bin/pytest backend/tests/test_income.py -q` → FAIL (`own_accounts` unknown)
- [ ] **Step 3:** Implement the signatures; `income_rows` passes the society's other account numbers for each credit.
- [ ] **Step 4:** `pytest backend/tests/test_income.py backend/tests/test_review_fixes_pack.py backend/tests/test_statements.py -q` → PASS
- [ ] **Step 5:** Commit `fix: count collector INF/INFT credits as maintenance income`

### Task 2: Group links survive reconciliation (DEF-SAN-004)

**Files:** Modify `backend/rwa_audit/api/app.py` (`save_override`), `engine/stitcher.py` (`apply_override`), `frontend/src/components/StagingTray.tsx`, `frontend/src/pages/MonthlyAudit.tsx` (`handleLinkGroup`, `selectedExp` sync); test `backend/tests/test_api.py`, `frontend/tests/staging_tray.test.tsx`

**Interfaces:**
- Produces: `preserve_existing_receipt` conflicts (409) only when the existing bill differs; `verify_receipt=False` keeps a review of the same bill.

- [ ] **Step 1: Failing tests** — backend: auto-suggested pair, POST override for the same voucher with `verify_receipt=False, preserve_existing_receipt=True` → 200 and a `monthly_overrides` row; repeat on a verified payment → review row still present. Frontend: `onLinkVoucher` is called for a row whose `linkedVoucherId` equals the active voucher.
- [ ] **Step 2:** Run both → FAIL (409 / not called)
- [ ] **Step 3:** Implement; drop the "already linked" skip in both callers; after `detail` reloads, set `selectedExp.voucherId` from the month's candidates.
- [ ] **Step 4:** Run both files → PASS
- [ ] **Step 5:** Commit `fix: persist every payment in a group bill link`

### Task 3: FY change needs confirmation (DEF-SAN-005)

**Files:** Modify `api/app.py` (`WorkspaceOpenRequest`, `open_workspace`), `frontend/src/api/client.ts`, `frontend/src/pages/WorkspaceHome.tsx`; test `backend/tests/test_workspace_and_audit_safety.py`, `frontend/tests/workspace_home.test.tsx`

**Interfaces:**
- Produces: `confirm_financial_year_change: bool = False`; 409 with the saved and requested FY, before any folder is created; `class ApiError extends Error { status: number }`.

- [ ] **Step 1: Failing tests** — open FY 2026-27, reopen as FY 2025-26 → 409, saved FY unchanged, no `All Bills/April 2025`; with the flag → 200; reopen as `2026-27` → 200. UI: a 409 shows "Keep FY 2026-27" and "Change to FY 2025-26"; only "Change" resends with the flag.
- [ ] **Step 2:** Run → FAIL
- [ ] **Step 3:** Implement with an in-app confirmation (no `window.confirm`).
- [ ] **Step 4:** Run → PASS
- [ ] **Step 5:** Commit `fix: never change a saved audit's financial year silently`

### Task 4: Nearest-dated bill (DEF-SAN-003)

**Files:** Modify `engine/reconciler.py` (`_auto_match_vouchers`); test `backend/tests/test_reconciler_and_controls.py`

- [ ] **Step 1: Failing test** — two same-amount, same-vendor bills dated 31 Jan and 31 Mar, payment 14 Apr → the 31 Mar bill is linked.
- [ ] **Step 2:** Run → FAIL
- [ ] **Step 3:** In tiers V2 and V2b try bills ordered by (undated, dated after payment, day distance, id).
- [ ] **Step 4:** Run reconciler tests → PASS
- [ ] **Step 5:** Commit `fix: prefer the bill dated nearest the payment`

### Task 5: Petty cash (DEF-SAN-002, QA-SYN-05)

**Files:** Modify `engine/reconciler.py`, `engine/receipt_reviews.py`, `engine/controls.py`, `frontend/src/lib/receiptMatch.ts`; test `backend/tests/test_reconciler_and_controls.py`, `frontend/tests/receipt_match.test.ts`

**Interfaces:**
- Produces: a `PETTY_CASH` match may carry `expense_entry_id`; finding area `"Petty Cash Imprest"` (High, `target_tab="bridges"` or the matching tab id).

- [ ] **Step 1: Failing tests** — debit "pettycash" + same-amount "Petty Cash" NEFT row → one `PETTY_CASH` match with that row, row not unmatched, no receipt-review finding counts it, not a receipt candidate. Cash expense above opening + withdrawals → High "Petty Cash Imprest" finding with impact equal to the shortfall.
- [ ] **Step 2:** Run → FAIL
- [ ] **Step 3:** Link only rows mentioning "petty" within 3 days; compute closing from the FY start.
- [ ] **Step 4:** Run → PASS
- [ ] **Step 5:** Commit `fix: match petty-cash top-ups and flag a negative imprest`

### Task 6: Cross-month pairs everywhere (DEF-SAN-007)

**Files:** Modify `engine/stitcher.py`, `api/app.py`; test `backend/tests/test_overrides_and_stitching.py`, `backend/tests/test_api.py`

**Interfaces:**
- Produces: `unstitch(conn, society_id) -> None`; `stitch_period(conn, society_id, months)` pairs across `months` plus every reconciled FY month and reports totals for `months`; `app.py` helper `_reconcile_months(soc, months) -> list[dict]` = unstitch, reconcile each, stitch.

- [ ] **Step 1: Failing tests** — 30 Apr debit, 1 May register row: `POST reconcile-all` leaves no unrecorded April debit; reconciling April again keeps exactly one `CROSS_MONTH_TIMING` match; exporting April alone keeps it.
- [ ] **Step 2:** Run → FAIL
- [ ] **Step 3:** Route every `reconcile_month` + `run_rwa_controls` pair in `app.py` through the helper.
- [ ] **Step 4:** `pytest backend/tests -q` → PASS
- [ ] **Step 5:** Commit `fix: apply cross-month timing pairs on every reconciliation`

### Task 7: Split payments and manual matching (DEF-SAN-008, 010, 011)

**Files:** Modify `engine/reconciler.py`, `api/app.py` (`get_month_detail`), `frontend/src/components/ExceptionTable.tsx`, `frontend/src/lib/findings.ts`; test `backend/tests/test_reconciler_and_controls.py`, `frontend/tests/split_table.test.tsx`, `frontend/tests/matched_amount.test.ts`

**Interfaces:**
- Produces: `near_split_hint(debit: Mapping, rows: Sequence[Mapping]) -> str | None`; `unrecorded_debits[].near_match_hint`; `matchedRowAmountPaise` returns `debit_paise` for a row with `split_items`.

- [ ] **Step 1: Failing tests** — rows 100+101 rupees vs debit 200 → hint naming both rows and ₹1.00; vs debit 400 → `None`; grouped row amount equals the debit; choosing a different-amount row shows an alert and saves only on the second click.
- [ ] **Step 2:** Run → FAIL
- [ ] **Step 3:** Implement: same-vendor, non-card, non-cash rows within 7 days, at least 2, difference ≤ 2%.
- [ ] **Step 4:** Run → PASS
- [ ] **Step 5:** Commit `fix: hint near splits, warn on amount mismatch, show bank amount`

### Task 8: Controls (DEF-SAN-009, QA-SYN-02)

**Files:** Modify `engine/controls.py`, `api/app.py` (`get_month_detail`), `frontend/src/pages/MonthlyAudit.tsx`; test `backend/tests/test_reconciler_and_controls.py`, `backend/tests/test_api.py`

**Interfaces:**
- Produces: Approval Control `target_tab` is `"matched"`, `"unmatched"` or `"combined"` by where the flagged rows are.

- [ ] **Step 1: Failing tests** — `_is_corpus_eligible` is False for "Lift annual maintenance", True for "Lift replacement", "Lift license renewal", "STP major repair"; flagged row matched → `target_tab == "matched"`.
- [ ] **Step 2:** Run → FAIL
- [ ] **Step 3:** Equipment words (lift, stp, wtp) count only when not routine (AMC, annual/monthly maintenance, maintenance contract, servicing); `"combined"` turns on the combined view.
- [ ] **Step 4:** Run → PASS
- [ ] **Step 5:** Commit `fix: flag routine corpus spend and open the right approval tab`

### Task 9: Input, errors and period (QA-SYN-03, 04, 10, DEF-SAN-006)

**Files:** Modify `expenses/logger.py`, `api/app.py`; test `backend/tests/test_qa_known_defects.py`, `backend/tests/test_expense_logger.py`

**Interfaces:**
- Produces: `_entered_paise(value) -> int` in `logger.py`; `_require_workspace_dir(soc) -> Path` (409) in `app.py`; `OSError` → 400 and `sqlite3.Error` → 500 with a JSON `detail`.

- [ ] **Step 1: Failing tests** — `"1e9"` and `"999999999999999999"` → 400 mentioning "valid amount"; export to a blocked path → 400 naming the file; export after moving the folder → 409 and the old path stays absent; a month holding only a bill is not in the exported period. Remove the two `xfail` markers.
- [ ] **Step 2:** Run → FAIL
- [ ] **Step 3:** Implement; guard every route that writes into the workspace.
- [ ] **Step 4:** Run → PASS
- [ ] **Step 5:** Commit `fix: readable errors, strict amounts, no recreated or empty periods`

### Task 10: Loopback guard (QA-SYN-07)

**Files:** Create `backend/rwa_audit/api/guards.py`; modify `api/entry.py`; test `backend/tests/test_entry.py`

**Interfaces:**
- Produces: `harden_for_loopback(app: FastAPI) -> FastAPI`

- [ ] **Step 1: Failing test** — on a hardened app: `Host: attacker.example` → 400; POST with `Origin: https://attacker.example` → 403; POST with `Origin: http://127.0.0.1:5173` and with no Origin pass the guard.
- [ ] **Step 2:** Run → FAIL
- [ ] **Step 3:** `TrustedHostMiddleware` for `127.0.0.1`/`localhost` plus an origin check on non-GET/HEAD/OPTIONS using the CORS origin pattern; apply in `entry.py`.
- [ ] **Step 4:** Run → PASS
- [ ] **Step 5:** Commit `fix: reject foreign hosts and cross-site writes`

### Task 11: Desktop process safety (QA-SYN-01, 06, 08, 09)

**Files:** Modify `desktop/main.js`, `backend/rwa_audit/api/entry.py`; test `frontend/e2e-defects/electron-known-defects.spec.ts`, `backend/tests/test_entry.py`

**Interfaces:**
- Produces: engine flag `--exit-with-parent` (exit when stdin reaches EOF).

- [ ] **Step 1: Failing tests** — pytest: the engine started with the flag exits after stdin closes. Desktop: remove `test.fail` from QA-SYN-01, 06, 08, 09.
- [ ] **Step 2:** `npm --prefix frontend run test:defects` → those four FAIL
- [ ] **Step 3:** stdin watcher; single-instance lock; origin comparison in `will-navigate`; restart on unexpected exit with the same port, at most 3 times, then an error box.
- [ ] **Step 4:** Rebuild sidecar (`backend/.venv/bin/python desktop/scripts/build_sidecar.py`), rerun → PASS
- [ ] **Step 5:** Commit `fix: recover, single instance and no orphan engine`

### Task 12: Verify end to end and document

**Files:** Modify `frontend/e2e-real/sanvi/*.spec.ts`, `frontend/e2e-defects/electron-known-defects.spec.ts`, `docs/qa/REAL_DATA_SUITE.md`, `docs/USER_PLAYBOOK.md`; local only: `qa-private/sanvi/expected.json`, `DEFECT_LOG.md`

- [ ] **Step 1:** Remove every remaining `[DEF-…]`/`QA-SYN` `test.fail` marker.
- [ ] **Step 2:** `npm --prefix frontend run build`, rebuild sidecar, `npm --prefix frontend run test:defects` → all PASS
- [ ] **Step 3:** `npm --prefix frontend run test:sanvi`. For each changed expected value, confirm from the bank statement and register that the new value is right before editing `expected.json`.
- [ ] **Step 4:** Backend, Vitest, `test:e2e`, `test:desktop` → PASS; repeat defect and real-data suites on a packaged `--dir` build.
- [ ] **Step 5:** Update docs and the local defect log with verified status; commit `test: defect cases now pass as regressions`
