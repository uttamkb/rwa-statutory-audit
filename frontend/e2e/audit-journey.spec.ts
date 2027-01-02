import { test, expect } from "./qa-fixture";
import fs from "fs";
import os from "os";
import path from "path";

test.use({ video: "on" });

function createTempWorkspace(): string {
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), "rwa-e2e-"));
  const billsApr = path.join(dir, "All Bills", "April");
  const billsMay = path.join(dir, "All Bills", "May");
  fs.mkdirSync(billsApr, { recursive: true });
  fs.mkdirSync(billsMay, { recursive: true });

  // Valid 1x1 JPEG bytes
  const tinyJpg = Buffer.from(
    "/9j/4AAQSkZJRgABAQEASABIAAD/2wBDAP//////////////////////////////////////////////////////////////////////////////////////wgALCAABAAEBAREA/8QAFBABAAAAAAAAAAAAAAAAAAAAAP/aAAgBAQABPxA=",
    "base64"
  );
  fs.writeFileSync(path.join(billsApr, "bescom_april.jpg"), Buffer.concat([tinyJpg, Buffer.from("apr")]));
  fs.writeFileSync(path.join(billsMay, "diesel_may.jpg"), Buffer.concat([tinyJpg, Buffer.from("may")]));

  fs.writeFileSync(
    path.join(dir, "Expense_tracker_2026.csv"),
    [
      "date,Month,Quarter,Category,Subcategory,Description,Amount,Payment Method,Vendor Name,Receipt Number,Approved By",
      "2026-04-05,April,Q2,Utilities,Electricity,Bescom Bill,92557,NEFT,BESCOM,,Treasurer",
      "2026-05-06,May,Q2,Utilities,Diesel,Generator Diesel,35476,NEFT,Example Power,,",
    ].join("\n"),
    "utf-8"
  );
  return dir;
}

