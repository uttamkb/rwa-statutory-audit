/**
 * SAN-APR: one auditor's session on the real April data, driven through the desktop UI.
 * Steps run in order on one app + one temp copy. Expected values: qa-private/sanvi/expected.json.
 * `test.fail` marks a logged open defect; it turns red when the defect is fixed (drop the marker).
 */
import { test, expect, type Page } from "@playwright/test";
import fs from "node:fs";
import path from "node:path";
import {
  answerNextDialog, closeDesktop, approveRegister, CARD_PDF_PASSWORD, copyWorkspace, entryStatus, evidence, launchDesktop,
  loadExpected, matchedEntry, openMonth, openTab, readWorkbook, selectExpense, setBillTotal, showBill,
  snapshot, SOURCE_DIR, viewer, waitIdle, type DesktopApp,
} from "./harness";

const X = loadExpected();
const A = X.april;
test.describe.configure({ mode: "serial" });

let desk: DesktopApp;
let page: Page;
let root: string;
let ws: string;
let userData: string;
let sourceBefore: Record<string, string>;

test.beforeAll(async () => {
  sourceBefore = snapshot(SOURCE_DIR);
  ({ root, ws } = copyWorkspace());
  userData = path.join(root, "userData");
  fs.mkdirSync(userData);
  desk = await launchDesktop(userData);
  page = desk.page;
});

test.afterAll(async () => {
  await closeDesktop(desk);
  if (process.env.SANVI_KEEP_COPY !== "1") fs.rmSync(root, { recursive: true, force: true });
});

const mainText = async () => (await page.locator("main").innerText()).replace(/\s+/g, " ");
const society = async () => (await desk.api("/workspaces")).workspaces[0];
const april = async () => desk.api(`/workspaces/${(await society()).id}/months/${A.monthKey}`);
const findingAreas = async () => (await april()).findings.map((f: any) => f.area).sort();

async function verifyBill(row: number, bill: string, billTotal?: string) {
  await openTab(page, /Matched & Vouching/);
  await selectExpense(page, row);
  await showBill(page, bill);
  if (billTotal) {
    await setBillTotal(page, billTotal);
    await openTab(page, /Matched & Vouching/);
    await selectExpense(page, row);
    await showBill(page, bill);
  }
  const v = viewer(page);
  const confirm = v.getByRole("button", { name: "Confirm receipt" });
  if (await confirm.isVisible()) await confirm.click();
  else await v.getByRole("button", { name: /^Link to / }).first().click();
  await waitIdle(page);
  await expect.poll(() => entryStatus(page, row), { message: `Row #${row} verified with ${bill}` })
    .toContain(`Verified · ${bill}`);
}

test("SAN-APR-001 first launch shows an empty workspace screen", async ({}, info) => {
  await expect(page.getByRole("heading", { name: "Society Audit Workspace" })).toBeVisible();
  await expect(page.getByRole("button", { name: "3. Monthly Audit" })).toHaveCount(0);
  await expect(page.getByRole("button", { name: /Import, Verify & Reconcile All Months/ })).toBeDisabled();
  await evidence(page, info, "001-first-launch");
});

