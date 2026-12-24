# Auditor & AGM Pack, Licence, Branding Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans. Steps use checkbox syntax.

**Goal:** Give committees a signable year-end pack (income side, receipts & payments, income & expenditure, sign-off page) that is DRAFT-watermarked unless a per-society, per-FY licence key is entered, and brand the product with owner and support contact.

**Architecture:** New pure-Python modules (`branding`, `engine/income`, `exporters/statements`, `licensing`) feeding the existing Excel/Markdown exporters and FastAPI endpoints; React export page gains income review, statements preview and licence entry.

**Tech Stack:** FastAPI, SQLite, openpyxl, `cryptography` (Ed25519), React/TS, vitest, Playwright.

**Spec:** `docs/superpowers/specs/2026-12-24-auditor-agm-pack-and-licensing-design.md`

## Global Constraints
- Money is integer paise; format with `rwa_audit.money.format_inr`.
- Copyright line, verbatim: `© 2026 Uttam Kumar Barik · Support: uttamkb@gmail.com`.
- Free path never degraded: existing endpoints keep their response shape (only additive keys).
- Month scoping via `_require_in_scope_month`; tests use `backend/tests/helpers.py` (`seed_society`, `add_bank_txn`, `add_expense`, `findings_workspace`).
- Backend coverage floor stays 87 (`pytest backend/tests --cov=rwa_audit --cov-config=backend/pyproject.toml`).
- Private licence key is never committed.

## Review Focus
1. Credit narration matching no rule: operating account → MAINTENANCE, corpus account → CORPUS_FUND (Task 2).
2. Internal transfer between own accounts must not count as income on either leg (Task 3).
3. Month with no transactions or no expenses: statements return zeros, no crash (Task 3).
4. Licence key pasted with spaces/newlines still validates; society renamed after licensing reports a clear "name/year mismatch" (Task 5).
5. Out-of-FY month passed to statements/income endpoints is rejected like other endpoints (Tasks 2, 3).

---

### Task 1: Branding and contact
**Files:** Create `backend/rwa_audit/branding.py`, `backend/tests/test_branding.py`; modify `backend/rwa_audit/api/app.py`, `exporters/report_md.py`, `exporters/excel_pack.py`, `desktop/package.json`, `frontend/src/App.tsx`, `frontend/e2e/audit-journey.spec.ts`.
**Interfaces:** Produces `branding.COPYRIGHT_LINE`, `OWNER_NAME`, `SUPPORT_EMAIL`, `PRODUCT_NAME`; `GET /about` → `{product, version, owner, support_email, copyright}`.
- [ ] Tests (fail first): `test_about_endpoint_returns_owner_and_support`; `test_markdown_report_ends_with_copyright_line`; `test_excel_summary_sheet_contains_copyright_line` (scan `Executive Summary & Tie-Out` cells).
- [ ] Implement module and `/about`; append the line to the markdown report and as last row of the Executive Summary sheet.
- [ ] `desktop/package.json`: add `"author": {"name": "Uttam Kumar Barik", "email": "uttamkb@gmail.com"}` and `build.copyright` = `© 2026 Uttam Kumar Barik`.
- [ ] `App.tsx`: persistent footer with the copyright text and `mailto:uttamkb@gmail.com` link; add to the existing journey e2e: footer visible, link href is the mailto.
- [ ] Run backend tests, `npx tsc --noEmit`, `npm run build`, journey e2e. Commit.

### Task 2: Income classification
**Files:** Create `backend/rwa_audit/engine/income.py`, `backend/tests/test_income.py`; modify `db.py` (table), `api/app.py`.
**Interfaces:** Produces `CATEGORIES = ("MAINTENANCE","INTEREST","CORPUS_FUND","REFUND","TRANSFER","OTHER")`; `classify_credit(narration: str, fund_type: str) -> str`; `income_rows(conn, society_id, months) -> list[dict]` (keys `txn_id, content_key, txn_date, month_key, narration, amount_paise, category, source` where source is `AUTO|MANUAL`); `set_income_category(conn, society_id, txn_id, category) -> None` (ValueError on unknown category or non-credit txn); table `income_overrides(society_id, bank_content_key, category, UNIQUE(society_id, bank_content_key))`; `GET /workspaces/{id}/income?months=2026-04,2026-05`; `PUT /workspaces/{id}/income/{txn_id}` body `{category}`.
- [ ] Tests (fail first): parametrised `test_classify_credit` (interest narrations "INT.PD", "Interest credit" → INTEREST; "Refund"/"Reversal" → REFUND; hint used by `engine/transfers.py` → TRANSFER; unknown narration → MAINTENANCE for OPERATING and CORPUS_FUND for CORPUS); `test_override_wins_and_survives_reimport` (override keyed by content key); `test_set_category_rejects_unknown_and_debit`; `test_income_endpoint_rejects_out_of_scope_month` (400); `test_put_income_updates_category`.
- [ ] Implement; reuse the regex in `engine/transfers.py` (expose a public helper there rather than duplicating).
- [ ] Run suite. Commit.

