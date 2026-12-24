# RWA Statutory Audit Constitution

**Version:** 1.0.0 | **Ratified:** 2026-12-24 | **Repository:** `rwa-statutory-audit`

This constitution locks in the technical stack, engineering conventions, backward-compatibility guarantees, security boundaries, and verification commands for the local-first Indian RWA Statutory Expense Audit desktop application. Every feature, refactor, bug fix, and pull request MUST comply with these principles.

---

## 1. Core Principles

### I. Local-First, Read-Only Safety (NON-NEGOTIABLE)
- All reconciliation, OCR, reporting, licensing verification, and storage MUST execute 100% locally and offline. No network call is required for core audit workflows.
- Source workspace folders (`statements/`, `register/`, `All Bills/`) MUST remain strictly read-only during import, scanning, reconciliation, and export.
- All mutable state lives in SQLite at Electron's `app.getPath("userData")/rwa_audit.db` (or `--data-dir` / `~/.rwa_audit/rwa_audit.db` outside Electron).
- Generated exports are written only under `<workspace>/audit_output/consolidated/` (and atomic temp-file + `os.replace` writes MUST be used for queued Excel sync in `rwa_audit/expenses/tracker_sync.py`).
- Cloud sync (`rwa_audit/sync/`) is strictly opt-in user-initiated Google Drive backup/restore.

### II. Exact Integer-Paise Financial Arithmetic (NON-NEGOTIABLE)
- All monetary values stored in SQLite, passed through backend engines, returned by APIs, or formatted in the UI MUST use exact integer paise (`*_paise`, `1 INR = 100 paise`).
- Use `rwa_audit.money` (`to_paise`, `from_paise`, `format_inr`) on the backend and `formatInrFromPaise` in `frontend/src/api/client.ts`. Never use floating-point arithmetic for ledger totals, balances, variances, TDS, or reconciling differences.
- All bank statement parsers MUST prove a **0-paise running-balance variance** via `rwa_audit.parsers.balance_check` (`BalanceMismatchError`), failing loudly instead of silently dropping or rounding rows.
- Financial statement outputs (`rwa_audit/exporters/statements.py`) MUST expose `reconciling_difference_paise` explicitly rather than masking gaps.

### III. Idempotency & Auditability
- Every imported bank transaction, expense entry, credit-card item, and voucher MUST be deduplicated by deterministic SHA-256 `content_hash()` (or file SHA-256 `file_hash` for vouchers).
- Re-running `reconcile_month` or `scan_bills_folder` MUST preserve human decisions stored in `monthly_overrides` and `income_overrides`. Manual overrides always win over automatic matching.
- Offline OCR results MUST be cached per `file_hash` so unchanged receipts are not re-OCR'd on subsequent scans.

### IV. Offline Licensing & Branding Integrity
- Licence verification (`rwa_audit/licensing.py`) uses Ed25519 signatures over canonical `{fy, society, v}` JSON with only the **public key** embedded in the repository. Private signing keys MUST NEVER be committed.
- Unlicensed auditor/AGM exports MUST carry the `DRAFT_BANNER` watermark; licensed exports bind strictly to society name and canonical Indian FY (`FY YYYY-YY`).

### V. Desktop Security Boundaries
- Electron `BrowserWindow` MUST keep `contextIsolation: true` and `nodeIntegration: false`, expose only minimal IPC methods via `desktop/preload.js` (`desktopBridge`: `get-api-base-url`, `pick-folder`, `pick-files`, `open-path`), deny popups (`setWindowOpenHandler`), and restrict navigation (`will-navigate`) to `apiBaseUrl`.
- The FastAPI sidecar binds only to `127.0.0.1` on an ephemeral port (`--port 0`), serves the built React SPA same-origin (avoiding `file://` CORS issues), and restricts CORS to `^http://(localhost|127\.0\.0\.1)(:\d+)?$` with `allow_credentials=False`.

---

## 2. Locked Technology Stack

