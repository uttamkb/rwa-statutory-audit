# Credit Card Cycle Reconciliation Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Reconcile card purchases, individual receipts, statement cycles, and bank settlements without double-counting or hiding cross-month and cross-year differences.

**Architecture:** Add a statement-cycle ledger alongside the legacy card-item table, with stable source-evidence identities and explicit links from purchases to tracker entries, receipts, and statement settlements. A shared card-reconciliation service produces the same evidence and statuses for the monthly UI, controls, and exports; matching is conservative and auditor decisions survive refreshes.

**Tech Stack:** Python 3.11+, FastAPI, SQLite, pdfplumber, pytest, React 18, TypeScript, Vitest, Playwright, openpyxl.

**Spec:** The approved brainstorming conversation of 2027-01-01; its decisions and the implementation defaults are recorded below because no separate spec file exists.

## Global Constraints

- Preserve original bank statements, card statements, expense spreadsheets, receipt files, and tracker rows; proposed allocations never rewrite them.
- Use integer paise and the existing money helpers. The bank card payment is a settlement, not another expense.
- Record statement period from statement contents, not its folder name. A period, total, or line that cannot be read reliably is unknown, never zero or implicitly complete.
- Treat opening balance, purchases/fees, payments/credits, refunds, and total due explicitly. An unclassified credit is visible and requires review.
- A purchase, its statement, its receipt, and settlement have independent statuses. A statement is not a purchase receipt.
- A tracker entry may represent several charges; each charge can have its own receipt. A receipt must not be silently reused for multiple card charges.
- The auditor chose automatic receipt verification only for a unique strong match. For this plan, a strong match requires exact paise amount, reliable extracted or manually corrected receipt details, matching merchant, a receipt date within seven days of the charge, and uniqueness in both directions. `IMAGE_OCR` alone is not a confidence score: it is not sufficient for automatic verification.
- Label automated and human verification separately. Ambiguous, weak, locked, missing, or unreadable evidence requires review; manual decisions are reversible and survive re-imports.
- Keep original tracker amounts alongside proposed transaction-date month/FY allocations. Proposed allocations are not accounting adjustments until a human confirms them; service dates and accounting treatment require review.
- Keep prior-FY evidence if it is in the chosen workspace, but never scan outside the selected source roots. Missing prior-period evidence stays unknown.
- Use synthetic fixtures only; do not copy private statements, receipt data, passwords, database paths, or transaction amounts into tests, documentation, commits, or logs.
- Keep existing non-card reconciliation, voucher behavior, overrides, and API responses compatible. Add schema idempotently; hold API mutations under `db_lock`.
- Scope: full one-payment settlement for one statement. Multiple/partial payments, overlapping cycles, unidentified cards, and unclassifiable items remain explicit review cases; do not guess.

## Review Focus

1. Identical charges on the same day and filename collisions: retain each occurrence; rescan without duplicating either statement.
2. Changed or locked statements after manual review: retain historical evidence and decisions as stale, not silently deleted or claimed current.
3. Missing, malformed, or unbalanced statement summaries: display unknown/incomplete and never claim a proved balance or settlement.
4. Same-value purchases, receipts, or bank payments: only globally unique eligible links are automatic; ambiguous candidates stay unresolved.
5. Prior-FY charges and expenses awaiting a later cycle: show proposed allocation or pending status without silently changing the tracker or claiming missing evidence.

## File Structure

