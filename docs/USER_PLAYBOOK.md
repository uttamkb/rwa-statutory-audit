# RWA Statutory Audit — User Playbook

This visual guide is for society managers, treasurers, committee members, and statutory auditors. It follows the app from importing records to preparing the audit handover.

> **Privacy:** Bank statements and receipts are read locally and are not changed. The audit runs on this computer. Google Drive backup is optional; files are uploaded only if you configure Drive and start a sync.

## Install

The installers are not signed with a paid developer certificate, so your computer asks you to confirm once.

- **macOS:** open the `.dmg` and drag the app to **Applications**. Open it; macOS blocks it the first time. Go to **System Settings → Privacy & Security**, scroll down and click **Open Anyway**.
- **Windows:** run the `.exe`. If **Windows protected your PC** appears, click **More info → Run anyway**.

When the app first opens after a newly detected installation, choose:

- **Upgrade** to continue using the current audit database and Google Drive setup.
- **Fresh setup** to start with a separate, empty audit database. The previous database and Drive credentials stay in their existing app-data folder; they are not automatically imported into the fresh setup. Reconnect Drive if needed. Original workspace files are not changed.

The app remembers your choice for normal restarts. It detects a replacement installation using the app version and installed-file metadata; if a reinstall preserves all of that metadata, the choice may not reappear. Keep a separate backup of important audit data: the preserved previous data is not an independent backup, and the app does not yet provide a way to switch back to it.

After upgrading, open your audit and click **Reconcile All** once.

### Manually test new UI changes without rebuilding

With the backend virtualenv and frontend dependencies already installed, run one command from the repository root:

```bash
./dev.sh
```

This starts the backend and Vite, checks that both are ready, and opens `http://127.0.0.1:5173` in your browser. Frontend edits refresh automatically. Press **Ctrl+C** to stop both services; restart the command after backend edits. There is no installer build.

Development uses a separate database under `~/.rwa_audit-dev`, not the installed desktop app's data. Use synthetic input files or a copied workspace: import and export can create files inside the workspace you select. In the browser, enter the workspace path manually; native dialogs and installer/setup behavior still require Electron testing.

On macOS or Linux, use `./dev.sh --no-open` to leave the browser unopened. On Windows without Bash, use `node scripts/dev.mjs` instead. Set `RWA_DEV_DATA_DIR` to choose another development data folder. If port 8000 or 5173 is occupied, the launcher reports it without stopping the existing process.

### Build a local macOS installer

After manual verification, run this from the repository root on a Mac:

```bash
./build_mac.sh
```

The script builds the frontend, bundles the Python backend with offline OCR, smoke-tests the backend, packages a DMG, and verifies the app's ad-hoc signature. Development dependencies must already be installed, including the backend OCR and PyInstaller dependencies. It prefers `backend/.venv312` when available, otherwise `backend/.venv`, and matches the Electron architecture to that Python environment.

The resulting DMG is printed at the end and saved in a new `desktop/dist/local-mac-*` folder, preserving existing installers. Nothing is pushed or published. The app is not notarized; the macOS first-open instructions above still apply.

### Issue a licence as the owner

Generation belongs in a separate owner workflow; customers only apply the key
in **Export Pack → Auditor & AGM Pack → Apply key**. The
[owner workflow guide](LICENCE_OWNER_WORKFLOW.md) explains the manual GitHub
Action in a private owner repository, dedicated local signing runner, offline
delivery, and completely offline CLI fallback.

The public app repository does not issue keys. The original private key must
match existing installers; no automatic rotation, customer generation UI,
reinstall, re-import, or data migration is introduced.

## The screen flow

```text
Prepare files → 1. Workspace → 3. Monthly Audit → Review gaps and controls
                                             └── Attach bills manually
                                                   ↓
                                      4. Export Pack → Auditor handover

Optional: 2. Log Expense (record a new expense) · 5. Drive Backup (back up or restore)
```

Screenshots are from the app running with the current workspace. Account identifiers, invoice content, and money amounts are masked.

## 1. Prepare your files

Keep the files for one society and financial year together:

