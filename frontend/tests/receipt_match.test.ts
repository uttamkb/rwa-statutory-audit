import { describe, expect, it } from "vitest";
import { buildExpenseCandidates, moneyFigures, rankVouchersForExpense, suggestExpenses, suggestSplitGroups, type ExpenseCandidate } from "../src/lib/receiptMatch";

const exp = (id: number, vendor: string, amountPaise: number, date = ""): ExpenseCandidate => ({
  id, vendor, amountPaise, date, description: "", label: `${vendor}`,
});

describe("moneyFigures", () => {
  it("keeps amounts, drops dates, years, phone numbers and tiny values", () => {
    const text = "Dt 01/04/2026 Mob 9900377329 Year 2026 Qty 12 Rate 1,07,300 Total 42,000.50 GST 29EHCPS2767H1Z";
    expect(moneyFigures(text).map((f) => f.paise)).toEqual([10_730_000, 4_200_050]);
  });
  it("reads amounts written as Rs.500 but not digits glued to letters", () => {
    expect(moneyFigures("Rs.500 only, GSTIN 29EHCPS2767H1Z, PAN EHCPS2767H").map((f) => f.paise)).toEqual([50_000]);
  });
  it("de-duplicates repeated figures", () => {
    expect(moneyFigures("42,000 42,000 42,000")).toHaveLength(1);
  });
});

describe("suggestExpenses", () => {
  it("ranks exact amount + vendor above a lone vendor match", () => {
    const voucher = { ocr_amount_paise: 4_200_000, ocr_vendor: "Surya Power Corp", ocr_raw_text: "Surya Power Corp Grand Total 42,000", file_name: "p.jpg" };
    const s = suggestExpenses(voucher, [exp(1, "Surya Power", 1_000_00), exp(2, "Surya Power", 4_200_000), exp(3, "Amazon", 4_200_000)]);
    expect(s.map((x) => x.expense.id)).toEqual([2, 3, 1]);
    expect(s[0].reasons).toContain("Amount matches");
  });

  it("finds an expense for an UNPARSED bill from the figure inside its text", () => {
    const voucher = { ocr_amount_paise: 0, ocr_vendor: "", ocr_raw_text: "Cash memo\nGowtham\n25,000 only", file_name: "photo_1.jpg" };
    const s = suggestExpenses(voucher, [exp(7, "Gowtham Lawyer", 2_500_000), exp(8, "Surya Power", 3_639_600)]);
    expect(s).toHaveLength(1);
    expect(s[0].expense.id).toBe(7);
    expect(s[0].reasons).toEqual(expect.arrayContaining(["Amount found in bill text", "Vendor name on bill"]));
  });

  it("never suggests on date alone and caps at three", () => {
    const voucher = { ocr_amount_paise: 0, ocr_vendor: "", ocr_raw_text: "nothing useful", ocr_date: "2026-04-05", file_name: "p.jpg" };
    expect(suggestExpenses(voucher, [exp(1, "Anyone", 100_00, "2026-04-05")])).toEqual([]);
    const many = [1, 2, 3, 4, 5].map((i) => exp(i, "Acme", 5_000_00));
    const v2 = { ocr_amount_paise: 5_000_00, ocr_raw_text: "", file_name: "p.jpg" };
    expect(suggestExpenses(v2, many)).toHaveLength(3);
  });
});

describe("buildExpenseCandidates", () => {
  it("keeps linked expenses and records their voucher id", () => {
    const detail = {
      unmatched_expenses: [
        { id: 1, vendor_name: "A", amount_paise: 100_00, txn_date: "2026-04-01", voucher_id: null },
        { id: 2, vendor_name: "B", amount_paise: 200_00, txn_date: "2026-04-02", voucher_id: 9 },
      ],
      matched: [
        { expense_entry_id: 3, vendor_name: "C", amount_paise: 300_00, bank_date: "2026-04-03", voucher_id: null },
        { expense_entry_id: 4, vendor_name: "D", amount_paise: 400_00, bank_date: "2026-04-04", voucher_id: 5 },
      ],
    };
    const candidates = buildExpenseCandidates(detail, (p) => `₹${p / 100}`);
    expect(candidates.map((c) => c.id)).toEqual([1, 2, 3, 4]);
    expect(candidates.find((c) => c.id === 2)?.linkedVoucherId).toBe(9);
    expect(candidates.find((c) => c.id === 4)?.linkedVoucherId).toBe(5);
    expect(buildExpenseCandidates(null, () => "")).toEqual([]);
  });

  it("does not ask for a bill for a petty-cash top-up", () => {
    const matched = [
      { expense_entry_id: 3, vendor_name: "Caretaker", amount_paise: 500_00, match_tier: "PETTY_CASH", voucher_id: null },
    ];
    expect(buildExpenseCandidates({ matched }, () => "")).toEqual([]);
  });
});