test("SAN-APR-002 import the society folder chosen with Browse", async ({}, info) => {
  test.setTimeout(900_000);
  await page.getByLabel("Society / RWA Name").fill(X.society);
  await page.getByLabel("Financial Year").selectOption(X.financialYear);
  await answerNextDialog(desk.app, [ws]);
  await page.getByRole("button", { name: /Browse/ }).click();
  await expect(page.getByLabel("Local Workspace Folder Path")).toHaveValue(ws);
  await page.getByRole("button", { name: /Import, Verify & Reconcile All Months/ }).click();
  await expect(page.getByRole("button", { name: /Open Monthly Audit Workbench|Skip Warnings/ })).toBeVisible({ timeout: 840_000 });
  await evidence(page, info, "002-import-result");

  const t = await mainText();
  const I = X.import;
  expect(t).toContain(`Imported Sources: ${I.bankFiles} Bank PDF(s) · ${I.trackers} Expense Tracker(s) · Bills: Found`);
  expect(t).toContain(`Balances Verified & ${I.monthsReconciled} Month(s) Reconciled`);
  for (const a of I.accounts) {
    expect(t).toMatch(new RegExp(`${a.fund} \\(\\d*${a.accountSuffix}\\)`));
    expect(t).toContain(`${a.txns} txns · Closing: ${a.closing}`);
  }
  expect(t.match(/Verified: ₹0\.00 running-balance variance/g)).toHaveLength(I.accounts.length);
  expect(t).toContain(`Expense entries loaded: ${I.expensesLoaded} · Receipts indexed: ${I.receiptsIndexed}`);
  expect(t).toContain(`0 bank transaction(s), ${I.outOfPeriodExpenses} expense(s), and 0 receipt(s)`);
  expect(t).toContain(`${I.lockedPdfs} password-protected PDF(s)`);
  expect(desk.consoleErrors).toEqual([]);
});

test("SAN-APR-003 month list shows every FY month with its gaps and controls", async ({}, info) => {
  await page.getByRole("button", { name: /Open Monthly Audit Workbench|Skip Warnings/ }).click();
  const rail = page.getByRole("complementary", { name: "Audit months" });
  await expect(rail.getByRole("button", { name: /^\w{3} \d{4}/ })).toHaveCount(X.monthRail.length);
  for (const m of X.monthRail) {
    const button = rail.getByRole("button", { name: new RegExp(`^${m.month}`) });
    await expect(button, m.month).toContainText(m.badge);
    if (m.atRisk) await expect(button, m.month).toContainText(`${m.atRisk} at risk`);
  }
  await evidence(page, info, "003-month-rail");
});

test("SAN-APR-004 April bank tie-out: both accounts verified to ₹0.00 with the right flows", async ({}, info) => {
  await openMonth(page, A.label);
  const t = await mainText();
  for (const [fund, flows] of Object.entries<any>(A.tieOut)) {
    expect(t, fund).toMatch(new RegExp(`${fund} \\(\\d+\\) Verified ₹0\\.00 Outflows: ${flows.outflows.replace(/[.₹]/g, "\\$&")} Inflows: ${flows.inflows.replace(/[.₹]/g, "\\$&")}`));
  }
  expect(t).toContain("0 Unrecorded (₹0.00)");
  await evidence(page, info, "004-april-tie-out");
});

test("SAN-APR-005 every April bank debit is explained (no unrecorded outflows)", async () => {
  await openTab(page, /Unrecorded Bank Debits/);
  await expect(page.getByRole("tab", { name: /Unrecorded Bank Debits/ })).toHaveText("Unrecorded Bank Debits (0)");
  const t = await mainText();
  expect(t).toContain("Showing 0 row(s) Total: ₹0.00");
  const detail = await april();
  const debits = detail.matched.filter((m: any) => m.debit_paise > 0);
  expect(new Set(debits.map((m: any) => m.bank_txn_id)).size).toBe(A.bankDebits.count);
});

test("SAN-APR-006 unmatched register holds only card swipes and the petty-cash transfer", async ({}, info) => {
  await openTab(page, /Unmatched Register/);
  await expect(page.getByRole("tab", { name: /Unmatched Register/ })).toHaveText(`Unmatched Register (${A.unmatched.count})`);
  const t = await mainText();
  expect(t).toContain(`Showing ${A.unmatched.count} row(s) Total: ${A.unmatched.total}`);
  for (const row of A.unmatched.cardRows) {
    await expect(page.getByRole("row").filter({ hasText: `Row #${row}` })).toContainText("Bridged (Credit Card)");
  }
  await evidence(page, info, "006-unmatched");
});

test("SAN-APR-007 petty-cash register row is matched to its bank transfer [DEF-SAN-002]", async () => {
  test.fail(true, "DEF-SAN-002: the bank debit is classed PETTY_CASH but the register row stays unmatched");
  await openTab(page, /Unmatched Register/);
  await expect(page.getByRole("row").filter({ hasText: `Row #${A.unmatched.pettyCashRow}` })).toHaveCount(0, { timeout: 3_000 });
});

