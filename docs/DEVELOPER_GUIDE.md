# Developer Guide & Operations Runbook — RWA Statutory Audit Desktop App

This guide covers the architecture, local development workflow, testing, cross-platform packaging (macOS `.dmg` and Windows `.exe`), extensibility, and operational troubleshooting for the **RWA Statutory Audit Desktop App**.

---

## 1. Architecture Overview

```text
┌────────────────────────────────────────────────────────────────────┐
│ Electron Desktop Shell (desktop/main.js + preload.js)              │
│  • Spawns bundled Python FastAPI sidecar on ephemeral 127.0.0.1    │
│  • Waits for READY:<port> + GET /health                            │
│  • Loads React UI same-origin via win.loadURL(http://127.0.0.1:P)  │
│  • Exposes minimal IPC: pickFolder, openPath, getApiBaseUrl        │
└───────────────────────────────┬────────────────────────────────────┘
                                │ HTTP (same-origin localhost)
┌───────────────────────────────▼────────────────────────────────────┐
│ Local Python FastAPI Sidecar (backend/rwa_audit/)                  │
│  • Serves built React static bundle (frontend/dist/)               │
│  • Pluggable Parsers: ICICI PDF (0-paise proof), Expense Tracker,  │
│    All Bills scanner (digital PDF text + CC detector)              │
│  • Deterministic Engine: transfers, Tier 1/2/3 + 1-to-N split +    │
│    TDS-net reconciler, Indian RWA controls, cross-month stitcher   │
│  • Exporters: 8-tab openpyxl Audit Pack + Management-Letter MD     │
│  • Persistence: Single local SQLite DB (WAL mode, integer paise)   │
└────────────────────────────────────────────────────────────────────┘
```

### Core Design Invariants
- **Exact Currency Math:** All monetary values are stored in SQLite as **integer paise** (`1 INR = 100 paise`) and converted via Python `Decimal` (`backend/rwa_audit/money.py`). Never use IEEE-754 floats for reconciliation math.
- **0-Paise Running-Balance Proof:** `IciciBankParser` verifies `prev_balance + credit - debit == running_balance` on every single row and rejects empty PDFs before any reconciliation runs.
- **Idempotent Re-Imports:** `bank_transactions` (`UNIQUE(account_id, content_key)`), `expense_entries` (`UNIQUE(content_key)`), and `vouchers` (`UNIQUE(society_id, file_hash)`) use SHA-256 content keys so inserting rows in Excel or adding Q4 bank statements preserves all `monthly_overrides`.
- **100% Local-First & Zero Cloud Cost:** No external OCR or LLM APIs are called. Original `.pdf`, `.xlsx`, `.csv`, and `.jpg` files are strictly read-only.
- **Thread Safety:** All FastAPI routes accessing the shared SQLite connection acquire `db_lock` (`threading.RLock`).

---

## 2. Repository Structure

| Path | Responsibility |
|---|---|
| `backend/rwa_audit/money.py` | Exact `to_paise`, `from_paise`, Indian `format_inr` helpers |
| `backend/rwa_audit/db.py` | SQLite WAL initialization, 10-table schema (Phase 1 + Phase 2 ready), `content_hash` |
| `backend/rwa_audit/parsers/` | Pluggable `BankParser`/`RegisterImporter` ABCs, `icici_bank.py`, `expense_tracker.py`, `bills_scanner.py` |
| `backend/rwa_audit/engine/` | `transfers.py`, `reconciler.py`, `controls.py`, `stitcher.py` |
| `backend/rwa_audit/exporters/` | `excel_pack.py` (8-tab `.xlsx`), `report_md.py` (Management Letter `.md`) |
| `backend/rwa_audit/api/` | `app.py` (REST API + static UI mount), `entry.py` (PyInstaller sidecar CLI) |
| `backend/tests/` | Pytest unit, integration, API, and regression test suites |
| `frontend/src/` | React 18 + TypeScript + Tailwind UI (`WorkspaceHome`, `MonthlyAudit`, `ExceptionTable`, `ReceiptViewer`, `ConsolidatedExport`) |
| `frontend/e2e/` | Playwright Chromium end-to-end tests against live FastAPI sidecar |
| `desktop/` | Electron `main.js`, `preload.js`, `package.json` (`electron-builder`), `scripts/build_sidecar.py` |
| `.github/workflows/build.yml` | Cross-platform CI matrix building macOS `.dmg` and Windows `.exe` |
| `scripts/run_sanvi_audit.py` | Headless CLI validation script for Sowparnika Sanvi FY 2026–27 data |

