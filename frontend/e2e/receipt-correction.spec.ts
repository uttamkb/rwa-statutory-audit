import { test, expect } from "./qa-fixture";
import fs from "fs";
import os from "os";
import path from "path";
import { execFileSync } from "child_process";
import { qaPython } from "../qa/runtime";

test("[QA-BROWSER-004] protected PDF: retry a wrong password and preview with the correct password", async ({ page }) => {
  const wsDir = createWorkspaceWithUnreadableBill();
  const pdfPath = path.join(wsDir, "All Bills", "April", "protected.pdf");
  const backend = path.resolve(process.cwd(), "..", "backend");
  execFileSync(qaPython(), [
    path.join(backend, "tests", "pdf_fixture.py"), pdfPath,
  ]);
  await page.goto("/");
  await page.getByLabel("Society / RWA Name").fill("Protected PDF Test");
  await page.getByLabel("Financial Year").selectOption("FY 2026-27");
  await page.getByLabel("Local Workspace Folder Path").fill(wsDir);
  await page.getByRole("button", { name: /Import, Verify & Reconcile All Months/i }).click();
  await expect(page.getByText(/1 password-protected PDF/i)).toBeVisible();
  await page.getByRole("button", { name: /Unlock with password/i }).click();
  await page.getByPlaceholder("Enter PDF password (optional)").fill("wrong-fixture-password");
  await page.getByRole("button", { name: /Unlock & Re-Scan PDFs/i }).click();
  await expect(page.getByRole("alert").getByText(/still locked/i)).toBeVisible();
  await page.getByPlaceholder("Enter PDF password (optional)").fill("fixture-only-password");
  await page.getByRole("button", { name: /Unlock & Re-Scan PDFs/i }).click();
  await expect(page.getByText(/1 password-protected PDF/i)).toHaveCount(0);
  await page.getByRole("button", { name: /Open Workbench Anyway/i }).click();
  await page.getByRole("tab", { name: /Unmatched Register/i }).click();
  const viewer = page.getByRole("region", { name: "Receipt viewer" });
  await viewer.getByRole("group", { name: "All bills" }).getByRole("button", { name: /protected\.pdf/i }).click();
  await viewer.getByLabel("PDF password").fill("wrong-fixture-password");
  await viewer.getByRole("button", { name: "Unlock PDF" }).click();
  await expect(viewer.getByText(/password was rejected/i)).toBeVisible();
  await viewer.getByLabel("PDF password").fill("fixture-only-password");
  await viewer.getByRole("button", { name: "Unlock PDF" }).click();
  await expect(viewer.getByText("Page 1 of 1")).toBeVisible();
  await expect(viewer.locator('canvas[aria-label="PDF page 1"]')).toBeVisible();
});

/** A bill OCR cannot read (no text, no descriptive filename) plus two expenses with the same amount. */
function createWorkspaceWithUnreadableBill(secondPhoto = false): string {
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), "rwa-e2e-corr-"));
  const bills = path.join(dir, "All Bills", "April");
  fs.mkdirSync(bills, { recursive: true });
  const tinyJpg = Buffer.from(
    "/9j/4AAQSkZJRgABAQEASABIAAD/2wBDAP//////////////////////////////////////////////////////////////////////////////////////wgALCAABAAEBAREA/8QAFBABAAAAAAAAAAAAAAAAAAAAAP/aAAgBAQABPxA=",
    "base64"
  );
  fs.writeFileSync(path.join(bills, "photo_001.jpg"), Buffer.concat([tinyJpg, Buffer.from("unreadable")]));
  if (secondPhoto) {
    fs.writeFileSync(path.join(bills, "photo_002.jpg"), Buffer.concat([tinyJpg, Buffer.from("unreadable two")]));
  }
  fs.writeFileSync(
    path.join(dir, "Expense_tracker_2026.csv"),
    [
      "date,Month,Quarter,Category,Subcategory,Description,Amount,Payment Method,Vendor Name,Receipt Number,Approved By",
      "2026-04-05,April,Q2,Utilities,Electricity,Power bill,92557,NEFT,BESCOM,,Treasurer",
      "2026-04-06,April,Q2,Utilities,Water,Tanker,92557,NEFT,Cauvery Tankers,,Treasurer",
    ].join("\n"),
    "utf-8"
  );
  return dir;
}

