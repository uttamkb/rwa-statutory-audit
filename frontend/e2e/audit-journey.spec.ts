import { test, expect } from "./qa-fixture";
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
      "2026-04-05,April,Q2,Utilities,Electricity,Bescom Bill,92557,NEFT,BESCOM,,Treasurer",
      "2026-05-06,May,Q2,Utilities,Diesel,Generator Diesel,35476,NEFT,Example Power,,",
    ].join("\n"),
    "utf-8"
  );
  return dir;
}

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
  await expect(page.getByText(/Balances Verified & 2 Month\(s\) Reconciled/i)).toBeVisible();
  await page.getByRole("button", { name: /Open Monthly Audit Workbench/i }).click();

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

test("[QA-BROWSER-005] locked PDF inside All Bills/ does not skip auto-reconcile, keeps green verified banner, and shows All Bills relative path", async ({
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

test("[QA-BROWSER-013] record and correct an advance without changing the amount paid", async ({ page }) => {
  const wsDir = createTempWorkspace();
  await page.goto("/");
  await page.getByLabel("Society / RWA Name").fill("Advance Payment Test");
  await page.getByLabel("Financial Year").selectOption("FY 2026-27");
  await page.getByLabel("Local Workspace Folder Path").fill(wsDir);
  await page.getByRole("button", { name: /Import, Verify & Reconcile All Months/i }).click();
  await page.getByRole("button", { name: /Open Monthly Audit Workbench/i }).click();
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
  await expect(page.getByText(/Balances Verified/i)).toBeVisible();
  await page.getByRole("button", { name: /Open Monthly Audit Workbench/i }).click();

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


