/**
 * QA-SYN: open defects from desktop QA, reproduced on synthetic data in the real Electron app.
 * Every case asserts the correct behaviour and is marked `test.fail` while the defect is open.
 * Run: npm --prefix frontend run test:defects
 */
import { test, expect, type Page } from "@playwright/test";
import { execFileSync, spawn } from "node:child_process";
import fs from "node:fs";
import http from "node:http";
import os from "node:os";
import path from "node:path";
import { closeDesktop, launchDesktop, waitIdle, type DesktopApp } from "../e2e-real/sanvi/harness";

test.describe.configure({ mode: "serial" });

let desk: DesktopApp;
let page: Page;
let root: string;
let ws: string;
let userData: string;

test.beforeAll(async () => {
  test.setTimeout(180_000);
  root = fs.mkdtempSync(path.join(os.tmpdir(), "rwa-known-defects-"));
  ws = path.join(root, "ws");
  userData = path.join(root, "userData");
  fs.mkdirSync(path.join(ws, "register"), { recursive: true });
  fs.mkdirSync(userData);
  fs.writeFileSync(path.join(ws, "HDFC_Operating.csv"), [
    "HDFC BANK",
    "Account No: 50100778899001",
    "Date,Narration,Chq./Ref.No.,Value Dt,Withdrawal Amt.,Deposit Amt.,Closing Balance",
    "05/04/2026,NEFT-BIG VENDOR,R1,05/04/2026,30000.00,0.00,470000.00",
    "09/04/2026,NEFT-MYSTERY PAYEE,R2,09/04/2026,4100.00,0.00,465900.00",
  ].join("\n"));
  fs.writeFileSync(path.join(ws, "register", "Expense_tracker_2026.csv"), [
    "date,Month,Quarter,Category,Subcategory,Description,Amount,Payment Method,Vendor Name,Receipt Number,Approved By",
    "2026-04-05,April,Q1,Maintenance & Repairs,Civil Works,Big repair,30000,NEFT,Big Vendor,,",
    "2026-04-07,April,Q1,Housekeeping,Cleaning Supplies,Tea and snacks,1234.56,Cash,Corner Shop,,Treasurer",
    "2026-04-08,April,Q1,Utilities,Water Tankers,Water,2500,NEFT,Water Co,,Treasurer",
  ].join("\n"));
  desk = await launchDesktop(userData);
  page = desk.page;
  await page.getByLabel("Society / RWA Name").fill("Synthetic Defects RWA");
  await page.getByLabel("Local Workspace Folder Path").fill(ws);
  await page.getByRole("button", { name: /Import, Verify & Reconcile All Months/ }).click();
  await page.getByRole("button", { name: /Open Monthly Audit Workbench|Skip Warnings/ }).click({ timeout: 120_000 });
  await expect(page.getByRole("heading", { level: 1, name: "Apr 2026" })).toBeVisible();
  await waitIdle(page);
});

test.afterAll(async () => {
  await closeDesktop(desk);
  fs.rmSync(root, { recursive: true, force: true });
});

const baseUrl = () => page.evaluate(() => (window as any).desktopBridge.getApiBaseUrl() as string);
const raw = async (opts: http.RequestOptions, body?: string) => {
  const port = Number(new URL(await baseUrl()).port);
  return new Promise<{ status: number; body: string }>((resolve) => {
    const req = http.request({ host: "127.0.0.1", port, ...opts }, (res) => {
      let data = "";
      res.on("data", (c) => (data += c));
      res.on("end", () => resolve({ status: res.statusCode || 0, body: data }));
    });
    req.on("error", (e) => resolve({ status: 0, body: e.message }));
    if (body) req.write(body);
    req.end();
  });
};
function childProcesses(rootPid: number): { pid: number; cmd: string }[] {
  const rows = execFileSync("/bin/ps", ["-axo", "pid=,ppid=,command="]).toString().split("\n")
    .map((l) => l.match(/^\s*(\d+)\s+(\d+)\s+(.*)$/)).filter(Boolean)
    .map((m) => ({ pid: Number(m![1]), ppid: Number(m![2]), cmd: m![3] }));
  const out: { pid: number; cmd: string }[] = [];
  const queue = [rootPid];
  while (queue.length) {
    const parent = queue.shift()!;
    for (const r of rows) if (r.ppid === parent) { out.push(r); queue.push(r.pid); }
  }
  return out;
}
const engines = () => childProcesses(desk.app.process().pid!).filter((p) => /rwa-audit-backend|rwa_audit\.api\.entry/.test(p.cmd));