test("[QA-BROWSER-007] re-reading a receipt reports unavailable OCR", async ({ page }) => {
  const wsDir = createWorkspaceWithUnreadableBill();
  await page.goto("/");
  await page.getByLabel("Society / RWA Name").fill("OCR Unavailable Test");
  await page.getByLabel("Financial Year").selectOption("FY 2026-27");
  await page.getByLabel("Local Workspace Folder Path").fill(wsDir);
  await page.getByRole("button", { name: /Import, Verify & Reconcile All Months/i }).click();
  await expect(page.getByText(/No bank statements were imported/i)).toBeVisible();
  await page.getByRole("button", { name: /Open Workbench Anyway/i }).click();
  await page.getByRole("tab", { name: /Unmatched Register/i }).click();
  await page.route("**/vouchers/*/reread", (route) =>
    route.fulfill({ json: { outcome: "ocr_unavailable", voucher: {} } }));
  const viewer = page.getByRole("region", { name: "Receipt viewer" });
  await viewer.getByRole("button", { name: "Re-read OCR" }).click();
  await expect(page.getByText("OCR is unavailable. The saved receipt details have not changed.")).toBeVisible();
});

test("[QA-BROWSER-008] unreadable bill: enter what is printed on it, pick the suggested expense, link and move on", async ({ page }, testInfo) => {
  const wsDir = createWorkspaceWithUnreadableBill();
  await page.goto("/");
  await page.getByLabel("Society / RWA Name").fill("Receipt Correction RWA");
  await page.getByLabel("Financial Year").selectOption("FY 2026-27");
  await page.getByLabel("Local Workspace Folder Path").fill(wsDir);
  await page.getByRole("button", { name: /Import, Verify & Reconcile All Months/i }).click();
  await expect(page.getByText(/No bank statements were imported/i)).toBeVisible();
  await page.getByRole("button", { name: /Open Workbench Anyway/i }).click();
  await page.getByRole("tab", { name: /Unmatched Register/i }).click();

  const viewer = page.getByRole("region", { name: "Receipt viewer" });
  await expect(viewer).toBeVisible();

  // The bill has no parsed amount: it is in the Unparsed queue and its entry form opens by itself
  await viewer.getByRole("button", { name: /^Unparsed \(1\)/ }).click();
  await expect(viewer.getByRole("button", { name: /Read text · not parsed/ })).toBeVisible();
  await expect(viewer.getByText(/No text could be read/i)).toBeVisible();
  // No amount yet -> nothing to suggest
  await expect(viewer.getByText("Likely expense for this bill")).toHaveCount(0);

  // Type what is printed on the bill and save (vendor deliberately unhelpful so it cannot auto-link)
  await viewer.getByLabel("Amount (₹)").fill("92,557");
  await viewer.getByLabel("Vendor").fill("Meter Reading Co");
  await viewer.getByRole("button", { name: "Save" }).click();
  await expect(page.getByText(/Bill details saved/i)).toBeVisible();

  // Same amount on two expenses -> not unique, so it stays unlinked and the app suggests both
  await viewer.getByRole("button", { name: /^All \(1\)/ }).click();
  await expect(viewer.getByText("Likely expense for this bill")).toBeVisible();
  for (const appearance of ["Light", "Dark"]) {
    await page.getByRole("button", { name: `${appearance} appearance` }).click();
    for (const width of [1360, 900]) {
      await page.setViewportSize({ width, height: 860 });
      const suggestionTop = await viewer.getByText("Likely expense for this bill").boundingBox();
      const previewTop = await viewer.locator('[aria-label="Receipt inspector"]').boundingBox();
      expect(suggestionTop).not.toBeNull();
      expect(previewTop).not.toBeNull();
      expect(suggestionTop!.y).toBeLessThan(previewTop!.y);
      await viewer.screenshot({ path: testInfo.outputPath(`receipt-suggestions-${appearance}-${width}.png`) });
    }
  }
  await expect(viewer.getByText("Amount matches")).toHaveCount(2);
  await viewer.getByRole("button", { name: /Read text/ }).click(); // collapsed once the amount is known
  await expect(viewer.getByText("MANUAL")).toBeVisible();

  // One click links it to the right expense
  await viewer.getByRole("button", { name: /Link this bill to BESCOM/i }).click();
  await expect(page.getByText(/Linked receipt to BESCOM/i)).toBeVisible();
  await expect(viewer.getByText("Fully allocated", { exact: true })).toBeVisible();
  await expect(viewer.getByRole("list", { name: "Receipt payment reviews" })).toContainText("BESCOM · Verified");
  await expect(viewer.getByText("Likely expense for this bill")).toHaveCount(0);

  // The correction is permanent: re-scanning the bills folder must not overwrite it
  await page.getByRole("button", { name: /Refresh & Reconcile Apr 2026/i }).click();
  await expect(page.getByText(/Refreshed workspace files/i)).toBeVisible();
  const after = page.getByRole("region", { name: "Receipt viewer" });
  await expect(after.getByText("MANUAL")).toBeVisible();
  await expect(after.getByLabel("Amount (₹)")).toHaveValue("92557.00");
});

