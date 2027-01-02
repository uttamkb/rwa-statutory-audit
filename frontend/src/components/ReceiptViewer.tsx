import React, { useEffect, useMemo, useRef, useState } from "react";
import { AuditApiClient, formatInrFromPaise, type VoucherAllocation } from "../api/client";
import { AlertTriangle, CheckCircle2, ChevronDown, ChevronLeft, ChevronRight, FileText, Link2, Save, ScanText, Sparkles } from "lucide-react";
import { HelpTip } from "./HelpTip";
import { moneyFigures, rankVouchersForExpense, suggestExpenses, suggestSplitGroups, type ExpenseCandidate } from "../lib/receiptMatch";
import { allocationLabel, allocationOf, tdsBridge } from "../lib/allocation";
import { ReceiptInspector } from "./ReceiptInspector";
import { Collapsible } from "./Collapsible";
import { useUiPref } from "../lib/useUiPref";
import { ProcessingButton } from "./ProcessingButton";

type VoucherPatch = { amount_inr?: string; vendor?: string; date?: string };

interface Props {
  api: AuditApiClient;
  societyId: number;
  vouchers: any[];
  focusVoucherId?: number | null;
  selectedExpense: { id: number; month_key: string; label: string; voucherId?: number | null } | null;
  onLinkVoucher: (voucherId: number) => Promise<void>;
  onConfirmReceipt?: (expenseEntryId: number, voucherId: number) => Promise<void>;
  onUnlinkVoucher?: (expenseEntryId: number, voucherId?: number) => Promise<void>;
  onActiveVoucherChange?: (voucherId: number | null) => void;
  /** Expense rows that still lack a receipt, used to suggest where an unlinked bill belongs. */
  expenseCandidates?: ExpenseCandidate[];
  onLinkSuggestion?: (voucherId: number, expense: ExpenseCandidate) => Promise<void>;
  onLinkGroup?: (voucherId: number, expenses: ExpenseCandidate[]) => Promise<void>;
  /** Save what a person read off the bill (amount / vendor / date). */
  onCorrectVoucher?: (voucherId: number, patch: VoucherPatch) => Promise<void>;
  onRereadVoucher?: (voucherId: number) => Promise<void>;
}

/** Loads a bill's picture only once its tile scrolls into the strip; a broken file falls back to an icon. */
const BillThumb: React.FC<{ src: string; rootRef: React.RefObject<HTMLElement | null> }> = ({ src, rootRef }) => {
  const box = useRef<HTMLDivElement>(null);
  const [show, setShow] = useState(false);
  const [broken, setBroken] = useState(false);
  useEffect(() => {
    const el = box.current;
    if (!el || show) return;
    if (typeof IntersectionObserver === "undefined") {
      setShow(true);
      return;
    }
    const io = new IntersectionObserver(
      (entries) => {
        if (entries.some((e) => e.isIntersecting)) {
          setShow(true);
          io.disconnect();
        }
      },
      { root: rootRef.current, rootMargin: "120px" }
    );
    io.observe(el);
    return () => io.disconnect();
  }, [show, rootRef]);
  return (
    <div ref={box} className="h-full w-full flex items-center justify-center">
      {broken ? (
        <FileText className="w-6 h-6 text-slate-400" aria-hidden="true" />
      ) : show ? (
        <img src={src} alt="" decoding="async" onError={() => setBroken(true)} className="h-full w-full object-cover" />
      ) : null}
    </div>
  );
};

