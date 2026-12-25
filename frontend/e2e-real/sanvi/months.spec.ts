/**
 * SAN-MON: every other FY month reviewed in the desktop UI on a fresh copy of the real workspace.
 * Only April has bills, so later months are checked at bank-to-register level.
 */
import { test, expect, type Page } from "@playwright/test";
import fs from "node:fs";
import path from "node:path";
import {
  answerNextDialog, closeDesktop, copyWorkspace, evidence, launchDesktop, loadExpected, monthLabel, openMonth, openTab,
  snapshot, SOURCE_DIR, type DesktopApp,
} from "./harness";

const X = loadExpected();
const MONTHS: Record<string, any> = X.months;
test.describe.configure({ mode: "serial" });

let desk: DesktopApp;
let page: Page;
let root: string;
let sourceBefore: Record<string, string>;

test.beforeAll(async () => {
  test.setTimeout(900_000);
  sourceBefore = snapshot(SOURCE_DIR);
  const copy = copyWorkspace();
  root = copy.root;
  const userData = path.join(root, "userData");
  fs.mkdirSync(userData);
  desk = await launchDesktop(userData);
  page = desk.page;
  await page.getByLabel("Society / RWA Name").fill(X.society);
  await answerNextDialog(desk.app, [copy.ws]);
  await page.getByRole("button", { name: /Browse/ }).click();
  await page.getByRole("button", { name: /Import, Verify & Reconcile All Months/ }).click();
  await page.getByRole("button", { name: /Open Monthly Audit Workbench|Skip Warnings/ }).click({ timeout: 840_000 });
});

test.afterAll(async () => {
  await closeDesktop(desk);
  if (process.env.SANVI_KEEP_COPY !== "1") fs.rmSync(root, { recursive: true, force: true });
});

const mainText = async () => (await page.locator("main").innerText()).replace(/\s+/g, " ");
const esc = (s: string) => s.replace(/[.₹()]/g, "\\$&");

for (const [monthKey, m] of Object.entries(MONTHS)) {
  const label = monthLabel(monthKey);

  test(`SAN-MON-${monthKey} ${label}: tie-out, gaps, unmatched register and controls`, async ({}, info) => {
    await openMonth(page, label);
    const t = await mainText();
    for (const [fund, flows] of Object.entries<any>(m.tieOut)) {
      expect(t, `${fund} tie-out`).toMatch(new RegExp(`${fund} \\(\\d+\\) Verified ₹0\\.00 Outflows: ${esc(flows.outflows)} Inflows: ${esc(flows.inflows)}`));
    }

    await openTab(page, /Unrecorded Bank Debits/);
    await expect(page.getByRole("tab", { name: /Unrecorded Bank Debits/ })).toHaveText(`Unrecorded Bank Debits (${m.unrecorded.length})`);
    const table = page.getByRole("table").first();
    for (const [date, amount] of m.unrecorded) {
      const [y, mo, d] = date.split("-");
      const shown = `${d} ${monthLabel(`${y}-${mo}`)}`;
      await expect(table.getByRole("row").filter({ hasText: shown }).filter({ hasText: amount }).first(), `${date} ${amount}`).toBeVisible();
    }

    await openTab(page, /Unmatched Register/);
    await expect(page.getByRole("tab", { name: /Unmatched Register/ })).toHaveText(`Unmatched Register (${m.unmatchedCount})`);
    expect(await mainText()).toContain(`Showing ${m.unmatchedCount} row(s) Total: ${m.unmatchedTotal}`);

    await openTab(page, /Audit Controls/);
    await expect(page.getByRole("tab", { name: /Audit Controls/ })).toHaveText(`Audit Controls (${m.findings.length})`);
    const ct = await mainText();
    for (const area of new Set<string>(m.findings)) {
      const shown = ct.split(`${area} —`).length - 1;
      expect(shown, area).toBe(m.findings.filter((a: string) => a === area).length);
    }
    await evidence(page, info, `mon-${monthKey}`);
  });
}

test("SAN-MON-FUND routine maintenance paid from the Corpus account is a Fund Separation finding [DEF-SAN-009]", async () => {
  test.fail(true, "DEF-SAN-009: any narration or category containing 'lift' is treated as capital spending");
  const exp = X.fundSeparationExpected;
  await openMonth(page, monthLabel(exp.month));
  await openTab(page, /Audit Controls/);
  await expect(page.locator("main")).toContainText("Fund Separation —", { timeout: 3_000 });
});

test("SAN-MON-END the source folder was never modified", async () => {
  expect(snapshot(SOURCE_DIR)).toEqual(sourceBefore);
  expect(desk.consoleErrors.filter((e) => !/status of (400|409|423)/.test(e))).toEqual([]);
});