- Modify `backend/rwa_audit/db.py`: idempotent card ledger, link tables, indexes, and legacy compatibility.
- Create `backend/rwa_audit/parsers/card_statement.py`: typed statement/line parsing, source positions, balance validation, and completeness.
- Modify `backend/rwa_audit/parsers/bills_scanner.py`: ingest card evidence without overwriting user evidence or using folder month as a cycle.
- Create `backend/rwa_audit/engine/card_reconciliation.py`: statement balance, purchase/receipt/settlement matching, allocations, decisions, and shared read model.
- Modify `backend/rwa_audit/engine/reconciler.py` and `backend/rwa_audit/engine/controls.py`: remove unsafe nearest-payment card links and integrate card-specific statuses without changing non-card matching.
- Modify `backend/rwa_audit/engine/receipt_reviews.py`: aggregate card charge receipts without treating a grouped expense as verified when any charge lacks a verified receipt.
- Modify `backend/rwa_audit/api/app.py` and `frontend/src/api/client.ts`: typed monthly read model and validated, reversible review actions.
- Create `frontend/src/components/CardReconciliation.tsx`; modify `frontend/src/pages/MonthlyAudit.tsx`: cycle, charges, receipts, allocations, settlement, and review controls.
- Modify `backend/rwa_audit/exporters/excel_pack.py`, `backend/rwa_audit/exporters/report_md.py`, and `docs/USER_PLAYBOOK.md`: use the same evidence and explain proposed versus confirmed results.
- Tests: extend `backend/tests/test_bills_scanner.py`, `backend/tests/test_db_and_money.py`, `backend/tests/test_reconciler_and_controls.py`, `backend/tests/test_api.py`, and `backend/tests/test_stitcher_and_exporters.py`; create `backend/tests/test_card_reconciliation.py`, `frontend/tests/card_reconciliation.test.tsx`, and `frontend/e2e/card-reconciliation.spec.ts`.

## Shared Interfaces and Invariants

Use the following names throughout. Return types may be declared as `TypedDict` or Pydantic models but must expose these fields exactly:

- `CardLine`: `source_key: str`, `page: int`, `line: int`, `txn_date: str`, `merchant: str`, `amount_paise: int`, `kind: Literal["purchase", "fee", "payment", "refund", "credit_unknown"]`, `reference: str | None`. Amounts are positive; `kind` determines the sign. `source_key` is statement file hash plus page and source-line ordinal, including repeated identical rows.
- `ParsedCardStatement`: `period_start: str | None`, `period_end: str | None`, `opening_paise: int | None`, `purchases_paise: int | None`, `payments_credits_paise: int | None`, `total_due_paise: int | None`, `card_ref: str | None`, `lines: list[CardLine]`, `issues: list[str]`, `complete: bool`. `complete` requires parsed dates, all four summary values, balanced printed totals, accounted-for line totals, and no unknown credit or extraction issue.
- `parse_card_statement(pages: list[str], file_hash: str) -> ParsedCardStatement` supports the currently tested issuer layout; unsupported layouts return incomplete evidence and issues, not invented totals. Prefix-contaminated table rows must be parsed only when their table position and amount are unambiguous.
- `get_card_month(conn: sqlite3.Connection, society_id: int, month_key: str) -> CardMonth` returns `month_key`, `statements`, `purchases`, `allocations`, and `unmatched_bank_payments`. `CardMonth` is the canonical response shared by API and exports; all monetary fields have the `_paise` suffix.
- Statement records expose `id`, `period_start`, `period_end`, `card_ref`, `opening_paise`, `purchases_paise`, `payments_credits_paise`, `total_due_paise`, `complete`, `issues`, `balance_status`, `settlement_status`, `bank_txn_id`, and `lines`. Balance status is `balanced`, `unbalanced`, or `unknown`; settlement status is `settled`, `unpaid`, `review`, or `unknown`.
- Each purchase exposes its line identity, `expense_entry_id | null`, `purchase_status` (`matched`, `suggested`, `unmatched`, `pending`, `stale`), receipt `voucher_id | null`, receipt status (`auto_verified`, `human_verified`, `suggested`, `unlinked`, `stale`), and candidate IDs. A pending purchase means its covering cycle has not yet been supplied; do not infer missing from a folder name.
- Each allocation exposes `expense_entry_id`, original `txn_date` and `amount_paise`, per-`month_key` proposed amounts, and `review_status` (`proposed` or `confirmed`). Confirming preserves the original tracker entry and does not post an accounting journal.
- A monthly view includes statements whose periods overlap the selected month, relevant purchases and allocations, and payments occurring in that month. FY exports deduplicate statements by ID and tracker entries by ID, even when they appear in multiple monthly views.
- `refresh_card_reconciliation(conn: sqlite3.Connection, society_id: int) -> None` recomputes automatic candidates while preserving human decisions, rejections, and stale evidence. It does not commit; callers own the transaction.
- Mutations use `set_card_decision(conn, society_id, action, target_id, linked_ids, note) -> None`. For `link_expense`, the target is an expense ID and linked IDs are the selected card-line IDs; for `unlink_expense`, the target is a card-line ID and linked IDs are empty. For `link_receipt`, `reject_receipt_suggestion`, and `restore_receipt_suggestion`, the target is a card-line ID and the single linked ID is a voucher ID; for `unlink_receipt`, the target is a card-line ID and linked IDs are empty.
- For `link_settlement`, the decision target is a statement ID and the single linked ID is a bank transaction ID. For `unlink_settlement` and `mark_unpaid`, the target is a statement ID and linked IDs are empty; `mark_unpaid` requires an ISO as-of date and explanation in the note, and is reversible with `unlink_settlement`. For `confirm_allocation` and `reopen_allocation`, the target is an expense ID and linked IDs are empty. For `reject_expense_suggestion` and `restore_expense_suggestion`, the target is a card-line ID and the single linked ID is an expense ID. Validate ownership, states, amounts, and duplicate use in the service; invalid or stale input raises a domain error mapped to HTTP 409, and missing records map to 404.

