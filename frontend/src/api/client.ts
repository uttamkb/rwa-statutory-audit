export interface DesktopBridge {
  getApiBaseUrl?: () => string;
  pickFolder?: () => Promise<string | null>;
  pickFiles?: (options?: {
    multi?: boolean;
    filters?: Array<{ name: string; extensions: string[] }>;
  }) => Promise<string[]>;
  openPath?: (targetPath: string) => Promise<void>;
  openGoogleCloudConsole?: () => Promise<void>;
}

export interface TrackerSyncStatus {
  target_name: string | null;
  output_path?: string;
  output_dir?: string;
  file_exists?: boolean;
  configured: boolean;
  pending_count: number;
  last_error: string;
}

export type ReceiptReviewStatus = "unlinked" | "suggested" | "verified";

export type CardDecisionAction =
  | "link_expense" | "unlink_expense" | "reject_expense_suggestion" | "restore_expense_suggestion"
  | "link_receipt" | "unlink_receipt" | "reject_receipt_suggestion" | "restore_receipt_suggestion"
  | "link_settlement" | "unlink_settlement" | "mark_unpaid" | "confirm_allocation" | "reopen_allocation";

export interface CardPayment {
  id: number;
  txn_date: string;
  month_key: string;
  narration: string;
  debit_paise: number;
}

export interface CardStatement {
  id: number;
  period_start: string | null;
  period_end: string | null;
  opening_paise: number | null;
  purchases_paise: number | null;
  payments_credits_paise: number | null;
  total_due_paise: number | null;
  card_ref: string | null;
  complete: boolean;
  active: number;
  issues: string[];
  balance_status: "balanced" | "unbalanced" | "unknown";
  settlement_status: "settled" | "unpaid" | "review" | "unknown";
  bank_txn_id: number | null;
  stale_settlements: Array<{ linked_id: number; origin: string; note: string }>;
  stale_decisions: Array<{ action: string; linked_id: number; note: string }>;
  candidate_bank_payments: CardPayment[];
}

export interface CardPurchase {
  line_id: number | null;
  statement_active: boolean;
  expense_entry_id: number | null;
  txn_date: string;
  merchant: string;
  amount_paise: number;
  purchase_status: "matched" | "suggested" | "unmatched" | "pending" | "stale";
  receipt_status: "auto_verified" | "human_verified" | "suggested" | "unlinked" | "stale";
  voucher_id: number | null;
  candidate_expense_ids: number[];
  candidate_voucher_ids: number[];
  rejected_expense_ids: number[];
  rejected_voucher_ids: number[];
  stale_links: Array<{ link_type: "expense" | "receipt"; linked_id: number; origin: string; note: string }>;
  stale_decisions: Array<{ action: string; linked_id: number; note: string }>;
}

export interface CardMonth {
  month_key: string;
  statements: CardStatement[];
  purchases: CardPurchase[];
  allocations: Array<{
    expense_entry_id: number;
    txn_date: string;
    amount_paise: number;
    months: Record<string, number>;
    review_status: "proposed" | "confirmed";
  }>;
  available_expenses: Array<{
    id: number; txn_date: string; month_key: string; vendor_name: string; description: string; amount_paise: number;
  }>;
  available_receipts: Array<{
    id: number; voucher_code: string; file_name: string; file_type: string; ocr_vendor: string;
    ocr_date: string; ocr_amount_paise: number; ocr_confidence: string;
  }>;
  unmatched_bank_payments: CardPayment[];
}

export interface VoucherAllocation {
  expense_entry_id: number;
  vendor_name: string;
  amount_paise: number;
  txn_date: string;
  month_key: string;
  receipt_review_status: ReceiptReviewStatus;
}

export interface Voucher {
  id: number;
  voucher_code: string;
  month_key: string;
  file_name: string;
  file_type: string;
  ocr_vendor: string;
  ocr_date: string;
  ocr_invoice_no: string;
  ocr_amount_paise: number;
  ocr_confidence: string;
  is_linked: boolean;
  linked_count: number;
  linked_expenses: VoucherAllocation[];
  linked_paise: number;
  is_other_month: boolean;
}

