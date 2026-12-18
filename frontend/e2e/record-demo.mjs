import { chromium } from "playwright";
import { spawn } from "child_process";
import fs from "fs";
import http from "http";
import os from "os";
import path from "path";
import { fileURLToPath } from "url";

const currentDir = path.dirname(fileURLToPath(import.meta.url));
const repoRoot = path.resolve(currentDir, "..", "..");
const pythonBin = path.join(repoRoot, "backend", ".venv", "bin", "python");
const staticDir = path.join(repoRoot, "frontend", "dist");
const outDemoDir = path.join(repoRoot, "docs", "demo");

function sleep(ms) {
  return new Promise((r) => setTimeout(r, ms));
}

function waitForHealth(port, timeoutMs = 15000) {
  const start = Date.now();
  return new Promise((resolve, reject) => {
    const check = () => {
      const req = http.get(
        { host: "127.0.0.1", port, path: "/health", timeout: 1000 },
        (res) => {
          res.resume();
          if (res.statusCode === 200) resolve();
          else retry();
        }
      );
      req.on("error", retry);
      req.on("timeout", () => {
        req.destroy();
        retry();
      });
    };
    const retry = () => {
      if (Date.now() - start > timeoutMs) reject(new Error("Backend health timeout"));
      else setTimeout(check, 250);
    };
    check();
  });
}

async function renderIciciPdf(browser, outPath, meta) {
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

  await p.setContent(
    `<!DOCTYPE html>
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
    </html>`,
    { waitUntil: "load" }
  );
  await p.pdf({ path: outPath, format: "A4", printBackground: true });
  await ctx.close();
}

async function renderReceiptPng(browser, outPath, invoice) {
  const ctx = await browser.newContext({ viewport: { width: 620, height: 760 } });
  const p = await ctx.newPage();
  await p.setContent(
    `<!DOCTYPE html>
    <html>
      <head>
        <style>
          body {
            font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", sans-serif;
            font-size: 15px;
            background: #f8fafc;
            padding: 24px;
            color: #0f172a;
          }
          .card {
            background: #ffffff;
            border: 2px solid #cbd5e1;
            border-radius: 10px;
            padding: 28px;
          }
          h1 { font-size: 22px; margin: 0 0 4px 0; color: #0f172a; }
          .sub { color: #475569; margin-bottom: 18px; }
          .row { display: flex; justify-content: space-between; padding: 8px 0; border-bottom: 1px dashed #cbd5e1; }
          .total {
            display: flex;
            justify-content: space-between;
            margin-top: 18px;
            padding: 14px;
            background: #ecfdf5;
            border: 1px solid #6ee7b7;
            border-radius: 8px;
            font-weight: 700;
            font-size: 18px;
            color: #065f46;
          }
          .stamp {
            margin-top: 24px;
            display: inline-block;
            border: 2px solid #1d4ed8;
            color: #1d4ed8;
            padding: 6px 14px;
            border-radius: 6px;
            font-weight: 700;
            transform: rotate(-4deg);
          }
        </style>
      </head>
      <body>
        <div class="card">
          <h1>${invoice.vendor}</h1>
          <div class="sub">TAX INVOICE / PAYMENT VOUCHER · Bengaluru</div>
          <div class="row"><span>Invoice No.</span><strong>${invoice.no}</strong></div>
          <div class="row"><span>Invoice Date</span><strong>${invoice.date}</strong></div>
          <div class="row"><span>Billed To</span><strong>Greenwoods Residency RWA</strong></div>
          <div class="row"><span>Particulars</span><strong>${invoice.item}</strong></div>
          <div class="row"><span>Payment Mode</span><strong>${invoice.mode}</strong></div>
          <div class="total"><span>Total Paid</span><span>${invoice.amount}</span></div>
          <div class="stamp">PAID &amp; VERIFIED</div>
        </div>
      </body>
    </html>`,
    { waitUntil: "load" }
  );
  await p.screenshot({ path: outPath });
  await ctx.close();
}