---

### Task 1: Preserve complete statement evidence

**Files:**
- Modify: `backend/rwa_audit/db.py`, `backend/rwa_audit/parsers/bills_scanner.py`
- Create: `backend/rwa_audit/parsers/card_statement.py`
- Test: `backend/tests/test_bills_scanner.py`, `backend/tests/test_db_and_money.py`

**Interfaces:**
- Consumes: `content_hash`, `scan_bills_folder`, selected PDF passwords already supplied by the existing import flow.
- Produces: `CardLine`, `ParsedCardStatement`, and `parse_card_statement` above; persistent statement and transaction evidence for Task 2.

- [ ] **Step 1: Write failing parser, migration, and rescan tests.**

  Add synthetic tests named `test_card_statement_keeps_repeated_rows_and_credit`, `test_card_statement_incomplete_when_summary_or_line_total_is_missing`, `test_card_statement_rescan_is_idempotent_and_preserves_review`, and `test_card_schema_migrates_existing_database_twice`. Include these assertions:

  ```python
  assert len([line for line in parsed["lines"] if line["amount_paise"] == 10_000]) == 3
  assert len({line["source_key"] for line in parsed["lines"]}) == len(parsed["lines"])
  assert {line["kind"] for line in parsed["lines"]} >= {"purchase", "payment", "refund"}
  assert parsed["complete"] is True
  assert incomplete["complete"] is False
  assert incomplete["total_due_paise"] is None
  ```

  Use a synthetic statement with opening 50,000 paise, three identical 10,000-paise purchases, a 5,000-paise refund, a 50,000-paise payment, and total due 25,000 paise. Place one transaction after unrelated prefix text in the fixture; ensure it is identified only when its table row is unambiguous. Exercise two different files with the same basename, plus changed, locked, and damaged re-scans.

- [ ] **Step 2: Run the tests and verify failure.**

  Run: `backend/.venv/bin/pytest backend/tests/test_bills_scanner.py backend/tests/test_db_and_money.py -k 'card_statement or card_schema' -v`

  Expected: FAIL because the cycle parser/schema and occurrence-preserving ingest do not yet exist.

