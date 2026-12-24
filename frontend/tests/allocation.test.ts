import { describe, expect, it } from "vitest";
import { allocationLabel, allocationOf, tdsBridge } from "../src/lib/allocation";

const format = (paise: number) => `₹${(paise / 100).toLocaleString("en-IN")}`;

describe("bill allocation", () => {
  it("reports partial and complete payment totals", () => {
    expect(allocationOf({ ocr_amount_paise: 10_000_000, linked_paise: 4_000_000 })).toEqual({
      status: "partial",
      remainingPaise: 6_000_000,
    });
    expect(allocationLabel({ ocr_amount_paise: 10_000_000, linked_paise: 4_000_000 }, format)).toContain(
      "Partly linked"
    );
    expect(allocationOf({ ocr_amount_paise: 10_000_000, linked_paise: 10_000_000 }).status).toBe(
      "complete"
    );
  });

  it("allows one rupee of rounding and detects over-allocation", () => {
    expect(allocationOf({ ocr_amount_paise: 10_000_000, linked_paise: 9_999_900 }).status).toBe(
      "complete"
    );
    expect(allocationOf({ ocr_amount_paise: 10_000_000, linked_paise: 11_000_000 }).status).toBe(
      "over"
    );
    expect(
      allocationLabel({ ocr_amount_paise: 10_000_000, linked_paise: 11_000_000 }, format)
    ).toContain("Over-linked by");
  });

  it("does not label an unparsed but linked bill as partially allocated", () => {
    expect(allocationOf({ ocr_amount_paise: 0, linked_paise: 4_000_000 }).status).toBe("complete");
    expect(allocationOf({ ocr_amount_paise: 0, linked_paise: 0 }).status).toBe("unlinked");
  });

  it("does not imply human review from allocation alone", () => {
    expect(allocationLabel({ ocr_amount_paise: 0, linked_paise: 4_000_000 }, format)).not.toMatch(
      /vouched|verified/i
    );
    expect(allocationLabel({ ocr_amount_paise: 4_000_000, linked_paise: 4_000_000 }, format)).not.toMatch(
      /vouched|verified/i
    );
  });

  it("identifies a gross-to-bank TDS bridge", () => {
    expect(tdsBridge(6_000_000, 5_880_000)).toEqual({ tdsPaise: 120_000 });
    expect(tdsBridge(5_880_000, 6_000_000)).toBeNull();
  });
});
