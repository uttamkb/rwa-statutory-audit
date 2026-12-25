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
    expect(bridgeInfo.methods).toEqual(["getApiBaseUrl", "openPath", "pickFiles", "pickFolder"]);
    apiBaseUrl = bridgeInfo.apiBaseUrl;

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
    await expect(page.getByText(/Balances Verified & 2 Month\(s\) Reconciled/i)).toBeVisible({ timeout: 20_000 });

    // 4. Open Monthly Audit Workbench & verify ₹25,000 Approval Control finding in May 2026
    await page.getByRole("button", { name: /Open Monthly Audit Workbench/i }).click();
    await expect(page.getByRole("heading", { name: "Apr 2026", exact: true })).toBeVisible();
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
