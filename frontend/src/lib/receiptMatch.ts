/** Pure helpers that connect an OCR'd bill to the expense rows it probably belongs to. */
import { formatInrFromPaise } from "../api/client";
import { allocationOf } from "./allocation";

export interface ExpenseCandidate {
  id: number;
  vendor: string;
  amountPaise: number;
  date: string; // ISO yyyy-mm-dd, "" when unknown
  description: string;
  label: string;
  monthKey?: string;
  /** Whole bank payment this row is one share of (split match); a single bill may cover it. */
  groupTotalPaise?: number;
  linkedVoucherId?: number;
  /** The link to linkedVoucherId was saved by hand in this session, not merely suggested. */
  linkSaved?: boolean;
  bankAmountPaise?: number;
  tdsPaise?: number;
}

export interface Suggestion {
  expense: ExpenseCandidate;
  score: number;
  reasons: string[];
}

export interface SplitSuggestion {
  expenses: ExpenseCandidate[];
  totalPaise: number;
  reasons: string[];
}

export interface MoneyFigure {
  paise: number;
  text: string;
}

const MAX_PAISE = 1_00_00_000 * 100; // Rs 1 crore, mirrors the backend cap
const STOPWORDS = new Set([
  "the", "and", "for", "pvt", "ltd", "private", "limited", "services", "service", "enterprises",
  "enterprise", "traders", "trading", "works", "sanvi", "sowparnika", "phase", "apartment", "apartments",
  "association", "owners", "bill", "invoice", "total", "amount", "payment", "charges",
]);

const DATE_LIKE = /\d{1,2}[/\-.]\d{1,2}[/\-.]\d{2,4}/g;
// Not glued to letters (GSTIN/PAN digits) or longer digit runs (phone numbers); "Rs.500" is allowed.
const MONEY = /(?<![A-Za-z\d,])(?<!\d\.)(\d{1,3}(?:,\d{2,3})+(?:\.\d{1,2})?|\d{2,8}(?:\.\d{1,2})?)(?![A-Za-z\d,])/g;

function tokens(text: string): Set<string> {
  const out = new Set<string>();
  for (const t of (text || "").toLowerCase().split(/[^a-z0-9]+/)) {
    if (t.length >= 3 && !STOPWORDS.has(t) && !/^\d+$/.test(t)) out.add(t);
  }
  return out;
}

function toPaise(raw: string): number {
  return Math.round(Number(raw.replace(/,/g, "")) * 100);
}

/** Money-looking figures in free text, minus dates, phone numbers and bare years. In reading order. */
export function moneyFigures(text: string, limit = 12): MoneyFigure[] {
  const cleaned = (text || "").replace(DATE_LIKE, " ");
  const seen = new Set<number>();
  const out: MoneyFigure[] = [];
  for (const m of cleaned.matchAll(MONEY)) {
    const raw = m[1];
    if (/^20\d\d$/.test(raw)) continue; // a bare year, not Rs 2,0xx
    const paise = toPaise(raw);
    if (!Number.isFinite(paise) || paise < 100_00 || paise > MAX_PAISE || seen.has(paise)) continue;
    seen.add(paise);
    out.push({ paise, text: raw });
    if (out.length >= limit) break;
  }
  return out;
}

function daysBetween(a: string, b: string): number | null {
  const x = Date.parse(a);
  const y = Date.parse(b);
  if (Number.isNaN(x) || Number.isNaN(y)) return null;
  return Math.abs(Math.round((x - y) / 86_400_000));
}

/** Rank expenses that this bill could be the receipt for. Needs an amount or vendor signal to qualify. */
export function suggestExpenses(voucher: any, candidates: ExpenseCandidate[], limit = 3): Suggestion[] {
  if (!voucher || !candidates.length) return [];
  const billPaise: number = voucher.ocr_amount_paise || 0;
  const rawText: string = voucher.ocr_raw_text || "";
  const textFigures = new Set(moneyFigures(rawText, 60).map((f) => f.paise));
  const billTokens = tokens(`${voucher.ocr_vendor || ""} ${rawText} ${voucher.file_name || ""}`);

  const ranked: Suggestion[] = [];
  for (const exp of candidates) {
    let score = 0;
    let signal = false;
    const reasons: string[] = [];

    if (billPaise > 0 && billPaise === exp.amountPaise) {
      score += 60; signal = true; reasons.push("Amount matches");
    } else if (billPaise > 0 && exp.amountPaise > 0 && Math.abs(billPaise - exp.amountPaise) / exp.amountPaise <= 0.01) {
      score += 30; signal = true; reasons.push("Amount within 1%");
    } else if (exp.amountPaise > 0 && textFigures.has(exp.amountPaise)) {
      score += 50; signal = true; reasons.push("Amount found in bill text");
    }

    const vendorTokens = tokens(exp.vendor);
    if (vendorTokens.size) {
      let hit = 0;
      vendorTokens.forEach((t) => { if (billTokens.has(t)) hit += 1; });
      if (hit > 0) {
        score += Math.round(30 * (hit / vendorTokens.size));
        signal = true;
        reasons.push("Vendor name on bill");
      }
    }

    const gap = voucher.ocr_date && exp.date ? daysBetween(voucher.ocr_date, exp.date) : null;
    if (gap !== null && gap <= 20) {
      score += 10;
      reasons.push(gap === 0 ? "Same date" : `Date within ${gap} day${gap === 1 ? "" : "s"}`);
    }

    if (signal && score >= 30) ranked.push({ expense: exp, score, reasons });
  }
  ranked.sort((a, b) => b.score - a.score || a.expense.id - b.expense.id);
  return ranked.slice(0, limit);
}

