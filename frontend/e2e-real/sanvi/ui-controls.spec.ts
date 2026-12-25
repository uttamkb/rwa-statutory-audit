/**
 * SAN-UI: screens and controls on the real workspace that the journeys do not touch:
 * 3-step import, bill viewer controls, layout, filters, downloads, report, licence, income review.
 */
import { test, expect, type Page } from "@playwright/test";
import fs from "node:fs";
import path from "node:path";
import {
  answerNextDialog, closeDesktop, copyWorkspace, evidence, launchDesktop, loadExpected, monthLabel, openMonth, openTab,
  selectExpense, showBill, snapshot, SOURCE_DIR, viewer, waitIdle, type DesktopApp,
} from "./harness";

const X = loadExpected();
const A = X.april;
test.describe.configure({ mode: "serial" });

let desk: DesktopApp;
let page: Page;
let root: string;
let ws: string;
let sourceBefore: Record<string, string>;

test.beforeAll(async () => {
  sourceBefore = snapshot(SOURCE_DIR);
  ({ root, ws } = copyWorkspace());
  const userData = path.join(root, "userData");
  fs.mkdirSync(userData);
  desk = await launchDesktop(userData);
  page = desk.page;
  await desk.app.evaluate(({ shell, session }, dir) => {
    (global as any).opened = [];
    (global as any).downloads = [];
    shell.openPath = async (p: string) => { (global as any).opened.push(p); return ""; };
    session.defaultSession.on("will-download", (_e, item) => {
      item.setSavePath(`${dir}/dl-${item.getFilename()}`);
      item.once("done", (_x, state) => (global as any).downloads.push([item.getFilename(), state]));
    });
  }, root);
});

test.afterAll(async () => {
  await closeDesktop(desk);
  if (process.env.SANVI_KEEP_COPY !== "1") fs.rmSync(root, { recursive: true, force: true });
});

const society = async () => (await desk.api("/workspaces")).workspaces[0];
const vouchers = async (month = A.monthKey) => {
  const v = await desk.api(`/workspaces/${(await society()).id}/vouchers?month_key=${month}`);
  return v.vouchers || v;
};
const opened = () => desk.app.evaluate(() => (global as any).opened as string[]);
const downloads = () => desk.app.evaluate(() => (global as any).downloads as string[][]);

test("SAN-UI-001 Pick Files Directly: statements, register and bills folder chosen one by one", async ({}, info) => {
  test.setTimeout(900_000);
  await page.getByLabel("Society / RWA Name").fill(X.society);
  await page.getByRole("button", { name: "Pick Files Directly (3-Step)" }).click();
  const statements = fs.readdirSync(path.join(ws, "statements")).filter((f) => f.endsWith(".pdf")).map((f) => path.join(ws, "statements", f));
  await answerNextDialog(desk.app, statements);
  await page.getByRole("button", { name: /Select Bank PDF/ }).click();
  await expect(page.getByText(`${statements.length} PDF(s):`)).toBeVisible();
  await answerNextDialog(desk.app, [path.join(ws, "register", "Expense_tracker.xlsx")]);
  await page.getByRole("button", { name: /Select Expense File/ }).click();
  await answerNextDialog(desk.app, [path.join(ws, "All Bills")]);
  await page.getByRole("button", { name: "Browse..." }).click();
  await expect(page.getByLabel("Receipts folder path")).toHaveValue(path.join(ws, "All Bills"));
  await page.getByRole("button", { name: /Import, Verify & Reconcile All Months/ }).click();
  await expect(page.getByRole("button", { name: /Open Monthly Audit Workbench|Skip Warnings/ })).toBeVisible({ timeout: 840_000 });
  const t = (await page.locator("main").innerText()).replace(/\s+/g, " ");
  expect(t).toContain(`Imported Sources: ${statements.length} Bank PDF(s) · 1 Expense Tracker(s) · Bills: Found`);
  expect(t).toContain(`Expense entries loaded: ${X.import.expensesLoaded} · Receipts indexed: ${X.import.receiptsIndexed}`);
  expect(fs.realpathSync((await society()).workspace_dir)).toBe(fs.realpathSync(ws));
  expect(fs.existsSync(path.join(ws, "statements", "All Bills")), "no workspace built inside statements/").toBe(false);
  await evidence(page, info, "ui-001-three-step");
});

test("SAN-UI-002 Quick Guide opens and closes", async () => {
  await page.getByRole("button", { name: "? Quick Guide" }).click();
  const guide = page.getByRole("complementary", { name: "Quick start guide" });
  await expect(guide).toContainText("3-Minute First-Run Checklist");
  await guide.getByRole("button", { name: "Close Guide" }).click();
  await expect(guide).toHaveCount(0);
});

