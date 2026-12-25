/**
 * Real-data desktop harness. Every run works on a fresh temp COPY of the source workspace
 * and an isolated Electron userData folder; the source folder is only ever read.
 */
import { _electron as electron, expect, type ElectronApplication, type Locator, type Page, type TestInfo } from "@playwright/test";
import { execFileSync } from "node:child_process";
import crypto from "node:crypto";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import { fileURLToPath } from "node:url";

const here = path.dirname(fileURLToPath(import.meta.url));
export const repoRoot = path.resolve(here, "..", "..", "..");
const desktopDir = path.join(repoRoot, "desktop");
const python = path.join(repoRoot, "backend", ".venv", "bin", "python");

export const SOURCE_DIR = process.env.SANVI_AUDIT_SOURCE || path.join(os.homedir(), "Documents", "SanviAudit");
const EXPECTED_FILE = process.env.SANVI_AUDIT_EXPECTED || path.join(repoRoot, "qa-private", "sanvi", "expected.json");
export const CARD_PDF_PASSWORD = process.env.SANVI_CC_PDF_PASSWORD || "";

export type Expected = any;

export function loadExpected(): Expected {
  if (!fs.existsSync(SOURCE_DIR)) throw new Error(`Real-data source folder not found: ${SOURCE_DIR}`);
  if (!fs.existsSync(EXPECTED_FILE)) throw new Error(`Expected-state file not found: ${EXPECTED_FILE}`);
  return JSON.parse(fs.readFileSync(EXPECTED_FILE, "utf8"));
}

function walk(dir: string): string[] {
  const out: string[] = [];
  for (const entry of fs.readdirSync(dir, { withFileTypes: true })) {
    const full = path.join(dir, entry.name);
    if (entry.isDirectory()) out.push(...walk(full));
    else if (entry.name !== ".DS_Store") out.push(full);
  }
  return out.sort();
}

/** sha256 of every file (relative path -> hash) so writes to the source are caught. */
export function snapshot(dir: string): Record<string, string> {
  return Object.fromEntries(
    walk(dir).map((file) => [
      path.relative(dir, file),
      crypto.createHash("sha256").update(fs.readFileSync(file)).digest("hex"),
    ])
  );
}

export function copyWorkspace(): { root: string; ws: string } {
  const root = fs.mkdtempSync(path.join(os.tmpdir(), "sanvi-qa-"));
  const ws = path.join(root, path.basename(SOURCE_DIR));
  fs.cpSync(SOURCE_DIR, ws, { recursive: true, filter: (src) => path.basename(src) !== ".DS_Store" });
  return { root, ws };
}

function newestMtime(dir: string, pattern: RegExp): number {
  return walk(dir).filter((f) => pattern.test(f)).reduce((max, f) => Math.max(max, fs.statSync(f).mtimeMs), 0);
}

/** Electron loads frontend/dist and (if present) the PyInstaller sidecar, not the source. */
function assertBuildsAreCurrent() {
  const dist = path.join(repoRoot, "frontend", "dist", "index.html");
  if (!fs.existsSync(dist) || fs.statSync(dist).mtimeMs < newestMtime(path.join(repoRoot, "frontend", "src"), /\.(tsx?|css)$/)) {
    throw new Error("frontend/dist is older than frontend/src. Run: npm --prefix frontend run build");
  }
  const sidecar = path.join(desktopDir, "resources", "backend", process.platform === "win32" ? "rwa-audit-backend.exe" : "rwa-audit-backend");
  if (fs.existsSync(sidecar) && fs.statSync(sidecar).mtimeMs < newestMtime(path.join(repoRoot, "backend", "rwa_audit"), /\.py$/)) {
    throw new Error("The desktop sidecar is older than backend/rwa_audit. Run: backend/.venv/bin/python desktop/scripts/build_sidecar.py");
  }
}

export interface DesktopApp {
  app: ElectronApplication;
  page: Page;
  consoleErrors: string[];
  api<T = any>(route: string, init?: { method?: string; body?: unknown }): Promise<T>;
}

