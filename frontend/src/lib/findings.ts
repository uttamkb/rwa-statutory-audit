const RANK: Record<string, number> = { High: 0, Medium: 1, Low: 2 };

export function sortFindings<T extends { id: number; severity: string }>(findings: T[]): T[] {
  return [...findings].sort(
    (a, b) => (RANK[a.severity] ?? 3) - (RANK[b.severity] ?? 3) || a.id - b.id
  );
}

export function severityStyle(severity: string): string {
  switch (severity) {
    case "High":
      return "bg-red-100 text-red-800 border-red-200";
    case "Medium":
      return "bg-amber-100 text-amber-800 border-amber-200";
    case "Low":
      return "bg-sky-100 text-sky-800 border-sky-200";
    default:
      return "bg-slate-100 text-slate-700 border-slate-200";
  }
}

/** Amount to show on a Matched-table row. A split match links one bank debit to
 * several register rows: the grouped row shows the bank payment, a lone row its own share. */
export function matchedRowAmountPaise(r: {
  match_tier?: string | null;
  debit_paise?: number | null;
  amount_paise?: number | null;
  split_items?: unknown[];
}): number {
  if (r.match_tier === "TIER3_SPLIT_CC" && !r.split_items && r.amount_paise) return r.amount_paise;
  return r.debit_paise || r.amount_paise || 0;
}

/** Collapse each split payment (one bank debit, several register rows) into ONE row for the Matched table. */
export function groupSplitMatches(rows: any[]): any[] {
  const byTxn = new Map<number, any[]>();
  for (const r of rows) {
    if (r.match_tier === "TIER3_SPLIT_CC" && r.bank_txn_id != null) {
      byTxn.set(r.bank_txn_id, [...(byTxn.get(r.bank_txn_id) || []), r]);
    }
  }
  const out: any[] = [];
  const done = new Set<number>();
  for (const r of rows) {
    const items = r.match_tier === "TIER3_SPLIT_CC" ? byTxn.get(r.bank_txn_id) : undefined;
    if (!items || items.length < 2) { out.push(r); continue; }
    if (done.has(r.bank_txn_id)) continue;
    done.add(r.bank_txn_id);
    const allLinked = items.every((i) => i.voucher_code);
    out.push({
      ...r,
      expense_entry_id: null,
      voucher_id: null,
      voucher_code: allLinked ? Array.from(new Set(items.map((i) => i.voucher_code))).join(", ") : null,
      split_items: items,
    });
  }
  return out;
}