test.describe("Background-action processing feedback", () => {
  for (const { appearance, reducedMotion } of [
    { appearance: "light", reducedMotion: "no-preference" },
    { appearance: "light", reducedMotion: "reduce" },
    { appearance: "dark", reducedMotion: "no-preference" },
    { appearance: "dark", reducedMotion: "reduce" },
  ] as const) {
    test(`processing feedback remains clear in ${appearance} with ${reducedMotion} motion`, async ({ page }, testInfo) => {
      const releases: Array<() => void> = [];
      const frames: Array<{ action: string; phase: string; file: string; timeMs: number }> = [];
      async function captureFrame(action: string, phase: string, file = `${phase}-${action}.png`) {
        const timeMs = await page.evaluate(() => performance.now());
        await page.screenshot({ path: testInfo.outputPath(file), animations: "allow" });
        frames.push({ action, phase, file, timeMs });
      }
      async function beginAction(action: string) {
        await captureFrame(action, "before");
        await page.evaluate((name) => {
          document.addEventListener("click", () => performance.mark(`processing:${name}`), { once: true, capture: true });
        }, action);
      }
      async function holdRequest(pattern: string) {
        let release!: () => void;
        let requests = 0;
        const gate = new Promise<void>((resolve) => { release = resolve; });
        releases.push(release);
        await page.route(pattern, async (route) => {
          requests++;
          await gate;
          await route.continue();
        });
        return { release, requests: () => requests };
      }

      await page.emulateMedia({ reducedMotion });
      await page.goto("/");
      if (appearance === "dark") await page.getByRole("button", { name: "Dark appearance" }).click();
      await page.getByLabel("Society / RWA Name").fill("Synthetic Processing Feedback");
      await page.getByLabel("Financial Year").selectOption("FY 2026-27");
      await page.getByLabel("Local Workspace Folder Path").fill(createTempWorkspace());
      await beginAction("import");
      try {
        const importing = await holdRequest("**/workspaces/*/import");
        await page.getByRole("button", { name: /Import, Verify & Reconcile All Months/i }).click();
        const importButton = page.getByRole("button", { name: "Importing statements & verifying running balances..." });
        await expect(importButton).toBeDisabled();
        await expect(importButton).toHaveAttribute("aria-busy", "true");
        const spinner = importButton.locator(".processing-spinner");
        const samples = [];
        for (let index = 0; index < 3; index++) {
          samples.push(await spinner.evaluate((element) => ({
            time: performance.now(),
            animation: getComputedStyle(element).animationName,
            transform: getComputedStyle(element).transform,
            opacity: getComputedStyle(element.closest("button")!).opacity,
          })));
          await captureFrame("import", ["first", "middle", "last"][index], `pending-import-${index}.png`);
          await page.waitForTimeout(200);
        }
        expect(samples.every((sample) => sample.opacity === "1")).toBe(true);
        if (reducedMotion === "reduce") {
          expect(samples.every((sample) => sample.animation === "none")).toBe(true);
        } else {
          expect(samples.every((sample) => sample.animation === "processing-spin")).toBe(true);
          expect(new Set(samples.map((sample) => sample.transform)).size).toBeGreaterThan(1);
        }
        await importButton.press("Enter");
        expect(importing.requests()).toBe(1);
        importing.release();
        await expect(page.getByText(/No bank statements were imported/i)).toBeVisible();
        await expect(page.getByRole("button", { name: /Import, Verify & Reconcile All Months/i })).toBeEnabled();
        await captureFrame("import", "settled", "after-import.png");

        await page.getByRole("button", { name: /Open Workbench Anyway/i }).click();
        const reconciling = await holdRequest("**/workspaces/*/reconcile-all");
        await beginAction("reconcile");
        await page.getByRole("button", { name: "Reconcile All", exact: true }).click();
        const reconcileButton = page.getByRole("button", { name: "Reconciling all months..." });
        await expect(reconcileButton).toBeDisabled();
        await expect(reconcileButton.locator(".processing-spinner")).toBeVisible();
        const refreshButton = page.getByRole("button", { name: /Refresh & Reconcile Apr 2026/ });
        await expect(refreshButton).toBeDisabled();
        await expect(refreshButton.locator(".processing-spinner")).toHaveCount(0);
        await captureFrame("reconcile", "first", "pending-reconcile.png");
        await page.waitForTimeout(200);
        await captureFrame("reconcile", "middle");
        await page.waitForTimeout(200);
        await captureFrame("reconcile", "last");
        reconciling.release();
        await expect(page.getByRole("button", { name: "Reconcile All", exact: true })).toBeEnabled();
        await expect(page.getByText("Reconciled all 2 month(s).", { exact: true })).toBeVisible();
        await captureFrame("reconcile", "settled");

        await page.getByRole("button", { name: "2. Log Expense" }).click();
        await page.getByLabel("Expense Date *").fill("2026-04-12");
        await page.getByLabel("Amount (₹) *").fill("1250");
        await page.getByLabel("Vendor / Payee").fill("Synthetic Cleaning Services");
        const saving = await holdRequest("**/workspaces/*/expenses");
        await beginAction("expense");
        await page.getByRole("button", { name: "Save Expense", exact: true }).click();
        await expect(page.getByRole("button", { name: "Saving expense..." })).toBeDisabled();
        await captureFrame("expense", "first", "pending-expense.png");
        await page.waitForTimeout(200);
        await captureFrame("expense", "middle");
        await page.waitForTimeout(200);
        await captureFrame("expense", "last");
        saving.release();
        await expect(page.getByRole("button", { name: "Save Expense", exact: true })).toBeEnabled();
        await expect(page.getByRole("cell", { name: /^Synthetic Cleaning Services/ })).toHaveCount(1);
        await captureFrame("expense", "settled");

        await page.getByRole("button", { name: "4. Export Pack" }).click();
        const exporting = await holdRequest("**/workspaces/*/export");
        await beginAction("export");
        await page.getByRole("button", { name: /Stitch Period & Generate Statutory Audit Pack/i }).click();
        await expect(page.getByRole("button", { name: "Stitching & exporting..." })).toBeDisabled();
        await captureFrame("export", "first", "pending-export.png");
        await page.waitForTimeout(200);
        await captureFrame("export", "middle");
        await page.waitForTimeout(200);
        await captureFrame("export", "last");
        exporting.release();
        await expect(page.getByText(/Statutory Audit Pack Generated/i)).toBeVisible();
        await expect(page.getByRole("button", { name: /Stitch Period & Generate Statutory Audit Pack/i })).toBeEnabled();
        await captureFrame("export", "settled");
        const clickTimes = await page.evaluate(() => Object.fromEntries(
          performance.getEntriesByType("mark")
            .filter((entry) => entry.name.startsWith("processing:"))
            .map((entry) => [entry.name.slice("processing:".length), entry.startTime]),
        ));
        const report = {
          appearance, reducedMotion: reducedMotion === "reduce", motionPreference: reducedMotion,
          samples, url: page.url(), region: { x: 0, y: 0, width: 1360, height: 860 },
          frames: frames.map((frame) => ({ ...frame, relativeMs: frame.timeMs - clickTimes[frame.action] })),
          limitations: [
            "Timed Playwright frames/video replace motion-capture, which rejects infinite processing loops.",
            "A test-only network gate holds requests; the real backend still processes them.",
            "First means first captured pending frame, not a first-paint or frame-rate measurement.",
            "Frame-rate and low-end hardware performance are not profiled.",
          ],
        };
        fs.writeFileSync(testInfo.outputPath("report.json"), JSON.stringify(report, null, 2));
        await testInfo.attach("processing-motion-samples", { body: Buffer.from(JSON.stringify(report)), contentType: "application/json" });
      } finally {
        releases.forEach((release) => release());
      }
    });
  }
});

