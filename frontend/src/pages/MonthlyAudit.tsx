import { groupSplitMatches } from "../lib/findings";
import React, { useEffect, useRef, useState } from "react";
import { AuditApiClient, formatInrFromPaise, formatMonthLabel, type FindingAreaSummary } from "../api/client";
import { severityStyle, sortFindings } from "../lib/findings";
import { ExceptionTable } from "../components/ExceptionTable";
import { ReceiptViewer } from "../components/ReceiptViewer";
import { buildExpenseCandidates, type ExpenseCandidate } from "../lib/receiptMatch";
import { HelpTip } from "../components/HelpTip";
import { AlertTriangle, CheckCircle2, RefreshCw } from "lucide-react";
import { Collapsible } from "../components/Collapsible";
import { useUiPref } from "../lib/useUiPref";
import { StagingTray } from "../components/StagingTray";
import { CardReconciliation } from "../components/CardReconciliation";
import { ProcessingButton } from "../components/ProcessingButton";

interface Props {
  api: AuditApiClient;
  societyId: number;
  onGoExport: (months: string[]) => void;
}

type AuditTab = "unrecorded" | "unmatched" | "matched" | "bridges" | "controls";
type PaneSplit = "60/40" | "50/50" | "30/70" | "0/100" | "stacked";

const PANE_SPLIT_OPTIONS: ReadonlyArray<{ id: PaneSplit; label: string; title: string }> = [
  { id: "60/40", label: "60/40", title: "Side-by-side: 60% table, 40% receipt viewer" },
  { id: "50/50", label: "50/50", title: "Side-by-side: 50% table, 50% receipt viewer" },
  { id: "30/70", label: "30/70", title: "Side-by-side: 30% table, 70% receipt viewer" },
  { id: "0/100", label: "0/100", title: "Receipt viewer only (full width)" },
  { id: "stacked", label: "Stacked", title: "Full-width table above, full-width receipt viewer below" },
];

const PANE_SPLIT_CLASSES: Record<PaneSplit, string> = {
  "60/40": "xl:grid-cols-[minmax(0,60fr)_minmax(0,40fr)]",
  "50/50": "xl:grid-cols-[minmax(0,50fr)_minmax(0,50fr)]",
  "30/70": "xl:grid-cols-[minmax(0,30fr)_minmax(0,70fr)]",
  "0/100": "xl:grid-cols-1",
  stacked: "grid-cols-1",
};

