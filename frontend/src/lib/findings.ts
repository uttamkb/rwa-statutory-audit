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
 * several register rows, so each row must show its own share, not the whole debit. */
export function matchedRowAmountPaise(r: {
  match_tier?: string | null;
  debit_paise?: number | null;
  amount_paise?: number | null;
}): number {
  if (r.match_tier === "TIER3_SPLIT_CC" && r.amount_paise) return r.amount_paise;
  return r.debit_paise || r.amount_paise || 0;
}