test("primary expense and export actions stay prominent at desktop size", async ({ page }) => {
  const wsDir = createTempWorkspace();
  await page.setViewportSize({ width: 1280, height: 800 });
  await page.goto("/");
  await page.getByLabel("Society / RWA Name").fill("Synthetic Workflow Layout");
  await page.getByLabel("Local Workspace Folder Path").fill(wsDir);
  await page.getByRole("button", { name: /Import, Verify & Reconcile All Months/i }).click();
  await expect(page.getByText(/No bank statements were imported/i)).toBeVisible();
  await page.getByRole("button", { name: /Open Workbench Anyway/i }).click();
  await page.getByRole("button", { name: "2. Log Expense" }).click();
  const formHeading = await page.getByRole("heading", { name: "Record New Expense" }).boundingBox();
  expect(formHeading?.y).toBeLessThan(320);
  await page.getByRole("button", { name: "4. Export Pack" }).click();
  const exportButton = page.getByRole("button", { name: /Stitch Period & Generate Statutory Audit Pack/i });
  const exportBox = await exportButton.boundingBox();
  expect(exportBox && exportBox.y + exportBox.height).toBeLessThanOrEqual(800);
  const clearBox = await page.getByRole("button", { name: "Clear", exact: true }).boundingBox();
  expect(clearBox?.height).toBeGreaterThanOrEqual(24);
  const typography = await page.evaluate(async () => {
    await document.fonts.ready;
    return {
      body: getComputedStyle(document.body).fontFamily,
      heading: getComputedStyle(document.querySelector("main h1")!).fontFamily,
      loaded: [...document.fonts].filter((font) => font.status === "loaded").map((font) => font.family),
    };
  });
  expect(typography.body).toContain("Commissioner");
  expect(typography.heading).toContain("Archivo");
  expect(typography.loaded).toEqual(expect.arrayContaining(["Commissioner", "Archivo"]));
  await exportButton.click();
  await expect(page.getByText(/Statutory Audit Pack Generated/i)).toBeVisible();
  await expect(page.getByText(/100% Bank Outflows Reconciled/i)).toHaveCount(0);
  await expect(page.getByRole("status")).toContainText("Enter a licence key in Auditor & AGM Pack");
});

test("all workspace screens render without document overflow in both appearances", async ({ page }, testInfo) => {
  const wsDir = createTempWorkspace();
  await page.goto("/");
  await page.getByLabel("Society / RWA Name").fill("Synthetic Appearance Review");
  await page.getByLabel("Local Workspace Folder Path").fill(wsDir);
  await page.getByRole("button", { name: /Import, Verify & Reconcile All Months/i }).click();
  await page.getByRole("button", { name: /Open Workbench Anyway/i }).click();

  const screens = [
    ["1. Workspace", "Society Audit Workspace"],
    ["2. Log Expense", "Daily Expense Logger"],
    ["3. Monthly Audit", "Apr 2026"],
    ["4. Export Pack", "Consolidated Stitch & Statutory Audit Pack"],
    ["5. Drive Backup", "Society Google Drive Backup"],
  ] as const;
  for (const appearance of ["Light", "Dark"] as const) {
    await page.getByRole("button", { name: `${appearance} appearance` }).click();
    for (const [navigation, heading] of screens) {
      const currentStep = page.getByRole("button", { name: navigation });
      await currentStep.click();
      await expect(currentStep).toHaveAttribute("aria-current", "page");
      await expect(page.getByRole("heading", { name: heading, exact: true })).toBeVisible();
      for (const width of [1280, 390]) {
        await page.setViewportSize({ width, height: 800 });
        expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(width);
        if (width === 1280) {
          await page.screenshot({ path: testInfo.outputPath(`${appearance.toLowerCase()}-${navigation[0]}.png`), animations: "disabled" });
        }
      }
    }
  }
  const cdp = await page.context().newCDPSession(page);
  await cdp.send("Emulation.setEmulatedMedia", {
    features: [{ name: "prefers-reduced-transparency", value: "reduce" }],
  });
  expect(await page.evaluate(() => matchMedia("(prefers-reduced-transparency: reduce)").matches)).toBe(true);
  await expect(page.locator(".app-chrome")).toHaveCSS("background-color", "rgb(32, 32, 47)");
  await expect(page.locator(".app-chrome")).toHaveCSS("backdrop-filter", "none");
  await cdp.detach();
});