test("SAN-APR-008 split salary payment shows as one bank row with five register entries", async () => {
  await openTab(page, /Matched & Vouching/);
  await expect(page.getByRole("tab", { name: /Matched & Vouching/ })).toHaveText(`Matched & Vouching (${A.matchedTabCount})`);
  const split = page.getByRole("row").filter({ hasText: `One bank payment covering ${A.splitPayment.rows.length} register entries` });
  await expect(split).toHaveCount(1);
  for (const row of A.splitPayment.rows) await expect(split).toContainText(`Row #${row} ·`);
});

test("SAN-APR-009 credit-card and petty-cash bridges", async ({}, info) => {
  await openTab(page, /Credit Card, Cash & TDS/);
  const t = await mainText();
  const B = A.bridges;
  expect(t).toContain(`Bank Card Bill Payments ${B.cardPayments}`);
  expect(t).toContain(`Register Card Swipes ${B.cardSwipes}`);
  expect(t).toContain(`Cycle Timing Variance ${B.cardVariance}`);
  expect(t).toContain(`Opening Balance ${B.pettyOpening}`);
  expect(t).toContain(`+ Bank Cash Withdrawals ${B.pettyWithdrawals}`);
  expect(t).toContain(`Closing Imprest ${B.pettyClosing}`);
  await evidence(page, info, "009-bridges");
});

test("SAN-APR-010 audit controls before review", async ({}, info) => {
  await openTab(page, /Audit Controls/);
  await expect(page.getByRole("tab", { name: /Audit Controls/ })).toHaveText(`Audit Controls (${A.findingsBefore.length})`);
  const t = await mainText();
  for (const f of A.findingsBefore) {
    expect(t).toContain(`${f.severity} ${f.area} —`);
    expect(t).toContain(f.text);
    if (f.impact) expect(t).toContain(f.impact);
  }
  await evidence(page, info, "010-controls-before");
});

test("SAN-APR-011 auto-suggested bill prefers the invoice dated nearest the payment [DEF-SAN-003]", async () => {
  test.fail(true, "DEF-SAN-003: an older invoice for the same amount is suggested instead of the latest one");
  await openTab(page, /Matched & Vouching/);
  for (const c of A.correctSuggestion) {
    expect(await entryStatus(page, c.row)).toContain(c.rightBill);
  }
});

test("SAN-APR-012 auditor confirms each correct auto-suggested bill", async ({}, info) => {
  test.setTimeout(600_000);
  for (const c of A.confirmSuggested) {
    await openTab(page, /Matched & Vouching/);
    expect(await entryStatus(page, c.row), `Row #${c.row} starts suggested`).toContain(`Suggested · Needs review · ${c.bill}`);
    await verifyBill(c.row, c.bill);
  }
  await evidence(page, info, "012-confirmed");
});

test("SAN-APR-013 auditor replaces a wrong suggestion with the right bill", async ({}, info) => {
  for (const c of A.correctSuggestion) {
    await openTab(page, /Matched & Vouching/);
    expect(await entryStatus(page, c.row)).toContain(c.wrongBill);
    await verifyBill(c.row, c.rightBill);
    const vouchers = await desk.api(`/workspaces/${(await society()).id}/vouchers?month_key=${A.monthKey}`);
    const wrong = (vouchers.vouchers || vouchers).find((v: any) => v.voucher_code === c.wrongBill);
    expect(wrong.is_linked, `${c.wrongBill} released`).toBe(false);
  }
  await evidence(page, info, "013-corrected");
});

test("SAN-APR-014 auditor finds unlinked bills, fixes misread totals, and links them", async ({}, info) => {
  test.setTimeout(600_000);
  for (const c of A.linkByHand) {
    await openTab(page, /Matched & Vouching/);
    expect(await entryStatus(page, c.row), `Row #${c.row} starts without a bill`).toContain("Verify Receipt Manually");
    await verifyBill(c.row, c.bill, c.billTotal);
  }
  await evidence(page, info, "014-linked-by-hand");
});

