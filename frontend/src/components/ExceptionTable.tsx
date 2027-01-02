import React, { useEffect, useMemo, useRef, useState } from "react";
import {
  formatDisplayDate,
  formatInrFromPaise,
  explainMatch,
  formatMatchTier,
  isNonExpenseMatchTier,
} from "../api/client";
import { allocationLabel } from "../lib/allocation";
import { ArrowUpDown, RotateCcw, Unlink } from "lucide-react";
import { groupSplitMatches, matchedRowAmountPaise } from "../lib/findings";
import { ProcessingButton } from "./ProcessingButton";

interface Props {
  title: string;
  rows: any[];
  kind: "unrecorded" | "unmatched" | "matched";
  unmatchedExpensesPool?: any[];
  selectedExpenseId: number | null;
  selectedExpenseIds?: ReadonlySet<number>;
  onToggleStagedExpense?: (expenseId: number) => void;
  onSelectExpense: (id: number, label: string, voucherId?: number | null) => void;
  onResolveBankDebit?: (
    bankTxnId: number,
    resolutionType: string,
    note: string,
    linkedId?: number
  ) => Promise<void>;
  onRevertOverride?: (overrideId: number) => Promise<void>;
  onUnlinkVoucher?: (expenseEntryId: number, voucherId?: number, monthKey?: string) => Promise<void>;
}

const RESOLUTION_HELP: Record<string, string> = {
  MATCH_REGISTER: "Links this bank debit directly to an existing unmatched row in your Expense Tracker.",
  NON_EXPENSE_TRANSFER: "Marks this outflow as a non-expense (e.g., FD creation, refundable deposit, CC top-up).",
  INTERNAL_TRANSFER: "Marks this outflow as an inter-account transfer between society bank accounts.",
  VERIFIED_EXCEPTION: "Acknowledges this gap on the Treasurer Action List to be entered in the tracker.",
};

function voucherStatus(row: any): string {
  return row.receipt_review_status === "verified" ? "Verified" : "Suggested · Needs review";
}

function AllocationDetails({ row }: { row: any }) {
  return (
    <span className="block text-xs text-slate-700" title={voucherTooltip(row)}>
      {allocationLabel(
        { ocr_amount_paise: row.voucher_ocr_amount_paise || 0, linked_paise: row.voucher_linked_paise || 0 },
        formatInrFromPaise
      )}
    </span>
  );
}

function voucherTooltip(row: any): string | undefined {
  const linked = Array.isArray(row.voucher_linked_expenses) ? row.voucher_linked_expenses : [];
  if (linked.length === 0) return undefined;
  return `Linked payments (${linked.length}): ${linked
    .map((e: any) => `${e.month_key || e.txn_date || ""} ${e.vendor_name || "Expense"} ${formatInrFromPaise(e.amount_paise || 0)} · ${e.receipt_review_status === "verified" ? "Verified" : "Needs review"}`.trim())
    .join("; ")}`;
}

function voucherToneClass(statusText: string): string {
  return statusText === "Verified"
    ? "text-emerald-700 font-semibold"
    : "text-amber-800 font-semibold";
}

