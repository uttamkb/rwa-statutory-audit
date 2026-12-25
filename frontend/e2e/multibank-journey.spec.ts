import { test, expect } from "./qa-fixture";
import fs from "fs";
import os from "os";
import path from "path";

test("[QA-BROWSER-002] multi-bank CSV import, column mapping, and confirmed Operating/Corpus fund toggle", async ({
  page,
}) => {
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), "rwa-multibank-e2e-"));
  fs.mkdirSync(path.join(dir, "statements"), { recursive: true });
  fs.mkdirSync(path.join(dir, "register"), { recursive: true });

  // 1. Standard HDFC CSV in root (auto-detected as bank statement, NOT expense tracker)
  fs.writeFileSync(
    path.join(dir, "HDFC_Operating.csv"),
    [
      "HDFC BANK",
      "Account No: 50100778899001",
      "Date,Narration,Chq./Ref.No.,Value Dt,Withdrawal Amt.,Deposit Amt.,Closing Balance",
      "05/04/2026,NEFT-BESCOM POWER,R1,05/04/2026,15000.00,0.00,485000.00",
    ].join("\n"),
    "utf-8"
  );

  // 2. Custom unknown bank CSV inside statements/ to test 1-time Column Mapper UI
  fs.writeFileSync(
    path.join(dir, "statements", "CoopBank_Export.csv"),
    [
      "PostingDay,MemoText,OutflowCol,InflowCol,EndBalCol",
      "2026-04-10,Housekeeping Garbage Bags,8500,0,191500",
    ].join("\n"),
    "utf-8"
  );

  // 3. Expense Tracker in register/
  fs.writeFileSync(
    path.join(dir, "register", "Expense_tracker_2026.csv"),
    [
      "date,Month,Quarter,Category,Subcategory,Description,Amount,Payment Method,Vendor Name,Receipt Number,Approved By",
      "2026-04-05,April,Q1,Utilities,Electricity,BESCOM Power,15000,NEFT,BESCOM,,Treasurer",
      "2026-04-10,April,Q1,Housekeeping,Cleaning,Garbage Bags,8500,UPI,Cleaning Mart,,Manager",
    ].join("\n"),
    "utf-8"
  );

  await page.goto("/");
  await page.getByLabel("Society / RWA Name").fill("MultiBank E2E Society");
  await page.getByLabel("Financial Year").selectOption("FY 2026-27");
  await page.getByLabel("Local Workspace Folder Path").fill(dir);
  await page.getByRole("button", { name: /Import, Verify & Reconcile All Months/i }).click();

  // HDFC imported cleanly; CoopBank prompts 1-time Column Mapper!
  await expect(page.getByText(/HDFC Bank · OPERATING \(50100778899001\)/i)).toBeVisible();
  await expect(page.getByText(/1-Time Column Mapping Required/i)).toBeVisible();

  await page.getByLabel("Bank Name for CoopBank_Export.csv").fill("Karnataka Coop Bank");
  await page.getByLabel("Account Number for CoopBank_Export.csv").fill("COOP-554433");
  await page.getByLabel("Date *").selectOption("PostingDay");
  await page.getByLabel("Narration").selectOption("MemoText");
  await page.getByLabel("Debit / Outflow").selectOption("OutflowCol");
  await page.getByLabel("Credit / Inflow").selectOption("InflowCol");
  await page.getByLabel("Balance").selectOption("EndBalCol");
  await page.getByRole("button", { name: /Save Mapping & Re-Import/i }).click();

  // Now BOTH banks show Verified ₹0.00 and 1-Time Mapper disappears!
  await expect(page.getByText(/Karnataka Coop Bank · OPERATING \(COOP-554433\)/i)).toBeVisible();
  await expect(page.getByText(/Balances Verified & 1 Month\(s\) Reconciled/i)).toBeVisible();

  // Open Monthly Audit Workbench -> confirm the Karnataka Coop Bank fund switch -> Fund Separation triggers!
  await page.getByRole("button", { name: /Open Monthly Audit Workbench/i }).click();
  await expect(page.getByRole("heading", { name: "Apr 2026", exact: true })).toBeVisible();
  await expect(page.getByRole("tab", { name: /Audit Controls \(1\)/i })).toBeVisible();

  // Click "Switch to Corpus" on the Coop Bank account card (2nd card)
  const fundConfirmation = page.waitForEvent("dialog");
  const fundSwitch = page.getByRole("button", { name: "Switch to Corpus" }).nth(1).click();
  const dialog = await fundConfirmation;
  expect(dialog.message()).toMatch(/Switch this account from OPERATING to CORPUS/);
  await dialog.accept();
  await fundSwitch;
  await expect(page.getByText(/Account switched to CORPUS/i)).toBeVisible();
  await expect(page.getByRole("tab", { name: /Audit Controls \(2\)/i })).toBeVisible();
  await page.getByRole("tab", { name: /Audit Controls \(2\)/i }).click();
  await expect(page.getByText(/Fund Separation/i).first()).toBeVisible();
});