test("SAN-UI-003 bill viewer on a real PDF invoice: zoom, fit, rotate, magnifier, full window, system viewer", async ({}, info) => {
  await page.getByRole("button", { name: /Open Monthly Audit Workbench|Skip Warnings/ }).click();
  await openMonth(page, A.label);
  await openTab(page, /Matched & Vouching/);
  const pdf = (await vouchers()).find((v: any) => v.file_type === "pdf" && v.ocr_confidence === "PDF_TEXT");
  await selectExpense(page, A.confirmSuggested[0].row);
  await showBill(page, pdf.voucher_code);
  const inspector = viewer(page).getByLabel("Receipt inspector");
  const canvas = inspector.locator("canvas");
  await expect(canvas).toBeVisible();
  await expect.poll(() => canvas.evaluate((c: HTMLCanvasElement) => c.width * c.height)).toBeGreaterThan(0);
  await expect(inspector.getByText(/Page 1 of \d+/)).toBeVisible();

  await inspector.getByRole("button", { name: "Zoom in receipt" }).click();
  await expect(inspector.getByText("125%")).toBeVisible();
  await inspector.getByRole("button", { name: "Zoom out receipt" }).click();
  await inspector.getByRole("button", { name: "Zoom out receipt" }).click();
  await expect(inspector.getByText("75%")).toBeVisible();
  await inspector.getByRole("button", { name: "Fit receipt to width" }).click();
  await expect(inspector.getByText("100%")).toBeVisible();
  await inspector.getByRole("button", { name: "Rotate receipt 90 degrees" }).click();
  await expect(canvas).toHaveAttribute("style", /rotate\(90deg\)/);
  await evidence(page, info, "ui-003-rotated");
  for (let i = 0; i < 3; i++) await inspector.getByRole("button", { name: "Rotate receipt 90 degrees" }).click();
  await expect(canvas).not.toHaveAttribute("style", /rotate\(/);

  const magnifier = inspector.getByRole("button", { name: "Magnifier" });
  await magnifier.click();
  await expect(magnifier).toHaveAttribute("aria-pressed", "true");
  await canvas.scrollIntoViewIfNeeded();
  const box = (await canvas.boundingBox())!;
  await page.mouse.move(box.x + box.width / 2, box.y + Math.min(80, box.height / 2));
  await page.mouse.move(box.x + box.width / 2 + 5, box.y + Math.min(85, box.height / 2));
  await expect(page.getByTestId("receipt-magnifier-lens")).toBeVisible();
  await magnifier.click();

  await inspector.getByRole("button", { name: "Open in System Viewer" }).click();
  await expect.poll(opened).toContainEqual(expect.stringContaining(pdf.file_name));

  await inspector.getByRole("button", { name: "Open in full window" }).click();
  const full = page.getByRole("dialog", { name: "Receipt inspector" });
  await expect(full).toBeVisible();
  await evidence(page, info, "ui-003-full-window");
  await page.keyboard.press("Escape");
  await expect(full).toHaveCount(0);
});

test("SAN-UI-004 real photo bills render and [ / ] steps between bills", async () => {
  const photo = (await vouchers()).find((v: any) => v.file_type === "jpg" && v.ocr_amount_paise > 0);
  await showBill(page, photo.voucher_code);
  const img = viewer(page).getByRole("img", { name: /Receipt image/ });
  await expect.poll(() => img.evaluate((i: HTMLImageElement) => i.naturalWidth)).toBeGreaterThan(0);
  const code = async () => (await viewer(page).locator("span.font-mono").first().innerText()).trim();
  const before = await code();
  await viewer(page).getByLabel("Receipt inspector").focus();
  await page.keyboard.press("]");
  await expect.poll(code).not.toBe(before);
  await page.keyboard.press("[");
  await expect.poll(code).toBe(before);
});

test("SAN-UI-005 a locked card statement asks for its password and rejects a wrong one", async () => {
  const locked = (await vouchers()).find((v: any) => v.ocr_confidence === "PASSWORD_REQUIRED");
  await showBill(page, locked.voucher_code);
  const inspector = viewer(page).getByLabel("Receipt inspector");
  await expect(inspector.getByText("This PDF is password-protected.")).toBeVisible({ timeout: 30_000 });
  await inspector.getByLabel("PDF password").fill("definitely-not-the-password");
  await inspector.getByRole("button", { name: "Unlock PDF" }).click();
  await expect(inspector.getByText("The PDF password was rejected. Try again.")).toBeVisible({ timeout: 30_000 });
  await inspector.getByRole("button", { name: "Cancel" }).click();
  await expect(inspector.getByRole("alert")).toContainText("Password entry cancelled");
});

test("SAN-UI-006 table search, missing-receipt filter and sorting on the matched ledger", async () => {
  await openTab(page, /Matched & Vouching/);
  const table = page.getByRole("table").first();
  const search = page.getByLabel(/^Filter Matched Ledger/);
  const amount = A.linkByHand[0];
  const row = (await desk.api(`/workspaces/${(await society()).id}/months/${A.monthKey}`)).matched
    .find((m: any) => m.source_row_no === amount.row);
  const rupees = String(row.amount_paise / 100);
  await search.fill(rupees);
  await expect(table.getByRole("row").filter({ hasText: `(Row #${amount.row})` })).toBeVisible();
  await expect(page.getByText(/^Showing \d+ row\(s\)/).first()).not.toHaveText(`Showing ${A.matchedTabCount} row(s)`);
  await search.fill("");
  await page.getByRole("checkbox", { name: "Missing Receipt only" }).check();
  const missing = await table.getByRole("row").filter({ hasText: "Verify Receipt Manually" }).count();
  expect(missing).toBeGreaterThan(0);
  await expect(table.getByRole("row").filter({ hasText: /Verified · |Suggested · / })).toHaveCount(0);
  await page.getByRole("checkbox", { name: "Missing Receipt only" }).uncheck();
});

test("SAN-UI-007 the split-payment row shows the bank amount, and the ledger total and sort agree with it [DEF-SAN-011]", async () => {
  test.fail(true, "DEF-SAN-011: the grouped split row shows its first register entry, not the bank payment");
  const table = page.getByRole("table").first();
  await expect(page.getByText(/^Total: /).first()).toHaveText(`Total: ${A.bankDebits.total}`, { timeout: 3_000 });
  const split = table.getByRole("row").filter({ hasText: /One bank payment covering/ });
  const detail = await desk.api(`/workspaces/${(await society()).id}/months/${A.monthKey}`);
  const debit = detail.matched.find((m: any) => m.match_tier === "TIER3_SPLIT_CC" && m.expense_entry_id).debit_paise;
  await expect(split.locator("td").nth(-3)).toContainText(`₹${(debit / 100).toLocaleString("en-IN", { minimumFractionDigits: 2 })}`, { timeout: 3_000 });
  await table.getByRole("button", { name: /^Amount/ }).click();
  const amounts = async () => (await table.locator("tbody tr td:nth-last-child(3)").allInnerTexts())
    .map((s) => Number(s.replace(/[₹,\s]/g, ""))).filter((n) => !Number.isNaN(n));
  const shown = await amounts();
  const sorted = [...shown].sort((a, b) => a - b);
  expect([sorted, [...sorted].reverse()]).toContainEqual(shown);
});

test("SAN-UI-008 layout: pane split, collapsible month list, small windows", async ({}, info) => {
  for (const split of ["50/50", "30/70", "0/100", "60/40"]) {
    await page.getByRole("button", { name: split, exact: true }).click();
    await expect(page.getByRole("button", { name: split, exact: true })).toHaveAttribute("aria-pressed", "true");
  }
  await page.getByRole("button", { name: "Collapse Audit months" }).click();
  await page.reload();
  await expect(page.getByRole("button", { name: "Expand Audit months" })).toBeVisible();
  await page.getByRole("button", { name: "Expand Audit months" }).click();
  for (const [w, h] of [[1024, 700], [800, 700]]) {
    await desk.app.evaluate(({ BrowserWindow }, s) => BrowserWindow.getAllWindows()[0].setSize(s[0], s[1]), [w, h]);
    for (const screen of ["3. Monthly Audit", "2. Log Expense", "4. Export Pack"]) {
      await page.getByRole("button", { name: screen }).click();
      await page.waitForTimeout(500);
      const overflow = await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth);
      expect(overflow, `${screen} at ${w}px`).toBeLessThanOrEqual(1);
    }
    await evidence(page, info, `ui-007-${w}px`);
  }
  await desk.app.evaluate(({ BrowserWindow }) => BrowserWindow.getAllWindows()[0].setSize(1360, 860));
});

