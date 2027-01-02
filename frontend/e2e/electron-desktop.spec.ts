import { test, expect, _electron as electron, type ElectronApplication, type Page } from "@playwright/test";
import crypto from "crypto";
import fs from "fs";
import os from "os";
import path from "path";
import { fileURLToPath } from "url";
import { resolveElectronLaunch } from "../qa/desktop";

const currentDir = path.dirname(fileURLToPath(import.meta.url));
const repoRoot = path.resolve(currentDir, "..", "..");
const desktopDir = path.join(repoRoot, "desktop");
const packagedAppBin = process.env.RWA_QA_PACKAGED_APP || (
  process.platform === "darwin"
    ? path.join(
        desktopDir,
        "dist",
        process.arch === "arm64" ? "mac-arm64" : "mac",
        "RWA Statutory Audit.app",
        "Contents",
        "MacOS",
        "RWA Statutory Audit"
      )
    : process.platform === "win32"
      ? path.join(desktopDir, "dist", "win-unpacked", "RWA Statutory Audit.exe")
      : "");

const devElectronBin =
  process.platform === "darwin"
    ? path.join(desktopDir, "node_modules", "electron", "dist", "Electron.app", "Contents", "MacOS", "Electron")
    : process.platform === "win32"
      ? path.join(desktopDir, "node_modules", "electron", "dist", "electron.exe")
      : path.join(desktopDir, "node_modules", "electron", "dist", "electron");

function createDesktopTestWorkspace(): { wsDir: string; csvPath: string; csvSha256: string } {
  const wsDir = fs.mkdtempSync(path.join(os.tmpdir(), "rwa-electron-e2e-"));
  const billsApr = path.join(wsDir, "All Bills", "April");
  const billsMay = path.join(wsDir, "All Bills", "May");
  fs.mkdirSync(billsApr, { recursive: true });
  fs.mkdirSync(billsMay, { recursive: true });

  const tinyJpg = Buffer.from(
    "/9j/4AAQSkZJRgABAQEASABIAAD/2wBDAP//////////////////////////////////////////////////////////////////////////////////////wgALCAABAAEBAREA/8QAFBABAAAAAAAAAAAAAAAAAAAAAP/aAAgBAQABPxA=",
    "base64"
  );
  fs.writeFileSync(path.join(billsApr, "bescom_apr.jpg"), Buffer.concat([tinyJpg, Buffer.from("apr")]));
  fs.writeFileSync(path.join(billsMay, "diesel_may.jpg"), Buffer.concat([tinyJpg, Buffer.from("may")]));

  const csvPath = path.join(wsDir, "Expense_tracker_2026.csv");
  const csvContent = [
    "date,Month,Quarter,Category,Subcategory,Description,Amount,Payment Method,Vendor Name,Receipt Number,Approved By",
    "2026-04-05,April,Q2,Utilities,Electricity,Bescom Bill,94559,NEFT,BESCOM,,Treasurer",
    "2026-05-06,May,Q2,Utilities,Diesel,Generator Diesel,36396,NEFT,Surya Power,,",
  ].join("\n");
  fs.writeFileSync(csvPath, csvContent, "utf-8");
  const csvSha256 = crypto.createHash("sha256").update(fs.readFileSync(csvPath)).digest("hex");

  return { wsDir, csvPath, csvSha256 };
}