async function prepareDemoFixtures() {
  const prepBrowser = await chromium.launch({ headless: true });
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), "rwa-demo-ws-"));
  const stmtsDir = path.join(dir, "statements");
  const regDir = path.join(dir, "register");
  const billsApr = path.join(dir, "All Bills", "April");
  const billsMay = path.join(dir, "All Bills", "May");
  const billsJun = path.join(dir, "All Bills", "June");
  for (const d of [stmtsDir, regDir, billsApr, billsMay, billsJun, outDemoDir]) {
    fs.mkdirSync(d, { recursive: true });
  }

  await renderIciciPdf(prepBrowser, path.join(stmtsDir, "ICICI_Operating_Apr_Jun_2026.pdf"), {
    accountName: "GREENWOODS RESIDENCY OWNERS ASSOCIATION",
    accountNo: "004701099001",
    period: "01-Apr-2026 - 30-Jun-2026",
    rows: [
      { sno: 1, txnId: "S1001", date: "01-Apr-2026", cheque: "-", remarks: "BY UPI MAINTENANCE COLLECTIONS APR", debit: "0.00", credit: "250,000.00", balance: "750,000.00" },
      { sno: 2, txnId: "S1002", date: "05-Apr-2026", cheque: "-", remarks: "NEFT-BESCOM COMMON POWER BILL", debit: "94,559.00", credit: "0.00", balance: "655,441.00" },
      { sno: 3, txnId: "S1003", date: "18-Apr-2026", cheque: "-", remarks: "NEFT-SK SECURITY SERVICES APR NET TDS", debit: "49,000.00", credit: "0.00", balance: "606,441.00" },
      { sno: 4, txnId: "S1004", date: "06-May-2026", cheque: "-", remarks: "NEFT-SURYA POWER DG DIESEL", debit: "36,396.00", credit: "0.00", balance: "570,045.00" },
      { sno: 5, txnId: "S1005", date: "14-May-2026", cheque: "-", remarks: "UPI/998877/EMERGENCY MOTOR REWINDING", debit: "12,500.00", credit: "0.00", balance: "557,545.00" },
      { sno: 6, txnId: "S1006", date: "20-May-2026", cheque: "-", remarks: "ATW-SELF PETTY CASH WITHDRAWAL", debit: "10,000.00", credit: "0.00", balance: "547,545.00" },
      { sno: 7, txnId: "S1007", date: "10-Jun-2026", cheque: "-", remarks: "UPI/112233/AQUA WATER TANKERS", debit: "4,250.50", credit: "0.00", balance: "543,294.50" },
    ],
  });

  await renderIciciPdf(prepBrowser, path.join(stmtsDir, "ICICI_Corpus_Apr_Jun_2026.pdf"), {
    accountName: "GREENWOODS RESIDENCY OWNERS ASSOCIATION-CORPUS",
    accountNo: "004701099002",
    period: "01-Apr-2026 - 30-Jun-2026",
    rows: [
      { sno: 1, txnId: "C2001", date: "02-Apr-2026", cheque: "-", remarks: "NEFT-CORPUS CONTRIBUTION FLAT A402", debit: "0.00", credit: "100,000.00", balance: "2,100,000.00" },
      { sno: 2, txnId: "C2002", date: "22-Apr-2026", cheque: "-", remarks: "UPI/445566/GARBAGE BAGS HOUSEKEEPING", debit: "8,500.00", credit: "0.00", balance: "2,091,500.00" },
    ],
  });

  await renderReceiptPng(prepBrowser, path.join(billsApr, "bescom_april_bill.png"), {
    vendor: "BESCOM ELECTRICITY SUPPLY",
    no: "INV-APR-01",
    date: "05 Apr 2026",
    item: "Common Area Lifts, STP & Streetlights",
    mode: "NEFT (S1002)",
    amount: "₹94,559.00",
  });

  await renderReceiptPng(prepBrowser, path.join(billsMay, "surya_diesel_may.png"), {
    vendor: "SURYA POWER FUELS",
    no: "INV-MAY-01",
    date: "06 May 2026",
    item: "DG Set High-Speed Diesel (400 Litres)",
    mode: "NEFT (S1004)",
    amount: "₹36,396.00",
  });

  const externalJuneReceipt = path.join(dir, "aqua_water_tanker_june.png");
  await renderReceiptPng(prepBrowser, externalJuneReceipt, {
    vendor: "AQUA WATER TANKERS",
    no: "INV-JUN-88",
    date: "10 Jun 2026",
    item: "Emergency Borewell Backup Tanker Supply",
    mode: "UPI (S1007)",
    amount: "₹4,250.50",
  });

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

  await prepBrowser.close();
  return { wsDir: dir, externalJuneReceipt };
}

