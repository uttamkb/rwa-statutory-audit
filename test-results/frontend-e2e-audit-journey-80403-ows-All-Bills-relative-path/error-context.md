# Instructions

- Following Playwright test failed.
- Explain why, be concise, respect Playwright best practices.
- Provide a snippet of code with the fix, if possible.

# Test info

- Name: frontend/e2e/audit-journey.spec.ts >> locked PDF inside All Bills/ does not skip auto-reconcile, keeps green verified banner, and shows All Bills relative path
- Location: frontend/e2e/audit-journey.spec.ts:128:1

# Error details

```
Error: page.goto: Protocol error (Page.navigate): Cannot navigate to invalid URL
Call log:
  - navigating to "/", waiting until "load"

```

# Test source

```ts
  62  |   await searchBox.fill("94559");
  63  |   await expect(page.getByRole("table").getByText("BESCOM").first()).toBeVisible();
  64  | 
  65  |   // Select BESCOM in April, then switch to May — verify selectedExp resets (Fixes F1!)
  66  |   await page.getByRole("button", { name: "Attach Bill" }).first().click();
  67  |   await expect(page.getByRole("button", { name: /Link to BESCOM/i })).toBeVisible();
  68  | 
  69  |   await page.getByRole("button", { name: /May 2026/i }).click();
  70  |   await expect(page.getByRole("heading", { name: "May 2026", exact: true })).toBeVisible();
  71  |   await expect(page.getByRole("button", { name: /Link to BESCOM/i })).toHaveCount(0);
  72  | 
  73  |   // Vouch Surya Power receipt in May (zoom, rotate, link)
  74  |   await page.getByRole("button", { name: "Attach Bill" }).first().click();
  75  |   await page.getByRole("button", { name: "Zoom in receipt" }).click();
  76  |   await page.getByRole("button", { name: "Rotate receipt 90 degrees" }).click();
  77  |   await page.getByRole("button", { name: /Link to Surya Power/i }).click();
  78  |   await expect(page.getByText(/Linked receipt to Surya Power/i)).toBeVisible();
  79  | 
  80  |   // Check Credit Card, Cash & TDS tab (Fixes F16!)
  81  |   await page.getByRole("tab", { name: /Credit Card, Cash & TDS/i }).click();
  82  |   await expect(page.getByText("Petty Cash Imprest")).toBeVisible();
  83  |   await expect(page.getByText("Credit Card Cut-Off Bridge")).toBeVisible();
  84  | 
  85  |   // 3. Daily Expense Logger — log a new expense with receipt attachment & export Excel register
  86  |   await page.getByRole("button", { name: /2\. Log Expense/i }).click();
  87  |   await expect(page.getByRole("heading", { name: "Daily Expense Logger" })).toBeVisible();
  88  |   await page.getByLabel("Expense Date *").fill("2026-06-10");
  89  |   await page.getByLabel("Amount (₹) *").fill("4250.50");
  90  |   await page.getByLabel("Vendor / Payee").fill("Aqua Water Tankers");
  91  |   await page.getByLabel("Approved By").fill("Treasurer");
  92  |   await page.getByLabel("Description / Remarks").fill("Emergency water tanker load");
  93  |   await page
  94  |     .getByLabel(/Attach Receipt Photo or PDF/i)
  95  |     .setInputFiles(path.join(wsDir, "All Bills", "April", "bescom_april.jpg"));
  96  |   await page.getByRole("button", { name: "Save Expense" }).click();
  97  |   await expect(page.getByText(/Expense saved \(₹4,250\.50\)/i)).toBeVisible();
  98  |   await expect(page.getByRole("table").getByText("Aqua Water Tankers")).toBeVisible();
  99  |   await page.getByRole("button", { name: /Export Updated Excel Register/i }).click();
  100 |   await expect(page.getByText(/Updated Excel Register exported/i)).toBeVisible();
  101 |   await expect(page.getByRole("link", { name: /Download \.xlsx/i })).toBeVisible();
  102 | 
  103 |   // 4. Consolidated Export — Pre-export checkboxes, inline Management Report preview & download links
  104 |   await page.getByRole("button", { name: /4\. Export Pack/i }).click();
  105 |   await expect(page.getByRole("heading", { name: /Consolidated Stitch/i })).toBeVisible();
  106 |   await page.getByRole("button", { name: /Stitch Period & Generate Statutory Audit Pack/i }).click();
  107 |   await expect(page.getByText("Management-Letter Report Preview")).toBeVisible();
  108 |   await expect(page.getByRole("link", { name: /Download Excel Pack/i })).toBeVisible();
  109 |   await expect(page.getByRole("link", { name: /Download Management Report/i })).toBeVisible();
  110 | 
  111 |   // 5. Society Google Drive Backup — validate & save Drive folder URL
  112 |   await page.getByRole("button", { name: /5\. Drive Backup/i }).click();
  113 |   await expect(page.getByRole("heading", { name: "Society Google Drive Backup", exact: true })).toBeVisible();
  114 |   await page
  115 |     .getByLabel("Society Google Drive Backup Folder URL")
  116 |     .fill("https://drive.google.com/drive/u/0/folders/1q9SkI3x1D-Qmj_wzASiWdk6Ywl8UhbTl?usp=sharing");
  117 |   await page.getByRole("button", { name: "Save Folder Link" }).click();
  118 |   await expect(page.getByText(/Backup folder saved \(Folder ID: 1q9SkI3x1D-Qmj_wzASiWdk6Ywl8UhbTl\)/i)).toBeVisible();
  119 | 
  120 |   // 6. Reload persistence & Recent Workspaces (Fixes F14!)
  121 |   await page.getByRole("button", { name: /1\. Workspace/i }).click();
  122 |   await expect(page.getByText("Resume Recent Society Audit")).toBeVisible();
  123 |   await expect(
  124 |     page.getByRole("region", { name: "Recent workspaces" }).getByText("E2E Test Owners Association")
  125 |   ).toBeVisible();
  126 | });
  127 | 
  128 | test("locked PDF inside All Bills/ does not skip auto-reconcile, keeps green verified banner, and shows All Bills relative path", async ({
  129 |   page,
  130 | }) => {
  131 |   const wsDir = createTempWorkspace();
  132 |   // Drop an encrypted Corporate Credit Card PDF inside All Bills/April/
  133 |   const encryptedPdf = Buffer.concat([
  134 |     Buffer.from(
  135 |       "%PDF-1.4\n" +
  136 |         "1 0 obj\n<< /Type /Catalog /Pages 2 0 R >>\nendobj\n" +
  137 |         "2 0 obj\n<< /Type /Pages /Kids [] /Count 0 >>\nendobj\n" +
  138 |         "3 0 obj\n<< /Filter /Standard /V 1 /R 2 /Length 40 /P -4 /O <" +
  139 |         "11".repeat(32) +
  140 |         "> /U <" +
  141 |         "22".repeat(32) +
  142 |         "> >>\nendobj\n" +
  143 |         "xref\n0 4\n" +
  144 |         "0000000000 65535 f \n" +
  145 |         "0000000009 00000 n \n" +
  146 |         "0000000058 00000 n \n" +
  147 |         "0000000115 00000 n \n" +
  148 |         "trailer\n<< /Size 4 /Root 1 0 R /Encrypt 3 0 R /ID [<" +
  149 |         "aa".repeat(16) +
  150 |         "> <" +
  151 |         "aa".repeat(16) +
  152 |         ">] >>\n" +
  153 |         "startxref\n255\n%%EOF\n",
  154 |       "ascii"
  155 |     ),
  156 |   ]);
  157 |   fs.writeFileSync(
  158 |     path.join(wsDir, "All Bills", "April", "4102XXXXXXXX6000_Corporate_CC.pdf"),
  159 |     encryptedPdf
  160 |   );
  161 | 
> 162 |   await page.goto("/");
      |              ^ Error: page.goto: Protocol error (Page.navigate): Cannot navigate to invalid URL
  163 |   await page.getByLabel("Society / RWA Name").fill("Locked CC Bill Test RWA");
  164 |   await page.getByLabel("Financial Year").selectOption("FY 2026-27");
  165 |   await page.getByLabel("Local Workspace Folder Path").fill(wsDir);
  166 | 
  167 |   await page.getByRole("button", { name: /Import, Verify & Reconcile All Months/i }).click();
  168 | 
  169 |   // 1. Auto-reconcile MUST still run and show the green verified banner (not "Action Required Before Proceeding")
  170 |   await expect(page.getByText(/Balances Verified & 2 Month\(s\) Reconciled/i)).toBeVisible();
  171 |   await expect(page.getByText(/Action Required Before Proceeding/i)).toHaveCount(0);
  172 | 
  173 |   // 2. Primary green "Open Monthly Audit Workbench →" button is shown (not "Skip Warnings & Open Workbench Anyway")
  174 |   await expect(page.getByRole("button", { name: /Open Monthly Audit Workbench/i })).toBeVisible();
  175 | 
  176 |   // 3. Optional unlock section clearly displays the All Bills/<Month>/ relative path (so users don't confuse it with statements/)
  177 |   await expect(page.getByText(/Optional:.*All Bills/i)).toBeVisible();
  178 |   await expect(
  179 |     page.getByText(/All Bills[\\/]April[\\/]4102XXXXXXXX6000_Corporate_CC\.pdf/)
  180 |   ).toBeVisible();
  181 | 
  182 |   // 4. Clicking Unlock & Re-Scan PDFs with no password entered prompts user to enter a password first instead of re-running blindly
  183 |   const unlockBtn = page.getByRole("button", { name: /Unlock & Re-Scan PDFs/i });
  184 |   await expect(unlockBtn).toBeDisabled();
  185 | });
  186 | 
  187 | 
```