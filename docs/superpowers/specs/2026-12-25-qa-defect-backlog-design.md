# QA defect backlog — design

## Intent

The audit pack and the reconciliation screens must be right and safe enough for a society
treasurer to rely on. Desktop QA logged 11 real-data defects (DEF-SAN-001…011) and 10 desktop
defects (QA-SYN-01…10). Fix all of them, each pinned by a test.

## Goals

- Receipts & Payments counts resident maintenance as income.
- Manual audit decisions (shared-bill links, financial year) are never lost or changed silently.
- Reconciliation results are the same whether reached by Reconcile All, a single month or Export.
- The desktop app fails with a readable message and recovers from an engine crash.

## Non-goals

- Supplying missing bills, approvals or card-statement passwords; these need people.
- Fuzzy auto-matching. A near miss produces a hint, never a link.
- Windows installer signing, live Drive testing, UI redesign.

## Constraints

- Money is integer paise. Source files are read-only inputs.
- Existing audit databases keep working; no schema change.
- The repository is public: no society data in code, tests or docs.

## Approaches

| Approach | Trade-off |
|---|---|
| **Phased root-cause fixes with a regression test each (chosen)** | Small, reviewable changes; existing behaviour stays put |
| Patch symptoms one by one in the UI | Fast, but the engine would still produce wrong statements |
| Rewrite the reconciliation engine | Removes some shared-state risk, but high risk to audit data for no needed feature |

## Decisions

| ID | Decision |
|---|---|
| DEF-SAN-001 | A credit is a transfer only if the reconciler paired it, or the narration says self/internal transfer, names another own account number, or is `INF/INFT` mentioning "corpus" |
| DEF-SAN-002 | A petty-cash bank debit links to the same-amount petty-cash register row within 3 days; no receipt is demanded for that pair |
| DEF-SAN-003 | Among equal bills prefer the one dated nearest on or before the payment |
| DEF-SAN-004 | Group linking saves a manual link for every staged payment, including already suggested ones; it keeps a matching verification |
| DEF-SAN-005 | Re-opening a saved folder with another FY needs explicit confirmation in the app |
| DEF-SAN-006 | Months with no bank or register rows are left out of the exported period |
| DEF-SAN-007 | Cross-month timing pairs are applied after every reconciliation, not only at export |
| DEF-SAN-008 | An unrecorded debit shows a hint when same-vendor rows sum to within 2% of it |
| DEF-SAN-009 | "lift", "STP", "WTP" do not make routine maintenance (AMC, servicing) capital spending |
| DEF-SAN-010 | Matching a register row of another amount needs a second, explicit Save |
| DEF-SAN-011 | A grouped split row shows the bank payment |
| QA-SYN-01 | The app restarts a crashed engine on the same port and reloads, at most 3 times |
| QA-SYN-02 | The Approval Control button opens the tab(s) that hold the flagged rows |
| QA-SYN-03/04 | File and database errors return readable messages; a moved workspace folder is reported, never recreated |
| QA-SYN-05 | A negative petty-cash closing balance is a High finding |
| QA-SYN-06 | One app instance per data folder |
| QA-SYN-07 | The engine accepts only loopback `Host` headers and loopback origins on writes |
| QA-SYN-08 | Navigation is compared by origin |
| QA-SYN-09 | The engine exits when the app's pipe to it closes |
| QA-SYN-10 | Entered amounts are plain decimals up to ₹100 crore |

## Left to the builder

Wording of messages, internal helper names and test fixtures.