```text
Example_RWA_FY26_27/
├── statements/       Bank statement PDFs, CSVs, or Excel files
├── register/         Expense Tracker (.xlsx or .csv)
├── All Bills/        Receipt photos and PDFs inside month folders
└── audit_output/
    └── consolidated/ Generated audit exports
```

You do not need to create these folders yourself. When you open a workspace, the app creates any missing folders, including a month folder for every month in the selected financial year (for example, `All Bills/April 2026` through `All Bills/March 2027` for FY 2026-27). Existing files are not moved, and files saved at the workspace root are still detected. Receipts attached while logging expenses are filed under `All Bills/<Month YYYY>/`.

If your tracker is in Google Sheets, download it as Microsoft Excel (`.xlsx`) first. The app reads your original files without changing or moving them.

## 2. Open **1. Workspace** and import

On first use, enter the society name and financial year, choose the society folder, then click **Import, Verify & Reconcile All Months**. If your files are in different folders, choose **Pick Files Directly (3-Step)** instead.

![Workspace import screen showing the folder scan and import controls](user-guide-screenshots/01-workspace-import.png)

After import, check the result:

- **Verified ₹0.00** means each imported bank statement's running-balance arithmetic ties out. It does **not** mean every expense or receipt has been audited.
- If no bank statement was imported, or a statement has no verifiable running balance, the app warns that bank balances are not verified. You can still open the workbench to review available records.
- If a password-protected PDF is found, enter its password in the **Action Required** area and choose **Unlock & Re-Scan PDFs**. You can also continue and review the other records.
- New PDF passwords stay in memory only for the current app session; you must enter them again after restarting. The receipt inspector can also prompt for a password to preview a PDF locally.
- Older versions may have stored PDF passwords in plaintext. If the workbench reports saved passwords, you can explicitly remove the records for that audit. New Drive database backups omit them, but older local databases and backups may still contain them; removing records does not securely erase those copies.
- Click **Open Monthly Audit Workbench** to continue. Later, choose **Resume Audit** under **Resume Recent Society Audit**.
- Re-opening a folder keeps its saved society name, opening cash, and approval limit unless you type new values. If you pick a different financial year, the app asks before changing the saved audit.

## 3. Use **3. Monthly Audit** to review a month

Choose a month in the left **Audit Months** list. The labels are counts that tell you where to look:

| Month label | Meaning | Next action |
|---|---|---|
| **X gaps** and **₹ at risk** | X bank debits have no matching Expense Tracker entry. The amount is the total of those debits, not a confirmed loss. | Open **Unrecorded Bank Debits**. Record a missing expense or resolve the bank debit with an audit note. |
| **X controls** | X audit findings need review. A control is a finding, not necessarily a bank mismatch. | Open **Audit Controls** and read each finding and its evidence. |
| **Reconciled** | The month has been reconciled and no unrecorded bank debits or open control findings are currently listed. | Still review **Unmatched Register** and receipt vouching before export. |

For example, the January screenshot shows **1 control**. Open **Audit Controls** to see the finding. In this example it is an approval check; another month may show a different finding.

![January selected, with the control count and finding visible](user-guide-screenshots/02-monthly-controls-jan.png)

### The five month tabs

- **Unrecorded Bank Debits:** A bank debit has no matching tracker entry. Click **Resolve** to link an existing register row, mark a non-expense/internal transfer, or acknowledge the item for Treasurer entry. Add the requested audit note before saving. A **Possible split payment** line lists same-payee rows that almost add up to the debit; nothing is linked until you check it. Linking a row of a different amount needs a second **Save Override**.
- **Unmatched Register:** A tracker entry has no matching bank debit in this month. Cash or credit-card expenses and month-end timing can explain some entries; review them rather than assuming they are errors.
- **Matched & Vouching:** The bank debit has been matched to a tracker entry. Receipt review is separate: **Suggested · Needs review** is an automatic link, **Verified** means a person confirmed that expense and receipt, and an unlinked expense still needs a receipt.
- **Credit Card, Cash & TDS:** Review card statement cycles, purchases, receipts and settlements separately, as well as petty-cash and TDS summaries.
- **Audit Controls:** Review findings such as missing approver details, fund separation, unrecorded outflows, a negative petty-cash balance, missing receipts, or a **Shared Bill** whose total is unknown or smaller than the payments linked to it.

