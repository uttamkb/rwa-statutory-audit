# Expense-First Bill Finder Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans (or subagent-driven-development). Steps use `- [ ]` checkboxes.

**Goal:** When a manager selects an expense, the receipt viewer shows the likely bills first and lets them pick a bill by sight, so they stop paging through every bill.

**Architecture:** A pure ranking function in `receiptMatch.ts` (expense to bills, the reverse of the existing `suggestExpenses`). `ReceiptViewer` uses it for an auto-jump and a "Likely bills" shortlist, and the bottom strip gets image thumbnails. No backend change.

**Tech Stack:** React + TypeScript, vitest.

**Spec:** user request 2026-12-23 ("not pointing me to the correct bill, clicking next and next takes too long"); screenshot showed a photo bill with no readable amount.

## Global Constraints

- Money is integer paise. Ranking never auto-links; it only reorders and highlights.
- A bill with no readable text must stay reachable: thumbnails and the Unparsed badge cover it.

## Review Focus

- Bill with no OCR amount/vendor/text: not in the shortlist, still visible as a thumbnail with a "Not read" badge.
- Expense already has a bill (`focusVoucherId`): viewer shows that bill; no auto-jump.
- No candidate scores: no shortlist block, viewer unchanged.
- Already-linked bills are never shortlisted.
- Equal scores keep a stable order (by voucher id).

### Task 1: `rankVouchersForExpense` (lib)

**Files:** Modify `frontend/src/lib/receiptMatch.ts`; Test `frontend/tests/receipt_match.test.ts`

**Interfaces:** Produces `interface VoucherRank { voucher: any; score: number; reasons: string[] }` and `rankVouchersForExpense(expense: ExpenseCandidate, vouchers: any[], limit = 5): VoucherRank[]`. Scoring mirrors `suggestExpenses`: bill amount equals expense +60, within 1% +30, expense amount found in bill text +50; vendor words on bill (ocr_vendor, ocr_raw_text, file_name) up to +30; bill date within 20 days +10. Keep only score >= 30 with an amount or vendor signal; skip `is_linked` bills; sort by score desc then voucher id.

- [ ] Step 1: tests: amount-in-text bill outranks vendor-only; linked bill excluded; unreadable bill (no text) excluded; ties by id; limit respected; empty vouchers returns [].
- [ ] Step 2: `npx vitest run tests/receipt_match.test.ts` Expected: FAIL (not exported).
- [ ] Step 3: implement; Step 4: run, Expected PASS; Step 5: commit.

### Task 2: Viewer shortlist, auto-jump, thumbnails

**Files:** Modify `frontend/src/components/ReceiptViewer.tsx`

**Interfaces:** Consumes `rankVouchersForExpense`, `expenseCandidates`, `selectedExpense.id`, `focusVoucherId`.

- [ ] When `selectedExpense` changes and no `focusVoucherId`: find the candidate by id; if ranked[0] exists go to it; set filter to "unlinked" if it is "all".
- [ ] "Likely bills for {label}" block: up to 5 chips (voucher code, top reason); click goes to that bill. Hidden when empty.
- [ ] Bottom strip: replace pill with a 56px thumbnail (images via `api.voucherFileUrl`, `loading="lazy"`; PDF shows icon), voucher code caption, "Not read" badge when unparsed, existing linked check.
- [ ] Run `npx vitest run && npx tsc --noEmit && npm run build`; Playwright `e2e/audit-journey.spec.ts` still passes.
- [ ] Commit.