### Task 3: Statements
**Files:** Create `backend/rwa_audit/exporters/statements.py`, `backend/tests/test_statements.py`; modify `api/app.py`.
**Interfaces:** Consumes Task 2 `income_rows`, `included_period_balances`. Produces `build_statements(conn, society_id, months) -> dict` with keys: `basis` ("Receipts & payments (cash) basis"), `receipts` (list of `{category, amount_paise}` excluding TRANSFER), `total_receipts_paise`, `payments` (list of `{category, amount_paise}` from `expense_entries` where `is_non_expense_transfer = 0`), `total_payments_paise`, `surplus_paise`, `accounts` (list of `{fund_type, account_no, opening_paise, closing_paise}`), `opening_total_paise`, `closing_total_paise`, `reconciling_difference_paise` (= `closing_total − (opening_total + receipts − payments)`), `fingerprint` (SHA-256 hex of canonical JSON of the other keys); `GET /workspaces/{id}/statements?months=` returns it.
- [ ] Tests (fail first): `test_receipts_exclude_internal_transfer_both_legs`; `test_payments_by_category_exclude_non_expense_transfers`; `test_reconciling_difference_is_exposed_not_hidden` (bank debit with no register row → non-zero difference equal to that debit); `test_empty_months_return_zeros`; `test_fingerprint_changes_when_amount_changes_and_is_stable_otherwise`; `test_statements_endpoint_rejects_out_of_scope_month`.
- [ ] Implement. Commit.

### Task 4: Pack integration and sign-off page
**Files:** Modify `exporters/excel_pack.py`, `exporters/report_md.py`, `api/app.py` (export response), tests in `backend/tests/test_statements.py`.
**Interfaces:** Consumes `build_statements`. Excel gains sheets `Receipts & Payments`, `Income & Expenditure`, `Sign-off`; markdown gains the same sections.
- [ ] Tests (fail first): `test_pack_has_statement_and_signoff_sheets`; `test_signoff_sheet_lists_signature_blocks` (Treasurer, Secretary, President, Statutory Auditor with membership no. and date lines); `test_signoff_shows_fingerprint_matching_statements`; `test_markdown_report_has_statements_and_fingerprint`; `test_signoff_reports_open_findings_and_bills_linked_counts`.
- [ ] Implement; sign-off also shows society, FY, months covered, generated date, bills linked/total, open findings by severity.
- [ ] Run suite. Commit.

### Task 5: Licence
**Files:** Create `backend/rwa_audit/licensing.py`, `scripts/issue_licence.py`, `backend/tests/test_licensing.py`; modify `db.py` (table `licences(society_id, fy, key, PRIMARY KEY(society_id, fy))`), `api/app.py`, exporters, `backend/pyproject.toml` (add `cryptography>=42`).
**Interfaces:** `normalize_society(name: str) -> str` (casefold, collapse whitespace); `issue_licence(private_key_pem: bytes, society_name: str, fy: str) -> str`; `verify_licence(key: str, society_name: str, fy: str, public_key: Ed25519PublicKey | None = None) -> tuple[bool, str]` (default embedded `PUBLIC_KEY_B64`); `GET /workspaces/{id}/licence` → `{licensed: bool, reason: str}`; `POST /workspaces/{id}/licence` body `{key}` → 200 or 400 with reason; export response gains `licensed: bool`; unlicensed markdown starts with `> DRAFT — UNLICENSED COPY. Enter a licence key to produce the signable pack.` and Excel Executive Summary and Sign-off sheets carry the same text in row 1.
- [ ] Generate the keypair outside the repo: private key to `~/.sanvi/licence_private.pem` (mode 600); embed the public key in `PUBLIC_KEY_B64`.
- [ ] Tests (fail first, using a keypair generated in the test): `test_roundtrip_valid`; `test_tampered_payload_rejected`; `test_wrong_society_or_fy_rejected_with_clear_reason`; `test_whitespace_and_newlines_in_key_tolerated`; `test_garbage_key_returns_false_without_raising`; `test_society_name_case_and_spacing_insensitive`; API: `test_export_is_draft_without_licence`, `test_export_is_clean_with_valid_licence` (monkeypatch the public key), `test_post_licence_rejects_bad_key_400`.
- [ ] `scripts/issue_licence.py --society "<name>" --fy "FY 2026-27" --key-file ~/.sanvi/licence_private.pem` prints the key; refuses to run if the key file is inside the repo.
- [ ] Run suite. Commit.

### Task 6: Frontend
**Files:** Modify `frontend/src/api/client.ts`, `frontend/src/pages/ConsolidatedExport.tsx`; create `frontend/src/lib/statements.ts` + `frontend/tests/statements.test.ts` (labels and totals helpers); extend `frontend/e2e/audit-journey.spec.ts`.
**Interfaces:** client methods `getIncome`, `setIncomeCategory`, `getStatements`, `getLicence`, `setLicence`; `incomeCategoryLabel(category: string): string`.
- [ ] vitest (fail first): labels for all six categories; unknown category falls back to the raw value.
- [ ] UI: "Auditor & AGM pack" panel with licence status badge (Licensed / DRAFT), key input + Apply, income review table (category select per credit, saves on change), statements preview (receipts & payments, income & expenditure, reconciling difference, fingerprint). Export result shows a DRAFT notice when `licensed` is false.
- [ ] e2e: after reconcile, open the export page, see the DRAFT badge, change one credit's category and see the receipts total move.
- [ ] `npx tsc --noEmit`, vitest, `npm run build`, Playwright. Commit.