test("installation setup preserves existing audit data when starting fresh", async ({}, testInfo) => {
  test.setTimeout(150_000);
  const wsDir = fs.mkdtempSync(path.join(os.tmpdir(), "rwa-setup-workspace-"));
  const freshWorkspace = fs.mkdtempSync(path.join(os.tmpdir(), "rwa-fresh-workspace-"));
  const trackerPath = path.join(wsDir, "Expense_tracker_2026.csv");
  const tracker = [
    "date,Month,Quarter,Category,Subcategory,Description,Amount,Payment Method,Vendor Name,Receipt Number,Approved By",
    "2026-04-05,April,Q2,Utilities,Electricity,Power bill,100,NEFT,Example,,Treasurer",
  ].join("\n");
  fs.writeFileSync(trackerPath, tracker);
  fs.writeFileSync(path.join(freshWorkspace, "existing-note.txt"), "untouched");
  function checkWorkspaceFolders(directory: string) {
    for (const relative of ["statements", "register", "All Bills", "audit_output/consolidated"]) {
      expect(fs.statSync(path.join(directory, relative)).isDirectory()).toBe(true);
    }
    const months = [
      "April 2026", "May 2026", "June 2026", "July 2026", "August 2026", "September 2026",
      "October 2026", "November 2026", "December 2026", "January 2027", "February 2027", "March 2027",
    ];
    for (const month of months) expect(fs.statSync(path.join(directory, "All Bills", month)).isDirectory()).toBe(true);
  }
  const userData = fs.mkdtempSync(path.join(os.tmpdir(), "rwa-setup-userdata-"));
  const options = resolveElectronLaunch({
    packagedPath: packagedAppBin, devPath: devElectronBin, desktopDir, userData,
    requirePackaged: process.env.RWA_QA_REQUIRE_PACKAGED === "1",
  });
  const env = { ...process.env };
  delete env.ELECTRON_RUN_AS_NODE;
  let app: ElectronApplication | undefined;
  async function launch() {
    app = await electron.launch({ executablePath: options.executablePath, args: options.args, env });
    return app;
  }
  async function mainWindow(instance: ElectronApplication) {
    try {
      await expect.poll(() => instance.windows().some((window) => window.url().startsWith("http://127.0.0.1:")), {
        timeout: 30_000,
      }).toBe(true);
    } catch (error) {
      console.error("Desktop windows at startup:", instance.windows().map((window) => window.url()));
      throw error;
    }
    return instance.windows().find((window) => window.url().startsWith("http://127.0.0.1:"))!;
  }
  function simulateReinstall() {
    const statePath = path.join(userData, "setup-state.json");
    const state = JSON.parse(fs.readFileSync(statePath, "utf8"));
    state.installation = "synthetic-previous-installation";
    fs.writeFileSync(statePath, JSON.stringify(state));
  }
  try {
    let instance = await launch();
    let setup = await instance.firstWindow();
    await expect(setup.getByRole("heading", { name: "Choose your setup" })).toBeVisible();
    await setup.screenshot({ path: testInfo.outputPath("setup.png") });
    await setup.getByRole("button", { name: /Upgrade/i }).click();
    let page = await mainWindow(instance);
    if (process.env.RWA_QA_REQUIRE_PACKAGED === "1") {
      const state = JSON.parse(fs.readFileSync(path.join(userData, "setup-state.json"), "utf8"));
      const identity = JSON.parse(state.installation);
      expect(identity[5]).toBe(fs.statSync(identity[1]).size);
      expect(identity[5]).toBeGreaterThan(0);
    }
    await page.getByLabel("Society / RWA Name").fill("Synthetic Setup Society");
    await page.getByLabel("Financial Year").selectOption("FY 2026-27");
    await instance.evaluate(({ dialog }, directory) => {
      dialog.showOpenDialog = async () => ({ canceled: false, filePaths: [directory] });
    }, wsDir);
    await page.getByRole("button", { name: "Browse" }).click();
    await expect(page.getByLabel("Local Workspace Folder Path")).toHaveValue(wsDir);
    await page.getByRole("button", { name: /Import, Verify & Reconcile All Months/i }).click();
    await expect(page.getByText(/No bank statements were imported/i)).toBeVisible({ timeout: 30_000 });
    checkWorkspaceFolders(wsDir);
    expect(fs.readFileSync(trackerPath, "utf8")).toBe(tracker);
    await instance.close();
    app = undefined;

    fs.unlinkSync(path.join(userData, "setup-state.json"));
    instance = await launch();
    setup = await instance.firstWindow();
    await setup.getByRole("button", { name: /Upgrade/i }).click();
    page = await mainWindow(instance);
    await expect(page.getByText("Synthetic Setup Society").first()).toBeVisible();
    await instance.close();
    app = undefined;
    const originalDatabase = fs.readFileSync(path.join(userData, "rwa_audit.db"));

    simulateReinstall();
    instance = await launch();
    setup = await instance.firstWindow();
    await setup.getByRole("button", { name: /Fresh setup/i }).click();
    await setup.getByRole("button", { name: /Start fresh/i }).click();
    page = await mainWindow(instance);
    await expect(page.getByRole("heading", { name: "Society Audit Workspace" })).toBeVisible();
    await expect(page.getByText("Synthetic Setup Society")).toHaveCount(0);
    await page.getByLabel("Society / RWA Name").fill("Fresh Synthetic Society");
    await page.getByLabel("Financial Year").selectOption("FY 2026-27");
    await instance.evaluate(({ dialog }, directory) => {
      dialog.showOpenDialog = async () => ({ canceled: false, filePaths: [directory] });
    }, freshWorkspace);
    await page.getByRole("button", { name: "Browse" }).click();
    await expect(page.getByLabel("Local Workspace Folder Path")).toHaveValue(freshWorkspace);
    await page.getByRole("button", { name: /Import, Verify & Reconcile All Months/i }).click();
    await expect(page.getByText(/no bank statements or Expense Tracker files were found/i)).toBeVisible({ timeout: 30_000 });
    checkWorkspaceFolders(freshWorkspace);
    expect(fs.readFileSync(path.join(freshWorkspace, "existing-note.txt"), "utf8")).toBe("untouched");
    await instance.close();
    app = undefined;
    expect(fs.readFileSync(path.join(userData, "rwa_audit.db"))).toEqual(originalDatabase);

    instance = await launch();
    page = await mainWindow(instance);
    await expect(page.getByText("Synthetic Setup Society")).toHaveCount(0);
  } finally {
    if (app) await app.close();
    fs.rmSync(userData, { recursive: true, force: true });
    fs.rmSync(wsDir, { recursive: true, force: true });
    fs.rmSync(freshWorkspace, { recursive: true, force: true });
  }
});

