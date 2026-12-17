# User Playbook — RWA Statutory Audit Desktop App

**Who this guide is for:** Society Managers, Treasurers, Management Committee (MC) members, and Statutory Auditors preparing an Indian RWA / Cooperative Housing Society expense audit.

**What this app does:** Checks every rupee leaving your society's bank accounts against your Expense Tracker, flags any missed or unrecorded expenses, lets you inspect and link receipt photos/PDFs side-by-side, and exports an auditor-ready **8-tab Excel Audit Pack** and **Management-Letter Report** — **100% offline on your computer** with zero cloud uploads or AI API costs.

---

## Step 1: Install & Open the App

### On macOS
1. Double-click **`RWA Statutory Audit-1.0.0-arm64.dmg`**.
2. Drag **RWA Statutory Audit** into your **Applications** folder.
3. On first launch, **right-click** the app → click **Open** → confirm **Open**.
4. The app starts automatically in a few seconds — no setup or login required.

### On Windows
1. Double-click **`RWA Statutory Audit Setup 1.0.0.exe`** (one-click installer).
2. If Windows SmartScreen prompts on an unsigned build, click **More info → Run anyway**.
3. Open **RWA Statutory Audit** from your Desktop or Start Menu.

---

## Step 2: Prepare Your Local Audit Folder

Create one folder on your computer for the financial year (for example, `Sanvi_FY26_27`) and place your society's files inside it:

```text
Sanvi_FY26_27/
├── statements/                  # Bank statement PDFs (Corpus + Operating accounts)
│   ├── Statement_Corpus.pdf
│   └── Statement_Operating.pdf
├── register/                    # Your Expense Tracker (.xlsx or .csv exported from Google Sheets/Excel)
│   └── Expense_tracker_2026.xlsx
└── All Bills/                   # Monthly folders containing receipt photos & vendor PDFs
    ├── April/
    ├── May/
    ├── June/
    └── ...
```

> **Your original files are safe:** The app is strictly **read-only** on your PDFs, Excel files, and receipt photos. It never modifies or overwrites them.

---

## Step 3: Run Your First 1-Click Audit (Workspace Screen)

1. Enter your **Society / RWA Name** (e.g., `Sowparnika Sanvi Ph-1 Owners Association`).
2. Choose the **Financial Year** (e.g., `FY 2026-27`).
3. *(Optional)* Enter **Opening Cash (₹)** (petty cash in hand on 1st April) and **Approval Limit (₹)** (default `₹25,000` — any expense at or above this amount without an approver is flagged for MC sign-off).
4. Click **Browse** and select your local folder (`Sanvi_FY26_27`).
5. Click **Import, Verify & Reconcile All Months**.

### What to Check on the Result Card
- **Verified: ₹0.00 running-balance variance** — Confirms every single transaction row on both Corpus and Operating bank statements was read with zero arithmetic error.
- **If an amber "Action Required" box appears:** One or more PDFs (usually a Corporate Credit Card statement) is password-protected. Type the PDF password right there and click **Unlock & Re-Scan PDFs**.
- Click **Open Monthly Audit Workbench →**.

*(Next time you open the app, just click **Resume Audit** under **Resume Recent Society Audit** — no need to re-enter anything!)*

---

## Step 4: Review Month-by-Month (Monthly Audit Workbench)

Work sequentially from **Apr 2026 → Nov 2026** using the left **Audit Months** rail.

### Understanding the Month Rail Badges
- **Complete (Green):** All bank outflows matched and no open control findings.
- **`X gaps` (Red) + `₹ at risk`:** Bank outflows that have no matching entry in your Expense Tracker yet.
- **`X controls` (Amber):** All bank outflows matched, but RWA control checks (such as missing `Approved By` on payments ≥ ₹25,000) need review.

### The 5 Workbench Tabs

#### 1. Unrecorded Bank Debits *(Start Here!)*
Shows money that left the society's bank account but was **not found** in your Expense Tracker.
- **Search or Sort:** Click **Amount** to sort largest outflows first, or type a vendor name or rupee amount (e.g. `45000`) into the search box.
- **To resolve a row:** Click **Resolve**, pick the right reason, enter a short audit note, and click **Save Override** (or press `Esc` to cancel):
  - **Match to Register Entry:** Use when the expense *is* in your tracker (for example, with a slightly different date or vendor spelling) — pick the matching register row from the dropdown.
  - **Mark as Non-Expense Transfer:** Use for Fixed Deposits, refundable security deposits, or credit card top-ups that are not society expenses.
  - **Mark as Internal Transfer:** Use for transfers between your own Corpus and Operating bank accounts.
  - **Acknowledge for Treasurer Entry:** Flags it cleanly on the action list so the Treasurer enters the missed expense.
