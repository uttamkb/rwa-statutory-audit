import React, { useState } from "react";
import { Link2, X } from "lucide-react";
import { formatInrFromPaise } from "../api/client";
import type { ExpenseCandidate } from "../lib/receiptMatch";
import { ProcessingButton } from "./ProcessingButton";

interface Props {
  rows: ExpenseCandidate[];
  activeVoucherId: number | null;
  onClear: () => void;
  onLinkVoucher: (voucherId: number, expense: ExpenseCandidate) => Promise<void>;
}

export const StagingTray: React.FC<Props> = ({
  rows,
  activeVoucherId,
  onClear,
  onLinkVoucher,
}) => {
  const [linking, setLinking] = useState(false);
  const [error, setError] = useState("");
  const totalPaise = rows.reduce((total, row) => total + row.amountPaise, 0);
  const hasConflictingReceipt = activeVoucherId !== null &&
    rows.some((row) => row.linkedVoucherId && row.linkedVoucherId !== activeVoucherId);

  async function linkRows() {
    if (activeVoucherId === null || rows.length === 0 || hasConflictingReceipt) return;
    setLinking(true);
    setError("");
    let linkedCount = 0;
    try {
      for (const row of rows) {
        // A suggestion alone does not survive reconciliation, so only skip links saved from this tray
        if (row.linkSaved && row.linkedVoucherId === activeVoucherId) {
          linkedCount += 1;
          continue;
        }
        try {
          await onLinkVoucher(activeVoucherId, row);
          linkedCount += 1;
        } catch (linkError: unknown) {
          const reason =
            linkError instanceof Error ? linkError.message : "The link request failed.";
          setError(`Linked ${linkedCount} of ${rows.length}. Failed on ${row.label}: ${reason}`);
          return;
        }
      }
      onClear();
    } finally {
      setLinking(false);
    }
  }

  if (rows.length === 0) return null;

  return (
    <section aria-label="Staged expense payments" className="flex flex-wrap items-center gap-2 rounded-lg border border-blue-300 bg-blue-50 px-3 py-2">
      <div className="text-xs font-semibold tabular-nums text-blue-950">
        {rows.length} row{rows.length === 1 ? "" : "s"} · {formatInrFromPaise(totalPaise)}
      </div>
      <div className="text-xs text-blue-900">Review and confirm each receipt link after linking.</div>
      <ul className="basis-full text-xs text-blue-950" aria-label="Payments to link">
        {rows.map((row) => (
          <li key={row.id}>{row.label} · {row.date || row.monthKey || "Date unavailable"}</li>
        ))}
      </ul>
      {hasConflictingReceipt && (
        <p role="alert" className="basis-full text-xs text-rose-800">
          A payment is already linked to another receipt. Unlink it before linking this group.
        </p>
      )}
      {error && <div role="alert" className="basis-full text-xs text-rose-800">{error}</div>}
      <ProcessingButton
        type="button"
        onClick={linkRows}
        pendingLabel="Linking staged payments..."
        disabled={linking || activeVoucherId === null || hasConflictingReceipt}
        className="inline-flex min-h-8 items-center gap-1 rounded-md bg-blue-700 px-3 py-1.5 text-xs font-semibold text-white transition-colors duration-150 hover:bg-blue-800 disabled:opacity-50 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-blue-600 focus-visible:ring-offset-1"
      >
        <Link2 className="h-3.5 w-3.5" aria-hidden="true" />
        {linking ? "Linking…" : "Link bill to all"}
      </ProcessingButton>
      <button
        type="button"
        onClick={onClear}
        disabled={linking}
        aria-label="Clear staged payments"
        className="inline-flex min-h-8 items-center gap-1 rounded-md border border-slate-300 bg-white px-2.5 py-1.5 text-xs font-medium text-slate-700 transition-colors duration-150 hover:bg-slate-50 disabled:opacity-50 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-blue-600"
      >
        <X className="h-3.5 w-3.5" aria-hidden="true" /> Clear
      </button>
    </section>
  );
};
