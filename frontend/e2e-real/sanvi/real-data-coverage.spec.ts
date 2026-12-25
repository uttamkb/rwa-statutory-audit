/**
 * SAN-COV: wider desktop coverage on a fresh copy of the real workspace.
 * Figures are checked against an independent read of the Excel register where possible.
 */
import { test, expect, type Page } from "@playwright/test";
import fs from "node:fs";
import path from "node:path";
import {
  answerNextDialog, closeDesktop, copyWorkspace, evidence, inr, launchDesktop, loadExpected, monthLabel, openMonth, openTab,
  readWorkbook, registerSummary, snapshot, SOURCE_DIR, waitIdle, type DesktopApp, type RegisterSummary,
} from "./harness";

const X = loadExpected();
const FY_START = Number(X.financialYear.match(/\d{4}/)[0]);
const REGISTER = path.join("register", "Expense_tracker.xlsx");
test.describe.configure({ mode: "serial" });

let desk: DesktopApp;
let page: Page;
let root: string;
let ws: string;
let sourceBefore: Record<string, string>;
let oracle: RegisterSummary;
let registerHash: string;

test.beforeAll(async () => {
  sourceBefore = snapshot(SOURCE_DIR);
  oracle = registerSummary(path.join(SOURCE_DIR, REGISTER), FY_START);
  ({ root, ws } = copyWorkspace());
  registerHash = snapshot(ws)[REGISTER];
  const userData = path.join(root, "userData");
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
const state = async () => {
  const id = (await society()).id;
  const [months, expenses, vouchers] = await Promise.all([
    desk.api(`/workspaces/${id}/months`),
    desk.api(`/workspaces/${id}/expenses`),
    desk.api(`/workspaces/${id}/vouchers`),
  ]);
  return { months: months.months, expenses: expenses.expenses.length, vouchers: (vouchers.vouchers || vouchers).length };
};

async function runImport() {
  await page.getByRole("button", { name: /Import, Verify & Reconcile All Months/ }).click();
  await expect(page.getByRole("button", { name: /Open Monthly Audit Workbench|Skip Warnings/ })).toBeVisible({ timeout: 840_000 });
}

test("SAN-COV-001 import the real workspace", async () => {
  test.setTimeout(900_000);
  await page.getByLabel("Society / RWA Name").fill(X.society);
  await answerNextDialog(desk.app, [ws]);
  await page.getByRole("button", { name: /Browse/ }).click();
  await runImport();
  expect(await mainText()).toContain(`Expense entries loaded: ${oracle.rows}`);
});

test("SAN-COV-002 re-scanning the same folder adds nothing twice", async ({}, info) => {
  test.setTimeout(900_000);
  const before = await state();
  await page.getByRole("button", { name: "Re-Scan / Add Month" }).first().click();
  await runImport();
  expect(await state()).toEqual(before);
  await evidence(page, info, "cov-002-rescan");
});

test("SAN-COV-003 Log Expense shows the whole FY register, month by month, exactly as in Excel", async ({}, info) => {
  await page.getByRole("button", { name: /Log Daily Expenses/ }).click();
  await expect(page.getByRole("heading", { name: "Daily Expense Logger" })).toBeVisible();
  await expect(page.getByRole("button", { name: /^All \(\d+\)$/ })).toHaveText(`All (${oracle.fyRows})`);
  await expect(page.getByRole("button", { name: /^Excel \(\d+\)$/ })).toHaveText(`Excel (${oracle.fyRows})`);
  await expect(page.getByRole("button", { name: /^App \(\d+\)$/ })).toHaveText("App (0)");
  expect(await mainText()).toContain(`Your ${oracle.fyRows} earlier Excel entries are already loaded`);
  const heading = page.getByRole("heading", { name: /^Recorded Expenses/ });
  for (const [monthKey, m] of Object.entries(oracle.months)) {
    await page.getByLabel("Filter expenses by month").selectOption(monthKey);
    await expect(heading, monthKey).toHaveText(`Recorded Expenses (${m.count})`);
    await expect(page.getByText(/^Total:/).first(), monthKey).toContainText(inr(m.paise));
  }
  await page.getByLabel("Filter expenses by month").selectOption("ALL");
  await expect(page.getByText(/^Total:/).first()).toContainText(inr(oracle.fyPaise));
  await evidence(page, info, "cov-003-register");
});

test("SAN-COV-004 vendor suggestions include every FY payee from the register", async () => {
  const offered = await page.locator("#rwa-vendor-suggestions option").evaluateAll((o) => o.map((x) => (x as HTMLOptionElement).value.trim()));
  expect([...new Set(offered)].sort()).toEqual(oracle.vendors);
});

test("SAN-COV-005 re-entering an imported Excel bill is caught as a duplicate", async () => {
  const id = (await society()).id;
  const april = (await desk.api(`/workspaces/${id}/expenses?month_key=${FY_START}-04`)).expenses;
  const sample = april.find((e: any) => e.vendor_name && e.amount_paise >= 2_500_000);
  const before = (await state()).expenses;
  await page.getByLabel("Expense Date *").fill(sample.txn_date);
  await page.getByLabel("Amount (₹) *").fill(String(sample.amount_paise / 100));
  await page.getByLabel("Vendor / Payee").fill(` ${sample.vendor_name.toLowerCase()} `);
  await page.getByRole("button", { name: "Save Expense" }).click();
  await expect(page.getByText(/An entry \(imported from Excel\).*already exists/)).toBeVisible();
  await page.getByRole("button", { name: "Cancel", exact: true }).click();
  expect((await state()).expenses).toBe(before);
  await page.getByRole("button", { name: "Clear", exact: true }).click();
});

let loggedVendor = "";

test("SAN-COV-006 log a new January expense with its bill; the original register is untouched", async ({}, info) => {
  const bill = path.join(root, "qa-new-bill.jpg");
  const anyPhoto = fs.readdirSync(path.join(ws, "All Bills", `April ${FY_START}`)).find((f) => f.endsWith(".jpg"))!;
  fs.writeFileSync(bill, Buffer.concat([fs.readFileSync(path.join(ws, "All Bills", `April ${FY_START}`, anyPhoto)), Buffer.from("qa-unique")]));
  loggedVendor = "QA Test Vendor";
  const day = `${FY_START + 1}-01-15`;
  await page.getByLabel("Expense Date *").fill(day);
  await page.getByLabel("Amount (₹) *").fill("1,234.50");
  await page.getByLabel("Vendor / Payee").fill(loggedVendor);
  await page.getByLabel("Approved By").fill("Treasurer (QA)");
  await page.locator("#expense-receipt-file").setInputFiles(bill);
  await page.getByRole("button", { name: "Save Expense" }).click();
  await expect(page.getByText(/Expense saved \(₹1,234\.50\)\. Receipt saved & linked as VCH-\d{4}-01-\d{3}/)).toBeVisible();
  await expect(page.getByRole("button", { name: /^App \(\d+\)$/ })).toHaveText("App (1)");
  await expect(page.getByRole("button", { name: /^All \(\d+\)$/ })).toHaveText(`All (${oracle.fyRows + 1})`);
  expect(fs.existsSync(path.join(ws, "All Bills", `January ${FY_START + 1}`, "qa-new-bill.jpg"))).toBe(true);
  expect(snapshot(ws)[REGISTER]).toBe(registerHash);

  await page.getByRole("button", { name: "Export Updated Excel Register (.xlsx)" }).click();
  await expect(page.getByText(/Combined FY Excel register refreshed/)).toBeVisible();
  const fyLabel = X.financialYear.replace(" ", "_");
  const book = readWorkbook(path.join(ws, "audit_output", "consolidated", `Expense_tracker_${fyLabel}_AppExport.xlsx`));
  const sheet = book[`Expense Entry ${X.financialYear}`];
  expect(sheet, "sheet named after the FY").toBeTruthy();
  expect(sheet.slice(1).filter((r) => r.some((c) => c !== null)).length).toBe(oracle.fyRows + 1);
  expect(sheet.some((r) => r.includes(loggedVendor))).toBe(true);
  await evidence(page, info, "cov-006-logged");
});

test("SAN-COV-007 delete the logged expense", async () => {
  await page.getByRole("button", { name: `Delete ${loggedVendor}` }).click();
  await page.getByRole("button", { name: "Confirm" }).click();
  await expect(page.getByRole("button", { name: /^All \(\d+\)$/ })).toHaveText(`All (${oracle.fyRows})`);
  await expect(page.getByRole("button", { name: /^App \(\d+\)$/ })).toHaveText("App (0)");
});

test("SAN-COV-008 resolve an unrecorded bank debit with an audit note, then undo it", async ({}, info) => {
  const months = (await state()).months;
  const target = months.find((m: any) => m.unrecorded_count > 0);
  test.skip(!target, "No month with an unrecorded debit");
  const label = monthLabel(target.month_key);
  await openMonth(page, label);
  await openTab(page, /Unrecorded Bank Debits/);
  await page.getByRole("button", { name: "Resolve" }).first().click();
  const panel = page.getByRole("region", { name: "Resolve unrecorded bank debit" });
  await panel.getByRole("combobox").first().selectOption("VERIFIED_EXCEPTION");
  await panel.getByRole("button", { name: "Save Override" }).click();
  await expect(panel.getByRole("alert")).toBeVisible();
  await panel.getByPlaceholder(/Required audit note/).fill("QA: treasurer to record this payment in the register");
  await panel.getByRole("button", { name: "Save Override" }).click();
  await waitIdle(page);
  await expect(page.getByRole("tab", { name: /Unrecorded Bank Debits/ })).toHaveText(`Unrecorded Bank Debits (${target.unrecorded_count - 1})`);
  await evidence(page, info, "cov-008-resolved");
  await openTab(page, /Matched & Vouching/);
  await page.getByRole("button", { name: /Undo/ }).first().click();
  await waitIdle(page);
  await openTab(page, /Unrecorded Bank Debits/);
  await expect(page.getByRole("tab", { name: /Unrecorded Bank Debits/ })).toHaveText(`Unrecorded Bank Debits (${target.unrecorded_count})`);
});

test("SAN-COV-009 Reconcile All pairs month-end payments that cleared in the next month [DEF-SAN-007]", async () => {
  test.fail(true, "DEF-SAN-007: cross-month timing pairs are only made during Stitch & Export");
  await openMonth(page, monthLabel(`${FY_START}-04`));
  await page.getByRole("button", { name: "Reconcile All" }).click();
  await waitIdle(page);
  const id = (await society()).id;
  const months = (await state()).months.map((m: any) => m.month_key);
  const details = await Promise.all(months.map((mk: string) => desk.api(`/workspaces/${id}/months/${mk}`)));
  const unmatched = details.flatMap((d: any) => d.unmatched_expenses)
    .filter((e: any) => !/credit|cash/i.test(e.payment_method || ""));
  const days = (a: string, b: string) => Math.abs(Date.parse(a) - Date.parse(b)) / 86_400_000;
  const pairs = details.flatMap((d: any) => d.unrecorded_debits.flatMap((debit: any) =>
    unmatched
      .filter((e: any) => e.month_key !== d.month_key && e.amount_paise === debit.debit_paise && days(e.txn_date, debit.txn_date) <= 7)
      .map((e: any) => `${debit.txn_date} ${inr(debit.debit_paise)} <-> register row ${e.source_row_no} (${e.txn_date})`)
  ));
  expect(pairs, "unpaired cross-month payments").toEqual([]);
});

test("SAN-COV-010 FY audit pack covers every month and agrees with the month list", async ({}, info) => {
  test.setTimeout(600_000);
  const months = (await state()).months;
  await page.getByRole("button", { name: "4. Export Pack" }).click();
  await expect(page.getByLabel("Expense register provenance")).toContainText(
    `${oracle.fyRows} imported from Excel + 0 logged in app = ${oracle.fyRows} total expenses`
  );
  await page.getByRole("button", { name: "Select all" }).click().catch(() => undefined);
  await expect(page.getByText(`Select Months to Include (${months.length} selected)`)).toBeVisible();
  await page.getByRole("button", { name: /Stitch Period & Generate Statutory Audit Pack/ }).click();
  await expect(page.getByText(/Audit Pack Generated —/)).toBeVisible({ timeout: 300_000 });
  const t = await mainText();
  const outflows = months.reduce((s: number, m: any) => s + m.bank_debits_paise, 0);
  expect(t).toContain(`Total Bank Outflows ${inr(outflows)}`);
  const after = (await state()).months;
  const unrecorded = after.reduce((s: number, m: any) => s + m.unrecorded_count, 0);
  const unrecordedPaise = after.reduce((s: number, m: any) => s + m.unrecorded_paise, 0);
  expect(t).toContain(`Remaining Unrecorded ${unrecorded} (${inr(unrecordedPaise)})`);
  const fyLabel = X.financialYear.replace(" ", "_");
  const book = readWorkbook(path.join(ws, "audit_output", "consolidated", `Statutory_Audit_Pack_${fyLabel}.xlsx`));
  expect(book["Unrecorded Bank Outflows"].slice(1).filter((r) => r[0])).toHaveLength(unrecorded);
  const report = fs.readFileSync(path.join(ws, "audit_output", "consolidated", `Statutory_Audit_Report_${fyLabel}.md`), "utf8");
  expect(report).toContain(inr(outflows));
  await evidence(page, info, "cov-009-fy-pack");
});

test("SAN-COV-011 AGM insights spend equals the register total", async () => {
  await page.getByRole("button", { name: "Generate AGM insights" }).click();
  await expect(page.getByRole("link", { name: /Download AGM workbook/ })).toBeVisible({ timeout: 120_000 });
  const t = await mainText();
  expect(t).toContain(`Actual spend to date ${inr(oracle.fyPaise)}`);
  const withEntries = Object.keys(oracle.months).length;
  expect(t).toMatch(new RegExp(`Register coverage ${withEntries} of \\d+ elapsed months`));
});

test("SAN-COV-012 re-opening the folder with a different FY does not silently re-scope the saved audit [DEF-SAN-005]", async () => {
  test.fail(true, "DEF-SAN-005: the Financial Year dropdown silently overwrites the saved audit's FY");
  test.setTimeout(900_000);
  await page.getByRole("button", { name: "1. Workspace" }).click();
  await page.getByLabel("Local Workspace Folder Path").fill(ws);
  await page.getByLabel("Financial Year").selectOption(`FY ${FY_START - 1}-${String(FY_START).slice(2)}`);
  await page.getByRole("button", { name: /Import, Verify & Reconcile All Months/ }).click();
  await waitIdle(page);
  await page.waitForTimeout(5_000);
  const saved = await society();
  await page.getByLabel("Financial Year").selectOption(X.financialYear);
  expect(saved.financial_year).toBe(X.financialYear);
});

test("SAN-COV-013 Drive backup stays offline until configured", async () => {
  await page.getByLabel("Financial Year").selectOption(X.financialYear);
  await page.getByLabel("Local Workspace Folder Path").fill(ws);
  await runImport();
  await page.getByRole("button", { name: /Open Monthly Audit Workbench|Skip Warnings/ }).click();
  await page.getByRole("button", { name: "5. Drive Backup" }).click();
  await expect(page.getByRole("heading", { name: "Society Google Drive Backup", exact: true })).toBeVisible();
  await expect(page.getByRole("button", { name: /Sync Backup Now/ })).toBeDisabled();
  await expect(page.getByRole("button", { name: /Restore/ }).first()).toBeDisabled();
});

test("SAN-COV-014 the source folder was never modified", async () => {
  expect(snapshot(SOURCE_DIR)).toEqual(sourceBefore);
  expect(desk.consoleErrors.filter((e) => !/status of (400|409|423)/.test(e))).toEqual([]);
});
