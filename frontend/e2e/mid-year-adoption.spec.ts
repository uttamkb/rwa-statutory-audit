import { test, expect } from "./qa-fixture";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";

test("[QA-BROWSER-003] mid-year FY 2026-27 adoption: Excel history + daily app logging + _AppExport guard + Export Pack provenance", async ({
  page,
}) => {
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), "rwa-midyear-e2e-"));
  fs.mkdirSync(path.join(dir, "statements"), { recursive: true });
  fs.mkdirSync(path.join(dir, "register"), { recursive: true });

  // 1. Bank statement covering Apr & Dec 2026
  fs.writeFileSync(
    path.join(dir, "statements", "HDFC_Operating.csv"),
    [
      "HDFC BANK",
      "Account No: 50100778899001",
      "Date,Narration,Chq./Ref.No.,Value Dt,Withdrawal Amt.,Deposit Amt.,Closing Balance",
      "05/04/2026,NEFT-BESCOM POWER,R1,05/04/2026,15000.00,0.00,485000.00",
      "10/12/2026,NEFT-SURYA POWER DIESEL,R2,10/12/2026,36396.00,0.00,448604.00",
    ].join("\n"),
    "utf-8"
  );

  // 2. Historical Apr–Dec 2026 Excel/CSV expense register
  const origCsvPath = path.join(dir, "register", "Expense_tracker_2026.csv");
  const origCsvContent = [
    "date,Month,Quarter,Category,Subcategory,Description,Amount,Payment Method,Vendor Name,Receipt Number,Approved By",
    "2026-04-05,April,Q1,Utilities,Electricity,BESCOM Power,15000,NEFT,BESCOM,INV-APR,Treasurer",
    "2026-12-10,December,Q3,Utilities,Diesel,DG diesel refill,36396,NEFT,Surya Power,INV-DEC,Treasurer",
  ].join("\n");
  fs.writeFileSync(origCsvPath, origCsvContent, "utf-8");

  try {
    // Step 1: Open workspace & import Apr–Dec 2026 history
    await page.goto("/");
    await page.getByLabel("Society / RWA Name").fill("MidYear RWA");
    await page.getByLabel("Financial Year").selectOption("FY 2026-27");
    await page.getByLabel("Local Workspace Folder Path").fill(dir);
    await page.getByRole("button", { name: /Import, Verify & Reconcile All Months/i }).click();

    await expect(page.getByText(/Balances Verified/i)).toBeVisible();
    await expect(page.getByRole("button", { name: /Log Daily Expenses/i })).toBeVisible();

    // Step 2: Click Log Daily Expenses -> verify unified register, cutover guide, autocomplete, duplicate guard
    await page.getByRole("button", { name: /Log Daily Expenses/i }).click();
    await expect(page.getByRole("heading", { name: "Daily Expense Logger" })).toBeVisible();
    await expect(page.getByRole("button", { name: /All \(2\)/i })).toBeVisible();
    await expect(page.getByRole("button", { name: /Excel \(2\)/i })).toBeVisible();
    await expect(page.getByRole("button", { name: /App \(0\)/i })).toBeVisible();
    await expect(page.getByText(/Switched mid-year\?/i)).toBeVisible();
    await expect(page.getByText("Locked (Excel)").first()).toBeVisible();

    const datalistHtml = await page.locator("#rwa-vendor-suggestions").innerHTML();
    expect(datalistHtml).toContain("Surya Power");
    expect(datalistHtml).toContain("BESCOM");

    // Duplicate guard against imported Dec 2026 Excel row
    await page.getByLabel(/Expense Date/i).fill("2026-12-10");
    await page.getByLabel(/Amount \(₹\)/).fill("36396");
    await page.getByLabel(/Vendor \/ Payee/i).fill("Surya Power");
    await page.getByRole("button", { name: "Save Expense" }).click();
    await expect(page.getByText(/already exists/i)).toBeVisible();
    await page.getByRole("button", { name: "Cancel" }).click();

    // Step 3: Log Jan 2027 expense with receipt
    await page.getByLabel(/Expense Date/i).fill("2027-01-15");
    await page.getByLabel(/Amount \(₹\)/).fill("4500");
    await page.getByLabel(/Vendor \/ Payee/i).fill("Om Shakthi");
    await page.getByLabel(/Description \/ Remarks/i).fill("January water tanker");
    await page.locator("#expense-receipt-file").setInputFiles({
      name: "jan_tanker.pdf",
      mimeType: "application/pdf",
      buffer: Buffer.from("%PDF-1.4\n1 0 obj << >> endobj\ntrailer << >>\n%%EOF\n"),
    });
    await page.getByRole("button", { name: "Save Expense" }).click();

    await expect(page.getByRole("button", { name: /All \(3\)/i })).toBeVisible();
    await expect(page.getByRole("button", { name: /Excel \(2\)/i })).toBeVisible();
    await expect(page.getByRole("button", { name: /App \(1\)/i })).toBeVisible();
    await expect(page.getByText(/Switched mid-year\?/i)).toHaveCount(0);

    // Verify receipt filed in All Bills/January 2027/
    const janBillsDir = path.join(dir, "All Bills", "January 2027");
    expect(fs.existsSync(janBillsDir)).toBe(true);
    expect(fs.readdirSync(janBillsDir).some((f) => f.includes("jan_tanker"))).toBe(true);

    // Verify combined _AppExport.xlsx exists in audit_output/consolidated/ and original CSV is untouched
    const consolidatedDir = path.join(dir, "audit_output", "consolidated");
    const appExports = fs.readdirSync(consolidatedDir).filter((f) => f.endsWith("_AppExport.xlsx"));
    expect(appExports.length).toBeGreaterThanOrEqual(1);
    expect(fs.readFileSync(origCsvPath, "utf-8")).toBe(origCsvContent);

    // Step 4: Copy _AppExport.xlsx into register/, re-open workspace, verify it is skipped with warning
    const copiedExport = path.join(dir, "register", appExports[0]);
    fs.copyFileSync(path.join(consolidatedDir, appExports[0]), copiedExport);

    await page.getByRole("button", { name: "1. Workspace" }).click();
    await page.getByLabel("Society / RWA Name").fill("MidYear RWA");
    await page.getByLabel("Financial Year").selectOption("FY 2026-27");
    await page.getByLabel("Local Workspace Folder Path").fill(dir);
    await page.getByRole("button", { name: /Import, Verify & Reconcile All Months/i }).click();

    await expect(page.getByText(new RegExp(`Skipped '${appExports[0]}'`))).toBeVisible();

    // App-logged row remains intact
    await page.getByRole("button", { name: "2. Log Expense" }).click();
    await expect(page.getByRole("button", { name: /App \(1\)/i })).toBeVisible();
    await expect(page.getByText("Om Shakthi")).toBeVisible();

    // Step 5: Open 4. Export Pack -> verify combined Excel + App provenance strip
    await page.getByRole("button", { name: "4. Export Pack" }).click();
    await expect(page.getByText(/Combined FY 2026-27 Register/i)).toBeVisible();
    await expect(page.getByText(/2 imported from Excel \+ 1 logged in app = 3 total expenses/i)).toBeVisible();
  } finally {
    fs.rmSync(dir, { recursive: true, force: true });
  }
});