test("[QA-BROWSER-009] selecting an expense shortlists its likely bill and shows every bill as a thumbnail", async ({ page }) => {
  await page.setViewportSize({ width: 1360, height: 860 });
  const wsDir = createWorkspaceWithUnreadableBill();
  await page.goto("/");
  await page.getByLabel("Society / RWA Name").fill("Bill Finder RWA");
  await page.getByLabel("Financial Year").selectOption("FY 2026-27");
  await page.getByLabel("Local Workspace Folder Path").fill(wsDir);
  await page.getByRole("button", { name: /Import, Verify & Reconcile All Months/i }).click();
  await expect(page.getByText(/No bank statements were imported/i)).toBeVisible();
  await page.getByRole("button", { name: /Open Workbench Anyway/i }).click();
  await page.getByRole("tab", { name: /Unmatched Register/i }).click();

  const viewer = page.getByRole("region", { name: "Receipt viewer" });
  // An unreadable bill is still reachable by eye: thumbnail with a "Not read" badge
  await expect(viewer.getByText("Not read")).toBeVisible();
  const strip = viewer.getByRole("group", { name: "All bills" });
  await expect(strip.getByRole("button", { name: /^VCH-/ })).toHaveCount(1);

  // Once the amount is typed in, picking the expense puts that bill first
  await viewer.getByRole("button", { name: /^Unparsed \(1\)/ }).click();
  await viewer.getByLabel("Amount (₹)").fill("92,557");
  await viewer.getByLabel("Vendor").fill("Meter Reading Co");
  await viewer.getByRole("button", { name: "Save" }).click();
  await expect(page.getByText(/Bill details saved/i)).toBeVisible();

  // Leave the viewer on a filter and a search that hide the bill, as a manager mid-search would
  await viewer.getByRole("button", { name: /^Unparsed \(0\)/ }).click();
  await viewer.getByLabel(/Filter receipts/).fill("zzz-no-such-text");

  const expenseRow = page.getByRole("row").filter({ hasText: "BESCOM" }).first();
  await expenseRow.getByRole("button", { name: "Attach Bill" }).click();
  await expect(expenseRow.getByRole("button", { name: "Selected" })).toHaveAttribute("aria-pressed", "true");
  await expect(viewer.getByText(/^Likely bills for/)).toBeVisible();
  const chip = viewer.getByRole("button", { name: /Amount matches/ });
  await expect(chip).toHaveCount(1);
  // The bill must actually be on screen, even though the Unparsed filter was active a moment ago
  await expect(chip).toHaveAttribute("aria-pressed", "true");
  await expect(viewer.getByText(/Every bill in this month was read successfully/)).toHaveCount(0);
  await expect(viewer.getByText(/No receipts match this filter/)).toHaveCount(0);

  // Magnifier lens follows the cursor over the bill
  await viewer.getByRole("button", { name: "Magnifier" }).click();
  await viewer.getByRole("img", { name: /^Receipt image/ }).hover();
  await expect(page.getByTestId("receipt-magnifier-lens")).toBeVisible();

  // Full-screen view opens large, zooms, and closes with Escape
  await viewer.getByRole("button", { name: "Open in full window" }).click();
  const big = page.getByRole("dialog", { name: "Receipt inspector" });
  await expect(big).toBeVisible();
  await big.getByRole("button", { name: "Zoom in receipt" }).click();
  await expect(big.getByText("125%")).toBeVisible();
  await page.keyboard.press("Escape");
  await expect(big).toHaveCount(0);

  await page.getByRole("button", { name: "Collapse Audit months" }).click();
  const monthRail = page.locator('aside[aria-label="Audit months"]');
  await expect.poll(() => monthRail.evaluate((element) => element.getBoundingClientRect().width)).toBe(44);
  await page.getByRole("button", { name: "30/70" }).click();
  const inspector = viewer.locator('[aria-label="Receipt inspector"]');
  await expect.poll(() => inspector.evaluate((element) => element.getBoundingClientRect().width)).toBeGreaterThanOrEqual(500);

  await viewer.getByRole("button", { name: /Link to BESCOM/i }).click();
  await expect(expenseRow.getByRole("button", { name: "View / Change Bill" })).toHaveAttribute("aria-pressed", "true");
  await expect(expenseRow.getByRole("button", { name: "Selected" })).toHaveCount(0);
});