export const ExceptionTable: React.FC<Props> = ({
  title,
  rows,
  kind,
  unmatchedExpensesPool = [],
  selectedExpenseId,
  selectedExpenseIds = new Set<number>(),
  onToggleStagedExpense,
  onSelectExpense,
  onResolveBankDebit,
  onRevertOverride,
  onUnlinkVoucher,
}) => {
  const [query, setQuery] = useState("");
  const [missingReceiptOnly, setMissingReceiptOnly] = useState(false);
  const [sortBy, setSortBy] = useState<"date" | "amount">("date");
  const [sortAsc, setSortAsc] = useState(true);

  const [resolvingRow, setResolvingRow] = useState<any | null>(null);
  const [resType, setResType] = useState("NON_EXPENSE_TRANSFER");
  const [linkedExpId, setLinkedExpId] = useState<string>("");
  const [note, setNote] = useState("");
  const [formError, setFormError] = useState("");
  // Register entry whose amount mismatch the auditor has already been warned about
  const [mismatchConfirmed, setMismatchConfirmed] = useState("");
  const [submitting, setSubmitting] = useState(false);
  const noteInputRef = useRef<HTMLInputElement>(null);

  // Reset transient UI state whenever tab or month rows change (Fixes F6)
  useEffect(() => {
    setQuery("");
    setMissingReceiptOnly(false);
    setResolvingRow(null);
    setFormError("");
    setNote("");
    setLinkedExpId("");
  }, [kind, title]);

  useEffect(() => {
    if (resolvingRow) {
      noteInputRef.current?.focus();
    }
  }, [resolvingRow]);

  const filteredAndSorted = useMemo(() => {
    const q = query.trim().toLowerCase();
    const qDigits = q.replace(/[₹,\s]/g, "");

    const base = kind === "matched" ? groupSplitMatches(rows) : rows;
    const list = base.filter((r) => {
      if (kind === "matched" && missingReceiptOnly) {
        if (r.voucher_code || isNonExpenseMatchTier(r.match_tier, r.status)) return false;
      }
      if (!q) return true;
      const amt = kind === "unmatched" ? r.amount_paise : matchedRowAmountPaise(r);
      const itemText = (r.split_items || []).map((i: any) => `${i.vendor_name} ${i.category} ${i.description} ${i.voucher_code || ""} ${formatInrFromPaise(i.amount_paise)}`).join(" ");
      const inrText = formatInrFromPaise(amt).toLowerCase();
      const plainRupees = (amt / 100).toFixed(2);
      const wholeRupees = String(Math.round(amt / 100));
      const haystack = [
        r.txn_date,
        r.bank_date,
        r.txn_id,
        r.fund_type,
        r.narration,
        r.vendor_name,
        r.category,
        r.description,
        r.payment_method,
        r.approved_by,
        r.voucher_code,
        itemText,
        formatMatchTier(r.match_tier || ""),
        inrText,
        plainRupees,
        wholeRupees,
      ]
        .filter(Boolean)
        .join(" ")
        .toLowerCase();
      return haystack.includes(q) || (qDigits.length >= 2 && (plainRupees.includes(qDigits) || wholeRupees.includes(qDigits)));
    });

    return [...list].sort((a, b) => {
      if (sortBy === "amount") {
        const av = kind === "unmatched" ? a.amount_paise : a.debit_paise || a.amount_paise || 0;
        const bv = kind === "unmatched" ? b.amount_paise : b.debit_paise || b.amount_paise || 0;
        return sortAsc ? av - bv : bv - av;
      }
      const ad = a.txn_date || a.bank_date || "";
      const bd = b.txn_date || b.bank_date || "";
      return sortAsc ? ad.localeCompare(bd) : bd.localeCompare(ad);
    });
  }, [rows, query, kind, missingReceiptOnly, sortBy, sortAsc]);

  const totalPaise = useMemo(
    () =>
      filteredAndSorted.reduce(
        (acc, r) => acc + (kind === "unmatched" ? r.amount_paise : r.debit_paise || r.amount_paise || 0),
        0
      ),
    [filteredAndSorted, kind]
  );

  function toggleSort(col: "date" | "amount") {
    if (sortBy === col) {
      setSortAsc((v) => !v);
    } else {
      setSortBy(col);
      setSortAsc(col === "date");
    }
  }

  async function submitResolution() {
    if (!resolvingRow || !onResolveBankDebit) return;
    if (!note.trim()) {
      setFormError("Please enter a short audit note before saving.");
      return;
    }
    if (resType === "MATCH_REGISTER" && !linkedExpId) {
      setFormError("Select the matching Expense Tracker entry to link.");
      return;
    }
    if (resType === "MATCH_REGISTER" && mismatchConfirmed !== linkedExpId) {
      const entry = unmatchedExpensesPool.find((e) => String(e.id) === linkedExpId);
      if (entry && entry.amount_paise !== resolvingRow.debit_paise) {
        setMismatchConfirmed(linkedExpId);
        setFormError(
          `Amounts differ: register ${formatInrFromPaise(entry.amount_paise)} vs bank ` +
            `${formatInrFromPaise(resolvingRow.debit_paise)}. Click Save Override again to link them anyway.`
        );
        return;
      }
    }
    setFormError("");
    setSubmitting(true);
    try {
      const apiResType = resType === "MATCH_REGISTER" ? "MATCHED" : resType;
      await onResolveBankDebit(
        resolvingRow.id,
        apiResType,
        note.trim(),
        resType === "MATCH_REGISTER" ? Number(linkedExpId) : undefined
      );
      setResolvingRow(null);
      setNote("");
      setLinkedExpId("");
    } catch (err: any) {
      setFormError(err.message || "Failed to save override.");
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <div className="border border-slate-200 rounded-xl bg-white overflow-hidden">
      <div className="px-4 py-3 border-b border-slate-200 flex flex-wrap items-center justify-between gap-3 bg-slate-50">
        <div className="flex items-center gap-3">
          <h3 className="text-sm font-semibold text-slate-900">
            {title}{" "}
            <span className="text-slate-600 font-normal tabular-nums">
              ({filteredAndSorted.length})
            </span>
          </h3>
          {kind === "matched" && (
            <label className="inline-flex items-center gap-1.5 text-xs text-slate-700 cursor-pointer">
              <input
                type="checkbox"
                checked={missingReceiptOnly}
                onChange={(e) => setMissingReceiptOnly(e.target.checked)}
                className="rounded border-slate-300"
              />
              Missing Receipt only
            </label>
          )}
        </div>

        <input
          aria-label={`Filter ${title}`}
          value={query}
          onChange={(e) => setQuery(e.target.value)}
          placeholder="Search vendor, narration, or ₹ amount..."
          className="text-xs px-3 py-1.5 border border-slate-300 rounded-lg flex-1 min-w-[200px] max-w-xs focus:outline-none focus:ring-2 focus:ring-blue-600"
        />
      </div>

      <div role="region" aria-label={`${title} table`} tabIndex={0} className="overflow-x-auto max-h-[540px] focus-visible:outline focus-visible:outline-2 focus-visible:outline-inset focus-visible:outline-blue-600">
        <table aria-label={title} className="w-full min-w-[640px] text-left text-xs">
          <thead className="bg-slate-100 text-slate-700 sticky top-0 z-10 border-b border-slate-200">
            <tr>
              {onToggleStagedExpense && (kind === "matched" || kind === "unmatched") && (
                <th scope="col" className="px-2 py-2.5 text-center">Stage</th>
              )}
              <th scope="col" className="px-3 py-2.5">
                <button
                  type="button"
                  onClick={() => toggleSort("date")}
                  className="inline-flex min-h-6 items-center gap-1 font-semibold hover:text-slate-900"
                >
                  Date <ArrowUpDown className="w-3 h-3" aria-hidden="true" />
                </button>
              </th>
              <th scope="col" className="px-3 py-2.5">
                {kind === "unmatched" ? "Expense Entry (Vendor / Category)" : "Bank Transaction"}
              </th>
              {kind === "matched" && (
                <th scope="col" className="px-3 py-2.5">
                  Matched Register Entry
                </th>
              )}
              <th scope="col" className="px-3 py-2.5 text-right">
                <button
                  type="button"
                  onClick={() => toggleSort("amount")}
                  className="inline-flex min-h-6 items-center gap-1 font-semibold hover:text-slate-900"
                >
                  Amount <ArrowUpDown className="w-3 h-3" aria-hidden="true" />
                </button>
              </th>
              <th scope="col" className="px-3 py-2.5">
                Status / Receipt
              </th>
              <th scope="col" className="px-3 py-2.5 text-right">
                Action
              </th>
            </tr>
          </thead>
          <tbody className="divide-y divide-slate-100">
            {filteredAndSorted.map((r) => {
              const expId =
                kind === "matched" ? r.expense_entry_id : kind === "unmatched" ? r.id : null;
              const isSelected = expId !== null && expId === selectedExpenseId;
              const isResolving = resolvingRow?.id === r.id && kind === "unrecorded";
              const amt = kind === "unmatched" ? r.amount_paise : matchedRowAmountPaise(r);
              const nonExp = kind === "matched" && isNonExpenseMatchTier(r.match_tier, r.status);
              const pmLower = (r.payment_method || "").toLowerCase();
              const isBridgedMethod = pmLower.includes("credit") || pmLower.includes("cash");

              return (
                <tr
                  key={r.match_id || r.id}
                  aria-selected={isSelected || isResolving}
                  className={
                    isResolving
                      ? "bg-amber-50"
                      : isSelected
                      ? "bg-blue-50"
                      : "hover:bg-slate-50"
                  }
                >
                  {onToggleStagedExpense && (kind === "matched" || kind === "unmatched") && (
                    <td className="px-2 py-2.5 text-center">
                      {r.split_items ? (
                        <div className="flex flex-col items-center gap-2">
                          {r.split_items.map((item: any) => (
                            <input
                              key={item.expense_entry_id}
                              type="checkbox"
                              aria-label={`Stage ${item.vendor_name || item.description} ${formatInrFromPaise(item.amount_paise)}`}
                              checked={selectedExpenseIds.has(item.expense_entry_id)}
                              onChange={() => onToggleStagedExpense(item.expense_entry_id)}
                              className="rounded border-slate-400"
                            />
                          ))}
                        </div>
                      ) : expId !== null && expId !== undefined ? (
                        <input
                          type="checkbox"
                          aria-label={`Stage ${r.vendor_name || r.description || "expense"} ${formatInrFromPaise(r.amount_paise || amt)}`}
                          checked={selectedExpenseIds.has(expId)}
                          onChange={() => onToggleStagedExpense(expId)}
                          className="rounded border-slate-400"
                        />
                      ) : null}
                    </td>
                  )}
                  <td className="px-3 py-2.5 whitespace-nowrap tabular-nums text-slate-700">
                    {formatDisplayDate(r.txn_date || r.bank_date)}
                  </td>

                  <td className="px-3 py-2.5 max-w-[280px]">
                    {kind === "unmatched" ? (
                      <>
                        <div className="font-semibold text-slate-900">
                          {r.vendor_name || "(No vendor)"}
                          {r.source_row_no ? (
                            <span className="ml-1.5 text-slate-600 font-normal">
                              Row #{r.source_row_no}
                            </span>
                          ) : null}
                        </div>
                        <div className="text-slate-600 truncate" title={`${r.category} — ${r.description}`}>
                          {r.category} — {r.description}
                        </div>
                      </>
                    ) : (
                      <>
                        <span className="inline-block px-1.5 py-0.5 rounded bg-slate-200 text-slate-800 text-[11px] font-semibold mr-1.5">
                          {r.fund_type || "BANK"}
                        </span>
                        <span className="text-slate-900 break-words">{r.narration}</span>
                        {r.near_match_hint && (
                          <div className="mt-1 text-amber-900 font-medium">{r.near_match_hint}</div>
                        )}
                      </>
                    )}
                  </td>

                  {kind === "matched" && (
                    <td className="px-3 py-2.5 max-w-[260px]">
                      {r.split_items ? (
                        <div className="space-y-1.5">
                          <div className="font-semibold text-slate-900">
                            {Array.from(new Set(r.split_items.map((i: any) => i.vendor_name || "(No vendor)"))).join(", ")}
                          </div>
                          <div className="text-[11px] font-semibold text-slate-700">
                            One bank payment covering {r.split_items.length} register entries
                          </div>
                          {r.split_items.map((it: any) => {
                            const sel = it.expense_entry_id === selectedExpenseId;
                            return (
                              <div
                                key={it.match_id}
                                aria-selected={sel}
                                className={`rounded border px-2 py-1 ${sel ? "border-blue-600 bg-blue-50" : "border-slate-200"}`}
                              >
                                <div className="min-w-0 flex-1">
                                  <div className="flex items-baseline justify-between gap-2">
                                    <span className="font-semibold text-slate-900 truncate">
                                      Row #{it.source_row_no} · {it.category}
                                    </span>
                                    <span className="font-semibold tabular-nums text-slate-900 whitespace-nowrap">
                                      {formatInrFromPaise(it.amount_paise)}
                                    </span>
                                  </div>
                                  <div className="text-slate-600 truncate">{it.description}</div>
                                  {it.voucher_code && (
                                    <div className="text-amber-800 text-[11px] font-medium">
                                      {voucherStatus(it)} · {it.voucher_code}
                                      <AllocationDetails row={it} />
                                    </div>
                                  )}
                                  <div className="mt-1 flex items-center gap-1.5">
                                    <span className={it.voucher_code ? "text-emerald-700 text-[11px] font-semibold" : "text-amber-800 text-[11px] font-medium"}>
                                      {it.voucher_code ? `Bill ${it.voucher_code}` : "No bill yet"}
                                    </span>
                                    <button
                                      type="button"
                                      aria-pressed={sel}
                                      onClick={() => onSelectExpense(it.expense_entry_id, it.vendor_name || `Row #${it.source_row_no}`, it.voucher_id)}
                                      className={`ml-auto px-2 py-0.5 rounded-md border font-medium whitespace-nowrap ${sel ? "border-blue-700 bg-blue-600 text-white" : "border-blue-600 text-blue-800 hover:bg-blue-50"}`}
                                    >
                                      {it.voucher_code ? "View / Change Bill" : sel ? "Selected" : "Attach Bill"}
                                    </button>
                                {it.voucher_code && onUnlinkVoucher && (
                                  <ProcessingButton
                                    type="button"
                                    aria-label={`Unlink receipt ${it.voucher_code}`}
                                    onClick={() => onUnlinkVoucher(it.expense_entry_id, it.voucher_id, it.month_key)}
                                    pendingLabel="Unlinking receipt..."
                                    className="inline-flex min-h-7 min-w-7 items-center justify-center rounded border border-slate-300 text-slate-700 transition-colors duration-150 hover:bg-slate-100 hover:text-slate-900 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-blue-600"
                                    title="Unlink receipt"
                                  >
                                    <Unlink className="w-3.5 h-3.5" aria-hidden="true" />
                                  </ProcessingButton>
                                )}
                                  </div>
                                </div>
                              </div>
                            );
                          })}
                        </div>
                      ) : r.expense_entry_id ? (
                        <div>
                          <div className="font-semibold text-slate-900">
                            {r.vendor_name || "(No vendor)"}{" "}
                            <span className="font-normal text-slate-600">
                              (Row #{r.source_row_no})
                            </span>
                          </div>
                          <div className="text-slate-600 truncate">
                            {r.category} · {r.description}
                          </div>
                          {r.tds_paise > 0 && (
                            <div className="text-indigo-700 font-medium tabular-nums">
                              Gross {formatInrFromPaise(r.amount_paise)} · TDS{" "}
                              {formatInrFromPaise(r.tds_paise)}
                            </div>
                          )}
                        </div>
                      ) : (
                        <span className="text-slate-600 italic">{r.notes || "Bank-side classification"}</span>
                      )}
                    </td>
                  )}

                  <td className="px-3 py-2.5 text-right tabular-nums font-semibold whitespace-nowrap text-slate-900">
                    {formatInrFromPaise(amt)}
                  </td>

                  <td className="px-3 py-2.5 whitespace-nowrap">
                    {kind === "matched" ? (
                      <div className="flex flex-col gap-0.5">
                        <span
                          className="text-emerald-800 font-semibold"
                          title={explainMatch(r.match_tier, r.notes)}
                        >
                          {formatMatchTier(r.match_tier)}
                        </span>
                        <span className="text-[11px] text-slate-600 whitespace-normal max-w-xs">
                          {explainMatch(r.match_tier, r.notes)}
                        </span>
                        <span
                          title={r.voucher_code ? voucherTooltip(r) : undefined}
                          className={
                            nonExp
                              ? "text-slate-600"
                              : r.voucher_code
                              ? voucherToneClass(voucherStatus(r))
                              : "text-amber-800 font-medium"
                          }
                        >
                          {nonExp
                            ? "N/A (Transfer / Settlement)"
                            : r.split_items
                            ? `${r.split_items.filter((i: any) => i.voucher_code).length} of ${r.split_items.length} bills attached`
                            : r.voucher_code
                            ? `${voucherStatus(r)} · ${r.voucher_code}`
                            : "Verify Receipt Manually"}
                        </span>
                        {r.voucher_code && <AllocationDetails row={r} />}
                      </div>
                    ) : kind === "unrecorded" ? (
                      <span className="text-rose-800 font-semibold">Unrecorded Outflow</span>
                    ) : (
                      <div className="flex flex-col gap-0.5">
                        <span
                          className={
                            isBridgedMethod ? "text-blue-800 font-medium" : "text-amber-900 font-medium"
                          }
                        >
                          {isBridgedMethod
                            ? `Bridged (${r.payment_method})`
                            : r.payment_method || "Unmatched"}
                        </span>
                        {pmLower.includes("credit") && (
                          <span className="text-slate-600 text-xs">
                            {!r.card_statement_loaded
                              ? "No card statement loaded — add it to All Bills and refresh"
                              : (r.card_candidates?.length ?? 0) === 0
                              ? "Not found on card statement (check amount/date)"
                              : `Card statement: ${r.card_candidates.length} possible line${
                                  r.card_candidates.length > 1 ? "s" : ""
                                } — ${r.card_candidates
                                  .map((c: any) => `${c.merchant} ${c.txn_date}`)
                                  .join("; ")}`}
                          </span>
                        )}
                        {r.voucher_code && (
                          <>
                            <span
                              title={voucherTooltip(r)}
                              className={voucherToneClass(voucherStatus(r))}
                            >
                              {voucherStatus(r)} · {r.voucher_code}
                            </span>
                            <AllocationDetails row={r} />
                          </>
                        )}
                      </div>
                    )}
                  </td>

                  <td className="px-3 py-2.5 text-right whitespace-nowrap">
                    <div className="inline-flex items-center gap-1.5">
                      {kind === "unrecorded" && onResolveBankDebit && (
                        <button
                          type="button"
                          onClick={() => {
                            setResolvingRow(r);
                            setFormError("");
                            setMismatchConfirmed("");
                          }}
                          className="min-h-7 px-2.5 py-1 rounded-md bg-slate-900 text-white font-medium transition-colors duration-150 hover:bg-slate-800 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-blue-600"
                        >
                          Resolve
                        </button>
                      )}
                      {kind === "matched" && r.override_id && onRevertOverride && (
                        <ProcessingButton
                          type="button"
                          onClick={() => onRevertOverride(r.override_id)}
                          pendingLabel="Reverting override..."
                          className="inline-flex min-h-7 items-center gap-1 px-2 py-1 rounded-md border border-rose-300 text-rose-800 transition-colors duration-150 hover:bg-rose-50 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-blue-600"
                          title="Revert manual override"
                        >
                          <RotateCcw className="w-3 h-3" aria-hidden="true" /> Undo
                        </ProcessingButton>
                      )}
                      {expId && !nonExp && (
                        <button
                          type="button"
                          aria-pressed={isSelected}
                          onClick={() =>
                            onSelectExpense(
                              expId,
                              r.vendor_name || `Row #${r.source_row_no || expId}`,
                              r.voucher_id
                            )
                          }
                          className={`min-h-7 px-2.5 py-1 rounded-md border font-medium transition-colors duration-150 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-blue-600 ${
                            isSelected
                              ? "border-blue-700 bg-blue-700 text-white"
                              : "border-blue-600 text-blue-800 hover:bg-blue-50"
                          }`}
                        >
                          {r.voucher_code
                            ? "View / Change Bill"
                            : isSelected
                            ? "Selected"
                            : "Attach Bill"}
                        </button>
                      )}
                      {kind !== "unrecorded" && r.voucher_code && expId && onUnlinkVoucher && (
                        <ProcessingButton
                          type="button"
                          aria-label={`Unlink receipt ${r.voucher_code}`}
                          onClick={() => onUnlinkVoucher(expId, r.voucher_id, r.month_key)}
                          pendingLabel="Unlinking receipt..."
                          className="inline-flex min-h-7 min-w-7 items-center justify-center rounded border border-slate-300 text-slate-700 transition-colors duration-150 hover:bg-slate-100 hover:text-slate-900 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-blue-600"
                          title="Unlink receipt"
                        >
                          <Unlink className="w-3.5 h-3.5" aria-hidden="true" />
                        </ProcessingButton>
                      )}
                    </div>
                  </td>
                </tr>
              );
            })}
            {filteredAndSorted.length === 0 && (
              <tr>
                <td colSpan={kind === "matched" ? 6 : 5} className="px-4 py-8 text-center text-slate-600">
                  No items match the current view.
                </td>
              </tr>
            )}
          </tbody>
        </table>
      </div>

      {/* Filtered Total Footer (F21) */}
      <div className="px-4 py-2 border-t border-slate-200 bg-slate-50 flex items-center justify-between text-xs text-slate-700">
        <span>Showing {filteredAndSorted.length} row(s)</span>
        <span className="font-semibold tabular-nums text-slate-900">
          Total: {formatInrFromPaise(totalPaise)}
        </span>
      </div>

      {/* Inline Resolution Drawer (Fixes F6, F8, F18, F25) */}
      {kind === "unrecorded" && resolvingRow && (
        <div
          role="region"
          aria-label="Resolve unrecorded bank debit"
          onKeyDown={(e) => {
            if (e.key === "Escape") setResolvingRow(null);
          }}
          className="p-4 border-t border-amber-300 bg-amber-50 space-y-3 text-xs"
        >
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div className="font-semibold text-amber-950">
              Resolving: {formatDisplayDate(resolvingRow.txn_date)} ·{" "}
              <span className="tabular-nums">{formatInrFromPaise(resolvingRow.debit_paise)}</span> ·{" "}
              <span className="font-normal">{resolvingRow.narration}</span>
            </div>
            <span className="text-amber-900">Press Esc to cancel</span>
          </div>

          <div className="flex flex-wrap items-center gap-3">
            <label htmlFor="res-type-select" className="sr-only">
              Resolution type
            </label>
            <select
              id="res-type-select"
              value={resType}
              onChange={(e) => setResType(e.target.value)}
              className="px-2.5 py-1.5 rounded-lg border border-slate-300 bg-white text-slate-900"
            >
              <option value="MATCH_REGISTER">Match to Register Entry</option>
              <option value="NON_EXPENSE_TRANSFER">Mark as Non-Expense Transfer</option>
              <option value="INTERNAL_TRANSFER">Mark as Internal Transfer</option>
              <option value="VERIFIED_EXCEPTION">Acknowledge for Treasurer Entry</option>
            </select>

            {resType === "MATCH_REGISTER" && (
              <>
                <label htmlFor="res-expense-select" className="sr-only">
                  Matching register entry
                </label>
                <select
                  id="res-expense-select"
                  value={linkedExpId}
                  onChange={(e) => setLinkedExpId(e.target.value)}
                  className="px-2.5 py-1.5 rounded-lg border border-slate-300 bg-white text-slate-900 max-w-sm"
                >
                  <option value="">-- Select unmatched register entry --</option>
                  {unmatchedExpensesPool.map((e) => (
                    <option key={e.id} value={e.id}>
                      Row #{e.source_row_no} · {formatDisplayDate(e.txn_date)} ·{" "}
                      {formatInrFromPaise(e.amount_paise)} · {e.vendor_name}
                    </option>
                  ))}
                </select>
              </>
            )}

            <label htmlFor="res-note-input" className="sr-only">
              Auditor note
            </label>
            <input
              id="res-note-input"
              ref={noteInputRef}
              value={note}
              onChange={(e) => setNote(e.target.value)}
              placeholder="Required audit note (e.g. FD renewal / approved by MC)..."
              className="px-2.5 py-1.5 rounded-lg border border-slate-300 bg-white flex-1 min-w-[200px]"
            />

            <ProcessingButton
              type="button"
              disabled={submitting}
              onClick={submitResolution}
              pendingLabel="Saving audit override..."
              className="px-3.5 py-1.5 rounded-lg bg-emerald-700 text-white font-semibold hover:bg-emerald-800 disabled:opacity-50"
            >
              {submitting ? "Saving..." : "Save Override"}
            </ProcessingButton>
            <button
              type="button"
              onClick={() => setResolvingRow(null)}
              className="px-3 py-1.5 rounded-lg border border-slate-300 bg-white text-slate-800 hover:bg-slate-50"
            >
              Cancel
            </button>
          </div>

          <p className="text-amber-950">{RESOLUTION_HELP[resType]}</p>
          {formError && (
            <div role="alert" className="text-rose-800 font-semibold">
              {formError}
            </div>
          )}
        </div>
      )}
    </div>
  );
};