Payments that clear the bank in the following month (within 7 days) are paired automatically.

Select a month, then click **Refresh & Reconcile [Month Year]** after adding or changing source files in the workspace folder. This scans and imports files across the workspace, then reruns the selected month's main reconciliation. It also recomputes cross-month pairings and controls for previously reconciled months, so results in other months can change. **Reconcile Imported Data** skips the file scan but has the same cross-month effects. If you use **Pick Files Directly**, refresh those sources from Workspace before using the month action. **Reconcile All** at the top of the month list reruns every month's main reconciliation against the data already imported. Saved auditor overrides and bill links are preserved.

Use **Alt + Shift + Left/Right Arrow** (Option instead of Alt on Mac) to move between months when you are not typing or using a dialog. In the matched and unmatched views, the visible **View layout** controls offer table and receipt-pane arrangements; the choice is remembered.

Use **Light** or **Dark** in the top toolbar to change the app's appearance. Your choice is remembered on this device.

### Review a credit-card cycle

Put card statement PDFs and individual purchase receipts under the workspace's `All Bills` month folders, then import or refresh. Unlock protected PDFs using the Workspace password prompt. The statement period is read from the statement, not inferred from its folder. Some issuer layouts may not be recognized: incomplete, locked, unbalanced, or unreadable evidence stays unknown or requires review.

In **Credit Card, Cash & TDS**, check each cycle's printed totals and linked bank payment. A card payment is a settlement, not another expense. Unmatched, partial, ambiguous, or missing payment evidence is not proof of non-payment. Use **Record unpaid** only after reviewing the evidence and entering an as-of date and explanation.

Select charges and a tracker entry to link a grouped purchase; the selected charges must equal the original tracker amount. Review the proposed transaction-month allocation and enter a note before confirming it. The allocation does not alter the tracker or post an accounting adjustment; prior-year treatment still needs auditor judgment.

Inspect and verify a separate receipt for each charge. **Automatically verified** requires a unique strong match against amount, vendor and date supplied together in one manual correction; OCR, PDF extraction and partial corrections alone remain suggestions. You can always inspect and verify a receipt yourself. Reject or restore suggestions, or undo links when needed. Changed evidence is marked stale and must be reviewed again. A statement is not a purchase receipt.

## 4. Find and attach a bill

The bill step is manual when the app has not found a confident match. It does not mean the bank-to-tracker match failed.

1. In **Matched & Vouching**, click **Missing Receipt only** to narrow the list.
2. Click **Attach Bill** on the expense you are checking. The row becomes **Selected** and the Receipt Gallery opens beside it.
3. Use **Unlinked** to hide bills already attached elsewhere. In **Find bill...**, search a filename, invoice number, voucher code, or the amount read by OCR. An OCR amount is a search hint, not proof that the receipt belongs to this expense.
4. Inspect the preview. Use **← / →** or the arrow buttons to browse, and zoom or rotate images if needed. **All** shows linked and unlinked bills.
5. If the suggested bill is correct, select the expense, inspect the bill, then choose **Confirm receipt**. Otherwise choose the correct bill and click **Link to [expense]**, or use **Unlink**. Browsing alone does not confirm a link.

After linking, the selected row immediately offers **View / Change Bill** while keeping its selection highlight. In the gallery, likely expenses for the displayed bill appear above the receipt preview; suggestions still require your review before linking.

OCR amounts are estimates. Use **Re-read OCR** to retry a receipt explicitly, or enter the printed amount, vendor, and date manually. A manual correction does not confirm the receipt link. If OCR is unavailable or the amount is uncertain, inspect the original and enter the details yourself.

One receipt can cover multiple payments. Review each expense separately: confirming or unlinking one does not verify the others. A fully allocated receipt is not necessarily verified. The export remains available with pending receipt reviews disclosed. A **Shared Bill** finding stays in Audit Controls and the audit pack until the bill's total covers all its payments (enter the printed total if it was not read) or the unsupported payment is unlinked.