export async function launchDesktop(userData: string): Promise<DesktopApp> {
  const packaged = process.env.RWA_QA_PACKAGED_APP;
  if (!packaged) assertBuildsAreCurrent();
  const devElectron =
    process.platform === "darwin"
      ? path.join(desktopDir, "node_modules", "electron", "dist", "Electron.app", "Contents", "MacOS", "Electron")
      : process.platform === "win32"
        ? path.join(desktopDir, "node_modules", "electron", "dist", "electron.exe")
        : path.join(desktopDir, "node_modules", "electron", "dist", "electron");
  const env = { ...process.env };
  delete env.ELECTRON_RUN_AS_NODE;
  const app = await electron.launch({
    executablePath: packaged || devElectron,
    args: packaged ? [`--user-data-dir=${userData}`] : [desktopDir, `--user-data-dir=${userData}`],
    env,
  });
  const actualUserData = await app.evaluate(({ app }) => app.getPath("userData"));
  if (fs.realpathSync(actualUserData) !== fs.realpathSync(userData)) {
    await app.close();
    throw new Error(`Electron is not using the isolated userData folder (${actualUserData})`);
  }
  let page: Page | undefined;
  const deadline = Date.now() + 60_000;
  while (!page && Date.now() < deadline) {
    page = app.windows().find((w) => w.url().startsWith("http://127.0.0.1:"));
    if (!page) await new Promise((r) => setTimeout(r, 250));
  }
  if (!page) throw new Error("The main window never loaded");
  page.setDefaultTimeout(20_000);
  const consoleErrors: string[] = [];
  page.on("console", (m) => { if (m.type() === "error") consoleErrors.push(m.text()); });
  page.on("pageerror", (e) => consoleErrors.push(`pageerror: ${e.message}`));
  page.on("dialog", (d) => d.accept());
  const api = async (route: string, init: { method?: string; body?: unknown } = {}) =>
    page!.evaluate(async ({ route, init }) => {
      const res = await fetch((window as any).desktopBridge.getApiBaseUrl() + route, {
        method: init.method || "GET",
        headers: init.body ? { "Content-Type": "application/json" } : undefined,
        body: init.body ? JSON.stringify(init.body) : undefined,
      });
      if (!res.ok) throw new Error(`${route} -> ${res.status} ${await res.text()}`);
      return res.json();
    }, { route, init });
  return { app, page, consoleErrors, api };
}

/** Close the app; if it hangs or already died, kill it so teardown never blocks the run. */
export async function closeDesktop(desk: DesktopApp | undefined) {
  if (!desk) return;
  let proc: ReturnType<ElectronApplication["process"]> | undefined;
  try { proc = desk.app.process(); } catch { return; }
  const closed = desk.app.close().then(() => true).catch(() => false);
  const done = await Promise.race([closed, new Promise<boolean>((r) => setTimeout(() => r(false), 15_000))]);
  if (!done && proc?.exitCode === null) proc.kill("SIGKILL");
}

/** Replace the native folder/file dialog: the UI and IPC path are still exercised. */
export async function answerNextDialog(app: ElectronApplication, paths: string[]) {
  await app.evaluate(({ dialog }, p) => {
    dialog.showOpenDialog = async () => ({ canceled: p.length === 0, filePaths: p });
  }, paths);
}

export async function evidence(page: Page, testInfo: TestInfo, name: string) {
  const file = testInfo.outputPath(`${name}.png`);
  await page.screenshot({ path: file, fullPage: true });
  await testInfo.attach(name, { path: file, contentType: "image/png" });
}

export function approveRegister(register: string, monthKey: string, minRupees: number, approver: string): number {
  return Number(
    execFileSync(python, [path.join(here, "xlsx_tool.py"), "approve", register, monthKey, String(minRupees), approver]).toString().trim()
  );
}

export function readWorkbook(file: string): Record<string, unknown[][]> {
  return JSON.parse(execFileSync(python, [path.join(here, "xlsx_tool.py"), "dump", file], { maxBuffer: 64 * 1024 * 1024 }).toString());
}

export interface RegisterSummary {
  rows: number;
  fyRows: number;
  fyPaise: number;
  months: Record<string, { count: number; paise: number }>;
  vendors: string[];
}

/** Independent oracle computed straight from the spreadsheet, not through the app. */
export function registerSummary(file: string, fyStartYear: number): RegisterSummary {
  return JSON.parse(execFileSync(python, [path.join(here, "xlsx_tool.py"), "register-summary", file, String(fyStartYear)]).toString());
}