export const MonthlyAudit: React.FC<Props> = ({ api, societyId, onGoExport }) => {
  const [months, setMonths] = useState<any[]>([]);
  const [activeMonth, setActiveMonth] = useState<string>("");
  const [detail, setDetail] = useState<any>(null);
  const [fyExpenses, setFyExpenses] = useState<Array<Record<string, any>>>([]);
  const [fyExpensesError, setFyExpensesError] = useState("");
  const [recurring, setRecurring] = useState<FindingAreaSummary[]>([]);
  const societyRef = useRef(societyId);
  societyRef.current = societyId;
  const detailRequestSequence = useRef(0);
  const [loadingDetail, setLoadingDetail] = useState(false);
  const [tab, setTab] = useState<AuditTab>("unrecorded");
  const [showCombinedExpenses, setShowCombinedExpenses] = useState(false);
  const [selectedRows, setSelectedRows] = useState<Map<number, ExpenseCandidate>>(new Map());
  const [activeVoucherId, setActiveVoucherId] = useState<number | null>(null);
  const [selectedExp, setSelectedExp] = useState<{
    id: number;
    month_key: string;
    label: string;
    voucherId?: number | null;
    originTab?: "matched" | "unmatched";
  } | null>(null);
  const [ocrMissing, setOcrMissing] = useState(false);
  const [busy, setBusy] = useState(false);
  const [lockedPdfs, setLockedPdfs] = useState<string[]>([]);
  const [pdfPw, setPdfPw] = useState<Record<string, string>>({});
  const [legacyPasswordCount, setLegacyPasswordCount] = useState(0);
  const [confirmPasswordRemoval, setConfirmPasswordRemoval] = useState(false);
  const [legacyPasswordError, setLegacyPasswordError] = useState("");
  const [removingPasswords, setRemovingPasswords] = useState(false);
  const [error, setError] = useState("");
  const [toast, setToast] = useState("");
  const [undoLink, setUndoLink] = useState<{
    expenseEntryId: number;
    voucherId: number;
    monthKey: string;
    verified: boolean;
  } | null>(null);
  const toastSequence = useRef(0);
  const [monthRailCollapsed, setMonthRailCollapsed] = useUiPref("month-rail-collapsed", false);
  const [tieOutCollapsed, setTieOutCollapsed] = useUiPref("month-tieout-collapsed", false);
  const [paneSplit, setPaneSplit] = useUiPref<PaneSplit>("pane-split", "60/40");

  useEffect(() => {
    function handleMonthShortcut(event: KeyboardEvent) {
      if (!event.altKey || !event.shiftKey || event.ctrlKey || event.metaKey || event.isComposing || busy) return;
      if (event.key !== "ArrowLeft" && event.key !== "ArrowRight") return;
      const target = event.target;
      if (target instanceof Element && target.closest('input, textarea, select, [contenteditable]:not([contenteditable="false"]), [role="textbox"]')) return;
      if (document.querySelector('[role="dialog"][aria-modal="true"], dialog[open]')) return;
      const index = months.findIndex((month) => month.month_key === activeMonth);
      if (index < 0) return;
      const next = index + (event.key === "ArrowRight" ? 1 : -1);
      if (next < 0 || next >= months.length) return;
      event.preventDefault();
      setActiveMonth(months[next].month_key);
    }

    window.addEventListener("keydown", handleMonthShortcut);
    return () => window.removeEventListener("keydown", handleMonthShortcut);
  }, [activeMonth, busy, months]);

  useEffect(() => {
    api.health().then((h) => setOcrMissing(h.ocr === "missing")).catch(() => undefined);
  }, [api]);

  useEffect(() => {
    let active = true;
    setLegacyPasswordCount(0);
    setConfirmPasswordRemoval(false);
    setLegacyPasswordError("");
    api.getLegacyPdfPasswords(societyId)
      .then(({ legacy_count }) => { if (active) setLegacyPasswordCount(legacy_count); })
      .catch((err: unknown) => {
        if (active) setLegacyPasswordError(err instanceof Error ? err.message : "Could not check saved PDF passwords.");
      });
    return () => { active = false; };
  }, [api, societyId]);

  async function removeLegacyPasswords() {
    setRemovingPasswords(true);
    setLegacyPasswordError("");
    try {
      await api.removeLegacyPdfPasswords(societyId);
      if (societyRef.current === societyId) {
        setLegacyPasswordCount(0);
        setConfirmPasswordRemoval(false);
        showToast("Saved PDF password records removed. Older backups are unchanged.");
      }
    } catch (err: unknown) {
      setLegacyPasswordError(err instanceof Error ? err.message : "Could not remove saved PDF passwords.");
    } finally {
      setRemovingPasswords(false);
    }
  }

  function showToast(
    msg: string,
    undo?: { expenseEntryId: number; voucherId: number; monthKey: string; verified: boolean }
  ) {
    const sequence = ++toastSequence.current;
    setToast(msg);
    setUndoLink(undo ?? null);
    setTimeout(() => {
      if (toastSequence.current === sequence) {
        setToast("");
        setUndoLink(null);
      }
    }, 4000);
  }

  async function loadMonths(resetActive = false) {
    try {
      const res = await api.listMonths(societyId);
      if (societyRef.current !== societyId) return;
      setMonths(res.months);
      if (resetActive || !activeMonth || !res.months.some((m) => m.month_key === activeMonth)) {
        setActiveMonth(res.months[0]?.month_key || "");
      }
    } catch (err: any) {
      if (societyRef.current === societyId) setError(err.message || "Failed to load audit months.");
    }
  }

  async function loadDetail(mk: string) {
    if (!mk) return;
    const requestSequence = ++detailRequestSequence.current;
    const isCurrent = () => societyRef.current === societyId && detailRequestSequence.current === requestSequence;
    setLoadingDetail(true);
    setError("");
    try {
      const d = await api.getMonthDetail(societyId, mk);
      if (!isCurrent()) return;
      setDetail(d);
      api
        .getFindingsSummary(societyId)
        .then((r) => {
          if (isCurrent()) setRecurring(r.areas.filter((a) => a.months >= 2));
        })
        .catch(() => {
          if (isCurrent()) setRecurring([]);
        });
    } catch (err: any) {
      if (isCurrent()) setError(err.message || `Failed to load data for ${formatMonthLabel(mk)}.`);
    } finally {
      if (isCurrent()) setLoadingDetail(false);
    }
  }

  // Reset all month-scoped state when switching societies (Fixes F1 & stale state)
  useEffect(() => {
    setDetail(null);
    setRecurring([]);
    setSelectedExp(null);
    setSelectedRows(new Map());
    setFyExpenses([]);
    setFyExpensesError("");
    setActiveMonth("");
    loadMonths(true);
  }, [societyId]);

  useEffect(() => {
    if (!detail || detail.month_key !== activeMonth) return;
    let active = true;
    api.listExpenses(societyId).then(({ expenses }) => {
      if (active) {
        setFyExpenses(expenses.filter((expense) => !expense.is_non_expense_transfer));
        setFyExpensesError("");
      }
    }).catch((err: unknown) => {
      if (active) {
        setFyExpenses([]);
        setFyExpensesError(err instanceof Error ? err.message : "Could not load payments from other months.");
      }
    });
    return () => { active = false; };
  }, [api, societyId, activeMonth, detail]);

  // Reconciliation can add or drop a receipt link; keep the selected payment's copy current
  useEffect(() => {
    if (!detail) return;
    const linked = buildExpenseCandidates(detail, formatInrFromPaise);
    setSelectedExp((current) => {
      if (!current) return current;
      const candidate = linked.find((c) => c.id === current.id);
      if (!candidate) return current;
      const voucherId = candidate.linkedVoucherId ?? null;
      return (current.voucherId ?? null) === voucherId ? current : { ...current, voucherId };
    });
  }, [detail]);

  // Reset selectedExp when switching months (Fixes F1 cross-month override bug!)
  useEffect(() => {
    setSelectedExp(null);
    setActiveVoucherId(null);
    if (activeMonth) loadDetail(activeMonth);
  }, [activeMonth, societyId]);

  async function handleReconcileMonth() {
    if (!activeMonth) return;
    const monthLabel = formatMonthLabel(activeMonth);
    setBusy(true);
    setError("");
    try {
      await api.reconcileMonth(societyId, activeMonth);
      await loadMonths();
      await loadDetail(activeMonth);
      showToast(`Reconciled ${monthLabel} using imported data.`);
    } catch (err: any) {
      setError(err.message || "Reconciliation failed.");
    } finally {
      setBusy(false);
    }
  }

  async function handleRefreshAndReconcileMonth(unlockPasswords: Record<string, string> = {}) {
    if (!activeMonth) return;
    const monthLabel = formatMonthLabel(activeMonth);
    setBusy(true);
    setError("");
    try {
      const imported = await api.importWorkspace(societyId, unlockPasswords);
      setLockedPdfs(imported.password_required_files ?? []);
      await api.reconcileMonth(societyId, activeMonth);
      await loadMonths();
      await loadDetail(activeMonth);
      showToast(`Refreshed workspace files and reconciled ${monthLabel}.`);

      const importWarnings = [
        ...(imported.warnings ?? []),
        imported.unmapped_bank_files?.length
          ? `${imported.unmapped_bank_files.length} bank file(s) need column mapping.`
          : "",
        imported.password_required_files?.length
          ? `${imported.password_required_files.length} PDF(s) in All Bills/ need a password.`
          : "",
        imported.unreadable_pdf_files?.length
          ? `${imported.unreadable_pdf_files.length} PDF(s) are damaged or unsupported.`
          : "",
        imported.skipped_unsupported_files
          ? `${imported.skipped_unsupported_files} unsupported bill file(s) were skipped.`
          : "",
      ].filter(Boolean);
      if (importWarnings.length > 0) {
        setError(`Some workspace files need attention: ${importWarnings.join(" ")}`);
      }
    } catch (err: any) {
      setError(err.message || "Could not refresh workspace files and reconcile this month.");
    } finally {
      setBusy(false);
    }
  }

  async function handleReconcileAll() {
    setBusy(true);
    setError("");
    try {
      const res = await api.reconcileAll(societyId);
      await loadMonths();
      if (activeMonth) await loadDetail(activeMonth);
      showToast(`Reconciled all ${res.months_reconciled.length} month(s).`);
    } catch (err: any) {
      setError(err.message || "Batch reconciliation failed.");
    } finally {
      setBusy(false);
    }
  }

  async function handleLinkVoucher(
    voucherId: number,
    target: { id: number; label: string; monthKey?: string } | null = selectedExp,
    verifyReceipt = true
  ) {
    if (!target || !activeMonth || (target === selectedExp && selectedExp?.month_key !== activeMonth)) {
      const message = "Selected expense does not belong to the active month. Please re-select.";
      setError(message);
      throw new Error(message);
    }
    setError("");
    try {
      await api.saveOverride(societyId, {
        month_key: target.monthKey || expenseCandidatesById.get(target.id)?.monthKey || activeMonth,
        target_type: "EXPENSE_VOUCHER",
        target_id: target.id,
        resolution_type: "VOUCHED",
        linked_id: voucherId,
        note: "Linked via Side-by-Side Receipt Viewer",
        verify_receipt: verifyReceipt,
        preserve_existing_receipt: !verifyReceipt,
      });
      if (societyRef.current === societyId) {
        setSelectedRows((current) => {
          const staged = current.get(target.id);
          if (!staged) return current;
          const next = new Map(current);
          next.set(target.id, { ...staged, linkedVoucherId: voucherId, linkSaved: true });
          return next;
        });
      }
      await loadMonths();
      await loadDetail(activeMonth);
      setSelectedExp((current) => current?.id === target.id ? { ...current, voucherId } : current);
      showToast(verifyReceipt ? `Linked receipt to ${target.label}.` : `Linked receipt to ${target.label}; review required.`);
    } catch (err: any) {
      setError(err.message || "Failed to link receipt.");
      throw err; // lets the viewer stay on this bill instead of advancing
    }
  }

  async function handleLinkSuggestion(voucherId: number, expense: ExpenseCandidate) {
    await handleLinkVoucher(voucherId, { id: expense.id, label: expense.label, monthKey: expense.monthKey });
  }

  async function handleLinkGroup(voucherId: number, expenses: ExpenseCandidate[]) {
    let linkedCount = 0;
    for (const exp of expenses) {
      try {
        await handleLinkVoucher(voucherId, { id: exp.id, label: exp.label, monthKey: exp.monthKey }, false);
      } catch (linkError: unknown) {
        const reason = linkError instanceof Error ? linkError.message : "The link request failed.";
        setError(`Linked ${linkedCount} of ${expenses.length}. Failed on ${exp.label}: ${reason}`);
        return;
      }
      linkedCount += 1;
    }
  }

  async function handleCorrectVoucher(
    voucherId: number,
    patch: { amount_inr?: string; vendor?: string; date?: string }
  ) {
    setError("");
    try {
      await api.correctVoucher(societyId, voucherId, patch);
      await loadMonths();
      if (activeMonth) await loadDetail(activeMonth);
      showToast("Bill details saved and month re-reconciled.");
    } catch (err: any) {
      setError(err.message || "Failed to save bill details.");
      throw err;
    }
  }

  async function handleConfirmReceipt(expenseEntryId: number, voucherId: number) {
    setError("");
    try {
      await api.confirmReceiptReview(societyId, expenseEntryId, voucherId);
      if (activeMonth) await loadDetail(activeMonth);
      showToast("Receipt link verified.");
    } catch (err: any) {
      setError(err.message || "Failed to confirm the receipt.");
      throw err;
    }
  }

  async function handleRereadVoucher(voucherId: number) {
    setError("");
    try {
      const { outcome } = await api.rereadVoucher(societyId, voucherId);
      if (activeMonth) await loadDetail(activeMonth);
      if (outcome === "ocr_unavailable") {
        setError("OCR is unavailable. The saved receipt details have not changed.");
      } else if (outcome === "ambiguous") {
        setError("OCR could not determine a reliable total. Review the receipt and correct it manually.");
      } else if (outcome === "manual_preserved") {
        showToast("Manual receipt details were preserved.");
      } else {
        showToast("OCR re-read complete. Check the estimated details.");
      }
    } catch (err: unknown) {
      setError(err instanceof Error ? err.message : "Failed to re-read the receipt.");
    }
  }

  async function handleResolveDebit(
    bankTxnId: number,
    resolutionType: string,
    note: string,
    linkedId?: number
  ) {
    if (!activeMonth) return;
    await api.saveOverride(societyId, {
      month_key: activeMonth,
      target_type: "BANK_TXN",
      target_id: bankTxnId,
      resolution_type: resolutionType,
      linked_id: linkedId,
      note,
    });
    await loadMonths();
    await loadDetail(activeMonth);
    showToast("Auditor override saved.");
  }

  async function handleRevertOverride(overrideId: number) {
    setError("");
    try {
      await api.revertOverride(societyId, overrideId);
      await loadMonths();
      if (activeMonth) await loadDetail(activeMonth);
      showToast("Override reverted and month re-reconciled.");
    } catch (err: any) {
      setError(err.message || "Failed to revert override.");
    }
  }

  async function handleUnlinkVoucher(
    expenseEntryId: number,
    voucherId?: number,
    monthKey = activeMonth
  ) {
    setError("");
    const priorRow = [...(detail?.matched ?? []), ...(detail?.unmatched_expenses ?? [])].find(
      (row: any) => (row.expense_entry_id ?? row.id) === expenseEntryId && row.voucher_id === voucherId
    );
    try {
      await api.unlinkVoucher(societyId, expenseEntryId);
      // A staged copy must be linked again, not skipped as already saved
      setSelectedRows((current) => {
        const staged = current.get(expenseEntryId);
        if (!staged) return current;
        return new Map(current).set(expenseEntryId, { ...staged, linkedVoucherId: undefined, linkSaved: false });
      });
      await loadMonths();
      if (monthKey) await loadDetail(monthKey);
      setSelectedExp((current) => current?.id === expenseEntryId ? { ...current, voucherId: null } : current);
      showToast(
        "Receipt unlinked.",
        voucherId && monthKey
          ? { expenseEntryId, voucherId, monthKey, verified: priorRow?.receipt_review_status === "verified" }
          : undefined
      );
    } catch (err: any) {
      setError(err.message || "Failed to unlink receipt.");
    }
  }

  async function handleUndoUnlink() {
    if (!undoLink) return;
    const link = undoLink;
    setUndoLink(null);
    setError("");
    try {
      await api.saveOverride(societyId, {
        month_key: link.monthKey,
        target_type: "EXPENSE_VOUCHER",
        target_id: link.expenseEntryId,
        resolution_type: "VOUCHED",
        linked_id: link.voucherId,
        verify_receipt: link.verified,
        note: "Restored with Undo after unlinking receipt",
      });
      await loadMonths();
      await loadDetail(link.monthKey);
      setSelectedExp((current) =>
        current?.id === link.expenseEntryId ? { ...current, voucherId: link.voucherId } : current
      );
      showToast("Receipt link restored.");
    } catch (err: any) {
      setError(err.message || "Failed to restore receipt link.");
    }
  }

  async function handleToggleAccountFund(accountId: number, currentFund: string) {
    const nextFund = currentFund === "CORPUS" ? "OPERATING" : "CORPUS";
    if (!window.confirm(`Switch this account from ${currentFund} to ${nextFund}?`)) return;
    setError("");
    try {
      await api.updateAccountFundType(societyId, accountId, nextFund);
      await loadMonths();
      if (activeMonth) await loadDetail(activeMonth);
      showToast(`Account switched to ${nextFund} and Fund Separation controls refreshed.`);
    } catch (err: any) {
      setError(err.message || "Failed to update account fund type.");
    }
  }

  const showReceiptPane =
    showCombinedExpenses || tab === "matched" || tab === "unmatched";
  const detailCurrent = detail?.month_key === activeMonth;
  const expenseCandidates = detailCurrent
    ? buildExpenseCandidates(detail, formatInrFromPaise)
    : [];
  const expenseCandidatesById = new Map(expenseCandidates.map((candidate) => [candidate.id, candidate]));
  const fyExpenseCandidates = buildExpenseCandidates(
    { unmatched_expenses: fyExpenses },
    formatInrFromPaise
  );
  const suggestionCandidates = [...new Map(
    [...fyExpenseCandidates, ...expenseCandidates].map((candidate) => [candidate.id, candidate])
  ).values()];
  const selectedExpenseIds = new Set(selectedRows.keys());
  const stagedRows = [...selectedRows.values()];
  const unrecordedPaise = detail
    ? detail.unrecorded_debits.reduce((s: number, d: any) => s + (d.debit_paise || 0), 0)
    : 0;

  function toggleStagedExpense(expenseId: number) {
    const candidate = expenseCandidatesById.get(expenseId);
    if (!candidate) return;
    setSelectedRows((current) => {
      const next = new Map(current);
      if (next.has(expenseId)) next.delete(expenseId);
      else next.set(expenseId, candidate);
      return next;
    });
  }

  function clearStagedExpenses() {
    setSelectedRows(new Map());
  }

  return (
    <div className="audit-workbench flex flex-col md:flex-row min-h-[calc(100vh-56px)]">
      {/* Responsive Left Month Rail */}
      <aside
        aria-label="Audit months"
        className={`audit-rail w-full ${monthRailCollapsed ? "md:w-11" : "md:w-64"} border-b md:border-b-0 md:border-r border-slate-200 flex flex-col shrink-0`}
      >
        <Collapsible
          label="Audit months"
          collapsed={monthRailCollapsed}
          onToggle={() => setMonthRailCollapsed(!monthRailCollapsed)}
          className="flex h-full flex-col overflow-hidden"
        >
          <>
            <div className="px-3 pb-3 border-b border-slate-200 flex items-center justify-end">
              <ProcessingButton
                type="button"
                disabled={busy || months.length === 0}
                onClick={handleReconcileAll}
                pendingLabel="Reconciling all months..."
                className="text-xs font-semibold text-blue-700 hover:underline disabled:opacity-50"
              >
                Reconcile All
              </ProcessingButton>
            </div>

        <div className="flex-1 overflow-y-auto p-2 space-y-1 max-h-60 md:max-h-none">
          {months.length === 0 && (
            <div className="p-3 text-xs text-slate-600">
              No monthly data loaded yet. Import statements in Workspace first.
            </div>
          )}
          {months.map((m) => {
            const isActive = activeMonth === m.month_key;
            const badgeText = !m.reconciled
              ? "Not Reconciled"
              : m.unrecorded_count > 0
              ? `${m.unrecorded_count} gaps`
              : m.findings_count > 0
              ? `${m.findings_count} controls`
              : "Reconciled";
            const badgeCls = !m.reconciled
              ? "bg-slate-200 text-slate-800"
              : m.unrecorded_count > 0
              ? "bg-rose-100 text-rose-900"
              : m.findings_count > 0
              ? "bg-amber-100 text-amber-900"
              : "bg-emerald-100 text-emerald-900";
            return (
              <button
                key={m.month_key}
                type="button"
                aria-current={isActive ? "page" : undefined}
                onClick={() => setActiveMonth(m.month_key)}
                className={`w-full text-left px-3 py-3 rounded-lg text-xs flex items-center justify-between gap-2 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-blue-600 ${
                  isActive
                    ? "bg-indigo-700 text-white font-semibold shadow-sm"
                    : "hover:bg-white/70 text-slate-800"
                }`}
              >
                <div>
                  <div>{formatMonthLabel(m.month_key)}</div>
                  {m.unrecorded_paise > 0 && (
                    <div
                      className={`text-xs tabular-nums ${
                        isActive ? "text-white" : "text-rose-700"
                      }`}
                    >
                      {formatInrFromPaise(m.unrecorded_paise)} at risk
                    </div>
                  )}
                </div>
                <span className={`px-2 py-0.5 rounded text-xs font-medium shrink-0 ${badgeCls}`}>
                  {badgeText}
                </span>
              </button>
            );
          })}
        </div>

        <div className="p-3 border-t border-slate-200">
          <p className="mb-2 text-xs leading-relaxed text-slate-600">
            Reconciled means no listed bank gaps or control findings; it does not confirm bank statements are present.
            Review unmatched expenses and receipts separately.
          </p>
          <button
            type="button"
            disabled={months.length === 0}
            onClick={() => onGoExport(months.map((m) => m.month_key))}
            className="w-full py-2 rounded-lg border border-slate-300 bg-white/80 text-slate-800 text-xs font-semibold hover:bg-white disabled:opacity-50"
          >
            Stitch & Export Audit Pack →
          </button>
        </div>
          </>
        </Collapsible>
      </aside>

      {/* Main Workbench */}
      <main className="flex-1 min-w-0 overflow-y-auto p-4 lg:p-6 space-y-5">
        <div className="flex flex-col items-start gap-4">
          <div className="min-w-0">
            <h1 className="text-2xl font-semibold tracking-tight text-slate-900">
              {activeMonth ? formatMonthLabel(activeMonth) : "Monthly Audit"}
            </h1>
            <p className="mt-1 text-xs leading-relaxed text-slate-600">
              Deterministic Bank ↔ Expense Tracker reconciliation & human-auditor receipt vouching
            </p>
            <p className="mt-1 text-xs text-slate-600">Switch months: Alt + Shift + ←/→ (Option on Mac)</p>
          </div>
          <div className="flex flex-col items-start gap-1.5">
            <div className="flex flex-wrap items-center gap-2">
              <ProcessingButton
                type="button"
                onClick={() => handleRefreshAndReconcileMonth()}
                pendingLabel="Refreshing & reconciling..."
                disabled={busy || !activeMonth}
                className="inline-flex min-h-8 items-center gap-1.5 px-4 py-2 rounded-lg bg-blue-700 text-white text-xs font-semibold transition-colors duration-150 hover:bg-blue-800 disabled:opacity-50 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-blue-600"
              >
                <RefreshCw className="w-4 h-4" aria-hidden="true" />
                Refresh &amp; Reconcile {formatMonthLabel(activeMonth)}
              </ProcessingButton>
              <ProcessingButton
                type="button"
                onClick={handleReconcileMonth}
                pendingLabel="Reconciling imported data..."
                disabled={busy || !activeMonth}
                className="px-3 py-2 rounded-lg border border-slate-300 bg-white text-xs font-semibold text-slate-700 hover:bg-slate-50 disabled:opacity-50 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-blue-600"
              >
                Reconcile Imported Data
              </ProcessingButton>
              <HelpTip
                align="right"
                side="bottom"
                label="Refresh files and reconcile one month"
                text="Refresh & Reconcile scans all workspace files and reruns the selected month's main reconciliation. Cross-month matches and controls are also refreshed and can change other months. Reconcile Imported Data skips the file scan but has the same cross-month effects. With Pick Files Directly, refresh sources from Workspace first. Reconcile All reruns every month's main reconciliation. Saved overrides and receipt links are preserved."
              />
            </div>
            <p className="text-xs leading-relaxed text-slate-600">
              Refresh scans all workspace files; cross-month matches and controls may update other months. App-logged expenses stay intact.
            </p>
            <p className="text-xs text-slate-600">
              Add new bank statements to <code className="rounded bg-slate-100 px-1 py-0.5">statements/</code> before refreshing.
            </p>
          </div>
        </div>

        {error && (
          <div role="alert" className="p-3 rounded-lg bg-rose-50 border border-rose-200 text-rose-800 text-xs font-medium">
            {error}
          </div>
        )}
        {legacyPasswordError && (
          <div role="alert" className="rounded-lg border border-rose-200 bg-rose-50 p-3 text-xs text-rose-800">
            {legacyPasswordError}
          </div>
        )}
        {legacyPasswordCount > 0 && (
          <section aria-label="Saved PDF password warning" className="space-y-2 rounded-lg border border-amber-300 bg-amber-50 p-3 text-xs text-amber-950">
            <p>This audit has {legacyPasswordCount} legacy PDF password(s) stored in plaintext. New Drive backups omit them; older backups may still contain them.</p>
            {confirmPasswordRemoval ? (
              <div className="flex flex-wrap gap-2">
                <ProcessingButton type="button" disabled={removingPasswords} onClick={removeLegacyPasswords} pendingLabel="Removing saved passwords..." className="rounded border border-amber-800 px-3 py-1 font-semibold disabled:opacity-50">Confirm removal</ProcessingButton>
                <button type="button" disabled={removingPasswords} onClick={() => setConfirmPasswordRemoval(false)} className="rounded border border-slate-400 px-3 py-1">Cancel</button>
              </div>
            ) : (
              <button type="button" onClick={() => setConfirmPasswordRemoval(true)} className="rounded border border-amber-800 px-3 py-1 font-semibold">Remove saved PDF passwords</button>
            )}
          </section>
        )}
        {toast && (
          <div role="status" aria-live="polite" className="flex items-center justify-between gap-3 p-3 rounded-lg bg-emerald-50 border border-emerald-200 text-emerald-900 text-xs font-medium">
            <span>{toast}</span>
            {undoLink && (
              <ProcessingButton
                type="button"
                onClick={handleUndoUnlink}
                pendingLabel="Restoring receipt link..."
                className="shrink-0 rounded border border-emerald-700 px-2.5 py-1 font-semibold text-emerald-900 hover:bg-emerald-100 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-blue-600"
              >
                Undo
              </ProcessingButton>
            )}
          </div>
        )}

        {/* Account Tie-Out Strip (Monthly outflows + real verification badge — F20) */}
        {detailCurrent && detail && (
          <Collapsible
            label="Bank tie-out"
            collapsed={tieOutCollapsed}
            onToggle={() => setTieOutCollapsed(!tieOutCollapsed)}
            collapsedContent={
              <div className="px-3 py-2 text-xs font-semibold text-emerald-800">
                {detail.accounts.every((account: any) => account.balance_verified)
                  ? "Verified ₹0.00"
                  : "Some account balances are unverified"}
                {" · "}{detail.accounts.length} account(s)
              </div>
            }
            className="audit-summary rounded-xl border border-slate-200 bg-white/70"
          >
          <div className="grid grid-cols-[repeat(auto-fit,minmax(min(100%,220px),1fr))] gap-3 px-3 pb-3">
            {detail.accounts.map((a: any) => (
              <div
                key={a.id}
                role="group"
                aria-label={`${a.bank_name ? `${a.bank_name} · ` : ""}${a.fund_type} (${a.account_no})`}
                className="min-w-0 rounded-xl border border-slate-200 bg-white px-4 py-3 space-y-2"
              >
                <div className="flex flex-wrap items-start justify-between text-xs gap-2">
                  <span className="min-w-0 break-words font-bold text-slate-800">
                    {a.bank_name ? `${a.bank_name} · ` : ""}
                    {a.fund_type} ({a.account_no})
                  </span>
                  {a.balance_verified ? (
                    <span className="inline-flex items-center gap-1 text-emerald-800 font-semibold">
                      <CheckCircle2 className="w-3.5 h-3.5" aria-hidden="true" /> Verified ₹0.00
                      <HelpTip
                        align="right"
                        label="What Verified ₹0.00 means"
                        text="Every single row in this bank statement was mathematically checked (Opening + Credits − Debits = Closing) with 0 paise variance."
                      />
                    </span>
                  ) : (
                    <span className="inline-flex items-center gap-1 text-rose-800 font-semibold">
                      <AlertTriangle className="w-3.5 h-3.5" aria-hidden="true" /> Unverified
                    </span>
                  )}
                </div>
                <div className="text-base font-bold tabular-nums text-slate-900">
                  Outflows: {formatInrFromPaise(a.month_debits_paise || 0)}
                </div>
                <div className="flex flex-wrap items-center justify-between gap-2 text-xs text-slate-600 tabular-nums">
                  <span>Inflows: {formatInrFromPaise(a.month_credits_paise || 0)}</span>
                  <ProcessingButton
                    type="button"
                    disabled={busy}
                    onClick={() => handleToggleAccountFund(a.id, a.fund_type)}
                    pendingLabel="Updating account fund..."
                    title="Switch between Operating and Corpus fund to re-check Fund Separation controls"
                    className="px-2 py-0.5 rounded border border-slate-300 bg-slate-50 text-[11px] font-medium text-slate-700 hover:bg-slate-100 disabled:opacity-50"
                  >
                    Switch to {a.fund_type === "CORPUS" ? "Operating" : "Corpus"}
                  </ProcessingButton>
                </div>
              </div>
            ))}

            <div className="rounded-xl border border-slate-200 bg-white px-4 py-3 space-y-2">
              <div className="text-xs font-bold text-slate-800">Month Exceptions</div>
              <div
                className={`text-base font-bold tabular-nums ${
                  detail.unrecorded_debits.length > 0 ? "text-rose-800" : "text-emerald-800"
                }`}
              >
                {detail.unrecorded_debits.length} Unrecorded ({formatInrFromPaise(unrecordedPaise)})
              </div>
              <div className="text-xs text-slate-600 tabular-nums">
                {detail.findings.length} control finding(s) · {detail.vouchers.length} receipt(s)
              </div>
            </div>
          </div>
          </Collapsible>
        )}

        {/* Accessible Tab Bar (Fixes F16, F18) */}
        {lockedPdfs.length > 0 && (
          <form
            role="alert"
            aria-label="Unlock password-protected PDFs"
            className="mb-3 rounded-lg border border-amber-300 bg-amber-50 p-3 text-xs text-amber-900 space-y-2"
            onSubmit={(e) => {
              e.preventDefault();
              const entered = Object.fromEntries(
                Object.entries(pdfPw).filter(([, v]) => v.trim())
              );
              setPdfPw({});
              void handleRefreshAndReconcileMonth(entered);
            }}
          >
            <p className="font-semibold">
              {lockedPdfs.length} PDF(s) are password-protected (card statements are needed to match Credit Card
              rows). Passwords are held only for this app session and must be re-entered after restart.
            </p>
            {lockedPdfs.map((fp, idx) => (
              <div key={fp} className="flex flex-wrap items-center gap-2">
                <label htmlFor={`locked-pw-${idx}`} title={fp} className="font-mono min-w-[240px] break-all">
                  {fp.split(/[\\/]/).slice(-2).join("/")}
                </label>
                <input
                  id={`locked-pw-${idx}`}
                  type="password"
                  autoComplete="off"
                  placeholder="PDF password"
                  value={pdfPw[fp] || ""}
                  onChange={(e) => setPdfPw((p) => ({ ...p, [fp]: e.target.value }))}
                  className="px-2.5 py-1.5 border border-slate-300 rounded-lg bg-white flex-1 min-w-[160px]"
                />
              </div>
            ))}
            <ProcessingButton
              type="submit"
              busy={busy}
              pendingLabel="Unlocking & reconciling..."
              disabled={busy || !Object.values(pdfPw).some((v) => v.trim())}
              className="px-3 py-1.5 rounded-lg bg-amber-600 text-white font-semibold disabled:opacity-50"
            >
              Unlock &amp; re-reconcile
            </ProcessingButton>
          </form>
        )}
        {ocrMissing && (
          <div
            role="status"
            className="flex items-start gap-2 rounded-lg border border-amber-300 bg-amber-50 px-3 py-2 text-xs text-amber-900"
          >
            <AlertTriangle className="w-4 h-4 shrink-0 mt-0.5" aria-hidden="true" />
            <span>
              <strong>Photo reading (OCR) is not installed in this copy of the app.</strong> Bill photos
              will not be read automatically. You can still link bills by hand, or type the amount in the
              receipt panel&apos;s &quot;Read text&quot; section.
            </span>
          </div>
        )}
        <div role="tablist" aria-label="Audit views" className="flex flex-wrap items-center gap-1 border-b border-slate-200 pb-2">
          {(
            [
              [
                "unrecorded",
                `Unrecorded Bank Debits (${detail?.unrecorded_debits.length ?? 0})`,
                "Money left the society bank account, but no matching row was found in the Expense Tracker. Enter it in Tab 2 or click Resolve.",
              ],
              [
                "unmatched",
                `Unmatched Register (${detail?.unmatched_expenses.length ?? 0})`,
                "Expenses recorded in your sheet that did not match a bank debit this month (e.g., cash spend, credit card swipe, or timing difference).",
              ],
              [
                "matched",
                `Matched & Vouching (${groupSplitMatches(detail?.matched ?? []).length})`,
                "Bank outflows matched to Expense Tracker rows. Attach one bill to split payments, then inspect it in the side-by-side or full-window viewer.",
              ],
              [
                "bridges",
                "Credit Card, Cash & TDS",
                "Indian RWA statutory reconciliation bridges: Corporate Credit Card cut-off, Petty Cash imprest roll-forward, and TDS deducted vs challans.",
              ],
              [
                "controls",
                `Audit Controls (${detail?.findings.length ?? 0})`,
                "Automated Indian RWA statutory checks: Corpus vs Operating fund separation, MC approval threshold (≥ ₹25,000), and unrecorded gaps.",
              ],
            ] as const
          ).map(([key, label, hint], idx, allTabs) => (
            <button
              key={key}
              id={`audit-tab-${key}`}
              type="button"
              role="tab"
              title={hint}
              aria-selected={tab === key}
              aria-controls={`audit-panel-${key}`}
              tabIndex={tab === key ? 0 : -1}
              onClick={() => {
                setTab(key);
                if (key !== "matched" && key !== "unmatched") setShowCombinedExpenses(false);
              }}
              onKeyDown={(event) => {
                if (event.altKey || event.shiftKey || event.ctrlKey || event.metaKey) return;
                let nextIdx: number | null = null;
                if (event.key === "ArrowRight") nextIdx = (idx + 1) % allTabs.length;
                else if (event.key === "ArrowLeft") nextIdx = (idx - 1 + allTabs.length) % allTabs.length;
                else if (event.key === "Home") nextIdx = 0;
                else if (event.key === "End") nextIdx = allTabs.length - 1;
                if (nextIdx === null) return;
                event.preventDefault();
                const nextKey = allTabs[nextIdx][0];
                setTab(nextKey);
                if (nextKey !== "matched" && nextKey !== "unmatched") setShowCombinedExpenses(false);
                document.getElementById(`audit-tab-${nextKey}`)?.focus();
              }}
              className={`min-h-8 px-3 py-1.5 rounded-lg text-xs font-semibold focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-blue-600 ${
                tab === key
                  ? "bg-white text-blue-800 shadow-sm ring-1 ring-slate-200"
                  : "text-slate-700 hover:bg-white/80"
              }`}
            >
              {label}
            </button>
          ))}
          <label className="inline-flex items-center gap-1.5 px-2 text-xs text-slate-700">
            <input
              type="checkbox"
              checked={showCombinedExpenses}
              onChange={(event) => {
                setShowCombinedExpenses(event.target.checked);
                if (event.target.checked) setTab("unmatched");
              }}
              className="rounded border-slate-300"
            />
            Show Matched + Unmatched together
          </label>
          <HelpTip
            align="right"
            label="How the 5 Monthly Audit tabs work"
            text="Start with Unrecorded Bank Debits to catch missing expenses, review Matched & Vouching to attach one bill to multiple split payments using the zoomable full-window inspector, verify Credit Card/Cash/TDS bridges, and resolve Audit Controls before exporting."
          />
        </div>

        {showReceiptPane && (
          <div className="flex flex-wrap items-center gap-2">
            <span className="text-xs font-semibold text-slate-700">View layout</span>
            <div
              role="group"
              aria-label="Workbench pane split"
              className="flex flex-wrap gap-1 rounded-lg border border-slate-200 bg-white p-1"
            >
              {PANE_SPLIT_OPTIONS.map(({ id: split, label, title }) => (
                <button
                  key={split}
                  type="button"
                  title={title}
                  aria-pressed={paneSplit === split}
                  onClick={() => setPaneSplit(split)}
                  className={`rounded-md px-2.5 py-1.5 text-xs font-semibold focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-blue-600 ${
                    paneSplit === split ? "bg-indigo-700 text-white" : "text-slate-700 hover:bg-slate-100"
                  }`}
                >
                  {label}
                </button>
              ))}
            </div>
          </div>
        )}

        {selectedExp?.originTab && (tab !== selectedExp.originTab || showCombinedExpenses) && (
          <div className="flex items-center gap-2 rounded-lg border border-blue-200 bg-blue-50 px-3 py-2 text-xs text-blue-900">
            <span>
              Linking from: {selectedExp.originTab === "matched" ? "Matched" : "Unmatched"}
            </span>
            <button
              type="button"
              onClick={() => setSelectedExp(null)}
              className="font-semibold underline focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-blue-600 rounded"
            >
              Clear
            </button>
          </div>
        )}

        {fyExpensesError && (
          <div role="alert" className="rounded border border-amber-300 bg-amber-50 px-3 py-2 text-xs text-amber-900">
            Could not load payments from other months: {fyExpensesError}
          </div>
        )}
        {detailCurrent && stagedRows.length > 0 && (
          <StagingTray
            rows={stagedRows}
            activeVoucherId={activeVoucherId}
            onClear={clearStagedExpenses}
            onLinkVoucher={(voucherId, candidate) =>
              handleLinkVoucher(voucherId, { id: candidate.id, label: candidate.label, monthKey: candidate.monthKey }, false)
            }
          />
        )}

        {loadingDetail && !detailCurrent && (
          <div role="status" className="p-8 text-center text-xs text-slate-600 bg-white border border-slate-200 rounded-xl">
            Loading {formatMonthLabel(activeMonth)} audit records...
          </div>
        )}

        {detailCurrent && detail && (
          <div
            id={`audit-panel-${tab}`}
            role="tabpanel"
            aria-labelledby={`audit-tab-${tab}`}
            className={
              showReceiptPane
                ? `grid grid-cols-1 gap-5 ${PANE_SPLIT_CLASSES[paneSplit]}`
                : ""
            }
          >
            <div className={`${showReceiptPane ? "min-w-0" : "w-full"} ${showReceiptPane && paneSplit === "0/100" ? "hidden" : ""}`}>
              {tab === "bridges" ? (
                <div className="space-y-5">
                  <CardReconciliation api={api} societyId={societyId} monthKey={activeMonth}
                    onChanged={async () => { await loadMonths(); await loadDetail(activeMonth); }} />
                  <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
                  <div className="bg-white border border-slate-200 rounded-xl p-5 space-y-2 text-xs">
                    <h3 className="font-bold text-slate-900 text-sm">Petty Cash Imprest</h3>
                    <div className="flex justify-between">
                      <span className="text-slate-600">Opening Balance</span>
                      <span className="tabular-nums">
                        {formatInrFromPaise(detail.bridges?.petty_cash_opening_paise || 0)}
                      </span>
                    </div>
                    <div className="flex justify-between">
                      <span className="text-slate-600">+ Bank Cash Withdrawals</span>
                      <span className="tabular-nums">
                        {formatInrFromPaise(detail.bridges?.petty_cash_withdrawals_paise || 0)}
                      </span>
                    </div>
                    <div className="flex justify-between">
                      <span className="text-slate-600">− Cash Register Expenses</span>
                      <span className="tabular-nums">
                        {formatInrFromPaise(detail.bridges?.petty_cash_expenses_paise || 0)}
                      </span>
                    </div>
                    <div className="flex justify-between pt-2 border-t border-slate-100">
                      <span className="font-semibold text-slate-800">Closing Imprest</span>
                      <span className="font-bold tabular-nums text-emerald-800">
                        {formatInrFromPaise(detail.bridges?.petty_cash_closing_paise || 0)}
                      </span>
                    </div>
                  </div>

                  <div className="bg-white border border-slate-200 rounded-xl p-5 space-y-2 text-xs">
                    <h3 className="font-bold text-slate-900 text-sm">Statutory TDS Summary</h3>
                    <div className="flex justify-between">
                      <span className="text-slate-600">TDS Deducted on Vendor Bills</span>
                      <span className="font-semibold tabular-nums">
                        {formatInrFromPaise(detail.bridges?.tds_deducted_paise || 0)}
                      </span>
                    </div>
                    <div className="flex justify-between">
                      <span className="text-slate-600">NSDL / Govt Challans Paid</span>
                      <span className="font-semibold tabular-nums">
                        {formatInrFromPaise(detail.bridges?.tds_challans_paise || 0)}
                      </span>
                    </div>
                    <p className="text-slate-600 pt-2 border-t border-slate-100">
                      Matches contractor net-of-TDS debits (1% / 2% / 10%) under Sec 194C & 194J.
                    </p>
                  </div>
                  </div>
                </div>
              ) : tab === "controls" ? (
                <div className="bg-white border border-slate-200 rounded-xl divide-y divide-slate-100">
                  {recurring.length > 0 && (
                    <div className="p-4 bg-slate-50 text-xs space-y-1">
                      <div className="font-semibold text-slate-900">Recurring across months</div>
                      {recurring.map((a) => (
                        <div key={a.area} className="flex flex-wrap items-center gap-2 text-slate-700">
                          <span className={`px-1.5 py-0.5 rounded border font-semibold ${severityStyle(a.severity)}`}>
                            {a.severity}
                          </span>
                          <span>{a.area}</span>
                          <span className="font-semibold">{a.months} months</span>
                          <span className="tabular-nums">{formatInrFromPaise(a.total_impact_paise)}</span>
                        </div>
                      ))}
                    </div>
                  )}
                  {sortFindings(detail.findings).map((f: any) => (
                    <div key={f.id} className="p-4 flex items-start gap-3">
                      <AlertTriangle className="w-4 h-4 text-amber-700 shrink-0 mt-0.5" aria-hidden="true" />
                      <div className="text-xs space-y-1">
                        <div className="font-semibold text-slate-900 flex flex-wrap items-center gap-2">
                          <span className={`px-1.5 py-0.5 rounded border ${severityStyle(f.severity)}`}>
                            {f.severity}
                          </span>
                          <span>{f.area} —</span>
                          <span className="tabular-nums">{formatInrFromPaise(f.impact_paise)}</span>
                        </div>
                        <div className="text-slate-800">{f.finding}</div>
                        <div className="text-slate-600 font-mono">{f.evidence}</div>
                        {f.remediation && (
                          <div className="text-slate-800">
                            <span className="font-semibold">How to fix: </span>
                            {f.remediation}
                          </div>
                        )}
                        {f.target_tab && (
                          <button
                            type="button"
                            onClick={() => {
                              if (f.target_tab === "combined") {
                                setShowCombinedExpenses(true);
                                setTab("unmatched");
                              } else {
                                setTab(f.target_tab);
                              }
                            }}
                            className="mt-1 px-2 py-1 rounded border border-slate-300 bg-white text-slate-800 font-semibold hover:bg-slate-100"
                          >
                            {f.target_tab === "combined" ? "Show matched and unmatched rows" : `Go to ${f.target_tab} tab`}
                          </button>
                        )}
                      </div>
                    </div>
                  ))}
                  {detail.findings.length === 0 && (
                    <div className="p-8 text-center text-xs text-slate-600">
                      No open control findings for {formatMonthLabel(activeMonth)}.
                    </div>
                  )}
                </div>
              ) : showCombinedExpenses ? (
                <div className="space-y-4">
                  <ExceptionTable
                    title={`Unmatched Expense Tracker — ${formatMonthLabel(activeMonth)}`}
                    kind="unmatched"
                    rows={detail.unmatched_expenses}
                    unmatchedExpensesPool={detail.unmatched_expenses}
                    selectedExpenseId={selectedExp?.id ?? null}
                    selectedExpenseIds={selectedExpenseIds}
                    onToggleStagedExpense={toggleStagedExpense}
                    onSelectExpense={(id, label, voucherId) =>
                      setSelectedExp({ id, month_key: activeMonth, label, voucherId, originTab: "unmatched" })
                    }
                    onUnlinkVoucher={handleUnlinkVoucher}
                  />
                  <ExceptionTable
                    title={`Matched Ledger & Receipt Vouching — ${formatMonthLabel(activeMonth)}`}
                    kind="matched"
                    rows={detail.matched}
                    unmatchedExpensesPool={detail.unmatched_expenses}
                    selectedExpenseId={selectedExp?.id ?? null}
                    selectedExpenseIds={selectedExpenseIds}
                    onToggleStagedExpense={toggleStagedExpense}
                    onSelectExpense={(id, label, voucherId) =>
                      setSelectedExp({ id, month_key: activeMonth, label, voucherId, originTab: "matched" })
                    }
                    onResolveBankDebit={handleResolveDebit}
                    onRevertOverride={handleRevertOverride}
                    onUnlinkVoucher={handleUnlinkVoucher}
                  />
                </div>
              ) : (
                <ExceptionTable
                  title={
                    tab === "unrecorded"
                      ? `Unrecorded Bank Debits — ${formatMonthLabel(activeMonth)}`
                      : tab === "unmatched"
                      ? `Unmatched Expense Tracker — ${formatMonthLabel(activeMonth)}`
                      : `Matched Ledger & Receipt Vouching — ${formatMonthLabel(activeMonth)}`
                  }
                  kind={tab}
                  rows={
                    tab === "unrecorded"
                      ? detail.unrecorded_debits
                      : tab === "unmatched"
                      ? detail.unmatched_expenses
                      : detail.matched
                  }
                  unmatchedExpensesPool={detail.unmatched_expenses}
                  selectedExpenseId={selectedExp?.id ?? null}
                  selectedExpenseIds={selectedExpenseIds}
                  onToggleStagedExpense={
                    tab === "matched" || tab === "unmatched" ? toggleStagedExpense : undefined
                  }
                  onSelectExpense={(id, label, voucherId) =>
                    setSelectedExp({
                      id,
                      month_key: activeMonth,
                      label,
                      voucherId,
                      originTab: tab === "matched" || tab === "unmatched" ? tab : undefined,
                    })
                  }
                  onResolveBankDebit={handleResolveDebit}
                  onRevertOverride={handleRevertOverride}
                  onUnlinkVoucher={handleUnlinkVoucher}
                />
              )}
            </div>

            {showReceiptPane && (
              <div
                className={`min-w-0 ${
                  paneSplit !== "stacked" && paneSplit !== "0/100"
                    ? "xl:sticky xl:top-4 xl:self-start"
                    : ""
                }`}
              >
                <ReceiptViewer
                  key={activeMonth}
                  api={api}
                  societyId={societyId}
                  vouchers={detail.vouchers}
                  focusVoucherId={selectedExp?.voucherId}
                  selectedExpense={selectedExp}
                  onLinkVoucher={(voucherId) => handleLinkVoucher(voucherId)}
                  onConfirmReceipt={handleConfirmReceipt}
                  onUnlinkVoucher={handleUnlinkVoucher}
                  onActiveVoucherChange={setActiveVoucherId}
                  expenseCandidates={suggestionCandidates}
                  onLinkSuggestion={handleLinkSuggestion}
                  onLinkGroup={handleLinkGroup}
                  onCorrectVoucher={handleCorrectVoucher}
                  onRereadVoucher={handleRereadVoucher}
                />
              </div>
            )}
          </div>
        )}
      </main>
    </div>
  );
};
