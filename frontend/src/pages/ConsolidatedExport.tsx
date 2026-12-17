import React, { useState } from "react";
import { AuditApiClient, formatInrFromPaise } from "../api/client";
import { CheckCircle2, Download, FolderOpen } from "lucide-react";

interface Props {
  api: AuditApiClient;
  societyId: number;
  months: string[];
  onBack: () => void;
}

export const ConsolidatedExport: React.FC<Props> = ({ api, societyId, months, onBack }) => {
  const [busy, setBusy] = useState(false);
  const [result, setResult] = useState<any>(null);
  const [error, setError] = useState("");

  async function handleExport() {
    setBusy(true);
    setError("");
    try {
      const res = await api.exportPack(societyId, months);
      setResult(res);
    } catch (err: any) {
      setError(err.message || "Export failed");
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="max-w-3xl mx-auto py-10 px-6 space-y-6">
      <div className="flex items-center justify-between">
        <div>
          <h2 className="text-2xl font-bold text-slate-900">Consolidated Stitch & Statutory Audit Export</h2>
          <p className="text-xs text-slate-500 mt-1">
            Stitches {months.length} month(s) ({months.join(", ")}), resolves cross-month timing differences, and generates the 8-tab Excel Pack & Management Report.
          </p>
        </div>
        <button onClick={onBack} className="text-xs px-3 py-1.5 rounded border border-slate-300 bg-white">
          ← Back to Monthly Audit
        </button>
      </div>

      {error && <div className="p-3 rounded-lg bg-rose-50 text-rose-700 text-xs">{error}</div>}

      <button
        onClick={handleExport}
        disabled={busy}
        className="inline-flex items-center gap-2 px-5 py-3 rounded-xl bg-emerald-600 text-white text-sm font-semibold hover:bg-emerald-700 disabled:opacity-50"
      >
        <Download className="w-4 h-4" />
        {busy ? "Stitching & Exporting..." : "Stitch Period & Generate Statutory Audit Pack"}
      </button>

      {result && (
        <div className="bg-white border border-emerald-200 rounded-2xl p-6 space-y-4">
          <div className="flex items-center gap-2 text-emerald-700 font-semibold">
            <CheckCircle2 className="w-5 h-5" /> Statutory Audit Pack Generated Successfully
          </div>
          <div className="grid grid-cols-3 gap-4 text-xs">
            <div className="p-3 rounded-lg bg-slate-50">
              <div className="text-slate-500">Total Bank Outflows</div>
              <div className="font-bold font-mono text-sm mt-0.5">
                {formatInrFromPaise(result.stitched.total_bank_debits_paise)}
              </div>
            </div>
            <div className="p-3 rounded-lg bg-slate-50">
              <div className="text-slate-500">Cross-Month Resolved</div>
              <div className="font-bold font-mono text-sm mt-0.5">{result.stitched.cross_month_matches}</div>
            </div>
            <div className="p-3 rounded-lg bg-rose-50">
              <div className="text-rose-600">Remaining Unrecorded</div>
              <div className="font-bold font-mono text-sm text-rose-800 mt-0.5">
                {result.stitched.unrecorded_bank_debits_count} ({formatInrFromPaise(result.stitched.unrecorded_bank_debits_paise)})
              </div>
            </div>
          </div>
          <div className="text-xs font-mono text-slate-600 space-y-1">
            <div>Excel Pack: {result.excel_path}</div>
            <div>Audit Report: {result.report_path}</div>
          </div>
          {window.desktopBridge?.openPath && (
            <button
              onClick={() => window.desktopBridge?.openPath?.(result.output_dir)}
              className="inline-flex items-center gap-1.5 px-4 py-2 rounded-lg bg-slate-900 text-white text-xs font-medium"
            >
              <FolderOpen className="w-4 h-4" /> Open Output Folder
            </button>
          )}
        </div>
      )}
    </div>
  );
};