test("[QA-BROWSER-010] switching to an expense with no likely bill leaves the previous bill and shows the first unlinked one", async ({ page }) => {
  const wsDir = createWorkspaceWithUnreadableBill(true);
  await page.goto("/");
  await page.getByLabel("Society / RWA Name").fill("Switch RWA");
  await page.getByLabel("Financial Year").selectOption("FY 2026-27");
  await page.getByLabel("Local Workspace Folder Path").fill(wsDir);
  await page.getByRole("button", { name: /Import, Verify & Reconcile All Months/i }).click();
  await expect(page.getByText(/No bank statements were imported/i)).toBeVisible();
  await page.getByRole("button", { name: /Open Workbench Anyway/i }).click();
  await page.getByRole("tab", { name: /Unmatched Register/i }).click();
  const viewer = page.getByRole("region", { name: "Receipt viewer" });

  // Bill 1: type its amount and link it to BESCOM
  await viewer.getByRole("button", { name: /^Unparsed \(2\)/ }).click();
  await viewer.getByLabel("Amount (₹)").fill("92,557");
  await viewer.getByLabel("Vendor").fill("Meter Reading Co");
  await viewer.getByRole("button", { name: "Save" }).click();
  await expect(page.getByText(/Bill details saved/i)).toBeVisible();
  await viewer.getByRole("button", { name: /^All \(2\)/ }).click();
  await viewer.getByRole("group", { name: "All bills" }).getByRole("button", { name: /^VCH-.*-001/ }).click();
  await viewer.getByRole("button", { name: /Link this bill to BESCOM/i }).click();
  await expect(page.getByText(/Linked receipt to BESCOM/i)).toBeVisible();

  // Look at the linked bill 1, then pick the other expense: its only candidate is unread bill 2
  await viewer.getByRole("group", { name: "All bills" }).getByRole("button", { name: /^VCH-.*-001/ }).click();
  await expect(viewer.locator("span.font-mono", { hasText: /VCH-.*-001$/ })).toBeVisible();
  await page.getByRole("button", { name: "Attach Bill" }).first().click();

  // The viewer must move off the already-linked bill, say why, and offer the unlinked one
  await expect(viewer.locator("span.font-mono", { hasText: /VCH-.*-002$/ })).toBeVisible();
  await expect(viewer.getByText(/No likely bill found for/)).toBeVisible();
});