export interface VoucherRank {
  voucher: any;
  score: number;
  reasons: string[];
  shared: boolean;
}

/**
 * The reverse of suggestExpenses: given the expense a person selected, which unlinked bills probably belong to it.
 * Bills with nothing readable never appear here; they stay reachable by eye in the thumbnail strip.
 */
export function rankVouchersForExpense(expense: ExpenseCandidate, vouchers: any[], limit = 5): VoucherRank[] {
  if (!expense || !vouchers.length) return [];
  const vendorTokens = tokens(expense.vendor);
  const ranked: VoucherRank[] = [];
  for (const voucher of vouchers) {
    const shared = Boolean(voucher.is_linked);
    const allocation = allocationOf(voucher);
    if (shared && allocation.status !== "partial") continue;
    const rawText: string = voucher.ocr_raw_text || "";
    const billPaise: number = voucher.ocr_amount_paise || 0;
    let score = 0;
    let signal = false;
    let vendorMatched = false;
    const reasons: string[] = [];

    if (billPaise > 0 && billPaise === expense.amountPaise) {
      score += 60; signal = true; reasons.push("Amount matches");
    } else if (billPaise > 0 && expense.groupTotalPaise && billPaise === expense.groupTotalPaise) {
      score += 50; signal = true; reasons.push("Bill total equals the bank payment this row is part of");
    } else if (billPaise > 0 && expense.amountPaise > 0 && Math.abs(billPaise - expense.amountPaise) / expense.amountPaise <= 0.01) {
      score += 30; signal = true; reasons.push("Amount within 1%");
    } else if (expense.amountPaise > 0 && moneyFigures(rawText, 60).some((f) => f.paise === expense.amountPaise)) {
      score += 50; signal = true; reasons.push("Amount found in bill text");
    }

    if (vendorTokens.size) {
      const billTokens = tokens(`${voucher.ocr_vendor || ""} ${rawText} ${voucher.file_name || ""}`);
      let hit = 0;
      vendorTokens.forEach((t) => { if (billTokens.has(t)) hit += 1; });
      if (hit > 0) {
        score += Math.round(30 * (hit / vendorTokens.size));
        signal = true;
        vendorMatched = true;
        reasons.push("Vendor name on bill");
      }
    }

    if (shared) {
      if (!vendorMatched) continue;
      if (allocation.remainingPaise === expense.amountPaise) {
        score += 40;
        signal = true;
        reasons.push(
          `Remaining ${formatInrFromPaise(allocation.remainingPaise)} matches this payment`
        );
      }
    }

    const gap = voucher.ocr_date && expense.date ? daysBetween(voucher.ocr_date, expense.date) : null;
    if (gap !== null && gap <= 20) {
      score += 10;
      reasons.push(gap === 0 ? "Same date" : `Date within ${gap} day${gap === 1 ? "" : "s"}`);
    }

    if (signal && score >= 30) ranked.push({ voucher, score, reasons, shared });
  }
  ranked.sort((a, b) => b.score - a.score || a.voucher.id - b.voucher.id);
  return ranked.slice(0, limit);
}

function* subsets<T>(items: T[], size: number, start = 0, acc: T[] = []): Generator<T[]> {
  if (acc.length === size) { yield acc; return; }
  for (let i = start; i < items.length; i++) yield* subsets(items, size, i + 1, [...acc, items[i]]);
}

/**
 * One invoice paid in several instalments: 2-6 same-vendor expenses whose amounts add up to a figure
 * on the bill (its amount, or any total in its text). Only offered when the vendor is on the bill.
 */