test("monthly actions and guidance align with the bank tie-out at different widths", async ({ page }) => {
  const wsDir = createTempWorkspace();
  await page.goto("/");
  await page.getByLabel("Society / RWA Name").fill("Synthetic Alignment Test");
  await page.getByLabel("Local Workspace Folder Path").fill(wsDir);
  await page.getByRole("button", { name: /Import, Verify & Reconcile All Months/i }).click();
  await page.getByRole("button", { name: /Open Workbench Anyway/i }).click();
  const tieOut = page.locator(".audit-summary");
  const heading = page.getByRole("heading", { name: "Apr 2026", exact: true });
  const refresh = page.getByRole("button", { name: "Refresh & Reconcile Apr 2026" });
  const imported = page.getByRole("button", { name: "Reconcile Imported Data" });
  const guidance = page.getByText("Refresh scans all workspace files;", { exact: false });
  const statements = page.getByText("Add new bank statements to", { exact: false });
  await expect(tieOut).toBeVisible();

  for (const width of [390, 1024, 1280, 1920]) {
    await page.setViewportSize({ width, height: 900 });
    const [panelBox, headingBox, refreshBox, importedBox, guidanceBox, statementsBox] = await Promise.all(
      [tieOut, heading, refresh, imported, guidance, statements].map((element) => element.boundingBox())
    );
    expect(panelBox && headingBox && refreshBox && importedBox && guidanceBox && statementsBox).toBeTruthy();
    for (const box of [headingBox!, refreshBox!, guidanceBox!, statementsBox!]) {
      expect(Math.abs(box.x - panelBox!.x), `left alignment at ${width}px`).toBeLessThanOrEqual(1);
    }
    if (width >= 1024) {
      const refreshCenter = refreshBox!.y + refreshBox!.height / 2;
      const importedCenter = importedBox!.y + importedBox!.height / 2;
      expect(Math.abs(refreshCenter - importedCenter), `button alignment at ${width}px`).toBeLessThanOrEqual(1);
    }
  }
});

test("dark appearance persists and keeps the audit workbench readable", async ({ page }) => {
  const wsDir = createTempWorkspace();
  await page.goto("/");
  await page.getByRole("button", { name: "Dark appearance" }).click();
  await expect(page.getByRole("button", { name: "Dark appearance" })).toHaveAttribute("aria-pressed", "true");
  await expect(page.locator("html")).toHaveCSS("color-scheme", "dark");
  await page.getByLabel("Society / RWA Name").fill("Synthetic Dark Theme");
  await page.getByLabel("Local Workspace Folder Path").fill(wsDir);
  await page.getByRole("button", { name: /Import, Verify & Reconcile All Months/i }).click();
  await page.getByRole("button", { name: /Open Workbench Anyway/i }).click();
  await page.getByRole("tab", { name: /Unmatched Register/i }).click();
  await expect(page.getByRole("region", { name: "Receipt viewer" })).toBeVisible();
  const contrast = await page.getByRole("heading", { name: "Apr 2026", exact: true }).evaluate((element) => {
    const rgb = (color: string) => color.match(/[\d.]+/g)!.slice(0, 3).map(Number);
    const luminance = (color: number[]) =>
      color.map((value) => {
        const channel = value / 255;
        return channel <= 0.04045 ? channel / 12.92 : ((channel + 0.055) / 1.055) ** 2.4;
      }).reduce((sum, channel, index) => sum + channel * [0.2126, 0.7152, 0.0722][index], 0);
    const foreground = luminance(rgb(getComputedStyle(element).color));
    const background = luminance(rgb(getComputedStyle(element.closest(".audit-workbench")!).backgroundColor));
    return (Math.max(foreground, background) + 0.05) / (Math.min(foreground, background) + 0.05);
  });
  expect(contrast).toBeGreaterThanOrEqual(4.5);
  await page.reload();
  await expect(page.getByRole("button", { name: "Dark appearance" })).toHaveAttribute("aria-pressed", "true");
  await expect(page.getByRole("heading", { name: "Apr 2026", exact: true })).toBeVisible();
  await page.getByRole("button", { name: "Light appearance" }).click();
  await expect(page.locator("html")).toHaveCSS("color-scheme", "light");
});