/** Build a valid single-page PDF 1.4 with selectable text so both pdfplumber and pdf.js render it cleanly. */
function makeMinimalPdf(lines: string[]): Buffer {
  const esc = (s: string) => s.replace(/([()\\])/g, "\\$1");
  const contentOps = [
    "BT",
    "/F1 14 Tf",
    "50 720 Td",
    ...lines.map((line, i) => `${i === 0 ? "" : "0 -22 Td "}(${esc(line)}) Tj`),
    "ET",
  ].join("\n");
  const objects = [
    "1 0 obj\n<< /Type /Catalog /Pages 2 0 R >>\nendobj\n",
    "2 0 obj\n<< /Type /Pages /Kids [3 0 R] /Count 1 >>\nendobj\n",
    "3 0 obj\n<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Resources << /Font << /F1 4 0 R >> >> /Contents 5 0 R >>\nendobj\n",
    "4 0 obj\n<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>\nendobj\n",
    `5 0 obj\n<< /Length ${Buffer.byteLength(contentOps, "utf-8")} >>\nstream\n${contentOps}\nendstream\nendobj\n`,
  ];
  let out = "%PDF-1.4\n";
  const offsets: number[] = [];
  for (const obj of objects) {
    offsets.push(Buffer.byteLength(out, "utf-8"));
    out += obj;
  }
  const xrefStart = Buffer.byteLength(out, "utf-8");
  out += `xref\n0 ${objects.length + 1}\n0000000000 65535 f \n`;
  for (const off of offsets) {
    out += `${String(off).padStart(10, "0")} 00000 n \n`;
  }
  out += `trailer\n<< /Size ${objects.length + 1} /Root 1 0 R >>\nstartxref\n${xrefStart}\n%%EOF\n`;
  return Buffer.from(out, "utf-8");
}

function createCrossMonthPdfWorkspace(): string {
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), "rwa-e2e-xmonth-pdf-"));
  const aprBills = path.join(dir, "All Bills", "April 2026");
  fs.mkdirSync(aprBills, { recursive: true });
  fs.writeFileSync(
    path.join(aprBills, "Apex_Painting_Invoice_100000.pdf"),
    makeMinimalPdf(["Apex Painting Services", "Invoice No: APX-2026-01", "Grand Total: 100000.00"])
  );
  fs.writeFileSync(
    path.join(dir, "Expense_tracker_2026.csv"),
    [
      "date,Month,Quarter,Category,Subcategory,Description,Amount,Payment Method,Vendor Name,Receipt Number,Approved By",
      "2026-04-05,April,Q2,Maintenance,Painting,Exterior painting advance,40000,NEFT,Apex Painting,,Treasurer",
      "2026-05-05,May,Q2,Maintenance,Painting,Exterior painting final balance,60000,NEFT,Apex Painting,,Treasurer",
    ].join("\n"),
    "utf-8"
  );
  return dir;
}

