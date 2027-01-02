import React, { useEffect, useState } from "react";
import {
  AgmBudgetInsightsResponse,
  AuditApiClient,
  formatInrFromPaise,
  formatMonthLabel,
} from "../api/client";
import {
  AlertTriangle,
  BarChart3,
  CheckCircle2,
  Download,
  FileSpreadsheet,
  FileText,
  FolderOpen,
} from "lucide-react";
import { AuditorPackPanel } from "../components/AuditorPackPanel";
import { HelpTip } from "../components/HelpTip";
import { ProcessingButton } from "../components/ProcessingButton";

interface Props {
  api: AuditApiClient;
  societyId: number;
  months: string[];
  onBack: () => void;
}

export const ConsolidatedExport: React.FC<Props> = ({ api, societyId, months, onBack }) => {
  const [selectedMonths, setSelectedMonths] = useState<string[]>(months);
  const [busy, setBusy] = useState(false);
  const [result, setResult] = useState<any>(null);
  const [error, setError] = useState("");
  const [agmBusy, setAgmBusy] = useState(false);
  const [agmResult, setAgmResult] = useState<AgmBudgetInsightsResponse | null>(null);
  const [agmError, setAgmError] = useState("");
  const [provenance, setProvenance] = useState<{
    financialYear: string;
    importedCount: number;
    appLoggedCount: number;
  } | null>(null);

  useEffect(() => {
    let active = true;
    api
      .listExpenses(societyId)
      .then((res) => {
        if (!active) return;
        const importedCount =
          typeof res.imported_count === "number"
            ? res.imported_count
            : res.expenses.filter((r) => r.source !== "APP_LOGGED").length;
        const appLoggedCount =
          typeof res.app_logged_count === "number"
            ? res.app_logged_count
            : res.expenses.filter((r) => r.source === "APP_LOGGED").length;
        setProvenance({
          financialYear: res.financial_year || "FY",
          importedCount,
          appLoggedCount,
        });
      })
      .catch(() => {
        if (active) setProvenance(null);
      });
    return () => {
      active = false;
    };
  }, [api, societyId]);

  function toggleMonth(mk: string) {
    setSelectedMonths((prev) =>
      prev.includes(mk) ? prev.filter((m) => m !== mk) : [...prev, mk].sort()
    );
  }

  async function handleExport() {
    if (selectedMonths.length === 0) return;
    setBusy(true);
    setError("");
    try {
      const res = await api.exportPack(societyId, selectedMonths);
      setResult(res);
    } catch (err: any) {
      setError(err.message || "Export failed");
    } finally {
      setBusy(false);
    }
  }

  async function handleGenerateAgmInsights() {
    setAgmBusy(true);
    setAgmError("");
    try {
      setAgmResult(await api.generateAgmBudgetInsights(societyId));
    } catch (err) {
      setAgmError(err instanceof Error ? err.message : "AGM insights could not be generated");
    } finally {
      setAgmBusy(false);
    }
  }

  const hasOpenUnrecorded = (result?.stitched?.unrecorded_bank_debits_count ?? 0) > 0;

  return (
    <main className="max-w-4xl mx-auto py-8 px-6 space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-2xl font-bold text-slate-900">
            Consolidated Stitch & Statutory Audit Pack
          </h1>
          <p className="text-xs text-slate-600 mt-1">
            Auto-reconciles any untouched months, resolves cross-month timing differences, and
            exports the 8-tab Excel Pack & Management Letter.
          </p>
        </div>
        <button
          type="button"
          onClick={onBack}
          className="min-h-8 text-xs font-medium px-3 py-1.5 rounded-lg border border-slate-300 bg-white text-slate-800 transition-colors duration-150 hover:bg-slate-50 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-blue-600"
        >
          ← Back to Monthly Audit
        </button>
      </div>

      {provenance && (
        <section
          aria-label="Expense register provenance"
          className="rounded-xl border border-slate-200 bg-slate-50 px-4 py-3 text-xs text-slate-700 flex flex-wrap items-center justify-between gap-2"
        >
          <span>
            <strong className="text-slate-900">
              Combined {provenance.financialYear} Register:
            </strong>{" "}
            <span className="tabular-nums">
              {provenance.importedCount} imported from Excel + {provenance.appLoggedCount} logged in
              app ={" "}
              <strong className="text-slate-900">
                {provenance.importedCount + provenance.appLoggedCount} total expenses
              </strong>
            </span>
          </span>
          <span className="text-[11px] text-slate-600">
            Both sources are automatically included in the Statutory Audit Pack &amp; AGM Insights.
          </span>
        </section>
      )}

      {/* Month Selection Checkboxes (F24) */}
      <section className="bg-white border border-slate-200 rounded-xl p-5 space-y-3">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div className="text-xs font-semibold text-slate-800">
            Select Months to Include ({selectedMonths.length} selected)
          </div>
          {months.length > 1 && (
            <div className="flex items-center gap-2 text-xs">
              <button
                type="button"
                onClick={() => setSelectedMonths([...months])}
                disabled={selectedMonths.length === months.length}
                className="inline-flex min-h-8 items-center px-1 font-semibold text-blue-700 hover:underline disabled:opacity-40"
              >
                Select all
              </button>
              <span className="text-slate-300" aria-hidden="true">|</span>
              <button
                type="button"
                onClick={() => setSelectedMonths([])}
                disabled={selectedMonths.length === 0}
                className="inline-flex min-h-8 items-center px-1 font-semibold text-slate-600 hover:text-slate-900 hover:underline disabled:opacity-40"
              >
                Clear
              </button>
            </div>
          )}
        </div>
        <div className="flex flex-wrap gap-2">
          {months.map((mk) => (
            <label
              key={mk}
              className={`inline-flex min-h-8 items-center gap-1.5 px-3 py-1.5 rounded-lg border text-xs cursor-pointer transition-colors duration-150 ${
                selectedMonths.includes(mk)
                  ? "border-blue-600 bg-blue-50 text-blue-900 font-semibold"
                  : "border-slate-200 bg-slate-50 text-slate-700 hover:bg-slate-100"
              }`}
            >
              <input
                type="checkbox"
                checked={selectedMonths.includes(mk)}
                onChange={() => toggleMonth(mk)}
              />
              {formatMonthLabel(mk)}
            </label>
          ))}
        </div>
      </section>

      {error && (
        <div role="alert" className="p-3 rounded-lg bg-rose-50 border border-rose-200 text-rose-800 text-xs font-medium">
          {error}
        </div>
      )}

      <div className="flex items-center gap-2">
        <ProcessingButton
          type="button"
          onClick={handleExport}
          pendingLabel="Stitching & exporting..."
          disabled={busy || selectedMonths.length === 0}
          className="inline-flex items-center gap-2 px-5 py-3 rounded-xl bg-emerald-700 text-white text-sm font-semibold hover:bg-emerald-800 disabled:opacity-50 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-emerald-700 focus-visible:ring-offset-2"
        >
          <Download className="w-4 h-4" aria-hidden="true" />
          {busy ? "Stitching & Exporting..." : "Stitch Period & Generate Statutory Audit Pack"}
        </ProcessingButton>
        <HelpTip
          align="left"
          label="What is inside the Statutory Audit Pack"
          text="Generates an 8-tab Excel workbook (Executive Summary, Bank-to-Book Ledger, Unrecorded Outflows, Unmatched Register, Credit Card Bridge, Petty Cash Roll-Forward, Voucher Index, Audit Findings) plus a Management-Letter Markdown report."
        />
      </div>

      {result && (
        <section aria-live="polite" className="space-y-5">
          <div
            className={`border rounded-2xl p-6 space-y-4 ${
              hasOpenUnrecorded
                ? "bg-amber-50 border-amber-300"
                : "bg-emerald-50 border-emerald-200"
            }`}
          >
            <div
              className={`flex items-center gap-2 font-semibold text-sm ${
                hasOpenUnrecorded ? "text-amber-950" : "text-emerald-900"
              }`}
            >
              {hasOpenUnrecorded ? (
                <>
                  <AlertTriangle className="w-5 h-5 shrink-0" aria-hidden="true" />
                  Audit Pack Generated — {result.stitched.unrecorded_bank_debits_count} Unrecorded
                  Outflow(s) Require Treasurer Action
                </>
              ) : (
                <>
                  <CheckCircle2 className="w-5 h-5 shrink-0" aria-hidden="true" />
                  Statutory Audit Pack Generated — No Unrecorded Bank Outflows Found
                </>
              )}
            </div>

            <div className="grid grid-cols-1 sm:grid-cols-3 gap-4 text-xs">
              <div className="p-3.5 rounded-xl bg-white border border-slate-200">
                <div className="text-slate-600">Total Bank Outflows</div>
                <div className="font-bold tabular-nums text-sm text-slate-900 mt-0.5">
                  {formatInrFromPaise(result.stitched.total_bank_debits_paise)}
                </div>
              </div>
              <div className="p-3.5 rounded-xl bg-white border border-slate-200">
                <div className="text-slate-600 inline-flex items-center gap-1">
                  Cross-Month Timing Resolved
                  <HelpTip
                    label="What cross-month timing means"
                    text="Expenses booked at month-end (e.g., 30 Apr) whose bank debit cleared in the next month (e.g., 01 May) are automatically paired here so they are not flagged as exceptions."
                  />
                </div>
                <div className="font-bold tabular-nums text-sm text-slate-900 mt-0.5">
                  {result.stitched.cross_month_matches}
                </div>
              </div>
              <div className="p-3.5 rounded-xl bg-rose-50 border border-rose-200">
                <div className="text-rose-800 font-medium">Remaining Unrecorded</div>
                <div className="font-bold tabular-nums text-sm text-rose-900 mt-0.5">
                  {result.stitched.unrecorded_bank_debits_count} (
                  {formatInrFromPaise(result.stitched.unrecorded_bank_debits_paise)})
                </div>
              </div>
            </div>

            {result.licensed === false && (
              <div role="status" className="p-3 rounded-lg bg-amber-100 border border-amber-300 text-amber-950 text-xs font-semibold">
                DRAFT — UNLICENSED COPY. Every page of this pack is marked DRAFT. Enter a licence key in Auditor &amp; AGM Pack and
                generate again to produce the signable pack.
              </div>
            )}

            <div className="text-xs font-mono text-slate-700 space-y-1 break-all">
              <div>Excel Pack: {result.excel_path}</div>
              <div>Audit Report: {result.report_path}</div>
            </div>

            <div className="flex flex-wrap gap-2">
              {window.desktopBridge?.openPath && (
                <ProcessingButton
                  type="button"
                  onClick={() => window.desktopBridge?.openPath?.(result.output_dir)}
                  pendingLabel="Opening output folder..."
                  className="inline-flex items-center gap-1.5 px-4 py-2 rounded-lg bg-slate-900 text-white text-xs font-semibold hover:bg-slate-800"
                >
                  <FolderOpen className="w-4 h-4" aria-hidden="true" /> Open Output Folder
                </ProcessingButton>
              )}
              {result.excel_filename && (
                <a
                  href={api.exportDownloadUrl(societyId, result.excel_filename)}
                  download
                  className="inline-flex items-center gap-1.5 px-4 py-2 rounded-lg border border-slate-300 bg-white text-slate-900 text-xs font-semibold hover:bg-slate-50"
                >
                  <FileSpreadsheet className="w-4 h-4" aria-hidden="true" /> Download Excel Pack
                </a>
              )}
              {result.report_filename && (
                <a
                  href={api.exportDownloadUrl(societyId, result.report_filename)}
                  download
                  className="inline-flex items-center gap-1.5 px-4 py-2 rounded-lg border border-slate-300 bg-white text-slate-900 text-xs font-semibold hover:bg-slate-50"
                >
                  <FileText className="w-4 h-4" aria-hidden="true" /> Download Management Report
                </a>
              )}
            </div>
          </div>

          {/* Inline Management-Letter Report Preview (F24) */}
          {result.report_markdown && (
            <div className="bg-white border border-slate-200 rounded-2xl p-5 space-y-2">
              <h2 className="text-sm font-bold text-slate-900">Management-Letter Report Preview</h2>
              <pre className="text-xs font-mono text-slate-800 whitespace-pre-wrap bg-slate-50 p-4 rounded-xl border border-slate-200 max-h-96 overflow-y-auto">
                {result.report_markdown}
              </pre>
            </div>
          )}
        </section>
      )}
      <AuditorPackPanel api={api} societyId={societyId} months={selectedMonths} />

      <section className="bg-white border border-slate-200 rounded-xl p-5 space-y-4">
        <div className="flex flex-wrap items-start justify-between gap-4">
          <div className="max-w-2xl">
            <h2 className="text-sm font-bold text-slate-900">AGM Budget & Expense Insights</h2>
            <p className="text-xs leading-5 text-slate-600 mt-1">
              Creates a category breakdown, an indicative full-year run-rate, and practical review ideas from
              this FY&apos;s expense register. The forecast is a planning baseline, not an approved budget.
            </p>
          </div>
          <ProcessingButton
            type="button"
            onClick={handleGenerateAgmInsights}
            pendingLabel="Generating AGM insights..."
            disabled={agmBusy}
            className="inline-flex items-center gap-2 px-4 py-2.5 rounded-lg bg-blue-800 text-white text-xs font-semibold hover:bg-blue-900 disabled:opacity-50 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-blue-700 focus-visible:ring-offset-2"
          >
            <BarChart3 className="w-4 h-4" aria-hidden="true" />
            {agmBusy ? "Analysing expense register..." : "Generate AGM insights"}
          </ProcessingButton>
        </div>

        {agmError && (
          <div role="alert" className="p-3 rounded-lg bg-rose-50 border border-rose-200 text-rose-800 text-xs font-medium">
            {agmError}
          </div>
        )}

        {agmResult && (
          <div aria-live="polite" className="space-y-4 border-t border-slate-200 pt-4">
            <dl className="grid grid-cols-2 sm:grid-cols-4 gap-x-5 gap-y-3 text-xs">
              <div>
                <dt className="text-slate-600">Actual spend to date</dt>
                <dd className="font-bold tabular-nums text-slate-900 mt-0.5">
                  {formatInrFromPaise(agmResult.analysis.actual_total_paise)}
                </dd>
              </div>
              <div>
                <dt className="text-slate-600">Indicative FY run-rate</dt>
                <dd className="font-bold tabular-nums text-slate-900 mt-0.5">
                  {agmResult.analysis.forecast_total_paise === null
                    ? "Not available"
                    : formatInrFromPaise(agmResult.analysis.forecast_total_paise)}
                </dd>
              </div>
              <div>
                <dt className="text-slate-600">Register coverage</dt>
                <dd className="font-semibold text-slate-900 mt-0.5">
                  {agmResult.analysis.months_with_entries} of {agmResult.analysis.elapsed_months} elapsed months
                </dd>
              </div>
              <div>
                <dt className="text-slate-600">Projection confidence</dt>
                <dd className="font-semibold text-slate-900 mt-0.5">{agmResult.analysis.confidence}</dd>
              </div>
            </dl>

            <div className="flex flex-wrap gap-2">
              <a
                href={api.exportDownloadUrl(societyId, agmResult.excel_filename)}
                download
                className="inline-flex items-center gap-1.5 px-4 py-2 rounded-lg border border-slate-300 bg-white text-slate-900 text-xs font-semibold hover:bg-slate-50"
              >
                <FileSpreadsheet className="w-4 h-4" aria-hidden="true" /> Download AGM workbook
              </a>
              <a
                href={api.exportDownloadUrl(societyId, agmResult.report_filename)}
                download
                className="inline-flex items-center gap-1.5 px-4 py-2 rounded-lg border border-slate-300 bg-white text-slate-900 text-xs font-semibold hover:bg-slate-50"
              >
                <FileText className="w-4 h-4" aria-hidden="true" /> Download meeting report
              </a>
            </div>

            <details className="text-xs">
              <summary className="cursor-pointer font-semibold text-slate-800 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-blue-700">
                Preview meeting report
              </summary>
              <pre className="mt-3 text-xs text-slate-800 whitespace-pre-wrap bg-slate-50 p-4 rounded-lg border border-slate-200 max-h-96 overflow-y-auto">
                {agmResult.report_markdown}
              </pre>
            </details>
          </div>
        )}
      </section>

    </main>
  );
};
