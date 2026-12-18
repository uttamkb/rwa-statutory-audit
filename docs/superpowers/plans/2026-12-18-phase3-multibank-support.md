# Phase 3 Implementation Plan: Multi-Bank Support (HDFC, SBI, Universal CSV/Excel + 1-Click Fund Toggle)

> **For agentic workers:** Execute task-by-task via strict TDD (`superpowers:executing-plans`), committing after each green task and running a fresh whole-branch code review + verification gate at the end.

**Goal:** Expand the RWA Statutory Audit Desktop App from ICICI-only PDFs to **every Indian bank** via a hybrid pluggable architecture: (1) dedicated PDF parsers for **ICICI, HDFC, and SBI**, (2) a **Universal Bank CSV/Excel parser** (`.csv`/`.xlsx`) handling split Debit/Credit, single Amount + Dr/Cr, and reverse-chronological statements with 0-paise running-balance proof, (3) a **1-Time Column Mapper** persisted in SQLite for unusual bank CSVs, and (4) a **1-Click `OPERATING` ↔ `CORPUS` fund toggle** on bank account cards.

**Architecture:** Extends the existing pluggable `BankParser` ABC (`parsers/base.py`) with a unified `ParserRegistry` (`parsers/registry.py`), shared 0-paise verifier (`parsers/balance_check.py`), `bank_csv_profiles` SQLite table (`db.py`), smart header-based spreadsheet classification (`statements/` vs `register/`), and non-intrusive React UI controls in `WorkspaceHome.tsx` and `MonthlyAudit.tsx`.

**Global Constraints:**
- Zero AI tokens, zero cloud APIs, 100% local & deterministic.
- Exact integer-paise / `Decimal` currency math everywhere (`to_paise` / `from_paise`).
- Strict 0-paise running-balance verification whenever a Balance column is present (auto-handling reverse-chronological bank exports).
- Never misclassify a Bank Statement `.xlsx`/`.csv` as an Expense Tracker (or vice versa).

## Review Focus
1. **Reverse-chronological & single-Amount+Dr/Cr bank CSVs** — verifying 0-paise proof works identically whether rows run oldest-first or newest-first, and whether Debit/Credit are split or combined with a `Dr/Cr` indicator (Task 1 & 3).
2. **Smart Bank Statement vs Expense Tracker spreadsheet disambiguation** — root-folder `.xlsx`/`.csv` bank statements never pollute `expense_entries`, and expense trackers never fail as bank statements (Task 1 & 4).
3. **1-Time Custom Column Mapping persistence** — mapping an unrecognized bank CSV once saves its header signature in `bank_csv_profiles` so re-importing works automatically without prompting again (Task 3, 4 & 5).
4. **1-Click `OPERATING` ↔ `CORPUS` toggle recalculates Fund Separation findings** — toggling an account's fund type immediately updates SQLite and refreshes `audit_findings` for all months (Task 4 & 5).

---

### Task 1: Shared 0-Paise Balance Verifier, `bank_csv_profiles` Table, & `ParserRegistry`
- Create `backend/rwa_audit/parsers/balance_check.py` (`verify_running_balances` with chronological & reverse-chronological auto-detection)
- Update `backend/rwa_audit/db.py` (add `bank_csv_profiles` table)
- Create `backend/rwa_audit/parsers/registry.py` (`is_bank_statement_spreadsheet`, `import_any_bank_statement`, `upsert_bank_statement_result`)
- Test: `backend/tests/test_multibank_registry.py`

### Task 2: Dedicated HDFC Bank & SBI PDF Parsers
- Create `backend/rwa_audit/parsers/hdfc_bank.py` (`HdfcBankParser`)
- Create `backend/rwa_audit/parsers/sbi_bank.py` (`SbiBankParser`)
- Register in `backend/rwa_audit/parsers/registry.py`
- Test: `backend/tests/test_hdfc_and_sbi_parsers.py`

### Task 3: Universal Bank CSV / Excel Parser (`generic_bank_tabular.py`)
- Create `backend/rwa_audit/parsers/generic_bank_tabular.py` (`GenericBankTabularParser`, `UnrecognizedBankFormatError`, `inspect_bank_tabular_file`)
- Supports `.csv`/`.xlsx`, preamble skipping, split Debit/Credit or single Amount+Dr/Cr, newest-first reversal, bank/account extraction, and saved `bank_csv_profiles`
- Test: `backend/tests/test_generic_bank_tabular.py`

### Task 4: FastAPI Multi-Bank Detection, Import, Column-Mapping & Fund-Type Endpoints
- Modify `backend/rwa_audit/api/app.py`:
  - Smart `.xlsx`/`.csv` detection in `_detect_workspace_files`
  - `POST /workspaces/{id}/import` supports multi-bank PDFs + CSV/Excel + returns `unmapped_bank_files`
  - `POST /workspaces/{id}/bank-csv-profiles` saves custom 1-time mapping
  - `POST /workspaces/{id}/accounts/{account_id}/fund-type` re-runs `run_rwa_controls` across months
- Test: `backend/tests/test_multibank_api.py`

### Task 5: Frontend Multi-Bank UI, 1-Time Column Mapper & 1-Click Fund Toggle
- Modify `frontend/src/api/client.ts`, `frontend/src/pages/WorkspaceHome.tsx`, `frontend/src/pages/MonthlyAudit.tsx`
- Verify `npm --prefix frontend test -- --run && npm --prefix frontend run build`

### Task 6: Playwright E2E, Updated PDF User Manual, Rebuilt Sidecar + `.dmg`, & Final Whole-Branch Code Review
- Extend `frontend/e2e/audit-journey.spec.ts` or add multi-bank CSV + fund toggle assertions
- Update `docs/RWA_Statutory_Audit_User_Manual.html` & re-render `.pdf`
- Rebuild PyInstaller sidecar + macOS `.dmg` + smoke-test `.app`
- Dispatch fresh `pro` whole-branch code review (`main..HEAD`), fix any Critical/Important findings, and run full fresh verification.
