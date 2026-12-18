export interface DesktopBridge {
  getApiBaseUrl?: () => string;
  pickFolder?: () => Promise<string | null>;
  pickFiles?: (options?: {
    multi?: boolean;
    filters?: Array<{ name: string; extensions: string[] }>;
  }) => Promise<string[]>;
  openPath?: (targetPath: string) => Promise<void>;
}

declare global {
  interface Window {
    desktopBridge?: DesktopBridge;
  }
}

export function resolveApiBaseUrl(bridge?: DesktopBridge): string {
  const fromBridge = bridge?.getApiBaseUrl?.();
  if (fromBridge) return fromBridge.replace(/\/$/, "");
  if (
    typeof window !== "undefined" &&
    window.location?.origin &&
    /^http:\/\/(127\.0\.0\.1|localhost)(:\d+)?$/.test(window.location.origin) &&
    window.location.port !== "5173"
  ) {
    return window.location.origin;
  }
  return "http://127.0.0.1:8000";
}

export function formatInrFromPaise(paise: number): string {
  const sign = paise < 0 ? "-" : "";
  const abs = Math.abs(Math.round(paise));
  const rupees = Math.floor(abs / 100);
  const rem = abs % 100;
  const s = String(rupees);
  let grouped = s;
  if (s.length > 3) {
    const last3 = s.slice(-3);
    let rest = s.slice(0, -3);
    const parts: string[] = [];
    while (rest.length > 2) {
      parts.push(rest.slice(-2));
      rest = rest.slice(0, -2);
    }
    if (rest) parts.push(rest);
    grouped = parts.reverse().join(",") + "," + last3;
  }
  return `${sign}₹${grouped}.${String(rem).padStart(2, "0")}`;
}

const MONTH_NAMES = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];

export function formatMonthLabel(monthKey: string): string {
  const m = /^(\d{4})-(\d{2})$/.exec(monthKey || "");
  if (!m) return monthKey || "—";
  const idx = Number(m[2]) - 1;
  return `${MONTH_NAMES[idx] ?? m[2]} ${m[1]}`;
}

export function formatDisplayDate(isoDate: string): string {
  const m = /^(\d{4})-(\d{2})-(\d{2})$/.exec(isoDate || "");
  if (!m) return isoDate || "—";
  const idx = Number(m[2]) - 1;
  return `${m[3]} ${MONTH_NAMES[idx] ?? m[2]} ${m[1]}`;
}

const TIER_LABELS: Record<string, string> = {
  TIER1_EXACT: "Exact Match",
  TIER2_WINDOW: "Date-Window Match",
  TIER3_SPLIT_CC: "Split / Card Match",
  TIER3_TDS_NET: "Net-of-TDS Match",
  CROSS_MONTH_TIMING: "Cross-Month Timing",
  INTERNAL_TRANSFER: "Internal Transfer",
  REVERSAL: "Auto-Reversal",
  NON_EXPENSE_FD: "Fixed Deposit Transfer",
  PETTY_CASH: "Petty Cash Withdrawal",
  TDS_CHALLAN: "TDS Challan Remittance",
  MANUAL_OVERRIDE: "Auditor Override",
};

export function formatMatchTier(tier: string): string {
  return TIER_LABELS[tier] || tier;
}

export function isNonExpenseMatchTier(tier: string, status: string): boolean {
  return (
    ["INTERNAL_TRANSFER", "REVERSAL", "NON_EXPENSE_FD", "PETTY_CASH", "TDS_CHALLAN"].includes(tier) ||
    ["CC_BILL_PAYMENT", "NON_EXPENSE_TRANSFER", "INTERNAL_TRANSFER"].includes(status)
  );
}

function parseErrorMessage(raw: string, status: number): string {
  try {
    const parsed = JSON.parse(raw);
    if (typeof parsed?.detail === "string") return parsed.detail;
  } catch {
    // plain text
  }
  if (status === 422) return `Statement balance verification failed: ${raw}`;
  if (status === 404) return `Requested record was not found (${raw || "404"}).`;
  return raw || `Request failed (HTTP ${status}). Verify the local audit engine is running.`;
}

export class AuditApiClient {
  readonly baseUrl: string;

  constructor(baseUrl?: string) {
    this.baseUrl = (
      baseUrl || resolveApiBaseUrl(typeof window !== "undefined" ? window.desktopBridge : undefined)
    ).replace(/\/$/, "");
  }

  private async request<T>(path: string, init?: RequestInit): Promise<T> {
    const res = await fetch(`${this.baseUrl}${path}`, {
      headers: { "Content-Type": "application/json" },
      ...init,
    });
    if (!res.ok) {
      const text = await res.text();
      throw new Error(parseErrorMessage(text, res.status));
    }
    return res.json() as Promise<T>;
  }

