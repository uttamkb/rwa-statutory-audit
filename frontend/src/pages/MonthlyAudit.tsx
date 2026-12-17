import React, { useEffect, useState } from "react";
import { AuditApiClient, formatInrFromPaise } from "../api/client";
import { ExceptionTable } from "../components/ExceptionTable";
import { ReceiptViewer } from "../components/ReceiptViewer";
import { AlertTriangle, CheckCircle2, RefreshCw } from "lucide-react";

interface Props {
  api: AuditApiClient;
  societyId: number;
  onGoExport: (months: string[]) => void;
}

export const MonthlyAudit: React.FC<Props> = ({ api, societyId, onGoExport }) => {
  const [months, setMonths] = useState<any[]>([]);
  const [activeMonth, setActiveMonth] = useState<string>("");
  const [detail, setDetail] = useState<any>(null);
  const [tab, setTab] = useState<"unrecorded" | "unmatched" | "matched" | "controls">("unrecorded");
  const [selectedExp, setSelectedExp] = useState<{ id: number; label: string } | null>(null);
  const [busy, setBusy] = useState(false);

  async function loadMonths() {
    const res = await api.listMonths(societyId);
    setMonths(res.months);
    if (!activeMonth && res.months.length > 0) {
      setActiveMonth(res.months[0].month_key);
    }
  }

  async function loadDetail(mk: string) {
    if (!mk) return;
    const d = await api.getMonthDetail(societyId, mk);
    setDetail(d);
  }

  useEffect(() => {
    loadMonths();
  }, [societyId]);

  useEffect(() => {
    if (activeMonth) loadDetail(activeMonth);
  }, [activeMonth]);

  async function handleReconcile() {
    if (!activeMonth) return;
    setBusy(true);
    try {
      await api.reconcileMonth(societyId, activeMonth);
      await loadMonths();
      await loadDetail(activeMonth);
    } finally {
      setBusy(false);
    }
  }

  async function handleLinkVoucher(voucherId: number) {
    if (!selectedExp || !activeMonth) return;
    await api.saveOverride(societyId, {
      month_key: activeMonth,
      target_type: "EXPENSE_VOUCHER",
      target_id: selectedExp.id,
      resolution_type: "VOUCHED",
      linked_id: voucherId,
      note: "Linked via Side-by-Side Receipt Viewer",
    });
    await loadDetail(activeMonth);
  }

  async function handleResolveDebit(bankTxnId: number, resolutionType: string, note: string) {
    if (!activeMonth) return;
    await api.saveOverride(societyId, {
      month_key: activeMonth,
      target_type: "BANK_TXN",
      target_id: bankTxnId,
      resolution_type: resolutionType,
      note,
    });
    await loadMonths();
    await loadDetail(activeMonth);
  }

  return (
    <div className="flex h-[calc(100vh-56px)]">
      {/* Left Month Rail */}
      <aside className="w-60 border-r border-slate-200 bg-white flex flex-col">
        <div className="p-4 border-b border-slate-200">
          <div className="text-xs font-bold uppercase tracking-wider text-slate-500">Audit Months</div>
        </div>
        <div className="flex-1 overflow-y-auto p-2 space-y-1">
          {months.map((m) => (
            <button
              key={m.month_key}
              onClick={() => setActiveMonth(m.month_key)}
              className={`w-full text-left px-3 py-2.5 rounded-lg text-xs flex items-center justify-between ${
                activeMonth === m.month_key
                  ? "bg-blue-600 text-white font-semibold"
                  : "hover:bg-slate-100 text-slate-700"
              }`}
            >
              <span>{m.month_key}</span>
              <span
                className={`px-1.5 py-0.5 rounded text-[10px] ${
                  m.unrecorded_count === 0
                    ? "bg-emerald-100 text-emerald-800"
                    : "bg-rose-100 text-rose-800"
                }`}
              >
                {m.unrecorded_count === 0 ? "Clean" : `${m.unrecorded_count} gaps`}
              </span>
            </button>
          ))}
        </div>
        <div className="p-3 border-t border-slate-200">
          <button
            onClick={() => onGoExport(months.map((m) => m.month_key))}
            className="w-full py-2 rounded-lg bg-slate-900 text-white text-xs font-semibold hover:bg-slate-800"
          >
            Stitch & Export Audit Pack →
          </button>
        </div>
      </aside>

      {/* Main Workbench */}
      <main className="flex-1 overflow-y-auto p-6 space-y-5">
        <div className="flex items-center justify-between">
          <div>
            <h2 className="text-xl font-bold text-slate-900">Month: {activeMonth || "—"}</h2>
            <p className="text-xs text-slate-500">
              Deterministic Bank ↔ Expense_tracker_2026 reconciliation & human-auditor receipt vouching
            </p>
          </div>
          <button
            onClick={handleReconcile}
            disabled={busy || !activeMonth}
            className="inline-flex items-center gap-1.5 px-4 py-2 rounded-lg bg-blue-600 text-white text-xs font-semibold hover:bg-blue-700 disabled:opacity-50"
          >
            <RefreshCw className={`w-4 h-4 ${busy ? "animate-spin" : ""}`} />
            {busy ? "Reconciling..." : "Run Month Reconciliation"}
          </button>
        </div>

        {/* Account Tie-Out Strip */}
        {detail && (
          <div className="grid grid-cols-1 md:grid-cols-3 gap-4">
            {detail.accounts.map((a: any) => (
              <div key={a.id} className="bg-white border border-slate-200 rounded-xl p-4">
                <div className="flex items-center justify-between text-xs">
                  <span className="font-bold text-slate-700">{a.fund_type} ({a.account_no})</span>
                  {a.balance_verified ? (
                    <span className="inline-flex items-center gap-1 text-emerald-700 font-semibold">
                      <CheckCircle2 className="w-3.5 h-3.5" /> ₹0.00 Tie-Out
                    </span>
                  ) : (
                    <span className="inline-flex items-center gap-1 text-rose-700 font-semibold">
                      <AlertTriangle className="w-3.5 h-3.5" /> Unverified
                    </span>
                  )}
                </div>
                <div className="text-lg font-bold font-mono text-slate-900 mt-1">
                  {formatInrFromPaise(a.closing_balance_paise)}
                </div>
              </div>
            ))}
            <div className="bg-white border border-slate-200 rounded-xl p-4">
              <div className="text-xs font-bold text-slate-700">Month Exceptions</div>
              <div className="text-lg font-bold font-mono text-rose-700 mt-1">
                {detail.unrecorded_debits.length} Unrecorded Debit(s)
              </div>
              <div className="text-[11px] text-slate-500">
                {detail.findings.length} control finding(s) | {detail.vouchers.length} receipt(s)
              </div>
            </div>
          </div>
        )}

        {/* Tabs */}
        <div className="flex gap-2 border-b border-slate-200 pb-2">
          {(
            [
              ["unrecorded", `Unrecorded Bank Debits (${detail?.unrecorded_debits.length ?? 0})`],
              ["unmatched", `Unmatched Register (${detail?.unmatched_expenses.length ?? 0})`],
              ["matched", `Matched & Vouching (${detail?.matched.length ?? 0})`],
              ["controls", `Audit Controls (${detail?.findings.length ?? 0})`],
            ] as const
          ).map(([key, label]) => (
            <button
              key={key}
              onClick={() => setTab(key)}
              className={`px-3 py-1.5 rounded-lg text-xs font-semibold ${
                tab === key ? "bg-slate-900 text-white" : "text-slate-600 hover:bg-slate-200"
              }`}
            >
              {label}
            </button>
          ))}
        </div>

        {detail && (
          <div className="grid grid-cols-1 xl:grid-cols-12 gap-5">
            <div className="xl:col-span-7">
              {tab === "controls" ? (
                <div className="bg-white border border-slate-200 rounded-xl divide-y divide-slate-100">
                  {detail.findings.map((f: any) => (
                    <div key={f.id} className="p-4 flex items-start gap-3">
                      <AlertTriangle className="w-4 h-4 text-amber-600 shrink-0 mt-0.5" />
                      <div className="text-xs space-y-1">
                        <div className="font-semibold text-slate-800">
                          [{f.severity}] {f.area} — {formatInrFromPaise(f.impact_paise)}
                        </div>
                        <div className="text-slate-700">{f.finding}</div>
                        <div className="text-slate-500 font-mono">{f.evidence}</div>
                      </div>
                    </div>
                  ))}
                  {detail.findings.length === 0 && (
                    <div className="p-8 text-center text-xs text-slate-400">
                      No open control findings for {activeMonth}.
                    </div>
                  )}
                </div>
              ) : (
                <ExceptionTable
                  title={
                    tab === "unrecorded"
                      ? "Unrecorded Bank Debits"
                      : tab === "unmatched"
                      ? "Unmatched Expense Tracker Entries"
                      : "Matched Ledger & Receipt Links"
                  }
                  kind={tab}
                  rows={
                    tab === "unrecorded"
                      ? detail.unrecorded_debits
                      : tab === "unmatched"
                      ? detail.unmatched_expenses
                      : detail.matched
                  }
                  selectedExpenseId={selectedExp?.id ?? null}
                  onSelectExpense={(id, label) => setSelectedExp({ id, label })}
                  onResolveBankDebit={handleResolveDebit}
                />
              )}
            </div>

            <div className="xl:col-span-5">
              <ReceiptViewer
                api={api}
                societyId={societyId}
                vouchers={detail.vouchers}
                selectedExpense={selectedExp}
                onLinkVoucher={handleLinkVoucher}
              />
            </div>
          </div>
        )}
      </main>
    </div>
  );
};
