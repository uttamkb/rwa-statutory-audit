import { type Browser } from "@playwright/test";
import { test, expect } from "./qa-fixture";
import fs from "fs";
import os from "os";
import path from "path";

import { fileURLToPath } from "url";

const currentDir = path.dirname(fileURLToPath(import.meta.url));
const SCREENSHOT_DIR = path.join(currentDir, "..", "test-results", "mock-screenshots");

async function renderIciciPdf(
  browser: Browser,
  outPath: PathLikeString,
  meta: {
    accountName: string;
    accountNo: string;
    period: string;
    rows: Array<{
      sno: number;
      txnId: string;
      date: string;
      cheque: string;
      remarks: string;
      debit: string;
      credit: string;
      balance: string;
    }>;
  }
) {
  const ctx = await browser.newContext();
  const p = await ctx.newPage();
  const trs = meta.rows
    .map(
      (r) => `
      <tr>
        <td>${r.sno}</td>
        <td>${r.txnId}</td>
        <td>${r.date}</td>
        <td>${r.cheque}</td>
        <td>${r.remarks}</td>
        <td>${r.debit}</td>
        <td>${r.credit}</td>
        <td>${r.balance}</td>
      </tr>`
    )
    .join("\n");

  const html = `<!DOCTYPE html>
  <html>
    <head>
      <style>
        body { font-family: ui-monospace, monospace; font-size: 14px; padding: 16px; }
        table { width: 100%; border-collapse: collapse; margin-top: 12px; }
        th, td { border: 1px solid #000; padding: 4px 6px; text-align: left; }
      </style>
    </head>
    <body>
      <h2>ICICI Bank Account Statement</h2>
      <div>Account name: ${meta.accountName}</div>
      <div>Account number: ${meta.accountNo}</div>
      <div>IFSC code: ICIC0000047</div>
      <div>Statement of transactions from ${meta.period}</div>
      <table>
        <thead>
          <tr>
            <th>S No.</th>
            <th>Transaction ID</th>
            <th>Transaction Date</th>
            <th>Cheque Number</th>
            <th>Transaction Remarks</th>
            <th>Withdrawal Amount(INR)</th>
            <th>Deposit Amount(INR)</th>
            <th>Balance(INR)</th>
          </tr>
        </thead>
        <tbody>${trs}</tbody>
      </table>
    </body>
  </html>`;

  await p.setContent(html, { waitUntil: "load" });
  await p.pdf({ path: outPath, format: "A4", printBackground: true });
  await ctx.close();
}

type PathLikeString = string;

