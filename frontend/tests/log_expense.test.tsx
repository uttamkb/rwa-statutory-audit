// @vitest-environment jsdom
import React from "react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { AuditApiClient } from "../src/api/client";
import { LogExpense } from "../src/pages/LogExpense";

afterEach(cleanup);

describe("LogExpense receipt preview", () => {
  it("records an advance with the agreed total without changing the payment amount", async () => {
    const api = new AuditApiClient("http://127.0.0.1:8000");
    const tracker = { target_name: null, configured: false, pending_count: 0, last_error: "" };
    vi.spyOn(api, "listExpenses").mockResolvedValue({
      expenses: [], categories: { Utilities: ["Electricity"] }, tracker_sync: tracker,
    });
    const log = vi.spyOn(api, "logExpense").mockResolvedValue({
      expense: { amount_paise: 3_000_000 }, voucher: null, tracker_sync: tracker,
    });
    render(<LogExpense api={api} societyId={17} />);
    fireEvent.change(await screen.findByLabelText(/Amount \(₹\)/), { target: { value: "30000" } });
    fireEvent.click(screen.getByRole("checkbox", { name: /advance payment/i }));
    fireEvent.change(screen.getByLabelText(/agreed total/i), { target: { value: "75000" } });
    fireEvent.click(screen.getByRole("button", { name: "Save Expense" }));
    await waitFor(() => expect(log).toHaveBeenCalledOnce());
    const form = log.mock.calls[0][1];
    expect(form.get("amount_inr")).toBe("30000");
    expect(form.get("is_advance")).toBe("true");
    expect(form.get("agreed_total_inr")).toBe("75000");
  });

  it("uses the shared inspector controls and can expand into full-window mode", async () => {
    const api = new AuditApiClient("http://127.0.0.1:8000");
    vi.spyOn(api, "listExpenses").mockResolvedValue({
      expenses: [
        {
          id: 5,
          txn_date: "2026-05-08",
          category: "Utilities",
          subcategory: "",
          description: "Common area electricity",
          amount_paise: 1_425_075,
          agreed_total_paise: 2_500_000,
          payment_method: "NEFT",
          vendor_name: "BESCOM",
          voucher_id: 12,
          voucher_code: "VCH-12",
          voucher_file_name: "bescom-may.jpg",
          voucher_file_path: "/workspace/bescom-may.jpg",
        },
      ],
      categories: { Utilities: ["Electricity"] },
      tracker_sync: {
        target_name: null,
        configured: false,
        pending_count: 0,
        last_error: "",
      },
    });
    vi.spyOn(api, "voucherFileUrl").mockReturnValue("/receipts/12");

    render(<LogExpense api={api} societyId={17} />);
    expect(await screen.findByText(/Advance.*₹25,000.00 agreed/i)).toBeTruthy();
    fireEvent.click(await screen.findByRole("button", { name: "VCH-12" }));

    const preview = screen.getByRole("dialog", { name: "Receipt preview VCH-12" });
    expect(screen.getByRole("button", { name: "Magnifier" })).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Open in full window" }));
    expect(screen.getByRole("dialog", { name: "Receipt inspector" })).toBeTruthy();
    expect(preview).toBeTruthy();
  });
});
