import React, { useState } from "react";
import { formatInrFromPaise } from "../api/client";

interface Props {
  title: string;
  rows: any[];
  kind: "unrecorded" | "unmatched" | "matched";
  selectedExpenseId: number | null;
  onSelectExpense: (id: number, label: string) => void;
  onResolveBankDebit?: (bankTxnId: number, resolutionType: string, note: string) => Promise<void>;
}

export const ExceptionTable: React.FC<Props> = ({
  title,
  rows,
  kind,
  selectedExpenseId,
  onSelectExpense,
  onResolveBankDebit,
}) => {
  const [query, setQuery] = useState("");
  const [resolvingId, setResolvingId] = useState<number | null>(null);
  const [note, setNote] = useState("");
  const [resType, setResType] = useState("NON_EXPENSE_TRANSFER");

  const filtered = rows.filter((r) =>
    JSON.stringify(r).toLowerCase().includes(query.toLowerCase())
  );

  async function submitResolution() {
    if (resolvingId === null || !onResolveBankDebit) return;
    await onResolveBankDebit(resolvingId, resType, note);
    setResolvingId(null);
    setNote("");
  }

  return (
    <div className="border border-slate-200 rounded-xl bg-white overflow-hidden">
      <div className="px-4 py-3 border-b border-slate-200 flex items-center justify-between gap-4 bg-slate-50">
        <h3 className="text-sm font-semibold text-slate-800">
          {title} <span className="text-slate-500 font-normal">({filtered.length})</span>
        </h3>
        <input
          value={query}
          onChange={(e) => setQuery(e.target.value)}
          placeholder="Filter by vendor, narration, amount..."
          className="text-xs px-3 py-1.5 border border-slate-300 rounded-lg w-64 focus:outline-none focus:ring-2 focus:ring-blue-500"
        />
      </div>

      <div className="overflow-x-auto max-h-[520px]">
        <table className="w-full text-left text-xs">
          <thead className="bg-slate-100 text-slate-600 sticky top-0">
            <tr>
              <th className="px-3 py-2">Date</th>
              <th className="px-3 py-2">{kind === "unmatched" ? "Vendor / Category" : "Fund / Narration"}</th>
              <th className="px-3 py-2 text-right">Amount</th>
              <th className="px-3 py-2">Status / Voucher</th>
              <th className="px-3 py-2 text-right">Action</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-slate-100">
            {filtered.map((r) => {
              const expId = kind === "matched" ? r.expense_entry_id : kind === "unmatched" ? r.id : null;
              const isSelected = expId !== null && expId === selectedExpenseId;
              const amt = kind === "unmatched" ? r.amount_paise : r.debit_paise || r.amount_paise || 0;
              return (
                <tr
                  key={r.match_id || r.id}
                  className={isSelected ? "bg-blue-50" : "hover:bg-slate-50"}
                >
                  <td className="px-3 py-2 whitespace-nowrap font-mono">
                    {r.txn_date || r.bank_date}
                  </td>
                  <td className="px-3 py-2 max-w-[320px]">
                    {kind === "unmatched" ? (
                      <>
                        <div className="font-medium text-slate-800">{r.vendor_name || "(No vendor)"}</div>
                        <div className="text-slate-500 truncate">{r.category} — {r.description}</div>
                      </>
                    ) : (
                      <>
                        <span className="inline-block px-1.5 py-0.5 rounded bg-slate-200 text-[10px] font-semibold mr-1.5">
                          {r.fund_type || "BANK"}
                        </span>
                        <span className="text-slate-800 break-words">{r.narration}</span>
                      </>
                    )}
                  </td>
                  <td className="px-3 py-2 text-right font-mono font-semibold whitespace-nowrap">
                    {formatInrFromPaise(amt)}
                  </td>
                  <td className="px-3 py-2 whitespace-nowrap">
                    {kind === "matched" ? (
                      <div className="flex flex-col gap-0.5">
                        <span className="text-emerald-700 font-medium">{r.match_tier}</span>
                        <span className="text-[11px] text-slate-500">
                          {r.voucher_code ? `Receipt: ${r.voucher_code}` : "Receipt Missing"}
                        </span>
                      </div>
                    ) : kind === "unrecorded" ? (
                      <span className="text-rose-700 font-semibold">Unrecorded Outflow</span>
                    ) : (
                      <span className="text-amber-700">{r.payment_method || "Unmatched"}</span>
                    )}
                  </td>
                  <td className="px-3 py-2 text-right whitespace-nowrap">
                    {kind === "unrecorded" && onResolveBankDebit && (
                      <button
                        onClick={() => setResolvingId(r.id)}
                        className="px-2.5 py-1 rounded bg-slate-800 text-white hover:bg-slate-700"
                      >
                        Resolve
                      </button>
                    )}
                    {expId && (
                      <button
                        onClick={() =>
                          onSelectExpense(expId, r.vendor_name || `Row #${r.source_row_no || expId}`)
                        }
                        className="px-2.5 py-1 rounded border border-blue-600 text-blue-700 hover:bg-blue-50"
                      >
                        {isSelected ? "Selected" : "Attach Bill"}
                      </button>
                    )}
                  </td>
                </tr>
              );
            })}
            {filtered.length === 0 && (
              <tr>
                <td colSpan={5} className="px-4 py-8 text-center text-slate-400">
                  No items in this view.
                </td>
              </tr>
            )}
          </tbody>
        </table>
      </div>

      {resolvingId !== null && (
        <div className="p-4 border-t border-slate-200 bg-amber-50 flex flex-wrap items-center gap-3">
          <select
            value={resType}
            onChange={(e) => setResType(e.target.value)}
            className="text-xs px-2.5 py-1.5 rounded border border-slate-300 bg-white"
          >
            <option value="NON_EXPENSE_TRANSFER">Mark as Non-Expense Transfer</option>
            <option value="INTERNAL_TRANSFER">Mark as Internal Transfer</option>
            <option value="VERIFIED_EXCEPTION">Acknowledge for Treasurer Entry</option>
          </select>
          <input
            value={note}
            onChange={(e) => setNote(e.target.value)}
            placeholder="Auditor note..."
            className="text-xs px-2.5 py-1.5 rounded border border-slate-300 bg-white flex-1 min-w-[180px]"
          />
          <button
            onClick={submitResolution}
            className="text-xs px-3 py-1.5 rounded bg-emerald-600 text-white font-medium hover:bg-emerald-700"
          >
            Save Override
          </button>
          <button
            onClick={() => setResolvingId(null)}
            className="text-xs px-3 py-1.5 rounded border border-slate-300 bg-white"
          >
            Cancel
          </button>
        </div>
      )}
    </div>
  );
};