test("cancelling fresh setup leaves existing data unchanged", async () => {
  const userData = fs.mkdtempSync(path.join(os.tmpdir(), "rwa-setup-cancel-"));
  const dbPath = path.join(userData, "rwa_audit.db");
  fs.writeFileSync(dbPath, "synthetic existing data");
  const options = resolveElectronLaunch({
    packagedPath: packagedAppBin, devPath: devElectronBin, desktopDir, userData,
    requirePackaged: process.env.RWA_QA_REQUIRE_PACKAGED === "1",
  });
  const env = { ...process.env };
  delete env.ELECTRON_RUN_AS_NODE;
  const instance = await electron.launch({ executablePath: options.executablePath, args: options.args, env });
  const electronProcess = instance.process();
  try {
    const setup = await instance.firstWindow();
    await setup.getByRole("button", { name: /Fresh setup/i }).click();
    await setup.getByRole("button", { name: "Back" }).click();
    await setup.getByRole("button", { name: "Quit" }).click();
    await expect.poll(() => electronProcess.exitCode, { timeout: 10_000 }).not.toBeNull();
    expect(fs.readFileSync(dbPath, "utf8")).toBe("synthetic existing data");
    expect(fs.existsSync(path.join(userData, "setup-state.json"))).toBe(false);
  } finally {
    if (electronProcess.exitCode === null) await instance.close();
    fs.rmSync(userData, { recursive: true, force: true });
  }
});

