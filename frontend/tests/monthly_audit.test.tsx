// @vitest-environment jsdom
import React from "react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { act, cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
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
        expense_month_key: "2026-04",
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
        expense_month_key: "2026-04",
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
  vi.spyOn(api, "listExpenses").mockResolvedValue({
    expenses: [],
    categories: {},
    tracker_sync: { target_name: null, configured: false, pending_count: 0, last_error: "" },
  });
  vi.spyOn(api, "getFindingsSummary").mockResolvedValue({ areas: [] });
  vi.spyOn(api, "saveOverride").mockResolvedValue({ override_id: 1, status: "saved" });
  vi.spyOn(api, "voucherFileUrl").mockImplementation((_sid, vid) => `/vouchers/${vid}`);
  return api;
}

describe("MonthlyAudit collapsible workbench, refresh preservation, and ARIA tabs", () => {
  it("keeps only the chosen reconciliation action spinning until refresh finishes", async () => {
    const api = setupApi(() => makeMonthDetail());
    let finish!: (result: Awaited<ReturnType<AuditApiClient["reconcileAll"]>>) => void;
    const pending = new Promise<Awaited<ReturnType<AuditApiClient["reconcileAll"]>>>((resolve) => { finish = resolve; });
    const reconcile = vi.spyOn(api, "reconcileAll").mockReturnValue(pending);
    render(<MonthlyAudit api={api} societyId={1} onGoExport={vi.fn()} />);
    await screen.findByRole("heading", { name: "Apr 2026" });
    fireEvent.click(screen.getByRole("button", { name: "Reconcile All" }));
    const active = screen.getByRole("button", { name: "Reconciling all months..." }) as HTMLButtonElement;
    expect(active.disabled).toBe(true);
    expect(active.querySelector(".processing-spinner")).toBeTruthy();
    const other = screen.getByRole("button", { name: "Refresh & Reconcile Apr 2026" }) as HTMLButtonElement;
    expect(other.disabled).toBe(true);
    expect(other.querySelector(".processing-spinner")).toBeNull();
    fireEvent.click(active);
    expect(reconcile).toHaveBeenCalledTimes(1);
    await act(async () => finish({ months_reconciled: ["2026-04"], results: [] }));
    expect(await screen.findByText("Reconciled all 1 month(s).")).toBeTruthy();
    expect((screen.getByRole("button", { name: "Reconcile All" }) as HTMLButtonElement).disabled).toBe(false);
  });

  it("clears reconciliation feedback after failure and allows retry", async () => {
    const api = setupApi(() => makeMonthDetail());
    let fail!: (error: Error) => void;
    const pending = new Promise<never>((_resolve, reject) => { fail = reject; });
    const reconcile = vi.spyOn(api, "reconcileMonth").mockReturnValueOnce(pending)
      .mockResolvedValue({ reconciliation: {}, findings: [] });
    render(<MonthlyAudit api={api} societyId={1} onGoExport={vi.fn()} />);
    await screen.findByRole("heading", { name: "Apr 2026" });
    fireEvent.click(screen.getByRole("button", { name: "Reconcile Imported Data" }));
    expect(screen.getByRole("button", { name: "Reconciling imported data..." }).getAttribute("aria-busy")).toBe("true");
    await act(async () => fail(new Error("Database is temporarily busy.")));
    expect(await screen.findByText("Database is temporarily busy.")).toBeTruthy();
    fireEvent.click(await screen.findByRole("button", { name: "Reconcile Imported Data" }));
    expect(await screen.findByText("Reconciled Apr 2026 using imported data.")).toBeTruthy();
    expect(reconcile).toHaveBeenCalledTimes(2);
  });

  it("labels the month as reconciled without implying receipt review is complete", async () => {
    const api = setupApi(() => makeMonthDetail({ unmatched_expenses: [{ id: 8 }] }));
    render(<MonthlyAudit api={api} societyId={1} onGoExport={vi.fn()} />);

    expect(await screen.findByText("Reconciled")).toBeTruthy();
    expect(screen.queryByText("Complete")).toBeNull();
    expect(screen.getByText(/does not confirm bank statements are present/i)).toBeTruthy();
    expect(screen.getByText(/review unmatched expenses and receipts/i)).toBeTruthy();
  });

  it("navigates months with the advertised shortcut without intercepting text entry", async () => {
    const api = setupApi(() => makeMonthDetail());
    const april = (await api.listMonths(1)).months[0];
    vi.mocked(api.listMonths).mockResolvedValue({
      months: [april, { ...april, month_key: "2026-05" }],
    });
    render(<MonthlyAudit api={api} societyId={1} onGoExport={vi.fn()} />);

    expect(await screen.findByText(/Alt \+ Shift \+ ←\/→/i)).toBeTruthy();
    expect(await screen.findByRole("heading", { name: "Apr 2026" })).toBeTruthy();
    fireEvent.keyDown(window, { key: "ArrowRight", altKey: true, shiftKey: true });
    expect(await screen.findByRole("heading", { name: "May 2026" })).toBeTruthy();

    const input = document.createElement("input");
    document.body.appendChild(input);
    input.focus();
    fireEvent.keyDown(input, { key: "ArrowLeft", altKey: true, shiftKey: true });
    expect(screen.getByRole("heading", { name: "May 2026" })).toBeTruthy();
    input.remove();
    fireEvent.keyDown(window, { key: "ArrowLeft", altKey: true, shiftKey: true });
    expect(await screen.findByRole("heading", { name: "Apr 2026" })).toBeTruthy();
  });

  it("does not change months with the shortcut while a modal dialog is open", async () => {
    const api = setupApi(() => makeMonthDetail());
    const april = (await api.listMonths(1)).months[0];
    vi.mocked(api.listMonths).mockResolvedValue({
      months: [april, { ...april, month_key: "2026-05" }],
    });
    render(<MonthlyAudit api={api} societyId={1} onGoExport={vi.fn()} />);
    expect(await screen.findByRole("heading", { name: "Apr 2026" })).toBeTruthy();
    fireEvent.keyDown(window, { key: "ArrowRight", altKey: true, shiftKey: true });
    expect(await screen.findByRole("heading", { name: "May 2026" })).toBeTruthy();
    const dialog = document.createElement("div");
    dialog.setAttribute("role", "dialog");
    dialog.setAttribute("aria-modal", "true");
    document.body.appendChild(dialog);
    fireEvent.keyDown(window, { key: "ArrowLeft", altKey: true, shiftKey: true });
    expect(screen.getByRole("heading", { name: "May 2026" })).toBeTruthy();
    dialog.remove();
  });

  it("keeps the active audit view when switching months from a focused tab", async () => {
    const api = setupApi(() => makeMonthDetail());
    const april = (await api.listMonths(1)).months[0];
    vi.mocked(api.listMonths).mockResolvedValue({
      months: [april, { ...april, month_key: "2026-05" }],
    });
    render(<MonthlyAudit api={api} societyId={1} onGoExport={vi.fn()} />);
    const tab = await screen.findByRole("tab", { name: /Matched & Vouching/i });
    fireEvent.click(tab);
    tab.focus();
    fireEvent.keyDown(tab, { key: "ArrowRight", altKey: true, shiftKey: true });
    expect(await screen.findByRole("heading", { name: "May 2026" })).toBeTruthy();
    expect(screen.getByRole("tab", { name: /Matched & Vouching/i }).getAttribute("aria-selected")).toBe("true");
  });

  it("shows layout choices without opening a menu and remembers the selection", async () => {
    const api = setupApi(() => makeMonthDetail());
    const view = render(<MonthlyAudit api={api} societyId={1} onGoExport={vi.fn()} />);
    fireEvent.click(await screen.findByRole("tab", { name: /Matched & Vouching/i }));
    const layouts = screen.getByRole("group", { name: "Workbench pane split" });
    expect(layouts.closest("details")).toBeNull();
    expect(within(layouts).getByRole("button", { name: "60/40" }).getAttribute("aria-pressed")).toBe("true");
    fireEvent.click(within(layouts).getByRole("button", { name: "50/50" }));
    expect(storage.get("pane-split")).toBe('"50/50"');
    expect(within(layouts).getByRole("button", { name: "50/50" }).getAttribute("aria-pressed")).toBe("true");
    view.unmount();
    render(<MonthlyAudit api={api} societyId={1} onGoExport={vi.fn()} />);
    fireEvent.click(await screen.findByRole("tab", { name: /Matched & Vouching/i }));
    expect(screen.getByRole("button", { name: "50/50" }).getAttribute("aria-pressed")).toBe("true");
  });

  it("presents each bank account as a separate labelled summary", async () => {
    const api = setupApi(() => makeMonthDetail());
    render(<MonthlyAudit api={api} societyId={1} onGoExport={vi.fn()} />);
    const operating = await screen.findByRole("group", { name: "ICICI Bank · OPERATING (100000000002)" });
    const corpus = screen.getByRole("group", { name: "ICICI Bank · CORPUS (100000000001)" });
    expect(within(operating).getByText(/Outflows:/).textContent).toContain("1,00,000.00");
    expect(within(corpus).getByText(/Inflows:/).textContent).toContain("50,000.00");
  });

  it("explains that a monthly refresh can update cross-month results", async () => {
    const api = setupApi(() => makeMonthDetail());
    render(<MonthlyAudit api={api} societyId={1} onGoExport={() => {}} />);
    expect(await screen.findByText(/Refresh scans all workspace files; cross-month matches and controls may update other months/i)).toBeTruthy();
  });

  it("shows statement-cycle evidence instead of a calendar-month card variance", async () => {
    const api = setupApi(() => makeMonthDetail());
    vi.spyOn(api, "getCardReconciliation").mockResolvedValue({
      month_key: "2026-04", statements: [], purchases: [], allocations: [],
      available_expenses: [], available_receipts: [], unmatched_bank_payments: [],
    });
    render(<MonthlyAudit api={api} societyId={1} onGoExport={vi.fn()} />);
    fireEvent.click(await screen.findByRole("tab", { name: /Credit Card, Cash & TDS/i }));
    expect(await screen.findByRole("heading", { name: "Credit card reconciliation" })).toBeTruthy();
    expect(screen.queryByText("Cycle Timing Variance")).toBeNull();
  });

  it("does not display an old society's late month response after switching societies", async () => {
    const oldDetail = makeMonthDetail();
    oldDetail.matched[0].vendor_name = "Old Society Vendor";
    const newDetail = makeMonthDetail();
    newDetail.matched[0].vendor_name = "New Society Vendor";
    let resolveOld!: (value: Awaited<ReturnType<AuditApiClient["getMonthDetail"]>>) => void;
    const oldRequest = new Promise<Awaited<ReturnType<AuditApiClient["getMonthDetail"]>>>((resolve) => { resolveOld = resolve; });
    const api = setupApi(() => newDetail);
    vi.mocked(api.getMonthDetail).mockImplementation((society) =>
      society === 1 ? oldRequest : Promise.resolve(newDetail)
    );
    const view = render(<MonthlyAudit api={api} societyId={1} onGoExport={vi.fn()} />);
    await waitFor(() => expect(api.getMonthDetail).toHaveBeenCalledWith(1, "2026-04"));
    view.rerender(<MonthlyAudit api={api} societyId={2} onGoExport={vi.fn()} />);
    fireEvent.click(await screen.findByRole("tab", { name: /Matched & Vouching/i }));
    expect((await screen.findAllByText("New Society Vendor")).length).toBeGreaterThan(0);
    await act(async () => { resolveOld(oldDetail); await oldRequest; });
    expect(screen.queryAllByText("Old Society Vendor")).toHaveLength(0);
    expect(screen.getAllByText("New Society Vendor").length).toBeGreaterThan(0);
  });

  it("reports a partial group-link failure without claiming all payments were linked", async () => {
    const detail = makeMonthDetail();
    detail.matched = [detail.matched[0]];
    detail.vouchers[0].ocr_amount_paise = 10_000_000;
    detail.vouchers[0].ocr_raw_text = "Apex Painting Total 100,000";
    const api = setupApi(() => detail);
    vi.mocked(api.listExpenses).mockResolvedValue({
      expenses: [{
        id: 203, vendor_name: "Apex Painting", description: "Second payment",
        amount_paise: 6_000_000, txn_date: "2026-05-05", month_key: "2026-05",
      }],
      categories: {},
      tracker_sync: { target_name: null, configured: false, pending_count: 0, last_error: "" },
    });
    vi.mocked(api.saveOverride)
      .mockResolvedValueOnce({ override_id: 1, status: "saved" })
      .mockRejectedValueOnce(new Error("Second payment could not be saved"));
    render(<MonthlyAudit api={api} societyId={1} onGoExport={vi.fn()} />);
    fireEvent.click(await screen.findByRole("tab", { name: /Matched & Vouching/i }));
    fireEvent.click(await screen.findByRole("button", { name: "Link this bill to all 2 payments" }));
    expect(await screen.findByText(/Linked 1 of 2.*Second payment could not be saved/i)).toBeTruthy();
  });

  it("relinks a staged payment whose saved link was removed", async () => {
    const detail = makeMonthDetail();
    detail.matched = [
      detail.matched[0],
      { ...detail.matched[0], match_id: 103, expense_entry_id: 203, amount_paise: 6_000_000, debit_paise: 6_000_000 },
    ];
    const api = setupApi(() => ({ ...detail, matched: detail.matched.map((row) => ({ ...row })) }));
    vi.spyOn(api, "unlinkVoucher").mockImplementation(async () => {
      Object.assign(detail.matched[0], { voucher_id: null, voucher_code: null });
      return { status: "unlinked" } as any;
    });
    const save = vi.mocked(api.saveOverride)
      .mockImplementationOnce(async () => {
        Object.assign(detail.matched[0], { voucher_id: 11, voucher_code: "VCH-2026-04-002" });
        return { override_id: 1, status: "saved" };
      })
      .mockRejectedValueOnce(new Error("Second payment could not be saved"))
      .mockResolvedValue({ override_id: 2, status: "saved" });
    render(<MonthlyAudit api={api} societyId={1} onGoExport={vi.fn()} />);
    fireEvent.click(await screen.findByRole("tab", { name: /Matched & Vouching/i }));
    fireEvent.click(await screen.findByRole("checkbox", { name: /Stage Apex Painting.*40,000/i }));
    fireEvent.click(screen.getByRole("checkbox", { name: /Stage Apex Painting.*60,000/i }));
    fireEvent.click(screen.getByRole("button", { name: /Link bill to all/i }));
    expect(await screen.findByText(/Linked 1 of 2/i)).toBeTruthy();
    fireEvent.click(await screen.findByRole("button", { name: "Unlink receipt VCH-2026-04-002" }));
    await waitFor(() => expect(screen.queryByRole("button", { name: "Unlink receipt VCH-2026-04-002" })).toBeNull());
    fireEvent.click(screen.getByRole("button", { name: /Link bill to all/i }));
    await waitFor(() => expect(screen.queryByRole("region", { name: "Staged expense payments" })).toBeNull());
    expect(save.mock.calls.map(([, request]) => request.target_id)).toEqual([201, 203, 201, 203]);
  });

  it("does not relink an already saved payment when retrying a partially failed staged group", async () => {
    const detail = makeMonthDetail();
    detail.matched = [
      detail.matched[0],
      { ...detail.matched[0], match_id: 103, expense_entry_id: 203, amount_paise: 6_000_000, debit_paise: 6_000_000 },
    ];
    const api = setupApi(() => detail);
    const save = vi.mocked(api.saveOverride)
      .mockResolvedValueOnce({ override_id: 1, status: "saved" })
      .mockRejectedValueOnce(new Error("Second payment could not be saved"))
      .mockResolvedValue({ override_id: 2, status: "saved" });
    render(<MonthlyAudit api={api} societyId={1} onGoExport={vi.fn()} />);
    fireEvent.click(await screen.findByRole("tab", { name: /Matched & Vouching/i }));
    fireEvent.click(await screen.findByRole("checkbox", { name: /Stage Apex Painting.*40,000/i }));
    fireEvent.click(screen.getByRole("checkbox", { name: /Stage Apex Painting.*60,000/i }));
    fireEvent.click(screen.getByRole("button", { name: /Link bill to all/i }));
    expect(await screen.findByText(/Linked 1 of 2.*Second payment could not be saved/i)).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: /Link bill to all/i }));
    await waitFor(() => expect(screen.queryByRole("region", { name: "Staged expense payments" })).toBeNull());
    expect(save.mock.calls.map(([, request]) => request.target_id)).toEqual([201, 203, 203]);
  });

  it("keeps staged payments across months and links each using its own month", async () => {
    const april = makeMonthDetail();
    april.matched = [{ ...april.matched[0], expense_month_key: "2026-04" }];
    const may = makeMonthDetail({ month_key: "2026-05" });
    may.matched = [{
      ...april.matched[0],
      expense_entry_id: 203,
      expense_month_key: "2026-05",
      bank_date: "2026-05-05",
      amount_paise: 6_000_000,
      debit_paise: 6_000_000,
    }];
    const api = setupApi(() => april);
    const originalMonths = await api.listMonths(1);
    vi.mocked(api.listMonths).mockResolvedValue({
      months: [...originalMonths.months, { ...originalMonths.months[0], month_key: "2026-05" }],
    });
    vi.mocked(api.getMonthDetail).mockImplementation(async (_society, month) =>
      month === "2026-05" ? may : april
    );
    const save = vi.mocked(api.saveOverride);
    render(<MonthlyAudit api={api} societyId={1} onGoExport={vi.fn()} />);
    fireEvent.click(await screen.findByRole("tab", { name: /Matched & Vouching/i }));
    fireEvent.click(await screen.findByRole("checkbox", { name: /Stage Apex Painting.*40,000/i }));
    fireEvent.click(screen.getByRole("button", { name: /May 2026/ }));
    fireEvent.click(await screen.findByRole("checkbox", { name: /Stage Apex Painting.*60,000/i }));
    expect(await screen.findByText("2 rows · ₹1,00,000.00")).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: /Link bill to all/i }));
    await waitFor(() => expect(save).toHaveBeenCalledTimes(2));
    expect(save).toHaveBeenCalledWith(1, expect.objectContaining({ target_id: 201, month_key: "2026-04", linked_id: 11, verify_receipt: false, preserve_existing_receipt: true }));
    expect(save).toHaveBeenCalledWith(1, expect.objectContaining({ target_id: 203, month_key: "2026-05", linked_id: 11, verify_receipt: false, preserve_existing_receipt: true }));
  });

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

  it("reassures users that dropping new monthly bank PDFs in statements/ preserves app-logged expenses", async () => {
    const api = setupApi(() => makeMonthDetail());
    render(<MonthlyAudit api={api} societyId={1} onGoExport={vi.fn()} />);

    await screen.findByRole("heading", { name: "Apr 2026" });
    expect(screen.getByText(/statements\//i)).toBeTruthy();
    expect(screen.getByText(/app-logged expenses stay intact/i)).toBeTruthy();
  });

  it("places ReceiptViewer cleanly in the 2-column split grid without xl:col-span-5 and supports full-width Stacked layout", async () => {
    const api = setupApi(() => makeMonthDetail());
    render(<MonthlyAudit api={api} societyId={1} onGoExport={vi.fn()} />);

    fireEvent.click(await screen.findByRole("tab", { name: /Matched & Vouching/i }));
    const viewerRegion = await screen.findByRole("region", { name: "Receipt viewer" });
    const viewerWrapper = viewerRegion.parentElement;
    expect(viewerWrapper?.className || "").not.toContain("col-span-5");

    const panel = screen.getByRole("tabpanel");
    expect(panel.className).toContain("xl:grid-cols-[minmax(0,60fr)_minmax(0,40fr)]");

    fireEvent.click(screen.getByRole("button", { name: "Stacked" }));
    expect(panel.className).not.toContain("xl:grid-cols-[");
    expect(panel.className).toContain("grid-cols-1");
  });
});