test("QA-SYN-02 the Approval Control 'Go to' button shows the flagged payment", async () => {
  test.fail(true, "QA-SYN-02: it opens the Unmatched tab even when the flagged row is matched");
  await page.getByRole("tab", { name: /Audit Controls/ }).click();
  await page.getByRole("button", { name: /^Go to \w+ tab$/ }).first().click();
  await expect(page.getByRole("table").first()).toContainText("Big Vendor", { timeout: 3_000 });
});

test("QA-SYN-05 a negative petty-cash closing balance raises an audit finding", async () => {
  test.fail(true, "QA-SYN-05: closing imprest goes negative silently");
  await page.getByRole("tab", { name: /Credit Card, Cash & TDS/ }).click();
  await expect(page.locator("main")).toContainText(/Closing Imprest\s*-₹1,234\.56/);
  await page.getByRole("tab", { name: /Audit Controls/ }).click();
  await expect(page.locator("main")).toContainText(/petty cash|imprest/i, { timeout: 3_000 });
});

test("QA-SYN-10 an amount written as 1e9 is not accepted as ₹100 crore", async () => {
  test.fail(true, "QA-SYN-10: scientific notation is parsed as a number");
  await page.getByRole("button", { name: "2. Log Expense" }).click();
  await page.getByLabel("Expense Date *").fill("2026-06-10");
  await page.getByLabel("Amount (₹) *").fill("1e9");
  await page.getByLabel("Vendor / Payee").fill("Exponent Probe");
  await page.getByLabel("Approved By").fill("Treasurer");
  await page.getByRole("button", { name: "Save Expense" }).click();
  await expect(page.getByRole("alert").filter({ hasText: /valid/i })).toBeVisible({ timeout: 3_000 });
});

test("QA-SYN-03a an absurdly large amount gets a readable error, not 'Internal Server Error'", async () => {
  test.fail(true, "QA-SYN-03: the engine returns HTTP 500");
  await page.getByRole("button", { name: "Clear", exact: true }).click();
  await page.getByLabel("Expense Date *").fill("2026-06-11");
  await page.getByLabel("Amount (₹) *").fill("999999999999999999");
  await page.getByLabel("Vendor / Payee").fill("Huge Probe");
  await page.getByLabel("Approved By").fill("Treasurer");
  await page.getByRole("button", { name: "Save Expense" }).click();
  const alert = page.getByRole("alert").filter({ hasNotText: /require MC/ }).first();
  await expect(alert).toBeVisible();
  await expect(alert).not.toContainText("Internal Server Error", { timeout: 3_000 });
});

test("QA-SYN-03b an export that cannot be written explains why", async () => {
  test.fail(true, "QA-SYN-03: the UI shows only 'Internal Server Error'");
  const blocker = path.join(ws, "audit_output", "consolidated", "Statutory_Audit_Pack_FY_2026-27.xlsx");
  fs.mkdirSync(blocker, { recursive: true });
  try {
    await page.getByRole("button", { name: "4. Export Pack" }).click();
    await page.getByRole("button", { name: /Stitch Period & Generate Statutory Audit Pack/ }).click();
    const alert = page.getByRole("alert").filter({ hasText: /./ }).last();
    await expect(alert).toBeVisible({ timeout: 60_000 });
    await expect(alert).not.toContainText("Internal Server Error", { timeout: 3_000 });
  } finally {
    fs.rmSync(blocker, { recursive: true, force: true });
  }
});

test("QA-SYN-08 navigation to a look-alike address (engine-url@other-host) is blocked", async () => {
  test.fail(true, "QA-SYN-08: the will-navigate guard only checks the URL prefix");
  await desk.app.evaluate(({ BrowserWindow }) => {
    (global as any).nav = [];
    BrowserWindow.getAllWindows()[0].webContents.on("will-navigate", (e, url) => (global as any).nav.push([url, e.defaultPrevented]));
  });
  await page.evaluate(() => { location.href = (window as any).desktopBridge.getApiBaseUrl() + "@qa-invalid.invalid/"; });
  await page.waitForTimeout(1_500);
  const last = await desk.app.evaluate(() => (global as any).nav.at(-1));
  if (!page.url().startsWith(await baseUrl().catch(() => "x"))) await page.goBack().catch(() => undefined);
  expect(last?.[1]).toBe(true);
});