async function showCaption(page, stepText) {
  await page.evaluate((txt) => {
    let el = document.getElementById("demo-caption-banner");
    if (!el) {
      el = document.createElement("div");
      el.id = "demo-caption-banner";
      Object.assign(el.style, {
        position: "fixed",
        bottom: "20px",
        left: "50%",
        transform: "translateX(-50%)",
        background: "rgba(15, 23, 42, 0.94)",
        color: "#f8fafc",
        padding: "10px 20px",
        borderRadius: "9999px",
        fontSize: "15px",
        fontWeight: "600",
        boxShadow: "0 10px 25px rgba(0,0,0,0.25)",
        border: "1px solid rgba(148, 163, 184, 0.35)",
        zIndex: "999999",
        pointerEvents: "none",
        transition: "opacity 0.2s ease",
      });
      document.body.appendChild(el);
    }
    el.textContent = txt;
  }, stepText);
}

async function main() {
  console.log("1/4 Preparing realistic mock RWA PDFs & vendor receipt images...");
  const { wsDir, externalJuneReceipt } = await prepareDemoFixtures();
  const dataDir = fs.mkdtempSync(path.join(os.tmpdir(), "rwa-demo-appdata-"));
  const rawVideoDir = fs.mkdtempSync(path.join(os.tmpdir(), "rwa-demo-video-"));
  const port = 18790;

  console.log("2/4 Starting local RWA Audit FastAPI engine...");
  const server = spawn(
    pythonBin,
    ["-m", "rwa_audit.api.entry", "--port", String(port), "--data-dir", dataDir, "--static-dir", staticDir],
    {
      env: { ...process.env, PYTHONPATH: path.join(repoRoot, "backend") },
      stdio: "ignore",
    }
  );

  let recordedWebm = "";
  try {
    await waitForHealth(port);
    console.log("3/4 Launching visible Chromium window & recording 1440x900 product demo...");

    const browser = await chromium.launch({
      headless: false,
      slowMo: 240,
    });
    const context = await browser.newContext({
      viewport: { width: 1440, height: 900 },
      recordVideo: {
        dir: rawVideoDir,
        size: { width: 1440, height: 900 },
      },
    });
    const page = await context.newPage();

    // SCENE 1: Workspace Setup & 0-Paise Bank Statement Proof
    await page.goto(`http://127.0.0.1:${port}/`);
    await showCaption(page, "Step 1 · Local-First RWA Audit Setup — Zero Cloud Cost, Zero AI Tokens");
    await sleep(1600);

    await page.getByLabel("Society / RWA Name").fill("Greenwoods Residency Owners Association");
    await page.getByLabel("Financial Year").selectOption("FY 2026-27");
    await page.getByRole("button", { name: /^Optional Audit Settings/i }).click();
    await page.getByLabel("Opening Cash (₹)").fill("5000");
    await page.getByLabel("Approval Limit (₹)").fill("25000");
    await page.getByLabel("Local Workspace Folder Path").fill(wsDir);
    await sleep(900);

    await showCaption(page, "Verifying ICICI Corpus & Operating Bank PDFs to ₹0.00 Running-Balance Proof...");
    await page.getByRole("button", { name: /Import, Verify & Reconcile All Months/i }).click();
    await page.getByText(/Balances Verified & 3 Month\(s\) Reconciled/i).waitFor();
    await sleep(2400);

    await page.getByRole("button", { name: /Open Monthly Audit Workbench/i }).click();

    // SCENE 2: April 2026 — Exact Match, 2% TDS Net Match & Statutory Controls
    await showCaption(page, "Step 2 · Apr 2026 — Automatic Exact Match & 2% Net-of-TDS Reconciliation");
    await page.getByRole("tab", { name: /Matched & Vouching/i }).click();
    await sleep(2400);

    await showCaption(page, "Built-In Indian RWA Controls — Corpus Fund Misuse & ≥ ₹25,000 Approval Checks");
    await page.getByRole("tab", { name: /Audit Controls/i }).click();
    await sleep(2500);

    // SCENE 3: May 2026 — Side-by-Side Receipt Vouching & Petty Cash Bridge
    await page.getByRole("button", { name: /May 2026/i }).click();
    await showCaption(page, "May 2026 — Side-by-Side Receipt Vouching Workbench (Offline Image & PDF Viewer)");
    await page.getByRole("tab", { name: /Matched & Vouching/i }).click();
    await sleep(1200);
    await page.getByRole("button", { name: "Attach Bill" }).first().click();
    await sleep(900);
    await page.getByRole("button", { name: "Zoom in receipt" }).click();
    await sleep(700);
    await page.getByRole("button", { name: /Link to Surya Power/i }).click();
    await sleep(1800);

    await showCaption(page, "Petty Cash Imprest Roll-Forward & Credit Card Cut-Off Bridges");
    await page.getByRole("tab", { name: /Credit Card, Cash & TDS/i }).click();
    await sleep(2200);

    // SCENE 4: June 2026 — Spot Unrecorded Bank Outflow -> Log in Daily Expense Logger -> Auto-Reconcile!
    await page.getByRole("button", { name: /Jun 2026/i }).click();
    await page.getByRole("tab", { name: /Unrecorded Bank Debits/i }).click();
    await showCaption(page, "Jun 2026 — Audit Spots ₹4,250.50 Bank Outflow Missing from Expense Sheet!");
    await sleep(2400);

    await page.getByRole("button", { name: /2\. Log Expense/i }).click();
    await showCaption(page, "Step 3 · Daily Expense Logger — Manager Logs Missing Expense & Attaches Receipt");
    await sleep(1000);
    await page.getByLabel("Expense Date *").fill("2026-06-10");
    await page.getByLabel("Amount (₹) *").fill("4250.50");
    await page.getByLabel("Category *").selectOption("Utilities");
    await page.getByLabel("Payment Method").selectOption("UPI");
    await page.getByLabel("Vendor / Payee").fill("Aqua Water Tankers");
    await page.getByLabel("Invoice / Receipt No.").fill("INV-JUN-88");
    await page.getByLabel("Approved By").fill("Treasurer");
    await page.getByLabel("Description / Remarks").fill("Emergency borewell backup tanker");
    await page.getByLabel(/Attach Receipt Photo or PDF/i).setInputFiles(externalJuneReceipt);
    await sleep(900);

    await page.getByRole("button", { name: "Save Expense" }).click();
    await page.getByText("VCH-2026-06-001", { exact: true }).waitFor();
    await sleep(1600);

    await showCaption(page, "1-Click Export to Clean Excel Register (.xlsx) Matching Existing Sheet Schema");
    await page.getByRole("button", { name: /Export Updated Excel Register/i }).click();
    await page.getByRole("link", { name: /Download \.xlsx/i }).waitFor();
    await sleep(1800);

    // Return to Monthly Audit -> June -> Re-Run Reconciliation
    await page.getByRole("button", { name: /3\. Monthly Audit/i }).click();
    await page.getByRole("button", { name: /Jun 2026/i }).click();
    await showCaption(page, "Re-Run June Audit — Unrecorded Gap Drops to ₹0.00 & Receipt Auto-Linked!");
    await page.getByRole("button", { name: "Re-Run Month Reconciliation", exact: true }).click();
    await sleep(1200);
    await page.getByRole("tab", { name: /Matched & Vouching \(1\)/i }).click();
    await sleep(2600);

    // SCENE 5: Consolidated Stitch & 8-Tab Statutory Audit Pack Export
    await page.getByRole("button", { name: /4\. Export Pack/i }).click();
    await showCaption(page, "Step 4 · Consolidated Multi-Month Stitch & CA-Ready 8-Tab Statutory Audit Pack");
    await sleep(1000);
    await page.getByRole("button", { name: /Stitch Period & Generate Statutory Audit Pack/i }).click();
    await page.getByText("Management-Letter Report Preview").waitFor();
    await sleep(2600);

    // SCENE 6: Society Google Drive Backup
    await page.getByRole("button", { name: /5\. Drive Backup/i }).click();
    await showCaption(page, "Step 5 · 1-Click Backup & Restore to the Society's Own Free Google Drive");
    await sleep(1200);
    await page
      .getByLabel("Society Google Drive Backup Folder URL")
      .fill("https://drive.google.com/drive/folders/1GreenwoodsSocietyAuditVault2026?usp=sharing");
    await page.getByRole("button", { name: "Save Folder Link" }).click();
    await page.getByText("Folder ID Saved").waitFor();
    await sleep(1000);

    await page.getByLabel("OAuth Client ID", { exact: true }).fill("123456789012-greenwoodsrwa.apps.googleusercontent.com");
    await page.getByLabel("OAuth Client Secret").fill("GOCSPX-demo-society-secret");
    await page.getByRole("button", { name: "Save OAuth Credentials" }).click();
    await sleep(2800);

    const video = page.video();
    await context.close();
    await browser.close();
    if (video) {
      recordedWebm = await video.path();
    }
  } finally {
    server.kill("SIGTERM");
  }

  if (!recordedWebm || !fs.existsSync(recordedWebm)) {
    throw new Error("Video file was not produced by Playwright");
  }

  const destWebm = path.join(outDemoDir, "RWA_Statutory_Audit_Product_Demo.webm");
  fs.copyFileSync(recordedWebm, destWebm);
  console.log("4/4 Saved WebM recording:", destWebm);
}

main().catch((err) => {
  console.error(err);
  process.exit(1);
});
