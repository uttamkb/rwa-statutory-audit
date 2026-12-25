import { describe, expect, it, vi } from "vitest";
import { AuditApiClient, explainMatch, formatInrFromPaise, resolveApiBaseUrl } from "../src/api/client";

describe("api client helpers", () => {
  it("formats paise to Indian rupee display", () => {
    expect(formatInrFromPaise(10921700)).toBe("₹1,09,217.00");
    expect(formatInrFromPaise(50001180)).toBe("₹5,00,011.80");
    expect(formatInrFromPaise(0)).toBe("₹0.00");
  });

  it("uses desktopBridge API base URL when present, otherwise localhost fallback", () => {
    expect(resolveApiBaseUrl(undefined)).toBe("http://127.0.0.1:8000");
    expect(resolveApiBaseUrl({ getApiBaseUrl: () => "http://127.0.0.1:54321" })).toBe(
      "http://127.0.0.1:54321"
    );
  });

  it("requests financial-year vouchers from the scoped endpoint", async () => {
    const fetchMock = vi.fn().mockResolvedValue({
      ok: true,
      json: async () => [],
    });
    vi.stubGlobal("fetch", fetchMock);
    try {
      await new AuditApiClient("http://127.0.0.1:8000").listFyVouchers(17);
      expect(fetchMock).toHaveBeenCalledWith(
        "http://127.0.0.1:8000/workspaces/17/vouchers?scope=fy",
        expect.objectContaining({ headers: { "Content-Type": "application/json" } })
      );
    } finally {
      vi.unstubAllGlobals();
    }
  });

  it("requests Google Drive status for a workspace", async () => {
    const fetchMock = vi.fn().mockResolvedValue({
      ok: true,
      json: async () => ({
        society_name: "Sanvi RWA",
        financial_year: "FY 2026-27",
        drive_folder_id: "folder-id",
        sync_history: [],
      }),
    });
    vi.stubGlobal("fetch", fetchMock);
    try {
      const status = await new AuditApiClient("http://127.0.0.1:8000").getGDriveStatus(17);
      expect(fetchMock).toHaveBeenCalledWith(
        "http://127.0.0.1:8000/workspaces/17/gdrive/status",
        expect.objectContaining({ headers: { "Content-Type": "application/json" } })
      );
      expect(status.society_name).toBe("Sanvi RWA");
      expect(status.financial_year).toBe("FY 2026-27");
    } finally {
      vi.unstubAllGlobals();
    }
  });

  it("returns tracker sync paths and FY provenance counts from listExpenses", async () => {
    const fetchMock = vi.fn().mockResolvedValue({
      ok: true,
      json: async () => ({
        expenses: [],
        categories: {},
        approval_threshold_paise: 2500000,
        financial_year: "FY 2026-27",
        fy_start_date: "2026-04-01",
        fy_end_date: "2027-03-31",
        imported_count: 14,
        app_logged_count: 3,
        tracker_sync: {
          target_name: "Expense_tracker_FY_2026-27_AppExport.xlsx",
          output_path: "/ws/audit_output/consolidated/Expense_tracker_FY_2026-27_AppExport.xlsx",
          output_dir: "/ws/audit_output/consolidated",
          configured: true,
          pending_count: 0,
          last_error: "",
        },
      }),
    });
    vi.stubGlobal("fetch", fetchMock);
    try {
      const res = await new AuditApiClient("http://127.0.0.1:8000").listExpenses(17);
      expect(res.financial_year).toBe("FY 2026-27");
      expect(res.fy_start_date).toBe("2026-04-01");
      expect(res.fy_end_date).toBe("2027-03-31");
      expect(res.imported_count).toBe(14);
      expect(res.app_logged_count).toBe(3);
      expect(res.tracker_sync.output_dir).toBe("/ws/audit_output/consolidated");
      expect(res.tracker_sync.output_path).toContain("_AppExport.xlsx");
    } finally {
      vi.unstubAllGlobals();
    }
  });
});

describe("explainMatch", () => {
  it("explains the tier in plain English", () => {
    expect(explainMatch("TIER1_EXACT")).toContain("3 days");
  });
  it("appends a note that adds information", () => {
    const text = explainMatch("MANUAL_OVERRIDE", "Verified with bank");
    expect(text).toContain("auditor");
    expect(text).toContain("Verified with bank");
  });
  it("falls back for unknown tiers and null notes", () => {
    expect(explainMatch("SOMETHING_NEW", null)).toBe("Matched by the reconciliation engine.");
  });
  it("does not repeat a note already contained in the explanation", () => {
    const text = explainMatch("TIER2_WINDOW", "Exact amount, date <=7d");
    expect(text.match(/7 days/g)).toHaveLength(1);
    expect(text).not.toContain("<=7d");
  });
});