test("[QA-BROWSER-001] full user journey: 1-click setup, rupee search, cross-month isolation, receipt vouching, and export", async ({
  page,
}) => {
  const wsDir = createTempWorkspace();

  // 1. Workspace Home — clean form, accessible labels, contextual HelpTip tooltips, 1-click setup
  await page.goto("/");
  await expect(page.getByRole("heading", { name: "Society Audit Workspace" })).toBeVisible();
  await expect(page.getByText(/© 2026 Uttam Kumar Barik/)).toBeVisible();
  await expect(page.getByRole("link", { name: "uttamkb@gmail.com" })).toHaveAttribute("href", "mailto:uttamkb@gmail.com");
  await page.getByRole("button", { name: "About Optional Audit Settings" }).click();
  await expect(page.getByRole("tooltip")).toContainText(/physical petty cash box balance/i);
  await page.keyboard.press("Escape");
  await expect(page.getByRole("tooltip")).toHaveCount(0);
  await page.getByLabel("Society / RWA Name").fill("E2E Test Owners Association");
  await page.getByLabel("Financial Year").selectOption("FY 2026-27");
  await page.getByRole("button", { name: /^Optional Audit Settings/i }).click();
  await page.getByLabel("Opening Cash (₹)").fill("5000");
  await page.getByLabel("Approval Limit (₹)").fill("25000");
  await page.getByLabel("Local Workspace Folder Path").fill(wsDir);

  await page.getByRole("button", { name: /Import, Verify & Reconcile All Months/i }).click();
  await expect(page.getByText(/No bank statements were imported/i)).toBeVisible();
  await page.getByRole("button", { name: /Open Workbench Anyway/i }).click();

  // 2. Monthly Audit Workbench — Apr 2026 loaded with accessible tabs
  await expect(page.getByRole("heading", { name: "Apr 2026", exact: true })).toBeVisible();
  await page.getByRole("tab", { name: /Unmatched Register/i }).click();

  // Rupee-aware search works on "92557" (Fixes F5!)
  const searchBox = page.getByLabel(/Filter Unmatched Expense Tracker/i);
  await searchBox.fill("92557");
  await expect(page.getByRole("table").getByText("BESCOM").first()).toBeVisible();

  // An automatic mapping is a suggestion, including after undoing an unlink.
  await expect(page.getByText(/Suggested · Needs review · VCH-2026-04-001/)).toBeVisible();
  await page.getByRole("button", { name: /Unlink receipt VCH-2026-04-001/i }).click();
  await expect(page.getByText(/Receipt unlinked/i)).toBeVisible();
  await page.getByRole("button", { name: "Undo" }).click();
  await expect(page.getByText(/Receipt link restored/i)).toBeVisible();
  await expect(page.getByText(/Suggested · Needs review · VCH-2026-04-001/)).toBeVisible();
  await page.getByRole("button", { name: "View / Change Bill" }).first().click();
  await page.getByRole("button", { name: "Confirm receipt" }).click();
  await expect(page.getByText(/Verified · VCH-2026-04-001/)).toBeVisible();
  await page.getByRole("button", { name: /Refresh & Reconcile Apr 2026/i }).click();
  await expect(page.getByText(/Refreshed workspace files/i)).toBeVisible();
  await expect(page.getByText(/Verified · VCH-2026-04-001/)).toBeVisible();
  await page.getByRole("button", { name: /Unlink receipt VCH-2026-04-001/i }).click();
  await expect(page.getByText(/Receipt unlinked/i)).toBeVisible();

  // BESCOM remains selected after unlinking; switching months must reset the selection.
  await expect(page.getByRole("button", { name: "Selected" })).toBeVisible();
  await expect(page.getByRole("button", { name: /Link to BESCOM/i })).toBeVisible();
  await page.getByRole("tab", { name: /Matched & Vouching/i }).click();
  await expect(page.getByText("Linking from: Unmatched")).toBeVisible();
  await page.getByRole("button", { name: "Clear" }).click();
  await expect(page.getByText("Linking from: Unmatched")).toHaveCount(0);
  await page.getByRole("tab", { name: /Unmatched Register/i }).click();

  await page.getByRole("button", { name: /May 2026/i }).click();
  await expect(page.getByRole("heading", { name: "May 2026", exact: true })).toBeVisible();
  await expect(page.getByRole("button", { name: /Link to BESCOM/i })).toHaveCount(0);

  // Vouch Example Power receipt in May (zoom, rotate, link)
  await page.getByRole("button", { name: "Attach Bill" }).first().click();
  await page.getByRole("button", { name: "Zoom in receipt" }).click();
  await page.getByRole("button", { name: "Rotate receipt 90 degrees" }).click();
  await page.getByRole("button", { name: /Link to Example Power/i }).click();
  await expect(page.getByText(/Linked receipt to Example Power/i)).toBeVisible();

  // Check Credit Card, Cash & TDS tab (Fixes F16!)
  await page.getByRole("tab", { name: /Credit Card, Cash & TDS/i }).click();
  await expect(page.getByText("Petty Cash Imprest")).toBeVisible();
  await expect(page.getByRole("heading", { name: "Credit card reconciliation" })).toBeVisible();

  // 3. Daily Expense Logger — log a new expense with receipt attachment & export Excel register
  await page.getByRole("button", { name: /2\. Log Expense/i }).click();
  await expect(page.getByRole("heading", { name: "Daily Expense Logger" })).toBeVisible();
  await page.getByLabel("Expense Date *").fill("2026-06-10");
  await page.getByLabel("Amount (₹) *").fill("4250.50");
  await page.getByLabel("Vendor / Payee").fill("Aqua Water Tankers");
  await page.getByLabel("Approved By").fill("Treasurer");
  await page.getByLabel("Description / Remarks").fill("Emergency water tanker load");
  await page
    .getByLabel(/Attach Receipt Photo or PDF/i)
    .setInputFiles(path.join(wsDir, "All Bills", "April", "bescom_april.jpg"));
  await page.getByRole("button", { name: "Save Expense" }).click();
  await expect(page.getByText(/Expense saved \(₹4,250\.50\)/i)).toBeVisible();
  const loggedExpense = page.getByRole("row", { name: /Aqua Water Tankers/ });
  await expect(loggedExpense).toBeVisible();
  await loggedExpense.getByRole("button", { name: /VCH-/ }).click();
  const expenseReceipt = page.getByRole("dialog", { name: /Receipt preview VCH-/ });
  await expect(expenseReceipt.getByRole("button", { name: "Magnifier" })).toBeVisible();
  await expect(expenseReceipt.getByRole("button", { name: "Open in full window" })).toBeVisible();
  await expenseReceipt.getByRole("button", { name: "Open in full window" }).click();
  await expect(page.getByRole("dialog", { name: "Receipt inspector" })).toBeVisible();
  await page.keyboard.press("Escape");
  await expect(expenseReceipt).toHaveCount(0);
  await page.getByRole("button", { name: /Export Updated Excel Register/i }).click();
  await expect(page.getByText(/Excel register refreshed/i)).toBeVisible();
  await expect(page.getByRole("link", { name: /Download \.xlsx/i }).first()).toBeVisible();

  // 4. Consolidated Export — Pre-export checkboxes, inline Management Report preview & download links
  await page.getByRole("button", { name: /4\. Export Pack/i }).click();
  await expect(page.getByRole("heading", { name: /Consolidated Stitch/i })).toBeVisible();

  // Auditor & AGM pack: DRAFT until licensed, statements preview from the expense register, bad key rejected
  const pack = page.getByRole("region", { name: "Auditor and AGM pack" });
  await expect(pack.getByText("DRAFT — no licence key")).toBeVisible();
  await expect(pack.getByRole("group", { name: "Statements preview" }).or(pack.getByLabel("Statements preview"))).toContainText("Payment: Utilities");
  await pack.getByPlaceholder("Paste the key you received").fill("not-a-real-key");
  await pack.getByRole("button", { name: "Apply key" }).click();
  await expect(pack.getByRole("alert")).toContainText(/not a valid licence key/i);
  await expect(pack.getByText("DRAFT — no licence key")).toBeVisible();

  await page.getByRole("button", { name: /Stitch Period & Generate Statutory Audit Pack/i }).click();
  await expect(page.getByRole("status")).toContainText("DRAFT — UNLICENSED COPY");
  await expect(page.getByText("Management-Letter Report Preview")).toBeVisible();
  await expect(page.getByRole("link", { name: /Download Excel Pack/i })).toBeVisible();
  await expect(page.getByRole("link", { name: /Download Management Report/i })).toBeVisible();

  // 5. Society Google Drive Backup — validate & save Drive folder URL
  await page.getByRole("button", { name: /5\. Drive Backup/i }).click();
  await expect(page.getByRole("heading", { name: "Society Google Drive Backup", exact: true })).toBeVisible();
  await page
    .getByLabel("Society Google Drive Backup Folder URL")
    .fill("https://drive.google.com/drive/u/0/folders/1q9SkI3x1D-Qmj_wzASiWdk6Ywl8UhbTl?usp=sharing");
  await page.getByRole("button", { name: "Save Folder Link" }).click();
  await expect(page.getByText(/Backup folder saved \(Folder ID: 1q9SkI3x1D-Qmj_wzASiWdk6Ywl8UhbTl\)/i)).toBeVisible();

  // 6. Reload persistence & Recent Workspaces (Fixes F14!)
  await page.getByRole("button", { name: /1\. Workspace/i }).click();
  await expect(page.getByText("Resume Recent Society Audit")).toBeVisible();
  await expect(
    page.getByRole("region", { name: "Recent workspaces" }).getByText("E2E Test Owners Association")
  ).toBeVisible();
});