async function buildMockRwaWorkspace(browser: Browser): Promise<string> {
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), "rwa-mock-ui-"));
  const stmtsDir = path.join(dir, "statements");
  const regDir = path.join(dir, "register");
  const billsApr = path.join(dir, "All Bills", "April");
  const billsMay = path.join(dir, "All Bills", "May");
  const billsJun = path.join(dir, "All Bills", "June");
  for (const d of [stmtsDir, regDir, billsApr, billsMay, billsJun, SCREENSHOT_DIR]) {
    fs.mkdirSync(d, { recursive: true });
  }

  // 1. Generate Operating ICICI Bank Statement PDF (0-paise balanced across Apr-Jun 2026)
  // Opening implied before row 1: 500,000.00
  await renderIciciPdf(browser, path.join(stmtsDir, "ICICI_Operating_Apr_Jun_2026.pdf"), {
    accountName: "GREENWOODS RESIDENCY OWNERS ASSOCIATION",
    accountNo: "004701099001",
    period: "01-Apr-2026 - 30-Jun-2026",
    rows: [
      {
        sno: 1,
        txnId: "S1001",
        date: "01-Apr-2026",
        cheque: "-",
        remarks: "BY CASH/UPI MAINTENANCE COLLECTIONS APR",
        debit: "0.00",
        credit: "250,000.00",
        balance: "750,000.00",
      },
      {
        sno: 2,
        txnId: "S1002",
        date: "05-Apr-2026",
        cheque: "-",
        remarks: "NEFT-BESCOM COMMON POWER BILL",
        debit: "94,559.00",
        credit: "0.00",
        balance: "655,441.00",
      },
      {
        sno: 3,
        txnId: "S1003",
        date: "18-Apr-2026",
        cheque: "-",
        remarks: "NEFT-SK SECURITY SERVICES APR NET TDS",
        debit: "49,000.00",
        credit: "0.00",
        balance: "606,441.00",
      },
      {
        sno: 4,
        txnId: "S1004",
        date: "06-May-2026",
        cheque: "-",
        remarks: "NEFT-SURYA POWER DG DIESEL",
        debit: "36,396.00",
        credit: "0.00",
        balance: "570,045.00",
      },
      {
        sno: 5,
        txnId: "S1005",
        date: "14-May-2026",
        cheque: "-",
        remarks: "UPI/998877/EMERGENCY MOTOR REWINDING",
        debit: "12,500.00",
        credit: "0.00",
        balance: "557,545.00",
      },
      {
        sno: 6,
        txnId: "S1006",
        date: "20-May-2026",
        cheque: "-",
        remarks: "ATW-SELF PETTY CASH WITHDRAWAL",
        debit: "10,000.00",
        credit: "0.00",
        balance: "547,545.00",
      },
      {
        sno: 7,
        txnId: "S1007",
        date: "10-Jun-2026",
        cheque: "-",
        remarks: "UPI/112233/AQUA WATER TANKERS",
        debit: "4,250.50",
        credit: "0.00",
        balance: "543,294.50",
      },
    ],
  });

  // 2. Generate Corpus ICICI Bank Statement PDF (0-paise balanced, triggers Fund Separation alert!)
  await renderIciciPdf(browser, path.join(stmtsDir, "ICICI_Corpus_Apr_Jun_2026.pdf"), {
    accountName: "GREENWOODS RESIDENCY OWNERS ASSOCIATION-CORPUS",
    accountNo: "004701099002",
    period: "01-Apr-2026 - 30-Jun-2026",
    rows: [
      {
        sno: 1,
        txnId: "C2001",
        date: "02-Apr-2026",
        cheque: "-",
        remarks: "NEFT-CORPUS CONTRIBUTION FLAT A402",
        debit: "0.00",
        credit: "100,000.00",
        balance: "2,100,000.00",
      },
      {
        sno: 2,
        txnId: "C2002",
        date: "22-Apr-2026",
        cheque: "-",
        remarks: "UPI/445566/GARBAGE BAGS HOUSEKEEPING",
        debit: "8,500.00",
        credit: "0.00",
        balance: "2,091,500.00",
      },
    ],
  });

  // 3. Mock Expense Tracker CSV (note: June Aqua Water Tankers is intentionally NOT in the sheet yet!)
  fs.writeFileSync(
    path.join(regDir, "Expense_tracker_2026.csv"),
    [
      "date,Month,Quarter,Category,Subcategory,Description,Amount,Payment Method,Vendor Name,Receipt Number,Approved By",
      "2026-04-05,April,Q1,Utilities,Electricity (BESCOM),Common area BESCOM power,94559.00,NEFT,BESCOM,INV-APR-01,Treasurer",
      "2026-04-18,April,Q1,Security,Guard Agency Monthly Bill,April guard bill gross before 2% TDS,50000.00,NEFT,SK Security Services,INV-APR-02,",
      "2026-04-22,April,Q1,Housekeeping,Cleaning Supplies,Garbage bags paid from corpus,8500.00,UPI,Garbage Bags Vendor,INV-APR-03,Manager",
      "2026-05-06,May,Q1,Utilities,Generator Fuel (Diesel),DG Diesel 400L,36396.00,NEFT,Surya Power,INV-MAY-01,Secretary",
      "2026-05-22,May,Q1,Petty Cash,Minor Sundries,Gate bulb & hardware in cash,3200.00,Cash,Local Hardware,PC-01,Manager",
    ].join("\n"),
    "utf-8"
  );

  // 4. Mock Receipt JPEGs (distinct bytes so SHA-256 hashes are unique)
  const tinyJpg = Buffer.from(
    "/9j/4AAQSkZJRgABAQEASABIAAD/2wBDAP//////////////////////////////////////////////////////////////////////////////////////wgALCAABAAEBAREA/8QAFBABAAAAAAAAAAAAAAAAAAAAAP/aAAgBAQABPxA=",
    "base64"
  );
  fs.writeFileSync(path.join(billsApr, "bescom_apr.jpg"), Buffer.concat([tinyJpg, Buffer.from("bescom-apr")]));
  fs.writeFileSync(path.join(billsMay, "surya_diesel_may.jpg"), Buffer.concat([tinyJpg, Buffer.from("surya-may")]));
  const externalReceipt = path.join(dir, "aqua_tanker_june_receipt.jpg");
  fs.writeFileSync(externalReceipt, Buffer.concat([tinyJpg, Buffer.from("aqua-june-upload")]));

  return dir;
}