async function stage(row: number) {
  const plain = page.getByRole("row").filter({ hasText: `(Row #${row})` });
  if (await plain.count()) {
    await plain.getByRole("checkbox").check();
    return;
  }
  const split = page.getByRole("row").filter({ hasText: /One bank payment covering/ });
  const index = A.splitPayment.rows.indexOf(row);
  await split.getByRole("checkbox").nth(index).check();
}

const linkedTo = async (bill: string) => {
  const vouchers = await desk.api(`/workspaces/${(await society()).id}/vouchers?month_key=${A.monthKey}`);
  const v = (vouchers.vouchers || vouchers).find((x: any) => x.voucher_code === bill);
  return (v?.linked_expenses ?? []).map((e: any) => e.expense_entry_id).sort((a: number, b: number) => a - b);
};
const rowIds = async (rows: number[]) => {
  const expenses = (await desk.api(`/workspaces/${(await society()).id}/expenses?month_key=${A.monthKey}`)).expenses;
  return rows.map((r) => expenses.find((e: any) => e.source_row_no === r).id).sort((a: number, b: number) => a - b);
};
const groupLinkOutcome: Record<string, { expected: number[]; actual: number[] }> = {};

test("SAN-APR-015 one bill shared by several payments: stage, link all, settle the bill total", async ({}, info) => {
  test.setTimeout(900_000);
  for (const s of A.sharedBills) {
    await openTab(page, /Matched & Vouching/);
    await selectExpense(page, s.rows[0]);
    for (const row of s.rows) await stage(row);
    const tray = page.getByRole("region", { name: "Staged expense payments" });
    await expect(tray).toContainText(`${s.rows.length} rows`);
    await showBill(page, s.bill);
    await tray.getByRole("button", { name: "Link bill to all" }).click();
    await waitIdle(page);
    await expect(tray).toHaveCount(0);

    if (s.billTotal) {
      await expect.poll(findingAreas, { message: `${s.bill} total unknown -> Shared Bill finding` }).toContain("Shared Bill");
      await openTab(page, /Matched & Vouching/);
      await selectExpense(page, s.rows[0]);
      await showBill(page, s.bill);
      await setBillTotal(page, s.billTotal);
    }
    groupLinkOutcome[s.bill] = { expected: await rowIds(s.rows), actual: await linkedTo(s.bill) };
  }
  await evidence(page, info, "015-group-linked");
});

test("SAN-APR-016 group link keeps a payment that already had the bill suggested [DEF-SAN-004]", async () => {
  test.fail(true, "DEF-SAN-004: Link bill to all skips an auto-suggested payment; the next reconcile drops its link");
  for (const [bill, o] of Object.entries(groupLinkOutcome)) expect(o.actual, bill).toEqual(o.expected);
});

test("SAN-APR-017 auditor re-links any dropped payment and confirms every shared-bill payment", async ({}, info) => {
  test.setTimeout(900_000);
  for (const s of A.sharedBills) {
    for (const row of s.rows) await verifyBill(row, s.bill);
    expect(await linkedTo(s.bill)).toEqual(await rowIds(s.rows));
    await expect(viewer(page)).toContainText("Fully allocated");
  }
  await expect.poll(findingAreas).not.toContain("Shared Bill");
  await evidence(page, info, "017-shared-bills-verified");
});

test("SAN-APR-018 only payments with no bill in the folder remain for receipt review", async ({}, info) => {
  await openTab(page, /Matched & Vouching/);
  for (const row of A.missingBills.rows) expect(await entryStatus(page, row)).toContain("Verify Receipt Manually");
  await openTab(page, /Audit Controls/);
  const t = await mainText();
  expect(t).toContain(`Receipt Verification (Manual Approval) — ${A.missingBills.total}`);
  expect(t).toContain(`${A.missingBills.rows.length} reconciled expense(s) in ${A.monthKey}`);
  expect(t).toContain(A.missingBills.rows.map((r: number) => `Row ${r}`).join(", "));
  await evidence(page, info, "016-missing-bills");
});