test("[QA-BROWSER-011] cross-month PDF bill: inspect PDF with magnifier & full window, link Apr ₹40k + May ₹60k to one ₹1L invoice", async ({ page }) => {
  await page.setViewportSize({ width: 1360, height: 860 });
  const wsDir = createCrossMonthPdfWorkspace();
  await page.goto("/");
  await page.getByLabel("Society / RWA Name").fill("Cross Month PDF RWA");
  await page.getByLabel("Financial Year").selectOption("FY 2026-27");
  await page.getByLabel("Local Workspace Folder Path").fill(wsDir);
  await page.getByRole("button", { name: /Import, Verify & Reconcile All Months/i }).click();
  await expect(page.getByText(/No bank statements were imported/i)).toBeVisible();
  await page.getByRole("button", { name: /Open Workbench Anyway/i }).click();

  const monthRail = page.locator('aside[aria-label="Audit months"]');

  // April 2026: inspect PDF bill via shared ReceiptInspector (canvas, Page 1 of 1, Magnifier, Full Window)
  await monthRail.getByRole("button", { name: /^Apr 2026/i }).click();
  await page.getByRole("tab", { name: /Unmatched Register/i }).click();
  const viewer = page.getByRole("region", { name: "Receipt viewer" });

  await expect(viewer.locator('canvas[aria-label="PDF page 1"]')).toBeVisible();
  await expect(viewer.getByText("Page 1 of 1")).toBeVisible();
  await expect(viewer.getByRole("button", { name: "Magnifier" })).toBeVisible();
  await viewer.getByRole("button", { name: "Open in full window" }).click();
  const pdfDialog = page.getByRole("dialog", { name: "Receipt inspector" });
  await expect(pdfDialog).toBeVisible();
  await expect(pdfDialog.getByRole("button", { name: "Magnifier" })).toBeVisible();
  await page.keyboard.press("Escape");
  await expect(pdfDialog).toHaveCount(0);

  // Link April ₹40,000 advance -> Partly linked (₹40,000 of ₹1,00,000)
  await page.getByRole("button", { name: "Attach Bill" }).first().click();
  await viewer.getByRole("button", { name: /Link to Apex Painting/i }).click();
  await expect(page.getByText(/Partly linked · ₹40,000\.00 of ₹1,00,000\.00/i).first()).toBeVisible();

  // Switch to May and attach the April PDF to the final payment.
  await monthRail.getByRole("button", { name: /^May 2026/i }).click();
  await page.getByRole("tab", { name: /Unmatched Register/i }).click();
  await viewer.getByRole("button", { name: "All FY" }).click();
  await page.getByRole("button", { name: "Attach Bill" }).first().click();
  await expect(viewer.getByRole("button", { name: /Remaining ₹60,000\.00 matches this payment/i })).toBeVisible();
  await viewer.getByRole("button", { name: /Link to Apex Painting/i }).click();
  await expect(page.getByText(/Verified · VCH-2026-04-001/i).first()).toBeVisible();
  const reviews = viewer.getByRole("list", { name: "Receipt payment reviews" });
  await expect(reviews).toContainText("2026-04 · Apex Painting · Verified");
  await expect(reviews).toContainText("2026-05 · Apex Painting · Verified");

  // Clicking View / Change Bill on May's row loads the cross-month April PDF directly (even in default This Month view)
  await monthRail.getByRole("button", { name: /^Apr 2026/i }).click();
  await monthRail.getByRole("button", { name: /^May 2026/i }).click();
  await page.getByRole("tab", { name: /Unmatched Register/i }).click();
  await page.getByRole("button", { name: "View / Change Bill" }).first().click();
  await expect(viewer.locator('canvas[aria-label="PDF page 1"]')).toBeVisible();
  await expect(viewer.getByText("VCH-2026-04-001").first()).toBeVisible();

  const mayBills = path.join(wsDir, "All Bills", "May 2026");
  fs.mkdirSync(mayBills, { recursive: true });
  fs.writeFileSync(path.join(mayBills, "Replacement_60000.pdf"),
    makeMinimalPdf(["Replacement invoice", "Grand Total: 60000.00"]));
  await page.getByRole("button", { name: /Refresh & Reconcile May 2026/i }).click();
  await expect(page.getByText(/Refreshed workspace files/i)).toBeVisible();
  await viewer.getByRole("button", { name: /VCH-2026-05-001 · Amount matches/i }).click();
  await viewer.getByRole("button", { name: /Link to Apex Painting/i }).click();
  await expect(page.getByText(/Verified · VCH-2026-05-001/i).first()).toBeVisible();

  await page.reload();
  await monthRail.getByRole("button", { name: /^Apr 2026/i }).click();
  await page.getByRole("tab", { name: /Unmatched Register/i }).click();
  await page.getByRole("button", { name: "View / Change Bill" }).first().click();
  await expect(reviews).toContainText("2026-04 · Apex Painting · Verified");
  await expect(reviews).not.toContainText("2026-05 · Apex Painting");
  await monthRail.getByRole("button", { name: /^May 2026/i }).click();
  await page.getByRole("tab", { name: /Unmatched Register/i }).click();
  await expect(page.getByText(/Verified · VCH-2026-05-001/i).first()).toBeVisible();
});