test("[QA-BROWSER-003] comprehensive mock RWA UI audit: 2 ICICI PDFs, TDS match, Corpus violation, Expense Logger -> auto-reconcile, Export Pack & Drive Backup", async ({
  page,
  browser,
  request,
}) => {
  const wsDir = await buildMockRwaWorkspace(browser);

  // =========================================================================
  // STEP 1: Workspace Setup & 0-Paise Bank Statement Verification
  // =========================================================================
  await page.goto("/");
  await expect(page.getByRole("heading", { name: "Society Audit Workspace" })).toBeVisible();

  await page.getByLabel("Society / RWA Name").fill("Greenwoods Residency Owners Association");
  await page.getByLabel("Financial Year").selectOption("FY 2026-27");
  await page.getByRole("button", { name: /^Optional Audit Settings/i }).click();
  await page.getByLabel("Opening Cash (₹)").fill("5000");
  await page.getByLabel("Approval Limit (₹)").fill("25000");
  await page.getByLabel("Local Workspace Folder Path").fill(wsDir);

  await page.getByRole("button", { name: /Import, Verify & Reconcile All Months/i }).click();

  // Both Operating & Corpus PDFs must pass 0-paise running balance verification across 3 months!
  await expect(page.getByText(/Balances Verified & 3 Month\(s\) Reconciled/i)).toBeVisible();
  await expect(page.getByText("004701099001")).toBeVisible();
  await expect(page.getByText("004701099002")).toBeVisible();
  await page.screenshot({ path: path.join(SCREENSHOT_DIR, "01-workspace-verified.png"), fullPage: true });

  await page.getByRole("button", { name: /Open Monthly Audit Workbench/i }).click();

  // =========================================================================
  // STEP 2: Monthly Audit Workbench (Apr, May, Jun)
  // =========================================================================
  // April 2026: Verify Exact Match (BESCOM), Net-of-TDS Match (SK Security ₹49k bank vs ₹50k bill), and Controls
  await expect(page.getByRole("heading", { name: "Apr 2026", exact: true })).toBeVisible();
  await page.getByRole("tab", { name: /Matched & Vouching/i }).click();
  await expect(page.getByText("Exact Match").first()).toBeVisible();
  await expect(page.getByText("Net-of-TDS Match")).toBeVisible();

  // Check Audit Controls tab in April (Corpus routine spend + missing approval >= ₹25k on SK Security!)
  await page.getByRole("tab", { name: /Audit Controls/i }).click();
  await expect(page.getByText(/Fund Separation/i).first()).toBeVisible();
  await expect(page.getByText(/Approval Control/i).first()).toBeVisible();
  await page.screenshot({ path: path.join(SCREENSHOT_DIR, "02-april-findings.png"), fullPage: true });

  // May 2026: Check unrecorded ₹12,500 motor rewinding outflow & Petty Cash roll-forward
  await page.getByRole("button", { name: /May 2026/i }).click();
  await expect(page.getByRole("heading", { name: "May 2026", exact: true })).toBeVisible();
  await page.getByRole("tab", { name: /Unrecorded Bank Debits/i }).click();
  await expect(page.getByText(/EMERGENCY MOTOR REWINDING/i)).toBeVisible();

  await page.getByRole("tab", { name: /Credit Card, Cash & TDS/i }).click();
  // Opening ₹5,000 + Withdrawal ₹10,000 - Cash Expense ₹3,200 = Closing ₹11,800.00!
  await expect(page.getByText("₹11,800.00")).toBeVisible();

  // June 2026: Confirm ₹4,250.50 AQUA WATER TANKERS is currently an Unrecorded Bank Debit!
  await page.getByRole("button", { name: /Jun 2026/i }).click();
  await expect(page.getByRole("heading", { name: "Jun 2026", exact: true })).toBeVisible();
  await page.getByRole("tab", { name: /Unrecorded Bank Debits \(1\)/i }).click();
  await expect(page.getByText(/AQUA WATER TANKERS/i)).toBeVisible();

  // =========================================================================
  // STEP 3: Daily Expense Logger -> Log Missing June Expense + Receipt -> Re-Reconcile!
  // =========================================================================
  await page.getByRole("button", { name: /2\. Log Expense/i }).click();
  await expect(page.getByRole("heading", { name: "Daily Expense Logger" })).toBeVisible();

  await page.getByLabel("Expense Date *").fill("2026-06-10");
  await page.getByLabel("Amount (₹) *").fill("4250.50");
  await page.getByLabel("Category *").selectOption("Utilities");
  await page.getByLabel("Payment Method").selectOption("UPI");
  await page.getByLabel("Vendor / Payee").fill("Aqua Water Tankers");
  await page.getByLabel("Invoice / Receipt No.").fill("INV-JUN-88");
  await page.getByLabel("Approved By").fill("Treasurer");
  await page.getByLabel("Description / Remarks").fill("Emergency water tanker supply");
  await page
    .getByLabel(/Attach Receipt Photo or PDF/i)
    .setInputFiles(path.join(wsDir, "aqua_tanker_june_receipt.jpg"));

  await page.getByRole("button", { name: "Save Expense" }).click();
  await expect(page.getByText(/Expense saved to SQLite \(₹4,250\.50\)/i)).toBeVisible();
  await expect(page.getByText("VCH-2026-06-001", { exact: true })).toBeVisible();

  // Export Updated Excel Register and verify HTTP 200 binary download
  await page.getByRole("button", { name: /Export Updated Excel Register/i }).click();
  const dlXlsxLink = page.getByRole("link", { name: /Download \.xlsx/i });
  await expect(dlXlsxLink).toBeVisible();
  const xlsxHref = await dlXlsxLink.getAttribute("href");
  expect(xlsxHref).toBeTruthy();
  const xlsxResp = await request.get(xlsxHref!);
  expect(xlsxResp.status()).toBe(200);
  expect((await xlsxResp.body()).length).toBeGreaterThan(2000);
  await page.screenshot({ path: path.join(SCREENSHOT_DIR, "03-expense-logger.png"), fullPage: true });

  // Return to 3. Monthly Audit -> Jun 2026 -> refresh files and reconcile that month.
  await page.getByRole("button", { name: /3\. Monthly Audit/i }).click();
  await page.getByRole("button", { name: /Jun 2026/i }).click();
  await page.setViewportSize({ width: 390, height: 844 });
  await expect(page.getByRole("button", { name: "Refresh & Reconcile Jun 2026", exact: true })).toBeVisible();
  expect(
    await page.evaluate(() => document.documentElement.scrollWidth > document.documentElement.clientWidth)
  ).toBe(false);
  await page.screenshot({
    path: path.join(SCREENSHOT_DIR, "04-june-monthly-mobile.png"),
    fullPage: true,
  });
  await page.setViewportSize({ width: 1360, height: 900 });
  const monthRefreshCalls: string[] = [];
  const recordMonthRefresh = (request: { method(): string; url(): string }) => {
    if (request.method() !== "POST") return;
    const path = new URL(request.url()).pathname;
    if (path.endsWith("/import")) monthRefreshCalls.push("import");
    else if (path.endsWith("/months/2026-06/reconcile")) monthRefreshCalls.push("2026-06");
    else if (path.endsWith("/reconcile-all")) monthRefreshCalls.push("all");
  };
  page.on("request", recordMonthRefresh);
  await page.getByRole("button", { name: "Refresh & Reconcile Jun 2026", exact: true }).click();
  await expect(page.getByRole("tab", { name: /Unrecorded Bank Debits \(0\)/i })).toBeVisible();
  await expect(page.getByText("Refreshed workspace files and reconciled Jun 2026.")).toBeVisible();
  page.off("request", recordMonthRefresh);
  expect(monthRefreshCalls).toEqual(["import", "2026-06"]);
  const importedDataCalls: string[] = [];
  const recordImportedDataReconcile = (request: { method(): string; url(): string }) => {
    if (request.method() !== "POST") return;
    const path = new URL(request.url()).pathname;
    if (path.endsWith("/months/2026-06/reconcile")) importedDataCalls.push("2026-06");
    else if (path.endsWith("/import") || path.endsWith("/reconcile-all")) {
      importedDataCalls.push(path);
    }
  };
  page.on("request", recordImportedDataReconcile);
  await page.getByRole("button", { name: "Reconcile Imported Data", exact: true }).click();
  await expect(page.getByText("Reconciled Jun 2026 using imported data.")).toBeVisible();
  page.off("request", recordImportedDataReconcile);
  expect(importedDataCalls).toEqual(["2026-06"]);
  await page.getByRole("tab", { name: /Matched & Vouching \(1\)/i }).click();
  await expect(page.getByRole("table").getByText("Aqua Water Tankers").first()).toBeVisible();
  await expect(page.getByRole("table").getByText(/VCH-2026-06-001/).first()).toBeVisible();
  await page.screenshot({ path: path.join(SCREENSHOT_DIR, "04-june-auto-reconciled.png"), fullPage: true });

  // =========================================================================
  // STEP 4: Consolidated Stitch & 8-Tab Statutory Audit Pack Export
  // =========================================================================
  await page.getByRole("button", { name: /4\. Export Pack/i }).click();
  await expect(page.getByRole("heading", { name: /Consolidated Stitch/i })).toBeVisible();
  await page.getByRole("button", { name: /Stitch Period & Generate Statutory Audit Pack/i }).click();

  await expect(page.getByText("Management-Letter Report Preview")).toBeVisible();
  const packLink = page.getByRole("link", { name: /Download Excel Pack/i });
  await expect(packLink).toBeVisible();
  const packResp = await request.get((await packLink.getAttribute("href"))!);
  expect(packResp.status()).toBe(200);
  expect((await packResp.body()).length).toBeGreaterThan(5000);
  await page.screenshot({ path: path.join(SCREENSHOT_DIR, "05-export-pack.png"), fullPage: true });

  // =========================================================================
  // STEP 5: Society Google Drive Backup — Validation, Error Handling & Secret Masking
  // =========================================================================
  await page.getByRole("button", { name: /5\. Drive Backup/i }).click();
  await expect(page.getByRole("heading", { name: "Society Google Drive Backup", exact: true })).toBeVisible();

  // Invalid URL shows alert cleanly
  const urlInput = page.getByLabel("Society Google Drive Backup Folder URL");
  await urlInput.fill("https://example.com/not-google-drive");
  await page.getByRole("button", { name: "Save Folder Link" }).click();
  await expect(page.getByRole("alert")).toContainText(/valid Google Drive folder link/i);

  // Valid Drive URL saves and extracts folder ID
  await urlInput.fill("https://drive.google.com/drive/folders/1GreenwoodsMockBackupFolder998877?usp=sharing");
  await page.getByRole("button", { name: "Save Folder Link" }).click();
  await expect(page.getByText("Folder ID Saved")).toBeVisible();
  await expect(page.getByText("1GreenwoodsMockBackupFolder998877", { exact: true })).toBeVisible();

  // Save mock OAuth Client ID & Secret -> verify secret is hidden & masked Client ID is shown
  await page.getByLabel("OAuth Client ID", { exact: true }).fill("123456789012-greenwoodsrwa.apps.googleusercontent.com");
  await page.getByLabel("OAuth Client Secret").fill("GOCSPX-mock-secret-never-shown");
  await page.getByRole("button", { name: "Save OAuth Credentials" }).click();
  await expect(page.getByText(/credentials saved securely on this computer \(0600\)/i)).toBeVisible();
  await expect(
    page.getByRole("button", {
      name: /Update OAuth Credentials \(1234\.\.\.srwa\.apps\.googleusercontent\.com\)/i,
    })
  ).toBeVisible();
  await expect(page.getByRole("button", { name: "Connect Society Google Drive" })).toBeEnabled();

  await page.route("**/workspaces/*/gdrive/status", async (route) => {
    await route.fulfill({
      status: 200,
      contentType: "application/json",
      body: JSON.stringify({
        client_configured: true,
        client_id_masked: "1234...srwa.apps.googleusercontent.com",
        connected: true,
        connected_email: "greenwood.rwa@example.test",
        connected_name: "Greenwood RWA",
        society_name: "Greenwood RWA",
        financial_year: "FY 2026-27",
        drive_folder_id: "1GreenwoodsMockBackupFolder998877",
        tracked_files_count: 4,
        sync_history: [
          {
            id: 1,
            synced_at: "2026-12-24 10:30:00",
            drive_folder_id: "1GreenwoodsMockBackupFolder998877",
            files_uploaded: 4,
            status: "SUCCESS",
          },
        ],
      }),
    });
  });
  await page.getByRole("button", { name: /1\. Workspace/i }).click();
  await page.getByRole("button", { name: /5\. Drive Backup/i }).click();

  await page.getByRole("button", { name: "Restore Latest DB from Drive" }).click();
  await expect(page.getByRole("dialog", { name: "Confirm database restore" })).toBeVisible();
  await expect(page.getByRole("dialog", { name: "Confirm database restore" })).toContainText("Greenwood RWA");
  await expect(page.getByRole("dialog", { name: "Confirm database restore" })).toContainText("FY 2026-27");
  await expect(page.getByRole("dialog", { name: "Confirm database restore" })).toContainText("1GreenwoodsMockBackupFolder998877");
  await expect(page.getByRole("dialog", { name: "Confirm database restore" })).toContainText("2026-12-24 10:30:00");
  await page.getByRole("button", { name: "Cancel" }).click();
  await expect(page.getByRole("dialog", { name: "Confirm database restore" })).toBeHidden();

  await page.getByRole("button", { name: "Restore Latest DB from Drive" }).click();
  await page.keyboard.press("Escape");
  await expect(page.getByRole("dialog", { name: "Confirm database restore" })).toBeHidden();

  await page.setViewportSize({ width: 390, height: 844 });
  await page.getByRole("button", { name: "Restore Latest DB from Drive" }).click();
  await expect(page.getByRole("dialog", { name: "Confirm database restore" })).toBeVisible();
  expect(await page.evaluate(() => document.documentElement.scrollWidth > document.documentElement.clientWidth)).toBe(false);
  await page.screenshot({ path: path.join(SCREENSHOT_DIR, "06-drive-backup-restore-modal-mobile.png"), fullPage: true });
  await page.getByRole("button", { name: "Cancel" }).click();
  await page.screenshot({ path: path.join(SCREENSHOT_DIR, "06-drive-backup.png"), fullPage: true });
});