test("SAN-UI-009 licence: a wrong key is rejected and the pack stays DRAFT", async () => {
  await page.getByRole("button", { name: "4. Export Pack" }).click();
  await page.getByPlaceholder("Paste the key you received").fill("not.a-real-key");
  await page.getByRole("button", { name: "Apply key" }).click();
  await expect(page.getByRole("alert").filter({ hasText: /licence|signature/i })).toBeVisible();
  await expect(page.getByText("DRAFT — no licence key")).toBeVisible();
});

test("SAN-UI-010 income review: re-categorising a credit moves it in the statements and persists", async () => {
  await page.getByRole("button", { name: "Clear" }).click();
  await page.getByRole("checkbox", { name: A.label }).check();
  const panel = page.getByLabel("Statements preview");
  await expect(panel).toBeVisible();
  const select = page.getByRole("combobox", { name: /^Category for credit on/ }).first();
  const original = await select.inputValue();
  const target = original === "INTEREST" ? "OTHER" : "INTEREST";
  const totalIncome = async () => (await panel.getByRole("row").filter({ hasText: /^Total income/ }).innerText()).replace(/\s+/g, " ");
  const before = await totalIncome();
  await select.selectOption(target);
  await expect.poll(totalIncome).not.toBe(before);
  await page.getByRole("button", { name: "3. Monthly Audit" }).click();
  await page.getByRole("button", { name: "4. Export Pack" }).click();
  await page.getByRole("button", { name: "Clear" }).click();
  await page.getByRole("checkbox", { name: A.label }).check();
  await expect(page.getByRole("combobox", { name: /^Category for credit on/ }).first()).toHaveValue(target);
  await expect(page.getByText("(set by you)").first()).toBeVisible();
  await page.getByRole("combobox", { name: /^Category for credit on/ }).first().selectOption(original);
  await expect.poll(totalIncome).toBe(before);
});

