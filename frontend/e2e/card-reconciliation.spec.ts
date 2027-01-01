import { spawnSync } from "node:child_process";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import { qaPython } from "../qa/runtime";
import { test, expect } from "./qa-fixture";

function createWorkspace(): string {
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), "rwa-card-e2e-"));
  const bills = path.join(dir, "All Bills", "April");
  fs.mkdirSync(bills, { recursive: true });
  fs.writeFileSync(path.join(dir, "Expense_tracker_2026.csv"), [
    "date,Month,Quarter,Category,Subcategory,Description,Amount,Payment Method,Vendor Name,Receipt Number,Approved By",
    "2026-04-04,April,Q2,Maintenance,General,Grouped charges,300,Credit Card,Various,,Treasurer",
    "2026-05-01,May,Q2,Maintenance,General,Pending charge,75,Credit Card,Pending Shop,,Treasurer",
  ].join("\n"));
  const script = `
import sys
from pathlib import Path
from pypdf import PdfWriter
from pypdf.generic import DecodedStreamObject, DictionaryObject, NameObject

def write_pdf(path, lines):
    writer = PdfWriter()
    page = writer.add_blank_page(width=612, height=792)
    page[NameObject("/Resources")] = DictionaryObject({
        NameObject("/Font"): DictionaryObject({
            NameObject("/F1"): DictionaryObject({
                NameObject("/Type"): NameObject("/Font"),
                NameObject("/Subtype"): NameObject("/Type1"),
                NameObject("/BaseFont"): NameObject("/Helvetica"),
            })
        })
    })
    content = DecodedStreamObject()
    content.set_data(b"BT /F1 12 Tf 50 720 Td " + b" ".join(
        (b"0 -20 Td " if i else b"") + b"(" + line.encode("ascii") + b") Tj"
        for i, line in enumerate(lines)
    ) + b" ET")
    page[NameObject("/Contents")] = writer._add_object(content)
    with path.open("wb") as stream:
        writer.write(stream)

root = Path(sys.argv[1])
write_pdf(root / "card-statement.pdf", [
    "Credit Card Statement",
    "Statement Period: 17/03/2026 to 16/04/2026",
    "Opening Balance: 0.00",
    "Purchases and Fees: 300.00",
    "Payments and Credits: 0.00",
    "Total Amount Due: 300.00",
    "20/03/2026 ALPHA STORE 100.00 DR",
    "21/03/2026 BETA STORE 100.00 DR",
    "01/04/2026 GAMMA STORE 100.00 DR",
])
write_pdf(root / "alpha-receipt.pdf", ["ALPHA STORE", "Purchase receipt"])
`;
  const result = spawnSync(qaPython(), ["-c", script, bills], { encoding: "utf8" });
  if (result.status !== 0) throw new Error(`Synthetic PDF creation failed: ${result.stderr}`);
  return dir;
}

test("card cycle review survives refresh with cross-month allocations and receipt undo", async ({ page }) => {
  const workspace = createWorkspace();
  await page.goto("/");
  await page.getByLabel("Society / RWA Name").fill("Synthetic Card Audit");
  await page.getByLabel("Financial Year").selectOption("FY 2026-27");
  await page.getByLabel("Local Workspace Folder Path").fill(workspace);
  await page.getByRole("button", { name: /Import, Verify & Reconcile All Months/i }).click();
  await expect(page.getByText(/Balances Verified & 2 Month\(s\) Reconciled/i)).toBeVisible();
  await page.getByRole("button", { name: /Open Monthly Audit Workbench/i }).click();
  await page.getByRole("tab", { name: /Credit Card, Cash & TDS/i }).click();
  const card = page.getByRole("region", { name: "Credit card reconciliation" });
  await expect(card.getByText("ALPHA STORE")).toBeVisible();
  await expect(card.getByText(/Balance: balanced/)).toBeVisible();
  for (const merchant of ["ALPHA STORE", "BETA STORE", "GAMMA STORE"]) {
    await card.getByRole("checkbox", { name: new RegExp(`Select charge ${merchant}`) }).check();
  }
  const tracker = card.getByLabel("Link selected charges to tracker entry");
  await tracker.selectOption((await tracker.locator("option").filter({ hasText: "Various" }).getAttribute("value"))!);
  await card.getByRole("button", { name: "Link selected charges" }).click();
  await expect(card.getByText("Proposed allocation")).toBeVisible();
  await expect(card.getByText("Mar 2026 · ₹200.00", { exact: true })).toBeVisible();
  await expect(card.getByText("Apr 2026 · ₹100.00", { exact: true })).toBeVisible();
  await card.getByLabel("Review note").fill("Synthetic evidence reviewed");
  await card.getByRole("button", { name: "Confirm allocation" }).click();
  await expect(card.getByText("Confirmed allocation")).toBeVisible();

  const alpha = card.locator("div.rounded-xl").filter({ hasText: "ALPHA STORE" });
  const receipt = alpha.getByLabel("Receipt for ALPHA STORE");
  await receipt.selectOption((await receipt.locator("option").filter({ hasText: "alpha-receipt.pdf" }).getAttribute("value"))!);
  await alpha.getByRole("button", { name: "Verify receipt" }).click();
  await expect(alpha.getByText("Verified by auditor")).toBeVisible();
  await alpha.getByRole("button", { name: "Undo receipt for ALPHA STORE" }).click();
  await expect(alpha.getByText("Receipt missing")).toBeVisible();
  await page.getByRole("button", { name: /Refresh & Reconcile Apr 2026/i }).click();
  await expect(page.getByText(/Refreshed workspace files/i)).toBeVisible();
  await expect(card.getByText("Confirmed allocation")).toBeVisible();
  await expect(alpha.getByText("Receipt missing")).toBeVisible();
  await page.getByRole("button", { name: /May 2026/i }).click();
  await expect(card.getByText("Statement pending")).toBeVisible();
});