export const ReceiptViewer: React.FC<Props> = ({
  api,
  societyId,
  vouchers,
  focusVoucherId,
  selectedExpense,
  onLinkVoucher,
  onConfirmReceipt,
  onUnlinkVoucher,
  onActiveVoucherChange,
  expenseCandidates = [],
  onLinkSuggestion,
  onLinkGroup,
  onCorrectVoucher,
  onRereadVoucher,
}) => {
  const [filterMode, setFilterMode] = useState<"all" | "unlinked" | "unparsed">("all");
  const [search, setSearch] = useState("");
  const [activeId, setActiveId] = useState<number | null>(vouchers[0]?.id ?? null);
  const [voucherScope, setVoucherScope] = useState<"month" | "fy">("month");
  const [fyVouchers, setFyVouchers] = useState<any[]>([]);
  const [fyLoading, setFyLoading] = useState(false);
  const [fyError, setFyError] = useState("");
  const [inspectorMode, setInspectorMode] = useState<"inline" | "window">("inline");
  const [linking, setLinking] = useState(false);
  const [keepBillOpen, setKeepBillOpen] = useState(false);
  const [textOpen, setTextOpen] = useUiPref<boolean | null>("receipt-read-text-open", null);
  const [suggestionsCollapsed, setSuggestionsCollapsed] = useUiPref(
    "receipt-suggestions-collapsed",
    false
  );
  const [thumbnailsCollapsed, setThumbnailsCollapsed] = useUiPref(
    "receipt-thumbnails-collapsed",
    false
  );
  const [linkingSuggestion, setLinkingSuggestion] = useState<number | null>(null);
  const [saving, setSaving] = useState(false);
  const [rereading, setRereading] = useState(false);
  const stripRef = useRef<HTMLDivElement>(null);
  const [editAmount, setEditAmount] = useState("");
  const [editVendor, setEditVendor] = useState("");
  const [editDate, setEditDate] = useState("");
  const displayVouchers = voucherScope === "fy" ? fyVouchers : vouchers;

  useEffect(() => {
    if (voucherScope === "fy") {
      let cancelled = false;
      setFyLoading(true);
      setFyError("");
      api
        .listFyVouchers(societyId)
        .then((items) => {
          if (!cancelled) setFyVouchers(items);
        })
        .catch((loadError: unknown) => {
          if (!cancelled) {
            setFyError(
              loadError instanceof Error ? loadError.message : "Could not load financial-year bills."
            );
          }
        })
        .finally(() => {
          if (!cancelled) setFyLoading(false);
        });
      return () => {
        cancelled = true;
      };
    }
  }, [api, societyId, voucherScope, vouchers]);

  useEffect(() => {
    if (focusVoucherId && displayVouchers.some((v) => v.id === focusVoucherId)) {
      setActiveId(focusVoucherId);
      setTextOpen(false);
      setThumbnailsCollapsed(true);
    }
  }, [focusVoucherId, displayVouchers]);

  const isUnparsed = (v: any) => !(v.ocr_amount_paise > 0);

  const visibleVouchers = displayVouchers.filter((v) => {
    if (filterMode === "unlinked" && v.is_linked) return false;
    if (filterMode === "unparsed" && !isUnparsed(v)) return false;
    if (search.trim()) {
      const q = search.toLowerCase();
      const hay = `${v.voucher_code} ${v.file_name} ${v.ocr_invoice_no || ""} ${v.ocr_vendor || ""} ${
        v.ocr_date || ""
      } ${v.ocr_amount_paise ? formatInrFromPaise(v.ocr_amount_paise) : ""} ${
        v.ocr_raw_text || ""
      }`.toLowerCase();
      if (!hay.includes(q)) return false;
    }
    return true;
  });

  const activeIdx = visibleVouchers.findIndex((v) => v.id === activeId);
  const active =
    (activeIdx >= 0 ? visibleVouchers[activeIdx] : visibleVouchers[0]) || null;
  const resolvedIdx = active ? visibleVouchers.findIndex((v) => v.id === active.id) : -1;

  const fileUrl = active ? api.voucherFileUrl(societyId, active.id) : "";
  const rawText: string = (active?.ocr_raw_text || "").trim();
  const activeUnparsed = active ? isUnparsed(active) : false;
  const activeAllocation = active ? allocationOf(active) : null;
  const activePayments: VoucherAllocation[] = active?.linked_expenses ?? [];
  const selectedPayment = activePayments.find((payment) => payment.expense_entry_id === selectedExpense?.id);
  // Auto-open the text for a bill we could not price: that text is how the user identifies it.
  const showText = textOpen ?? activeUnparsed;
  const unparsedCount = displayVouchers.filter(isUnparsed).length;

  useEffect(() => {
    onActiveVoucherChange?.(active?.id ?? null);
  }, [active?.id, onActiveVoucherChange]);

  const origAmount = active && active.ocr_amount_paise > 0 ? (active.ocr_amount_paise / 100).toFixed(2) : "";
  const origVendor: string = active?.ocr_vendor || "";
  const origDate: string = active?.ocr_date || "";
  const figures = useMemo(() => moneyFigures(rawText), [rawText]);
  const suggestions = useMemo(
    () => {
      if (!active || !onLinkSuggestion) return [];
      const all = suggestExpenses(
        active,
        expenseCandidates.filter((candidate) => !candidate.linkedVoucherId || candidate.linkedVoucherId === active.id)
      );
      // a bill that is already linked may still cover another payment to the same vendor
      return active.is_linked ? all.filter((sg) => sg.reasons.includes("Vendor name on bill")) : all;
    },
    [active, expenseCandidates, onLinkSuggestion]
  );
  const splitGroups = useMemo(
    () => (active && onLinkGroup ? suggestSplitGroups(active, expenseCandidates) : []),
    [active, expenseCandidates, onLinkGroup]
  );
  const [linkingGroup, setLinkingGroup] = useState(false);
  async function handleLinkGroup(expenses: ExpenseCandidate[]) {
    if (!active || !onLinkGroup) return;
    setLinkingGroup(true);
    try {
      await onLinkGroup(active.id, expenses);
    } finally {
      setLinkingGroup(false);
    }
  }
  const editPatch: VoucherPatch = {};
  if (editAmount.trim() !== origAmount) editPatch.amount_inr = editAmount.trim();
  if (editVendor.trim() !== origVendor) editPatch.vendor = editVendor.trim();
  if (editDate !== origDate) editPatch.date = editDate;
  const dirty = Object.keys(editPatch).length > 0 && !(editPatch.amount_inr === "" && Object.keys(editPatch).length === 1);

  // The edit form follows the bill on screen (and re-seeds after a save refreshes the data)
  useEffect(() => {
    setEditAmount(origAmount);
    setEditVendor(origVendor);
    setEditDate(origDate);
  }, [active?.id, origAmount, origVendor, origDate]);

  const NO_TEXT_REASON: Record<string, string> = {
    PASSWORD_REQUIRED: "This PDF is password-protected. Unlock it in the Workspace screen, then re-scan bills.",
    PDF_ERROR: "This PDF could not be read. Check whether it is damaged or open it in a system viewer.",
    VISUAL_ONLY: "No text could be read from this file. Open the image above and link it by eye.",
    UNREAD: "This bill has not been scanned yet. Run Scan Bills from the Workspace screen.",
  };

  function stepVoucher(delta: number) {
    if (visibleVouchers.length === 0) return;
    const next = (resolvedIdx + delta + visibleVouchers.length) % visibleVouchers.length;
    setActiveId(visibleVouchers[next].id);
    setTextOpen(null);
  }

  /** Next bill still waiting for a receipt link, after the current one (wraps), within the current filter. */
  function nextUnlinkedId(afterId: number): number | null {
    const at = visibleVouchers.findIndex((v) => v.id === afterId);
    for (let k = 1; k < visibleVouchers.length; k++) {
      const v = visibleVouchers[(at + k) % visibleVouchers.length];
      if (!v.is_linked && v.id !== afterId) return v.id;
    }
    return null;
  }

  function goTo(id: number | null) {
    if (id === null) return;
    setActiveId(id);
    setTextOpen(null);
  }

  // Expense-first: the likeliest bills for the selected expense, best first.
  const selectedCandidate = useMemo(
    () => (selectedExpense ? expenseCandidates.find((c) => c.id === selectedExpense.id) ?? null : null),
    [selectedExpense, expenseCandidates]
  );
  const linkedBillsForSelected = useMemo(
    () =>
      selectedCandidate
        ? displayVouchers.filter(
            (voucher) =>
              voucher.is_linked &&
              suggestExpenses(voucher, [selectedCandidate], 1).some((suggestion) =>
                suggestion.reasons.includes("Vendor name on bill")
              )
          )
        : [],
    [selectedCandidate, displayVouchers]
  );
  const likelyBills = useMemo(
    () => (selectedCandidate ? rankVouchersForExpense(selectedCandidate, displayVouchers) : []),
    [selectedCandidate, displayVouchers]
  );
  useEffect(() => {
    setKeepBillOpen(activeAllocation?.status === "partial");
  }, [active?.id, activeAllocation?.status]);
  // Runs on every click of "Attach Bill" (selectedExpense is a new object per click), not on bill refreshes.
  useEffect(() => {
    if (!selectedExpense) return;
    if (focusVoucherId) {
      // The expense already has a bill: make sure no leftover filter or search hides it.
      setFilterMode("all");
      setSearch("");
      return;
    }
    if (likelyBills.length > 0) {
      setFilterMode(likelyBills[0].shared ? "all" : "unlinked");
      setSearch("");
      goTo(likelyBills[0].voucher.id);
      return;
    }
    // Nothing ranked: never leave the previous expense's bill on screen under this expense's Link button.
    const firstUnlinked = displayVouchers.find((v) => !v.is_linked);
    if (firstUnlinked) {
      setFilterMode("unlinked");
      setSearch("");
      goTo(firstUnlinked.id);
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [selectedExpense]);

  async function handleLink() {
    if (!active || !selectedExpense) return;
    const next = nextUnlinkedId(active.id);
    const prospectiveAllocation = allocationOf({
      ocr_amount_paise: active.ocr_amount_paise || 0,
      linked_paise: (active.linked_paise || 0) + (selectedCandidate?.amountPaise || 0),
    });
    setLinking(true);
    try {
      await onLinkVoucher(active.id);
      const keepOpen = activeAllocation?.status === "partial"
        ? keepBillOpen
        : prospectiveAllocation.status === "partial";
      if (!keepOpen) goTo(next);
    } finally {
      setLinking(false);
    }
  }

  async function handleConfirmReceipt() {
    if (!active || !selectedExpense || !onConfirmReceipt) return;
    setLinking(true);
    try {
      await onConfirmReceipt(selectedExpense.id, active.id);
    } finally {
      setLinking(false);
    }
  }

  async function handleRereadVoucher() {
    if (!active || !onRereadVoucher) return;
    setRereading(true);
    try {
      await onRereadVoucher(active.id);
    } finally {
      setRereading(false);
    }
  }

  async function handleUnlinkSelected() {
    if (!selectedExpense || !onUnlinkVoucher) return;
    setLinking(true);
    try {
      await onUnlinkVoucher(selectedExpense.id, selectedExpense.voucherId ?? active?.id);
    } finally {
      setLinking(false);
    }
  }

  async function handleLinkSuggestion(expense: ExpenseCandidate) {
    if (!active || !onLinkSuggestion) return;
    const next = nextUnlinkedId(active.id);
    setLinkingSuggestion(expense.id);
    try {
      await onLinkSuggestion(active.id, expense);
      goTo(next);
    } catch {
      /* the page already shows the error; stay on this bill */
    } finally {
      setLinkingSuggestion(null);
    }
  }

  async function handleSaveCorrection() {
    if (!active || !onCorrectVoucher || !dirty) return;
    // A bill that stops matching the current filter (e.g. Unparsed) hands over to the next one
    const willLeaveQueue = filterMode === "unparsed" && Number((editPatch.amount_inr || "").replace(/,/g, "")) > 0;
    const at = visibleVouchers.findIndex((v) => v.id === active.id);
    const next = willLeaveQueue && visibleVouchers.length > 1 ? visibleVouchers[(at + 1) % visibleVouchers.length].id : null;
    setSaving(true);
    try {
      const patch = { ...editPatch };
      if (patch.amount_inr === "") delete patch.amount_inr; // blank amount = leave as it was
      await onCorrectVoucher(active.id, patch);
      goTo(next);
    } catch {
      /* the page already shows the error */
    } finally {
      setSaving(false);
    }
  }

  return (
    <section
      aria-label="Receipt viewer"
      className="flex flex-col h-full border border-indigo-200 rounded-xl bg-white overflow-hidden focus:outline-none focus-visible:ring-2 focus-visible:ring-blue-600"
    >
      <div className="px-4 py-3 border-b border-indigo-100 flex flex-wrap items-center justify-between gap-2 bg-indigo-50/70">
        <div>
          <h3 className="text-sm font-semibold text-slate-900 inline-flex items-center gap-1.5">
            <FileText className="h-4 w-4 text-indigo-700" aria-hidden="true" />
            Receipt Gallery &amp; Viewer
            <HelpTip
              align="left"
              side="bottom"
              label="How to vouch and link receipts"
              text="Click 'Attach Bill' on an expense row, inspect receipts with zoom, rotate, or magnifier, then link the bill to one or more expense payments."
            />
          </h3>
          <p className="text-xs text-slate-600">
            {visibleVouchers.length} of {displayVouchers.length} bill(s) · Use [ / ] to step
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-1.5">
          {active && selectedExpense && selectedPayment?.receipt_review_status === "suggested" && onConfirmReceipt && (
            <ProcessingButton
              type="button"
              onClick={handleConfirmReceipt}
              pendingLabel="Confirming receipt..."
              disabled={linking}
              className="rounded bg-emerald-700 px-3 py-1.5 text-xs font-semibold text-white disabled:opacity-50"
            >
              Confirm receipt
            </ProcessingButton>
          )}
          {visibleVouchers.length > 1 && (
            <>
              <button
                type="button"
                aria-label="Previous receipt"
                onClick={() => stepVoucher(-1)}
                className="p-1.5 rounded border border-slate-300 bg-white text-slate-700 hover:bg-slate-100"
              >
                <ChevronLeft className="w-4 h-4" aria-hidden="true" />
              </button>
              <button
                type="button"
                aria-label="Next receipt"
                onClick={() => stepVoucher(1)}
                className="p-1.5 rounded border border-slate-300 bg-white text-slate-700 hover:bg-slate-100"
              >
                <ChevronRight className="w-4 h-4" aria-hidden="true" />
              </button>
            </>
          )}

          {active && selectedExpense && (
            <ProcessingButton
              type="button"
              onClick={
                selectedExpense.voucherId === active.id && onUnlinkVoucher
                  ? handleUnlinkSelected
                  : handleLink
              }
              pendingLabel={selectedExpense.voucherId === active.id && onUnlinkVoucher ? "Unlinking bill..." : "Linking bill..."}
              disabled={linking}
              className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-emerald-700 text-white text-xs font-semibold hover:bg-emerald-800 disabled:opacity-50 max-w-[220px]"
            >
              <Link2 className="w-3.5 h-3.5 shrink-0" aria-hidden="true" />
              <span className="truncate">
                {linking
                  ? "Saving..."
                  : selectedExpense.voucherId === active.id && onUnlinkVoucher
                    ? "Unlink bill"
                    : `Link to ${selectedExpense.label}`}
              </span>
            </ProcessingButton>
          )}
        </div>
      </div>

      {fyError && (
        <div role="alert" className="border-b border-rose-200 bg-rose-50 px-4 py-2 text-xs text-rose-800">
          {fyError}
        </div>
      )}
      {fyLoading && (
        <div role="status" className="border-b border-slate-200 px-4 py-2 text-xs text-slate-600">
          Loading financial-year bills…
        </div>
      )}

      {!selectedExpense && displayVouchers.length > 0 && (
        <div className="px-4 py-2 bg-blue-50 border-b border-blue-200 text-xs text-blue-900">
          Select <strong>Attach Bill</strong> on any expense row on the left to link the displayed
          receipt.
        </div>
      )}

      {selectedExpense && likelyBills.length === 0 && !focusVoucherId && (
        <div className="px-4 py-2 bg-amber-50 border-b border-amber-200 text-xs text-amber-950">
          {linkedBillsForSelected.length > 0 ? (
            <span className="inline-flex items-center gap-2">
              {linkedBillsForSelected.length} linked bill found for <strong>{selectedExpense.label}</strong>.
              <button
                type="button"
                onClick={() => {
                  setFilterMode("all");
                  setSearch("");
                  goTo(linkedBillsForSelected[0].id);
                }}
                className="underline font-semibold"
              >
                Show
              </button>
            </span>
          ) : (
            <>
              No likely bill found for <strong>{selectedExpense.label}</strong> (no readable amount or vendor
              matches). Showing the first bill that still needs a link — use the thumbnails below to find the right
              one, or type the amount printed on a bill.
            </>
          )}
        </div>
      )}

      {selectedExpense && likelyBills.length > 0 && (
        <div className="px-4 py-2 bg-emerald-50 border-b border-emerald-200 text-xs text-emerald-900 space-y-1.5">
          <div className="font-semibold">Likely bills for {selectedExpense.label}</div>
          <div className="flex flex-wrap gap-1.5">
            {likelyBills.map((r) => (
              <button
                key={r.voucher.id}
                type="button"
                aria-pressed={active?.id === r.voucher.id}
                onClick={() => {
                  setSearch("");
                  setFilterMode(r.shared ? "all" : "unlinked");
                  goTo(r.voucher.id);
                }}
                title={r.reasons.join(" · ")}
                className={`px-2 py-1 rounded-lg border ${
                  active?.id === r.voucher.id
                    ? "border-emerald-700 bg-emerald-700 text-white font-semibold"
                    : "border-emerald-300 bg-white text-emerald-900 hover:bg-emerald-100"
                }`}
              >
                {r.voucher.voucher_code} · {r.shared
                  ? r.reasons.find((reason) => reason.startsWith("Remaining ")) ?? r.reasons[0]
                  : r.reasons[0]}
              </button>
            ))}
          </div>
        </div>
      )}

      {active && selectedExpense && activeAllocation?.status === "partial" && (
        <label className="px-4 py-1.5 border-b border-amber-200 bg-amber-50 text-xs text-amber-950 inline-flex items-center gap-2">
          <input
            type="checkbox"
            checked={keepBillOpen}
            onChange={(event) => setKeepBillOpen(event.target.checked)}
            className="rounded border-amber-500"
          />
          Keep this bill open
        </label>
      )}

      {active && suggestions.length > 0 && (
        <Collapsible
          label="Likely expenses for this bill"
          collapsed={suggestionsCollapsed}
          onToggle={() => setSuggestionsCollapsed(!suggestionsCollapsed)}
          className="border-t border-slate-200 bg-emerald-50/60"
        >
        <div className="px-4 pb-2.5 space-y-1.5">
          <div className="flex items-center gap-1.5 text-xs font-semibold text-emerald-900">
            <Sparkles className="w-3.5 h-3.5" aria-hidden="true" /> Likely expense for this bill
          </div>
          <ul className="space-y-1.5">
            {suggestions.map((sg) => (
              <li
                key={sg.expense.id}
                className="flex items-center gap-2 rounded-lg border border-emerald-200 bg-white px-2.5 py-1.5"
              >
                <div className="min-w-0 flex-1">
                  <div className="text-xs text-slate-900 truncate">
                    <strong>{sg.expense.vendor || sg.expense.description || "Expense"}</strong>
                    <span className="tabular-nums text-slate-700">
                      {" "}· {formatInrFromPaise(sg.expense.amountPaise)}
                    </span>
                    {sg.expense.date && <span className="text-slate-600"> · {sg.expense.date}</span>}
                  </div>
                  <div className="text-[11px] text-emerald-800 truncate">{sg.reasons.join(" · ")}</div>
                </div>
                <ProcessingButton
                  type="button"
                  onClick={() => handleLinkSuggestion(sg.expense)}
                  pendingLabel="Linking suggested expense..."
                  disabled={linkingSuggestion !== null}
                  aria-label={`Link this bill to ${sg.expense.label}`}
                  className="shrink-0 inline-flex items-center gap-1 px-2.5 py-1 rounded-md bg-emerald-700 text-white text-xs font-semibold hover:bg-emerald-800 disabled:opacity-50 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-emerald-700 focus-visible:ring-offset-1"
                >
                  <Link2 className="w-3 h-3" aria-hidden="true" />
                  {linkingSuggestion === sg.expense.id ? "Linking..." : "Link"}
                </ProcessingButton>
              </li>
            ))}
          </ul>
        </div>
        </Collapsible>
      )}

      <div className="min-h-[340px] flex-1">
        {!active ? (
          <div className="flex h-full items-center justify-center text-sm text-slate-700">
            {filterMode === "unparsed"
              ? "Every bill in this month was read successfully."
              : "No receipts match this filter for the selected month."}
          </div>
        ) : (
          <ReceiptInspector
            fileUrl={fileUrl}
            fileType={active.file_type || "jpg"}
            filePath={active.file_path}
            mode={inspectorMode}
            onModeChange={setInspectorMode}
            onPrev={() => stepVoucher(-1)}
            onNext={() => stepVoucher(1)}
            pinned={
              selectedExpense ? (
                <div className="flex flex-wrap items-center gap-2 text-sm">
                  <span className="font-semibold text-slate-900">
                    Reviewing receipt for {selectedExpense.label}
                  </span>
                  {selectedPayment && (
                    <span>{selectedPayment.receipt_review_status === "verified" ? "Verified" : "Suggested · Needs review"}</span>
                  )}
                  {selectedExpense.voucherId === active.id && onUnlinkVoucher ? (
                    <ProcessingButton
                      type="button"
                      onClick={handleUnlinkSelected}
                      pendingLabel="Unlinking bill..."
                      disabled={linking}
                      className="ml-auto rounded bg-amber-700 px-3 py-1.5 text-xs font-semibold text-white disabled:opacity-50"
                    >
                      Unlink bill
                    </ProcessingButton>
                  ) : (
                    <ProcessingButton
                      type="button"
                      onClick={handleLink}
                      pendingLabel="Linking bill..."
                      disabled={linking}
                      className="ml-auto rounded bg-emerald-700 px-3 py-1.5 text-xs font-semibold text-white disabled:opacity-50"
                    >
                      {linking ? "Linking..." : "Link to this expense"}
                    </ProcessingButton>
                  )}
                </div>
              ) : null
            }
          />
        )}
      </div>

      {active && (
        <div className="px-4 py-2 border-t border-slate-200 bg-slate-50 text-xs text-slate-700 flex flex-wrap items-center justify-between gap-2">
          <div className="flex items-center gap-2">
            <span className="font-mono font-semibold text-slate-900">{active.voucher_code}</span>
            {active.is_linked && (
              <span
                className={`inline-flex items-center gap-1 px-1.5 py-0.5 rounded font-semibold ${
                  activeAllocation?.status === "partial" || activeAllocation?.status === "over" || activeAllocation?.status === "unknown"
                    ? "bg-amber-100 text-amber-900"
                    : "bg-emerald-100 text-emerald-800"
                }`}
              >
                {activeAllocation?.status === "partial" || activeAllocation?.status === "over" || activeAllocation?.status === "unknown" ? (
                  <AlertTriangle className="w-3 h-3" aria-hidden="true" />
                ) : (
                  <CheckCircle2 className="w-3 h-3" aria-hidden="true" />
                )}{" "}
                {allocationLabel(active, formatInrFromPaise)}
              </span>
            )}
            {active.ocr_amount_paise > 0 && (
              <span className="tabular-nums text-slate-700">
                {["IMAGE_OCR", "SCANNED_PDF_OCR"].includes(active.ocr_confidence) ? "OCR estimate" : "Bill total"}:{" "}
                {formatInrFromPaise(active.ocr_amount_paise)}
              </span>
            )}
            {selectedCandidate?.tdsPaise && selectedCandidate.bankAmountPaise !== undefined && (() => {
              const bridge = tdsBridge(selectedCandidate.amountPaise, selectedCandidate.bankAmountPaise);
              return bridge ? (
                <span className="tabular-nums text-indigo-800">
                  Gross {formatInrFromPaise(selectedCandidate.amountPaise)} − TDS{" "}
                  {formatInrFromPaise(bridge.tdsPaise)} = Bank{" "}
                  {formatInrFromPaise(selectedCandidate.bankAmountPaise)}
                </span>
              ) : null;
            })()}
          </div>
          <span className="truncate max-w-[240px] text-slate-600">{active.file_name}</span>
          {onRereadVoucher && (
            <ProcessingButton type="button" onClick={handleRereadVoucher} disabled={rereading} pendingLabel="Re-reading receipt OCR..."
              className="rounded border border-slate-400 px-2 py-1 font-semibold text-slate-800 disabled:opacity-50">
              {rereading ? "Re-reading…" : "Re-read OCR"}
            </ProcessingButton>
          )}
          {activePayments.length > 0 && (
            <ul className="w-full space-y-1" aria-label="Receipt payment reviews">
              {activePayments.map((payment) => (
                <li key={payment.expense_entry_id}>
                  {payment.month_key} · {payment.vendor_name || "Expense"} ·{" "}
                  <span>{payment.receipt_review_status === "verified" ? "Verified" : "Suggested · Needs review"}</span>
                </li>
              ))}
            </ul>
          )}
        </div>
      )}

      {/* Likely expenses: turns "browse and hunt" into "confirm one of three" */}
      {active && splitGroups.length > 0 && (
        <Collapsible
          label="One bill, several payments"
          collapsed={suggestionsCollapsed}
          onToggle={() => setSuggestionsCollapsed(!suggestionsCollapsed)}
          className="border-t border-slate-200 bg-sky-50/70"
        >
        <div className="px-4 pb-2.5 space-y-1.5">
          <div className="flex items-center gap-1.5 text-xs font-semibold text-sky-900">
            <Sparkles className="w-3.5 h-3.5" aria-hidden="true" /> One bill, several payments
          </div>
          <p className="text-xs text-sky-900">Group links need review and confirmation for each payment.</p>
          <ul className="space-y-1.5">
            {splitGroups.map((g) => (
              <li
                key={g.expenses.map((e) => e.id).join("-")}
                className="flex items-center gap-2 rounded-lg border border-sky-200 bg-white px-2.5 py-1.5"
              >
                <div className="min-w-0 flex-1">
                  <div className="text-xs text-slate-900 truncate">
                    <strong>{g.expenses[0].vendor || "Expense"}</strong>
                    <span className="tabular-nums text-slate-700">
                      {" "}· {g.expenses.map((e) => `${formatInrFromPaise(e.amountPaise)} (${e.date || e.monthKey || "date unknown"})`).join(" + ")} ={" "}
                      {formatInrFromPaise(g.totalPaise)}
                    </span>
                  </div>
                  <div className="text-[11px] text-sky-800 truncate">{g.reasons.join(" · ")}</div>
                </div>
                <ProcessingButton
                  type="button"
                  onClick={() => handleLinkGroup(g.expenses)}
                  pendingLabel="Linking payment group..."
                  disabled={linkingGroup}
                  aria-label={`Link this bill to all ${g.expenses.length} payments`}
                  className="shrink-0 inline-flex items-center gap-1 px-2.5 py-1 rounded-md bg-sky-700 text-white text-xs font-semibold hover:bg-sky-800 disabled:opacity-50"
                >
                  <Link2 className="w-3 h-3" aria-hidden="true" />
                  {linkingGroup ? "Linking..." : `Link all ${g.expenses.length}`}
                </ProcessingButton>
              </li>
            ))}
          </ul>
        </div>
        </Collapsible>
      )}

      {/* Read text: what OCR actually saw, so an unpriced bill can still be identified and linked */}
      {active && (
        <Collapsible
          label={activeUnparsed ? "Read text · not parsed" : "Read text"}
          collapsed={!showText}
          onToggle={() => setTextOpen(!showText)}
          className="border-t border-slate-200 bg-white"
        >
            <div className="px-4 pb-3 space-y-2">
              {activeUnparsed && rawText && (
                <p className="text-xs text-amber-900 bg-amber-50 border border-amber-200 rounded px-2 py-1.5">
                  No amount could be read from this bill. Pick a suggested expense, or enter the
                  amount below (click a figure from the text) and save.
                </p>
              )}

              <div className="flex flex-wrap gap-1.5 text-xs">
                {active.ocr_vendor && (
                  <span className="px-1.5 py-0.5 rounded bg-slate-100 text-slate-800">
                    Vendor: <strong>{active.ocr_vendor}</strong>
                  </span>
                )}
                {active.ocr_date && (
                  <span className="px-1.5 py-0.5 rounded bg-slate-100 text-slate-800 tabular-nums">
                    Date: <strong>{active.ocr_date}</strong>
                  </span>
                )}
                {active.ocr_invoice_no && (
                  <span className="px-1.5 py-0.5 rounded bg-slate-100 text-slate-800">
                    Invoice: <strong>{active.ocr_invoice_no}</strong>
                  </span>
                )}
                {active.ocr_confidence && (
                  <span className="px-1.5 py-0.5 rounded bg-slate-100 text-slate-600 font-mono">
                    {active.ocr_confidence}
                  </span>
                )}
              </div>

              {figures.length > 0 && onCorrectVoucher && (
                <div className="flex flex-wrap items-center gap-1.5 text-xs">
                  <span className="text-slate-600">Amounts on the bill — click to use:</span>
                  {figures.map((f) => (
                    <button
                      key={f.paise}
                      type="button"
                      onClick={() => setEditAmount((f.paise / 100).toFixed(2))}
                      aria-pressed={editAmount === (f.paise / 100).toFixed(2)}
                      className={`px-1.5 py-0.5 rounded border tabular-nums focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-blue-600 ${
                        editAmount === (f.paise / 100).toFixed(2)
                          ? "bg-blue-700 border-blue-700 text-white font-semibold"
                          : "bg-white border-slate-300 text-slate-800 hover:bg-blue-50"
                      }`}
                    >
                      {formatInrFromPaise(f.paise)}
                    </button>
                  ))}
                </div>
              )}

              {onCorrectVoucher && (
                <form
                  className="grid grid-cols-1 sm:grid-cols-[1fr_1.4fr_1fr_auto] gap-2 items-end"
                  onSubmit={(e) => {
                    e.preventDefault();
                    handleSaveCorrection();
                  }}
                >
                  <label className="text-[11px] text-slate-600">
                    Amount (₹)
                    <input
                      inputMode="decimal"
                      value={editAmount}
                      onChange={(e) => setEditAmount(e.target.value)}
                      placeholder="e.g. 42000"
                      className="mt-0.5 w-full text-xs px-2 py-1 border border-slate-300 rounded-md text-slate-900 tabular-nums"
                    />
                  </label>
                  <label className="text-[11px] text-slate-600">
                    Vendor
                    <input
                      value={editVendor}
                      onChange={(e) => setEditVendor(e.target.value)}
                      className="mt-0.5 w-full text-xs px-2 py-1 border border-slate-300 rounded-md text-slate-900"
                    />
                  </label>
                  <label className="text-[11px] text-slate-600">
                    Bill date
                    <input
                      type="date"
                      value={editDate}
                      onChange={(e) => setEditDate(e.target.value)}
                      className="mt-0.5 w-full text-xs px-2 py-1 border border-slate-300 rounded-md text-slate-900"
                    />
                  </label>
                  <ProcessingButton
                    type="submit"
                    busy={saving}
                    pendingLabel="Saving receipt correction..."
                    disabled={!dirty || saving}
                    className="inline-flex items-center justify-center gap-1 px-3 py-1.5 rounded-md bg-slate-900 text-white text-xs font-semibold hover:bg-slate-700 disabled:opacity-40 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-blue-600 focus-visible:ring-offset-1"
                  >
                    <Save className="w-3 h-3" aria-hidden="true" />
                    {saving ? "Saving..." : "Save"}
                  </ProcessingButton>
                </form>
              )}

              {rawText ? (
                <pre className="max-h-48 overflow-auto whitespace-pre-wrap break-words rounded border border-slate-200 bg-slate-50 p-2 text-[11px] leading-relaxed text-slate-800 font-mono">
                  {rawText}
                </pre>
              ) : (
                <p className="text-xs text-slate-600">
                  {NO_TEXT_REASON[active.ocr_confidence] || NO_TEXT_REASON.VISUAL_ONLY}
                </p>
              )}
            </div>
        </Collapsible>
      )}

      {/* Filter + Voucher Pill Strip */}
      <div className="p-2.5 border-t border-slate-200 bg-white space-y-2">
        <div className="flex flex-wrap items-center gap-2">
          <div role="group" aria-label="Bill scope" className="flex shrink-0 rounded-lg border border-slate-300 overflow-hidden text-xs">
            <button
              type="button"
              aria-pressed={voucherScope === "month"}
              onClick={() => setVoucherScope("month")}
              className={`min-h-8 px-2.5 py-1 transition-colors duration-150 ${voucherScope === "month" ? "bg-slate-900 text-white font-semibold" : "bg-white text-slate-700 hover:bg-slate-50"}`}
            >
              This month
            </button>
            <ProcessingButton
              type="button"
              aria-pressed={voucherScope === "fy"}
              onClick={() => setVoucherScope("fy")}
              busy={fyLoading && voucherScope === "fy"}
              pendingLabel="Loading financial-year bills..."
              className={`min-h-8 border-l border-slate-300 px-2.5 py-1 transition-colors duration-150 ${voucherScope === "fy" ? "bg-slate-900 text-white font-semibold" : "bg-white text-slate-700 hover:bg-slate-50"}`}
            >
              All FY
            </ProcessingButton>
          </div>
          <div className="flex rounded-lg border border-slate-300 overflow-hidden text-xs">
            <button
              type="button"
              aria-pressed={filterMode === "all"}
              onClick={() => setFilterMode("all")}
              className={`min-h-8 px-2.5 py-1 transition-colors duration-150 ${
                filterMode === "all" ? "bg-slate-900 text-white font-semibold" : "bg-white text-slate-700 hover:bg-slate-50"
              }`}
            >
              All ({displayVouchers.length})
            </button>
            <button
              type="button"
              aria-pressed={filterMode === "unlinked"}
              onClick={() => setFilterMode("unlinked")}
              className={`min-h-8 border-l border-slate-300 px-2.5 py-1 transition-colors duration-150 ${
                filterMode === "unlinked"
                  ? "bg-slate-900 text-white font-semibold"
                  : "bg-white text-slate-700 hover:bg-slate-50"
              }`}
            >
              Unlinked ({displayVouchers.filter((v) => !v.is_linked).length})
            </button>
            <button
              type="button"
              aria-pressed={filterMode === "unparsed"}
              onClick={() => setFilterMode("unparsed")}
              title="Bills where OCR could not read an amount"
              className={`min-h-8 px-2.5 py-1 border-l border-slate-300 transition-colors duration-150 ${
                filterMode === "unparsed"
                  ? "bg-slate-900 text-white font-semibold"
                  : "bg-white text-slate-700 hover:bg-slate-50"
              }`}
            >
              Unparsed ({unparsedCount})
            </button>
          </div>
          <input
            aria-label="Filter receipts by filename, voucher code, or text read from the bill"
            value={search}
            onChange={(e) => setSearch(e.target.value)}
            placeholder="Find bill by name, vendor or text on it..."
            className="min-h-8 min-w-[160px] flex-1 text-xs px-2.5 py-1 border border-slate-300 rounded-lg focus:outline-none focus:ring-2 focus:ring-blue-600"
          />
        </div>

        <Collapsible
          label={`Receipt thumbnails (${visibleVouchers.length})`}
          collapsed={thumbnailsCollapsed}
          onToggle={() => setThumbnailsCollapsed(!thumbnailsCollapsed)}
        >
        <div ref={stripRef} role="group" aria-label="All bills" className="flex gap-2 overflow-x-auto pb-1">
          {visibleVouchers.map((v) => (
            <button
              key={v.id}
              type="button"
              aria-pressed={active?.id === v.id}
              aria-label={`${v.voucher_code} ${v.file_name}${isUnparsed(v) ? ", not read" : ""}${v.is_linked ? ", linked" : ""}`}
              title={v.file_name}
              onClick={() => goTo(v.id)}
              className={`shrink-0 w-20 rounded-lg border overflow-hidden text-left ${
                active?.id === v.id ? "border-blue-600 ring-2 ring-blue-300" : "border-slate-200 hover:border-slate-400"
              }`}
            >
              <div className="relative h-16 bg-slate-100 flex items-center justify-center">
                {v.file_type === "pdf" ? (
                  <FileText className="w-6 h-6 text-slate-500" aria-hidden="true" />
                ) : (
                  <BillThumb src={api.voucherFileUrl(societyId, v.id)} rootRef={stripRef} />
                )}
                {isUnparsed(v) && (
                  <span className="absolute top-0.5 left-0.5 px-1 rounded bg-amber-200 text-[11px] leading-tight font-semibold text-amber-950">
                    Not read
                  </span>
                )}
                {v.is_linked && (
                  <CheckCircle2 className="absolute top-0.5 right-0.5 w-3.5 h-3.5 text-emerald-700 bg-white rounded-full" aria-hidden="true" />
                )}
              </div>
              <div className="px-1.5 py-0.5 text-[11px] font-medium text-slate-700 truncate">
                {v.voucher_code}
                {v.linked_count > 1 ? ` ×${v.linked_count}` : ""}
              </div>
            </button>
          ))}
        </div>
        </Collapsible>
      </div>
    </section>
  );
};