test("[QA-BROWSER-005] locked PDF inside All Bills/ preserves the no-bank warning and shows All Bills relative path", async ({
  page,
}) => {
  const wsDir = createTempWorkspace();
  // Drop an encrypted Corporate Credit Card PDF inside All Bills/April/
  const encryptedPdf = Buffer.concat([
    Buffer.from(
      "%PDF-1.4\n" +
        "1 0 obj\n<< /Type /Catalog /Pages 2 0 R >>\nendobj\n" +
        "2 0 obj\n<< /Type /Pages /Kids [] /Count 0 >>\nendobj\n" +
        "3 0 obj\n<< /Filter /Standard /V 1 /R 2 /Length 40 /P -4 /O <" +
        "11".repeat(32) +
        "> /U <" +
        "22".repeat(32) +
        "> >>\nendobj\n" +
        "xref\n0 4\n" +
        "0000000000 65535 f \n" +
        "0000000009 00000 n \n" +
        "0000000058 00000 n \n" +
        "0000000115 00000 n \n" +
        "trailer\n<< /Size 4 /Root 1 0 R /Encrypt 3 0 R /ID [<" +
        "aa".repeat(16) +
        "> <" +
        "aa".repeat(16) +
        ">] >>\n" +
        "startxref\n255\n%%EOF\n",
      "ascii"
    ),
  ]);
  fs.writeFileSync(
    path.join(wsDir, "All Bills", "April", "4102XXXXXXXX6000_Corporate_CC.pdf"),
    encryptedPdf
  );

  await page.goto("/");
  await page.getByLabel("Society / RWA Name").fill("Locked CC Bill Test RWA");
  await page.getByLabel("Financial Year").selectOption("FY 2026-27");
  await page.getByLabel("Local Workspace Folder Path").fill(wsDir);

  await page.getByRole("button", { name: /Import, Verify & Reconcile All Months/i }).click();

  // The missing bank statements remain a warning even when a bill is locked.
  await expect(page.getByText(/No bank statements were imported/i)).toBeVisible();
  await expect(page.getByText(/Action Required Before Proceeding/i)).toBeVisible();

  await expect(page.getByRole("button", { name: /Open Workbench Anyway/i })).toBeVisible();

  // 3. Quiet 1-line note flags locked PDF in Final Audit Report; password inputs stay collapsed behind optional toggle
  await expect(page.getByText(/flagged in the Final Audit Report/i)).toBeVisible();
  await page.getByRole("button", { name: /Unlock with password \(optional\)/i }).click();
  await expect(
    page.getByText(/All Bills[\\/]April[\\/]4102XXXXXXXX6000_Corporate_CC\.pdf/)
  ).toBeVisible();

  // 4. Unlock button stays disabled until a password is entered
  const unlockBtn = page.getByRole("button", { name: /Unlock & Re-Scan PDFs/i });
  await expect(unlockBtn).toBeDisabled();
});