test("SAN-APR-019 treasurer signs approvals in the register; refresh clears the control and keeps verified bills", async ({}, info) => {
  test.setTimeout(900_000);
  const id = (await society()).id;
  const verifiedBefore = (await desk.api(`/workspaces/${id}/expenses?month_key=${A.monthKey}`)).expenses
    .filter((e: any) => e.receipt_review_status === "verified").map((e: any) => e.id).sort();
  const changed = approveRegister(path.join(ws, "register", "Expense_tracker.xlsx"), A.monthKey, A.approval.minRupees, A.approval.approver);
  expect(changed).toBe(A.approval.rows);

  await openMonth(page, A.label);
  await page.getByRole("button", { name: `Refresh & Reconcile ${A.label}` }).click();
  await waitIdle(page);
  await expect(page.getByRole("status").filter({ hasText: `Refreshed workspace files and reconciled ${A.label}` })).toBeVisible({ timeout: 600_000 });
  await openTab(page, /Audit Controls/);
  await expect(page.locator("main")).not.toContainText("Approval Control —");
  const verifiedAfter = (await desk.api(`/workspaces/${id}/expenses?month_key=${A.monthKey}`)).expenses
    .filter((e: any) => e.receipt_review_status === "verified").map((e: any) => e.id).sort();
  expect(verifiedAfter).toEqual(verifiedBefore);
  await evidence(page, info, "017-approvals");
});

test("SAN-APR-020 unlock the corporate card statements from Monthly Audit", async ({}, info) => {
  test.skip(!CARD_PDF_PASSWORD, "Blocked: set SANVI_CC_PDF_PASSWORD to the card statement password");
  test.setTimeout(600_000);
  await openMonth(page, A.label);
  await page.getByRole("button", { name: `Refresh & Reconcile ${A.label}` }).click();
  await waitIdle(page);
  const form = page.getByRole("alert", { name: "Unlock password-protected PDFs" });
  for (const input of await form.locator('input[type="password"]').all()) await input.fill(CARD_PDF_PASSWORD);
  await form.getByRole("button", { name: /Unlock/ }).click();
  await waitIdle(page);
  await expect(form).toHaveCount(0, { timeout: 600_000 });
  await expect.poll(findingAreas).not.toContain("Locked Corporate CC / Encrypted PDFs");
  await openTab(page, /Unmatched Register/);
  await expect(page.locator("main")).not.toContainText("No card statement loaded");
  await evidence(page, info, "018-card-unlocked");
});

test("SAN-APR-021 April is fully reconciled", async ({}, info) => {
  await openMonth(page, A.label);
  const detail = await april();
  expect(detail.unrecorded_debits).toEqual([]);
  const expected = ["Receipt Verification (Manual Approval)"];
  if (!CARD_PDF_PASSWORD) expected.push("Locked Corporate CC / Encrypted PDFs");
  expect((await findingAreas())).toEqual(expected.sort());
  const linked = [
    ...A.confirmSuggested.map((c: any) => [c.row, c.bill]),
    ...A.correctSuggestion.map((c: any) => [c.row, c.rightBill]),
    ...A.linkByHand.map((c: any) => [c.row, c.bill]),
    ...A.sharedBills.flatMap((s: any) => s.rows.map((r: number) => [r, s.bill])),
  ];
  await openTab(page, /Matched & Vouching/);
  for (const [row, bill] of linked) expect(await entryStatus(page, row), `Row #${row}`).toContain(`Verified · ${bill}`);
  const rail = page.getByRole("complementary", { name: "Audit months" });
  await expect(rail.getByRole("button", { name: new RegExp(`^${A.label}`) })).toContainText(`${expected.length} controls`);
  await evidence(page, info, "019-april-final");
});