- [ ] **Step 3: Implement the parser and persistent ledger.**

  Add `card_statements` keyed by society and file hash, `card_statement_lines` keyed by statement and `source_key`, and durable decision/link tables for later tasks. A charge has at most one expense link and one receipt link; an expense has many charge links; a bank transaction and a statement each have at most one confirmed settlement link. Store decision origin, status, note, and rejection separately from derived candidates. Enforce these uniqueness constraints in SQLite and validate same-society ownership in the service. Keep source path as evidence, not identity; prevent duplicate files by hash within a workspace. Store source page/line, all parsed totals, issues, and active/stale state. The same bytes must preserve IDs and decisions on refresh. Changed bytes create new evidence and mark previous related decisions stale; a locked or damaged refresh must not erase the last readable version. Keep legacy `credit_card_items` intact and label legacy card-derived automatic links unverified until reimported; never migrate them as proven links.

  Extend scanning to extract page text and invoke `parse_card_statement`; parse supported summary and lines including debits and credits. Fail closed if extracted line sums disagree with printed totals or when a row's position is ambiguous. Import with an atomic savepoint, and do not persist passwords or decrypted PDFs.

- [ ] **Step 4: Run the targeted tests and the existing bill scanner file.**

  Run: `backend/.venv/bin/pytest backend/tests/test_bills_scanner.py backend/tests/test_db_and_money.py -v`

  Expected: PASS; existing receipt scans and password reporting remain unchanged.

- [ ] **Step 5: Commit this task if commits were authorized for execution.**

  Stage only this task's files; use a message ending `Co-authored-by: Copilot <223556219+Copilot@users.noreply.github.com>`.

### Task 2: Prove statement balances and bank settlements

**Files:**
- Create: `backend/rwa_audit/engine/card_reconciliation.py`
- Modify: `backend/rwa_audit/engine/reconciler.py`
- Test: `backend/tests/test_card_reconciliation.py`, `backend/tests/test_reconciler_and_controls.py`

**Interfaces:**
- Consumes: Task 1 ledger and `ParsedCardStatement`.
- Produces: `refresh_card_reconciliation` and `get_card_month`; statement balance and settlement fields specified above.

- [ ] **Step 1: Write failing settlement tests.**

  Create a synthetic `card_case` fixture that inserts one society, a complete statement covering 17 March–16 April, its lines and summary from Task 1, and an eligible 25,000-paise bank payment after the cycle. Test exact due, missing statement summary, a mismatched due, two identical candidate bank payments, a payment in the following calendar month, and no payment:

  ```python
  month = get_card_month(card_case.conn, card_case.society_id, "2026-04")
  statement = month["statements"][0]
  assert statement["balance_status"] == "balanced"
  assert statement["settlement_status"] == "settled"
  assert statement["bank_txn_id"] == card_case.bank_id
  assert card_case.expense_total_paise == card_case.original_expense_total_paise
  ```

  A missing summary produces `unknown`, a printed-total mismatch produces `unbalanced`, and two eligible payments produce `review`. No identified payment produces `review` with a “payment not found” issue, not proof of non-payment; incomplete statements or unavailable bank coverage produce `unknown`, not `unpaid` or `settled`.

- [ ] **Step 2: Run the test to verify failure.**

  Run: `backend/.venv/bin/pytest backend/tests/test_card_reconciliation.py -k settlement -v`

  Expected: FAIL because the shared service does not yet exist.

- [ ] **Step 3: Implement statement balance and settlement.**

  Match an exact bank debit to a complete statement only if it is the sole eligible card payment in the same workspace, occurs on or after period end and within 60 days, is not already assigned, and the statement is the sole eligible statement for that payment. The 60-day window is a conservative implementation default, not a financial rule. Multiple candidates, missing card identity where multiple cards are possible, cross-card uncertainty, partial payment, negative due, or inconsistent summaries require review. Confirmed human settlement links require explicit evidence and exact amount; no silent nearest-date fallback.

  Disable the existing `_link_card_items` nearest same-month settlement behavior. Do not mark an expense bank-matched solely from a card payment; retain the bank transaction's non-expense `CC_BILL_PAYMENT` classification. Remove or mark stale only old **automatic** card links, never manual overrides. Replace the old test that asserts nearest-payment links with a regression asserting that an unproven statement/payment pairing remains unlinked. Show `unpaid` only where a human has established non-payment as of a recorded date; otherwise use `review` or `unknown`.