test("[QA-BROWSER-012] stage payments in different months and review each shared receipt link", async ({ page }) => {
  const wsDir = createCrossMonthPdfWorkspace();
  await page.goto("/");
  await page.getByLabel("Society / RWA Name").fill("Cross Month Staging RWA");
  await page.getByLabel("Financial Year").selectOption("FY 2026-27");
  await page.getByLabel("Local Workspace Folder Path").fill(wsDir);
  await page.getByRole("button", { name: /Import, Verify & Reconcile All Months/i }).click();
  await expect(page.getByText(/No bank statements were imported/i)).toBeVisible();
  await page.getByRole("button", { name: /Open Workbench Anyway/i }).click();
  const rail = page.locator('aside[aria-label="Audit months"]');
  await rail.getByRole("button", { name: /^Apr 2026/i }).click();
  await page.getByRole("tab", { name: /Unmatched Register/i }).click();
  await page.getByRole("checkbox", { name: /Stage Apex Painting.*40,000/i }).check();
  await rail.getByRole("button", { name: /^May 2026/i }).click();
  await page.getByRole("checkbox", { name: /Stage Apex Painting.*60,000/i }).check();
  const staged = page.getByRole("region", { name: "Staged expense payments" });
  await expect(staged).toContainText("2 rows · ₹1,00,000.00");
  await expect(staged).toContainText("2026-04");
  await expect(staged).toContainText("2026-05");
  const viewer = page.getByRole("region", { name: "Receipt viewer" });
  await viewer.getByRole("button", { name: "All FY" }).click();
  await expect(viewer.getByRole("button", { name: "Link this bill to all 2 payments" })).toBeVisible();
  await staged.getByRole("button", { name: /Link bill to all/i }).click();
  await expect(staged).toHaveCount(0);
  const reviews = viewer.getByRole("list", { name: "Receipt payment reviews" });
  await expect(reviews).toContainText("2026-04 · Apex Painting · Suggested · Needs review");
  await expect(reviews).toContainText("2026-05 · Apex Painting · Suggested · Needs review");
  await page.getByRole("button", { name: "View / Change Bill" }).first().click();
  await viewer.getByRole("button", { name: "Confirm receipt" }).click();
  await expect(reviews).toContainText("2026-05 · Apex Painting · Verified");
  await expect(reviews).toContainText("2026-04 · Apex Painting · Suggested · Needs review");
  await page.reload();
  await rail.getByRole("button", { name: /^Apr 2026/i }).click();
  await page.getByRole("tab", { name: /Unmatched Register/i }).click();
  await page.getByRole("button", { name: "View / Change Bill" }).first().click();
  await expect(reviews).toContainText("2026-04 · Apex Painting · Suggested · Needs review");
  await viewer.getByRole("button", { name: "Confirm receipt" }).click();
  await expect(reviews).toContainText("2026-04 · Apex Painting · Verified");
  await expect(reviews).toContainText("2026-05 · Apex Painting · Verified");
});

test("[QA-BROWSER-014] link a suggested cross-month group and unlink only one payment", async ({ page }) => {
  const wsDir = createCrossMonthPdfWorkspace();
  await page.goto("/");
  await page.getByLabel("Society / RWA Name").fill("Cross Month Group RWA");
  await page.getByLabel("Financial Year").selectOption("FY 2026-27");
  await page.getByLabel("Local Workspace Folder Path").fill(wsDir);
  await page.getByRole("button", { name: /Import, Verify & Reconcile All Months/i }).click();
  await page.getByRole("button", { name: /Open Workbench Anyway/i }).click();
  const rail = page.locator('aside[aria-label="Audit months"]');
  await rail.getByRole("button", { name: /^Apr 2026/i }).click();
  await page.getByRole("tab", { name: /Unmatched Register/i }).click();
  const viewer = page.getByRole("region", { name: "Receipt viewer" });
  await viewer.getByRole("button", { name: "Link this bill to all 2 payments" }).click();
  const reviews = viewer.getByRole("list", { name: "Receipt payment reviews" });
  await expect(reviews).toContainText("2026-04 · Apex Painting · Suggested · Needs review");
  await expect(reviews).toContainText("2026-05 · Apex Painting · Suggested · Needs review");
  await page.getByRole("button", { name: "View / Change Bill" }).first().click();
  await viewer.getByRole("button", { name: "Confirm receipt" }).click();
  await expect(reviews).toContainText("2026-04 · Apex Painting · Verified");
  await viewer.getByRole("button", { name: "Unlink bill" }).first().click();
  await expect(reviews).not.toContainText("2026-04 · Apex Painting");
  await expect(reviews).toContainText("2026-05 · Apex Painting · Suggested · Needs review");
});