export interface AgmBudgetInsightsResponse {
  analysis: {
    society_name: string;
    financial_year: string;
    as_of_date: string;
    data_through: string;
    elapsed_months: number;
    remaining_months: number;
    months_with_entries: number;
    expense_entry_count: number;
    actual_total_paise: number;
    forecast_total_paise: number | null;
    confidence: string;
    categories: Array<{
      category: string;
      actual_paise: number;
      share_percent: number;
      forecast_paise: number | null;
      active_months: number;
      confidence: string;
    }>;
    monthly_totals: Array<{
      month_key: string;
      amount_paise: number | null;
      entry_count: number;
    }>;
    recommendations: Array<{
      title: string;
      evidence: string;
      action: string;
      guardrail: string;
      references: string[];
    }>;
  };
  excel_path: string;
  report_path: string;
  excel_filename: string;
  report_filename: string;
  report_markdown: string;
  output_dir: string;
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

const TIER_EXPLANATIONS: Record<string, string> = {
  TIER1_EXACT: "Exact amount, paid within 3 days of the expense date, and the vendor name matched.",
  TIER2_WINDOW: "Exact amount, paid within 7 days of the expense date.",
  TIER3_TDS_NET: "Bank amount equals the expense amount after TDS was deducted.",
  TIER3_SPLIT_CC: "Settled through a credit card bill or split across several entries.",
  MANUAL_OVERRIDE: "Linked by an auditor, not by the automatic matcher.",
};

export function explainMatch(tier: string, notes?: string | null): string {
  const base = TIER_EXPLANATIONS[tier] ?? "Matched by the reconciliation engine.";
  const note = (notes ?? "").trim();
  // "Exact amount, ..." is the matcher's own boilerplate for tiers 1-2; the sentence above already says it.
  if (!note || note.startsWith("Exact amount") || base.includes(note)) return base;
  return `${base} ${note}`;
}

export function isNonExpenseMatchTier(tier: string, status: string): boolean {
  return (
    ["INTERNAL_TRANSFER", "REVERSAL", "NON_EXPENSE_FD", "PETTY_CASH", "TDS_CHALLAN"].includes(tier) ||
    ["CC_BILL_PAYMENT", "NON_EXPENSE_TRANSFER", "INTERNAL_TRANSFER"].includes(status)
  );
}

export class ApiError extends Error {
  constructor(message: string, readonly status: number, readonly detail?: any) {
    super(message);
    this.name = "ApiError";
  }
}

function parseErrorDetail(raw: string): any {
  try {
    return JSON.parse(raw)?.detail;
  } catch {
    return undefined;
  }
}

function parseErrorMessage(raw: string, status: number): string {
  try {
    const parsed = JSON.parse(raw);
    if (typeof parsed?.detail === "string") return parsed.detail;
    if (typeof parsed?.detail?.message === "string") return parsed.detail.message;
  } catch {
    // plain text
  }
  if (status === 422) return `Statement balance verification failed: ${raw}`;
  if (status === 404) return `Requested record was not found (${raw || "404"}).`;
  return raw || `Request failed (HTTP ${status}). Verify the local audit engine is running.`;
}

export interface IncomeRow {
  txn_id: number;
  content_key: string;
  txn_date: string;
  month_key: string;
  narration: string;
  amount_paise: number;
  category: string;
  source: "AUTO" | "MANUAL";
}

export interface Statements {
  basis: string;
  receipts: Array<{ category: string; amount_paise: number }>;
  total_receipts_paise: number;
  payments: Array<{ category: string; amount_paise: number }>;
  total_payments_paise: number;
  income: Array<{ category: string; amount_paise: number }>;
  non_income_receipts: Array<{ category: string; amount_paise: number }>;
  total_income_paise: number;
  gap_months: string[];
  incomplete_accounts: string[];
  surplus_paise: number;
  opening_total_paise: number;
  closing_total_paise: number;
  reconciling_difference_paise: number;
  fingerprint: string;
}

export interface FindingAreaSummary {
  area: string;
  severity: string;
  months: number;
  total_impact_paise: number;
  month_keys: string[];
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
      throw new ApiError(parseErrorMessage(text, res.status), res.status, parseErrorDetail(text));
    }
    return res.json() as Promise<T>;
  }

  getLegacyPdfPasswords(societyId: number) {
    return this.request<{ legacy_count: number }>(`/workspaces/${societyId}/pdf-passwords`);
  }

  removeLegacyPdfPasswords(societyId: number) {
    return this.request<{ removed: number }>(`/workspaces/${societyId}/pdf-passwords`, { method: "DELETE" });
  }

  health() {
    return this.request<{ status: string; version: string; ocr?: "installed" | "missing" }>("/health");
  }

  listWorkspaces() {
    return this.request<{ workspaces: Array<Record<string, any>> }>("/workspaces");
  }

  openWorkspace(payload: {
    workspace_dir: string;
    society_name?: string;
    financial_year: string;
    opening_petty_cash_inr?: number;
    approval_threshold_inr?: number;
    from_source_files?: boolean;
    confirm_financial_year_change?: boolean;
  }) {
    return this.request<{
      society_id: number;
      society: Record<string, any>;
      detected_files: { bank_pdfs: string[]; trackers: string[]; bills_dir: string | null };
      created_folders: string[];
    }>("/workspaces/open", { method: "POST", body: JSON.stringify(payload) });
  }

  importWorkspace(
    societyId: number,
    pdfPasswords: Record<string, string> = {},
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
      unreadable_pdf_files?: string[];
      warnings?: string[];
      audit_scope: {
        financial_year: string;
        start_date: string;
        end_date: string;
        out_of_scope: {
          bank_transactions: number;
          expense_entries: number;
          vouchers: number;
        };
      };
    }>(`/workspaces/${societyId}/import`, {
      method: "POST",
      body: JSON.stringify({
        pdf_passwords: pdfPasswords,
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

  getFindingsSummary(societyId: number) {
    return this.request<{ areas: FindingAreaSummary[] }>(`/workspaces/${societyId}/findings/summary`);
  }

  getMonthDetail(societyId: number, monthKey: string) {
    return this.request<{
      month_key: string;
      accounts: any[];
      matched: any[];
      unrecorded_debits: any[];
      unmatched_expenses: any[];
      vouchers: Voucher[];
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

  getCardReconciliation(societyId: number, monthKey: string) {
    return this.request<CardMonth>(`/workspaces/${societyId}/months/${monthKey}/card-reconciliation`);
  }

  setCardDecision(societyId: number, payload: {
    month_key: string; action: CardDecisionAction; target_id: number; linked_ids: number[]; note: string;
  }) {
    return this.request<CardMonth>(`/workspaces/${societyId}/card-reconciliation/decisions`, {
      method: "POST",
      body: JSON.stringify(payload),
    });
  }

  listFyVouchers(societyId: number) {
    return this.request<Voucher[]>(`/workspaces/${societyId}/vouchers?scope=fy`);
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
      verify_receipt?: boolean;
      preserve_existing_receipt?: boolean;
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

  async confirmReceiptReview(societyId: number, expenseEntryId: number, voucherId: number): Promise<void> {
    await this.request<{ status: "verified" }>(`/workspaces/${societyId}/receipt-reviews`, {
      method: "POST",
      body: JSON.stringify({ expense_entry_id: expenseEntryId, voucher_id: voucherId }),
    });
  }

  rereadVoucher(societyId: number, voucherId: number) {
    return this.request<{
      outcome: "updated" | "ambiguous" | "manual_preserved" | "ocr_unavailable";
      voucher: Voucher;
    }>(`/workspaces/${societyId}/vouchers/${voucherId}/reread`, { method: "POST" });
  }

  correctVoucher(
    societyId: number,
    voucherId: number,
    patch: { amount_inr?: string; vendor?: string; date?: string }
  ) {
    return this.request<{
      status: string;
      voucher: { id: number; ocr_amount_paise: number; ocr_vendor: string; ocr_date: string; ocr_confidence: string };
    }>(`/workspaces/${societyId}/vouchers/${voucherId}`, {
      method: "PATCH",
      body: JSON.stringify(patch),
    });
  }

  voucherFileUrl(societyId: number, voucherId: number): string {
    return `${this.baseUrl}/workspaces/${societyId}/vouchers/${voucherId}/file`;
  }

  exportDownloadUrl(societyId: number, filename: string): string {
    return `${this.baseUrl}/workspaces/${societyId}/exports/${encodeURIComponent(filename)}`;
  }

  getIncome(societyId: number, months: string[]) {
    return this.request<{ rows: IncomeRow[]; categories: string[] }>(
      `/workspaces/${societyId}/income?months=${encodeURIComponent(months.join(","))}`
    );
  }

  setIncomeCategory(societyId: number, txnId: number, category: string) {
    return this.request<{ txn_id: number; category: string }>(
      `/workspaces/${societyId}/income/${txnId}`,
      { method: "PUT", body: JSON.stringify({ category }) }
    );
  }

  getStatements(societyId: number, months: string[]) {
    return this.request<Statements>(
      `/workspaces/${societyId}/statements?months=${encodeURIComponent(months.join(","))}`
    );
  }

  getLicence(societyId: number) {
    return this.request<{ licensed: boolean; reason: string }>(`/workspaces/${societyId}/licence`);
  }

  setLicence(societyId: number, key: string) {
    return this.request<{ licensed: boolean; reason: string }>(`/workspaces/${societyId}/licence`, {
      method: "POST",
      body: JSON.stringify({ key }),
    });
  }

  exportPack(societyId: number, months: string[]) {
    return this.request<{
      licensed: boolean;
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

  generateAgmBudgetInsights(societyId: number) {
    return this.request<AgmBudgetInsightsResponse>(
      `/workspaces/${societyId}/agm-budget-insights`,
      { method: "POST" }
    );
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
      financial_year?: string;
      fy_start_date?: string;
      fy_end_date?: string;
      imported_count?: number;
      app_logged_count?: number;
      tracker_sync: TrackerSyncStatus;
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
    return res.json() as Promise<{
      expense: Record<string, any>;
      voucher: Record<string, any> | null;
      tracker_sync: TrackerSyncStatus;
    }>;
  }

  async attachExpenseReceipt(societyId: number, expenseId: number, formData: FormData) {
    const res = await fetch(
      `${this.baseUrl}/workspaces/${societyId}/expenses/${expenseId}/receipt`,
      { method: "POST", body: formData }
    );
    if (!res.ok) {
      const text = await res.text();
      throw new Error(parseErrorMessage(text, res.status));
    }
    return res.json() as Promise<{
      expense: Record<string, any>;
      voucher: Record<string, any>;
      tracker_sync: TrackerSyncStatus;
    }>;
  }

  updateExpense(societyId: number, expenseId: number, payload: Record<string, any>) {
    return this.request<{
      expense: Record<string, any>;
      tracker_sync: TrackerSyncStatus;
    }>(
      `/workspaces/${societyId}/expenses/${expenseId}`,
      { method: "PUT", body: JSON.stringify(payload) }
    );
  }

  deleteExpense(societyId: number, expenseId: number) {
    return this.request<{
      status: string;
      expense_id: number;
      tracker_sync: TrackerSyncStatus;
    }>(
      `/workspaces/${societyId}/expenses/${expenseId}`,
      { method: "DELETE" }
    );
  }

  retryExpenseTrackerSync(societyId: number) {
    return this.request<TrackerSyncStatus & { synced_count: number }>(
      `/workspaces/${societyId}/expenses/sync-tracker`,
      { method: "POST" }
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
      society_name: string;
      financial_year: string;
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
      society_name: string;
      financial_year: string;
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