export function suggestSplitGroups(voucher: any, candidates: ExpenseCandidate[], limit = 2): SplitSuggestion[] {
  if (!voucher || candidates.length < 2) return [];
  const rawText: string = voucher.ocr_raw_text || "";
  const billTokens = tokens(`${voucher.ocr_vendor || ""} ${rawText} ${voucher.file_name || ""}`);
  const targets = new Set<number>(moneyFigures(rawText, 40).map((f) => f.paise));
  const billAmount = voucher.ocr_amount_paise || 0;
  if (billAmount > 0) {
    targets.add(billAmount);
    targets.add(Math.round((billAmount * 99) / 100));
    targets.add(Math.round((billAmount * 98) / 100));
  }
  if (!targets.size) return [];

  // group by vendor key, keep groups whose vendor is named on the bill
  const groups = new Map<string, ExpenseCandidate[]>();
  for (const c of candidates) {
    if (c.linkedVoucherId && c.linkedVoucherId !== voucher.id) continue;
    const vt = [...tokens(c.vendor)];
    if (!vt.length || !vt.some((t) => billTokens.has(t))) continue;
    const key = vt.sort().join(" ");
    groups.set(key, [...(groups.get(key) || []), c]);
  }
  const out: SplitSuggestion[] = [];
  for (const pool of groups.values()) {
    const capped = pool.slice(0, 12);
    for (let size = 2; size <= Math.min(6, capped.length); size++) {
      for (const combo of subsets(capped, size)) {
        const total = combo.reduce((a, c) => a + c.amountPaise, 0);
        if (![...targets].some((target) => Math.abs(target - total) <= 100)) continue;
        const alreadyLinked = combo
          .filter((candidate) => voucher.id != null && candidate.linkedVoucherId === voucher.id)
          .reduce((sum, candidate) => sum + candidate.amountPaise, 0);
        if (voucher.id != null && combo.every((candidate) => candidate.linkedVoucherId === voucher.id)) continue;
        const linkedPaise = voucher.linked_paise ?? alreadyLinked;
        if (billAmount > 0 && linkedPaise + total - alreadyLinked > billAmount + 100) continue;
        const difference = billAmount - total;
        const amountReason = billAmount <= 0
          ? `${size} payments match a figure in the bill text; review the total`
          : difference === 0
            ? `${size} payments add up to the bill total`
            : Math.abs(difference) <= 100
              ? `Payments differ from the bill total by ${formatInrFromPaise(Math.abs(difference))}; review rounding`
              : `Payments differ from the bill total by ${formatInrFromPaise(Math.abs(difference))}; possible TDS or other difference, review`;
        out.push({
          expenses: combo,
          totalPaise: total,
          reasons: [amountReason, "Vendor name on bill"],
        });
      }
    }
  }
  out.sort((a, b) => a.expenses.length - b.expenses.length || a.expenses[0].id - b.expenses[0].id);
  return out.slice(0, limit);
}

/** Expense rows that still lack a receipt, from the month-detail payload. */
export function buildExpenseCandidates(
  detail: { month_key?: string; unmatched_expenses?: any[]; matched?: any[] } | null,
  formatInr: (paise: number) => string
): ExpenseCandidate[] {
  if (!detail) return [];
  const make = (id: number, vendor: string, description: string, paise: number, date: string): ExpenseCandidate => ({
    id,
    vendor: vendor || "",
    amountPaise: paise || 0,
    date: date || "",
    description: description || "",
    label: `${vendor || description || "expense"} · ${formatInr(paise || 0)}`,
  });
  const splitTotal = (r: any): number | undefined =>
    r.match_tier === "TIER3_SPLIT_CC" && r.debit_paise > 0 ? r.debit_paise : undefined;
  const out: ExpenseCandidate[] = [];
  for (const e of detail.unmatched_expenses || []) {
    const candidate = make(e.id, e.vendor_name, e.description, e.amount_paise, e.txn_date);
    candidate.monthKey = e.month_key || detail.month_key;
    if (e.voucher_id) candidate.linkedVoucherId = e.voucher_id;
    out.push(candidate);
  }
  for (const r of detail.matched || []) {
    if (r.expense_entry_id && r.match_tier !== "PETTY_CASH") {
      const candidate = make(r.expense_entry_id, r.vendor_name, r.description, r.amount_paise, r.expense_date || r.bank_date);
      candidate.monthKey = r.expense_month_key || detail.month_key;
      if (r.voucher_id) candidate.linkedVoucherId = r.voucher_id;
      if (r.tds_paise > 0) {
        candidate.bankAmountPaise = r.debit_paise;
        candidate.tdsPaise = r.tds_paise;
      }
      out.push({ ...candidate, groupTotalPaise: splitTotal(r) });
    }
  }
  return out;
}
