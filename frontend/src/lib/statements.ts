const LABELS: Record<string, string> = {
  MAINTENANCE: "Maintenance collection",
  INTEREST: "Interest",
  CORPUS_FUND: "Corpus fund",
  REFUND: "Refund / reversal",
  TRANSFER: "Own-account transfer (not income)",
  OTHER: "Other receipt",
};

export function incomeCategoryLabel(category: string): string {
  return LABELS[category] ?? category;
}
