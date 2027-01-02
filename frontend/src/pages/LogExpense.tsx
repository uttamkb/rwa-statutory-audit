import React, { useEffect, useMemo, useRef, useState } from "react";
import {
  AuditApiClient,
  formatDisplayDate,
  formatInrFromPaise,
  formatMonthLabel,
  TrackerSyncStatus,
} from "../api/client";
import { HelpTip } from "../components/HelpTip";
import { ReceiptInspector } from "../components/ReceiptInspector";
import { ProcessingButton } from "../components/ProcessingButton";
import { AlertTriangle, Eye, FileText, Pencil, Trash2, Upload, X } from "lucide-react";

interface Props {
  api: AuditApiClient;
  societyId: number;
}

const PAYMENT_METHODS = [
  "UPI",
  "NEFT",
  "IMPS",
  "Credit Card",
  "Cash",
  "Cheque",
  "Auto-Debit",
];

const INPUT_CLS =
  "mt-1 w-full rounded-lg border border-slate-300 px-3 py-2 text-sm text-slate-900 bg-white placeholder:text-slate-600 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-blue-600 focus-visible:border-blue-600";

function todayIso(): string {
  const d = new Date();
  const y = d.getFullYear();
  const m = String(d.getMonth() + 1).padStart(2, "0");
  const day = String(d.getDate()).padStart(2, "0");
  return `${y}-${m}-${day}`;
}

function parseAmountInput(raw: string): number {
  const cleaned = raw.replace(/[₹,\s]/g, "").trim();
  if (!cleaned) return NaN;
  return Number(cleaned);
}

function clampDateToFy(isoDate: string, fyStart: string, fyEnd: string): string {
  if (!fyStart || !fyEnd) return isoDate;
  if (isoDate < fyStart) return fyStart;
  if (isoDate > fyEnd) return fyEnd;
  return isoDate;
}

function trackerWritebackNote(status?: TrackerSyncStatus): string {
  if (!status?.configured) return " Combined FY Excel register will refresh after your next save.";
  if (status.pending_count > 0) return ` Combined FY Excel update is pending: ${status.last_error || "retry required."}`;
  return ` Combined FY Excel register updated (${status.target_name}).`;
}

function readCutoverDismissed(societyId: number): boolean {
  try {
    return window.localStorage?.getItem(`rwa.cutoverDismissed.${societyId}`) === "1";
  } catch {
    return false;
  }
}

function writeCutoverDismissed(societyId: number): void {
  try {
    window.localStorage?.setItem(`rwa.cutoverDismissed.${societyId}`, "1");
  } catch {
    // ignore storage errors
  }
}

