import React, { Component, useEffect, useMemo, useState } from "react";
import { AuditApiClient } from "./api/client";
import { WorkspaceHome } from "./pages/WorkspaceHome";
import { MonthlyAudit } from "./pages/MonthlyAudit";
import { ConsolidatedExport } from "./pages/ConsolidatedExport";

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
  const [screen, setScreen] = useState<"home" | "monthly" | "export">(() => {
    const saved = sessionStorage.getItem("rwa_screen");
    return saved === "monthly" || saved === "export" ? saved : "home";
  });
  const [societyId, setSocietyId] = useState<number | null>(() => {
    const saved = sessionStorage.getItem("rwa_society_id");
    return saved ? Number(saved) : null;
  });
  const [societyName, setSocietyName] = useState<string>(
    () => sessionStorage.getItem("rwa_society_name") || ""
  );
  const [exportMonths, setExportMonths] = useState<string[]>([]);

  useEffect(() => {
    sessionStorage.setItem("rwa_screen", screen);
    if (societyId !== null) sessionStorage.setItem("rwa_society_id", String(societyId));
    if (societyName) sessionStorage.setItem("rwa_society_name", societyName);
  }, [screen, societyId, societyName]);

  return (
    <AppErrorBoundary>
      <div className="min-h-screen flex flex-col">
        <header className="h-14 bg-slate-900 text-white px-6 flex items-center justify-between gap-4 shrink-0">
          <div className="flex items-center gap-3 min-w-0">
            <span className="font-bold tracking-tight whitespace-nowrap">RWA Statutory Audit</span>
            <span className="hidden sm:inline-block text-[11px] px-2 py-0.5 rounded bg-slate-800 text-slate-300">
              Offline Local Engine
            </span>
            {societyName && (
              <span className="text-xs px-2 py-0.5 rounded bg-blue-900/70 text-blue-100 truncate max-w-[260px]">
                {societyName}
              </span>
            )}
          </div>

          <nav aria-label="Primary audit steps" className="flex items-center gap-1.5 text-xs">
            <button
              type="button"
              aria-current={screen === "home" ? "page" : undefined}
              onClick={() => setScreen("home")}
              className={`px-3 py-1.5 rounded-lg font-medium ${
                screen === "home" ? "bg-white text-slate-900" : "text-slate-200 hover:bg-slate-800"
              }`}
            >
              1. Workspace
            </button>
            {societyId !== null && (
              <>
                <button
                  type="button"
                  aria-current={screen === "monthly" ? "page" : undefined}
                  onClick={() => setScreen("monthly")}
                  className={`px-3 py-1.5 rounded-lg font-medium ${
                    screen === "monthly"
                      ? "bg-white text-slate-900"
                      : "text-slate-200 hover:bg-slate-800"
                  }`}
                >
                  2. Monthly Audit
                </button>
                <button
                  type="button"
                  aria-current={screen === "export" ? "page" : undefined}
                  onClick={async () => {
                    if (exportMonths.length === 0) {
                      const res = await api.listMonths(societyId).catch(() => ({ months: [] }));
                      setExportMonths(res.months.map((m) => m.month_key));
                    }
                    setScreen("export");
                  }}
                  className={`px-3 py-1.5 rounded-lg font-medium ${
                    screen === "export"
                      ? "bg-white text-slate-900"
                      : "text-slate-200 hover:bg-slate-800"
                  }`}
                >
                  3. Export Pack
                </button>
              </>
            )}
          </nav>
        </header>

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
            />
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
        </div>
      </div>
    </AppErrorBoundary>
  );
}

export default App;
