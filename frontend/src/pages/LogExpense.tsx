import React, { useEffect, useRef, useState } from "react";
import { AuditApiClient, formatDisplayDate, formatInrFromPaise } from "../api/client";
import { HelpTip } from "../components/HelpTip";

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

function todayIso(): string {
  const d = new Date();
  const y = d.getFullYear();
  const m = String(d.getMonth() + 1).padStart(2, "0");
  const day = String(d.getDate()).padStart(2, "0");
  return `${y}-${m}-${day}`;
}

export function LogExpense({ api, societyId }: Props) {
  const [categories, setCategories] = useState<Record<string, string[]>>({});
  const [expenses, setExpenses] = useState<Array<Record<string, any>>>([]);
  const [filterSource, setFilterSource] = useState<"APP_LOGGED" | "ALL">("APP_LOGGED");

  const [txnDate, setTxnDate] = useState(todayIso());
  const [category, setCategory] = useState("Utilities");
  const [subcategory, setSubcategory] = useState("");
  const [amountInr, setAmountInr] = useState("");
  const [paymentMethod, setPaymentMethod] = useState("UPI");
  const [vendorName, setVendorName] = useState("");
  const [receiptNo, setReceiptNo] = useState("");
  const [approvedBy, setApprovedBy] = useState("");
  const [description, setDescription] = useState("");
  const [receiptFile, setReceiptFile] = useState<File | null>(null);
  const fileInputRef = useRef<HTMLInputElement | null>(null);

  const [saving, setSaving] = useState(false);
  const [exporting, setExporting] = useState(false);
  const [exportResult, setExportResult] = useState<{
    excel_path: string;
    filename: string;
    output_dir: string;
  } | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  const loadExpenses = async (sourceMode = filterSource) => {
    try {
      const res = await api.listExpenses(
        societyId,
        sourceMode === "APP_LOGGED" ? { source: "APP_LOGGED" } : undefined
      );
      setExpenses(res.expenses);
      setCategories(res.categories);
      const catNames = Object.keys(res.categories);
      if (catNames.length > 0 && !res.categories[category]) {
        const first = catNames[0];
        setCategory(first);
        setSubcategory(res.categories[first]?.[0] || "");
      } else if (res.categories[category] && !subcategory) {
        setSubcategory(res.categories[category][0] || "");
      }
    } catch (e: any) {
      setError(e.message || "Could not load expenses.");
    }
  };

  useEffect(() => {
    setExportResult(null);
    setNotice(null);
    setError(null);
  }, [societyId]);

  useEffect(() => {
    loadExpenses(filterSource);
  }, [societyId, filterSource]);

  const subcategories = categories[category] || [];

  const handleCategoryChange = (nextCat: string) => {
    setCategory(nextCat);
    const subs = categories[nextCat] || [];
    setSubcategory(subs[0] || "");
  };

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);
    setNotice(null);
    setExportResult(null);
    const parsedAmt = Number(amountInr);
    if (!amountInr.trim() || !Number.isFinite(parsedAmt) || parsedAmt <= 0) {
      setError("Please enter a valid positive amount in ₹.");
      return;
    }
    setSaving(true);
    try {
      const fd = new FormData();
      fd.append("txn_date", txnDate);
      fd.append("category", category);
      fd.append("subcategory", subcategory);
      fd.append("description", description.trim());
      fd.append("amount_inr", amountInr.trim());
      fd.append("payment_method", paymentMethod);
      fd.append("vendor_name", vendorName.trim());
      fd.append("receipt_no", receiptNo.trim());
      fd.append("approved_by", approvedBy.trim());
      if (receiptFile) {
        fd.append("receipt", receiptFile);
      }
      const res = await api.logExpense(societyId, fd);
      const voucherNote = res.voucher
        ? ` Receipt saved & linked as ${res.voucher.voucher_code}.`
        : "";
      setNotice(`Expense saved (${formatInrFromPaise(res.expense.amount_paise)}).${voucherNote}`);
      setAmountInr("");
      setVendorName("");
      setReceiptNo("");
      setDescription("");
      setReceiptFile(null);
      if (fileInputRef.current) fileInputRef.current.value = "";
      await loadExpenses(filterSource);
    } catch (err: any) {
      setError(err.message || "Failed to save expense.");
    } finally {
      setSaving(false);
    }
  };

  const handleDelete = async (expenseId: number) => {
    setError(null);
    setNotice(null);
    setExportResult(null);
    try {
      await api.deleteExpense(societyId, expenseId);
      setNotice("Expense deleted.");
      await loadExpenses(filterSource);
    } catch (err: any) {
      setError(err.message || "Failed to delete expense.");
    }
  };

  const handleExportXlsx = async () => {
    setExporting(true);
    setError(null);
    setNotice(null);
    try {
      const res = await api.exportExpensesXlsx(societyId);
      setExportResult(res);
      setNotice(`Updated Excel Register exported: ${res.filename}`);
    } catch (err: any) {
      setError(err.message || "Failed to export Excel register.");
    } finally {
      setExporting(false);
    }
  };

  return (
    <main className="max-w-6xl mx-auto py-8 px-6 space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div>
          <h1 className="text-xl font-bold text-slate-900">Daily Expense Logger</h1>
          <p className="text-sm text-slate-600 mt-1">
            Record society expenses as they happen. Attached receipts are automatically filed into{" "}
            <code className="text-xs bg-slate-100 px-1.5 py-0.5 rounded">All Bills/&lt;Month&gt;/</code>{" "}
            and pre-vouched for statutory audit.
          </p>
        </div>
        <div className="flex items-center gap-2">
          <button
            type="button"
            onClick={handleExportXlsx}
            disabled={exporting}
            className="px-4 py-2 rounded-lg bg-emerald-700 hover:bg-emerald-800 text-white text-sm font-semibold disabled:opacity-50"
          >
            {exporting ? "Exporting..." : "Export Updated Excel Register (.xlsx)"}
          </button>
          <HelpTip
            align="right"
            side="bottom"
            label="About Excel Register Export"
            text="Creates a fresh Excel file in audit_output/consolidated/ combining imported rows and app-logged expenses in exact Expense Entry 2026 format. Your original sheet is never overwritten."
          />
        </div>
      </div>

      {notice && (
        <div
          role="status"
          aria-live="polite"
          className="rounded-lg border border-emerald-300 bg-emerald-50 px-4 py-3 text-sm text-emerald-900 flex flex-wrap items-center justify-between gap-3"
        >
          <span>{notice}</span>
          {exportResult && (
            <div className="flex items-center gap-2">
              <a
                href={api.exportDownloadUrl(societyId, exportResult.filename)}
                download={exportResult.filename}
                className="px-3 py-1 rounded bg-emerald-700 text-white text-xs font-semibold hover:bg-emerald-800"
              >
                Download .xlsx
              </a>
              {window.desktopBridge?.openPath && (
                <button
                  type="button"
                  onClick={() => window.desktopBridge?.openPath?.(exportResult.output_dir)}
                  className="px-3 py-1 rounded border border-emerald-400 bg-white text-emerald-900 text-xs font-semibold"
                >
                  Open Folder
                </button>
              )}
            </div>
          )}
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
          className="lg:col-span-5 bg-white rounded-xl border border-slate-200 p-5 space-y-4 shadow-sm"
        >
          <h2 className="text-base font-bold text-slate-900">Record New Expense</h2>

          <div className="grid grid-cols-2 gap-3">
            <label className="block text-xs font-semibold text-slate-700">
              Expense Date *
              <input
                type="date"
                required
                value={txnDate}
                onChange={(e) => setTxnDate(e.target.value)}
                className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2 text-sm text-slate-900"
              />
            </label>
            <label className="block text-xs font-semibold text-slate-700">
              Amount (₹) *
              <input
                type="number"
                step="0.01"
                min="0.01"
                required
                placeholder="e.g. 14250.50"
                value={amountInr}
                onChange={(e) => setAmountInr(e.target.value)}
                className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2 text-sm text-slate-900"
              />
            </label>
          </div>

          <div className="grid grid-cols-2 gap-3">
            <label className="block text-xs font-semibold text-slate-700">
              Category *
              <select
                value={category}
                onChange={(e) => handleCategoryChange(e.target.value)}
                className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2 text-sm text-slate-900 bg-white"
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
                className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2 text-sm text-slate-900 bg-white"
              >
                {subcategories.map((sub) => (
                  <option key={sub} value={sub}>
                    {sub}
                  </option>
                ))}
              </select>
            </label>
          </div>

          <div className="grid grid-cols-2 gap-3">
            <label className="block text-xs font-semibold text-slate-700">
              Payment Method
              <select
                value={paymentMethod}
                onChange={(e) => setPaymentMethod(e.target.value)}
                className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2 text-sm text-slate-900 bg-white"
              >
                {PAYMENT_METHODS.map((pm) => (
                  <option key={pm} value={pm}>
                    {pm}
                  </option>
                ))}
              </select>
            </label>
            <label className="block text-xs font-semibold text-slate-700">
              Vendor / Payee
              <input
                type="text"
                placeholder="e.g. BESCOM / Surya Power"
                value={vendorName}
                onChange={(e) => setVendorName(e.target.value)}
                className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2 text-sm text-slate-900"
              />
            </label>
          </div>

          <div className="grid grid-cols-2 gap-3">
            <label className="block text-xs font-semibold text-slate-700">
              Invoice / Receipt No.
              <input
                type="text"
                placeholder="e.g. INV-2026-041"
                value={receiptNo}
                onChange={(e) => setReceiptNo(e.target.value)}
                className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2 text-sm text-slate-900"
              />
            </label>
            <label className="block text-xs font-semibold text-slate-700">
              Approved By
              <input
                type="text"
                placeholder="e.g. Treasurer / MC"
                value={approvedBy}
                onChange={(e) => setApprovedBy(e.target.value)}
                className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2 text-sm text-slate-900"
              />
            </label>
          </div>

          <label className="block text-xs font-semibold text-slate-700">
            Description / Remarks
            <input
              type="text"
              placeholder="Short note for auditor (e.g. DG diesel 400L)"
              value={description}
              onChange={(e) => setDescription(e.target.value)}
              className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2 text-sm text-slate-900"
            />
          </label>

          <div className="rounded-lg border border-dashed border-slate-300 bg-slate-50 p-3">
            <div className="flex items-center gap-1">
              <label htmlFor="expense-receipt-file" className="text-xs font-semibold text-slate-700">
                Attach Receipt Photo or PDF (Optional)
              </label>
              <HelpTip
                align="left"
                label="How receipt attachment works"
                text="Saves a safe copy into All Bills/<Month>/ without overwriting duplicate filenames, assigns a Voucher Code (VCH-YYYY-MM-NNN), and pre-links it for Monthly Audit."
              />
            </div>
            <input
              id="expense-receipt-file"
              ref={fileInputRef}
              type="file"
              accept=".jpg,.jpeg,.png,.webp,.pdf"
              onChange={(e) => setReceiptFile(e.target.files?.[0] || null)}
              className="mt-1.5 block w-full text-xs text-slate-600 file:mr-3 file:py-1.5 file:px-3 file:rounded-md file:border-0 file:text-xs file:font-semibold file:bg-slate-900 file:text-white hover:file:bg-slate-800"
            />
            {receiptFile && (
              <p className="text-xs text-emerald-700 mt-1.5 font-medium">
                Selected: {receiptFile.name} ({Math.max(1, Math.round(receiptFile.size / 1024))} KB)
              </p>
            )}
          </div>

          <button
            type="submit"
            disabled={saving}
            className="w-full py-2.5 rounded-lg bg-slate-900 hover:bg-slate-800 text-white text-sm font-semibold disabled:opacity-50"
          >
            {saving ? "Saving..." : "Save Expense"}
          </button>
        </form>

        <section className="lg:col-span-7 bg-white rounded-xl border border-slate-200 p-5 shadow-sm space-y-4">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <h2 className="text-base font-bold text-slate-900">
              Recorded Expenses ({expenses.length})
            </h2>
            <div className="flex items-center gap-2">
              <div className="flex items-center gap-1 bg-slate-100 p-1 rounded-lg text-xs">
                <button
                  type="button"
                  aria-pressed={filterSource === "APP_LOGGED"}
                  onClick={() => setFilterSource("APP_LOGGED")}
                  className={`px-2.5 py-1 rounded-md font-medium ${
                    filterSource === "APP_LOGGED"
                      ? "bg-white text-slate-900 shadow-sm"
                      : "text-slate-600"
                  }`}
                >
                  Logged in App
                </button>
                <button
                  type="button"
                  aria-pressed={filterSource === "ALL"}
                  onClick={() => setFilterSource("ALL")}
                  className={`px-2.5 py-1 rounded-md font-medium ${
                    filterSource === "ALL" ? "bg-white text-slate-900 shadow-sm" : "text-slate-600"
                  }`}
                >
                  All Register Entries
                </button>
              </div>
              <HelpTip
                align="right"
                label="Filter logged vs imported expenses"
                text="'Logged in App' shows entries created here (which you can delete). 'All Register Entries' also shows rows imported from your Excel/CSV tracker."
              />
            </div>
          </div>

          {expenses.length === 0 ? (
            <div className="rounded-lg border border-slate-200 bg-slate-50 p-6 text-center text-sm text-slate-600">
              No expenses logged in the app yet. Use the form on the left to record your first daily
              expense.
            </div>
          ) : (
            <div className="overflow-x-auto">
              <table className="w-full text-left border-collapse text-xs">
                <thead>
                  <tr className="border-b border-slate-200 text-slate-500">
                    <th className="py-2 pr-3 font-semibold">Date</th>
                    <th className="py-2 pr-3 font-semibold">Vendor &amp; Category</th>
                    <th className="py-2 pr-3 font-semibold">Mode</th>
                    <th className="py-2 pr-3 font-semibold text-right">Amount</th>
                    <th className="py-2 pr-3 font-semibold">Receipt</th>
                    <th className="py-2 font-semibold text-right">Action</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-100">
                  {expenses.slice(0, 100).map((row) => (
                    <tr key={row.id} className="hover:bg-slate-50">
                      <td className="py-2.5 pr-3 whitespace-nowrap text-slate-700">
                        {formatDisplayDate(row.txn_date)}
                      </td>
                      <td className="py-2.5 pr-3">
                        <div className="font-semibold text-slate-900">
                          {row.vendor_name || row.description || "—"}
                        </div>
                        <div className="text-[11px] text-slate-500">
                          {row.category}
                          {row.subcategory ? ` · ${row.subcategory}` : ""}
                        </div>
                      </td>
                      <td className="py-2.5 pr-3 whitespace-nowrap text-slate-700">
                        {row.payment_method || "—"}
                      </td>
                      <td className="py-2.5 pr-3 whitespace-nowrap text-right font-mono font-semibold text-slate-900">
                        {formatInrFromPaise(row.amount_paise)}
                      </td>
                      <td className="py-2.5 pr-3 whitespace-nowrap">
                        {row.voucher_code ? (
                          <span className="inline-block px-2 py-0.5 rounded bg-emerald-100 text-emerald-800 font-semibold">
                            {row.voucher_code}
                          </span>
                        ) : (
                          <span className="text-slate-400">—</span>
                        )}
                      </td>
                      <td className="py-2.5 text-right whitespace-nowrap">
                        {row.source === "APP_LOGGED" ? (
                          <button
                            type="button"
                            onClick={() => handleDelete(row.id)}
                            className="text-rose-700 hover:underline font-medium"
                          >
                            Delete
                          </button>
                        ) : (
                          <span className="text-[11px] text-slate-400">Imported</span>
                        )}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </section>
      </div>
    </main>
  );
}