test("SAN-APR-022 April Receipts & Payments ties out to the bank [DEF-SAN-001]", async () => {
  test.fail(true, "DEF-SAN-001: resident maintenance credits via INF/INFT are classed as internal transfers");
  await page.getByRole("button", { name: "4. Export Pack" }).click();
  await page.getByRole("button", { name: "Clear" }).click();
  await page.getByRole("checkbox", { name: A.label }).check();
  const panel = page.getByLabel("Statements preview");
  await expect(panel).toContainText("Reconciling difference");
  await expect(panel.getByRole("row").filter({ hasText: "Reconciling difference" })).toContainText("₹0.00", { timeout: 5_000 });
});

test("SAN-APR-023 export the April audit pack and check the workbook", async ({}, info) => {
  test.setTimeout(600_000);
  await page.getByRole("button", { name: "4. Export Pack" }).click();
  await page.getByRole("button", { name: "Clear" }).click();
  await page.getByRole("checkbox", { name: A.label }).check();
  await page.getByRole("button", { name: /Stitch Period & Generate Statutory Audit Pack/ }).click();
  await expect(page.getByText("Statutory Audit Pack Generated — 100% Bank Outflows Reconciled")).toBeVisible({ timeout: 300_000 });
  const t = await mainText();
  expect(t).toContain(`Total Bank Outflows ${A.exportOutflows}`);
  expect(t).toContain("Remaining Unrecorded 0 (₹0.00)");
  await evidence(page, info, "021-export");

  const fy = X.financialYear.replace(" ", "_");
  const book = readWorkbook(path.join(ws, "audit_output", "consolidated", `Statutory_Audit_Pack_${fy}.xlsx`));
  const rows = (sheet: string) => (book[sheet] || []).filter((r) => r[0] === A.monthKey);
  expect(rows("Unrecorded Bank Outflows")).toEqual([]);
  const findings = rows("Audit Findings & Controls").map((r) => r[2]).sort();
  expect(findings).toEqual((await findingAreas()));
  const ledger = rows("Bank-to-Book Ledger");
  expect(new Set(ledger.filter((r) => Number(r[5]) > 0).map((r) => r[3])).size).toBe(A.bankDebits.count);
  const verified = ledger.filter((r) => String(r[14]).includes("RECEIPT VERIFIED")).length;
  expect(verified, "ledger rows marked receipt verified").toBeGreaterThanOrEqual(
    A.confirmSuggested.length + A.correctSuggestion.length + A.linkByHand.length + A.sharedBills.length
  );
  const index = book["Voucher Index"].slice(1);
  for (const s of A.sharedBills) {
    expect(index.find((r) => r[0] === s.bill)?.[7], s.bill).toBe("LINKED");
  }
});

test("SAN-APR-024 reviewed April survives an app restart", async ({}, info) => {
  const before = await april();
  await desk.app.close();
  desk = await launchDesktop(userData);
  page = desk.page;
  await page.getByRole("button", { name: "1. Workspace" }).click().catch(() => undefined);
  await page.getByRole("button", { name: "Resume Audit" }).first().click();
  await openMonth(page, A.label);
  const after = await april();
  const review = (d: any) => d.matched.map((m: any) => [m.expense_entry_id, m.voucher_code, m.receipt_review_status]);
  expect(review(after)).toEqual(review(before));
  expect(after.findings.map((f: any) => f.area)).toEqual(before.findings.map((f: any) => f.area));
  await openTab(page, /Matched & Vouching/);
  expect(await entryStatus(page, A.confirmSuggested[0].row)).toContain("Verified");
  await evidence(page, info, "022-after-restart");
});

test("SAN-APR-025 the source folder and the copied evidence files were never modified", async () => {
  expect(snapshot(SOURCE_DIR)).toEqual(sourceBefore);
  const copied = snapshot(ws);
  for (const [file, hash] of Object.entries(sourceBefore)) {
    if (file.startsWith("register" + path.sep)) continue; // the treasurer edited the copy's register on purpose
    expect(copied[file], file).toBe(hash);
  }
  expect(desk.consoleErrors.filter((e) => !/status of (400|409|423)/.test(e))).toEqual([]);
});