- **Made a mistake?** Go to the **Matched & Vouching** tab and click **Undo** on any Auditor Override row.

#### 2. Unmatched Register
Shows rows in your Expense Tracker that didn't match a 1-to-1 bank transfer:
- **Credit Card swipes** and **Cash expenses** are clearly labeled **Bridged** — they reconcile via the **Credit Card, Cash & TDS** tab rather than 1-to-1 bank transfers.
- Any other NEFT/IMPS/UPI row here may be a duplicate entry, a wrong amount, or a month-end timing difference (resolved automatically when you click **Export Pack**).

#### 3. Matched & Vouching *(Attach & Verify Receipts)*
Shows every matched **Bank Transaction ↔ Expense Register Entry** side-by-side (including Excel Row #, Vendor, Category, and any TDS deduction).
- Check **Missing Receipt only** to focus strictly on expenses still needing a bill.
- Click **Attach Bill** on a row → inspect the receipt on the right **Receipt Gallery & Viewer**:
  - Use **Zoom In / Out** and **Rotate 90°** for sideways phone photos.
  - Use the **← / →** arrow keys or the **Unlinked** filter to step through that month's bills quickly.
  - Click **Link to \<Vendor\>** to attach the receipt (`Voucher ID` is stamped automatically).
  - Click the **Unlink** icon anytime if you linked the wrong photo.

#### 4. Credit Card, Cash & TDS
Displays three Indian RWA statutory schedules for the selected month:
- **Credit Card Cut-Off Bridge:** Bank card bill payments vs. individual card swipes recorded in the tracker (prevents double-counting).
- **Petty Cash Imprest:** `Opening Cash + Bank Cash Withdrawals − Cash Expenses = Closing Cash`.
- **Statutory TDS Summary:** Contractor TDS deducted (1% / 2% / 10% under Sec 194C & 194J) vs. NSDL / government challans paid.

#### 5. Audit Controls
Lists standard Indian RWA statutory compliance flags:
- **Completeness:** Total unrecorded bank outflows for the month.
- **Fund Separation:** Routine operating expenses paid out of the **Corpus** account.
- **Approval Control:** Payments **≥ ₹25,000** (or your configured limit) with blank `Approved By`.
- **Double Counting:** Credit card bill payments mistakenly booked as expenses alongside individual card swipes.

---

## Step 5: Stitch & Export the Statutory Audit Pack

1. Click **3. Export Pack** in the top navigation bar (or **Stitch & Export Audit Pack →** at the bottom of the left rail).
2. Confirm the months checked (all FY months are selected by default).
3. Click **Stitch Period & Generate Statutory Audit Pack**.
   - The app automatically reconciles any untouched months and resolves cross-month timing differences (e.g., bank debit on 30 Apr booked on 01 May).
4. Review the **Management-Letter Report Preview** right inside the app, and click **Open Output Folder** (or **Download Excel Pack** / **Download Management Report**).

### What to Hand Over to Your Statutory Auditor
Inside `audit_output/consolidated/` you will find two ready-to-share files:
1. **`Statutory_Audit_Pack_<FY>.xlsx`** (8 formatted tabs):
   - `Executive Summary & Tie-Out` (Corpus & Operating balances verified to ₹0.00)
   - `Bank-to-Book Ledger` (every bank outflow with exact non-duplicated totals, register row#, and voucher code)
   - `Unrecorded Bank Outflows` (exact action list for the Treasurer)
   - `Unmatched Register Entries`
   - `Credit Card & Cut-Off Bridge`
   - `Petty Cash Roll-Forward`
   - `Voucher Index` (every receipt in `All Bills` with linked/orphan status)
   - `Audit Findings & Controls`
2. **`Statutory_Audit_Report_<FY>.md`** — Management-letter summary and Treasurer Pre-Audit Action Checklist.

---

## Pre-Audit Handover Checklist (Before Meeting the CA)
- [ ] Both Corpus and Operating bank statements show **Verified ₹0.00** variance.
- [ ] Every item in **Unrecorded Bank Outflows** has either been entered in the tracker or resolved with an Auditor Override note.
- [ ] Any **Fund Separation** findings (routine expenses paid from Corpus) have a documented MC explanation or reimbursement plan.
- [ ] High-value payments (**≥ ₹25,000**) have MC / Treasurer approval recorded.
- [ ] All monthly folders in `All Bills/` are packed alongside `Statutory_Audit_Pack_<FY>.xlsx` for the auditor's physical/visual inspection.