test("[QA-BROWSER-013] record and correct an advance without changing the amount paid", async ({ page }) => {
  const wsDir = createTempWorkspace();
  await page.goto("/");
  await page.getByLabel("Society / RWA Name").fill("Advance Payment Test");
  await page.getByLabel("Financial Year").selectOption("FY 2026-27");
  await page.getByLabel("Local Workspace Folder Path").fill(wsDir);
  await page.getByRole("button", { name: /Import, Verify & Reconcile All Months/i }).click();
  await page.getByRole("button", { name: /Open Workbench Anyway/i }).click();
  await page.getByRole("button", { name: /2\. Log Expense/i }).click();
  await page.getByLabel("Expense Date *").fill("2026-12-20");
  await page.getByLabel("Amount (₹) *").fill("30000");
  await page.getByLabel("Vendor / Payee").fill("Apex Civil Works");
  await page.getByRole("checkbox", { name: "Advance payment" }).check();
  await page.getByLabel("Agreed total (₹)").fill("75000");
  await page.getByRole("button", { name: "Save Expense" }).click();
  const row = page.getByRole("row", { name: /Apex Civil Works/i });
  await expect(row).toContainText("₹30,000.00");
  await expect(row).toContainText("Advance · ₹75,000.00 agreed");
  await row.getByRole("button", { name: /Edit Apex Civil Works/i }).click();
  await page.getByLabel("Agreed total (₹)").fill("29999");
  await page.getByRole("button", { name: "Update Expense" }).click();
  await expect(page.getByRole("alert").filter({ hasText: /Advance cannot exceed its agreed total/i })).toBeVisible();
  await page.getByLabel("Agreed total (₹)").fill("80000");
  await page.getByRole("button", { name: "Update Expense" }).click();
  await expect(row).toContainText("Advance · ₹80,000.00 agreed");
  await expect(row).toContainText("₹30,000.00");
  await page.reload();
  await page.getByRole("button", { name: /2\. Log Expense/i }).click();
  await expect(row).toContainText("Advance · ₹80,000.00 agreed");
});

