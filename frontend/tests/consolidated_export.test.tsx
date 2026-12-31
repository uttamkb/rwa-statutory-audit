// @vitest-environment jsdom
import React from "react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, render, screen } from "@testing-library/react";
import { AuditApiClient } from "../src/api/client";
import { ConsolidatedExport } from "../src/pages/ConsolidatedExport";

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
});

describe("ConsolidatedExport provenance strip", () => {
  it("shows combined Excel and app-logged provenance counts for the active FY", async () => {
    const api = new AuditApiClient("http://127.0.0.1:8000");
    vi.spyOn(api, "listExpenses").mockResolvedValue({
      expenses: [],
      categories: {},
      financial_year: "FY 2026-27",
      fy_start_date: "2026-04-01",
      fy_end_date: "2027-03-31",
      imported_count: 142,
      app_logged_count: 18,
      tracker_sync: {
        target_name: "Expense_tracker_FY_2026-27_AppExport.xlsx",
        configured: true,
        pending_count: 0,
        last_error: "",
      },
    });
    vi.spyOn(api, "getStatements").mockResolvedValue({
      opening_total_paise: 0,
      closing_total_paise: 0,
      total_receipts_paise: 0,
      total_payments_paise: 0,
      receipts: [],
      payments: [],
      income: [],
      expenditure: [],
      total_income_paise: 0,
      total_expenditure_paise: 0,
      surplus_paise: 0,
      unclassified_income_count: 0,
      unverified_accounts: [],
      incomplete_accounts: [],
      gap_months: [],
      non_income_receipts: [],
      basis: "Cash basis",
      fingerprint: "0123456789abcdef0123456789abcdef",
      unrecorded_bank_debits_count: 0,
      unrecorded_bank_debits_paise: 0,
    } as any);
    vi.spyOn(api, "getIncome").mockResolvedValue({ rows: [], categories: [] } as any);
    vi.spyOn(api, "getLicence").mockResolvedValue({ licensed: true, reason: "" });

    render(
      <ConsolidatedExport
        api={api}
        societyId={17}
        months={["2026-04", "2027-01"]}
        onBack={vi.fn()}
      />
    );

    const banner = await screen.findByText(/Combined FY 2026-27 Register/i);
    const text = banner.closest("div")?.textContent || banner.textContent || "";
    expect(text).toContain("142 imported from Excel");
    expect(text).toContain("18 logged in app");
    expect(text).toContain("160 total expenses");
  });
});
