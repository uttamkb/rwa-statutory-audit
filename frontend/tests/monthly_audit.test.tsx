// @vitest-environment jsdom
import React from "react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { AuditApiClient } from "../src/api/client";
import { MonthlyAudit } from "../src/pages/MonthlyAudit";

let storage: Map<string, string>;

beforeEach(() => {
  storage = new Map();
  Object.defineProperty(window, "localStorage", {
    configurable: true,
    value: {
      getItem: (key: string) => storage.get(key) ?? null,
      setItem: (key: string, value: string) => storage.set(key, value),
      removeItem: (key: string) => storage.delete(key),
      clear: () => storage.clear(),
    },
  });
});

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
});

function makeMonthDetail(overrides: Record<string, any> = {}) {
  return {
    month_key: "2026-04",
    accounts: [
      {
        id: 1,
        bank_name: "ICICI Bank",
        fund_type: "OPERATING",
        account_no: "100000000002",
        balance_verified: 1,
        month_debits_paise: 10_000_000,
        month_credits_paise: 12_000_000,
      },
      {
        id: 2,
        bank_name: "ICICI Bank",
        fund_type: "CORPUS",
        account_no: "100000000001",
        balance_verified: 1,
        month_debits_paise: 0,
        month_credits_paise: 5_000_000,
      },
    ],
    unrecorded_debits: [],
    matched: [
      {
        match_id: 101,
        match_tier: "TIER1_EXACT",
        tds_paise: 0,
        status: "MATCHED",
        notes: "",
        voucher_id: null,
        receipt_review_status: "unlinked",
        voucher_code: null,
        voucher_file_name: null,
        bank_txn_id: 501,
        bank_date: "2026-04-05",
        txn_id: "TXN-1",
        narration: "NEFT-APEX PAINTING ADVANCE",
        debit_paise: 4_000_000,
        fund_type: "OPERATING",
        expense_entry_id: 201,
        source_row_no: 2,
        vendor_name: "Apex Painting",
        category: "Maintenance",
        description: "Painting advance",
        amount_paise: 4_000_000,
        approved_by: "Treasurer",
        override_id: null,
      },
      {
        match_id: 102,
        match_tier: "TIER1_EXACT",
        tds_paise: 0,
        status: "MATCHED",
        notes: "",
        voucher_id: 10,
        receipt_review_status: "suggested",
        voucher_code: "VCH-2026-04-001",
        voucher_file_name: "bescom.jpg",
        voucher_ocr_amount_paise: 10_000_000,
        voucher_linked_paise: 4_000_000,
        voucher_linked_expenses: [
          {
            expense_entry_id: 202,
            vendor_name: "BESCOM",
            amount_paise: 4_000_000,
            txn_date: "2026-04-06",
            month_key: "2026-04",
          },
        ],
        bank_txn_id: 502,
        bank_date: "2026-04-06",
        txn_id: "TXN-2",
        narration: "NEFT-BESCOM",
        debit_paise: 4_000_000,
        fund_type: "OPERATING",
        expense_entry_id: 202,
        source_row_no: 3,
        vendor_name: "BESCOM",
        category: "Utilities",
        description: "Electricity",
        amount_paise: 4_000_000,
        approved_by: "Treasurer",
        override_id: null,
      },
    ],
    unmatched_expenses: [],
    vouchers: [
      {
        id: 11,
        voucher_code: "VCH-2026-04-002",
        month_key: "2026-04",
        file_name: "apex_invoice.jpg",
        file_type: "jpg",
        file_path: "/workspace/All Bills/April 2026/apex_invoice.jpg",
        ocr_vendor: "Apex Painting",
        ocr_date: "2026-04-05",
        ocr_invoice_no: "INV-99",
        ocr_raw_text: "Apex Painting Total 40,000",
        ocr_amount_paise: 4_000_000,
        ocr_confidence: "IMAGE_OCR",
        is_linked: false,
        linked_count: 0,
        linked_expenses: [],
        linked_paise: 0,
        is_other_month: false,
      },
    ],
    findings: [],
    bridges: {
      cc_bill_payments_paise: 0,
      cc_register_swipes_paise: 0,
      cc_variance_paise: 0,
      petty_cash_opening_paise: 0,
      petty_cash_withdrawals_paise: 0,
      petty_cash_expenses_paise: 0,
      petty_cash_closing_paise: 0,
      tds_deducted_paise: 0,
      tds_challans_paise: 0,
    },
    ...overrides,
  };
}

