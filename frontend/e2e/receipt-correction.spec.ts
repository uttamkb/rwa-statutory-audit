import { test, expect } from "@playwright/test";
import fs from "fs";
import os from "os";
import path from "path";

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
      "2026-04-05,April,Q2,Utilities,Electricity,Power bill,94559,NEFT,BESCOM,,Treasurer",
      "2026-04-06,April,Q2,Utilities,Water,Tanker,94559,NEFT,Cauvery Tankers,,Treasurer",
    ].join("\n"),
    "utf-8"
  );
  return dir;
}

test("unreadable bill: enter what is printed on it, pick the suggested expense, link and move on", async ({ page }) => {
  const wsDir = createWorkspaceWithUnreadableBill();
  await page.goto("/");
  await page.getByLabel("Society / RWA Name").fill("Receipt Correction RWA");
  await page.getByLabel("Financial Year").selectOption("FY 2026-27");
  await page.getByLabel("Local Workspace Folder Path").fill(wsDir);
  await page.getByRole("button", { name: /Import, Verify & Reconcile All Months/i }).click();
  await expect(page.getByText(/Balances Verified/i)).toBeVisible();
  await page.getByRole("button", { name: /Open Monthly Audit Workbench/i }).click();
  await page.getByRole("tab", { name: /Unmatched Register/i }).click();

  const viewer = page.getByRole("region", { name: "Receipt viewer" });
  await expect(viewer).toBeVisible();

  // The bill has no parsed amount: it is in the Unparsed queue and its entry form opens by itself
  await viewer.getByRole("button", { name: /^Unparsed \(1\)/ }).click();
  await expect(viewer.getByText("Not auto-parsed").first()).toBeVisible();
  await expect(viewer.getByText(/No text could be read/i)).toBeVisible();
  // No amount yet -> nothing to suggest
  await expect(viewer.getByText("Likely expense for this bill")).toHaveCount(0);

  // Type what is printed on the bill and save (vendor deliberately unhelpful so it cannot auto-link)
  await viewer.getByLabel("Amount (₹)").fill("94,559");
  await viewer.getByLabel("Vendor").fill("Meter Reading Co");
  await viewer.getByRole("button", { name: "Save" }).click();
  await expect(page.getByText(/Bill details saved/i)).toBeVisible();

  // Same amount on two expenses -> not unique, so it stays unlinked and the app suggests both
  await viewer.getByRole("button", { name: /^All \(1\)/ }).click();
  await expect(viewer.getByText("Likely expense for this bill")).toBeVisible();
  await expect(viewer.getByText("Amount matches")).toHaveCount(2);
  await viewer.getByRole("button", { name: /Read text/ }).click(); // collapsed once the amount is known
  await expect(viewer.getByText("MANUAL")).toBeVisible();

  // One click links it to the right expense
  await viewer.getByRole("button", { name: /Link this bill to BESCOM/i }).click();
  await expect(page.getByText(/Linked receipt to BESCOM/i)).toBeVisible();
  await expect(viewer.getByText("Linked", { exact: true })).toBeVisible();
  await expect(viewer.getByText("Likely expense for this bill")).toHaveCount(0);

  // The correction is permanent: re-scanning the bills folder must not overwrite it
  await page.getByRole("button", { name: /Refresh & Reconcile Apr 2026/i }).click();
  await expect(page.getByText(/Refreshed workspace files/i)).toBeVisible();
  const after = page.getByRole("region", { name: "Receipt viewer" });
  await after.getByRole("button", { name: /Read text/ }).click();
  await expect(after.getByText("MANUAL")).toBeVisible();
  await expect(after.getByLabel("Amount (₹)")).toHaveValue("94559.00");
});