describe("suggestSplitGroups", () => {
  const bill = { ocr_raw_text: "AS Security Solution Tax Invoice Grand Total 36,500.00", ocr_amount_paise: 3_650_000, file_name: "inv.pdf" };

  it("offers two same-vendor payments that add up to the bill total", () => {
    const got = suggestSplitGroups(bill, [
      exp(1, "AS Security Solution", 1_000_000), exp(2, "AS Security Solution", 2_650_000),
      exp(3, "AS Security Solution", 500_000), exp(4, "Other Vendor", 2_650_000),
    ]);
    expect(got).toHaveLength(1);
    expect(got[0].expenses.map((e) => e.id)).toEqual([1, 2]);
    expect(got[0].totalPaise).toBe(3_650_000);
  });

  it("ignores sums that do not match, other vendors, and vendors not on the bill", () => {
    expect(suggestSplitGroups(bill, [exp(1, "AS Security Solution", 1_000_000), exp(2, "AS Security Solution", 2_000_000)])).toEqual([]);
    expect(suggestSplitGroups(bill, [exp(1, "Zeta Traders", 1_000_000), exp(2, "Zeta Traders", 2_650_000)])).toEqual([]);
  });
});

describe("rankVouchersForExpense", () => {
  const bescom = exp(98, "BESCOM", 9_830_700, "2026-04-08");
  const v = (id: number, extra: Record<string, any> = {}) => ({
    id, voucher_code: `V${id}`, file_name: `f${id}.jpg`, ocr_vendor: "", ocr_raw_text: "", ocr_amount_paise: 0,
    ocr_date: "", is_linked: false, ...extra,
  });
  it("puts the bill that shows the amount ahead of a vendor-only bill", () => {
    const out = rankVouchersForExpense(bescom, [
      v(1, { ocr_raw_text: "BESCOM electricity" }),
      v(2, { ocr_raw_text: "Total 98,307.00" }),
    ]);
    expect(out.map((r) => r.voucher.id)).toEqual([2, 1]);
    expect(out[0].reasons).toContain("Amount found in bill text");
  });
  it("never shortlists linked bills or bills with no readable text", () => {
    const out = rankVouchersForExpense(bescom, [
      v(1, { ocr_raw_text: "BESCOM 98,307.00", is_linked: true }),
      v(2),
    ]);
    expect(out).toEqual([]);
  });
  it("ranks a partly linked bill when its remaining balance matches the payment", () => {
    const expense = exp(99, "Acme Services", 6_000_000);
    const partialBill = v(10, {
      is_linked: true,
      ocr_amount_paise: 10_000_000,
      linked_paise: 4_000_000,
      ocr_vendor: "Acme Services",
    });
    const [rank] = rankVouchersForExpense(expense, [partialBill]);
    expect(rank.shared).toBe(true);
    expect(rank.reasons).toContain("Remaining ₹60,000.00 matches this payment");
  });
  it("does not rank fully allocated or over-allocated bills", () => {
    const expense = exp(99, "Acme Services", 6_000_000);
    expect(
      rankVouchersForExpense(expense, [
        v(10, {
          is_linked: true,
          ocr_amount_paise: 10_000_000,
          linked_paise: 10_000_000,
          ocr_vendor: "Acme Services",
        }),
        v(11, {
          is_linked: true,
          ocr_amount_paise: 10_000_000,
          linked_paise: 11_000_000,
          ocr_vendor: "Acme Services",
        }),
      ])
    ).toEqual([]);
  });
  it("keeps equal scores in id order and honours the limit", () => {
    const bills = [3, 1, 2].map((id) => v(id, { ocr_raw_text: "BESCOM" }));
    expect(rankVouchersForExpense(bescom, bills).map((r) => r.voucher.id)).toEqual([1, 2, 3]);
    expect(rankVouchersForExpense(bescom, bills, 2)).toHaveLength(2);
  });
  it("returns [] for no bills", () => {
    expect(rankVouchersForExpense(bescom, [])).toEqual([]);
  });
});