export function LogExpense({ api, societyId }: Props) {
  const [categories, setCategories] = useState<Record<string, string[]>>({});
  const [expenses, setExpenses] = useState<Array<Record<string, any>>>([]);
  const [approvalThresholdPaise, setApprovalThresholdPaise] = useState<number>(2500000);
  const [financialYear, setFinancialYear] = useState<string>("");
  const [fyStartDate, setFyStartDate] = useState<string>("");
  const [fyEndDate, setFyEndDate] = useState<string>("");
  const [serverImportedCount, setServerImportedCount] = useState<number | null>(null);
  const [serverAppLoggedCount, setServerAppLoggedCount] = useState<number | null>(null);
  const [cutoverDismissed, setCutoverDismissed] = useState<boolean>(() => readCutoverDismissed(societyId));
  const [dateTouched, setDateTouched] = useState<boolean>(false);
  const [filterSource, setFilterSource] = useState<"ALL" | "IMPORTED_XLSX" | "APP_LOGGED">("ALL");
  const [filterMonth, setFilterMonth] = useState<string>("ALL");
  const [sortOrder, setSortOrder] = useState<"newest" | "oldest">("newest");
  const [searchQuery, setSearchQuery] = useState<string>("");
  const [showAllRows, setShowAllRows] = useState<boolean>(false);
  const [loading, setLoading] = useState<boolean>(true);

  const [editingId, setEditingId] = useState<number | null>(null);
  const [txnDate, setTxnDate] = useState(todayIso());
  const [category, setCategory] = useState("Utilities");
  const [subcategory, setSubcategory] = useState("");
  const [amountInr, setAmountInr] = useState("");
  const [isAdvance, setIsAdvance] = useState(false);
  const [agreedTotalInr, setAgreedTotalInr] = useState("");
  const [paymentMethod, setPaymentMethod] = useState("UPI");
  const [vendorName, setVendorName] = useState("");
  const [receiptNo, setReceiptNo] = useState("");
  const [approvedBy, setApprovedBy] = useState("");
  const [description, setDescription] = useState("");
  const [receiptFile, setReceiptFile] = useState<File | null>(null);
  const [receiptPreviewUrl, setReceiptPreviewUrl] = useState<string | null>(null);
  const [editingVoucher, setEditingVoucher] = useState<{
    voucherId: number;
    voucherCode: string;
    fileName: string;
    filePath?: string;
  } | null>(null);
  const [dragActive, setDragActive] = useState(false);

  const [duplicateWarning, setDuplicateWarning] = useState<string | null>(null);
  const [confirmDeleteId, setConfirmDeleteId] = useState<number | null>(null);
  const [deletingId, setDeletingId] = useState<number | null>(null);
  const [previewVoucher, setPreviewVoucher] = useState<{
    voucherId: number;
    voucherCode: string;
    fileName: string;
    filePath?: string;
  } | null>(null);
  const [inspectorMode, setInspectorMode] = useState<"inline" | "window">("inline");

  const fileInputRef = useRef<HTMLInputElement | null>(null);
  const amountInputRef = useRef<HTMLInputElement | null>(null);
  const reqSeqRef = useRef<number>(0);

  function openVoucherPreview(voucher: NonNullable<typeof previewVoucher>) {
    setInspectorMode("inline");
    setPreviewVoucher(voucher);
  }

  const [saving, setSaving] = useState(false);
  const [exporting, setExporting] = useState(false);
  const [syncingTracker, setSyncingTracker] = useState(false);
  const [trackerSyncLoaded, setTrackerSyncLoaded] = useState(false);
  const [trackerSync, setTrackerSync] = useState<TrackerSyncStatus>({
    target_name: null,
    configured: false,
    pending_count: 0,
    last_error: "",
  });
  const [exportResult, setExportResult] = useState<{
    excel_path: string;
    filename: string;
    output_dir: string;
  } | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [sharedBillWarning, setSharedBillWarning] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  const resetForm = (keepDate = true, nextFyStart = fyStartDate, nextFyEnd = fyEndDate) => {
    setEditingId(null);
    if (!keepDate) {
      setTxnDate(clampDateToFy(todayIso(), nextFyStart, nextFyEnd));
      setDateTouched(false);
    }
    setAmountInr("");
    setIsAdvance(false);
    setAgreedTotalInr("");
    setVendorName("");
    setReceiptNo("");
    setApprovedBy("");
    setDescription("");
    setReceiptFile(null);
    setEditingVoucher(null);
    setDuplicateWarning(null);
    if (fileInputRef.current) fileInputRef.current.value = "";
  };

  // Manage object URL lifecycle for image thumbnail preview
  useEffect(() => {
    if (!receiptFile || !receiptFile.type.startsWith("image/")) {
      setReceiptPreviewUrl(null);
      return;
    }
    const url = URL.createObjectURL(receiptFile);
    setReceiptPreviewUrl(url);
    return () => URL.revokeObjectURL(url);
  }, [receiptFile]);

  // Close delete confirm or receipt modal on Escape
  useEffect(() => {
    const onKeyDown = (e: KeyboardEvent) => {
      if (e.key === "Escape") {
        if (previewVoucher) setPreviewVoucher(null);
        else if (confirmDeleteId !== null) setConfirmDeleteId(null);
      }
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [previewVoucher, confirmDeleteId]);

  const loadExpenses = async (opts?: { isInitialLoad?: boolean }) => {
    const seq = ++reqSeqRef.current;
    setLoading(true);
    try {
      const res = await api.listExpenses(societyId);
      if (seq !== reqSeqRef.current) return;
      setExpenses(res.expenses);
      setCategories(res.categories);
      setTrackerSync(res.tracker_sync);
      setTrackerSyncLoaded(true);
      if (typeof res.approval_threshold_paise === "number") {
        setApprovalThresholdPaise(res.approval_threshold_paise);
      }
      if (res.financial_year) setFinancialYear(res.financial_year);
      if (res.fy_start_date) setFyStartDate(res.fy_start_date);
      if (res.fy_end_date) setFyEndDate(res.fy_end_date);
      if (typeof res.imported_count === "number") setServerImportedCount(res.imported_count);
      if (typeof res.app_logged_count === "number") setServerAppLoggedCount(res.app_logged_count);
      if (
        res.fy_start_date &&
        res.fy_end_date &&
        (opts?.isInitialLoad || (!dateTouched && editingId === null))
      ) {
        setTxnDate((prev) => clampDateToFy(prev, res.fy_start_date!, res.fy_end_date!));
      }
      const catNames = Object.keys(res.categories);
      if (catNames.length > 0 && !res.categories[category]) {
        const first = catNames[0];
        setCategory(first);
        setSubcategory(res.categories[first]?.[0] || "");
      } else if (res.categories[category] && !subcategory) {
        setSubcategory(res.categories[category][0] || "");
      }
    } catch (e: any) {
      if (seq === reqSeqRef.current) {
        setError(e.message || "Could not load expenses.");
      }
    } finally {
      if (seq === reqSeqRef.current) setLoading(false);
    }
  };

  useEffect(() => {
    resetForm(false, "", "");
    setExportResult(null);
    setNotice(null);
    setSharedBillWarning(null);
    setError(null);
    setConfirmDeleteId(null);
    setPreviewVoucher(null);
    setFinancialYear("");
    setFyStartDate("");
    setFyEndDate("");
    setServerImportedCount(null);
    setServerAppLoggedCount(null);
    setFilterSource("ALL");
    setFilterMonth("ALL");
    setSortOrder("newest");
    setSearchQuery("");
    setShowAllRows(false);
    setCutoverDismissed(readCutoverDismissed(societyId));
    setDateTouched(false);
    loadExpenses({ isInitialLoad: true });
  }, [societyId]);

  useEffect(() => {
    setShowAllRows(false);
  }, [filterSource, filterMonth, sortOrder, searchQuery]);

  const subcategories = categories[category] || [];

  const handleCategoryChange = (nextCat: string) => {
    setCategory(nextCat);
    const subs = categories[nextCat] || [];
    setSubcategory(subs[0] || "");
  };

  const parsedAmt = parseAmountInput(amountInr);
  const parsedPaise = Number.isFinite(parsedAmt) && parsedAmt > 0 ? Math.round(parsedAmt * 100) : 0;
  const needsApprovalWarning = parsedPaise >= approvalThresholdPaise && !approvedBy.trim();
  const isCreditCardSelected = paymentMethod.toLowerCase().includes("credit");
  const isDateOutsideFy = Boolean(
    fyStartDate && fyEndDate && txnDate && (txnDate < fyStartDate || txnDate > fyEndDate)
  );

  // Unique vendor & approver suggestions for fast autocomplete
  const vendorSuggestions = useMemo(() => {
    const s = new Set<string>();
    for (const r of expenses) {
      if (r.vendor_name) s.add(String(r.vendor_name));
    }
    return Array.from(s).sort();
  }, [expenses]);

  const approverSuggestions = useMemo(() => {
    const s = new Set<string>(["Treasurer", "Secretary", "President", "MC"]);
    for (const r of expenses) {
      if (r.approved_by) s.add(String(r.approved_by));
    }
    return Array.from(s).sort();
  }, [expenses]);

  const availableMonths = useMemo(() => {
    const s = new Set<string>();
    for (const r of expenses) {
      if (r.month_key) s.add(String(r.month_key));
    }
    return Array.from(s).sort().reverse();
  }, [expenses]);

  const sourceCounts = useMemo(() => {
    let excel = 0;
    let app = 0;
    for (const r of expenses) {
      if (r.source === "APP_LOGGED") app += 1;
      else excel += 1;
    }
    return { all: expenses.length, excel, app };
  }, [expenses]);

  const filteredExpenses = useMemo(() => {
    const q = searchQuery.trim().toLowerCase();
    const qDigits = q.replace(/[₹,\s]/g, "");
    const list = expenses.filter((row) => {
      if (filterSource === "APP_LOGGED" && row.source !== "APP_LOGGED") return false;
      if (filterSource === "IMPORTED_XLSX" && row.source === "APP_LOGGED") return false;
      if (filterMonth !== "ALL" && row.month_key !== filterMonth) return false;
      if (!q) return true;
      const hay = `${row.vendor_name || ""} ${row.description || ""} ${row.category || ""} ${row.subcategory || ""} ${row.receipt_no || ""} ${row.approved_by || ""} ${row.voucher_code || ""}`.toLowerCase();
      if (hay.includes(q)) return true;
      if (qDigits && /^\d+(\.\d+)?$/.test(qDigits)) {
        const amtStr = (Number(row.amount_paise || 0) / 100).toFixed(2);
        if (amtStr.includes(qDigits)) return true;
      }
      return false;
    });
    return [...list].sort((a, b) => {
      const dateCmp = String(a.txn_date || "").localeCompare(String(b.txn_date || ""));
      const idCmp = Number(a.id || 0) - Number(b.id || 0);
      const cmp = dateCmp !== 0 ? dateCmp : idCmp;
      return sortOrder === "newest" ? -cmp : cmp;
    });
  }, [expenses, filterSource, filterMonth, searchQuery, sortOrder]);

  const summaryStats = useMemo(() => {
    let totalPaise = 0;
    let vouchedCount = 0;
    for (const r of filteredExpenses) {
      totalPaise += Number(r.amount_paise || 0);
      if (r.voucher_code) vouchedCount += 1;
    }
    return { count: filteredExpenses.length, totalPaise, vouchedCount };
  }, [filteredExpenses]);

  const visibleExpenses = showAllRows ? filteredExpenses : filteredExpenses.slice(0, 100);

  const startEdit = (row: Record<string, any>) => {
    setError(null);
    setNotice(null);
    setDuplicateWarning(null);
    setConfirmDeleteId(null);
    setEditingId(row.id);
    setTxnDate(row.txn_date || todayIso());
    setCategory(row.category || "Utilities");
    setSubcategory(row.subcategory || "");
    setAmountInr((Number(row.amount_paise || 0) / 100).toFixed(2));
    setIsAdvance(row.agreed_total_paise != null);
    setAgreedTotalInr(row.agreed_total_paise != null ? (Number(row.agreed_total_paise) / 100).toFixed(2) : "");
    setPaymentMethod(row.payment_method || "UPI");
    setVendorName(row.vendor_name || "");
    setReceiptNo(row.receipt_no || "");
    setApprovedBy(row.approved_by || "");
    setDescription(row.description || "");
    setReceiptFile(null);
    setEditingVoucher(
      row.voucher_id && row.voucher_code
        ? {
            voucherId: row.voucher_id,
            voucherCode: row.voucher_code,
            fileName: row.voucher_file_name || row.voucher_code,
            filePath: row.voucher_file_path,
          }
        : null
    );
    if (fileInputRef.current) fileInputRef.current.value = "";
    amountInputRef.current?.focus();
  };

  const handleFileSelect = (file: File | null) => {
    setReceiptFile(file);
    if (!file && fileInputRef.current) {
      fileInputRef.current.value = "";
    }
  };

  const handleDrop = (e: React.DragEvent<HTMLDivElement>) => {
    e.preventDefault();
    setDragActive(false);
    const dropped = e.dataTransfer.files?.[0];
    if (dropped) handleFileSelect(dropped);
  };

  const warnIfBillShared = (voucherId: number, expenseId: number) => {
    const others = expenses.filter((r) => r.voucher_id === voucherId && r.id !== expenseId);
    if (others.length === 0) return;
    const list = others
      .map(
        (r) =>
          `${r.vendor_name || r.description || "Expense"} (${formatInrFromPaise(r.amount_paise)}, ${formatDisplayDate(r.txn_date)})`
      )
      .join("; ");
    setSharedBillWarning(
      `This bill is already attached to another payment: ${list}. Keep it only if one bill covers these payments. It is listed under Audit Controls until the bill total covers them all.`
    );
  };

  const submitExpense = async (bypassDuplicateCheck = false) => {
    if (saving) return;
    setError(null);
    setNotice(null);
    setSharedBillWarning(null);
    setExportResult(null);

    const cleanedAmt = amountInr.replace(/[₹,\s]/g, "").trim();
    const numericAmt = Number(cleanedAmt);
    if (!cleanedAmt || !Number.isFinite(numericAmt) || numericAmt <= 0) {
      setError("Please enter a valid positive amount in ₹.");
      amountInputRef.current?.focus();
      return;
    }

    const candidatePaise = Math.round(numericAmt * 100);
    const normVendor = vendorName.trim().toLowerCase();

    // Duplicate-entry guard on new expense creation
    if (editingId === null && !bypassDuplicateCheck) {
      const dup = expenses.find(
        (r) =>
          r.txn_date === txnDate &&
          Number(r.amount_paise) === candidatePaise &&
          String(r.vendor_name || "").trim().toLowerCase() === normVendor
      );
      if (dup) {
        const dupSource = dup.source === "APP_LOGGED" ? "logged in app" : "imported from Excel";
        setDuplicateWarning(
          `An entry (${dupSource}) for ${formatInrFromPaise(candidatePaise)} (${vendorName.trim() || "no vendor"}) on ${formatDisplayDate(txnDate)} already exists. Click "Save Anyway" if this is a second bill.`
        );
        return;
      }
    }

    setDuplicateWarning(null);
    setSaving(true);
    let expenseDetailsSaved = false;
    try {
      if (editingId !== null) {
        const res = await api.updateExpense(societyId, editingId, {
          txn_date: txnDate,
          category,
          subcategory,
          description: description.trim(),
          amount_inr: cleanedAmt,
          payment_method: paymentMethod,
          vendor_name: vendorName.trim(),
          receipt_no: receiptNo.trim(),
          approved_by: approvedBy.trim(),
          is_advance: isAdvance,
          agreed_total_inr: isAdvance ? agreedTotalInr.replace(/[₹,\s]/g, "") : "",
        });
        expenseDetailsSaved = true;
        let trackerStatus = res.tracker_sync;
        setTrackerSync(trackerStatus);
        let receiptNote = "";
        if (receiptFile) {
          const formData = new FormData();
          formData.append("receipt", receiptFile);
          const attached = await api.attachExpenseReceipt(societyId, editingId, formData);
          trackerStatus = attached.tracker_sync;
          setTrackerSync(trackerStatus);
          receiptNote = ` Receipt saved & linked as ${attached.voucher.voucher_code}.`;
          warnIfBillShared(attached.voucher.id, editingId);
        }
        setNotice(
          `Expense updated (${formatInrFromPaise(res.expense.amount_paise)}).${receiptNote}${trackerWritebackNote(trackerStatus)} Monthly Audit controls refreshed.`
        );
        resetForm(true);
      } else {
        const fd = new FormData();
        fd.append("txn_date", txnDate);
        fd.append("category", category);
        fd.append("subcategory", subcategory);
        fd.append("description", description.trim());
        fd.append("amount_inr", cleanedAmt);
        fd.append("payment_method", paymentMethod);
        fd.append("vendor_name", vendorName.trim());
        fd.append("receipt_no", receiptNo.trim());
        fd.append("approved_by", approvedBy.trim());
        if (isAdvance) {
          fd.append("is_advance", "true");
          fd.append("agreed_total_inr", agreedTotalInr.replace(/[₹,\s]/g, ""));
        }
        if (receiptFile) {
          fd.append("receipt", receiptFile);
        }
        const res = await api.logExpense(societyId, fd);
        setTrackerSync(res.tracker_sync);
        if (res.voucher) warnIfBillShared(res.voucher.id, res.expense.id);
        const voucherNote = res.voucher
          ? ` Receipt saved & linked as ${res.voucher.voucher_code}.`
          : " No bill attached yet — flagged for manual receipt verification in Monthly Audit.";
        setNotice(
          `Expense saved (${formatInrFromPaise(res.expense.amount_paise)}).${voucherNote}${trackerWritebackNote(res.tracker_sync)}`
        );
        resetForm(true);
      }
      await loadExpenses();
      amountInputRef.current?.focus();
    } catch (err: any) {
      if (expenseDetailsSaved) {
        await loadExpenses();
        setError(
          `Expense details were updated, but the receipt could not be attached: ${
            err.message || "Please try again."
          }`
        );
      } else {
        setError(err.message || "Failed to save expense.");
      }
    } finally {
      setSaving(false);
    }
  };

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    await submitExpense(false);
  };

  const handleConfirmDelete = async (expenseId: number) => {
    if (deletingId !== null) return;
    setError(null);
    setNotice(null);
    setExportResult(null);
    setSharedBillWarning(null);
    setDeletingId(expenseId);
    try {
      const deleted = await api.deleteExpense(societyId, expenseId);
      setTrackerSync(deleted.tracker_sync);
      if (editingId === expenseId) resetForm(true);
      setConfirmDeleteId(null);
      setNotice(
        `Expense deleted.${trackerWritebackNote(deleted.tracker_sync)} Monthly Audit refreshed.`
      );
      await loadExpenses();
    } catch (err: any) {
      setError(err.message || "Failed to delete expense.");
    } finally {
      setDeletingId(null);
    }
  };

  const handleRetryTrackerSync = async () => {
    if (syncingTracker) return;
    setSyncingTracker(true);
    setError(null);
    try {
      const status = await api.retryExpenseTrackerSync(societyId);
      setTrackerSync(status);
      if (status.pending_count === 0) {
        setNotice(`All expense changes synced to ${status.target_name}.`);
        await loadExpenses();
      } else {
        setError(status.last_error || `${status.pending_count} tracker change(s) are still pending.`);
      }
    } catch (err: any) {
      setError(err.message || "Could not retry the Expense Tracker update.");
    } finally {
      setSyncingTracker(false);
    }
  };

  const handleExportXlsx = async () => {
    setExporting(true);
    setError(null);
    setNotice(null);
    try {
      const res = await api.exportExpensesXlsx(societyId);
      setExportResult(res);
      setNotice(`Combined FY Excel register refreshed: ${res.filename}`);
    } catch (err: any) {
      setError(err.message || "Failed to export Excel register.");
      await loadExpenses();
    } finally {
      setExporting(false);
    }
  };

  const effectiveImportedCount = serverImportedCount ?? sourceCounts.excel;
  const effectiveAppLoggedCount = serverAppLoggedCount ?? sourceCounts.app;
  const showCutoverBanner =
    !loading && effectiveImportedCount > 0 && effectiveAppLoggedCount === 0 && !cutoverDismissed;

  return (
    <main className="max-w-6xl mx-auto py-8 px-6 space-y-6">
      <div className="flex flex-wrap items-start justify-between gap-4">
        <div>
          <h1 className="text-xl font-bold text-slate-900">Daily Expense Logger</h1>
          <p className="text-sm text-slate-600 mt-1">
            Record society expenses as they happen. Attached receipts are filed safely in your
            monthly Bills folder and linked automatically for statutory audit.
          </p>
          {trackerSyncLoaded && trackerSync.pending_count === 0 && (
            <div
              role="status"
              className="mt-2 flex flex-wrap items-center gap-2 text-xs text-slate-600"
            >
              <span className="font-semibold text-slate-700">Combined FY Register:</span>
              {trackerSync.configured &&
              trackerSync.target_name &&
              trackerSync.file_exists !== false ? (
                <>
                  <code className="rounded bg-slate-100 px-1.5 py-0.5 text-[11px] text-slate-800">
                    audit_output/consolidated/{trackerSync.target_name}
                  </code>
                  <a
                    href={api.exportDownloadUrl(societyId, trackerSync.target_name)}
                    download={trackerSync.target_name}
                    className="rounded border border-slate-300 bg-white px-2 py-0.5 text-[11px] font-semibold text-blue-700 hover:bg-slate-50 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-blue-600"
                  >
                    Download .xlsx
                  </a>
                  {window.desktopBridge?.openPath && trackerSync.output_dir && (
                    <ProcessingButton
                      type="button"
                      onClick={() => window.desktopBridge?.openPath?.(trackerSync.output_dir!)}
                      pendingLabel="Opening register folder..."
                      className="rounded border border-slate-300 bg-white px-2 py-0.5 text-[11px] font-semibold text-slate-700 hover:bg-slate-50 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-blue-600"
                    >
                      Open Folder
                    </ProcessingButton>
                  )}
                </>
              ) : (
                <span>
                  Saves automatically to{" "}
                  <code className="rounded bg-slate-100 px-1 py-0.5 text-[11px] text-slate-800">
                    audit_output/consolidated/
                  </code>{" "}
                  after your next entry. Original files in{" "}
                  <code className="rounded bg-slate-100 px-1 py-0.5 text-[11px] text-slate-800">
                    register/
                  </code>{" "}
                  stay untouched.
                </span>
              )}
            </div>
          )}
        </div>
        <div className="flex items-center gap-2">
          <ProcessingButton
            type="button"
            onClick={handleExportXlsx}
            pendingLabel="Exporting Excel register..."
            disabled={exporting}
            className="px-4 py-2 rounded-lg border border-slate-300 bg-white hover:bg-slate-50 text-slate-800 text-sm font-semibold disabled:opacity-50 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-blue-600"
          >
            {exporting ? "Exporting..." : "Export Updated Excel Register (.xlsx)"}
          </ProcessingButton>
          <HelpTip
            align="right"
            side="bottom"
            label="About Excel Register Export"
            text="The app automatically combines your imported Excel history and new daily entries into a fresh workbook inside audit_output/consolidated/. Your original spreadsheet in register/ is never modified."
          />
        </div>
      </div>

      {trackerSyncLoaded && trackerSync.pending_count > 0 && (
        <div
          role="alert"
          className="rounded-lg border border-amber-300 bg-amber-50 px-4 py-3 text-sm text-amber-950"
        >
          <div className="flex flex-wrap items-center justify-between gap-3">
            <span>
              {trackerSync.pending_count} expense change(s) are saved in the app but not yet written
              to the combined FY Excel register.
              {trackerSync.last_error ? ` ${trackerSync.last_error}` : ""}
            </span>
            {trackerSync.configured && (
              <ProcessingButton
                type="button"
                onClick={handleRetryTrackerSync}
                pendingLabel="Updating expense tracker..."
                disabled={syncingTracker}
                className="rounded-md border border-amber-500 bg-white px-3 py-1.5 text-xs font-semibold text-amber-950 hover:bg-amber-100 disabled:opacity-50 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-blue-600"
              >
                {syncingTracker ? "Retrying..." : "Retry tracker update"}
              </ProcessingButton>
            )}
          </div>
        </div>
      )}

      {showCutoverBanner && (
        <details className="rounded-xl border border-blue-200 bg-blue-50/70 px-4 py-3 text-xs text-slate-800">
          <summary className="cursor-pointer font-semibold text-slate-900 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-blue-600">
            Switched mid-year? Here&apos;s where your old &amp; new expenses live
          </summary>
          <div className="mt-3 flex flex-wrap items-start justify-between gap-3">
            <div className="space-y-1 max-w-3xl">
              <p className="text-slate-700 leading-relaxed">
                Your <strong>{effectiveImportedCount}</strong> earlier Excel entries are already
                loaded below. Record every new daily expense here — the app combines both into{" "}
                <code className="rounded bg-white/80 px-1 py-0.5 text-[11px]">
                  audit_output/consolidated/{trackerSync.target_name || "Expense_tracker_AppExport.xlsx"}
                </code>
                . Keep your original file in{" "}
                <code className="rounded bg-white/80 px-1 py-0.5 text-[11px]">register/</code>{" "}
                untouched and do not copy{" "}
                <code className="rounded bg-white/80 px-1 py-0.5 text-[11px]">*_AppExport.xlsx</code>{" "}
                back into <code className="rounded bg-white/80 px-1 py-0.5 text-[11px]">register/</code>.
              </p>
            </div>
            <button
              type="button"
              onClick={() => {
                setCutoverDismissed(true);
                writeCutoverDismissed(societyId);
              }}
              className="rounded-md border border-blue-300 bg-white px-3 py-1 text-xs font-semibold text-blue-900 hover:bg-blue-100 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-blue-600"
            >
              Got it
            </button>
          </div>
        </details>
      )}

      {/* Persistent ARIA live region so assistive tech reliably announces updates */}
      <div aria-live="polite" role="status">
        {notice && (
          <div className="rounded-lg border border-emerald-300 bg-emerald-50 px-4 py-3 text-sm text-emerald-900 flex flex-wrap items-center justify-between gap-3">
            <span>{notice}</span>
            {exportResult && (
              <div className="flex items-center gap-2">
                <a
                  href={api.exportDownloadUrl(societyId, exportResult.filename)}
                  download={exportResult.filename}
                  className="px-3 py-1 rounded bg-emerald-700 text-white text-xs font-semibold hover:bg-emerald-800 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-blue-600"
                >
                  Download .xlsx
                </a>
                {window.desktopBridge?.openPath && (
                  <ProcessingButton
                    type="button"
                    onClick={() => window.desktopBridge?.openPath?.(exportResult.output_dir)}
                    pendingLabel="Opening export folder..."
                    className="px-3 py-1 rounded border border-emerald-400 bg-white text-emerald-900 text-xs font-semibold hover:bg-emerald-50 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-blue-600"
                  >
                    Open Folder
                  </ProcessingButton>
                )}
              </div>
            )}
          </div>
        )}
      </div>

      {sharedBillWarning && (
        <div
          role="alert"
          className="flex items-start gap-2 rounded-lg border border-amber-300 bg-amber-50 px-4 py-3 text-sm text-amber-950"
        >
          <AlertTriangle className="w-4 h-4 text-amber-700 shrink-0 mt-0.5" aria-hidden="true" />
          <span>{sharedBillWarning}</span>
        </div>
      )}

      {error && (
        <div
          role="alert"
          className="rounded-lg border border-rose-300 bg-rose-50 px-4 py-3 text-sm text-rose-900"
        >
          {error}
        </div>
      )}

      <div className="grid grid-cols-1 lg:grid-cols-12 gap-6 items-start">
        <form
          onSubmit={handleSubmit}
          onKeyDown={(e) => {
            if ((e.metaKey || e.ctrlKey) && e.key === "Enter") {
              e.preventDefault();
              submitExpense(false);
            }
          }}
          className="lg:col-span-5 bg-white rounded-xl border border-slate-200 p-5 space-y-4 shadow-sm"
        >
          <div className="flex items-center justify-between gap-2">
            <h2 className="text-base font-bold text-slate-900">
              {editingId !== null ? "Edit Logged Expense" : "Record New Expense"}
            </h2>
            {editingId !== null && (
              <button
                type="button"
                onClick={() => resetForm(true)}
                className="text-xs font-medium text-slate-600 hover:text-slate-900 underline focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-blue-600 rounded"
              >
                Cancel Edit
              </button>
            )}
          </div>

          <div className="space-y-3">
            <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
              <label className="block text-xs font-semibold text-slate-700">
                Expense Date <span aria-hidden="true">*</span>
                <input
                  type="date"
                  required
                  min={fyStartDate || undefined}
                  max={fyEndDate || undefined}
                  value={txnDate}
                  aria-describedby={isDateOutsideFy ? "fy-date-warn" : undefined}
                  onChange={(e) => {
                    setTxnDate(e.target.value);
                    setDateTouched(true);
                    setDuplicateWarning(null);
                  }}
                  className={`${INPUT_CLS} ${
                    isDateOutsideFy ? "border-amber-500 bg-amber-50/40" : ""
                  }`}
                />
              </label>
              <label className="block text-xs font-semibold text-slate-700">
                Amount (₹) <span aria-hidden="true">*</span>
                <input
                  ref={amountInputRef}
                  type="text"
                  inputMode="decimal"
                  required
                  placeholder="e.g. 14,250.50"
                  value={amountInr}
                  onWheel={(e) => e.currentTarget.blur()}
                  onChange={(e) => {
                    setAmountInr(e.target.value);
                    setDuplicateWarning(null);
                  }}
                  className={`${INPUT_CLS} tabular-nums`}
                />
                {parsedPaise > 0 && (
                  <span className="mt-1 block text-[11px] font-medium text-slate-600 tabular-nums">
                    {formatInrFromPaise(parsedPaise)}
                  </span>
                )}
              </label>
            </div>

            {isDateOutsideFy && (
              <div
                id="fy-date-warn"
                role="alert"
                className="flex items-start gap-2 text-xs text-amber-950 bg-amber-50 border border-amber-300 rounded-lg px-3 py-2"
              >
                <AlertTriangle className="w-4 h-4 text-amber-700 shrink-0 mt-0.5" aria-hidden="true" />
                <span>
                  This date is outside <strong>{financialYear || "the active FY"}</strong> (
                  {formatDisplayDate(fyStartDate)} – {formatDisplayDate(fyEndDate)}). Entries outside
                  the active financial year cannot be saved.
                </span>
              </div>
            )}

            <div className="space-y-2 rounded-lg border border-slate-200 bg-slate-50 p-3">
              <label className="flex items-center gap-2 text-xs font-semibold text-slate-800">
                <input type="checkbox" checked={isAdvance} onChange={(e) => setIsAdvance(e.target.checked)} />
                Advance payment
              </label>
              {isAdvance && (
                <label className="block text-xs font-semibold text-slate-700">
                  Agreed total (₹)
                  <input
                    type="text"
                    inputMode="decimal"
                    required
                    value={agreedTotalInr}
                    onChange={(e) => setAgreedTotalInr(e.target.value)}
                    className={`${INPUT_CLS} tabular-nums`}
                  />
                  <span className="mt-1 block font-normal text-slate-600">
                    The expense amount remains the payment made, not the agreed total.
                  </span>
                </label>
              )}
            </div>

            <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
              <label className="block text-xs font-semibold text-slate-700">
                Vendor / Payee
                <input
                  type="text"
                  list="rwa-vendor-suggestions"
                  placeholder="e.g. BESCOM / Surya Power"
                  value={vendorName}
                  onChange={(e) => {
                    setVendorName(e.target.value);
                    setDuplicateWarning(null);
                  }}
                  className={INPUT_CLS}
                />
                <datalist id="rwa-vendor-suggestions">
                  {vendorSuggestions.map((v) => (
                    <option key={v} value={v} />
                  ))}
                </datalist>
                <span className="mt-1 block text-[11px] font-normal text-slate-600">
                  Choose a previous payee or type a new name. New names are saved with this expense.
                </span>
              </label>
              <label className="block text-xs font-semibold text-slate-700">
                Payment Method
                <select
                  value={paymentMethod}
                  onChange={(e) => setPaymentMethod(e.target.value)}
                  className={INPUT_CLS}
                >
                  {PAYMENT_METHODS.map((pm) => (
                    <option key={pm} value={pm}>
                      {pm}
                    </option>
                  ))}
                </select>
              </label>
            </div>

            {isCreditCardSelected && (
              <p className="text-[11px] text-blue-800 bg-blue-50 border border-blue-200 rounded-lg px-3 py-2">
                Log individual credit card purchases here—do not log the monthly card bill payment
                (to avoid double-counting).
              </p>
            )}

            <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
              <label className="block text-xs font-semibold text-slate-700">
                Category <span aria-hidden="true">*</span>
                <select
                  required
                  value={category}
                  onChange={(e) => handleCategoryChange(e.target.value)}
                  className={INPUT_CLS}
                >
                  {Object.keys(categories).map((cat) => (
                    <option key={cat} value={cat}>
                      {cat}
                    </option>
                  ))}
                </select>
              </label>
              <label className="block text-xs font-semibold text-slate-700">
                Subcategory
                <select
                  value={subcategory}
                  onChange={(e) => setSubcategory(e.target.value)}
                  className={INPUT_CLS}
                >
                  {subcategories.map((sub) => (
                    <option key={sub} value={sub}>
                      {sub}
                    </option>
                  ))}
                </select>
              </label>
            </div>
          </div>

          <div className="border-t border-slate-200 pt-3 space-y-3">
            <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
              <label className="block text-xs font-semibold text-slate-700">
                Approved By
                <input
                  type="text"
                  list="rwa-approver-suggestions"
                  placeholder="e.g. Treasurer / MC"
                  value={approvedBy}
                  onChange={(e) => setApprovedBy(e.target.value)}
                  aria-describedby={needsApprovalWarning ? "approval-threshold-warn" : undefined}
                  className={`${INPUT_CLS} ${
                    needsApprovalWarning ? "border-amber-500 bg-amber-50/40" : ""
                  }`}
                />
                <datalist id="rwa-approver-suggestions">
                  {approverSuggestions.map((a) => (
                    <option key={a} value={a} />
                  ))}
                </datalist>
              </label>
              <label className="block text-xs font-semibold text-slate-700">
                Invoice / Receipt No.
                <input
                  type="text"
                  placeholder="e.g. INV-2026-041"
                  value={receiptNo}
                  onChange={(e) => setReceiptNo(e.target.value)}
                  className={INPUT_CLS}
                />
              </label>
            </div>

            {needsApprovalWarning && (
              <div
                id="approval-threshold-warn"
                role="alert"
                className="flex items-start gap-2 text-xs text-amber-950 bg-amber-50 border border-amber-300 rounded-lg px-3 py-2"
              >
                <AlertTriangle className="w-4 h-4 text-amber-700 shrink-0 mt-0.5" aria-hidden="true" />
                <span>
                  Expenses ≥ <strong>{formatInrFromPaise(approvalThresholdPaise)}</strong> require{" "}
                  <strong>MC / Treasurer approval</strong> to pass Statutory Audit controls.
                </span>
              </div>
            )}

            <label className="block text-xs font-semibold text-slate-700">
              Description / Remarks
              <input
                type="text"
                placeholder="Short note for auditor (e.g. DG diesel 400L)"
                value={description}
                onChange={(e) => setDescription(e.target.value)}
                className={INPUT_CLS}
              />
            </label>

            <div
              onDragOver={(e) => {
                e.preventDefault();
                setDragActive(true);
              }}
              onDragLeave={() => setDragActive(false)}
              onDrop={handleDrop}
              className={`rounded-lg border border-dashed p-3 transition-colors ${
                dragActive ? "border-blue-600 bg-blue-50" : "border-slate-300 bg-slate-50"
              }`}
            >
              <div className="flex items-center justify-between gap-2">
                <div className="flex items-center gap-1">
                  <Upload className="w-3.5 h-3.5 text-slate-600" aria-hidden="true" />
                  <label
                    htmlFor="expense-receipt-file"
                    className="text-xs font-semibold text-slate-700"
                  >
                    {editingId === null
                      ? "Attach Receipt Photo or PDF (Optional)"
                      : "Attach or Replace Receipt Photo or PDF"}
                  </label>
                  <HelpTip
                    align="left"
                    label="How receipt attachment works"
                    text="Drag and drop or choose a JPG, PNG, WebP, or PDF bill. Preview it with zoom, rotation, magnifier, and full-window controls. The receipt is saved in the expense month’s Bills folder, stamped with a Voucher Code, and linked for Monthly Audit."
                  />
                </div>
                {receiptFile && (
                  <button
                    type="button"
                    onClick={() => handleFileSelect(null)}
                    className="inline-flex items-center gap-1 text-xs font-medium text-rose-700 hover:underline focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-blue-600 rounded"
                  >
                    <X className="w-3 h-3" aria-hidden="true" /> Remove
                  </button>
                )}
              </div>
              {editingId !== null && (
                <div className="mt-2 flex flex-wrap items-center gap-2 text-xs text-slate-700">
                  {editingVoucher ? (
                    <>
                      <span>
                        Current receipt: <strong>{editingVoucher.voucherCode}</strong> ·{" "}
                        {editingVoucher.fileName}
                      </span>
                      <button
                        type="button"
                        onClick={() => openVoucherPreview(editingVoucher)}
                        className="font-semibold text-blue-700 hover:underline focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-blue-600 rounded"
                      >
                        Preview
                      </button>
                    </>
                  ) : (
                    <span>No receipt is attached yet.</span>
                  )}
                </div>
              )}
              <input
                id="expense-receipt-file"
                ref={fileInputRef}
                type="file"
                accept=".jpg,.jpeg,.png,.webp,.pdf"
                onChange={(e) => handleFileSelect(e.target.files?.[0] || null)}
                className="mt-1.5 block w-full text-xs text-slate-600 file:mr-3 file:py-1.5 file:px-3 file:rounded-md file:border-0 file:text-xs file:font-semibold file:bg-slate-900 file:text-white hover:file:bg-slate-800 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-blue-600 rounded"
              />
              {receiptFile && (
                <div className="mt-2 flex items-center gap-3">
                  {receiptPreviewUrl ? (
                    <img
                      src={receiptPreviewUrl}
                      alt={`Preview of ${receiptFile.name}`}
                      className="w-12 h-12 object-cover rounded border border-slate-300 bg-white shrink-0"
                    />
                  ) : (
                    <div className="w-12 h-12 rounded border border-slate-300 bg-white flex items-center justify-center shrink-0">
                      <FileText className="w-5 h-5 text-slate-600" aria-hidden="true" />
                    </div>
                  )}
                  <p className="text-xs text-emerald-800 font-medium break-all">
                    Selected: {receiptFile.name} ({Math.max(1, Math.round(receiptFile.size / 1024))} KB)
                    {editingVoucher ? " · Replaces the linked receipt when saved" : ""}
                  </p>
                </div>
              )}
            </div>
          </div>

          {duplicateWarning && (
            <div
              role="alert"
              className="rounded-lg border border-amber-300 bg-amber-50 p-3 text-xs text-amber-950 space-y-2"
            >
              <p>{duplicateWarning}</p>
              <div className="flex items-center gap-2">
                <ProcessingButton
                  type="button"
                  onClick={() => submitExpense(true)}
                  pendingLabel="Saving expense..."
                  disabled={saving}
                  className="px-3 py-1 rounded bg-amber-800 text-white font-semibold hover:bg-amber-900 disabled:opacity-50"
                >
                  Save Anyway
                </ProcessingButton>
                <button
                  type="button"
                  onClick={() => setDuplicateWarning(null)}
                  className="px-3 py-1 rounded border border-amber-400 bg-white text-amber-950 font-medium hover:bg-amber-100"
                >
                  Cancel
                </button>
              </div>
            </div>
          )}

          <div className="flex items-center gap-2">
            <ProcessingButton
              type="submit"
              busy={saving}
              pendingLabel={editingId !== null ? "Updating expense..." : "Saving expense..."}
              disabled={saving || loading}
              className="flex-1 py-2.5 rounded-lg bg-emerald-700 hover:bg-emerald-800 text-white text-sm font-semibold disabled:opacity-50 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-blue-600 focus-visible:ring-offset-2"
            >
              {saving
                ? "Saving..."
                : editingId !== null
                ? "Update Expense"
                : "Save Expense"}
            </ProcessingButton>
            <button
              type="button"
              onClick={() => resetForm(true)}
              className="px-3.5 py-2.5 rounded-lg border border-slate-300 bg-white hover:bg-slate-50 text-slate-700 text-sm font-medium focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-blue-600"
            >
              Clear
            </button>
          </div>
        </form>

        <section className="lg:col-span-7 bg-white rounded-xl border border-slate-200 p-5 shadow-sm space-y-4">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div>
              <h2 className="text-base font-bold text-slate-900">
                Recorded Expenses ({summaryStats.count})
              </h2>
              <p className="text-xs text-slate-600 tabular-nums mt-0.5">
                Total: <strong className="text-slate-900">{formatInrFromPaise(summaryStats.totalPaise)}</strong>{" "}
                · Vouched: <strong>{summaryStats.vouchedCount}/{summaryStats.count}</strong>
              </p>
            </div>
            <div className="flex items-center gap-2">
              <div className="flex items-center gap-1 bg-slate-100 p-1 rounded-lg text-xs">
                <button
                  type="button"
                  aria-pressed={filterSource === "ALL"}
                  onClick={() => setFilterSource("ALL")}
                  className={`px-2.5 py-1 rounded-md font-medium tabular-nums focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-blue-600 ${
                    filterSource === "ALL" ? "bg-white text-slate-900 shadow-sm" : "text-slate-600"
                  }`}
                >
                  All ({sourceCounts.all})
                </button>
                <button
                  type="button"
                  aria-pressed={filterSource === "IMPORTED_XLSX"}
                  onClick={() => setFilterSource("IMPORTED_XLSX")}
                  className={`px-2.5 py-1 rounded-md font-medium tabular-nums focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-blue-600 ${
                    filterSource === "IMPORTED_XLSX"
                      ? "bg-white text-slate-900 shadow-sm"
                      : "text-slate-600"
                  }`}
                >
                  Excel ({sourceCounts.excel})
                </button>
                <button
                  type="button"
                  aria-pressed={filterSource === "APP_LOGGED"}
                  onClick={() => setFilterSource("APP_LOGGED")}
                  className={`px-2.5 py-1 rounded-md font-medium tabular-nums focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-blue-600 ${
                    filterSource === "APP_LOGGED"
                      ? "bg-white text-slate-900 shadow-sm"
                      : "text-slate-600"
                  }`}
                >
                  App ({sourceCounts.app})
                </button>
              </div>
              <HelpTip
                align="right"
                label="Filter all, Excel, or app expenses"
                text="'All' shows the full financial-year register (imported Excel history plus new app entries). 'Excel' shows read-only imported rows; 'App' shows entries logged here that you can edit or delete."
              />
            </div>
          </div>

          {/* Search, Month & Sort filter bar */}
          <div className="flex flex-wrap items-center gap-2">
            <input
              type="search"
              aria-label="Search recorded expenses"
              value={searchQuery}
              onChange={(e) => setSearchQuery(e.target.value)}
              placeholder="Search vendor, note, invoice #, or ₹ amount..."
              className="flex-1 min-w-[180px] rounded-lg border border-slate-300 px-3 py-1.5 text-xs text-slate-900 placeholder:text-slate-600 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-blue-600"
            />
            <select
              aria-label="Filter expenses by month"
              value={filterMonth}
              onChange={(e) => setFilterMonth(e.target.value)}
              className="rounded-lg border border-slate-300 bg-white px-2.5 py-1.5 text-xs text-slate-800 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-blue-600"
            >
              <option value="ALL">All Months</option>
              {availableMonths.map((mk) => (
                <option key={mk} value={mk}>
                  {formatMonthLabel(mk)}
                </option>
              ))}
            </select>
            <select
              aria-label="Sort expenses"
              value={sortOrder}
              onChange={(e) => setSortOrder(e.target.value as "newest" | "oldest")}
              className="rounded-lg border border-slate-300 bg-white px-2.5 py-1.5 text-xs text-slate-800 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-blue-600"
            >
              <option value="newest">Newest first</option>
              <option value="oldest">Oldest first</option>
            </select>
          </div>

          {loading ? (
            <div className="rounded-lg border border-slate-200 bg-slate-50 p-6 text-center text-sm text-slate-600">
              Loading recorded expenses...
            </div>
          ) : filteredExpenses.length === 0 ? (
            <div className="rounded-lg border border-slate-200 bg-slate-50 p-6 text-center text-sm text-slate-600">
              {expenses.length > 0
                ? "No expenses match your current search or month filter."
                : filterSource === "APP_LOGGED"
                ? "No expenses logged in the app yet. Use the form on the left to record your first daily expense."
                : "No expenses in this society's register yet. Import a spreadsheet in 1. Workspace or log your first bill on the left."}
            </div>
          ) : (
            <div className="space-y-3">
              <div className="overflow-x-auto">
                <table
                  aria-label="Recorded society expenses"
                  className="w-full text-left border-collapse text-xs"
                >
                  <thead>
                    <tr className="border-b border-slate-200 text-slate-600">
                      <th scope="col" className="py-2 pr-3 font-semibold">Date</th>
                      <th scope="col" className="py-2 pr-3 font-semibold">Vendor &amp; Details</th>
                      <th scope="col" className="py-2 pr-3 font-semibold">Mode</th>
                      <th scope="col" className="py-2 pr-3 font-semibold text-right">Amount</th>
                      <th scope="col" className="py-2 pr-3 font-semibold">Receipt</th>
                      <th scope="col" className="py-2 font-semibold text-right">Action</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-slate-100">
                    {visibleExpenses.map((row) => {
                      const vendorLabel = row.vendor_name || row.description || "Expense";
                      const rowNeedsApproval =
                        Number(row.amount_paise || 0) >= approvalThresholdPaise &&
                        !String(row.approved_by || "").trim();
                      const isConfirming = confirmDeleteId === row.id;

                      return (
                        <tr
                          key={row.id}
                          className={
                            editingId === row.id
                              ? "bg-blue-50/70"
                              : isConfirming
                              ? "bg-rose-50/70"
                              : "hover:bg-slate-50"
                          }
                        >
                          <td className="py-2.5 pr-3 whitespace-nowrap tabular-nums text-slate-700">
                            {formatDisplayDate(row.txn_date)}
                          </td>
                          <td className="py-2.5 pr-3 max-w-[220px]">
                            <div className="flex items-center gap-1.5 min-w-0">
                              <span
                                className="font-semibold text-slate-900 truncate"
                                title={vendorLabel}
                              >
                                {vendorLabel}
                              </span>
                              <span
                                className={`shrink-0 rounded px-1.5 py-0.5 text-[10px] font-semibold ${
                                  row.source === "APP_LOGGED"
                                    ? "bg-emerald-100 text-emerald-900"
                                    : "bg-slate-100 text-slate-700"
                                }`}
                              >
                                {row.source === "APP_LOGGED" ? "App" : "Excel"}
                              </span>
                            </div>
                            {row.vendor_name && row.description && (
                              <div
                                className="text-[11px] text-slate-600 truncate"
                                title={row.description}
                              >
                                {row.description}
                              </div>
                            )}
                            {row.agreed_total_paise != null && (
                              <div className="text-[11px] text-blue-800">
                                Advance · {formatInrFromPaise(Number(row.agreed_total_paise))} agreed
                              </div>
                            )}
                            <div className="text-[11px] text-slate-600 flex flex-wrap items-center gap-1.5 mt-0.5">
                              <span>
                                {row.category}
                                {row.subcategory ? ` · ${row.subcategory}` : ""}
                              </span>
                              {row.receipt_no && (
                                <span className="font-mono text-slate-700">#{row.receipt_no}</span>
                              )}
                              {row.approved_by ? (
                                <span className="px-1.5 py-0.5 rounded bg-slate-100 text-slate-700">
                                  ✓ {row.approved_by}
                                </span>
                              ) : rowNeedsApproval ? (
                                <span className="px-1.5 py-0.5 rounded bg-amber-100 text-amber-900 font-semibold">
                                  Approval needed
                                </span>
                              ) : null}
                            </div>
                          </td>
                          <td className="py-2.5 pr-3 whitespace-nowrap text-slate-700">
                            {row.payment_method || "—"}
                          </td>
                          <td className="py-2.5 pr-3 whitespace-nowrap text-right font-mono font-semibold text-slate-900 tabular-nums">
                            {formatInrFromPaise(row.amount_paise)}
                          </td>
                          <td className="py-2.5 pr-3 whitespace-nowrap">
                            {row.voucher_code && row.voucher_id ? (
                              <button
                                type="button"
                                onClick={() =>
                                  openVoucherPreview({
                                    voucherId: row.voucher_id,
                                    voucherCode: row.voucher_code,
                                    fileName: row.voucher_file_name || row.voucher_code,
                                    filePath: row.voucher_file_path,
                                  })
                                }
                                title={`Preview ${row.voucher_file_name || row.voucher_code}`}
                                className="inline-flex items-center gap-1 px-2 py-0.5 rounded bg-emerald-100 hover:bg-emerald-200 text-emerald-900 font-semibold focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-blue-600"
                              >
                                <Eye className="w-3 h-3" aria-hidden="true" />
                                {row.voucher_code}
                              </button>
                            ) : (
                              <span className="text-slate-600">No bill</span>
                            )}
                          </td>
                          <td className="py-2.5 text-right whitespace-nowrap">
                            {row.source === "APP_LOGGED" ? (
                              isConfirming ? (
                                <div className="inline-flex items-center gap-1.5">
                                  <ProcessingButton
                                    type="button"
                                    disabled={deletingId === row.id}
                                    onClick={() => handleConfirmDelete(row.id)}
                                    pendingLabel="Deleting expense..."
                                    className="px-2 py-0.5 rounded bg-rose-700 text-white font-semibold hover:bg-rose-800 disabled:opacity-50"
                                  >
                                    {deletingId === row.id ? "..." : "Confirm"}
                                  </ProcessingButton>
                                  <button
                                    type="button"
                                    onClick={() => setConfirmDeleteId(null)}
                                    className="px-2 py-0.5 rounded border border-slate-300 bg-white text-slate-700 hover:bg-slate-50"
                                  >
                                    Cancel
                                  </button>
                                </div>
                              ) : (
                                <div className="inline-flex items-center gap-2">
                                  <button
                                    type="button"
                                    aria-label={`Edit ${vendorLabel}`}
                                    onClick={() => startEdit(row)}
                                    className="inline-flex items-center gap-1 text-blue-700 hover:underline font-medium focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-blue-600 rounded"
                                  >
                                    <Pencil className="w-3 h-3" aria-hidden="true" /> Edit
                                  </button>
                                  <button
                                    type="button"
                                    aria-label={`Delete ${vendorLabel}`}
                                    onClick={() => setConfirmDeleteId(row.id)}
                                    className="inline-flex items-center gap-1 text-rose-700 hover:underline font-medium focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-blue-600 rounded"
                                  >
                                    <Trash2 className="w-3 h-3" aria-hidden="true" /> Delete
                                  </button>
                                </div>
                              )
                            ) : (
                              <span className="inline-flex items-center justify-end gap-1 text-[11px] text-slate-600">
                                <span>Locked (Excel)</span>
                                <HelpTip
                                  align="right"
                                  label="Why Excel rows are locked"
                                  text="Imported Excel rows stay read-only here so your original spreadsheet in register/ is never overwritten. To fix one, edit your Excel file in register/ and click Refresh & Reconcile, or override the match in Monthly Audit."
                                />
                              </span>
                            )}
                          </td>
                        </tr>
                      );
                    })}
                  </tbody>
                </table>
              </div>

              {filteredExpenses.length > 100 && !showAllRows && (
                <div className="flex items-center justify-between text-xs text-slate-600 pt-2 border-t border-slate-100">
                  <span>
                    Showing 100 of <strong>{filteredExpenses.length}</strong> expenses
                  </span>
                  <button
                    type="button"
                    onClick={() => setShowAllRows(true)}
                    className="font-semibold text-blue-700 hover:underline focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-blue-600 rounded"
                  >
                    Show all {filteredExpenses.length} entries
                  </button>
                </div>
              )}
            </div>
          )}
        </section>
      </div>

      {/* Shared receipt inspector with an optional full-window mode */}
      {previewVoucher && (
        <div
          role="dialog"
          aria-modal="true"
          aria-label={`Receipt preview ${previewVoucher.voucherCode}`}
          className="fixed inset-0 z-50 bg-slate-900/60 flex items-center justify-center p-4"
          onClick={() => setPreviewVoucher(null)}
        >
          <div
            className="bg-white rounded-xl shadow-xl border border-slate-200 max-w-4xl w-full max-h-[90vh] flex flex-col overflow-hidden"
            onClick={(event) => event.stopPropagation()}
          >
            <div className="px-4 py-3 border-b border-slate-200 flex items-center justify-between gap-3">
              <div className="min-w-0">
                <div className="text-sm font-bold text-slate-900">{previewVoucher.voucherCode}</div>
                <div className="text-xs text-slate-600 truncate">{previewVoucher.fileName}</div>
              </div>
              <button
                type="button"
                onClick={() => setPreviewVoucher(null)}
                className="px-3 py-1 rounded-lg border border-slate-300 bg-white text-xs font-semibold text-slate-800 hover:bg-slate-50 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-blue-600"
              >
                Close
              </button>
            </div>
            <div className="min-h-0 flex-1">
              <ReceiptInspector
                fileUrl={api.voucherFileUrl(societyId, previewVoucher.voucherId)}
                fileType={previewVoucher.fileName.split(".").pop()?.toLowerCase() || "image"}
                filePath={previewVoucher.filePath}
                mode={inspectorMode}
                onModeChange={setInspectorMode}
              />
            </div>
          </div>
        </div>
      )}
    </main>
  );
}