/** Indian-grouped rupees, e.g. 12345678 -> ₹1,23,456.78 (independent of the app's formatter). */
export function inr(paise: number): string {
  const sign = paise < 0 ? "-" : "";
  const abs = Math.abs(paise);
  const rupees = String(Math.floor(abs / 100));
  const last3 = rupees.slice(-3);
  const rest = rupees.slice(0, -3).replace(/\B(?=(\d{2})+(?!\d))/g, ",");
  return `${sign}₹${rest ? `${rest},${last3}` : last3}.${String(abs % 100).padStart(2, "0")}`;
}

export function monthLabel(monthKey: string): string {
  const [y, m] = monthKey.split("-").map(Number);
  return `${["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"][m - 1]} ${y}`;
}

// ---------- UI vocabulary for the Monthly Audit screen ----------

export const viewer = (page: Page) => page.getByRole("region", { name: "Receipt viewer" }).or(page.locator('[aria-label="Receipt viewer"]')).first();

export async function openMonth(page: Page, label: string) {
  await page.getByRole("button", { name: "3. Monthly Audit" }).click();
  await page.getByRole("complementary", { name: "Audit months" }).getByRole("button", { name: new RegExp(`^${label}`) }).click();
  await expect(page.getByRole("heading", { level: 1, name: label, exact: true })).toBeVisible();
  await waitIdle(page);
  await expect(page.getByText(/Outflows: ₹/).first()).toBeVisible();
}

export async function openTab(page: Page, name: RegExp) {
  await page.getByRole("tab", { name }).click();
  await expect(page.getByRole("tab", { name })).toHaveAttribute("aria-selected", "true");
}

export async function waitIdle(page: Page) {
  await expect(page.locator("body")).not.toContainText(
    /Refreshing & reconciling|Saving\.\.\.|Linking\.\.\.|Linking…|Re-reading…|Loading financial-year bills|Loading \w{3} \d{4} audit records/,
    { timeout: 120_000 }
  );
}

/** The matched-table control for one register row (a plain row or one entry of a split payment). */
export function matchedEntry(page: Page, row: number): Locator {
  const split = page.locator("div[aria-selected]").filter({ hasText: new RegExp(`Row #${row} ·`) });
  const plain = page.getByRole("row").filter({ hasText: `(Row #${row})` });
  return split.or(plain).first();
}

export async function selectExpense(page: Page, row: number) {
  const entry = matchedEntry(page, row);
  await entry.scrollIntoViewIfNeeded();
  const button = entry.getByRole("button", { name: /^(Attach Bill|View \/ Change Bill|Selected)$/ }).first();
  if ((await button.textContent())?.trim() === "Selected") {
    // Re-select from scratch: the viewer can keep stale link state for the selected row (DEF-SAN-004).
    await page.getByRole("button", { name: /^(Attach Bill|View \/ Change Bill)$/ }).first().click();
  }
  await button.click();
  await expect(entry.getByRole("button", { name: "Selected" })).toBeVisible();
}

export async function showBill(page: Page, voucherCode: string) {
  const v = viewer(page);
  const all = v.getByRole("button", { name: /^All \(\d+\)$/ });
  if ((await all.getAttribute("aria-pressed")) !== "true") await all.click();
  const search = v.getByLabel("Filter receipts by filename, voucher code, or text read from the bill");
  await search.fill(voucherCode);
  const thumbs = v.getByRole("group", { name: "All bills" });
  if (!(await thumbs.isVisible())) await v.getByRole("button", { name: /^Expand Receipt thumbnails/ }).click();
  await thumbs.getByRole("button", { name: new RegExp(`^${voucherCode} `) }).click();
  await expect(v.getByText(voucherCode, { exact: true }).first()).toBeVisible();
  await search.fill("");
}

export async function setBillTotal(page: Page, rupees: string) {
  const v = viewer(page);
  const expand = v.getByRole("button", { name: /^Expand Read text/ });
  if (await expand.count()) await expand.click();
  await v.getByLabel("Amount (₹)").fill(rupees);
  await v.getByRole("button", { name: "Save", exact: true }).click();
  await waitIdle(page);
}

export async function entryStatus(page: Page, row: number): Promise<string> {
  return (await matchedEntry(page, row).innerText()).replace(/\s+/g, " ");
}
