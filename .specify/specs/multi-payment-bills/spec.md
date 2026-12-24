# Multi-Payment Bills and Receipt Workbench

## Objective

Allow one receipt or bill to support multiple expense payments, including payments
recorded in different months, while keeping reconciliation results truthful and
making receipt inspection usable across the audit workflows.

## Constraints

- Monetary values remain integer paise end-to-end.
- Receipt links remain per expense entry and use existing reconciliation tiers
  and override persistence; do not introduce a new tier or schema migration.
- Imports keep source workspace files read-only, and repeated imports remain
  idempotent.
- Existing API response fields and desktop bridge contracts remain compatible.
- Core workflows continue to work offline.

## Functional requirements

1. Voucher-only links do not appear in the bank-matched results; the expense
   remains in the unmatched expense list with its voucher association.
2. Month detail includes vouchers linked to expenses in that month, including
   vouchers filed in another month, and reports each linked expense and the
   exact total allocated to the voucher.
3. Auditors can list vouchers across the selected financial year without
   changing the existing month-scoped API behavior.
4. Allocation status distinguishes unlinked, partial, complete, and over-linked
   bills. Unparsed bill totals do not create false partial-allocation warnings;
   a one-rupee tolerance is allowed.
5. A partially linked bill can be suggested for a matching second payment.
   Complete bills are not suggested, and split suggestions account for already
   linked rows, small rounding differences, and supported TDS deductions.
6. Allocation status is visible in relevant receipt and expense-table views.
   A bill is not presented as fully vouched when linked totals do not reconcile.
7. Images and PDFs use one receipt inspector with zoom, rotate, magnifier,
   full-window inspection, and optional opening in the operating-system viewer.
   PDF load failures remain visible and preserve the system-viewer option.
8. The audit workbench panes and receipt drawers can collapse, and user
   preferences persist without discarding audit state or scroll position.
9. Auditors can stage multiple expense rows and link one active receipt to them;
   sequential link failures identify the rows already linked.
10. Destructive link/fund-type actions are confirmed or recoverable, and help
    text explains multi-payment linking and receipt inspection.

## Acceptance criteria

- A receipt linked to two expenses in separate months is discoverable from both
  months and shows exact per-expense allocations.
- Unlinking one expense leaves all sibling links intact.
- Partial and over-allocation are visibly distinct from complete allocation.
- Rotation-aware magnification maps the pointer to the corresponding source
  image location at 0, 90, 180, and 270 degrees.
- Corrupt or password-protected PDFs show a clear error and retain the
  "Open in System Viewer" action.
- Backend tests, frontend unit tests, TypeScript/build checks, and applicable
  browser tests pass for the implemented scope.

## Delivery sequence

Implement and verify backend correctness and allocation data first, then pure
matching/allocation logic, receipt inspection, collapsible workbench behavior,
and multi-payment staging. Use the accompanying implementation plan as the
task-level source of truth and defer its explicitly optional Phase 6 items.

## Status

- **State:** Implemented and verified on `feat/multi-payment-bills` (`2026-12-24`).
- **Verification:** Backend `202 passed` (`90.37%` coverage), frontend `63` Vitest unit tests passed (`14` files), `tsc && vite build` passed, and all `9` Playwright E2E tests passed (including cross-month April/May PDF bill linking & inspection).
- **Plan:** `docs/superpowers/plans/2026-12-24-multi-payment-bills-and-receipt-inspector.md` (all implementation & test items checked off; commits deferred for review).