---

## 3. Local Development Setup

### Prerequisites
- **Python 3.11+** (tested on 3.12 & 3.15)
- **Node.js 24.15 or later in the 24.x line** and `npm`

### 1. Backend Setup
```bash
python3 -m venv backend/.venv
backend/.venv/bin/pip install -e "backend[dev]"
```

### 2. Frontend Setup
```bash
npm --prefix frontend install
npm --prefix frontend run build
```

### 3. Desktop Shell Setup
```bash
npm --prefix desktop install
```

### Running in Dev Mode
- **Run full Electron Desktop App (using `.venv` Python + built `frontend/dist`):**
  ```bash
  npm --prefix frontend run build
  npm --prefix desktop start
  ```
- **Run FastAPI + Vite separately (hot-reload UI dev):**
  ```bash
  # Terminal 1: FastAPI backend on port 8000
  PYTHONPATH=backend backend/.venv/bin/python -m rwa_audit.api.entry --port 8000

  # Terminal 2: Vite dev server
  npm --prefix frontend run dev
  ```

---

## 4. Testing Suite

Run all three test layers before opening a PR or releasing a build:

| Layer | Command | What It Verifies |
|---|---|---|
| **Backend Unit & Real-PDF Tests** | `backend/.venv/bin/pytest backend/tests -v` | Paise math, SQLite idempotency, ICICI 0-paise proof (9p Corpus + 243p Operating), shift-safe Excel import, dot-dated rows, bills scanner, TDS/CC/1-to-N split reconciler, Tab 2 exact sums, API routes |
| **Frontend Unit Tests** | `npm --prefix frontend test -- --run` | INR formatting, `desktopBridge` / same-origin API base URL resolution |
| **Playwright E2E (Chromium)** | `npm --prefix frontend run build && npm --prefix frontend run test:e2e` | Spins up real FastAPI serving `frontend/dist` and tests 1-click setup, rupee search, cross-month state isolation, zoom/rotate/link receipt vouching, Bridges tab, Export Pack + inline report preview, Recent Workspaces |

*(First time running Playwright on a new machine: `npx --prefix frontend playwright install chromium`.)*

Browser cases use separate synthetic app data and temporary workspaces, with an ephemeral loopback port per test. The Python executable defaults to the platform's backend virtual environment, or `python3` / `python` on PATH; set `RWA_QA_PYTHON` to select another executable. Failure traces and screenshots are retained under `frontend/test-results`. Select a case by ID, for example `npm --prefix frontend run test:e2e -- --grep QA-BROWSER-001`.

The repository's **Desktop QA** Copilot agent runs on request. For packaged-app verification, build the current desktop app and run `RWA_QA_REQUIRE_PACKAGED=1 npm --prefix frontend run test:desktop` on macOS/Linux, or set `$env:RWA_QA_REQUIRE_PACKAGED="1"` before the command in PowerShell. This mode fails rather than falling back to development Electron and records the launched executable identity. `RWA_QA_PACKAGED_APP` can specify the packaged executable path. Without strict mode, the existing development fallback remains available.

The **Desktop QA** GitHub Actions workflow runs only via manual dispatch. It tests synthetic browser cases and packaged macOS/Windows desktop builds, retaining synthetic failure screenshots for seven days. Traces are retained locally but are not uploaded by CI. The workflow builds the test sidecar without requiring OCR, so it is not an OCR accuracy or release-packaging gate. The April private-data replay is excluded; do not use it autonomously until verified-copy/path safeguards are implemented and the user opts in.

---

## 5. Building Installers (macOS `.dmg` & Windows `.exe`)