  health() {
    return this.request<{ status: string; version: string }>("/health");
  }

  listWorkspaces() {
    return this.request<{ workspaces: Array<Record<string, any>> }>("/workspaces");
  }

  openWorkspace(payload: {
    workspace_dir: string;
    society_name: string;
    financial_year: string;
    opening_petty_cash_inr: number;
    approval_threshold_inr?: number;
  }) {
    return this.request<{
      society_id: number;
      society: Record<string, any>;
      detected_files: { bank_pdfs: string[]; trackers: string[]; bills_dir: string | null };
    }>("/workspaces/open", { method: "POST", body: JSON.stringify(payload) });
  }

  importWorkspace(
    societyId: number,
    pdfPasswords: Record<string, string> = {},
    fyStartYear = 2026,
    explicitSources?: {
      bank_pdf_paths?: string[];
      tracker_paths?: string[];
      bills_dir?: string | null;
    }
  ) {
    return this.request<{
      bank_statements: any[];
      unmapped_bank_files?: Array<{
        file_path: string;
        file_name: string;
        header_signature: string;
        headers: string[];
        sample_rows: string[][];
      }>;
      expense_rows_imported: number;
      expense_rows_updated: number;
      vouchers_added: number;
      vouchers_existing: number;
      skipped_unsupported_files?: number;
      password_required_files: string[];
      warnings?: string[];
    }>(`/workspaces/${societyId}/import`, {
      method: "POST",
      body: JSON.stringify({
        pdf_passwords: pdfPasswords,
        fy_start_year: fyStartYear,
        bank_pdf_paths: explicitSources?.bank_pdf_paths || [],
        tracker_paths: explicitSources?.tracker_paths || [],
        bills_dir: explicitSources?.bills_dir ?? null,
      }),
    });
  }

  reconcileAll(societyId: number) {
    return this.request<{ months_reconciled: string[]; results: any[] }>(
      `/workspaces/${societyId}/reconcile-all`,
      { method: "POST" }
    );
  }

  saveBankCsvProfile(
    societyId: number,
    payload: {
      header_signature: string;
      bank_name: string;
      account_no: string;
      fund_type: "OPERATING" | "CORPUS";
      mapping: Record<string, string>;
    }
  ) {
    return this.request<{ status: string; profile: Record<string, any> }>(
      `/workspaces/${societyId}/bank-csv-profiles`,
      { method: "POST", body: JSON.stringify(payload) }
    );
  }

  updateAccountFundType(societyId: number, accountId: number, fundType: "OPERATING" | "CORPUS") {
    return this.request<{ status: string; fund_type: string; months_refreshed: string[] }>(
      `/workspaces/${societyId}/accounts/${accountId}/fund-type`,
      { method: "POST", body: JSON.stringify({ fund_type: fundType }) }
    );
  }

  listMonths(societyId: number) {
    return this.request<{
      months: Array<{
        month_key: string;
        bank_debits_count: number;
        bank_debits_paise: number;
        unrecorded_count: number;
        unrecorded_paise: number;
        vouchers_count: number;
        vouched_count: number;
        findings_count: number;
        reconciled: boolean;
      }>;
    }>(`/workspaces/${societyId}/months`);
  }

  reconcileMonth(societyId: number, monthKey: string) {
    return this.request<{ reconciliation: any; findings: any[] }>(
      `/workspaces/${societyId}/months/${monthKey}/reconcile`,
      { method: "POST" }
    );
  }

  getMonthDetail(societyId: number, monthKey: string) {
    return this.request<{
      month_key: string;
      accounts: any[];
      matched: any[];
      unrecorded_debits: any[];
      unmatched_expenses: any[];
      vouchers: any[];
      findings: any[];
      bridges: {
        cc_bill_payments_paise: number;
        cc_register_swipes_paise: number;
        cc_variance_paise: number;
        petty_cash_opening_paise: number;
        petty_cash_withdrawals_paise: number;
        petty_cash_expenses_paise: number;
        petty_cash_closing_paise: number;
        tds_deducted_paise: number;
        tds_challans_paise: number;
      };
    }>(`/workspaces/${societyId}/months/${monthKey}`);
  }

  saveOverride(
    societyId: number,
    payload: {
      month_key: string;
      target_type: string;
      target_id: number;
      resolution_type: string;
      linked_id?: number;
      note: string;
    }
  ) {
    return this.request<{ override_id: number; status: string }>(
      `/workspaces/${societyId}/overrides`,
      { method: "POST", body: JSON.stringify(payload) }
    );
  }

  revertOverride(societyId: number, overrideId: number) {
    return this.request<{ status: string; month_key: string }>(
      `/workspaces/${societyId}/overrides/${overrideId}`,
      { method: "DELETE" }
    );
  }

