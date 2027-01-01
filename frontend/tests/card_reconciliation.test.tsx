// @vitest-environment jsdom
import React from "react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { AuditApiClient } from "../src/api/client";
import { CardReconciliation } from "../src/components/CardReconciliation";

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
});

const cardMonth = {
  month_key: "2026-04",
  statements: [{
    id: 1, period_start: "2026-03-17", period_end: "2026-04-16",
    opening_paise: 50000, purchases_paise: 30000, payments_credits_paise: 55000,
    total_due_paise: 25000, card_ref: null, complete: true, active: 1,
    issues: [], balance_status: "balanced", settlement_status: "review", bank_txn_id: null,
    candidate_bank_payments: [], lines: [],
  }],
  purchases: [
    { line_id: 1, statement_active: true, expense_entry_id: 9, txn_date: "2026-04-01", merchant: "Shop",
      amount_paise: 10000, purchase_status: "matched", receipt_status: "auto_verified",
      voucher_id: 4, candidate_expense_ids: [], candidate_voucher_ids: [] },
    { line_id: 2, statement_active: true, expense_entry_id: 9, txn_date: "2026-04-02", merchant: "Cafe",
      amount_paise: 10000, purchase_status: "matched", receipt_status: "unlinked",
      voucher_id: null, candidate_expense_ids: [], candidate_voucher_ids: [] },
    { line_id: null, statement_active: false, expense_entry_id: 10, txn_date: "2026-04-25", merchant: "Pending",
      amount_paise: 10000, purchase_status: "pending", receipt_status: "unlinked",
      voucher_id: null, candidate_expense_ids: [], candidate_voucher_ids: [] },
  ],
  allocations: [{ expense_entry_id: 9, txn_date: "2026-04-03", amount_paise: 30000,
    months: { "2026-03": 20000, "2026-04": 10000 }, review_status: "proposed" }],
  available_expenses: [{ id: 9, txn_date: "2026-04-03", month_key: "2026-04", vendor_name: "Various", description: "Grouped", amount_paise: 30000 }],
  available_receipts: [{ id: 4, voucher_code: "VCH-4", file_name: "receipt.pdf", file_type: "pdf",
    ocr_vendor: "Shop", ocr_date: "2026-04-01", ocr_amount_paise: 10000, ocr_confidence: "MANUAL" }],
  unmatched_bank_payments: [],
};

describe("card reconciliation workbench", () => {
  it("shows original and proposed amounts and independently labelled evidence", async () => {
    const api = Object.assign(new AuditApiClient(), {
      getCardReconciliation: vi.fn().mockResolvedValue(cardMonth),
      setCardDecision: vi.fn(),
    });
    render(<CardReconciliation api={api} societyId={1} monthKey="2026-04" />);
    expect(await screen.findByText("Original tracker amount")).toBeTruthy();
    expect(screen.getByText("Proposed allocation")).toBeTruthy();
    expect(screen.getByText("Automatically verified")).toBeTruthy();
    expect(screen.getByText("Receipt missing")).toBeTruthy();
    expect(screen.getByText("Statement pending")).toBeTruthy();
  });

  it("shows a failed decision without changing the saved evidence", async () => {
    const api = Object.assign(new AuditApiClient(), {
      getCardReconciliation: vi.fn().mockResolvedValue(cardMonth),
      setCardDecision: vi.fn().mockRejectedValue(new Error("Evidence changed")),
    });
    render(<CardReconciliation api={api} societyId={1} monthKey="2026-04" />);
    fireEvent.click(await screen.findByRole("button", { name: /Undo receipt for Shop/i }));
    await waitFor(() => expect(screen.getByRole("alert").textContent).toContain("Evidence changed"));
    expect(screen.getByText("Automatically verified")).toBeTruthy();
  });

  it("allows an auditor to reject an ambiguous receipt suggestion", async () => {
    const suggested = {
      ...cardMonth,
      purchases: [{ ...cardMonth.purchases[1], receipt_status: "suggested", candidate_voucher_ids: [4] }],
    };
    const decide = vi.fn().mockResolvedValue(suggested);
    const changed = vi.fn().mockResolvedValue(undefined);
    const api = Object.assign(new AuditApiClient(), {
      getCardReconciliation: vi.fn().mockResolvedValue(suggested),
      setCardDecision: decide,
    });
    render(<CardReconciliation api={api} societyId={1} monthKey="2026-04" onChanged={changed} />);
    fireEvent.click(await screen.findByRole("button", { name: /Reject receipt suggestion VCH-4/i }));
    await waitFor(() => expect(decide).toHaveBeenCalledWith(1, expect.objectContaining({
      action: "reject_receipt_suggestion", target_id: 2, linked_ids: [4],
    })));
    await waitFor(() => expect(changed).toHaveBeenCalledOnce());
  });

  it("allows a stale tracker link on a current statement to be reviewed again", async () => {
    const stale = {
      ...cardMonth,
      purchases: [{ ...cardMonth.purchases[0], statement_active: true, expense_entry_id: null, purchase_status: "stale" }],
    };
    const api = Object.assign(new AuditApiClient(), {
      getCardReconciliation: vi.fn().mockResolvedValue(stale),
      setCardDecision: vi.fn(),
    });
    render(<CardReconciliation api={api} societyId={1} monthKey="2026-04" />);
    expect(await screen.findByRole("checkbox", { name: /Select charge Shop 1/i })).toBeTruthy();
    expect(screen.queryByRole("button", { name: "Undo tracker link" })).toBeNull();
  });

  it("shows bank card payments without a linked statement", async () => {
    const data = {
      ...cardMonth,
      unmatched_bank_payments: [{ id: 8, txn_date: "2026-04-25", month_key: "2026-04",
        narration: "SYNTHETIC CARD PAYMENT", debit_paise: 25000 }],
    };
    const api = Object.assign(new AuditApiClient(), {
      getCardReconciliation: vi.fn().mockResolvedValue(data),
      setCardDecision: vi.fn(),
    });
    render(<CardReconciliation api={api} societyId={1} monthKey="2026-04" />);
    expect(await screen.findByText("SYNTHETIC CARD PAYMENT")).toBeTruthy();
    expect(screen.getByText("Unmatched bank payments")).toBeTruthy();
  });

  it("discloses stale review evidence without presenting it as current", async () => {
    const data = {
      ...cardMonth,
      purchases: [{ ...cardMonth.purchases[0], receipt_status: "stale", voucher_id: null,
        stale_links: [{ link_type: "receipt", linked_id: 14, origin: "human", note: "Original review" }] }],
    };
    const api = Object.assign(new AuditApiClient(), {
      getCardReconciliation: vi.fn().mockResolvedValue(data),
      setCardDecision: vi.fn(),
    });
    render(<CardReconciliation api={api} societyId={1} monthKey="2026-04" />);
    expect(await screen.findByText(/Previous receipt #14.*Original review/i)).toBeTruthy();
  });
});
