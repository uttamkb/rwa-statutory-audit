// @vitest-environment jsdom
import React from "react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { ApiError, AuditApiClient } from "../src/api/client";
import { WorkspaceHome } from "../src/pages/WorkspaceHome";

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
  delete (window as any).desktopBridge;
});

const SAVED = {
  id: 1,
  name: "Saved Society",
  financial_year: "FY 2026-27",
  workspace_dir: "/synthetic/ws",
  opening_petty_cash_paise: 750000,
  approval_threshold_paise: 400000,
};

function setup(detected = { bank_pdfs: [] as string[], trackers: [] as string[] }) {
  const api = new AuditApiClient("http://127.0.0.1:8000");
  vi.spyOn(api, "listWorkspaces").mockResolvedValue({ workspaces: [SAVED] });
  const open = vi.spyOn(api, "openWorkspace").mockResolvedValue({
    society_id: 1,
    society: SAVED,
    detected_files: { ...detected, bills_dir: null },
    created_folders: [],
  });
  vi.spyOn(api, "importWorkspace").mockResolvedValue({
    bank_statements: [],
    unmapped_bank_files: [],
    expense_rows_imported: 7,
    expense_rows_updated: 0,
    vouchers_added: 0,
    vouchers_existing: 0,
    password_required_files: [],
    audit_scope: {
      financial_year: "FY 2026-27",
      start_date: "2026-04-01",
      end_date: "2027-03-31",
      out_of_scope: { bank_transactions: 0, expense_entries: 0, vouchers: 0 },
    },
  } as any);
  vi.spyOn(api, "reconcileAll").mockResolvedValue({ months_reconciled: ["2026-04"] } as any);
  const onReady = vi.fn();
  render(<WorkspaceHome api={api} onWorkspaceReady={onReady} />);
  return { api, open, onReady };
}

const run = () => fireEvent.click(screen.getByRole("button", { name: /Import, Verify & Reconcile/ }));
const showSettings = () => fireEvent.click(screen.getByRole("button", { name: /^Optional Audit Settings/ }));
const field = (label: string) => screen.getByLabelText(label) as HTMLInputElement;