  unlinkVoucher(societyId: number, expenseEntryId: number) {
    return this.request<{ status: string }>(`/workspaces/${societyId}/vouchers/unlink`, {
      method: "POST",
      body: JSON.stringify({ expense_entry_id: expenseEntryId }),
    });
  }

  voucherFileUrl(societyId: number, voucherId: number): string {
    return `${this.baseUrl}/workspaces/${societyId}/vouchers/${voucherId}/file`;
  }

  exportDownloadUrl(societyId: number, filename: string): string {
    return `${this.baseUrl}/workspaces/${societyId}/exports/${encodeURIComponent(filename)}`;
  }

  exportPack(societyId: number, months: string[]) {
    return this.request<{
      stitched: any;
      excel_path: string;
      report_path: string;
      excel_filename: string;
      report_filename: string;
      report_markdown: string;
      output_dir: string;
    }>(`/workspaces/${societyId}/export`, {
      method: "POST",
      body: JSON.stringify({ months }),
    });
  }

  listExpenses(societyId: number, params?: { month_key?: string; source?: string }) {
    const qs = new URLSearchParams();
    if (params?.month_key) qs.set("month_key", params.month_key);
    if (params?.source) qs.set("source", params.source);
    const suffix = qs.toString() ? `?${qs.toString()}` : "";
    return this.request<{
      expenses: Array<Record<string, any>>;
      categories: Record<string, string[]>;
      approval_threshold_paise?: number;
    }>(`/workspaces/${societyId}/expenses${suffix}`);
  }

  async logExpense(societyId: number, formData: FormData) {
    const res = await fetch(`${this.baseUrl}/workspaces/${societyId}/expenses`, {
      method: "POST",
      body: formData,
    });
    if (!res.ok) {
      const text = await res.text();
      throw new Error(parseErrorMessage(text, res.status));
    }
    return res.json() as Promise<{ expense: Record<string, any>; voucher: Record<string, any> | null }>;
  }

  updateExpense(societyId: number, expenseId: number, payload: Record<string, any>) {
    return this.request<{ expense: Record<string, any> }>(
      `/workspaces/${societyId}/expenses/${expenseId}`,
      { method: "PUT", body: JSON.stringify(payload) }
    );
  }

  deleteExpense(societyId: number, expenseId: number) {
    return this.request<{ status: string; expense_id: number }>(
      `/workspaces/${societyId}/expenses/${expenseId}`,
      { method: "DELETE" }
    );
  }

  exportExpensesXlsx(societyId: number) {
    return this.request<{ excel_path: string; filename: string; output_dir: string }>(
      `/workspaces/${societyId}/expenses/export-xlsx`,
      { method: "POST" }
    );
  }

  getGDriveStatus(societyId: number) {
    return this.request<{
      client_configured: boolean;
      client_id_masked: string;
      connected: boolean;
      connected_email: string;
      connected_name: string;
      drive_folder_id: string;
      tracked_files_count: number;
      sync_history: Array<{
        id: number;
        synced_at: string;
        drive_folder_id: string;
        files_uploaded: number;
        status: string;
      }>;
    }>(`/workspaces/${societyId}/gdrive/status`);
  }

  saveGDriveConfig(
    societyId: number,
    payload: { folder_url?: string; client_id?: string; client_secret?: string }
  ) {
    return this.request<{
      client_configured: boolean;
      client_id_masked: string;
      connected: boolean;
      connected_email: string;
      connected_name: string;
      drive_folder_id: string;
      tracked_files_count: number;
      sync_history: any[];
    }>(`/workspaces/${societyId}/gdrive/config`, {
      method: "POST",
      body: JSON.stringify(payload),
    });
  }

  connectGDrive(societyId: number) {
    return this.request<Record<string, any>>(`/workspaces/${societyId}/gdrive/connect`, {
      method: "POST",
    });
  }

  disconnectGDrive(societyId: number) {
    return this.request<Record<string, any>>(`/workspaces/${societyId}/gdrive/disconnect`, {
      method: "POST",
    });
  }

  syncGDrive(societyId: number, includeSourceFiles = true) {
    return this.request<{
      status: string;
      drive_folder_id: string;
      drive_folder_name: string;
      society_subfolder: string;
      files_uploaded: number;
      files_skipped: number;
      bytes_uploaded: number;
    }>(`/workspaces/${societyId}/gdrive/sync`, {
      method: "POST",
      body: JSON.stringify({ include_source_files: includeSourceFiles }),
    });
  }

  restoreGDrive(societyId: number) {
    return this.request<{
      status: string;
      integrity_ok: boolean;
      restored_to: string;
      previous_backup: string;
      drive_file_id: string;
    }>(`/workspaces/${societyId}/gdrive/restore`, {
      method: "POST",
    });
  }
}