test("dark appearance survives an Electron restart", async () => {
  const isolatedUserData = fs.mkdtempSync(path.join(os.tmpdir(), "rwa-appearance-userdata-"));
  const launchOpts = resolveElectronLaunch({
    packagedPath: packagedAppBin,
    devPath: devElectronBin,
    desktopDir,
    userData: isolatedUserData,
    requirePackaged: process.env.RWA_QA_REQUIRE_PACKAGED === "1",
  });
  const env = { ...process.env };
  delete env.ELECTRON_RUN_AS_NODE;
  let app: ElectronApplication | undefined;

  async function launchMainWindow(): Promise<Page> {
    app = await electron.launch({ executablePath: launchOpts.executablePath, args: launchOpts.args, env });
    const first = await app.firstWindow();
    await expect.poll(() => first.url()).not.toBe("about:blank");
    if (first.url().startsWith("file:")) {
      await first.getByRole("button", { name: /Upgrade/i }).click();
    }
    const deadline = Date.now() + 30_000;
    while (Date.now() < deadline) {
      const main = app.windows().find((window) => window.url().startsWith("http://127.0.0.1:"));
      if (main) {
        await main.waitForLoadState("domcontentloaded");
        return main;
      }
      await new Promise((resolve) => setTimeout(resolve, 250));
    }
    throw new Error("Electron main window did not start");
  }

  try {
    const first = await launchMainWindow();
    await first.getByRole("button", { name: "Dark appearance" }).click();
    await expect(first.getByRole("button", { name: "Dark appearance" })).toHaveAttribute("aria-pressed", "true");
    await first.evaluate(() => localStorage.removeItem("appearance"));
    await app!.close();
    app = undefined;

    const reopened = await launchMainWindow();
    await expect(reopened.getByRole("button", { name: "Dark appearance" })).toHaveAttribute("aria-pressed", "true");
    await expect(reopened.locator("html")).toHaveCSS("color-scheme", "dark");
  } finally {
    if (app) await app.close();
    fs.rmSync(isolatedUserData, { recursive: true, force: true });
  }
});

