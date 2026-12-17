import React, { useMemo, useState } from "react";
import { AuditApiClient } from "./api/client";
import { WorkspaceHome } from "./pages/WorkspaceHome";
import { MonthlyAudit } from "./pages/MonthlyAudit";
import { ConsolidatedExport } from "./pages/ConsolidatedExport";

export function App() {
  const api = useMemo(() => new AuditApiClient(), []);
  const [screen, setScreen] = useState<"home" | "monthly" | "export">("home");
  const [societyId, setSocietyId] = useState<number | null>(null);
  const [societyName, setSocietyName] = useState<string>("");
  const [exportMonths, setExportMonths] = useState<string[]>([]);

  return (
    <div className="min-h-screen flex flex-col">
      <header className="h-14 bg-slate-900 text-white px-6 flex items-center justify-between shrink-0">
        <div className="flex items-center gap-3">
          <span className="font-bold tracking-tight">RWA Statutory Audit</span>
          {societyName && (
            <span className="text-xs px-2 py-0.5 rounded bg-slate-800 text-slate-300">
              {societyName}
            </span>
          )}
        </div>
        <div className="flex items-center gap-2 text-xs">
          <button
            onClick={() => setScreen("home")}
            className="px-2.5 py-1 rounded hover:bg-slate-800"
          >
            Workspace
          </button>
          {societyId && (
            <button
              onClick={() => setScreen("monthly")}
              className="px-2.5 py-1 rounded hover:bg-slate-800"
            >
              Monthly Audit
            </button>
          )}
        </div>
      </header>

      <div className="flex-1">
        {screen === "home" && (
          <WorkspaceHome
            api={api}
            onWorkspaceReady={(id, name) => {
              setSocietyId(id);
              setSocietyName(name);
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
  );
}

export default App;