describe("WorkspaceHome saved settings", () => {
  it("shows import phase feedback and blocks another import until the workflow finishes", async () => {
    const { api } = setup({ bank_pdfs: [], trackers: ["/synthetic/ws/tracker.csv"] });
    const imported = await api.importWorkspace(1);
    let finish!: (result: typeof imported) => void;
    const pending = new Promise<typeof imported>((resolve) => { finish = resolve; });
    vi.mocked(api.importWorkspace).mockClear().mockReturnValueOnce(pending);
    fireEvent.change(screen.getByLabelText("Local Workspace Folder Path"), { target: { value: "/synthetic/ws" } });
    run();
    const button = await screen.findByRole("button", { name: "Importing statements & verifying running balances..." }) as HTMLButtonElement;
    expect(button.disabled).toBe(true);
    expect(button.querySelector(".processing-spinner")).toBeTruthy();
    fireEvent.click(button);
    expect(api.importWorkspace).toHaveBeenCalledTimes(1);
    finish(imported);
    expect(await screen.findByText(/No bank statements were imported/i)).toBeTruthy();
    expect((await screen.findByRole("button", { name: /Import, Verify & Reconcile/ }) as HTMLButtonElement).disabled).toBe(false);
  });

  it("warns when expenses were imported without a bank statement", async () => {
    setup({ bank_pdfs: [], trackers: ["/synthetic/ws/tracker.csv"] });
    fireEvent.change(screen.getByLabelText("Local Workspace Folder Path"), { target: { value: "/synthetic/ws" } });
    run();

    expect(await screen.findByText(/No bank statements were imported/i)).toBeTruthy();
    expect(screen.queryByText(/Balances Verified/i)).toBeNull();
    expect(screen.getByRole("button", { name: /Open Workbench Anyway/ })).toBeTruthy();
  });

  it("does not claim verification for a statement without running balances", async () => {
    const { api } = setup({ bank_pdfs: ["/synthetic/ws/bank.csv"], trackers: ["/synthetic/ws/tracker.csv"] });
    const imported = await api.importWorkspace(1);
    vi.mocked(api.importWorkspace).mockResolvedValue({
      ...imported,
      bank_statements: [{
        account_no: "123", fund_type: "OPERATING", txns: 1,
        closing_balance_paise: 0, balance_verified: false, variance_paise: 0,
      }],
    });
    fireEvent.change(screen.getByLabelText("Local Workspace Folder Path"), { target: { value: "/synthetic/ws" } });
    run();

    expect(await screen.findByText(/Bank balances could not be verified/i)).toBeTruthy();
    expect(screen.queryByText(/Balances Verified/i)).toBeNull();
  });

  it("retains verified status when an imported statement is verified", async () => {
    const { api } = setup({ bank_pdfs: ["/synthetic/ws/bank.pdf"], trackers: ["/synthetic/ws/tracker.csv"] });
    const imported = await api.importWorkspace(1);
    vi.mocked(api.importWorkspace).mockResolvedValue({
      ...imported,
      bank_statements: [{
        account_no: "123", fund_type: "OPERATING", txns: 1,
        closing_balance_paise: 0, balance_verified: true, variance_paise: 0,
      }],
    });
    fireEvent.change(screen.getByLabelText("Local Workspace Folder Path"), { target: { value: "/synthetic/ws" } });
    run();

    expect(await screen.findByText(/Balances Verified & 1 Month/)).toBeTruthy();
  });

  it("shows the saved petty cash and approval limit on Re-Scan", async () => {
    setup();
    fireEvent.click(await screen.findByRole("button", { name: "Re-Scan / Add Month" }));
    showSettings();

    expect(field("Opening Cash (₹)").value).toBe("7500");
    expect(field("Approval Limit (₹)").value).toBe("4000");
  });

  it("sends only the settings the user typed and keeps the saved society name", async () => {
    const { open, onReady } = setup({ bank_pdfs: ["/synthetic/ws/a.pdf"], trackers: [] });
    await screen.findByRole("button", { name: "Re-Scan / Add Month" });
    fireEvent.change(screen.getByLabelText("Local Workspace Folder Path"), { target: { value: "/synthetic/ws" } });
    showSettings();
    fireEvent.change(field("Approval Limit (₹)"), { target: { value: "9000" } });
    run();

    fireEvent.click(await screen.findByRole("button", { name: /Open Workbench Anyway/ }));
    const payload = open.mock.calls[0][0];
    expect(payload.society_name).toBeUndefined();
    expect(payload.opening_petty_cash_inr).toBeUndefined();
    expect(payload.approval_threshold_inr).toBe(9000);
    expect(onReady).toHaveBeenCalledWith(1, "Saved Society");
  });

  it("summarises the files the user picked in 3-step mode", async () => {
    (window as any).desktopBridge = {
      pickFiles: vi
        .fn()
        .mockResolvedValueOnce(["/synthetic/ws/statements/a.pdf"])
        .mockResolvedValueOnce(["/synthetic/ws/register/tracker.csv"]),
    };
    const { open } = setup({ bank_pdfs: ["x.pdf", "y.pdf"], trackers: [] });
    fireEvent.click(screen.getByRole("button", { name: /Pick Files Directly/ }));
    fireEvent.click(screen.getByRole("button", { name: /Select Bank PDF/ }));
    await screen.findByText(/1 PDF\(s\): a\.pdf/);
    fireEvent.click(screen.getByRole("button", { name: /Select Expense File/ }));
    await screen.findByText("tracker.csv");
    run();

    await waitFor(() =>
      expect(screen.getByText(/Imported Sources:/).textContent).toContain("1 Bank PDF(s) · 1 Expense Tracker(s)")
    );
    expect(open.mock.calls[0][0].from_source_files).toBe(true);
  });
});

describe("WorkspaceHome financial year change", () => {
  it("asks before changing a saved audit's year and resends only when confirmed", async () => {
    const { open } = setup({ bank_pdfs: ["/synthetic/ws/a.pdf"], trackers: [] });
    open.mockRejectedValueOnce(
      new ApiError("This folder is saved as FY 2026-27.", 409, {
        code: "financial_year_change",
        saved_financial_year: "FY 2026-27",
      })
    );
    await screen.findByRole("button", { name: "Re-Scan / Add Month" });
    fireEvent.change(screen.getByLabelText("Local Workspace Folder Path"), { target: { value: "/synthetic/ws" } });
    fireEvent.change(screen.getByLabelText("Financial Year"), { target: { value: "FY 2025-26" } });
    run();

    expect(await screen.findByRole("button", { name: "Keep FY 2026-27" })).toBeTruthy();
    expect(open).toHaveBeenCalledTimes(1);
    fireEvent.click(screen.getByRole("button", { name: "Change to FY 2025-26" }));
    await waitFor(() => expect(open).toHaveBeenCalledTimes(2));
    expect(open.mock.calls[1][0]).toMatchObject({
      financial_year: "FY 2025-26",
      confirm_financial_year_change: true,
    });
  });
});
