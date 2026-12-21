# RWA Statutory Audit repository instructions

## Repository layout and runtime

- This is a local-first Indian RWA statutory-audit application composed of three parts:
  - `backend/rwa_audit/` is a FastAPI + SQLite application. API composition starts in `api/app.py`; `api/entry.py` is the PyInstaller/Electron sidecar entrypoint.
  - `frontend/src/` is a React 18 + TypeScript + Vite UI. API calls are centralized in `frontend/src/api/client.ts`, and screen state is composed in `frontend/src/App.tsx`.
  - `desktop/main.js` and `desktop/preload.js` run the Electron shell. Electron starts the Python sidecar on an ephemeral loopback port, waits for `READY:<port>` and `/health`, then loads the built UI through FastAPI.
- The backend serves `frontend/dist` as the root static app when a static directory is supplied. Electron packaging uses `desktop/resources/backend` and `frontend/dist` as extra resources.
- Workspace data is local: SQLite is normally created as `rwa_audit.db` under `~/.rwa_audit` or Electron's `userData` directory. Source PDFs, Excel files, and bill images are treated as input files and should not be moved or modified.
- The main data flow is workspace detection/import -> SQLite persistence -> reconciliation by month -> overrides and controls -> Excel/Markdown export, with optional Google Drive backup/restore.

## Setup and commands

Use Python 3.11+ (the CI build is Python 3.12) and Node.js 20+.

```bash
# Backend virtualenv and editable dev install
python3 -m venv backend/.venv
backend/.venv/bin/pip install -e "backend[dev]"

# Frontend dependencies
npm --prefix frontend install

# Desktop dependencies
npm --prefix desktop install
```

### Backend

```bash
# Run all backend tests
backend/.venv/bin/pytest backend/tests -v

# Run one backend test file
backend/.venv/bin/pytest backend/tests/test_db_and_money.py -v

# Run one backend test by node ID
backend/.venv/bin/pytest backend/tests/test_api.py::test_api_end_to_end_workspace_flow -v

# Run the FastAPI sidecar on a fixed development port
PYTHONPATH=backend backend/.venv/bin/python -m rwa_audit.api.entry --port 8000
```

### Frontend

```bash
# Unit tests
npm --prefix frontend test -- --run
npm --prefix frontend test -- --run tests/api_client.test.ts

# TypeScript + production build
npm --prefix frontend run build

# Vite hot-reload development server
npm --prefix frontend run dev
```

For browser E2E tests, build the frontend before running the suite:

```bash
npm --prefix frontend run build
npm --prefix frontend run test:e2e
npm --prefix frontend run test:e2e -- e2e/audit-journey.spec.ts
```

The Chromium Playwright configuration starts the real FastAPI sidecar on port `8765` and uses an isolated test data directory. A new machine may require `npx --prefix frontend playwright install chromium`.

Desktop E2E can be run with:

```bash
npm --prefix frontend run build
npm --prefix frontend run test:desktop
```

### Full local Electron run and packaging

```bash
npm --prefix frontend run build
npm --prefix desktop start

# macOS installer
backend/.venv/bin/python desktop/scripts/build_sidecar.py
npm --prefix desktop run dist:mac

# Windows packaging must run on Windows
npm --prefix desktop run dist:win
```

There is no separate Python/TypeScript lint script configured. Preserve the existing formatting and use the build and test commands above as validation.

## Architecture and extension points

- `backend/rwa_audit/money.py` is the authoritative exact-currency implementation. Monetary database fields are integer paise; use `to_paise()`, `from_paise()`, and `format_inr()` rather than float arithmetic.
- `backend/rwa_audit/db.py` owns SQLite schema initialization and migrations. Add persistent fields or tables there and preserve idempotent `UNIQUE` content-key constraints.
- Bank parsers implement the abstractions in `backend/rwa_audit/parsers/base.py`. `parsers/registry.py` is the PDF/spreadsheet detection and import registry. ICICI, HDFC, SBI, and generic CSV/XLSX formats are already supported.
- Reconciliation is split across `engine/transfers.py`, `engine/reconciler.py`, `engine/controls.py`, and `engine/stitcher.py`. Export behavior is implemented in `exporters/excel_pack.py` and `exporters/report_md.py`.
- Expense register importing and daily expense logging are in `parsers/expense_tracker.py` and `expenses/logger.py`. Bill/receipt indexing and OCR-related behavior are in `parsers/bills_scanner.py`.
- Google Drive authentication and synchronization are isolated under `sync/`; API routes in `api/app.py` expose them to the frontend.
- The Electron bridge is intentionally narrow: folder/file dialogs and opening paths use `window.desktopBridge`; API URL discovery also uses that bridge. Keep Node capabilities out of React code.

## Repository-specific conventions

- Never replace paise arithmetic with float/rupiah calculations. `to_paise()` converts inputs to integer paise and uses `Decimal` with half-up rounding.
- Bank running balances must satisfy `previous balance + credit - debit == running balance`. Importers should enforce this before reconciliation and preserve source page/S.NO evidence where available.
- Re-imports are expected to be idempotent. Use `content_hash(...)` and existing `UNIQUE` keys for bank transactions, expense entries, vouchers, and overrides; do not add duplicate rows merely because a file is scanned again.
- Shared SQLite connections are accessed through `db_lock` (`threading.RLock`) in API handlers. Add mutations under the same lock pattern and commit intentionally.
- API request/response shape changes must be reflected in `frontend/src/api/client.ts` and in the relevant Pydantic models/routes in `backend/rwa_audit/api/app.py`.
- Expense and bank source files are read-only inputs. Do not write to their original locations or silently relocate receipts; new logged receipts use the workspace bill structure and existing hash/collision handling.
- Use `month_key` (`YYYY-MM`) consistently for monthly audit state and preserve cross-month overrides during re-imports.
- When changing parser detection or import behavior, add a focused test in `backend/tests/` and include a mismatch/unsupported-format or idempotency case when it is relevant.
- Playwright coverage belongs in `frontend/e2e/`; Vitest coverage belongs in `frontend/tests/`. Keep browser tests pointed at the real FastAPI sidecar rather than mocking the audit engine where the journey depends on it.
- The `hyperframes_demo/` directory is a separate HyperFrames composition project with its own `AGENTS.md` and `CLAUDE.md`; follow those local instructions only when working inside that directory.