- [ ] **Step 4: Verify.**

  Run: `backend/.venv/bin/pytest backend/tests/test_card_reconciliation.py backend/tests/test_reconciler_and_controls.py -v`

  Expected: PASS, including non-card reconciliation and the no-double-counting assertion.

- [ ] **Step 5: Commit the task if authorized.** Stage only its files and include the required Copilot co-author trailer.

### Task 3: Link purchases and propose month/FY allocations

**Files:**
- Modify: `backend/rwa_audit/engine/card_reconciliation.py`, `backend/rwa_audit/engine/reconciler.py`, `backend/rwa_audit/engine/controls.py`
- Test: `backend/tests/test_card_reconciliation.py`, `backend/tests/test_reconciler_and_controls.py`

**Interfaces:**
- Consumes: Task 2 service and Task 1 statement lines.
- Produces: purchase links, proposed allocations, and `set_card_decision` expense/allocation actions in the shared interfaces.

- [ ] **Step 1: Write failing grouping, timing, and decision tests.**

  Extend `card_case` with three same-merchant 10,000-paise charges: two in March and one in April, and one 30,000-paise April tracker entry. Confirm the group manually and assert:

  ```python
  result = get_card_month(card_case.conn, card_case.society_id, "2026-04")
  allocation = result["allocations"][0]
  assert allocation["amount_paise"] == 30_000
  assert allocation["months"] == {"2026-03": 20_000, "2026-04": 10_000}
  assert allocation["review_status"] == "proposed"
  assert card_case.tracker_amount_paise() == 30_000
  ```

  Also test one unique same-amount charge/expense, duplicate candidates, an expense awaiting a statement, a charge absent from the tracker, duplicate use of a charge, over-allocation, and refresh after a human confirms or rejects a candidate. An unrelated March expense must not be silently combined or excluded.

- [ ] **Step 2: Verify failure.**

  Run: `backend/.venv/bin/pytest backend/tests/test_card_reconciliation.py -k 'purchase or allocation or pending' -v`

  Expected: FAIL because purchase groups and allocations do not exist.

- [ ] **Step 3: Implement matching and allocations.**

  Auto-link one-to-one only for exact amount, merchant evidence, date within seven days, and globally unique candidates in both directions. For grouped expenses, suggest eligible statement charges but require the auditor to select a set whose sum exactly equals the tracker amount; never pick an arbitrary equal-sum subset. Show unmatched statement fees and purchases and unrecorded tracker entries independently. Record proposed allocations by actual charge month; allow explicit confirmation with a note and reopening a confirmation. Unlinking a charge reopens any affected confirmed allocation. Review prior-FY allocation without automatically declaring the accounting period final.

  Mark purchases pending only when no supplied complete statement covers their transaction date; when a complete covering statement exists but no match does, mark unmatched. Preserve all decisions by stable source key and mark them stale if source evidence changes.

- [ ] **Step 4: Verify.**

  Run: `backend/.venv/bin/pytest backend/tests/test_card_reconciliation.py backend/tests/test_reconciler_and_controls.py -v`

  Expected: PASS with no duplicated tracker amounts or bank-expense entries.

- [ ] **Step 5: Commit the task if authorized.** Stage only its files and include the required Copilot co-author trailer.

### Task 4: Verify individual charge receipts

**Files:**
- Modify: `backend/rwa_audit/engine/card_reconciliation.py`, `backend/rwa_audit/engine/receipt_reviews.py`, `backend/rwa_audit/engine/controls.py`
- Test: `backend/tests/test_card_reconciliation.py`, `backend/tests/test_reconciler_and_controls.py`

**Interfaces:**
- Consumes: Task 3 purchase links and existing `vouchers` evidence.
- Produces: per-charge receipt status and `link_receipt`, `unlink_receipt`, and `reject_receipt_suggestion` decisions.

