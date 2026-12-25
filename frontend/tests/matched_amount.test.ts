import { describe, expect, it } from "vitest";
import { matchedRowAmountPaise } from "../src/lib/findings";

describe("matchedRowAmountPaise", () => {
  it("shows each split row's own amount, not the whole bank debit", () => {
    expect(
      matchedRowAmountPaise({ match_tier: "TIER3_SPLIT_CC", debit_paise: 31719300, amount_paise: 6343860 }),
    ).toBe(6343860);
  });
  it("keeps the bank debit for one-to-one matches", () => {
    expect(
      matchedRowAmountPaise({ match_tier: "TIER1_EXACT", debit_paise: 500000, amount_paise: 500000 }),
    ).toBe(500000);
  });
  it("keeps the net bank debit for TDS matches", () => {
    expect(
      matchedRowAmountPaise({ match_tier: "TIER3_TDS_NET", debit_paise: 90000, amount_paise: 100000 }),
    ).toBe(90000);
  });
  it("falls back to bank debit when no register row is attached", () => {
    expect(matchedRowAmountPaise({ match_tier: "TIER3_SPLIT_CC", debit_paise: 700, amount_paise: 0 })).toBe(700);
  });

  it("shows the bank payment for a grouped split row", () => {
    expect(
      matchedRowAmountPaise({ match_tier: "TIER3_SPLIT_CC", debit_paise: 31719300, amount_paise: 6343860, split_items: [{}, {}] })
    ).toBe(31719300);
  });
});

import { groupSplitMatches } from "../src/lib/findings";

describe("groupSplitMatches", () => {
  const split = (match_id: number, exp: number, code: string | null) => ({
    match_id, match_tier: "TIER3_SPLIT_CC", bank_txn_id: 7, debit_paise: 500, amount_paise: 100,
    expense_entry_id: exp, voucher_code: code, voucher_id: code ? exp : null, bank_date: "2026-04-01",
  });
  const one = { match_id: 50, match_tier: "TIER1_EXACT", bank_txn_id: 8, debit_paise: 9, amount_paise: 9, expense_entry_id: 99 };

  it("shows one split payment as a single row holding all its register entries", () => {
    const out = groupSplitMatches([split(1, 11, "V1"), one, split(2, 12, null), split(3, 13, "V3")]);
    expect(out).toHaveLength(2);
    const g = out.find((r) => r.split_items)!;
    expect(g.split_items!.map((i: any) => i.expense_entry_id)).toEqual([11, 12, 13]);
    expect(g.debit_paise).toBe(500);
    expect(g.expense_entry_id).toBeNull();
    expect(g.voucher_code).toBeNull(); // not every entry has a bill yet
  });
  it("is green only when every entry has a bill", () => {
    const g = groupSplitMatches([split(1, 11, "V1"), split(2, 12, "V2")])[0];
    expect(g.voucher_code).toBe("V1, V2");
  });
  it("leaves a lone split entry as a normal row", () => {
    expect(groupSplitMatches([split(1, 11, null)])[0].split_items).toBeUndefined();
  });
});
