// @vitest-environment jsdom
import React from "react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { AuditApiClient } from "../src/api/client";
import { ReceiptViewer } from "../src/components/ReceiptViewer";
import { rankVouchersForExpense, type ExpenseCandidate } from "../src/lib/receiptMatch";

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

const bill = (id: number, overrides: Record<string, unknown> = {}) => ({
  id,
  voucher_code: `VCH-${id}`,
  month_key: id === 2 ? "2026-05" : "2026-04",
  file_name: `bill-${id}.jpg`,
  file_type: "jpg",
  file_path: `/workspace/bill-${id}.jpg`,
  ocr_vendor: "",
  ocr_date: "",
  ocr_invoice_no: "",
  ocr_raw_text: "",
  ocr_amount_paise: 0,
  ocr_confidence: "VISUAL_ONLY",
  is_linked: false,
  linked_count: 0,
  linked_expenses: [],
  linked_paise: 0,
  is_other_month: false,
  ...overrides,
});

const candidate: ExpenseCandidate = {
  id: 8,
  vendor: "Acme Services",
  amountPaise: 6_000_000,
  date: "2026-05-05",
  description: "Final payment",
  label: "Acme Services · ₹60,000.00",
};

function renderViewer(
  vouchers: any[],
  selectedExpense: { id: number; month_key: string; label: string } | null,
  expenseCandidates: ExpenseCandidate[] = []
) {
  const api = new AuditApiClient("http://127.0.0.1:8000");
  vi.spyOn(api, "voucherFileUrl").mockImplementation((_societyId, voucherId) => `/receipts/${voucherId}`);
  return {
    api,
    ...render(
      <ReceiptViewer
        api={api}
        societyId={17}
        vouchers={vouchers}
        selectedExpense={selectedExpense}
        onLinkVoucher={vi.fn().mockResolvedValue(undefined)}
        expenseCandidates={expenseCandidates}
      />
    ),
  };
}