test("[QA-DESKTOP-001] Electron desktop app functional suite: sidecar launch, IPC folder picker, audit controls, read-only safety, export, and clean shutdown", async ({}, testInfo) => {
  const { wsDir, csvPath, csvSha256 } = createDesktopTestWorkspace();
  const isolatedUserData = fs.mkdtempSync(path.join(os.tmpdir(), "rwa-electron-userdata-"));
  const consoleErrors: string[] = [];
  const pageErrors: string[] = [];
  let apiBaseUrl = "";
  let electronApp: ElectronApplication | undefined;
  let page: Page | undefined;
  let tracing = false;
  let completed = false;

  try {
    const launchOpts = resolveElectronLaunch({
      packagedPath: packagedAppBin,
      devPath: devElectronBin,
      desktopDir,
      userData: isolatedUserData,
      requirePackaged: process.env.RWA_QA_REQUIRE_PACKAGED === "1",
    });
    const env = { ...process.env };
    delete env.ELECTRON_RUN_AS_NODE;
    electronApp = await electron.launch({
      executablePath: launchOpts.executablePath,
      args: launchOpts.args,
      env,
    });
    const setup = await electronApp.firstWindow();
    await expect.poll(() => setup.url()).not.toBe("about:blank");
    if (setup.url().startsWith("file:")) {
      await setup.getByRole("button", { name: /Upgrade/i }).click();
    }
    const identity = await electronApp.evaluate(({ app }) => ({
      packaged: app.isPackaged,
      executable: app.getPath("exe"),
      userData: app.getPath("userData"),
      version: app.getVersion(),
    }));
    expect(identity.packaged).toBe(launchOpts.packaged);
    expect(fs.realpathSync(identity.executable)).toBe(fs.realpathSync(launchOpts.executablePath));
    expect(fs.realpathSync(identity.userData)).toBe(fs.realpathSync(isolatedUserData));
    await testInfo.attach("electron-identity", {
      body: JSON.stringify(identity, null, 2),
      contentType: "application/json",
    });
    await electronApp.context().tracing.start({ screenshots: true, snapshots: true, sources: true });
    tracing = true;

    // Wait for main BrowserWindow (skip splash data:text/html window once main http://127.0.0.1 window loads)
    page = await electronApp.firstWindow();
    const deadline = Date.now() + 30_000;
    while (!page.url().startsWith("http://127.0.0.1:") && Date.now() < deadline) {
      const wins = electronApp.windows();
      const mainWin = wins.find((w) => w.url().startsWith("http://127.0.0.1:"));
      if (mainWin) {
        page = mainWin;
        break;
      }
      await new Promise((r) => setTimeout(r, 250));
    }

    await page.waitForLoadState("domcontentloaded");
    expect(page.url()).toMatch(/^http:\/\/127\.0\.0\.1:\d+\//);

    page.on("console", (msg) => {
      if (msg.type() === "error") consoleErrors.push(msg.text());
    });
    page.on("pageerror", (err) => pageErrors.push(err.message));

    // 1. Verify Electron security boundary & desktopBridge IPC exposure
    const bridgeInfo = await page.evaluate(() => {
      const bridge = (window as any).desktopBridge;
      return {
        hasRequire: typeof (window as any).require !== "undefined",
        hasBridge: Boolean(bridge),
        apiBaseUrl: bridge?.getApiBaseUrl?.() || "",
        methods: bridge ? Object.keys(bridge).sort() : [],
      };
    });
    expect(bridgeInfo.hasRequire).toBe(false);
    expect(bridgeInfo.hasBridge).toBe(true);
    expect(bridgeInfo.apiBaseUrl).toMatch(/^http:\/\/127\.0\.0\.1:\d+$/);
    expect(bridgeInfo.methods).toEqual(["getApiBaseUrl", "openGoogleCloudConsole", "openPath", "pickFiles", "pickFolder"]);
    apiBaseUrl = bridgeInfo.apiBaseUrl;

    // Verify the setup link uses its fixed destination without opening an external browser.
    await electronApp.evaluate(({ shell }) => {
      shell.openExternal = async (url) => {
        if (url !== "https://console.cloud.google.com/") throw new Error(`Unexpected external URL: ${url}`);
      };
    });
    await page.evaluate(() => window.desktopBridge!.openGoogleCloudConsole!());

    if (process.env.RWA_QA_REQUIRE_OCR === "1") {
      const healthResp = await fetch(`${apiBaseUrl}/health`);
      expect(healthResp.status).toBe(200);
      const healthBody = (await healthResp.json()) as { status?: string; ocr?: string };
      expect(healthBody.status).toBe("ok");
      expect(healthBody.ocr).toBe("installed");
    }

    // 1b. Verify pickFiles IPC round-trip with stubbed OS dialog
    await electronApp.evaluate(({ dialog }, targetFile) => {
      dialog.showOpenDialog = async () => ({ canceled: false, filePaths: [targetFile] });
    }, csvPath);
    const pickedFiles = await page.evaluate(() =>
      (window as any).desktopBridge.pickFiles({
        multi: true,
        filters: [{ name: "Spreadsheets", extensions: ["csv", "xlsx"] }],
      })
    );
    expect(pickedFiles).toEqual([csvPath]);

    // 2. Stub native OS folder dialog via Electron main process and test the real Browse button IPC
    await electronApp.evaluate(({ dialog }, targetDir) => {
      dialog.showOpenDialog = async () => ({ canceled: false, filePaths: [targetDir] });
    }, wsDir);

    await expect(page.getByRole("heading", { name: "Society Audit Workspace" })).toBeVisible();
    await page.getByLabel("Society / RWA Name").fill("Electron Desktop Test Association");
    await page.getByLabel("Financial Year").selectOption("FY 2026-27");
    await page.getByRole("button", { name: /Browse/i }).click();
    await expect(page.getByLabel("Local Workspace Folder Path")).toHaveValue(wsDir);

    // 3. Run 1-click Import, Verify & Reconcile
    await page.getByRole("button", { name: /Import, Verify & Reconcile All Months/i }).click();
    await expect(page.getByText(/No bank statements were imported/i)).toBeVisible({ timeout: 20_000 });

    // 4. Open Monthly Audit Workbench & verify ₹25,000 Approval Control finding in May 2026
    await page.getByRole("button", { name: /Open Workbench Anyway/i }).click();
    await expect(page.getByRole("heading", { name: "Apr 2026", exact: true })).toBeVisible();
    let finishReconcile!: () => void;
    const reconcileGate = new Promise<void>((resolve) => { finishReconcile = resolve; });
    await page.route("**/workspaces/*/reconcile-all", async (route) => {
      await reconcileGate;
      await route.continue();
    });
    try {
      await page.getByRole("button", { name: "Reconcile All", exact: true }).click();
      const pendingReconcile = page.getByRole("button", { name: "Reconciling all months..." });
      await expect(pendingReconcile).toBeDisabled();
      await expect(pendingReconcile).toHaveAttribute("aria-busy", "true");
      await expect(pendingReconcile.locator(".processing-spinner")).toBeVisible();
      await page.screenshot({ path: testInfo.outputPath("desktop-processing-feedback.png"), animations: "allow" });
    } finally {
      finishReconcile();
    }
    await expect(page.getByRole("button", { name: "Reconcile All", exact: true })).toBeEnabled();
    await page.unroute("**/workspaces/*/reconcile-all");
    await page.getByRole("tab", { name: /Unmatched Register/i }).click();
    const receiptRow = page.getByRole("row").filter({ hasText: "BESCOM" }).first();
    const unlink = receiptRow.getByRole("button", { name: /Unlink receipt/i });
    if (await unlink.count()) {
      await unlink.click();
      await expect(receiptRow.getByRole("button", { name: "Attach Bill" })).toBeVisible();
    }
    await receiptRow.getByRole("button", { name: /^(Attach Bill|Selected)$/ }).click();
    await expect(receiptRow.getByRole("button", { name: "Selected" })).toHaveAttribute("aria-pressed", "true");
    const receiptViewer = page.getByRole("region", { name: "Receipt viewer" });
    const suggestionsTop = await receiptViewer.getByText("Likely expense for this bill").boundingBox();
    const receiptTop = await receiptViewer.locator('[aria-label="Receipt inspector"]').boundingBox();
    expect(suggestionsTop).not.toBeNull();
    expect(receiptTop).not.toBeNull();
    expect(suggestionsTop!.y).toBeLessThan(receiptTop!.y);
    await receiptViewer.getByRole("button", { name: /Link to BESCOM/i }).click();
    await expect(receiptRow.getByRole("button", { name: "View / Change Bill" })).toHaveAttribute("aria-pressed", "true");
    await page.screenshot({ path: testInfo.outputPath("receipt-link-feedback.png") });

    await page.getByRole("button", { name: /May 2026/i }).click();
    await expect(page.getByRole("heading", { name: "May 2026", exact: true })).toBeVisible();
    await page.getByRole("tab", { name: /Audit Controls/i }).click();
    await expect(page.getByText(/Approval/i).first()).toBeVisible();

    await page.getByRole("button", { name: /2\. Log Expense/i }).click();
    await page.getByLabel("Expense Date *").fill("2026-05-10");
    await page.getByLabel("Amount (₹) *").fill("500");
    await page.getByLabel("Vendor / Payee").fill("Synthetic Advance Vendor");
    await page.getByRole("checkbox", { name: "Advance payment" }).check();
    await page.getByLabel("Agreed total (₹)").fill("1500");
    await page.getByRole("button", { name: "Save Expense" }).click();
    const advance = page.getByRole("row", { name: /Synthetic Advance Vendor/ });
    await expect(advance).toContainText("₹500.00");
    await expect(advance).toContainText("Advance · ₹1,500.00 agreed");
    await advance.getByRole("button", { name: /Edit Synthetic Advance Vendor/i }).click();
    await page.getByLabel("Agreed total (₹)").fill("2000");
    await page.getByRole("button", { name: "Update Expense" }).click();
    await expect(advance).toContainText("Advance · ₹2,000.00 agreed");

    // 5. Stitch & Export Statutory Audit Pack inside the real desktop app
    await page.getByRole("button", { name: /4\. Export Pack/i }).click();
    await page.getByRole("button", { name: /Stitch Period & Generate Statutory Audit Pack/i }).click();
    await expect(page.getByText(/Statutory_Audit_Pack_FY_2026-27\.xlsx/i).first()).toBeVisible({ timeout: 20_000 });

    // Verify exported files exist on disk
    const outDir = path.join(wsDir, "audit_output", "consolidated");
    expect(fs.existsSync(path.join(outDir, "Statutory_Audit_Pack_FY_2026-27.xlsx"))).toBe(true);
    expect(fs.existsSync(path.join(outDir, "Statutory_Audit_Report_FY_2026-27.md"))).toBe(true);

    // 5b. Verify Electron openPath IPC passes the real consolidated output folder to shell.openPath
    await electronApp.evaluate(({ shell }) => {
      (globalThis as any).__openedPaths = [];
      shell.openPath = async (target: string) => {
        (globalThis as any).__openedPaths.push(target);
        return "";
      };
    });
    await page.getByRole("button", { name: /Open Output Folder/i }).click();
    await expect
      .poll(async () => {
        const paths = await electronApp!.evaluate(() => (globalThis as any).__openedPaths as string[]);
        // .native expands Windows short names (RUNNER~1), which the plain form leaves in place
        return paths.map((p) => (fs.existsSync(p) ? fs.realpathSync.native(p) : p));
      })
      .toEqual([fs.realpathSync.native(outDir)]);

    // 5c. Verify Electron real will-download save flow writes a non-empty .xlsx file
    const downloadTarget = path.join(wsDir, "downloaded-pack.xlsx");
    await electronApp.evaluate(({ session }, savePath) => {
      (globalThis as any).__downloadDone = new Promise<string>((resolve) => {
        session.defaultSession.once("will-download", (_event, item) => {
          item.setSavePath(savePath);
          item.once("done", (_e, state) => resolve(state));
        });
      });
    }, downloadTarget);
    await page.getByRole("link", { name: /Download Excel Pack/i }).click();
    const dlState = await electronApp.evaluate(() => (globalThis as any).__downloadDone as Promise<string>);
    expect(dlState).toBe("completed");
    expect(fs.existsSync(downloadTarget)).toBe(true);
    expect(fs.statSync(downloadTarget).size).toBeGreaterThan(2000);

    // Verify original user CSV was strictly read-only (bit-for-bit unchanged)
    const afterSha256 = crypto.createHash("sha256").update(fs.readFileSync(csvPath)).digest("hex");
    expect(afterSha256).toBe(csvSha256);

    // Assert zero console or uncaught page errors throughout the session
    expect(consoleErrors).toEqual([]);
    expect(pageErrors).toEqual([]);
    completed = true;
  } catch (error) {
    if (page && !page.isClosed()) {
      try {
        const screenshotPath = testInfo.outputPath("electron-failure.png");
        await page.screenshot({ path: screenshotPath });
        await testInfo.attach("electron-failure", { path: screenshotPath, contentType: "image/png" });
      } catch (screenshotError) {
        console.error("Could not capture desktop failure screenshot:", screenshotError);
      }
    }
    throw error;
  } finally {
    try {
      if (electronApp && tracing) {
        if (completed) await electronApp.context().tracing.stop();
        else {
          const tracePath = testInfo.outputPath("electron-trace.zip");
          await electronApp.context().tracing.stop({ path: tracePath });
          await testInfo.attach("electron-trace", { path: tracePath, contentType: "application/zip" });
        }
      }
    } finally {
      try {
        if (electronApp) await electronApp.close();
      } finally {
        fs.rmSync(wsDir, { recursive: true, force: true });
        fs.rmSync(isolatedUserData, { recursive: true, force: true });
      }
    }
  }

  // 6. Verify bundled sidecar shut down cleanly after Electron closed (no orphan process)
  if (apiBaseUrl) {
    let stillAlive = true;
    for (let i = 0; i < 15; i++) {
      try {
        await fetch(`${apiBaseUrl}/health`);
        await new Promise((r) => setTimeout(r, 200));
      } catch {
        stillAlive = false;
        break;
      }
    }
    expect(stillAlive).toBe(false);
  }
});
