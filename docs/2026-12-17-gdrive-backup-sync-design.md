# Design Doc: Phase 2A — One-Click Google Drive Backup & Restore (Society Gmail)

**Date:** 2026-12-17  
**Status:** Ready for Approval  
**Workspace:** `/Users/uttamkumar_barik/Documents/Sanvi`

---

## 1. Intent & Why

Enable the **RWA Statutory Audit Desktop App** to back up a society's audit database, exported Statutory Audit Packs, and source documents to the **Society's own Google Drive folder** on a single click of **Sync to Google Drive** — with zero ongoing cloud/API cost and zero AI tokens burned.

---

## 2. Architecture Audit: Current State → Target State

| Dimension | Current State (Phase 1) | Target State (Phase 2A) |
|---|---|---|
| **Auth** | None (100% offline) | OAuth2 Desktop Sign-In (`google-auth-oauthlib` PKCE) signed into the **Society's Gmail**; refresh token stored locally with `0600` permissions in OS `userData` |
| **Target Binding** | `societies.drive_folder_id` unused | User pastes any `https://drive.google.com/drive/folders/<ID>` URL (or bare Folder ID) in UI; backend extracts ID and verifies write access via Drive API v3 |
| **SQLite Safety** | Live WAL `rwa_audit.db` | Atomic snapshot via `sqlite3.Connection.backup()` into a temp file before upload (zero WAL corruption risk) |
| **File Sync** | `sync_log` table only | New `sync_manifest` table `(society_id, local_rel_path, sha256, drive_file_id, synced_at)` for **incremental** SHA-256 sync (never re-uploads unchanged receipts) |
| **Recovery** | Local machine only | One-click **Restore Backup from Drive** downloads latest `rwa_audit_backup.db` + outputs onto a replacement Mac/Windows laptop |

### Why OAuth2 Desktop Sign-In (Not Service Account)
- A Society `@gmail.com` Drive has personal storage quota; Google blocks Service Accounts from creating new files in personal `@gmail.com` folders (`403 storageQuotaExceeded`).
- OAuth2 Desktop (`InstalledAppFlow`) signed into the Society's Gmail uses the Society's own 15 GB+ Drive quota, costs ₹0, needs no hosted backend, and requires only a one-time 2-minute free GCP Desktop OAuth Client setup (in Testing mode with the Society's Gmail as Test User).

---

## 3. Scope & User Experience

### UI Flow ("Google Drive Backup" Drawer / Page)
1. **Configure Once (Settings Card):**
   - Paste **Google Drive Backup Folder URL** (e.g., `https://drive.google.com/drive/folders/1q9SkI3x1D-Qmj_wzASiWdk6Ywl8UhbTl`).
   - Enter **Google OAuth Client ID** & **Client Secret** (or upload `credentials.json`) — saved locally in OS `userData/gdrive_oauth.json` (`0600`).
   - Toggle **Backup Scope**:
     - *Audit State & Reports (Fast)* — Atomic `rwa_audit_backup.db` + `audit_output/consolidated/` (Excel Packs & Management Reports).
     - *Full Society Vault (Default)* — Also incrementally syncs `statements/`, `register/`, and `All Bills/` (skipping unchanged files by SHA-256).
   - Click **Connect Society Google Drive** → opens system browser to Google Sign-In → approves once → shows `Connected as <society-email@gmail.com>`.
2. **One-Click Sync:**
   - Top header shows a **Sync Backup** button (with last-synced timestamp).
   - Clicking **Sync Now** runs atomic SQLite backup + incremental Drive upload, logs the run in `sync_log`, and shows exact counts (`Uploaded: X · Updated: Y · Skipped unchanged: Z`).
3. **One-Click Restore (New Laptop Recovery):**
   - Clicking **Restore Latest DB from Drive** pulls `rwa_audit_backup.db` from the configured Drive folder into a verified local backup before swapping it in cleanly.

---

## 4. Non-Goals & Anti-Goals
- **Non-Goals:** Real-time two-way multi-user SQLite sync (causes merge conflicts); Daily Expense Logger UI (kept separate as Phase 2B).
- **Anti-Goals:** Uploading live WAL-mode `.db` without `conn.backup()`; committing OAuth tokens or client secrets into git or the workspace folder; burning any AI tokens.