test("[QA-BROWSER-006] manager daily expense logger: ₹25k guardrail, duplicate check, Edit, receipt preview, search/totals, and 2-step Delete confirm", async ({
  page,
}) => {
  const wsDir = createTempWorkspace();
  await page.goto("/");
  await page.getByLabel("Society / RWA Name").fill("Manager Logger UX RWA");
  await page.getByLabel("Financial Year").selectOption("FY 2026-27");
  await page.getByLabel("Local Workspace Folder Path").fill(wsDir);
  await page.getByRole("button", { name: /Import, Verify & Reconcile All Months/i }).click();
  await expect(page.getByText(/No bank statements were imported/i)).toBeVisible();
  await page.getByRole("button", { name: /Open Workbench Anyway/i }).click();

  await page.getByRole("button", { name: /2\. Log Expense/i }).click();
  await expect(page.getByRole("heading", { name: "Daily Expense Logger" })).toBeVisible();

  // 1. Live ₹25,000+ approval guardrail with Indian comma input
  await page.getByLabel("Expense Date *").fill("2026-07-10");
  await page.getByLabel("Amount (₹) *").fill("30,000");
  await page.getByLabel("Vendor / Payee").fill("Kone Elevators");
  await expect(page.getByText(/require MC \/ Treasurer approval/i)).toBeVisible();

  // Attach fresh unique receipt & verify Remove button + save
  const julyBillPath = path.join(wsDir, "kone_july_bill.jpg");
  fs.writeFileSync(
    julyBillPath,
    Buffer.concat([
      fs.readFileSync(path.join(wsDir, "All Bills", "April", "bescom_april.jpg")),
      Buffer.from("kone-july-unique"),
    ])
  );
  await page.getByLabel(/Attach Receipt Photo or PDF/i).setInputFiles(julyBillPath);
  await expect(page.getByRole("button", { name: /Remove/i })).toBeVisible();
  await page.getByRole("button", { name: "Save Expense" }).click();
  await expect(page.getByText(/Expense saved \(₹30,000\.00\)/i)).toBeVisible();
  await expect(
    page.getByRole("row", { name: /Kone Elevators/ }).getByText("Approval needed")
  ).toBeVisible();

  // 2. Duplicate-entry guard triggers when logging identical date + amount + vendor
  await page.getByLabel("Expense Date *").fill("2026-07-10");
  await page.getByLabel("Amount (₹) *").fill("30000");
  await page.getByLabel("Vendor / Payee").fill("Kone Elevators");
  await page.getByRole("button", { name: "Save Expense" }).click();
  await expect(page.getByText(/already exists/i)).toBeVisible();
  await page.getByRole("button", { name: "Cancel" }).click();

  // 3. Clickable voucher badge opens Receipt Preview dialog
  await page.getByRole("button", { name: /VCH-2026-07-001/i }).click();
  await expect(page.getByRole("dialog", { name: /Receipt preview VCH-2026-07-001/i })).toBeVisible();
  await page.getByRole("button", { name: "Close" }).click();

  // 4. Edit logged expense -> add Approved By & update amount -> Approval needed badge clears
  await page.getByRole("button", { name: "Edit Kone Elevators" }).click();
  await expect(page.getByRole("heading", { name: "Edit Logged Expense" })).toBeVisible();
  await page.getByLabel("Approved By").fill("Treasurer");
  await page.getByLabel("Amount (₹) *").fill("31500");
  await page.getByRole("button", { name: "Update Expense" }).click();
  await expect(page.getByText(/Expense updated \(₹31,500\.00\)/i)).toBeVisible();
  await expect(
    page.getByRole("row", { name: /Kone Elevators/ }).getByText("✓ Treasurer")
  ).toBeVisible();

  // 5. Search filter & running total
  await page.getByLabel("Search recorded expenses").fill("Kone");
  await expect(page.getByText(/Total: ₹31,500\.00/i)).toBeVisible();

  // 6. Two-step Delete confirmation (first click asks Confirm, does not delete yet)
  await page.getByRole("button", { name: "Delete Kone Elevators" }).click();
  await expect(page.getByRole("button", { name: "Confirm" })).toBeVisible();
  await expect(page.getByRole("table").getByText("Kone Elevators")).toBeVisible();
  await page.getByRole("button", { name: "Confirm" }).click();
  await expect(page.getByText(/Expense deleted/i)).toBeVisible();
});


