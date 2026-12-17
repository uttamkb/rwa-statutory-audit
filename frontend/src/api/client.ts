export interface DesktopBridge {
  getApiBaseUrl?: () => string;
  pickFolder?: () => Promise<string | null>;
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

export class AuditApiClient {
  readonly baseUrl: string;

  constructor(baseUrl?: string) {
    this.baseUrl = (baseUrl || resolveApiBaseUrl(typeof window !== "undefined" ? window.desktopBridge : undefined)).replace(/\/$/, "");
  }

  private async request<T>(path: string, init?: RequestInit): Promise<T> {
    const res = await fetch(`${this.baseUrl}${path}`, {
      headers: { "Content-Type": "application/json" },
      ...init,
    });
    if (!res.ok) {
      const text = await res.text();
      throw new Error(text || `HTTP ${res.status}`);
    }
    return res.json() as Promise<T>;
  }

  health() {
    return this.request<{ status: string; version: string }>("/health");
  }

  openWorkspace(payload: {
    workspace_dir: string;
    society_name: string;
    financial_year: string;
    opening_petty_cash_inr: number;
  }) {
    return this.request<{
      society_id: number;
      society: Record<string, any>;
      detected_files: { bank_pdfs: string[]; trackers: string[]; bills_dir: string | null };
    }>("/workspaces/open", { method: "POST", body: JSON.stringify(payload) });
  }

  importWorkspace(societyId: number, pdfPasswords: Record<string, string> = {}) {
    return this.request<{
      bank_statements: any[];
      expense_rows_imported: number;
      expense_rows_updated: number;
      vouchers_added: number;
      vouchers_existing: number;
      password_required_files: string[];
    }>(`/workspaces/${societyId}/import`, {
      method: "POST",
      body: JSON.stringify({ pdf_passwords: pdfPasswords }),
    });
  }

  listMonths(societyId: number) {
    return this.request<{
      months: Array<{
        month_key: string;
        bank_debits_count: number;
        bank_debits_paise: number;
        unrecorded_count: number;
        vouchers_count: number;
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

  voucherFileUrl(societyId: number, voucherId: number): string {
    return `${this.baseUrl}/workspaces/${societyId}/vouchers/${voucherId}/file`;
  }

  exportPack(societyId: number, months: string[]) {
    return this.request<{
      stitched: any;
      excel_path: string;
      report_path: string;
      output_dir: string;
    }>(`/workspaces/${societyId}/export`, {
      method: "POST",
      body: JSON.stringify({ months }),
    });
  }
}
