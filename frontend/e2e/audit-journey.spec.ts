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

  // 1. Workspace Home — clean form, accessible labels, 1-click setup
  await page.goto("/");
  await expect(page.getByRole("heading", { name: "Society Audit Workspace" })).toBeVisible();
  await page.getByLabel("Society / RWA Name").fill("E2E Test Owners Association");
  await page.getByLabel("Financial Year").selectOption("FY 2026-27");
  await page.getByRole("button", { name: /Optional Audit Settings/i }).click();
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

  // 3. Consolidated Export — Pre-export checkboxes, inline Management Report preview & download links
  await page.getByRole("button", { name: /3\. Export Pack/i }).click();
  await expect(page.getByRole("heading", { name: /Consolidated Stitch/i })).toBeVisible();
  await page.getByRole("button", { name: /Stitch Period & Generate Statutory Audit Pack/i }).click();
  await expect(page.getByText("Management-Letter Report Preview")).toBeVisible();
  await expect(page.getByRole("link", { name: /Download Excel Pack/i })).toBeVisible();
  await expect(page.getByRole("link", { name: /Download Management Report/i })).toBeVisible();

  // 4. Reload persistence & Recent Workspaces (Fixes F14!)
  await page.getByRole("button", { name: /1\. Workspace/i }).click();
  await expect(page.getByText("Resume Recent Society Audit")).toBeVisible();
  await expect(
    page.getByRole("region", { name: "Recent workspaces" }).getByText("E2E Test Owners Association")
  ).toBeVisible();
});
