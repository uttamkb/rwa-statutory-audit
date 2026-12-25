import { test, expect } from "@playwright/test";
import crypto from "node:crypto";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import { startQaServer } from "../qa/runtime";

function b64url(buf: Buffer): string {
  return buf.toString("base64").replace(/\+/g, "-").replace(/\//g, "_").replace(/=+$/, "");
}

function makeTestLicenceKeypair() {
  const { publicKey, privateKey } = crypto.generateKeyPairSync("ed25519");
  // Raw 32-byte Ed25519 public key is the last 32 bytes of SPKI DER
  const spki = publicKey.export({ type: "spki", format: "der" }) as Buffer;
  const rawPubB64 = spki.subarray(spki.length - 32).toString("base64");
  const signLicence = (societyName: string, fy: string) => {
    const normalized = societyName.trim().replace(/\s+/g, " ").toLowerCase();
    const payload = Buffer.from(
      JSON.stringify({ fy, society: normalized, v: 1 }),
      "utf-8"
    );
    const sig = crypto.sign(null, payload, privateKey);
    return `${b64url(payload)}.${b64url(sig)}`;
  };
  return { rawPubB64, signLicence };
}

test("[QA-BROWSER-016] licensed (non-draft) export flow: DRAFT -> reject bad/wrong-society keys -> apply valid key -> clean pack", async ({
  page,
}) => {
  const { rawPubB64, signLicence } = makeTestLicenceKeypair();
  const server = await startQaServer({ env: { RWA_LICENCE_PUBLIC_KEY_B64: rawPubB64 } });
  const wsDir = fs.mkdtempSync(path.join(os.tmpdir(), "rwa-licensed-e2e-"));

  try {
    fs.mkdirSync(path.join(wsDir, "statements"), { recursive: true });
    fs.mkdirSync(path.join(wsDir, "register"), { recursive: true });
    fs.writeFileSync(
      path.join(wsDir, "statements", "HDFC_Operating.csv"),
      [
        "HDFC BANK",
        "Account No: 50100998877665",
        "Date,Narration,Chq./Ref.No.,Value Dt,Withdrawal Amt.,Deposit Amt.,Closing Balance",
        "05/04/2026,NEFT-BESCOM POWER,R1,05/04/2026,15000.00,0.00,485000.00",
      ].join("\n"),
      "utf-8"
    );
    fs.writeFileSync(
      path.join(wsDir, "register", "Expense_tracker_2026.csv"),
      [
        "date,Month,Quarter,Category,Subcategory,Description,Amount,Payment Method,Vendor Name,Receipt Number,Approved By",
        "2026-04-05,April,Q1,Utilities,Electricity,BESCOM Power,15000,NEFT,BESCOM,INV-1,Treasurer",
      ].join("\n"),
      "utf-8"
    );

    await page.goto(server.baseURL);
    await page.getByLabel("Society / RWA Name").fill("Licensed Test RWA");
    await page.getByLabel("Financial Year").selectOption("FY 2026-27");
    await page.getByLabel("Local Workspace Folder Path").fill(wsDir);
    await page.getByRole("button", { name: /Import, Verify & Reconcile All Months/i }).click();
    await expect(page.getByText(/Balances Verified/i)).toBeVisible();
    await page.getByRole("button", { name: /Open Monthly Audit Workbench/i }).click();

    await page.getByRole("button", { name: /4\. Export Pack/i }).click();
    await expect(page.getByText("DRAFT — no licence key")).toBeVisible();

    // 1. Unlicensed export produces DRAFT report
    await page.getByRole("button", { name: /Stitch Period & Generate Statutory Audit Pack/i }).click();
    await expect(page.getByRole("status")).toContainText("DRAFT — UNLICENSED COPY");
    const reportPath = path.join(wsDir, "audit_output", "consolidated", "Statutory_Audit_Report_FY_2026-27.md");
    expect(fs.readFileSync(reportPath, "utf-8")).toContain("DRAFT — UNLICENSED COPY");

    // 2. Garbage key is rejected with an inline alert
    const keyInput = page.getByPlaceholder("Paste the key you received");
    await keyInput.fill("not-a-valid-key");
    await page.getByRole("button", { name: "Apply key" }).click();
    await expect(page.getByRole("alert")).toContainText(/valid licence key|signature/i);

    // 3. Key signed for a different society is rejected
    await keyInput.fill(signLicence("Other Society RWA", "FY 2026-27"));
    await page.getByRole("button", { name: "Apply key" }).click();
    await expect(page.getByRole("alert")).toContainText(/different society name or financial year/i);

    // 4. Valid key activates licence and produces clean (non-DRAFT) export
    await keyInput.fill(signLicence("Licensed Test RWA", "FY 2026-27"));
    await page.getByRole("button", { name: "Apply key" }).click();
    await expect(page.getByText("Licensed for this year")).toBeVisible();

    await page.getByRole("button", { name: /Stitch Period & Generate Statutory Audit Pack/i }).click();
    await expect(page.getByText("Management-Letter Report Preview")).toBeVisible();
    await expect(page.getByText("DRAFT — UNLICENSED COPY")).toHaveCount(0);

    const cleanReport = fs.readFileSync(reportPath, "utf-8");
    expect(cleanReport).not.toContain("DRAFT — UNLICENSED COPY");
  } finally {
    await server.close();
    fs.rmSync(wsDir, { recursive: true, force: true });
  }
});
