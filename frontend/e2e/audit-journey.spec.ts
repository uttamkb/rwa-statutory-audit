import { test, expect } from "@playwright/test";
import fs from "fs";
import os from "os";
import path from "path";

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
      "2026-04-05,April,Q2,Utilities,Electricity,Bescom Bill,94559,NEFT,BESCOM,,Treasurer",
      "2026-05-06,May,Q2,Utilities,Diesel,Generator Diesel,36396,NEFT,Surya Power,,",
    ].join("\n"),
    "utf-8"
  );
  return dir;
}

test("full user journey: 1-click setup, rupee search, cross-month isolation, receipt vouching, and export", async ({
  page,
}) => {
  const wsDir = createTempWorkspace();

  // 1. Workspace Home — clean form, accessible labels, contextual HelpTip tooltips, 1-click setup
  await page.goto("/");
  await expect(page.getByRole("heading", { name: "Society Audit Workspace" })).toBeVisible();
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
  await expect(page.getByText(/Balances Verified & 2 Month\(s\) Reconciled/i)).toBeVisible();
  await page.getByRole("button", { name: /Open Monthly Audit Workbench/i }).click();

  // 2. Monthly Audit Workbench — Apr 2026 loaded with accessible tabs
  await expect(page.getByRole("heading", { name: "Apr 2026", exact: true })).toBeVisible();
  await page.getByRole("tab", { name: /Unmatched Register/i }).click();

  // Rupee-aware search works on "94559" (Fixes F5!)
  const searchBox = page.getByLabel(/Filter Unmatched Expense Tracker/i);
  await searchBox.fill("94559");
  await expect(page.getByRole("table").getByText("BESCOM").first()).toBeVisible();

  // Select BESCOM in April, then switch to May — verify selectedExp resets (Fixes F1!)
  await page.getByRole("button", { name: "Attach Bill" }).first().click();
  await expect(page.getByRole("button", { name: /Link to BESCOM/i })).toBeVisible();

  await page.getByRole("button", { name: /May 2026/i }).click();
  await expect(page.getByRole("heading", { name: "May 2026", exact: true })).toBeVisible();
  await expect(page.getByRole("button", { name: /Link to BESCOM/i })).toHaveCount(0);

  // Vouch Surya Power receipt in May (zoom, rotate, link)
  await page.getByRole("button", { name: "Attach Bill" }).first().click();
  await page.getByRole("button", { name: "Zoom in receipt" }).click();
  await page.getByRole("button", { name: "Rotate receipt 90 degrees" }).click();
  await page.getByRole("button", { name: /Link to Surya Power/i }).click();
  await expect(page.getByText(/Linked receipt to Surya Power/i)).toBeVisible();

  // Check Credit Card, Cash & TDS tab (Fixes F16!)
  await page.getByRole("tab", { name: /Credit Card, Cash & TDS/i }).click();
  await expect(page.getByText("Petty Cash Imprest")).toBeVisible();
  await expect(page.getByText("Credit Card Cut-Off Bridge")).toBeVisible();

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
  await expect(page.getByRole("table").getByText("Aqua Water Tankers")).toBeVisible();
  await page.getByRole("button", { name: /Export Updated Excel Register/i }).click();
  await expect(page.getByText(/Updated Excel Register exported/i)).toBeVisible();
  await expect(page.getByRole("link", { name: /Download \.xlsx/i })).toBeVisible();

  // 4. Consolidated Export — Pre-export checkboxes, inline Management Report preview & download links
  await page.getByRole("button", { name: /4\. Export Pack/i }).click();
  await expect(page.getByRole("heading", { name: /Consolidated Stitch/i })).toBeVisible();
  await page.getByRole("button", { name: /Stitch Period & Generate Statutory Audit Pack/i }).click();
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

test("locked PDF inside All Bills/ does not skip auto-reconcile, keeps green verified banner, and shows All Bills relative path", async ({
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

  // 1. Auto-reconcile MUST still run and show the green verified banner (not "Action Required Before Proceeding")
  await expect(page.getByText(/Balances Verified & 2 Month\(s\) Reconciled/i)).toBeVisible();
  await expect(page.getByText(/Action Required Before Proceeding/i)).toHaveCount(0);

  // 2. Primary green "Open Monthly Audit Workbench →" button is shown (not "Skip Warnings & Open Workbench Anyway")
  await expect(page.getByRole("button", { name: /Open Monthly Audit Workbench/i })).toBeVisible();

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

