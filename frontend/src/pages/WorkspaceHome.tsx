import React, { useEffect, useState } from "react";
import { AuditApiClient, formatInrFromPaise } from "../api/client";
import { AlertTriangle, CheckCircle2, ChevronDown, ChevronRight, FolderOpen, HelpCircle, Play, RotateCcw } from "lucide-react";

const FY_OPTIONS = [
  { label: "FY 2024-25", startYear: 2024 },
  { label: "FY 2025-26", startYear: 2025 },
  { label: "FY 2026-27", startYear: 2026 },
  { label: "FY 2027-28", startYear: 2027 },
];

interface Props {
  api: AuditApiClient;
  onWorkspaceReady: (societyId: number, societyName: string) => void;
}

export const WorkspaceHome: React.FC<Props> = ({ api, onWorkspaceReady }) => {
  const [recentWorkspaces, setRecentWorkspaces] = useState<any[]>([]);
  const [workspaceDir, setWorkspaceDir] = useState("");
  const [societyName, setSocietyName] = useState("");
  const [fy, setFy] = useState("FY 2026-27");
  const [openingCash, setOpeningCash] = useState("0");
  const [approvalThreshold, setApprovalThreshold] = useState("25000");
  const [showFolderGuide, setShowFolderGuide] = useState(false);
  const [showFilesList, setShowFilesList] = useState(false);

  const [detected, setDetected] = useState<{
    societyId: number;
    bank_pdfs: string[];
    trackers: string[];
    bills_dir: string | null;
  } | null>(null);
  const [importRes, setImportRes] = useState<any>(null);
  const [reconciledCount, setReconciledCount] = useState<number>(0);
  const [pdfPasswords, setPdfPasswords] = useState<Record<string, string>>({});
  const [passwordRetryError, setPasswordRetryError] = useState("");
  const [busy, setBusy] = useState(false);
  const [busyLabel, setBusyLabel] = useState("");
  const [error, setError] = useState("");

  useEffect(() => {
    api
      .listWorkspaces()
      .then((res) => setRecentWorkspaces(res.workspaces || []))
      .catch(() => {});
  }, [api]);

  const fyStartYear = FY_OPTIONS.find((o) => o.label === fy)?.startYear ?? 2026;

  async function pickFolder() {
    setError("");
    try {
      if (window.desktopBridge?.pickFolder) {
        const picked = await window.desktopBridge.pickFolder();
        if (picked) {
          setWorkspaceDir(picked);
          setDetected(null);
          setImportRes(null);
          setPdfPasswords({});
        }
      }
    } catch (err: any) {
      setError(err.message || "Could not open folder picker.");
    }
  }

  async function runOneClickSetup() {
    setError("");
    setPasswordRetryError("");
    setImportRes(null);
    setBusy(true);
    try {
      setBusyLabel("Detecting workspace files...");
      const opened = await api.openWorkspace({
        workspace_dir: workspaceDir.trim(),
        society_name: societyName.trim() || "RWA Society",
        financial_year: fy,
        opening_petty_cash_inr: Number(openingCash) || 0,
        approval_threshold_inr: Number(approvalThreshold) || 25000,
      });
      setDetected({ societyId: opened.society_id, ...opened.detected_files });

      if (
        opened.detected_files.bank_pdfs.length === 0 &&
        opened.detected_files.trackers.length === 0
      ) {
        setError(
          "No supported Bank Statement PDFs or Expense Tracker (.xlsx/.csv) files were detected in this folder. Check the Required Folder Layout guide below."
        );
        return;
      }

      setBusyLabel("Importing statements & verifying running balances...");
      const imp = await api.importWorkspace(opened.society_id, pdfPasswords, fyStartYear);
      setImportRes(imp);

      setBusyLabel("Reconciling all months & running RWA controls...");
      const recAll = await api.reconcileAll(opened.society_id);
      setReconciledCount(recAll.months_reconciled.length);

      // Refresh recent workspaces list
      api.listWorkspaces().then((r) => setRecentWorkspaces(r.workspaces || [])).catch(() => {});
    } catch (err: any) {
      setError(err.message || "Setup failed. Check that your folder path is valid.");
    } finally {
      setBusy(false);
      setBusyLabel("");
    }
  }

  async function handleUnlockPdfs() {
    if (!detected) return;
    setPasswordRetryError("");
    setBusy(true);
    setBusyLabel("Unlocking encrypted PDFs...");
    try {
      const imp = await api.importWorkspace(detected.societyId, pdfPasswords, fyStartYear);
      setImportRes(imp);
      if (imp.password_required_files?.length > 0) {
        setPasswordRetryError(
          `${imp.password_required_files.length} PDF(s) are still locked. Verify the password and try again.`
        );
      } else {
        await api.reconcileAll(detected.societyId);
      }
    } catch (err: any) {
      setPasswordRetryError(err.message || "Failed to unlock PDFs.");
    } finally {
      setBusy(false);
      setBusyLabel("");
    }
  }

  const hasLockedPdfs = (importRes?.password_required_files?.length ?? 0) > 0;
  const hasUnverifiedBank =
    importRes?.bank_statements?.some((b: any) => !b.balance_verified || b.variance_paise !== 0) ??
    false;

  return (
    <main className="max-w-4xl mx-auto py-8 px-6 space-y-6">
      <div className="flex flex-wrap items-start justify-between gap-4">
        <div>
          <h1 className="text-2xl font-bold text-slate-900">Society Audit Workspace</h1>
          <p className="text-sm text-slate-600 mt-1 max-w-2xl">
            Select your local society folder containing Bank Statement PDFs, your Expense Tracker
            (.xlsx or .csv), and monthly receipt folders. One click verifies balances and reconciles
            every month.
          </p>
        </div>
        <button
          type="button"
          onClick={() => setShowFolderGuide((v) => !v)}
          className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg border border-slate-300 bg-white text-xs font-medium text-slate-700 hover:bg-slate-50 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-blue-600"
        >
          <HelpCircle className="w-4 h-4" aria-hidden="true" />
          Required Folder Layout
        </button>
      </div>

      {showFolderGuide && (
        <div className="bg-slate-100 border border-slate-300 rounded-xl p-4 text-xs text-slate-700 space-y-1.5">
          <div className="font-semibold text-slate-900">Expected Local Folder Structure</div>
          <p>Drop all files directly in one folder or organize them into subfolders:</p>
          <ul className="list-disc pl-5 space-y-0.5 font-mono text-[11px]">
            <li>statements/*.pdf — ICICI Bank Corpus & Operating statement PDFs</li>
            <li>register/*.xlsx or *.csv — Expense Tracker (Expense Entry 2026 / 2026 tab)</li>
            <li>All Bills/April/, May/, ... — Receipt photos (.jpg/.png) & vendor/CC PDFs</li>
          </ul>
          <p className="text-slate-600 pt-1">
            Original files are strictly read-only and never modified.
          </p>
        </div>
      )}

      {/* Recent Workspaces Switcher (Fixes F14) */}
      {recentWorkspaces.length > 0 && (
        <section
          aria-label="Recent workspaces"
          className="bg-white border border-slate-200 rounded-2xl p-5 shadow-sm space-y-3"
        >
          <h2 className="text-sm font-semibold text-slate-900">Resume Recent Society Audit</h2>
          <div className="divide-y divide-slate-100">
            {recentWorkspaces.slice(0, 5).map((ws) => (
              <div key={ws.id} className="py-2.5 flex flex-wrap items-center justify-between gap-3">
                <div className="min-w-0">
                  <div className="text-sm font-semibold text-slate-800">
                    {ws.name}{" "}
                    <span className="text-xs font-normal text-slate-600">({ws.financial_year})</span>
                  </div>
                  <div className="text-xs font-mono text-slate-600 truncate max-w-xl">
                    {ws.workspace_dir}
                  </div>
                </div>
                <button
                  type="button"
                  onClick={() => onWorkspaceReady(ws.id, ws.name)}
                  className="inline-flex items-center gap-1.5 px-3.5 py-1.5 rounded-lg bg-slate-900 text-white text-xs font-semibold hover:bg-slate-800 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-blue-600"
                >
                  <RotateCcw className="w-3.5 h-3.5" aria-hidden="true" />
                  Resume Audit
                </button>
              </div>
            ))}
          </div>
        </section>
      )}

      {/* New / Update Workspace Form */}
      <section className="bg-white border border-slate-200 rounded-2xl p-6 shadow-sm space-y-5">
        <h2 className="text-sm font-semibold text-slate-900">Open or Import a Society Folder</h2>

        <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
          <div>
            <label htmlFor="society-name" className="block text-xs font-semibold text-slate-700 mb-1">
              Society / RWA Name
            </label>
            <input
              id="society-name"
              value={societyName}
              onChange={(e) => setSocietyName(e.target.value)}
              placeholder="e.g. Phase-1 Owners Association"
              className="w-full px-3 py-2 text-sm border border-slate-300 rounded-lg focus:outline-none focus:ring-2 focus:ring-blue-600"
            />
          </div>

          <div className="grid grid-cols-3 gap-3">
            <div>
              <label htmlFor="financial-year" className="block text-xs font-semibold text-slate-700 mb-1">
                Financial Year
              </label>
              <select
                id="financial-year"
                value={fy}
                onChange={(e) => setFy(e.target.value)}
                className="w-full px-2.5 py-2 text-sm border border-slate-300 rounded-lg bg-white focus:outline-none focus:ring-2 focus:ring-blue-600"
              >
                {FY_OPTIONS.map((o) => (
                  <option key={o.label} value={o.label}>
                    {o.label}
                  </option>
                ))}
              </select>
            </div>
            <div>
              <label htmlFor="opening-petty-cash" className="block text-xs font-semibold text-slate-700 mb-1">
                Opening Cash (₹)
              </label>
              <input
                id="opening-petty-cash"
                type="number"
                min="0"
                value={openingCash}
                onChange={(e) => setOpeningCash(e.target.value)}
                className="w-full px-2.5 py-2 text-sm border border-slate-300 rounded-lg tabular-nums focus:outline-none focus:ring-2 focus:ring-blue-600"
              />
            </div>
            <div>
              <label htmlFor="approval-threshold" className="block text-xs font-semibold text-slate-700 mb-1">
                Approval Limit (₹)
              </label>
              <input
                id="approval-threshold"
                type="number"
                min="0"
                value={approvalThreshold}
                onChange={(e) => setApprovalThreshold(e.target.value)}
                className="w-full px-2.5 py-2 text-sm border border-slate-300 rounded-lg tabular-nums focus:outline-none focus:ring-2 focus:ring-blue-600"
              />
            </div>
          </div>
        </div>

        <div>
          <label htmlFor="workspace-dir" className="block text-xs font-semibold text-slate-700 mb-1">
            Local Workspace Folder Path
          </label>
          <div className="flex gap-2">
            <input
              id="workspace-dir"
              value={workspaceDir}
              onChange={(e) => {
                setWorkspaceDir(e.target.value);
                setDetected(null);
                setImportRes(null);
              }}
              placeholder="Select or paste full path to your local society folder"
              className="flex-1 px-3 py-2 text-sm border border-slate-300 rounded-lg font-mono focus:outline-none focus:ring-2 focus:ring-blue-600"
            />
            {window.desktopBridge?.pickFolder && (
              <button
                type="button"
                onClick={pickFolder}
                className="inline-flex items-center gap-1.5 px-4 py-2 rounded-lg border border-slate-300 bg-slate-50 text-sm font-medium text-slate-800 hover:bg-slate-100 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-blue-600"
              >
                <FolderOpen className="w-4 h-4" aria-hidden="true" /> Browse
              </button>
            )}
          </div>
        </div>

        {error && (
          <div
            role="alert"
            className="p-3 rounded-lg bg-rose-50 border border-rose-200 text-rose-800 text-xs font-medium"
          >
            {error}
          </div>
        )}

        <div className="flex items-center gap-3">
          <button
            type="button"
            onClick={runOneClickSetup}
            disabled={busy || !workspaceDir.trim()}
            className="inline-flex items-center gap-2 px-5 py-2.5 rounded-lg bg-blue-600 text-white text-sm font-semibold hover:bg-blue-700 disabled:opacity-50 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-blue-600 focus-visible:ring-offset-2"
          >
            <Play className="w-4 h-4" aria-hidden="true" />
            {busy ? busyLabel || "Processing..." : "Import, Verify & Reconcile All Months"}
          </button>
        </div>
      </section>

      {/* Expandable Detected Files Summary */}
      {detected && (
        <section className="bg-white border border-slate-200 rounded-xl p-4 text-xs space-y-2">
          <button
            type="button"
            onClick={() => setShowFilesList((v) => !v)}
            className="flex items-center gap-1.5 font-semibold text-slate-800 hover:text-blue-700"
          >
            {showFilesList ? <ChevronDown className="w-4 h-4" /> : <ChevronRight className="w-4 h-4" />}
            Detected: {detected.bank_pdfs.length} Bank PDF(s), {detected.trackers.length} Expense
            Tracker(s), Bills: {detected.bills_dir ? "Found" : "None"}
          </button>
          {showFilesList && (
            <ul className="pl-6 list-disc text-slate-600 font-mono space-y-0.5">
              {detected.bank_pdfs.map((f) => (
                <li key={f}>{f.split(/[\\/]/).pop()}</li>
              ))}
              {detected.trackers.map((f) => (
                <li key={f}>{f.split(/[\\/]/).pop()}</li>
              ))}
              {detected.bills_dir && <li>Bills folder: {detected.bills_dir}</li>}
            </ul>
          )}
        </section>
      )}

      {/* Import & Verification Result Card (Fixes F2 & F9) */}
      {importRes && (
        <section
          aria-live="polite"
          className={`border rounded-2xl p-5 space-y-4 ${
            hasLockedPdfs || hasUnverifiedBank
              ? "bg-amber-50 border-amber-300"
              : "bg-emerald-50 border-emerald-200"
          }`}
        >
          <div
            className={`flex items-center gap-2 font-semibold text-sm ${
              hasLockedPdfs || hasUnverifiedBank ? "text-amber-900" : "text-emerald-900"
            }`}
          >
            {hasLockedPdfs || hasUnverifiedBank ? (
              <>
                <AlertTriangle className="w-5 h-5 shrink-0" aria-hidden="true" />
                Action Required Before Proceeding
              </>
            ) : (
              <>
                <CheckCircle2 className="w-5 h-5 shrink-0" aria-hidden="true" />
                Balances Verified & {reconciledCount} Month(s) Reconciled
              </>
            )}
          </div>

          <div className="grid grid-cols-1 md:grid-cols-2 gap-3 text-xs">
            {importRes.bank_statements.map((b: any) => (
              <div
                key={b.account_no}
                className="bg-white p-3.5 rounded-xl border border-slate-200 space-y-1"
              >
                <div className="font-semibold text-slate-900">
                  {b.fund_type} ({b.account_no})
                </div>
                <div className="text-slate-700 tabular-nums">
                  {b.txns} txns · Closing: {formatInrFromPaise(b.closing_balance_paise)}
                </div>
                {b.balance_verified && b.variance_paise === 0 ? (
                  <div className="text-emerald-800 font-semibold">
                    Verified: ₹0.00 running-balance variance
                  </div>
                ) : (
                  <div className="text-rose-700 font-semibold">
                    Balance mismatch: {formatInrFromPaise(b.variance_paise)}
                  </div>
                )}
              </div>
            ))}
          </div>

          <div className="text-xs text-slate-800 tabular-nums">
            Expense entries loaded:{" "}
            <strong>{importRes.expense_rows_imported + importRes.expense_rows_updated}</strong> ·
            Receipts indexed:{" "}
            <strong>{importRes.vouchers_added + importRes.vouchers_existing}</strong>
          </div>

          {hasLockedPdfs && (
            <div className="bg-white border border-amber-300 rounded-xl p-4 space-y-2.5 text-xs">
              <div className="font-semibold text-amber-950">
                Encrypted PDF(s) require a password (e.g. Corporate Credit Card statements):
              </div>
              {importRes.password_required_files.map((fp: string, idx: number) => {
                const fname = fp.split(/[\\/]/).pop() || fp;
                const inputId = `pdf-pw-${idx}`;
                return (
                  <div key={fp} className="flex flex-wrap items-center gap-2">
                    <label htmlFor={inputId} className="font-mono text-slate-800 min-w-[200px] truncate">
                      {fname}
                    </label>
                    <input
                      id={inputId}
                      type="password"
                      placeholder="Enter PDF password"
                      value={pdfPasswords[fp] || ""}
                      onChange={(e) => setPdfPasswords((p) => ({ ...p, [fp]: e.target.value }))}
                      className="px-2.5 py-1.5 border border-slate-300 rounded-lg bg-white flex-1 min-w-[160px]"
                    />
                  </div>
                );
              })}
              {passwordRetryError && (
                <div role="alert" className="text-rose-700 font-medium">
                  {passwordRetryError}
                </div>
              )}
              <button
                type="button"
                onClick={handleUnlockPdfs}
                disabled={busy}
                className="px-3.5 py-1.5 rounded-lg bg-amber-800 text-white font-semibold hover:bg-amber-900 disabled:opacity-50"
              >
                Unlock & Re-Scan PDFs
              </button>
            </div>
          )}

          <button
            type="button"
            onClick={() =>
              onWorkspaceReady(detected!.societyId, societyName.trim() || "RWA Society")
            }
            className="px-4 py-2 rounded-lg bg-emerald-700 text-white text-sm font-semibold hover:bg-emerald-800 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-emerald-700 focus-visible:ring-offset-2"
          >
            Open Monthly Audit Workbench →
          </button>
        </section>
      )}
    </main>
  );
};