test("SAN-UI-011 April pack, report and AGM files open and download from the desktop app", async ({}, info) => {
  test.setTimeout(600_000);
  await page.getByRole("button", { name: /Stitch Period & Generate Statutory Audit Pack/ }).click();
  await expect(page.getByText(/Audit Pack Generated —/)).toBeVisible({ timeout: 300_000 });
  await page.getByRole("button", { name: "Open Output Folder" }).click();
  await expect.poll(opened).toContainEqual(expect.stringMatching(/audit_output[\\/]consolidated$/));
  await page.getByRole("link", { name: "Download Excel Pack" }).click();
  await page.getByRole("link", { name: "Download Management Report" }).click();
  await page.getByRole("button", { name: "Generate AGM insights" }).click();
  await page.getByRole("link", { name: /Download AGM workbook/ }).click();
  await page.getByRole("link", { name: /Download meeting report/ }).click();
  await expect.poll(async () => (await downloads()).length, { timeout: 30_000 }).toBe(4);
  expect((await downloads()).every(([, state]) => state === "completed")).toBe(true);
  for (const [name] of await downloads()) expect(fs.statSync(path.join(root, `dl-${name}`)).size, name).toBeGreaterThan(0);

  const report = fs.readFileSync(path.join(root, `dl-Statutory_Audit_Report_${X.financialYear.replace(" ", "_")}.md`), "utf8");
  expect(report).toContain(`**Period Covered:** ${A.monthKey}`);
  expect(report).toContain(`totaling **${A.exportOutflows}**`);
  expect(report).toContain("DRAFT — UNLICENSED COPY");
  await evidence(page, info, "ui-010-downloads");
});

test("SAN-UI-012 matching a bank debit to a register row of a different amount is warned or refused [DEF-SAN-010]", async () => {
  test.fail(true, "DEF-SAN-010: Match to Register Entry accepts any amount without a warning");
  const months = (await desk.api(`/workspaces/${(await society()).id}/months`)).months;
  const target = months.find((m: any) => m.unrecorded_count > 0);
  await openMonth(page, monthLabel(target.month_key));
  await openTab(page, /Unrecorded Bank Debits/);
  await page.getByRole("button", { name: "Resolve" }).first().click();
  const panel = page.getByRole("region", { name: "Resolve unrecorded bank debit" });
  await panel.locator("#res-type-select").selectOption("MATCH_REGISTER");
  const debit = (await panel.innerText()).match(/₹[\d,]+\.\d\d/)![0];
  const choices = await panel.locator("#res-expense-select option").evaluateAll((opts) =>
    opts.map((o) => ({ value: (o as HTMLOptionElement).value, text: o.textContent || "" })));
  const wrong = choices.find((c) => c.value && !c.text.includes(debit));
  test.info().annotations.push({ type: "pool", description: `${choices.length - 1} register rows offered` });
  if (!wrong) throw new Error(`Setup: no register row with a different amount is offered (${choices.length - 1} rows)`);
  await panel.locator("#res-expense-select").selectOption(wrong.value);
  await panel.getByPlaceholder(/Required audit note/).fill("QA: deliberately wrong pairing");
  await panel.getByRole("button", { name: "Save Override" }).click();
  await waitIdle(page);
  const refused = await panel.getByRole("alert").filter({ hasText: /amount|differ/i }).count();
  if (!refused) {
    await openTab(page, /Matched & Vouching/);
    await page.getByRole("button", { name: /Undo/ }).first().click();
    await waitIdle(page);
  }
  expect(refused, "mismatched amount warned or refused").toBeGreaterThan(0);
});

test("SAN-UI-013 the source folder was never modified", async () => {
  expect(snapshot(SOURCE_DIR)).toEqual(sourceBefore);
  expect(desk.consoleErrors.filter((e) => !/status of (400|409|423)/.test(e))).toEqual([]);
});