- [ ] **Step 1: Write failing receipt tests.**

  For a grouped expense with three charges and three separate synthetic vouchers, assert one strong uniquely matched receipt becomes `auto_verified`; two equally plausible receipts remain `suggested`; a locked or OCR-only voucher cannot be auto-verified. After human verification of two charges, leave one unlinked:

  ```python
  assert [p["receipt_status"] for p in purchases] == [
      "auto_verified", "human_verified", "unlinked"
  ]
  assert expense_receipt_status == "suggested"
  assert missing_receipt_count == 1
  ```

  Test uniqueness in both directions, a voucher already attached to another expense, a cross-month/prior-FY receipt inside the selected workspace, explicit undo and rejection, and no re-link on refresh after undo.

- [ ] **Step 2: Verify failure.**

  Run: `backend/.venv/bin/pytest backend/tests/test_card_reconciliation.py -k receipt -v`

  Expected: FAIL because per-charge receipt links are unavailable.

- [ ] **Step 3: Implement receipt evidence and controls.**

  Use the strong-match rule in Global Constraints against each charge, considering all eligible receipts within the selected workspace. Record `auto_verified` versus `human_verified`, evidence, and explicit rejections. Never reuse a receipt for two card charges; existing non-card shared-bill behavior stays unchanged. Allow manual link/unlink with workspace ownership checks. The aggregate tracker-entry receipt status is verified only if all its linked charges have verified receipts and the grouped charge allocation is complete; controls count the expense once while exposing the missing charge count.

- [ ] **Step 4: Verify.**

  Run: `backend/.venv/bin/pytest backend/tests/test_card_reconciliation.py backend/tests/test_reconciler_and_controls.py -v`

  Expected: PASS, including existing non-card receipt review tests.

- [ ] **Step 5: Commit the task if authorized.** Stage only its files and include the required Copilot co-author trailer.

### Task 5: Expose the cycle workbench and review actions

**Files:**
- Modify: `backend/rwa_audit/api/app.py`, `frontend/src/api/client.ts`, `frontend/src/pages/MonthlyAudit.tsx`
- Create: `frontend/src/components/CardReconciliation.tsx`
- Test: `backend/tests/test_api.py`, `frontend/tests/card_reconciliation.test.tsx`, `frontend/tests/api_client.test.ts`

**Interfaces:**
- Consumes: Tasks 2–4 `get_card_month` and `set_card_decision`.
- Produces: `GET /workspaces/{society_id}/months/{month_key}/card-reconciliation` returning `CardMonth`; `POST /workspaces/{society_id}/card-reconciliation/decisions` accepting `{action, target_id, linked_ids, note}` and returning the refreshed `CardMonth` for a required `month_key` in the request. Add matching TypeScript types and client methods.

- [ ] **Step 1: Write failing API and UI tests.**

  Add API tests for cross-workspace IDs (404), duplicate receipt or stale decision (409), invalid action (422), and successful undo followed by refresh. Add React tests asserting:

  ```tsx
  expect(screen.getByText("Original tracker amount")).toBeTruthy();
  expect(screen.getByText("Proposed allocation")).toBeTruthy();
  expect(screen.getByText("Automatically verified")).toBeTruthy();
  expect(screen.getByText("Receipt missing")).toBeTruthy();
  expect(screen.getByText("Statement pending")).toBeTruthy();
  ```

  Use synthetic three-charge fixtures; verify an ambiguous set has a review control rather than an automatic success indicator, and a failed mutation shows its error without changing the displayed saved decision.

- [ ] **Step 2: Verify failure.**

  Run: `backend/.venv/bin/pytest backend/tests/test_api.py -k card_reconciliation -v`

  Run: `npm --prefix frontend test -- --run tests/card_reconciliation.test.tsx tests/api_client.test.ts`

  Expected: FAIL because the endpoints and workbench are absent.

