import React, { useEffect, useRef, useState } from "react";
import { AuditApiClient } from "../api/client";
import { HelpTip } from "../components/HelpTip";
import { ProcessingButton } from "../components/ProcessingButton";

interface Props {
  api: AuditApiClient;
  societyId: number;
  societyName?: string;
}

export function DriveBackup({ api, societyId, societyName }: Props) {
  const [status, setStatus] = useState<{
    client_configured: boolean;
    client_id_masked: string;
    connected: boolean;
    connected_email: string;
    connected_name: string;
    society_name: string;
    financial_year: string;
    drive_folder_id: string;
    tracked_files_count: number;
    sync_history: Array<{
      id: number;
      synced_at: string;
      drive_folder_id: string;
      files_uploaded: number;
      status: string;
    }>;
  } | null>(null);

  const [folderUrl, setFolderUrl] = useState("");
  const [showOauthForm, setShowOauthForm] = useState(false);
  const [clientId, setClientId] = useState("");
  const [clientSecret, setClientSecret] = useState("");
  const [includeSourceFiles, setIncludeSourceFiles] = useState(true);

  const [busy, setBusy] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [confirmRestore, setConfirmRestore] = useState(false);
  const restoreButtonRef = useRef<HTMLButtonElement>(null);
  const cancelRestoreRef = useRef<HTMLButtonElement>(null);

  const refresh = async (syncFolderInput = false) => {
    try {
      const st = await api.getGDriveStatus(societyId);
      setStatus(st);
      if (syncFolderInput) {
        setFolderUrl((prev) =>
          prev
            ? prev
            : st.drive_folder_id
            ? `https://drive.google.com/drive/folders/${st.drive_folder_id}`
            : ""
        );
      }
      if (!st.client_configured) {
        setShowOauthForm(true);
      }
    } catch (e: any) {
      setError(e.message || "Failed to load Google Drive status.");
    }
  };

  useEffect(() => {
    setFolderUrl("");
    setClientId("");
    setClientSecret("");
    setNotice(null);
    setError(null);
    setConfirmRestore(false);
    refresh(true);
  }, [societyId]);

  useEffect(() => {
    if (!confirmRestore) return;
    cancelRestoreRef.current?.focus();
    const handleEscape = (event: KeyboardEvent) => {
      if (event.key === "Escape") {
        setConfirmRestore(false);
        window.setTimeout(() => restoreButtonRef.current?.focus(), 0);
      }
    };
    document.addEventListener("keydown", handleEscape);
    return () => document.removeEventListener("keydown", handleEscape);
  }, [confirmRestore]);

  const closeRestoreConfirm = () => {
    setConfirmRestore(false);
    window.setTimeout(() => restoreButtonRef.current?.focus(), 0);
  };

  const handleSaveFolder = async (e: React.FormEvent) => {
    e.preventDefault();
    setBusy("folder");
    setError(null);
    setNotice(null);
    try {
      const st = await api.saveGDriveConfig(societyId, { folder_url: folderUrl });
      setStatus(st);
      setNotice(
        st.drive_folder_id
          ? `Backup folder saved (Folder ID: ${st.drive_folder_id}).`
          : "Backup folder link cleared."
      );
    } catch (err: any) {
      setError(err.message || "Invalid Google Drive folder URL.");
    } finally {
      setBusy(null);
    }
  };

  const handleSaveOauth = async (e: React.FormEvent) => {
    e.preventDefault();
    setBusy("oauth");
    setError(null);
    setNotice(null);
    try {
      const st = await api.saveGDriveConfig(societyId, {
        client_id: clientId,
        client_secret: clientSecret,
      });
      setStatus(st);
      setClientSecret("");
      setShowOauthForm(false);
      setNotice("Society Google OAuth credentials saved securely on this computer (0600).");
    } catch (err: any) {
      setError(err.message || "Failed to save OAuth credentials.");
    } finally {
      setBusy(null);
    }
  };

  const handleConnect = async () => {
    setBusy("connect");
    setError(null);
    setNotice(null);
    try {
      await api.connectGDrive(societyId);
      await refresh();
      setNotice("Connected to Society Google Drive successfully.");
    } catch (err: any) {
      setError(err.message || "Google sign-in failed.");
    } finally {
      setBusy(null);
    }
  };

  const handleDisconnect = async () => {
    setBusy("disconnect");
    setError(null);
    setNotice(null);
    try {
      await api.disconnectGDrive(societyId);
      await refresh();
      setNotice("Disconnected from Google Drive.");
    } catch (err: any) {
      setError(err.message || "Disconnect failed.");
    } finally {
      setBusy(null);
    }
  };

  const handleSyncNow = async () => {
    setBusy("sync");
    setError(null);
    setNotice(null);
    try {
      const res = await api.syncGDrive(societyId, includeSourceFiles);
      await refresh();
      const kb = res.bytes_uploaded === 0 ? 0 : Math.max(1, Math.round(res.bytes_uploaded / 1024));
      setNotice(
        `Backup complete to "${res.drive_folder_name || res.drive_folder_id}/${res.society_subfolder}": ${res.files_uploaded} uploaded (${kb} KB), ${res.files_skipped} unchanged skipped.`
      );
    } catch (err: any) {
      setError(err.message || "Google Drive backup failed.");
      await refresh();
    } finally {
      setBusy(null);
    }
  };

  const handleRestore = async () => {
    setBusy("restore");
    setError(null);
    setNotice(null);
    try {
      const res = await api.restoreGDrive(societyId);
      closeRestoreConfirm();
      setNotice(
        `Database restored cleanly from Drive (SQLite integrity: OK). Previous local DB backed up automatically.`
      );
      await refresh();
    } catch (err: any) {
      setError(err.message || "Restore failed.");
      closeRestoreConfirm();
    } finally {
      setBusy(null);
    }
  };

  const restoreSocietyName =
    status?.society_name || societyName || "This society";
  const restoreFinancialYear =
    status?.financial_year || "Financial year unavailable";
  const latestSuccessfulBackup =
    status?.sync_history.find((history) => history.status === "SUCCESS") ?? null;
  const restoreTimestamp =
    latestSuccessfulBackup?.synced_at || "No successful backup timestamp available";

  return (
    <main className="max-w-4xl mx-auto py-8 px-6 space-y-6">
      <div>
        <h1 className="text-xl font-bold text-slate-900">Society Google Drive Backup</h1>
        <p className="text-sm text-slate-600 mt-1">
          Back up your audit database, Excel Audit Packs, bank statements, and receipts directly to
          the Society&apos;s own Google Drive. Zero cloud servers, zero recurring fees.
        </p>
      </div>

      {notice && (
        <div
          role="status"
          aria-live="polite"
          className="rounded-lg border border-emerald-300 bg-emerald-50 px-4 py-3 text-sm text-emerald-900"
        >
          {notice}
        </div>
      )}

      {error && (
        <div
          role="alert"
          className="rounded-lg border border-rose-300 bg-rose-50 px-4 py-3 text-sm text-rose-900"
        >
          {error}
        </div>
      )}

      {/* Step 1: Backup Folder URL */}
      <section className="bg-white rounded-xl border border-slate-200 p-5 shadow-sm space-y-3">
        <div className="flex items-center justify-between gap-2">
          <h2 className="text-base font-bold text-slate-900 inline-flex items-center gap-1.5">
            Step 1. Paste Society Google Drive Backup Folder URL
            <HelpTip
              align="left"
              label="How to get your Google Drive folder URL"
              text="Create an empty folder like 'Audit Backups' inside the Society's Google Drive, open it, and copy the full link from your browser address bar. The app automatically creates a subfolder per society and FY."
            />
          </h2>
          {status?.drive_folder_id && (
            <span className="text-xs px-2.5 py-0.5 rounded-full bg-emerald-100 text-emerald-800 font-semibold">
              Folder ID Saved
            </span>
          )}
        </div>
        <p className="text-xs text-slate-600">
          Open your backup folder in Google Drive (e.g., <code>Audit Backups</code>) and copy the
          full link from your browser address bar.
        </p>
        <form onSubmit={handleSaveFolder} className="flex flex-wrap gap-2">
          <input
            type="text"
            aria-label="Society Google Drive Backup Folder URL"
            value={folderUrl}
            onChange={(e) => setFolderUrl(e.target.value)}
            placeholder="https://drive.google.com/drive/folders/1aBcDeFgHiJkLmNoPqRs..."
            className="flex-1 min-w-[260px] rounded-lg border border-slate-300 px-3 py-2 text-sm text-slate-900"
          />
          <ProcessingButton
            type="submit"
            busy={busy === "folder"}
            pendingLabel="Saving folder link..."
            disabled={busy !== null}
            className="px-4 py-2 rounded-lg bg-slate-900 hover:bg-slate-800 text-white text-sm font-semibold disabled:opacity-50"
          >
            {busy === "folder" ? "Saving..." : "Save Folder Link"}
          </ProcessingButton>
        </form>
        {status?.drive_folder_id && (
          <p className="text-xs text-slate-600">
            Active Drive Folder ID: <code className="font-mono">{status.drive_folder_id}</code>
          </p>
        )}
      </section>

      {/* Step 2: Connect Society Google Account */}
      <section className="bg-white rounded-xl border border-slate-200 p-5 shadow-sm space-y-4">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div>
            <h2 className="text-base font-bold text-slate-900 inline-flex items-center gap-1.5">
              Step 2. Connect Society Google Account
              <HelpTip
                align="left"
                label="Why OAuth Client ID is needed once"
                text="Because this app runs 100% locally with no paid cloud server, Google requires a free Desktop OAuth Client ID created under the Society's Gmail. Secrets stay only on this laptop with 0600 permissions."
              />
            </h2>
            <p className="text-xs text-slate-600 mt-0.5">
              Sign in once with the Society&apos;s official Gmail (e.g.{" "}
              <code>society.accounts@gmail.com</code>). Credentials stay strictly on this computer.
            </p>
          </div>
          {status?.connected ? (
            <span className="text-xs px-2.5 py-1 rounded-full bg-emerald-100 text-emerald-800 font-semibold">
              Connected{status.connected_email ? `: ${status.connected_email}` : ""}
            </span>
          ) : (
            <span className="text-xs px-2.5 py-1 rounded-full bg-amber-100 text-amber-900 font-semibold">
              Not Connected
            </span>
          )}
        </div>

        <div className="flex flex-wrap items-center gap-3">
          {!status?.connected ? (
            <ProcessingButton
              type="button"
              onClick={handleConnect}
              pendingLabel="Waiting for Google sign-in..."
              disabled={busy !== null || !status?.client_configured}
              className="px-4 py-2 rounded-lg bg-blue-700 hover:bg-blue-800 text-white text-sm font-semibold disabled:opacity-50"
            >
              {busy === "connect"
                ? "Waiting for Google Sign-In..."
                : "Connect Society Google Drive"}
            </ProcessingButton>
          ) : (
            <ProcessingButton
              type="button"
              onClick={handleDisconnect}
              pendingLabel="Disconnecting account..."
              disabled={busy !== null}
              className="px-3.5 py-2 rounded-lg border border-slate-300 text-slate-700 hover:bg-slate-50 text-xs font-semibold"
            >
              Disconnect Account
            </ProcessingButton>
          )}
          <button
            type="button"
            onClick={() => setShowOauthForm((v) => !v)}
            className="inline-flex min-h-8 items-center text-xs text-blue-700 hover:underline font-medium"
          >
            {showOauthForm
              ? "Hide One-Time OAuth Credentials"
              : status?.client_configured
              ? `Update OAuth Credentials (${status.client_id_masked})`
              : "Configure One-Time Society OAuth Client ID"}
          </button>
        </div>

        {status && !status.connected && !status.client_configured && (
          <p className="text-xs text-slate-600">
            {showOauthForm
              ? "Save the OAuth client credentials below before connecting."
              : "Open the OAuth credentials setup and save the client credentials before connecting."}
          </p>
        )}

        {showOauthForm && (
          <form
            onSubmit={handleSaveOauth}
            className="rounded-lg border border-slate-200 bg-slate-50 p-4 space-y-3"
          >
            <div className="text-xs text-slate-700 space-y-1">
              <div className="font-semibold text-slate-900">
                One-Time Setup (Free, 2 Minutes — Society Gmail):
              </div>
              <ol className="list-decimal pl-5 space-y-0.5">
                <li>
                  Sign in to{" "}
                  <a
                    href="https://console.cloud.google.com/"
                    target="_blank"
                    rel="noreferrer"
                    className="font-semibold text-blue-700 underline"
                    onClick={(event) => {
                      if (window.desktopBridge?.openGoogleCloudConsole) {
                        event.preventDefault();
                        window.desktopBridge.openGoogleCloudConsole().catch((err: unknown) => {
                          setError(err instanceof Error ? err.message : "Could not open Google Cloud Console.");
                        });
                      }
                    }}
                  >
                    Google Cloud Console
                  </a>{" "}
                  with the Society&apos;s Gmail
                  and create a project (e.g. <em>Society Audit Backup</em>).
                </li>
                <li>
                  Enable <strong>Google Drive API</strong> under <em>APIs &amp; Services → Library</em>.
                </li>
                <li>
                  Under <em>OAuth consent screen</em>, choose <strong>External</strong> and add the
                  Society&apos;s Gmail as a <strong>Test user</strong>.
                </li>
                <li>
                  Under <em>Credentials → Create Credentials → OAuth client ID → Desktop app</em>,
                  copy the Client ID and Client Secret below.
                </li>
              </ol>
            </div>
            <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
              <label className="block text-xs font-semibold text-slate-700">
                OAuth Client ID
                <input
                  type="text"
                  required
                  value={clientId}
                  onChange={(e) => setClientId(e.target.value)}
                  placeholder="123456789-xxxx.apps.googleusercontent.com"
                  className="mt-1 w-full rounded-lg border border-slate-300 bg-white px-3 py-2 text-xs text-slate-900"
                />
              </label>
              <label className="block text-xs font-semibold text-slate-700">
                OAuth Client Secret
                <input
                  type="password"
                  required
                  value={clientSecret}
                  onChange={(e) => setClientSecret(e.target.value)}
                  placeholder="GOCSPX-..."
                  className="mt-1 w-full rounded-lg border border-slate-300 bg-white px-3 py-2 text-xs text-slate-900"
                />
              </label>
            </div>
            <ProcessingButton
              type="submit"
              busy={busy === "oauth"}
              pendingLabel="Saving OAuth credentials..."
              disabled={busy !== null}
              className="px-4 py-1.5 rounded-lg bg-slate-900 text-white text-xs font-semibold hover:bg-slate-800 disabled:opacity-50"
            >
              {busy === "oauth" ? "Saving..." : "Save OAuth Credentials"}
            </ProcessingButton>
          </form>
        )}
      </section>

      {/* Step 3: Sync & Restore */}
      <section className="bg-white rounded-xl border border-slate-200 p-5 shadow-sm space-y-4">
        <h2 className="text-base font-bold text-slate-900 inline-flex items-center gap-1.5">
          Step 3. One-Click Backup &amp; Restore
          <HelpTip
            align="left"
            label="How incremental backup and restore work"
            text="Sync takes an atomic SQLite snapshot and uses SHA-256 hashes to skip unchanged files so repeat backups finish in seconds. Restore checks SQLite integrity first and backs up your current local DB before swapping."
          />
        </h2>

        <label className="flex items-start gap-2.5 text-sm text-slate-700 cursor-pointer">
          <input
            type="checkbox"
            checked={includeSourceFiles}
            onChange={(e) => setIncludeSourceFiles(e.target.checked)}
            className="mt-1 rounded border-slate-300"
          />
          <span>
            <strong>Full Society Vault</strong> — back up SQLite audit database + Audit Packs +
            Bank Statement PDFs, Expense Register, and <code>All Bills/</code> receipts (only
            new/changed files are uploaded).
          </span>
        </label>

        <div className="flex flex-wrap items-center gap-3 pt-1">
          <ProcessingButton
            type="button"
            onClick={handleSyncNow}
            pendingLabel="Syncing to Google Drive..."
            disabled={busy !== null || !status?.connected || !status?.drive_folder_id}
            className="px-5 py-2.5 rounded-lg bg-emerald-700 hover:bg-emerald-800 text-white text-sm font-semibold disabled:opacity-50"
          >
            {busy === "sync" ? "Syncing to Google Drive..." : "Sync Backup Now"}
          </ProcessingButton>

          <button
            ref={restoreButtonRef}
            type="button"
            onClick={() => setConfirmRestore(true)}
            disabled={busy !== null || !status?.connected || !status?.drive_folder_id}
            className="px-4 py-2.5 rounded-lg border border-slate-300 text-slate-700 hover:bg-slate-50 text-xs font-semibold disabled:opacity-50"
          >
            Restore Latest DB from Drive
          </button>
        </div>

        {confirmRestore && (
          <div
            className="fixed inset-0 z-50 flex items-center justify-center bg-slate-950/60 p-4"
            onMouseDown={(event) => {
              if (event.target === event.currentTarget) closeRestoreConfirm();
            }}
          >
            <div
              role="dialog"
              aria-modal="true"
              aria-label="Confirm database restore"
              className="w-full max-w-lg rounded-xl border border-slate-200 bg-white shadow-xl"
              onKeyDown={(event) => {
                if (event.key !== "Tab") return;
                const focusable = Array.from(
                  event.currentTarget.querySelectorAll<HTMLElement>(
                    'button:not([disabled]), [href], input:not([disabled]), select:not([disabled]), textarea:not([disabled]), [tabindex]:not([tabindex="-1"])'
                  )
                ).filter((element) => !element.hasAttribute("hidden"));
                if (focusable.length === 0) return;
                const first = focusable[0];
                const last = focusable[focusable.length - 1];
                if (event.shiftKey && document.activeElement === first) {
                  event.preventDefault();
                  last.focus();
                } else if (!event.shiftKey && document.activeElement === last) {
                  event.preventDefault();
                  first.focus();
                }
              }}
            >
              <div className="border-b border-slate-200 px-5 py-4">
                <h3 className="text-lg font-bold text-slate-900">Replace this local database?</h3>
                <p className="mt-1 text-sm text-slate-600">
                  Review the backup identity and consequences before restoring.
                </p>
              </div>

              <div className="space-y-4 px-5 py-4">
                <dl className="grid grid-cols-1 gap-3 rounded-lg border border-slate-200 bg-slate-50 p-4 text-sm sm:grid-cols-2">
                  <div>
                    <dt className="text-xs font-semibold uppercase tracking-wide text-slate-600">Society</dt>
                    <dd className="mt-1 font-semibold text-slate-900">{restoreSocietyName}</dd>
                  </div>
                  <div>
                    <dt className="text-xs font-semibold uppercase tracking-wide text-slate-600">Financial year</dt>
                    <dd className="mt-1 font-semibold text-slate-900">{restoreFinancialYear}</dd>
                  </div>
                  <div>
                    <dt className="text-xs font-semibold uppercase tracking-wide text-slate-600">Drive folder</dt>
                    <dd className="mt-1 break-all font-mono text-xs text-slate-900">
                      {status?.drive_folder_id || "Not configured"}
                    </dd>
                  </div>
                  <div>
                    <dt className="text-xs font-semibold uppercase tracking-wide text-slate-600">Latest successful backup</dt>
                    <dd className="mt-1 text-slate-900">{restoreTimestamp}</dd>
                  </div>
                </dl>

                <div className="rounded-lg border border-amber-300 bg-amber-50 px-4 py-3 text-sm text-amber-950">
                  <p className="font-semibold">This will replace this local database.</p>
                  <p className="mt-1">
                    The current local database will be kept as a pre-restore backup before the
                    verified Drive database is installed.
                  </p>
                </div>
              </div>

              <div className="flex flex-wrap justify-end gap-2 border-t border-slate-200 px-5 py-4">
                <button
                  ref={cancelRestoreRef}
                  type="button"
                  onClick={closeRestoreConfirm}
                  className="rounded-lg border border-slate-300 bg-white px-4 py-2 text-sm font-semibold text-slate-700 hover:bg-slate-50"
                >
                  Cancel
                </button>
                <ProcessingButton
                  type="button"
                  onClick={handleRestore}
                  pendingLabel="Restoring database..."
                  disabled={busy !== null}
                  className="rounded-lg bg-amber-700 px-4 py-2 text-sm font-semibold text-white hover:bg-amber-800 disabled:opacity-50"
                >
                  {busy === "restore" ? "Restoring..." : "Restore Latest DB"}
                </ProcessingButton>
              </div>
            </div>
          </div>
        )}

        {status && status.sync_history.length > 0 && (
          <div className="pt-2">
            <h3 className="text-xs font-bold text-slate-700 uppercase tracking-wide mb-2">
              Recent Backup History ({status.tracked_files_count} files tracked)
            </h3>
            <div className="overflow-x-auto">
              <table className="w-full text-left border-collapse text-xs">
                <thead>
                  <tr className="border-b border-slate-200 text-slate-600">
                    <th className="py-1.5 pr-3">Timestamp (UTC)</th>
                    <th className="py-1.5 pr-3">Files Uploaded</th>
                    <th className="py-1.5">Status</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-100">
                  {status.sync_history.map((h) => (
                    <tr key={h.id}>
                      <td className="py-1.5 pr-3 font-mono text-slate-700">{h.synced_at}</td>
                      <td className="py-1.5 pr-3 text-slate-700">{h.files_uploaded}</td>
                      <td className="py-1.5">
                        <span
                          className={`inline-block px-2 py-0.5 rounded font-semibold ${
                            h.status === "SUCCESS"
                              ? "bg-emerald-100 text-emerald-800"
                              : "bg-rose-100 text-rose-800"
                          }`}
                        >
                          {h.status}
                        </span>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </div>
        )}
      </section>
    </main>
  );
}