To link several payments, select their **Stage** checkboxes in the matched or unmatched register, even across months in the same financial year. Select the bill in the Receipt Gallery and choose **Link bill to all**, or inspect a **One bill, several payments** suggestion and choose **Link all**. These links remain unconfirmed until you inspect and confirm each payment separately. Existing links to a different bill are not replaced in a group action; unlink or review them first. If only some links succeed, the message identifies the failure so you can review and retry. A possible TDS or other difference is a suggestion, not a recorded deduction.

![Matched expenses beside the receipt gallery, with manual linking controls](user-guide-screenshots/03-match-and-link.png)

If no amount appears in the receipt search, OCR may not have read that file. Switch between **All** and **Unlinked**, browse the bill tiles, and inspect the previews. You make the final choice.

## 5. Optional: record a new expense in **2. Log Expense**

Use this screen to record an expense. Enter the date, amount, vendor, category, and payment details; attach its receipt if available; then click **Save Expense**. The app commits the entry to its local SQLite database first, then refreshes an app-managed Excel register at `audit_output/consolidated/Expense_tracker_<FY>_AppExport.xlsx`. The original imported tracker remains unchanged. If the workbook cannot be refreshed, the expense remains saved in SQLite; fix the file or folder issue and click **Retry tracker update**.

For an advance, select **Advance payment** and enter the **Agreed total (₹)**. The amount is the payment actually made; the agreed total is the contract amount and cannot be less than that payment. You can correct the agreed total or remove the advance designation when editing the expense.

**Download App-Managed Excel Register (.xlsx)** downloads the current app-managed workbook. Daily saves refresh this workbook automatically.

![Daily Expense Logger showing its entry form and receipt attachment control](user-guide-screenshots/05-log-expense.png)

## 6. Generate the handover in **4. Export Pack**

Select the months to include (all available months are selected by default), then click **Stitch Period & Generate Statutory Audit Pack** below the month selector. Stitching rechecks months and handles eligible cross-month timing differences. Review any remaining unrecorded outflows before sharing the files.

![Export screen showing month selection and the generate button](user-guide-screenshots/04-export-pack.png)

The generated handover contains an eight-tab Excel Audit Pack and a Management-Letter Report. The workbook includes the summary, bank-to-book ledger, exceptions, card/cash schedules, voucher index, and audit findings. Use **Download Excel Pack**, **Download Management Report**, or **Open Output Folder**.

For a General Body Meeting, choose **Generate AGM insights** in the same screen. It creates a category-wise actual-spend view, a run-rate projection for the financial year, monthly register coverage, and practical review ideas in an Excel workbook and Markdown report. The projection is based on expenses entered so far; it is not an approved budget and does not assume future contracts, inflation, seasonality, or missing entries. Review the confidence and coverage, then confirm annual contracts, statutory work, planned replacements, and reserves before proposing a budget. Suggestions include service-quality and safety guardrails.

## Button guide

Background actions such as importing, reconciling, saving an expense, linking a receipt, exporting, and Drive backup/restore show a spinner and an action-specific progress label. The active button is disabled until its request and required refresh finish, so do not click it repeatedly. Existing success messages or errors appear when the action finishes; after an error, correct the issue and retry. Workspace import labels also show the current phase. If your system prefers reduced motion, the spinner stays still and the progress text remains visible.

| Button | What it does |
|---|---|
| **1. Workspace** | Open, import, or resume a society workspace. |
| **2. Log Expense** | Record a new expense and optionally attach its receipt. |
| **3. Monthly Audit** | Review month-by-month matching, bills, and findings. |
| **4. Export Pack** | Choose months for the auditor handover or generate AGM budget and expense insights. |
| **5. Drive Backup** | Configure optional Google Drive backup or restore. |
| **? Quick Guide** | Open short in-app help. |

## Before handing files to your auditor

- Confirm bank statements show **Verified ₹0.00**.
- Review every **Unrecorded Bank Debit** and decide whether to enter, resolve, or document it.
- Read every **Audit Control** finding and gather approval or committee evidence where needed.
- Review **Unmatched Register** entries; not all unmatched entries are bank-payment errors.
- Inspect and confirm suggested receipts, and attach receipts to unlinked expenses. Review each payment separately when a receipt is shared.
- Include the Excel pack, Management-Letter Report, and the original source bills requested by your auditor.
