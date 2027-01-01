// @vitest-environment jsdom
import React from "react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { AuditApiClient } from "../src/api/client";
import { LogExpense } from "../src/pages/LogExpense";

afterEach(() => {
  cleanup();
  try {
    window.localStorage?.removeItem("rwa.cutoverDismissed.17");
  } catch {
    // ignore environments without localStorage
  }
});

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

  it("shows imported Excel rows by default, populates vendor autocomplete from them, and warns on duplicate against an imported Excel row", async () => {
    const api = new AuditApiClient("http://127.0.0.1:8000");
    const tracker = { target_name: null, configured: false, pending_count: 0, last_error: "" };
    const listSpy = vi.spyOn(api, "listExpenses").mockResolvedValue({
      expenses: [
        {
          id: 1,
          source: "IMPORTED_XLSX",
          txn_date: "2026-12-10",
          month_key: "2026-12",
          category: "Utilities",
          subcategory: "Diesel",
          description: "DG diesel refill",
          amount_paise: 3_639_600,
          payment_method: "NEFT",
          vendor_name: "Surya Power",
          receipt_no: "INV-DEC",
          approved_by: "Treasurer",
        },
      ],
      categories: { Utilities: ["Diesel", "Electricity"] },
      financial_year: "FY 2026-27",
      fy_start_date: "2026-04-01",
      fy_end_date: "2027-03-31",
      imported_count: 1,
      app_logged_count: 0,
      tracker_sync: tracker,
    });
    const logSpy = vi.spyOn(api, "logExpense");

    const { container } = render(<LogExpense api={api} societyId={17} />);

    // Must load full FY without ?source=APP_LOGGED
    await waitFor(() => expect(listSpy).toHaveBeenCalledWith(17));
    expect(await screen.findByText("Surya Power")).toBeTruthy();

    // Vendor autocomplete datalist includes imported Excel vendor
    const datalist = container.querySelector("#rwa-vendor-suggestions");
    expect(datalist?.innerHTML).toContain("Surya Power");

    // Attempting to log the same date + amount + vendor triggers duplicate guard
    fireEvent.change(screen.getByLabelText(/Expense Date/i), { target: { value: "2026-12-10" } });
    fireEvent.change(screen.getByLabelText(/Amount \(₹\)/), { target: { value: "36396" } });
    fireEvent.change(screen.getByLabelText(/Vendor \/ Payee/i), { target: { value: "Surya Power" } });
    fireEvent.click(screen.getByRole("button", { name: "Save Expense" }));

    expect(await screen.findByText(/already exists/i)).toBeTruthy();
    expect(logSpy).not.toHaveBeenCalled();
  });

  it("filters cleanly between All, Excel, and App pills and toggles Newest/Oldest sort", async () => {
    const api = new AuditApiClient("http://127.0.0.1:8000");
    const tracker = { target_name: null, configured: false, pending_count: 0, last_error: "" };
    vi.spyOn(api, "listExpenses").mockResolvedValue({
      expenses: [
        {
          id: 2,
          source: "APP_LOGGED",
          txn_date: "2027-01-12",
          month_key: "2027-01",
          category: "Utilities",
          subcategory: "Water",
          description: "Jan tanker",
          amount_paise: 500_000,
          payment_method: "UPI",
          vendor_name: "Om Shakthi",
        },
        {
          id: 1,
          source: "IMPORTED_XLSX",
          txn_date: "2026-04-15",
          month_key: "2026-04",
          category: "Housekeeping",
          subcategory: "",
          description: "Apr cleaning",
          amount_paise: 1_200_000,
          payment_method: "NEFT",
          vendor_name: "Swachha",
        },
      ],
      categories: { Utilities: ["Water"], Housekeeping: [] },
      financial_year: "FY 2026-27",
      fy_start_date: "2026-04-01",
      fy_end_date: "2027-03-31",
      imported_count: 1,
      app_logged_count: 1,
      tracker_sync: tracker,
    });

    render(<LogExpense api={api} societyId={17} />);
    expect(await screen.findByRole("button", { name: /All \(2\)/i })).toBeTruthy();
    expect(screen.getByRole("button", { name: /Excel \(1\)/i })).toBeTruthy();
    expect(screen.getByRole("button", { name: /App \(1\)/i })).toBeTruthy();

    // Default Newest first -> Om Shakthi (2027-01-12) before Swachha (2026-04-15)
    let rows = screen.getAllByRole("row").slice(1);
    expect(rows[0].textContent).toContain("Om Shakthi");
    expect(rows[1].textContent).toContain("Swachha");

    // Toggle to Oldest first
    fireEvent.change(screen.getByLabelText(/Sort expenses/i), { target: { value: "oldest" } });
    rows = screen.getAllByRole("row").slice(1);
    expect(rows[0].textContent).toContain("Swachha");
    expect(rows[1].textContent).toContain("Om Shakthi");

    // Filter to Excel only
    fireEvent.click(screen.getByRole("button", { name: /Excel \(1\)/i }));
    rows = screen.getAllByRole("row").slice(1);
    expect(rows).toHaveLength(1);
    expect(rows[0].textContent).toContain("Swachha");

    // Filter to App only
    fireEvent.click(screen.getByRole("button", { name: /App \(1\)/i }));
    rows = screen.getAllByRole("row").slice(1);
    expect(rows).toHaveLength(1);
    expect(rows[0].textContent).toContain("Om Shakthi");
  });

  it("renders plain-language Combined FY Register strip with Open Folder button and no SQLite jargon", async () => {
    const api = new AuditApiClient("http://127.0.0.1:8000");
    const openPath = vi.fn().mockResolvedValue(undefined);
    (window as any).desktopBridge = { openPath };
    try {
      vi.spyOn(api, "listExpenses").mockResolvedValue({
        expenses: [],
        categories: { Utilities: ["Power"] },
        financial_year: "FY 2026-27",
        fy_start_date: "2026-04-01",
        fy_end_date: "2027-03-31",
        imported_count: 5,
        app_logged_count: 2,
        tracker_sync: {
          target_name: "Expense_tracker_FY_2026-27_AppExport.xlsx",
          output_path: "/ws/audit_output/consolidated/Expense_tracker_FY_2026-27_AppExport.xlsx",
          output_dir: "/ws/audit_output/consolidated",
          file_exists: true,
          configured: true,
          pending_count: 0,
          last_error: "",
        },
      });

      const { container } = render(<LogExpense api={api} societyId={17} />);
      expect(await screen.findByText(/Combined FY Register/i)).toBeTruthy();
      expect(screen.getByText(/Expense_tracker_FY_2026-27_AppExport\.xlsx/i)).toBeTruthy();
      expect(screen.getByRole("link", { name: /Download \.xlsx/i })).toBeTruthy();
      expect(container.textContent).not.toMatch(/SQLite/i);
      expect(container.textContent).not.toMatch(/app-managed workbook/i);

      const openBtn = screen.getByRole("button", { name: /Open Folder/i });
      fireEvent.click(openBtn);
      expect(openPath).toHaveBeenCalledWith("/ws/audit_output/consolidated");
    } finally {
      delete (window as any).desktopBridge;
    }
  });

  it("shows pre-export fallback copy without Download link when file_exists is false", async () => {
    const api = new AuditApiClient("http://127.0.0.1:8000");
    vi.spyOn(api, "listExpenses").mockResolvedValue({
      expenses: [],
      categories: { Utilities: ["Power"] },
      financial_year: "FY 2026-27",
      fy_start_date: "2026-04-01",
      fy_end_date: "2027-03-31",
      imported_count: 2,
      app_logged_count: 0,
      tracker_sync: {
        target_name: "Expense_tracker_FY_2026-27_AppExport.xlsx",
        output_path: "/ws/audit_output/consolidated/Expense_tracker_FY_2026-27_AppExport.xlsx",
        output_dir: "/ws/audit_output/consolidated",
        file_exists: false,
        configured: true,
        pending_count: 0,
        last_error: "",
      },
    });

    render(<LogExpense api={api} societyId={17} />);
    expect(await screen.findByText(/Saves automatically to/i)).toBeTruthy();
    expect(screen.queryByRole("link", { name: /Download \.xlsx/i })).toBeNull();
  });

  it("shows dismissible mid-year cutover banner when imported_count > 0 and app_logged_count === 0", async () => {
    const api = new AuditApiClient("http://127.0.0.1:8000");
    vi.spyOn(api, "listExpenses").mockResolvedValue({
      expenses: [
        {
          id: 1,
          source: "IMPORTED_XLSX",
          txn_date: "2026-12-10",
          month_key: "2026-12",
          category: "Utilities",
          amount_paise: 100_000,
          payment_method: "NEFT",
          vendor_name: "BESCOM",
        },
      ],
      categories: { Utilities: ["Power"] },
      financial_year: "FY 2026-27",
      fy_start_date: "2026-04-01",
      fy_end_date: "2027-03-31",
      imported_count: 1,
      app_logged_count: 0,
      tracker_sync: { target_name: null, configured: false, pending_count: 0, last_error: "" },
    });

    render(<LogExpense api={api} societyId={17} />);
    expect(await screen.findByText(/Switched mid-year\?/i)).toBeTruthy();
    const guidance = screen.getByText(/Switched mid-year\?/i).closest("details");
    expect(guidance?.open).toBe(false);
    fireEvent.click(screen.getByText(/Switched mid-year\?/i));
    expect(screen.getByText(/do not copy/i)).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: /Got it/i }));
    expect(screen.queryByText(/Switched mid-year\?/i)).toBeNull();
  });

  it("shows Excel badge and Locked (Excel) guidance on imported rows", async () => {
    const api = new AuditApiClient("http://127.0.0.1:8000");
    vi.spyOn(api, "listExpenses").mockResolvedValue({
      expenses: [
        {
          id: 1,
          source: "IMPORTED_XLSX",
          txn_date: "2026-12-10",
          month_key: "2026-12",
          category: "Utilities",
          amount_paise: 100_000,
          payment_method: "NEFT",
          vendor_name: "BESCOM",
        },
        {
          id: 2,
          source: "APP_LOGGED",
          txn_date: "2027-01-10",
          month_key: "2027-01",
          category: "Utilities",
          amount_paise: 200_000,
          payment_method: "UPI",
          vendor_name: "Om Shakthi",
        },
      ],
      categories: { Utilities: ["Power"] },
      financial_year: "FY 2026-27",
      fy_start_date: "2026-04-01",
      fy_end_date: "2027-03-31",
      imported_count: 1,
      app_logged_count: 1,
      tracker_sync: { target_name: null, configured: false, pending_count: 0, last_error: "" },
    });

    render(<LogExpense api={api} societyId={17} />);
    expect(await screen.findByText("Locked (Excel)")).toBeTruthy();
    expect(screen.getByRole("button", { name: /Why Excel rows are locked/i })).toBeTruthy();
    // Row source badges
    const rows = screen.getAllByRole("row").slice(1);
    expect(rows[0].textContent).toContain("App");
    expect(rows[1].textContent).toContain("Excel");
  });

  it("shows inline amber warning when entered date falls outside active FY", async () => {
    const api = new AuditApiClient("http://127.0.0.1:8000");
    vi.spyOn(api, "listExpenses").mockResolvedValue({
      expenses: [],
      categories: { Utilities: ["Power"] },
      financial_year: "FY 2026-27",
      fy_start_date: "2026-04-01",
      fy_end_date: "2027-03-31",
      imported_count: 0,
      app_logged_count: 0,
      tracker_sync: { target_name: null, configured: false, pending_count: 0, last_error: "" },
    });

    render(<LogExpense api={api} societyId={17} />);
    const dateInput = await screen.findByLabelText(/Expense Date/i);
    fireEvent.change(dateInput, { target: { value: "2026-01-15" } });
    const warn = await screen.findByRole("alert");
    expect(warn.textContent).toMatch(/outside FY 2026-27/i);
  });

  it("warns when the saved bill is already attached to another payment", async () => {
    const api = new AuditApiClient("http://127.0.0.1:8000");
    const tracker = { target_name: null, configured: false, pending_count: 0, last_error: "" };
    vi.spyOn(api, "listExpenses").mockResolvedValue({
      expenses: [
        {
          id: 1, source: "APP_LOGGED", txn_date: "2026-05-01", month_key: "2026-05",
          category: "Utilities", amount_paise: 150_000, vendor_name: "First Vendor",
          voucher_id: 3, voucher_code: "VCH-2026-05-001",
        },
      ],
      categories: { Utilities: ["Power"] },
      tracker_sync: tracker,
    });
    vi.spyOn(api, "logExpense").mockResolvedValue({
      expense: { id: 2, amount_paise: 980_000 },
      voucher: { id: 3, voucher_code: "VCH-2026-05-001" },
      tracker_sync: tracker,
    } as any);

    render(<LogExpense api={api} societyId={17} />);
    fireEvent.change(await screen.findByLabelText(/Amount \(₹\)/), { target: { value: "9800" } });
    await screen.findByText("First Vendor");
    fireEvent.click(screen.getByRole("button", { name: "Save Expense" }));

    const warning = await screen.findByText(/already attached to another payment/i);
    expect(warning.textContent).toContain("First Vendor");
    expect(warning.textContent).toContain("₹1,500.00");
  });
});
