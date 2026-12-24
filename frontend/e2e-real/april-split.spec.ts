import { test, expect } from "@playwright/test";
import path from "path";
import { fileURLToPath } from "url";

const shots = path.join(path.dirname(fileURLToPath(import.meta.url)), "..", "test-results", "april");

test("April: the SK Security split payment is ONE row and its bill can be attached", async ({ page }) => {
  await page.goto("/");
  await page.screenshot({ path: path.join(shots, "00-home.png") });
  await page.getByRole("button", { name: /Resume Audit/i }).click();
  await page.waitForTimeout(1500);
  await page.screenshot({ path: path.join(shots, "00b-after-resume.png"), fullPage: true });
  const open = page.getByRole("button", { name: /Open Monthly Audit Workbench/i });
  if (await open.count()) await open.click();
  await expect(page.getByRole("heading", { name: "Apr 2026", exact: true })).toBeVisible({ timeout: 20_000 });
  await page.getByRole("tab", { name: /Matched & Vouching/i }).click();
  await page.screenshot({ path: path.join(shots, "01-matched.png"), fullPage: true });

  const group = page.getByText(/One bank payment covering 5 register entries/i);
  await expect(group).toHaveCount(1);
  const row = page.locator("tr", { has: group });
  await expect(row).toHaveCount(1);
  await expect(row.getByText(/SK SECURITY SERVICES/i).first()).toBeVisible();
  await expect(row.getByRole("button", { name: /Attach Bill|View \/ Change Bill/ })).toHaveCount(5);
  await row.scrollIntoViewIfNeeded();
  await row.screenshot({ path: path.join(shots, "02-split-row.png") });

  // select one entry: the viewer should react to that entry
  await row.getByRole("button", { name: /Attach Bill|View \/ Change Bill/ }).first().click();
  await expect(row.getByRole("button", { name: "Selected" })).toHaveCount(1);
  await page.screenshot({ path: path.join(shots, "03-selected.png"), fullPage: true });
});
