import React, { Component, useEffect, useMemo, useState } from "react";
import { AuditApiClient } from "./api/client";
import { WorkspaceHome } from "./pages/WorkspaceHome";
import { LogExpense } from "./pages/LogExpense";
import { MonthlyAudit } from "./pages/MonthlyAudit";
import { ConsolidatedExport } from "./pages/ConsolidatedExport";
import { DriveBackup } from "./pages/DriveBackup";

class AppErrorBoundary extends Component<
  { children: React.ReactNode },
  { error: Error | null }
> {
  state = { error: null as Error | null };
  static getDerivedStateFromError(error: Error) {
    return { error };
  }
  render() {
    if (this.state.error) {
      return (
        <main className="max-w-xl mx-auto py-16 px-6 text-center space-y-4">
          <h1 className="text-lg font-bold text-rose-800">Something went wrong</h1>
          <p className="text-xs text-slate-700">{this.state.error.message}</p>
          <button
            type="button"
            onClick={() => window.location.reload()}
            className="px-4 py-2 rounded-lg bg-slate-900 text-white text-xs font-semibold"
          >
            Reload Workbench
          </button>
        </main>
      );
    }
    return this.props.children;
  }
}

export function App() {
  const api = useMemo(() => new AuditApiClient(), []);
  const [screen, setScreen] = useState<"home" | "log" | "monthly" | "export" | "backup">(() => {
    const saved = sessionStorage.getItem("rwa_screen");
    return saved === "log" || saved === "monthly" || saved === "export" || saved === "backup"
      ? saved
      : "home";
  });
  const [societyId, setSocietyId] = useState<number | null>(() => {
    const saved = sessionStorage.getItem("rwa_society_id");
    return saved ? Number(saved) : null;
  });
  const [societyName, setSocietyName] = useState<string>(
    () => sessionStorage.getItem("rwa_society_name") || ""
  );
  const [exportMonths, setExportMonths] = useState<string[]>([]);
  const [showGuide, setShowGuide] = useState(false);

  useEffect(() => {
    sessionStorage.setItem("rwa_screen", screen);
    if (societyId !== null) sessionStorage.setItem("rwa_society_id", String(societyId));
    if (societyName) sessionStorage.setItem("rwa_society_name", societyName);
  }, [screen, societyId, societyName]);

  return (
    <AppErrorBoundary>
      <div className="min-h-screen flex flex-col">
        <header className="min-h-14 bg-slate-900 text-white px-3 sm:px-6 py-2 flex flex-wrap items-center justify-between gap-2 shrink-0">
          <div className="flex items-center gap-2 sm:gap-3 min-w-0">
            <span className="font-bold tracking-tight whitespace-nowrap">RWA Statutory Audit</span>
            <span className="hidden sm:inline-block text-[11px] px-2 py-0.5 rounded bg-slate-800 text-slate-300">
              Offline Local Engine
            </span>
            {societyName && (
              <span className="text-xs px-2 py-0.5 rounded bg-blue-900/70 text-blue-100 truncate max-w-[150px] sm:max-w-[260px]">
                {societyName}
              </span>
            )}
          </div>

          <nav aria-label="Primary audit steps" className="flex flex-wrap items-center justify-end gap-1.5 text-xs">
                <button
                  type="button"
                  title="Select your society folder, bank PDFs, expense tracker, and bills"
                  aria-current={screen === "home" ? "page" : undefined}
                  onClick={() => setScreen("home")}
                  className={`min-h-8 px-3 py-1.5 rounded-lg font-medium transition-colors duration-150 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-blue-400 ${
                    screen === "home" ? "bg-white text-slate-900 shadow-sm" : "text-slate-200 hover:bg-slate-800 hover:text-white"
                  }`}
                >
                  1. Workspace
                </button>
            {societyId !== null && (
              <>
                <button
                  type="button"
                  title="Record daily society expenses, attach receipt photos/PDFs, and export to Excel"
                  aria-current={screen === "log" ? "page" : undefined}
                  onClick={() => setScreen("log")}
                  className={`min-h-8 px-3 py-1.5 rounded-lg font-medium transition-colors duration-150 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-blue-400 ${
                    screen === "log"
                      ? "bg-white text-slate-900 shadow-sm"
                      : "text-slate-200 hover:bg-slate-800 hover:text-white"
                  }`}
                >
                  2. Log Expense
                </button>
                <button
                  type="button"
                  title="Reconcile bank debits vs expense tracker, review RWA controls, and vouch receipts"
                  aria-current={screen === "monthly" ? "page" : undefined}
                  onClick={() => setScreen("monthly")}
                  className={`min-h-8 px-3 py-1.5 rounded-lg font-medium transition-colors duration-150 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-blue-400 ${
                    screen === "monthly"
                      ? "bg-white text-slate-900 shadow-sm"
                      : "text-slate-200 hover:bg-slate-800 hover:text-white"
                  }`}
                >
                  3. Monthly Audit
                </button>
                <button
                  type="button"
                  title="Stitch months together and generate the 8-tab CA Statutory Audit Pack (.xlsx + Report)"
                  aria-current={screen === "export" ? "page" : undefined}
                  onClick={async () => {
                    const res = await api.listMonths(societyId).catch(() => ({ months: [] }));
                    setExportMonths(res.months.map((m) => m.month_key));
                    setScreen("export");
                  }}
                  className={`min-h-8 px-3 py-1.5 rounded-lg font-medium transition-colors duration-150 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-blue-400 ${
                    screen === "export"
                      ? "bg-white text-slate-900 shadow-sm"
                      : "text-slate-200 hover:bg-slate-800 hover:text-white"
                  }`}
                >
                  4. Export Pack
                </button>
                <button
                  type="button"
                  title="Back up or restore your audit database, reports, and receipts to the Society's Google Drive"
                  aria-current={screen === "backup" ? "page" : undefined}
                  onClick={() => setScreen("backup")}
                  className={`min-h-8 px-3 py-1.5 rounded-lg font-medium transition-colors duration-150 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-blue-400 ${
                    screen === "backup"
                      ? "bg-white text-slate-900 shadow-sm"
                      : "text-slate-200 hover:bg-slate-800 hover:text-white"
                  }`}
                >
                  5. Drive Backup
                </button>
              </>
            )}
            <button
              type="button"
              onClick={() => setShowGuide((v) => !v)}
              className="min-h-8 px-2.5 py-1.5 rounded-lg border border-slate-600 text-slate-200 transition-colors duration-150 hover:bg-slate-800 hover:text-white focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-blue-400 ml-1"
            >
              ? Quick Guide
            </button>
          </nav>
        </header>

        {showGuide && (
          <aside
            aria-label="Quick start guide"
            className="bg-blue-50 border-b border-blue-200 px-6 py-4 text-xs text-slate-800"
          >
            <div className="max-w-5xl mx-auto flex flex-wrap items-start justify-between gap-4">
              <div className="space-y-1.5">
                <div className="font-bold text-blue-950 text-sm">3-Minute First-Run Checklist</div>
                <ol className="list-decimal pl-5 space-y-1">
                  <li>
                    <strong>Bank Statements:</strong> Download original digital PDFs from ICICI
                    NetBanking (Corpus &amp; Operating).
                  </li>
                  <li>
                    <strong>Expense Register:</strong> Place your existing Excel/CSV register in{" "}
                    <code>register/</code> (from Google Sheets: <strong>File → Download → Microsoft Excel (.xlsx)</strong>; keep{" "}
                    <code>Date</code>, <code>Amount</code>, <code>Payment Method</code>,{" "}
                    <code>Vendor Name</code>, <code>Approved By</code> columns).
                  </li>
                  <li>
                    <strong>Receipts Folder:</strong> Put bills in{" "}
                    <code>All Bills/&lt;Month YYYY&gt;/</code> (e.g. <code>April 2026/</code>,{" "}
                    <code>January 2027/</code>). Put Corporate Credit Card statement PDFs inside the
                    relevant month folder.
                  </li>
                  <li>
                    <strong>Daily Expenses &amp; Drive Backup:</strong> Switching mid-year? Use{" "}
                    <strong>2. Log Expense</strong> to record new daily bills — the app combines
                    your imported Excel history + new entries into{" "}
                    <code>audit_output/consolidated/</code> and files receipts under{" "}
                    <code>All Bills/&lt;Month YYYY&gt;/</code>. Use <strong>5. Drive Backup</strong>{" "}
                    to back up your audit vault to Google Drive. Hover or click any{" "}
                    <strong>?</strong> icon for quick help.
                  </li>
                </ol>
              </div>
              <button
                type="button"
                onClick={() => setShowGuide(false)}
                className="px-3 py-1 rounded border border-blue-300 bg-white text-blue-900 font-semibold"
              >
                Close Guide
              </button>
            </div>
          </aside>
        )}

        <div className="flex-1">
          {screen === "home" && (
            <WorkspaceHome
              api={api}
              onWorkspaceReady={(id, name) => {
                setSocietyId(id);
                setSocietyName(name);
                setExportMonths([]);
                setScreen("monthly");
              }}
              onGoLogExpense={(id, name) => {
                setSocietyId(id);
                setSocietyName(name);
                setExportMonths([]);
                setScreen("log");
              }}
            />
          )}
          {screen === "log" && societyId !== null && (
            <LogExpense api={api} societyId={societyId} />
          )}
          {screen === "monthly" && societyId !== null && (
            <MonthlyAudit
              api={api}
              societyId={societyId}
              onGoExport={(months) => {
                setExportMonths(months);
                setScreen("export");
              }}
            />
          )}
          {screen === "export" && societyId !== null && (
            <ConsolidatedExport
              api={api}
              societyId={societyId}
              months={exportMonths}
              onBack={() => setScreen("monthly")}
            />
          )}
          {screen === "backup" && societyId !== null && (
            <DriveBackup api={api} societyId={societyId} societyName={societyName} />
          )}
        </div>
        <footer className="shrink-0 border-t border-slate-200 bg-white px-4 py-2 text-center text-[11px] text-slate-600">
          © 2026 Uttam Kumar Barik · Support:{" "}
          <a href="mailto:uttamkb@gmail.com" className="text-blue-700 underline">
            uttamkb@gmail.com
          </a>
        </footer>
      </div>
    </AppErrorBoundary>
  );
}

export default App;