| Layer | Technology & Version Constraints | Source of Truth |
|---|---|---|
| **Desktop Shell** | Electron `^33.2.0`, `electron-builder` `^25.1.8` (macOS `dmg`, Windows `nsis` x64 one-click per-user) | [desktop/package.json](file:///Users/uttamkumar_barik/Documents/Sanvi/desktop/package.json) |
| **Backend Runtime** | Python `>=3.11,<3.14` (CI & OCR builds pinned to **Python `3.12`**; `onnxruntime` lacks wheels beyond `3.13`) | [backend/pyproject.toml](file:///Users/uttamkumar_barik/Documents/Sanvi/backend/pyproject.toml), [.github/workflows/build.yml](file:///Users/uttamkumar_barik/Documents/Sanvi/.github/workflows/build.yml) |
| **Backend Framework** | FastAPI `>=0.115.0`, Uvicorn `>=0.32.0`, `python-multipart>=0.0.12` | [backend/pyproject.toml](file:///Users/uttamkumar_barik/Documents/Sanvi/backend/pyproject.toml) |
| **Database** | SQLite 3 (`WAL` journal mode, `foreign_keys = ON`, `timeout=30.0`) | [backend/rwa_audit/db.py](file:///Users/uttamkumar_barik/Documents/Sanvi/backend/rwa_audit/db.py) |
| **Document / Data** | `pdfplumber>=0.11.4`, `openpyxl>=3.1.5`, `cryptography>=42` | [backend/pyproject.toml](file:///Users/uttamkumar_barik/Documents/Sanvi/backend/pyproject.toml) |
| **Offline OCR (optional extra `ocr`)** | `rapidocr>=3.0`, `onnxruntime>=1.18` (models pre-fetched & bundled via PyInstaller `--collect-all`) | [backend/pyproject.toml](file:///Users/uttamkumar_barik/Documents/Sanvi/backend/pyproject.toml), [desktop/scripts/build_sidecar.py](file:///Users/uttamkumar_barik/Documents/Sanvi/desktop/scripts/build_sidecar.py) |
| **Google Drive Sync** | `google-api-python-client>=2.140.0`, `google-auth-oauthlib>=1.2.0`, `google-auth-httplib2>=0.2.0` | [backend/pyproject.toml](file:///Users/uttamkumar_barik/Documents/Sanvi/backend/pyproject.toml) |
| **Packaging** | PyInstaller `>=6.10.0` (`--onefile --name rwa-audit-backend`) bundled into `resources/backend/` | [desktop/scripts/build_sidecar.py](file:///Users/uttamkumar_barik/Documents/Sanvi/desktop/scripts/build_sidecar.py) |
| **Frontend Runtime** | React `^18.3.1`, React DOM `^18.3.1`, `lucide-react` `^0.460.0` | [frontend/package.json](file:///Users/uttamkumar_barik/Documents/Sanvi/frontend/package.json) |
| **Frontend Build / Style** | TypeScript `^5.6.3` (`strict: true`, `noEmit: true`), Vite `^5.4.11` (`base: "./"`), Tailwind CSS `^3.4.15` | [frontend/tsconfig.json](file:///Users/uttamkumar_barik/Documents/Sanvi/frontend/tsconfig.json), [frontend/vite.config.ts](file:///Users/uttamkumar_barik/Documents/Sanvi/frontend/vite.config.ts) |
| **Testing** | `pytest>=8.3.0`, `pytest-cov>=5.0`, `httpx>=0.27.0`; Vitest `^2.1.6`; Playwright `^1.66.0` | [backend/pyproject.toml](file:///Users/uttamkumar_barik/Documents/Sanvi/backend/pyproject.toml), [frontend/package.json](file:///Users/uttamkumar_barik/Documents/Sanvi/frontend/package.json) |
| **CI Platform** | GitHub Actions (`macos-latest`, `windows-latest`), Python `3.12`, Node `20` | [.github/workflows/build.yml](file:///Users/uttamkumar_barik/Documents/Sanvi/.github/workflows/build.yml) |

- Do NOT introduce new runtime frameworks, ORMs, state-management libraries, or external cloud services without amending this constitution.
- Always keep `rapidocr` / `onnxruntime` as an optional import that gracefully degrades to `VISUAL_ONLY` when absent.

---

## 3. Coding Conventions

### Backend (`backend/rwa_audit/`)
- Start every module with `from __future__ import annotations`.
- Package boundaries:
  - `api/` — FastAPI routes, Pydantic request models, HTTP error mapping (`create_app()`).
  - `engine/` — Deterministic reconciliation, controls, transfers, income classification, cross-month stitching.
  - `parsers/` — Bank PDF/CSV/XLSX parsers, expense tracker importer, bills scanner, offline OCR.
  - `exporters/` — Excel audit pack, Markdown report, financial statements, AGM budget analysis.
  - `expenses/` — Daily expense logger and atomic tracker sync queue.
  - `sync/` — OAuth2 credentials and Google Drive backup/restore.
  - Top-level shared primitives: `db.py`, `money.py`, `fiscal_year.py`, `licensing.py`, `branding.py`.
- Use explicit parameterized SQL queries (`?` placeholders) via `sqlite3.Row` factory; never interpolate user input into SQL strings.
- Guard all access to the shared SQLite connection inside `with db_lock:` (`threading.RLock`).
- Keep `backend/rwa_audit/money.py` integer-paise math and `rwa_audit/fiscal_year.py` Indian FY (Apr–Mar) boundaries as the single source of truth.
- New society-facing logic SHOULD avoid hardcoding society names or account numbers (legacy hints in `engine/transfers.py` are technical debt to be parameterized, not copied).

### Frontend (`frontend/src/`)
- TypeScript `strict: true`, ES2020 target, React JSX transform (`react-jsx`). Zero type errors allowed (`tsc` runs as part of `npm --prefix frontend run build`).
- Functional React components with Tailwind utility classes and `lucide-react` icons; keep semantic HTML, `aria-*` labels, and `focus-visible` rings for interactive controls.
- Route all backend HTTP calls through `AuditApiClient` in `frontend/src/api/client.ts`.
- Keep pure matching/formatting helpers under `frontend/src/lib/` so they are directly unit-testable in Vitest.
- When editing UI screens, preserve the 5-step navigation (`1. Workspace`, `2. Log Expense`, `3. Monthly Audit`, `4. Export Pack`, `5. Drive Backup`).

### Git & Auto-Generated Artifacts
- `docs/KNOWLEDGE_BASE.md` is auto-generated by `scripts/generate_kb.py` (via `.githooks/` / `post-commit`); never hand-edit it.
- Never commit virtual environments (`.venv*/`), local databases, or society folders (`Sanvi_FY26_27/`).
- Do NOT trigger full desktop installer builds (PyInstaller / `.dmg` / `.exe`) during routine dev iterations — run `scripts/release-build.sh` only when explicitly releasing from `main`.

---

## 4. Backward-Compatibility Rules

1. **SQLite Schema Evolution (`rwa_audit/db.py`):**
   - Schema changes MUST be additive and idempotent (`CREATE TABLE IF NOT EXISTS`, `CREATE INDEX IF NOT EXISTS`, safe migrations for existing `userData/rwa_audit.db` files).
   - Never drop/rename existing tables or columns without a migration path that preserves existing society data, overrides (`monthly_overrides`, `income_overrides`), `licences`, and `vouchers`.
2. **Content-Hash Stability:**
   - Do NOT alter `content_hash()` normalization rules or the input components of existing `content_key` / `file_hash` values — doing so orphans manual overrides and creates duplicate rows on re-import.
3. **Bill Folder Naming & Year Resolution:**
   - Folders containing an explicit 4-digit year (e.g., `February 2026`, `Jan-2026`, `2026-02`) MUST resolve to that explicit year.
   - Plain month folder names (e.g., `April`, `Novenber`, `Feb bills`) MUST continue mapping to the Indian FY (`Apr–Dec` → `fy_start_year`, `Jan–Mar` → `fy_start_year + 1`).
4. **Licence Payload Compatibility:**
   - Keep `v: 1` licence JSON payload (`{"fy", "society", "v"}`) and `canonical_fy` / `normalize_society` semantics unchanged so previously issued keys remain valid.
5. **Electron IPC Contract (`desktop/preload.js`):**
   - Preserve existing `window.desktopBridge` method names and return shapes (`get-api-base-url`, `pick-folder`, `pick-files`, `open-path`).
6. **REST API Contract (`backend/rwa_audit/api/app.py`):**
   - Keep existing endpoint paths and JSON response keys backward-compatible for `AuditApiClient`, Playwright tests, and already-packaged UI bundles.

---

## 5. Required Test & Build Commands

Select the Python 3.12 environment (`backend/.venv312` locally when present, matching CI):

### Required on Every Change / PR
```bash
# 1. Backend unit & integration tests with enforced coverage floor (fail_under = 87%)
backend/.venv312/bin/python -m pytest backend/tests -q --cov=rwa_audit --cov-config=backend/pyproject.toml

# 2. Frontend unit tests (Vitest; excludes e2e/**)
npm --prefix frontend test -- --run

# 3. TypeScript check & production bundle (tsc && vite build)
npm --prefix frontend run build
```

### Required Before Merging UI / Desktop Changes
```bash
# Playwright web E2E suite
npm --prefix frontend run test:e2e

# Playwright Electron desktop smoke test (packaged app + sidecar + IPC)
npm --prefix frontend run test:desktop
```

### Release Gate (Only When Explicitly Releasing from `main`)
```bash
# Enforces: branch == main, clean working tree (except docs/KNOWLEDGE_BASE.md),
# HEAD == origin/main, GitHub Actions CI == completed/success for HEAD,
# runs all tests + build, builds macOS sidecar + DMG, triggers & fetches Windows EXE.
sh scripts/release-build.sh
```

- **Backend coverage floor:** `fail_under = 87` (enforced by CI via `--cov=rwa_audit --cov-config=backend/pyproject.toml`, measured without machine-local ICICI sample PDFs).
- **CI pull-request gate:** `.github/workflows/build.yml` runs backend tests + coverage, frontend Vitest, and `tsc && vite build` on both `macos-latest` and `windows-latest` for every PR targeting `main`. Sidecar/installer packaging runs only on push/`workflow_dispatch`.

---

## 6. Governance

- This constitution supersedes ad-hoc conventions when conflicts arise.
- Amendments require updating this file with a bumped semantic version (MAJOR for breaking stack/compatibility changes, MINOR for new principles or commands, PATCH for clarifications) and passing all required PR test commands above.