describe("ReceiptViewer multi-payment behavior", () => {
  it("keeps likely expenses visible above the preview when opening a linked bill", () => {
    const api = new AuditApiClient("http://127.0.0.1:8000");
    vi.spyOn(api, "voucherFileUrl").mockReturnValue("/receipts/1");
    const { container } = render(
      <ReceiptViewer
        api={api}
        societyId={17}
        vouchers={[bill(1, {
          is_linked: true,
          ocr_vendor: candidate.vendor,
          ocr_amount_paise: candidate.amountPaise,
        })]}
        focusVoucherId={1}
        selectedExpense={{ id: 9, month_key: "2026-05", label: "Previous payment", voucherId: 1 }}
        expenseCandidates={[candidate]}
        onLinkVoucher={async () => {}}
        onLinkSuggestion={async () => {}}
      />
    );
    const suggestions = screen.getByText("Likely expense for this bill");
    const preview = container.querySelector('[aria-label="Receipt inspector"]');
    expect(preview).toBeTruthy();
    expect(suggestions.compareDocumentPosition(preview!)).toBe(Node.DOCUMENT_POSITION_FOLLOWING);
  });

  it("labels OCR amounts as estimates and offers an explicit re-read", async () => {
    const api = new AuditApiClient("http://127.0.0.1:8000");
    vi.spyOn(api, "voucherFileUrl").mockReturnValue("/receipts/1");
    const reread = vi.fn().mockResolvedValue(undefined);
    render(
      <ReceiptViewer
        api={api}
        societyId={17}
        vouchers={[bill(1, { ocr_amount_paise: 90090, ocr_confidence: "IMAGE_OCR" })]}
        selectedExpense={null}
        onLinkVoucher={async () => {}}
        onRereadVoucher={reread}
      />
    );
    expect(screen.getByText(/OCR estimate/i)).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: /Re-read OCR/i }));
    await waitFor(() => expect(reread).toHaveBeenCalledWith(1));
  });

  it("confirms only the selected payment on a shared suggested receipt", async () => {
    const api = new AuditApiClient("http://127.0.0.1:8000");
    vi.spyOn(api, "voucherFileUrl").mockReturnValue("/receipts/1");
    function ReviewFixture() {
      const [confirmed, setConfirmed] = React.useState(false);
      const shared = bill(1, {
        is_linked: true,
        linked_count: 2,
        linked_paise: 10_000_000,
        linked_expenses: [
          { expense_entry_id: 8, month_key: "2026-04", receipt_review_status: confirmed ? "verified" : "suggested" },
          { expense_entry_id: 9, month_key: "2026-05", receipt_review_status: "suggested" },
        ],
      });
      return (
        <ReceiptViewer
          api={api}
          societyId={17}
          vouchers={[shared]}
          selectedExpense={{ id: 8, month_key: "2026-04", label: "April payment", voucherId: 1 }}
          onLinkVoucher={async () => {}}
          onConfirmReceipt={async () => setConfirmed(true)}
        />
      );
    }

    render(<ReviewFixture />);
    expect(screen.getAllByText("Suggested · Needs review").length).toBeGreaterThan(0);
    fireEvent.click(screen.getByRole("button", { name: "Confirm receipt" }));
    await waitFor(() => expect(screen.getAllByText("Verified").length).toBeGreaterThan(0));
    expect(screen.getAllByText("Suggested · Needs review").length).toBeGreaterThan(0);
  });

  it("shows a partly allocated bill for a matching second payment and defaults to keeping it open", async () => {
    const shared = bill(1, {
      is_linked: true,
      linked_count: 1,
      linked_paise: 4_000_000,
      ocr_amount_paise: 10_000_000,
      ocr_vendor: "Acme Services",
    });
    expect(rankVouchersForExpense(candidate, [shared])[0]?.shared).toBe(true);
    renderViewer([shared, bill(2)], { id: candidate.id, month_key: "2026-05", label: candidate.label }, [
      candidate,
    ]);

    expect(await screen.findByRole("button", { name: /Remaining ₹60,000\.00 matches this payment/ })).toBeTruthy();
    const keepOpen = screen.getByLabelText("Keep this bill open") as HTMLInputElement;
    await waitFor(() => expect(keepOpen.checked).toBe(true));
    expect(screen.getByRole("button", { name: /Remaining ₹60,000\.00 matches this payment/ })).toBeTruthy();
  });

  it("offers a linked same-vendor bill through the Show action when no remaining balance ranks", async () => {
    const complete = bill(3, {
      is_linked: true,
      linked_count: 2,
      linked_paise: 10_000_000,
      ocr_amount_paise: 10_000_000,
      ocr_vendor: "Acme Services",
    });
    renderViewer([complete], { id: candidate.id, month_key: "2026-05", label: candidate.label }, [
      candidate,
    ]);

    fireEvent.click(await screen.findByRole("button", { name: "Show" }));
    expect(screen.getByText("VCH-3")).toBeTruthy();
  });

  it("switches the receipt list to the financial-year endpoint", async () => {
    const api = new AuditApiClient("http://127.0.0.1:8000");
    vi.spyOn(api, "voucherFileUrl").mockImplementation((_societyId, voucherId) => `/receipts/${voucherId}`);
    const listFyVouchers = vi.spyOn(api, "listFyVouchers").mockResolvedValue([bill(1), bill(2)]);
    render(
      <ReceiptViewer
        api={api}
        societyId={17}
        vouchers={[bill(1)]}
        selectedExpense={null}
        onLinkVoucher={vi.fn().mockResolvedValue(undefined)}
      />
    );

    fireEvent.click(screen.getByRole("button", { name: "All FY" }));
    expect(await screen.findByRole("button", { name: /VCH-2/ })).toBeTruthy();
    expect(listFyVouchers).toHaveBeenCalledWith(17);
  });
});
