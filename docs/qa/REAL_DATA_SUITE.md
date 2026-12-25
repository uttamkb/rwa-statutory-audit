# Real-data desktop suite

End-to-end tests that drive the Electron app the way an auditor does: picking a folder,
importing, reviewing months, vouching bills, signing approvals, exporting and restarting.
They run against a real society workspace, which this repository does not contain.

## Run

```bash
npm --prefix frontend run build                             # Electron loads frontend/dist
backend/.venv/bin/python desktop/scripts/build_sidecar.py   # if backend/ changed
npm --prefix frontend run test:sanvi
```

| Variable | Default | Purpose |
|---|---|---|
| `SANVI_AUDIT_SOURCE` | `~/Documents/SanviAudit` | Workspace to test. It is copied to a temp folder for every run and checked unchanged afterwards |
| `SANVI_AUDIT_EXPECTED` | `qa-private/sanvi/expected.json` | Expected figures and the bill-to-payment mapping for that workspace |
| `SANVI_CC_PDF_PASSWORD` | — | Card-statement password; the unlock case is skipped without it |
| `RWA_QA_PACKAGED_APP` | — | Path to a packaged app executable instead of the dev Electron shell |
| `SANVI_KEEP_COPY=1` | — | Keep the temp copy for inspection |

`qa-private/` is git-ignored. Expected values, results, the HTML report and the defect log stay
there because they contain society data.

The harness refuses to run if `frontend/dist` or the desktop sidecar is older than the source, so
results always describe the current code. Native folder and file dialogs are answered in the
Electron main process, so the UI and IPC path are still exercised.

## Cases

`april-journey.spec.ts` is one ordered session on the April data:

| ID | What a user does | What must be true |
|---|---|---|
| SAN-APR-001 | Launches the app | Empty workspace screen, import disabled |
| SAN-APR-002 | Names the society, picks FY, Browses to the folder, imports | Accounts, transactions, closing balances, ₹0.00 variance, expenses, bills, out-of-period counts, locked PDFs |
| SAN-APR-003 | Opens Monthly Audit | Every month with its gap and control badges |
| SAN-APR-004/005 | Opens April | Tie-out per account; no unrecorded debit; every bank debit matched |
| SAN-APR-006/008/009 | Reviews tabs | Unmatched rows are card swipes and petty cash; split payment is one row; card and cash bridges |
| SAN-APR-010 | Reads Audit Controls | Findings before review |
| SAN-APR-012/013/014 | Vouches bills: confirms good suggestions, replaces a wrong one, finds bills by search and corrects misread totals | Each payment shows Verified with the right bill; the replaced bill is released |
| SAN-APR-015/017 | Stages payments sharing one bill, links all, enters the bill total, confirms each | Every payment linked, fully allocated, no Shared Bill finding |
| SAN-APR-018 | Checks what is left | Only payments with no bill in the folder await review |
| SAN-APR-019 | Treasurer fills "Approved By" in the (copied) register; Refresh & Reconcile | Approval control cleared; verified bills keep their status |
| SAN-APR-020 | Unlocks the card statements | Locked-PDF finding cleared (needs the password) |
| SAN-APR-021 | Reviews April | Fully reconciled: no gaps, expected residual findings only |
| SAN-APR-023 | Exports the April pack | 100% outflows reconciled; workbook ledger, findings and voucher index agree with the app |
| SAN-APR-024 | Restarts the app and resumes | Review state and findings unchanged |
| SAN-APR-025 | — | Source folder and copied evidence files byte-for-byte unchanged |

`real-data-coverage.spec.ts` uses a fresh copy and checks the app against figures read directly
from the Excel register:

| ID | Coverage |
|---|---|
| SAN-COV-001/002 | Import; a re-scan adds nothing twice |
| SAN-COV-003/004 | Log Expense shows every FY row, per-month counts and totals, and every payee, as in Excel |
| SAN-COV-005 | Re-entering an imported bill is caught as a duplicate |
| SAN-COV-006/007 | Logging an expense with a bill files it in the right month folder, updates the combined register export, leaves the original register untouched, and can be deleted |
| SAN-COV-008 | Resolve an unrecorded debit with a mandatory note, then undo |
| SAN-COV-010/011 | Full-year pack and AGM insights agree with the month list and the register |
| SAN-COV-013/014 | Drive backup stays offline until configured; source unchanged |

Cases tagged `[DEF-…]` are regressions for defects this suite found.

`months.spec.ts` (SAN-MON) reviews every other FY month: per-account tie-out, unrecorded debits,
unmatched register, and audit controls, against values in the expected-state file.

`ui-controls.spec.ts` (SAN-UI) covers:
- "Pick Files Directly" import.
- The bill viewer on real PDFs and photos: zoom, fit, rotate, magnifier, full window, system viewer, `[` / `]` stepping, and the locked-PDF password prompt.
- Ledger search, filter and sort.
- Pane split, the collapsible month list, and 1024 px and 800 px windows.
- Licence rejection.
- Income re-categorisation.
- Pack, report and AGM downloads, and the Open Output Folder button.

## Desktop defect regressions (synthetic data)

```bash
npm --prefix frontend run test:defects
```

`e2e-defects/electron-known-defects.spec.ts` checks fixed desktop defects on generated data
in the Electron app: crash recovery, a second instance, a force-quit orphan engine, navigation
and local-API hardening, input validation and error messages. It is
kept out of `test:e2e` and `test:desktop` so CI scope is unchanged.

`test:desktop` prefers a packaged app left in `desktop/dist`. Rebuild or remove it after code
changes, or point `RWA_QA_PACKAGED_APP` at a fresh `--dir` build.

Both suites accept `RWA_QA_PACKAGED_APP` to run against a packaged build:

```bash
(cd desktop && npx electron-builder --mac --dir --publish never -c.directories.output=/tmp/rwa-pkg)
RWA_QA_PACKAGED_APP="/tmp/rwa-pkg/mac-arm64/RWA Statutory Audit.app/Contents/MacOS/RWA Statutory Audit" \
  npm --prefix frontend run test:sanvi
```