test("QA-SYN-07a the local engine rejects requests with a foreign Host header", async () => {
  test.fail(true, "QA-SYN-07: no Host header check (DNS-rebinding exposure)");
  const res = await raw({ path: "/workspaces", method: "GET", headers: { Host: "attacker.example" } });
  expect(res.status).toBeGreaterThanOrEqual(400);
});

test("QA-SYN-07b the local engine rejects a cross-site form POST", async () => {
  test.fail(true, "QA-SYN-07: a simple multipart POST from another origin is processed");
  const id = (await desk.api("/workspaces")).workspaces[0].id;
  const form = [
    "--x", 'Content-Disposition: form-data; name="txn_date"', "", "2026-06-01",
    "--x", 'Content-Disposition: form-data; name="category"', "", "Utilities",
    "--x", 'Content-Disposition: form-data; name="amount_inr"', "", "1",
    "--x", 'Content-Disposition: form-data; name="vendor_name"', "", "CrossSiteProbe",
    "--x--", "",
  ].join("\r\n");
  const res = await raw({
    path: `/workspaces/${id}/expenses`, method: "POST",
    headers: { Origin: "https://attacker.example", "Content-Type": "multipart/form-data; boundary=x", "Content-Length": Buffer.byteLength(form) },
  }, form);
  expect(res.status).toBeGreaterThanOrEqual(400);
});

test("QA-SYN-06 a second app instance cannot open the same audit database", async () => {
  test.fail(true, "QA-SYN-06: no single-instance lock");
  const exe = desk.app.process().spawnfile;
  const args = desk.app.process().spawnargs.slice(1).filter((a) => !a.startsWith("--remote-debugging") && !a.startsWith("--inspect"));
  const env = { ...process.env };
  delete env.ELECTRON_RUN_AS_NODE;
  const second = spawn(exe, args, { env, stdio: "ignore" });
  let ownEngines: { pid: number; cmd: string }[] = [];
  try {
    await new Promise((r) => setTimeout(r, 12_000));
    ownEngines = second.exitCode === null ? childProcesses(second.pid!).filter((p) => /rwa-audit-backend|rwa_audit\.api\.entry/.test(p.cmd)) : [];
    expect(second.exitCode !== null || ownEngines.length === 0, "second instance exited or started no engine").toBe(true);
  } finally {
    // Collect before killing: a force-quit app orphans its engine (QA-SYN-09).
    const leftovers = second.exitCode === null ? childProcesses(second.pid!) : [];
    if (second.exitCode === null) second.kill("SIGKILL");
    for (const p of [...ownEngines, ...leftovers]) { try { process.kill(p.pid, "SIGKILL"); } catch { /* gone */ } }
  }
});

test("QA-SYN-01 if the engine dies, the app restarts it or says so clearly", async () => {
  test.fail(true, "QA-SYN-01: the UI shows 'Failed to fetch' and empty data");
  const victims = engines();
  test.info().annotations.push({ type: "engines", description: victims.map((p) => `${p.pid} ${p.cmd.slice(0, 80)}`).join(" | ") });
  if (victims.length === 0) { test.fail(false); throw new Error("Setup: engine process not found under the app"); }
  for (const p of victims.reverse()) process.kill(p.pid, "SIGKILL");
  await page.waitForTimeout(1_500);
  await page.getByRole("button", { name: "3. Monthly Audit" }).click();
  await page.waitForTimeout(3_000);
  const healthy = (await raw({ path: "/health", method: "GET" })).status === 200;
  const text = await page.locator("body").innerText();
  const explained = /engine (has )?stopped|engine is not running|not responding|restart the app/i.test(text) && !/Failed to fetch/.test(text);
  expect(healthy || explained, text.slice(0, 300)).toBe(true);
});

test("QA-SYN-09 force-quitting the app does not leave the engine running", async () => {
  test.fail(true, "QA-SYN-09: the engine survives SIGKILL of the Electron main process");
  await closeDesktop(desk);
  desk = await launchDesktop(userData);
  page = desk.page;
  const url = await baseUrl();
  const running = engines();
  process.kill(desk.app.process().pid!, "SIGKILL");
  await new Promise((r) => setTimeout(r, 4_000));
  const alive = await fetch(`${url}/health`).then((r) => r.ok).catch(() => false);
  for (const p of running) { try { process.kill(p.pid, "SIGKILL"); } catch { /* gone */ } }
  expect(alive, "engine still answering after the app was killed").toBe(false);
});
