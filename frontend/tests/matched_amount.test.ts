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
});