describe("one bill behind a 5-row split payment", () => {
  const rows = [1, 2, 3, 4, 5].map((i) => exp(i, "SK Security Services", 6_000_000 + i));
  const total = rows.reduce((a, r) => a + r.amountPaise, 0);
  const bill = { id: 9, ocr_amount_paise: total, ocr_vendor: "SK Security Services", ocr_raw_text: "SK Security Services invoice", file_name: "sk.pdf" };

  it("offers the bill's 5 rows as one group", () => {
    const g = suggestSplitGroups(bill, rows);
    expect(g[0].expenses.map((e) => e.id)).toEqual([1, 2, 3, 4, 5]);
  });
  it("shortlists the bill for a row whose bank payment equals the bill total", () => {
    const row = { ...rows[0], groupTotalPaise: total };
    expect(rankVouchersForExpense(row, [bill]).map((r) => r.voucher.id)).toEqual([9]);
    expect(rankVouchersForExpense(rows[0], [bill])[0].reasons.join()).not.toMatch(/bank payment/);
  });

  it("keeps a split suggestion when one member is already linked to this bill", () => {
    const bill = { id: 20, ocr_amount_paise: 10_000_000, ocr_vendor: "Acme Services", ocr_raw_text: "", file_name: "acme.pdf" };
    const got = suggestSplitGroups(bill, [
      { ...exp(1, "Acme Services", 4_000_000), linkedVoucherId: bill.id },
      exp(2, "Acme Services", 6_000_000),
    ]);
    expect(got[0].expenses.map((candidate) => candidate.id)).toEqual([1, 2]);
  });

  it("does not suggest groups that would over-allocate a partly or fully linked bill", () => {
    const bill = { id: 20, ocr_amount_paise: 10_000_000, ocr_vendor: "Acme Services", ocr_raw_text: "", file_name: "acme.pdf" };
    const linked = { ...exp(1, "Acme Services", 4_000_000), linkedVoucherId: bill.id };
    const remainder = exp(2, "Acme Services", 6_000_000);
    const unrelated = exp(3, "Acme Services", 4_000_000);
    const partial = { ...bill, linked_paise: 4_000_000 };
    expect(suggestSplitGroups(partial, [linked, remainder, unrelated]).map((group) => group.expenses.map((row) => row.id))).toEqual([[1, 2]]);
    expect(suggestSplitGroups({ ...bill, linked_paise: 10_000_000 }, [unrelated, remainder])).toEqual([]);
  });

  it("suggests net-of-TDS and one-rupee-rounded totals, but not unrelated vendors", () => {
    const tdsBill = { id: 21, ocr_amount_paise: 6_000_000, ocr_vendor: "Acme Services", ocr_raw_text: "", file_name: "acme.pdf" };
    const tdsSuggestion = suggestSplitGroups(tdsBill, [
        exp(1, "Acme Services", 2_000_000),
        exp(2, "Acme Services", 3_880_000),
      ]);
    expect(tdsSuggestion).toHaveLength(1);
    expect(tdsSuggestion[0].reasons.join(" ")).toMatch(/possible TDS.*review/i);
    expect(tdsSuggestion[0].reasons.join(" ")).not.toMatch(/add up to the bill total/i);
    const roundedBill = { id: 22, ocr_amount_paise: 10_000_000, ocr_vendor: "Acme Services", ocr_raw_text: "", file_name: "acme.pdf" };
    expect(
      suggestSplitGroups(roundedBill, [
        exp(3, "Acme Services", 5_000_000),
        exp(4, "Acme Services", 5_000_050),
      ])
    ).toHaveLength(1);
    expect(
      suggestSplitGroups(roundedBill, [
        exp(5, "Zeta Traders", 5_000_000),
        exp(6, "Zeta Traders", 5_000_000),
      ])
    ).toEqual([]);
  });
});
