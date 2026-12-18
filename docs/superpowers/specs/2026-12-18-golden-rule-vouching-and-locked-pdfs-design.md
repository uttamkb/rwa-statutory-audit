# Short Design: Golden Rule Audit Flow, Receipt Auto-Matching & Locked CC PDF Reporting

**Date:** 2026-12-18  
**Size:** Small change

## 1. Intent & Why
RWA Treasurers and Statutory Auditors follow a simple Golden Rule:
1. Every bank debit must match an Expense Tracker row (**Green — Reconciled**).
2. Every reconciled expense should have a supporting bill in `All Bills/<Month>/` (**100% Green — Reconciled & Receipt Verified**). If a bill cannot be matched automatically (e.g., unnamed `photo_*.jpg` camera shots), it must not block the audit—just flag it as **"Receipt to be verified manually & approved"**.
3. Password-locked Corporate Credit Card PDFs inside `All Bills/` are not showstoppers because individual card purchases are already logged in the Expense Tracker with vendor bills in `All Bills/`; they should simply be flagged in the Final Audit Report.

## 2. Goals, Non-Goals & Constraints
- **Goals:** Deterministic offline receipt auto-matching for readable PDFs/named files; clear 2-stage Golden Rule statuses (`100% Green` vs `Receipt to be verified manually & approved`) across UI, Excel Pack, and Markdown Report; non-intrusive handling + final-report flagging of locked PDFs; `scripts/release-build.sh` reserved strictly for explicit `"let's release"` confirmation.
- **Non-Goals / Anti-Goals:** No cloud/LLM calls; no offline OCR on `photo_*.jpg`; zero false-positive receipt links on generic `photo_<digits>.jpg` filenames; **no desktop installer builds during development**.
- **Constraints:** Preserve all manual `EXPENSE_VOUCHER` overrides across re-imports and re-reconciliations; keep integer-paise precision.

## 3. Approaches Considered
- **Option A (Chosen):** Deterministic auto-match on unlocked digital PDFs (`ocr_invoice_no`, `ocr_amount_paise`, `ocr_raw_text`) and descriptive filenames; leave generic `photo_*.jpg` unlinked unless manually attached, and flag all unlinked expenses as `"Receipt to be verified manually & approved"`. *Fast, 0% false matches, ₹0 cost.*
- **Option B (Rejected):** Offline local OCR on `photo_*.jpg` during import. *Adds 20–30s import latency and OCR noise on handwritten Indian bills.*

## 4. Design Summary
1. **Receipt Auto-Matcher (`backend/rwa_audit/engine/reconciler.py`):**
   - After Bank↔Tracker matching (and before re-applying manual `EXPENSE_VOUCHER` overrides, so human links always take priority), match unlinked month expenses (including CC/Cash register rows) 1-to-1 against unlinked unlocked month vouchers (`ocr_confidence != 'PASSWORD_REQUIRED'`):
     1. Exact `receipt_no` ↔ `ocr_invoice_no` or normalized filename match (≥ 3 alphanumerics).
     2. Exact `amount_paise == ocr_amount_paise` (> 0) with vendor/description token overlap in `ocr_raw_text`/`file_name` (or unique exact amount in that month).
     3. Unique vendor token match in descriptive `file_name` (excluding generic `photo_*`, `img_*`, `whatsapp*`, `scanned*` names) when `ocr_amount_paise` is 0 or equal.
2. **Controls & Final Report Flags (`controls.py`, `excel_pack.py`, `report_md.py`):**
   - **`controls.py`:**
     - Add `Manual Verification` finding (`Medium`) when a month has `PASSWORD_REQUIRED` PDFs in `All Bills/`, listing the filenames and noting that individual card swipes are verified via the Expense Tracker & monthly bills.
     - Add `Receipt Verification` finding (`Low` / `Advisory`) summarizing reconciled expenses in that month whose receipt is not yet linked: *"N reconciled expense(s) require receipt to be verified manually & approved"*.
   - **`excel_pack.py`:**
     - Tab 2 (`Bank-to-Book Ledger`): add/populate a clear **`Audit Status`** column (`100% GREEN (Reconciled + Receipt Linked)`, `GREEN (Reconciled — Receipt to Verify Manually & Approve)`, `UNRECORDED BANK OUTFLOW`, or transfer/bridge status).
     - Tab 7 (`Voucher Index`): label `PASSWORD_REQUIRED` rows as `LOCKED PDF — VERIFY MANUALLY`.
   - **`report_md.py`:**
     - Expand **Reconciliation Completeness** into the **Golden Rule Summary**:
       - `100% Green (Bank + Tracker + Receipt Linked)` count & ₹
       - `Reconciled — Receipt to Verify Manually & Approve` count & ₹
       - `Locked Corporate CC / Encrypted PDFs Flagged for Manual Check` count & filenames
       - `Unrecorded Bank Outflows` count & ₹
3. **UI Streamlining (`WorkspaceHome.tsx` & `MonthlyAudit.tsx`):**
   - `WorkspaceHome.tsx`: Replace the expanded password form with a compact 1-line note (*"N encrypted PDF(s) in `All Bills/` flagged in the Final Audit Report for manual check"*) plus a collapsed *"Unlock with password (optional)"* toggle.
   - `MonthlyAudit.tsx` (Matched & Vouching tab): Show **`100% Green · Receipt Linked`** badge when `voucher_id` is set, and **`Reconciled · Verify Receipt Manually`** badge (with `Attach Bill` button still available) when `voucher_id` is null.
4. **On-Demand Release Script (`scripts/release-build.sh`):**
   - Standalone script (never run automatically during dev) that builds macOS `.dmg` + pushes/triggers & downloads the Windows `.exe` only when the user says `"let's release"`.
