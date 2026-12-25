# Pre-Release Manual QA Checklist (5 Minutes)

Run this checklist before publishing a public macOS `.dmg` / Windows `.exe` release to cover the OS-level visual interactions that headless CI cannot observe.

## 1. macOS Installer & Gatekeeper
- [ ] Mount `RWA-Statutory-Audit-macos-<arch>.dmg` in Finder and drag `RWA Statutory Audit.app` into `/Applications`.
- [ ] Launch `RWA Statutory Audit.app` from `/Applications`; confirm splash screen appears and transitions cleanly into `1. Workspace` with zero error dialogs.
- [ ] Confirm `/health` (or receipt OCR re-read on a sample bill image) works offline with no network access.

## 2. Windows Installer & SmartScreen
- [ ] Run `RWA-Statutory-Audit-windows-x64.exe` on a clean Windows 10/11 machine; confirm NSIS installs and creates the Start Menu / Desktop shortcut.
- [ ] Launch from the Start Menu shortcut; confirm splash screen transitions cleanly into `1. Workspace`.
- [ ] Confirm uninstall via **Settings → Apps → RWA Statutory Audit → Uninstall** leaves no orphan `rwa-audit-backend.exe` process in Task Manager.

## 3. Native OS File Dialogs & Folder Opening
- [ ] In `1. Workspace`, click **Browse...** and pick a local society folder using the native Finder / Windows Explorer modal.
- [ ] Switch to **Pick Files Directly** and test selecting multiple bank PDFs/CSVs via the native multi-file dialog.
- [ ] In `2. Log Expense`, click **Open Folder** in the `Combined FY Register:` header strip and confirm Finder / Windows Explorer opens `audit_output/consolidated/`.
- [ ] In `4. Export Pack`, click **Download Excel Pack** and confirm the file saves cleanly to the expected Downloads location and opens in Microsoft Excel / LibreOffice with no repair warning.

## 4. Live Google Drive OAuth (Staging Account)
- [ ] In `5. Drive Backup`, complete the interactive Google OAuth browser consent flow on a staging Gmail account, click **Sync Now**, and verify the backup folder appears in Google Drive.
- [ ] Or run the automated staging script:
  ```bash
  RWA_LIVE_GDRIVE_TEST=1 \
  RWA_TEST_DRIVE_FOLDER_URL="https://drive.google.com/drive/folders/<staging-id>" \
  RWA_TEST_GDRIVE_DATA_DIR="/path/to/staging-appdata" \
  backend/.venv/bin/python scripts/test_gdrive_live.py
  ```

## 5. Real Private Bill OCR Spot-Check (Optional Local)
- [ ] Run the local private-corpus evaluator against your society's real bills (never commit private bills):
  ```bash
  backend/.venv/bin/python scripts/eval_ocr_corpus.py \
    --bills-dir "/path/to/All Bills" \
    --truth "/path/to/ground_truth.csv"
  ```