test("selecting an expense shortlists its likely bill and shows every bill as a thumbnail", async ({ page }) => {
  const wsDir = createWorkspaceWithUnreadableBill();
  await page.goto("/");
  await page.getByLabel("Society / RWA Name").fill("Bill Finder RWA");
  await page.getByLabel("Financial Year").selectOption("FY 2026-27");
  await page.getByLabel("Local Workspace Folder Path").fill(wsDir);
  await page.getByRole("button", { name: /Import, Verify & Reconcile All Months/i }).click();
  await expect(page.getByText(/Balances Verified/i)).toBeVisible();
  await page.getByRole("button", { name: /Open Monthly Audit Workbench/i }).click();
  await page.getByRole("tab", { name: /Unmatched Register/i }).click();

  const viewer = page.getByRole("region", { name: "Receipt viewer" });
  // An unreadable bill is still reachable by eye: thumbnail with a "Not read" badge
  await expect(viewer.getByText("Not read")).toBeVisible();
  const strip = viewer.getByRole("group", { name: "All bills" });
  await expect(strip.getByRole("button", { name: /^VCH-/ })).toHaveCount(1);

  // Once the amount is typed in, picking the expense puts that bill first
  await viewer.getByRole("button", { name: /^Unparsed \(1\)/ }).click();
  await viewer.getByLabel("Amount (₹)").fill("94,559");
  await viewer.getByLabel("Vendor").fill("Meter Reading Co");
  await viewer.getByRole("button", { name: "Save" }).click();
  await expect(page.getByText(/Bill details saved/i)).toBeVisible();

  // Leave the viewer on a filter and a search that hide the bill, as a manager mid-search would
  await viewer.getByRole("button", { name: /^Unparsed \(0\)/ }).click();
  await viewer.getByLabel(/Filter receipts/).fill("zzz-no-such-text");

  await page.getByRole("button", { name: "Attach Bill" }).first().click();
  await expect(viewer.getByText(/^Likely bills for/)).toBeVisible();
  const chip = viewer.getByRole("button", { name: /Amount matches/ });
  await expect(chip).toHaveCount(1);
  // The bill must actually be on screen, even though the Unparsed filter was active a moment ago
  await expect(chip).toHaveAttribute("aria-pressed", "true");
  await expect(viewer.getByText(/Every bill in this month was read successfully/)).toHaveCount(0);
  await expect(viewer.getByText(/No receipts match this filter/)).toHaveCount(0);

  // Magnifier lens follows the cursor over the bill
  await viewer.getByRole("button", { name: "Magnifier" }).click();
  await viewer.getByRole("img", { name: /^Receipt VCH-/ }).hover();
  await expect(page.getByTestId("bill-lens")).toBeVisible();

  // Full-screen view opens large, zooms, and closes with Escape
  await viewer.getByRole("button", { name: "Enlarge receipt" }).click();
  const big = page.getByRole("dialog", { name: /full screen/ });
  await expect(big).toBeVisible();
  await big.getByRole("button", { name: "Zoom in full screen" }).click();
  await expect(big.getByText("175%")).toBeVisible();
  await page.keyboard.press("Escape");
  await expect(big).toHaveCount(0);
});

test("switching to an expense with no likely bill leaves the previous bill and shows the first unlinked one", async ({ page }) => {
  const wsDir = createWorkspaceWithUnreadableBill(true);
  await page.goto("/");
  await page.getByLabel("Society / RWA Name").fill("Switch RWA");
  await page.getByLabel("Financial Year").selectOption("FY 2026-27");
  await page.getByLabel("Local Workspace Folder Path").fill(wsDir);
  await page.getByRole("button", { name: /Import, Verify & Reconcile All Months/i }).click();
  await expect(page.getByText(/Balances Verified/i)).toBeVisible();
  await page.getByRole("button", { name: /Open Monthly Audit Workbench/i }).click();
  await page.getByRole("tab", { name: /Unmatched Register/i }).click();
  const viewer = page.getByRole("region", { name: "Receipt viewer" });

  // Bill 1: type its amount and link it to BESCOM
  await viewer.getByRole("button", { name: /^Unparsed \(2\)/ }).click();
  await viewer.getByLabel("Amount (₹)").fill("94,559");
  await viewer.getByLabel("Vendor").fill("Meter Reading Co");
  await viewer.getByRole("button", { name: "Save" }).click();
  await expect(page.getByText(/Bill details saved/i)).toBeVisible();
  await viewer.getByRole("button", { name: /^All \(2\)/ }).click();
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