### Local macOS Build
```bash
# 1. Build React production bundle
npm --prefix frontend run build

# 2. Compile standalone Python sidecar (outputs desktop/resources/backend/rwa-audit-backend)
backend/.venv/bin/python desktop/scripts/build_sidecar.py

# Verify the frozen executable, bundled OCR presence and served UI using isolated temporary app data
backend/.venv/bin/python desktop/scripts/smoke_sidecar.py --binary desktop/resources/backend/rwa-audit-backend --static-dir frontend/dist

# 3. Package macOS .dmg (outputs desktop/dist/RWA Statutory Audit-1.0.0-arm64.dmg)
npm --prefix desktop run dist:mac
```

### Windows `.exe` Build
PyInstaller cannot cross-compile Windows executables from macOS. Push to `main` (or trigger **Actions → Build Cross-Platform Desktop Installers → Run workflow** in GitHub) to build both:
- `rwa-audit-installer-macos-x64` (`.dmg`, Intel; Apple Silicon requires Rosetta)
- `rwa-audit-installer-windows-x64` (one-click NSIS `.exe`)

CI defaults to `macos-15-intel` and `windows-2022`, rather than architecture-changing `-latest` labels. For a native Apple Silicon installer, manually dispatch the workflow with `macos_runner=macos-15`; its artifact is `rwa-audit-installer-macos-arm64`. The Python sidecar and Electron package are built for the same runner architecture.

Builds use committed npm lockfiles with `npm ci`; a stale lockfile fails instead of silently resolving new dependencies. Jobs have a 45-minute execution limit, and artifact upload fails if no installer exists. PR jobs test without packaging; push/manual jobs also launch the frozen sidecar and require its `READY` signal, healthy API, bundled OCR presence and served frontend. This check verifies OCR packaging, not OCR recognition accuracy or an installed Electron app.

If a macOS job is cancelled with no steps and "not acquired by Runner", this is a hosted-runner capacity failure, not a successful build or a code failure. Retry or manually select the other architecture; do not relabel an Intel installer as arm64. Execution timeouts do not bound GitHub's runner queue. Publish only installer assets from successful jobs, and disclose any missing platform.

---

## 6. Extending the App

### Adding a New Bank Statement Parser (e.g., HDFC, SBI, Axis)
1. Subclass `BankParser` in `backend/rwa_audit/parsers/<bank>.py` implementing `can_parse(pdf_path)` and `parse(pdf_path) -> BankStatementResult`.
2. Call `verify_running_balances(txns)` inside `parse()` so 0-paise running-balance proof is enforced.
3. Register the parser in `_detect_workspace_files()` and `import_workspace()` in `backend/rwa_audit/api/app.py`.
4. Add unit + balance-mismatch tests in `backend/tests/`.

### Adding a New Expense Register Format
1. Subclass `RegisterImporter` in `backend/rwa_audit/parsers/` implementing `can_import()` and `import_file()`.
2. Preserve stable `content_hash(...)` keys so re-imports never break existing overrides.

---

## 7. Operations & Troubleshooting Runbook

| Symptom | Cause | Resolution |
|---|---|---|
| macOS says *"RWA Statutory Audit cannot be opened because the developer cannot be verified"* | Unsigned local `.dmg` build | Right-click the `.app` → **Open** → click **Open** once (or add Apple Developer ID signing credentials in CI). |
| `/import` returns `HTTP 422 Running balance mismatch` | Bank statement PDF has a corrupted page, missing page, or unsupported bank layout | Inspect the S.no and page number in the error message; verify the original PDF from ICICI netbanking is complete. |
| Encrypted PDF warning after import | Corporate Credit Card PDF is password-protected | Enter the PDF password directly in the amber **Action Required** box on the Workspace screen and click **Unlock & Re-Scan PDFs**. |
| Need a clean database reset | Testing or starting a fresh FY from scratch | Delete `rwa_audit.db` in the OS app-data folder (`~/Library/Application Support/RWA Statutory Audit/` on macOS, `%APPDATA%\RWA Statutory Audit\` on Windows). Original bank PDFs and Excel files are never touched. |
| Excel lock file (`~$Expense_tracker.xlsx`) in folder | File is currently open in Microsoft Excel | The importer automatically skips `~$*` lock files; save and close Excel before re-importing to ensure latest edits are picked up. |
