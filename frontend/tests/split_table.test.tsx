// @vitest-environment jsdom
import { describe, expect, it, vi } from "vitest";
import React from "react";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { renderToStaticMarkup } from "react-dom/server";
import { ExceptionTable } from "../src/components/ExceptionTable";

const row = (i: number) => ({
  match_id: i, match_tier: "TIER3_SPLIT_CC", bank_txn_id: 7, debit_paise: 31719300, amount_paise: 6343860,
  bank_date: "2026-04-05", narration: "NEFT/SKsecurities", fund_type: "OPERATING", expense_entry_id: 100 + i,
  source_row_no: 110 + i, vendor_name: "SK SECURITY SERVICES", category: "Housekeeping", description: "salary",
  voucher_code: i === 1 ? "VCH-1" : null, voucher_id: i === 1 ? 1 : null, status: "MATCHED", notes: "",
});

describe("Resolving a debit against a register row", () => {
  it("warns about a different amount and saves only on the second Save", async () => {
    const onResolve = vi.fn().mockResolvedValue(undefined);
    render(
      <ExceptionTable
        title="Unrecorded"
        kind="unrecorded"
        rows={[{ id: 5, txn_date: "2026-04-05", debit_paise: 31530000, narration: "NEFT/GUARD", near_match_hint: "Possible split payment" }]}
        unmatchedExpensesPool={[{ id: 9, source_row_no: 4, txn_date: "2026-04-05", amount_paise: 100000, vendor_name: "Guard" }]}
        selectedExpenseId={null}
        onSelectExpense={() => {}}
        onResolveBankDebit={onResolve}
      />
    );
    expect(screen.getByText("Possible split payment")).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Resolve" }));
    fireEvent.change(screen.getByLabelText("Resolution type"), { target: { value: "MATCH_REGISTER" } });
    fireEvent.change(screen.getByLabelText("Matching register entry"), { target: { value: "9" } });
    fireEvent.change(screen.getByLabelText("Auditor note"), { target: { value: "checked" } });
    fireEvent.click(screen.getByRole("button", { name: "Save Override" }));
    expect(screen.getByRole("alert").textContent).toMatch(/amounts differ/i);
    expect(onResolve).not.toHaveBeenCalled();
    fireEvent.click(await screen.findByRole("button", { name: "Save Override" }));
    await waitFor(() => expect(onResolve).toHaveBeenCalledWith(5, "MATCHED", "checked", 9));
  });
});

describe("Matched table with a split payment", () => {
  it.each(["matched", "unmatched", "split"] as const)(
    "keeps the linked bill action available on the selected %s entry",
    (kind) => {
      const html = renderToStaticMarkup(
        <ExceptionTable
          title="Ledger"
          kind={kind === "unmatched" ? "unmatched" : "matched"}
          rows={kind === "split" ? [row(1), row(2)] : [{ ...row(1), id: 101, match_tier: "TIER1_EXACT" }]}
          selectedExpenseId={101}
          onSelectExpense={() => {}}
        />,
      );
      expect(html).toMatch(/aria-pressed="true"[^>]*>View \/ Change Bill<\/button>/);
      expect(html).not.toContain(">Selected</button>");
    },
  );

  it("shows ONE row for the bank payment, with its 5 entries inside", () => {
    const html = renderToStaticMarkup(
      <ExceptionTable title="Matched" kind="matched" rows={[1, 2, 3, 4, 5].map(row)} selectedExpenseId={null} onSelectExpense={() => {}} />,
    );
    expect((html.match(/<tr[ >]/g) || []).length).toBe(2); // header + one data row
    expect(html).toContain("One bank payment covering 5 register entries");
    expect(html).toContain("1 of 5 bills attached");
    const n = (html.match(/3,17,193\.00/g) || []).length;
    expect(n).toBeGreaterThanOrEqual(1);
    expect(html).not.toMatch(/(3,17,193\.00[\s\S]*){3}/); // never once per entry
  });

  it("shows amber allocation status instead of a green badge for partial bills", () => {
    const partial = {
      ...row(1),
      match_tier: "TIER1_EXACT",
      voucher_id: 1,
      voucher_code: "VCH-1",
      voucher_ocr_amount_paise: 10_000_000,
      voucher_linked_paise: 4_000_000,
    };
    const html = renderToStaticMarkup(
      <ExceptionTable
        title="Matched"
        kind="matched"
        rows={[partial]}
        selectedExpenseId={null}
        onSelectExpense={() => {}}
      />
    );
    expect(html).toContain("Partly linked");
    expect(html).toContain("VCH-1");
    expect(html).not.toContain("Green");
  });

  it("keeps a fully allocated bill suggested until verified", () => {
    const complete = {
      ...row(1),
      match_tier: "TIER1_EXACT",
      voucher_id: 1,
      voucher_code: "VCH-1",
      voucher_ocr_amount_paise: 10_000_000,
      voucher_linked_paise: 10_000_000,
    };
    const html = renderToStaticMarkup(
      <ExceptionTable
        title="Matched"
        kind="matched"
        rows={[complete]}
        selectedExpenseId={null}
        onSelectExpense={() => {}}
      />
    );
    expect(html).toContain("Suggested · Needs review · VCH-1");
    expect(html).toContain("Fully allocated");
  });
});