function setupApi(detailProvider: () => any) {
  const api = new AuditApiClient("http://127.0.0.1:8000");
  vi.spyOn(api, "health").mockResolvedValue({ status: "ok", version: "1.0.0", ocr: "installed" });
  vi.spyOn(api, "getLegacyPdfPasswords").mockResolvedValue({ legacy_count: 0 });
  vi.spyOn(api, "listMonths").mockResolvedValue({
    months: [
      {
        month_key: "2026-04",
        bank_debits_count: 2,
        bank_debits_paise: 8_000_000,
        reconciled: true,
        unrecorded_count: 0,
        unrecorded_paise: 0,
        findings_count: 0,
        vouchers_count: 1,
        vouched_count: 1,
      },
    ],
  });
  vi.spyOn(api, "getMonthDetail").mockImplementation(async () => detailProvider());
  vi.spyOn(api, "getFindingsSummary").mockResolvedValue({ areas: [] });
  vi.spyOn(api, "saveOverride").mockResolvedValue({ override_id: 1, status: "saved" });
  vi.spyOn(api, "voucherFileUrl").mockImplementation((_sid, vid) => `/vouchers/${vid}`);
  return api;
}

describe("MonthlyAudit collapsible workbench, refresh preservation, and ARIA tabs", () => {
  it("warns about legacy passwords and removes them only after confirmation", async () => {
    const api = Object.assign(setupApi(() => makeMonthDetail()), {
      getLegacyPdfPasswords: vi.fn().mockResolvedValue({ legacy_count: 2 }),
      removeLegacyPdfPasswords: vi.fn().mockResolvedValue({ removed: 2 }),
    });
    render(<MonthlyAudit api={api} societyId={1} onGoExport={vi.fn()} />);
    expect(await screen.findByText(/older backups may still contain/i)).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Remove saved PDF passwords" }));
    expect(api.removeLegacyPdfPasswords).not.toHaveBeenCalled();
    fireEvent.click(screen.getByRole("button", { name: "Confirm removal" }));
    await waitFor(() => expect(api.removeLegacyPdfPasswords).toHaveBeenCalledWith(1));
    expect(screen.queryByText(/older backups may still contain/i)).toBeNull();
  });

  it("shows a re-read failure without an unhandled rejection", async () => {
    const api = setupApi(() => makeMonthDetail());
    vi.spyOn(api, "rereadVoucher").mockRejectedValue(new Error("OCR could not read this file"));
    render(<MonthlyAudit api={api} societyId={1} onGoExport={vi.fn()} />);
    fireEvent.click(await screen.findByRole("tab", { name: /Matched & Vouching/i }));
    fireEvent.click(screen.getByRole("button", { name: /Re-read OCR/i }));
    expect(await screen.findByText("OCR could not read this file")).toBeTruthy();
  });

  it("restores an unlinked suggestion without confirming it", async () => {
    const detail = makeMonthDetail();
    detail.matched[1].receipt_review_status = "suggested";
    const api = setupApi(() => detail);
    vi.spyOn(api, "unlinkVoucher").mockResolvedValue({ status: "unlinked" });
    const save = vi.mocked(api.saveOverride);
    render(<MonthlyAudit api={api} societyId={1} onGoExport={vi.fn()} />);
    fireEvent.click(await screen.findByRole("tab", { name: /Matched & Vouching/i }));
    fireEvent.click(screen.getByRole("button", { name: /Unlink receipt VCH-2026-04-001/i }));
    fireEvent.click(await screen.findByRole("button", { name: "Undo" }));
    await waitFor(() => expect(save).toHaveBeenCalledWith(
      1,
      expect.objectContaining({ target_id: 202, linked_id: 10, verify_receipt: false })
    ));
  });

  it("shows the Verified ₹0.00 summary label when Bank tie-out collapses and persists pane split presets", async () => {
    const api = setupApi(() => makeMonthDetail());
    render(<MonthlyAudit api={api} societyId={1} onGoExport={vi.fn()} />);

    const matchedTab = await screen.findByRole("tab", { name: /Matched & Vouching/i });
    fireEvent.click(matchedTab);

    // Task 13: collapse Bank tie-out -> shows Verified ₹0.00 · 2 account(s), hides Outflows cards
    expect(screen.getAllByText(/Outflows:/i).length).toBe(2);
    fireEvent.click(screen.getByRole("button", { name: "Collapse Bank tie-out" }));
    expect(screen.getByText(/Verified ₹0\.00 · 2 account\(s\)/i)).toBeTruthy();
    expect(screen.queryByText(/Outflows:/i)).toBeNull();
    expect(storage.get("month-tieout-collapsed")).toBe("true");

    // Task 13: pane-split preset 0/100 hides the ledger column and persists
    fireEvent.click(screen.getByRole("button", { name: "0/100" }));
    expect(storage.get("pane-split")).toBe('"0/100"');
    const panel = screen.getByRole("tabpanel");
    expect(panel.firstElementChild?.className).toContain("hidden");

    // Task 8: shared-bill tooltip shows linked payment details on the allocation badge
    fireEvent.click(screen.getByRole("button", { name: "60/40" }));
    const partialBadge = screen.getByText(/Partly linked · ₹40,000\.00 of ₹1,00,000\.00/i);
    expect(partialBadge.getAttribute("title")).toContain("BESCOM ₹40,000.00");
  });

  it("preserves table filters and scrollTop across a receipt link refresh without unmounting", async () => {
    let linked = false;
    const api = setupApi(() => {
      const base = makeMonthDetail();
      if (linked) {
        base.matched[0].voucher_id = 11;
        base.matched[0].voucher_code = "VCH-2026-04-002";
        base.matched[0].voucher_ocr_amount_paise = 4_000_000;
        base.matched[0].voucher_linked_paise = 4_000_000;
        base.vouchers[0].is_linked = true;
        base.vouchers[0].linked_count = 1;
        base.vouchers[0].linked_paise = 4_000_000;
      }
      return base;
    });
    vi.spyOn(api, "saveOverride").mockImplementation(async () => {
      linked = true;
      return { override_id: 99, status: "saved" };
    });

    const { container } = render(<MonthlyAudit api={api} societyId={1} onGoExport={vi.fn()} />);
    fireEvent.click(await screen.findByRole("tab", { name: /Matched & Vouching/i }));

    // Apply both Missing Receipt only filter and search query, and scroll the table container
    const missingCheckbox = screen.getByLabelText("Missing Receipt only") as HTMLInputElement;
    fireEvent.click(missingCheckbox);
    const searchInput = screen.getByLabelText(/Filter Matched Ledger/i) as HTMLInputElement;
    fireEvent.change(searchInput, { target: { value: "Apex" } });

    const scrollBox = container.querySelector(".overflow-x-auto") as HTMLDivElement;
    expect(scrollBox).toBeTruthy();
    scrollBox.scrollTop = 180;

    // Select the expense and click Link to trigger saveOverride + refresh
    fireEvent.click(screen.getByRole("button", { name: "Attach Bill" }));
    fireEvent.click(await screen.findByRole("button", { name: /Link to Apex Painting/i }));

    await waitFor(() => expect(api.saveOverride).toHaveBeenCalledTimes(1));
    await waitFor(() => expect(api.getMonthDetail).toHaveBeenCalledTimes(2));

    // Task 14: Same mounted table container, scrollTop intact, filters intact
    expect(container.querySelector(".overflow-x-auto")).toBe(scrollBox);
    expect(scrollBox.scrollTop).toBe(180);
    expect((screen.getByLabelText("Missing Receipt only") as HTMLInputElement).checked).toBe(true);
    expect((screen.getByLabelText(/Filter Matched Ledger/i) as HTMLInputElement).value).toBe("Apex");
  });

  it("wires WAI-ARIA tablist/tabpanel relationships and ArrowRight keyboard navigation", async () => {
    const api = setupApi(() => makeMonthDetail());
    render(<MonthlyAudit api={api} societyId={1} onGoExport={vi.fn()} />);

    const unrecordedTab = await screen.findByRole("tab", { name: /Unrecorded Bank Debits/i });
    const unmatchedTab = screen.getByRole("tab", { name: /Unmatched Register/i });
    expect(unrecordedTab.getAttribute("aria-controls")).toBe("audit-panel-unrecorded");
    expect(unrecordedTab.tabIndex).toBe(0);
    expect(unmatchedTab.tabIndex).toBe(-1);

    fireEvent.keyDown(unrecordedTab, { key: "ArrowRight" });
    expect(unmatchedTab.getAttribute("aria-selected")).toBe("true");
    expect(unmatchedTab.tabIndex).toBe(0);
    expect(screen.getByRole("tabpanel").getAttribute("aria-labelledby")).toBe("audit-tab-unmatched");
  });
});