- [ ] **Step 3: Implement endpoints and UI.**

  Validate `month_key` against the workspace FY for the view, while allowing linked prior-FY charge evidence to appear within it. Apply mutations under `db_lock`, commit only after successful validation, and refresh the read model. Keep existing month-detail fields for compatibility; do not present `bank payments − calendar-month purchases` as an unpaid payable or proven cycle variance.

  Replace the existing credit-card summary within the **Credit Card, Cash & TDS** tab with a responsive workbench showing statement period/balance, payment evidence, each charge and receipt, original and proposed allocation, pending/unknown/review states, candidate selection, confirm, reject, and undo. Use existing receipt viewing and accessibility patterns; display explicit loading, empty, and error states.

- [ ] **Step 4: Verify.**

  Run: `backend/.venv/bin/pytest backend/tests/test_api.py -k card_reconciliation -v`

  Run: `npm --prefix frontend test -- --run tests/card_reconciliation.test.tsx tests/api_client.test.ts`

  Run: `npm --prefix frontend run build`

  Expected: PASS and a successful TypeScript production build.

- [ ] **Step 5: Commit the task if authorized.** Stage only its files and include the required Copilot co-author trailer.

### Task 6: Export the evidence and verify the journey

**Files:**
- Modify: `backend/rwa_audit/exporters/excel_pack.py`, `backend/rwa_audit/exporters/report_md.py`, `docs/USER_PLAYBOOK.md`
- Test: `backend/tests/test_stitcher_and_exporters.py`, `frontend/e2e/card-reconciliation.spec.ts`

**Interfaces:**
- Consumes: Task 2 `get_card_month` and Task 5 API/workbench.
- Produces: card bridge export and user guidance consistent with the UI.

- [ ] **Step 1: Write failing export and end-to-end tests.**

  In a synthetic FY fixture with a grouped 30,000-paise tracker entry, assert Excel and Markdown show the original amount, proposed 20,000/10,000 prior/current-month allocation, 25,000-paise statement due, matching bank payment, per-charge receipt statuses, and the distinction between proposed and confirmed. Assert an incomplete statement exports `unknown`, not zero or settled. Assert the settlement is not included a second time in expense totals.

  Add a real-sidecar Playwright journey: import a synthetic cross-month statement and receipts, resolve an ambiguous group, confirm one receipt, undo one link, refresh/reconcile, and verify decisions and pending items persist. Use no real personal data or production workspace.

- [ ] **Step 2: Verify failure.**

  Run: `backend/.venv/bin/pytest backend/tests/test_stitcher_and_exporters.py -k card -v`

  Run: `npm --prefix frontend run build && npm --prefix frontend run test:e2e -- e2e/card-reconciliation.spec.ts`

  Expected: FAIL because exports and the journey do not yet expose cycle evidence.

- [ ] **Step 3: Implement exports and documentation.**

  Generate both exports from the shared read model rather than reimplementing matching or labeling calendar-month differences as payables. Include statement completeness/issues, balance, bank evidence, original versus proposed/confirmed allocations, per-charge receipt status, missing/ambiguous evidence, and prior-FY disclosures. Update the playbook with import/unlock, review, undo, and limitations; do not include passwords or private sample data.

- [ ] **Step 4: Run focused regression checks.**

  Run: `backend/.venv/bin/pytest backend/tests/test_bills_scanner.py backend/tests/test_db_and_money.py backend/tests/test_card_reconciliation.py backend/tests/test_reconciler_and_controls.py backend/tests/test_api.py backend/tests/test_stitcher_and_exporters.py -v`

  Run: `npm --prefix frontend test -- --run tests/card_reconciliation.test.tsx tests/api_client.test.ts`

  Run: `npm --prefix frontend run build && npm --prefix frontend run test:e2e -- e2e/card-reconciliation.spec.ts`

  Expected: all targeted tests pass and the browser journey completes against the real sidecar.

- [ ] **Step 5: Commit the task if authorized.** Stage only its files and include the required Copilot co-author trailer.
