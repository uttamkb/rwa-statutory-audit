import React, { useEffect, useState } from "react";
import { ApiError, AuditApiClient, formatInrFromPaise } from "../api/client";
import {
  AlertTriangle,
  CheckCircle2,
  ChevronDown,
  ChevronRight,
  FileSpreadsheet,
  FileText,
  FolderOpen,
  Play,
  RotateCcw,
} from "lucide-react";
import { HelpTip } from "../components/HelpTip";
import { ProcessingButton } from "../components/ProcessingButton";

const FY_OPTIONS = [
  { label: "FY 2024-25" },
  { label: "FY 2025-26" },
  { label: "FY 2026-27" },
  { label: "FY 2027-28" },
];

interface Props {
  api: AuditApiClient;
  onWorkspaceReady: (societyId: number, societyName: string) => void;
  onGoLogExpense?: (societyId: number, societyName: string) => void;
}

export const WorkspaceHome: React.FC<Props> = ({ api, onWorkspaceReady, onGoLogExpense }) => {
  const [recentWorkspaces, setRecentWorkspaces] = useState<any[]>([]);
  const [setupMode, setSetupMode] = useState<"folder" | "slots">("folder");

  const [societyName, setSocietyName] = useState("");
  const [fy, setFy] = useState("FY 2026-27");
  const [showAdvancedPolicy, setShowAdvancedPolicy] = useState(false);
  // null = not typed by the user, so the workspace's saved value is kept.
  const [cashInput, setCashInput] = useState<string | null>(null);
  const [limitInput, setLimitInput] = useState<string | null>(null);

  // Single-folder mode
  const [workspaceDir, setWorkspaceDir] = useState("");

  // 3-Slot mode
  const [bankPdfPaths, setBankPdfPaths] = useState<string[]>([]);
  const [trackerPath, setTrackerPath] = useState("");
  const [billsDirPath, setBillsDirPath] = useState("");
  const [outputWorkspaceDir, setOutputWorkspaceDir] = useState("");

  const [detected, setDetected] = useState<{
    societyId: number;
    societyName: string;
    bank_pdfs: string[];
    trackers: string[];
    bills_dir: string | null;
    created_folders: string[];
    warnings?: string[];
  } | null>(null);
  const [importRes, setImportRes] = useState<any>(null);
  const [reconciledCount, setReconciledCount] = useState<number>(0);
  const [pdfPasswords, setPdfPasswords] = useState<Record<string, string>>({});
  const [showPdfUnlock, setShowPdfUnlock] = useState(false);
  const [passwordRetryError, setPasswordRetryError] = useState("");
  // Saved year of a workspace the user asked to open under a different year
  const [fyConflict, setFyConflict] = useState<{ saved: string; message: string } | null>(null);
  const [csvMaps, setCsvMaps] = useState<Record<string, Record<string, string>>>({});
  const [busy, setBusy] = useState(false);
  const [busyLabel, setBusyLabel] = useState("");
  const [error, setError] = useState("");

  const savedWorkspace = recentWorkspaces.find((ws) => ws.workspace_dir === workspaceDir.trim());
  const openingCash = cashInput ?? String((savedWorkspace?.opening_petty_cash_paise ?? 0) / 100);
  const approvalThreshold =
    limitInput ?? String((savedWorkspace?.approval_threshold_paise ?? 2500000) / 100);
  useEffect(() => {
    api
      .listWorkspaces()
      .then((res) => setRecentWorkspaces(res.workspaces || []))
      .catch(() => {});
  }, [api]);

  async function pickFolderInto(setter: (v: string) => void) {
    setError("");
    try {
      if (window.desktopBridge?.pickFolder) {
        const picked = await window.desktopBridge.pickFolder();
        if (picked) {
          setter(picked);
          setDetected(null);
          setImportRes(null);
          setPdfPasswords({});
        }
      }
    } catch (err: any) {
      setError(err.message || "Could not open folder picker.");
    }
  }

  async function pickBankPdfs() {
    if (!window.desktopBridge?.pickFiles) return;
    const files = await window.desktopBridge.pickFiles({
      multi: true,
      filters: [{ name: "Bank Statements (PDF, Excel, CSV)", extensions: ["pdf", "xlsx", "csv"] }],
    });
    if (files.length > 0) {
      setBankPdfPaths(files);
      if (!outputWorkspaceDir) {
        const parts = files[0].split(/[\\/]/);
        parts.pop();
        setOutputWorkspaceDir(parts.join("/"));
      }
    }
  }

  async function pickTrackerFile() {
    if (!window.desktopBridge?.pickFiles) return;
    const files = await window.desktopBridge.pickFiles({
      multi: false,
      filters: [{ name: "Expense Tracker (Excel / CSV)", extensions: ["xlsx", "csv"] }],
    });
    if (files.length > 0) setTrackerPath(files[0]);
  }

  async function runOneClickSetup(options: { financialYear?: string; confirmFyChange?: boolean } = {}) {
    const year = options.financialYear ?? fy;
    setError("");
    setFyConflict(null);
    setPasswordRetryError("");
    setImportRes(null);
    setDetected(null);

    const activeWsDir =
      setupMode === "slots"
        ? outputWorkspaceDir.trim() ||
          (trackerPath ? trackerPath.replace(/[\\/][^\\/]+$/, "") : "")
        : workspaceDir.trim();

    if (!activeWsDir) {
      setError("Please select your local society folder (or pick your files first).");
      return;
    }

    setBusy(true);
    try {
      setBusyLabel("Opening workspace & scanning files...");
      const opened = await api.openWorkspace({
        workspace_dir: activeWsDir,
        society_name: societyName.trim() || undefined,
        financial_year: year,
        opening_petty_cash_inr: cashInput === null ? undefined : Number(cashInput) || 0,
        approval_threshold_inr:
          limitInput === null
            ? undefined
            : limitInput.trim() === ""
              ? 25000
              : Math.max(0, Number(limitInput)),
        from_source_files: setupMode === "slots",
        confirm_financial_year_change: options.confirmFyChange,
      });
      // In 3-step mode, picked files take precedence over what a folder scan found.
      const found = opened.detected_files;
      const sources =
        setupMode === "slots"
          ? {
              ...found,
              bank_pdfs: bankPdfPaths.length > 0 ? bankPdfPaths : found.bank_pdfs,
              trackers: trackerPath ? [trackerPath] : found.trackers,
              bills_dir: billsDirPath.trim() || found.bills_dir,
            }
          : found;
      setDetected({
        societyId: opened.society_id,
        societyName: opened.society.name || societyName.trim() || "RWA Society",
        ...sources,
        created_folders: opened.created_folders,
      });

      const explicitSources =
        setupMode === "slots"
          ? {
              bank_pdf_paths: bankPdfPaths,
              tracker_paths: trackerPath ? [trackerPath] : [],
              bills_dir: billsDirPath.trim() || null,
            }
          : undefined;

      if (
        setupMode === "folder" &&
        opened.detected_files.bank_pdfs.length === 0 &&
        opened.detected_files.trackers.length === 0
      ) {
        setRecentWorkspaces((prev) => [
          opened.society,
          ...prev.filter((workspace) => workspace.id !== opened.society_id),
        ]);
        setError(
          "Workspace initialized, but no bank statements or Expense Tracker files were found. Add files to statements/ or register/, then choose Re-Scan / Add Month above."
        );
        return;
      }

      setBusyLabel("Importing statements & verifying running balances...");
      const imp = await api.importWorkspace(
        opened.society_id,
        pdfPasswords,
        explicitSources
      );
      setImportRes(imp);

      const totalExpRows = imp.expense_rows_imported + imp.expense_rows_updated;
      if (totalExpRows > 0 || (imp.bank_statements?.length ?? 0) > 0) {
        setBusyLabel("Reconciling all months & running RWA controls...");
        const recAll = await api.reconcileAll(opened.society_id);
        setReconciledCount(recAll.months_reconciled.length);
      } else {
        setReconciledCount(0);
      }

      api.listWorkspaces().then((r) => setRecentWorkspaces(r.workspaces || [])).catch(() => {});
    } catch (err: any) {
      if (err instanceof ApiError && err.detail?.code === "financial_year_change") {
        setFyConflict({ saved: err.detail.saved_financial_year, message: err.message });
      } else {
        setError(err.message || "Setup failed. Check that your folder or file paths are valid.");
      }
    } finally {
      setPdfPasswords({});
      setBusy(false);
      setBusyLabel("");
    }
  }

  async function handleUnlockPdfs() {
    if (!detected) return;
    setPasswordRetryError("");
    setBusy(true);
    setBusyLabel("Unlocking encrypted PDFs...");
    try {
      const explicitSources =
        setupMode === "slots"
          ? {
              bank_pdf_paths: bankPdfPaths,
              tracker_paths: trackerPath ? [trackerPath] : [],
              bills_dir: billsDirPath.trim() || null,
            }
          : undefined;
      const imp = await api.importWorkspace(
        detected.societyId,
        pdfPasswords,
        explicitSources
      );
      setImportRes(imp);
      const recAll = await api.reconcileAll(detected.societyId);
      setReconciledCount(recAll.months_reconciled.length);
      if (imp.password_required_files?.length > 0) {
        setPasswordRetryError(
          `${imp.password_required_files.length} PDF(s) in All Bills/ are still locked. Check the password and try again, or open the workbench below.`
        );
      }
    } catch (err: any) {
      setPasswordRetryError(err.message || "Failed to unlock PDFs.");
    } finally {
      setPdfPasswords({});
      setBusy(false);
      setBusyLabel("");
    }
  }

  const totalExpLoaded = importRes
    ? importRes.expense_rows_imported + importRes.expense_rows_updated
    : 0;
  const createdBillMonthCount =
    detected?.created_folders.filter((folder) => folder.startsWith("All Bills/")).length ?? 0;
  const hasLockedPdfs = (importRes?.password_required_files?.length ?? 0) > 0;
  const hasZeroExpenses = Boolean(importRes) && totalExpLoaded === 0;
  async function handleSaveCsvProfileAndReimport(u: {
    header_signature: string;
    file_name: string;
    headers: string[];
  }) {
    if (!detected) return;
    const cfg = csvMaps[u.header_signature] || {};
    const mapping: Record<string, string> = {};
    if (cfg.date_col) mapping.date_col = cfg.date_col;
    if (cfg.narration_col) mapping.narration_col = cfg.narration_col;
    if (cfg.debit_col) mapping.debit_col = cfg.debit_col;
    if (cfg.credit_col) mapping.credit_col = cfg.credit_col;
    if (cfg.amount_col) mapping.amount_col = cfg.amount_col;
    if (cfg.drcr_col) mapping.drcr_col = cfg.drcr_col;
    if (cfg.balance_col) mapping.balance_col = cfg.balance_col;

    setBusy(true);
    setError("");
    try {
      setBusyLabel(`Saving column mapping for ${u.file_name}...`);
      await api.saveBankCsvProfile(detected.societyId, {
        header_signature: u.header_signature,
        bank_name: cfg.bank_name || "Bank",
        account_no: cfg.account_no || "",
        fund_type: cfg.fund_type === "CORPUS" ? "CORPUS" : "OPERATING",
        mapping,
      });
      await runOneClickSetup();
    } catch (err: any) {
      setError(err.message || "Could not save column mapping.");
    } finally {
      setBusy(false);
      setBusyLabel("");
    }
  }

  async function handleToggleAccountFund(accountId: number, currentFund: string) {
    if (!detected || !importRes) return;
    const nextFund = currentFund === "CORPUS" ? "OPERATING" : "CORPUS";
    if (!window.confirm(`Switch this account from ${currentFund} to ${nextFund}?`)) return;
    setError("");
    try {
      await api.updateAccountFundType(detected.societyId, accountId, nextFund);
      setImportRes({
        ...importRes,
        bank_statements: importRes.bank_statements.map((b: any) =>
          b.account_id === accountId ? { ...b, fund_type: nextFund } : b
        ),
      });
    } catch (err: any) {
      setError(err.message || "Could not update account fund type.");
    }
  }

  const hasNoBankStatements = Boolean(importRes) && (importRes.bank_statements?.length ?? 0) === 0;
  const hasUnverifiedBank =
    importRes?.bank_statements?.some((b: any) => !b.balance_verified || b.variance_paise !== 0) ??
    false;
  const hasUnmappedBank = (importRes?.unmapped_bank_files?.length ?? 0) > 0;
  const needsAttention = hasNoBankStatements || hasUnverifiedBank || hasZeroExpenses || hasUnmappedBank;
  const hasAnyEnteredPassword =
    importRes?.password_required_files?.some((fp: string) => Boolean(pdfPasswords[fp]?.trim())) ??
    false;

  function formatLockedPdfLabel(fp: string): string {
    const wsClean = workspaceDir.trim().replace(/[\\/]+$/, "");
    if (wsClean && fp.startsWith(wsClean)) {
      return fp.slice(wsClean.length).replace(/^[\\/]+/, "");
    }
    const match = fp.match(/(All Bills[\\/].+|bills[\\/].+)$/i);
    if (match) return match[1];
    const parts = fp.split(/[\\/]/).filter(Boolean);
    return parts.slice(-3).join("/");
  }

  const canRun =
    setupMode === "slots"
      ? bankPdfPaths.length > 0 || Boolean(trackerPath.trim())
      : Boolean(workspaceDir.trim());

  return (
    <main className="max-w-4xl mx-auto py-8 px-6 space-y-6">
      <div>
        <h1 className="text-2xl font-bold text-slate-900">Society Audit Workspace</h1>
        <p className="text-sm text-slate-600 mt-1 max-w-2xl">
          Connect your ICICI Bank statement PDFs, your Expense Tracker (.xlsx exported from Google
          Sheets or Excel), and your monthly bills folder. Everything stays 100% offline.
        </p>
      </div>

      {/* Recent Workspaces Switcher */}
      {recentWorkspaces.length > 0 && (
        <section
          aria-label="Recent workspaces"
          className="bg-white border border-slate-200 rounded-2xl p-5 shadow-sm space-y-3"
        >
          <h2 className="text-sm font-semibold text-slate-900">Resume Recent Society Audit</h2>
          <div className="divide-y divide-slate-100">
            {recentWorkspaces.slice(0, 5).map((ws) => (
              <div key={ws.id} className="py-2.5 flex flex-wrap items-center justify-between gap-3">
                <div className="min-w-0">
                  <div className="text-sm font-semibold text-slate-800">
                    {ws.name}{" "}
                    <span className="text-xs font-normal text-slate-600">({ws.financial_year})</span>
                  </div>
                  <div className="text-xs font-mono text-slate-600 truncate max-w-xl">
                    {ws.workspace_dir}
                  </div>
                </div>
                <div className="flex items-center gap-2">
                  <button
                    type="button"
                    title="Re-scan the workspace folder to pick up new monthly bank PDFs, tracker rows, or receipt photos"
                    onClick={() => {
                      setSocietyName(ws.name);
                      setFy(ws.financial_year);
                      setWorkspaceDir(ws.workspace_dir);
                      setSetupMode("folder");
                      setCashInput(null);
                      setLimitInput(null);
                    }}
                    className="px-3 py-1.5 rounded-lg border border-slate-300 bg-white text-slate-800 text-xs font-medium hover:bg-slate-50"
                  >
                    Re-Scan / Add Month
                  </button>
                  <button
                    type="button"
                    title="Open your saved audit workbench immediately without re-importing files"
                    onClick={() => onWorkspaceReady(ws.id, ws.name)}
                    className="inline-flex items-center gap-1.5 px-3.5 py-1.5 rounded-lg bg-slate-900 text-white text-xs font-semibold hover:bg-slate-800 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-blue-600"
                  >
                    <RotateCcw className="w-3.5 h-3.5" aria-hidden="true" />
                    Resume Audit
                  </button>
                </div>
              </div>
            ))}
          </div>
        </section>
      )}

      {/* Main Setup Card */}
      <section className="bg-white border border-slate-200 rounded-2xl p-6 shadow-sm space-y-5">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <h2 className="text-sm font-semibold text-slate-900 inline-flex items-center gap-1.5">
            New or Updated Audit Import
            <HelpTip
              align="left"
              label="Choose between folder scan or 3-step file picker"
              text="Use 'Scan One Society Folder' if your bank PDFs, Excel tracker, and All Bills folder live inside one folder (e.g. Society_FY26_27). Use 'Pick Files Directly' if they are in different places."
            />
          </h2>
          <div className="inline-flex rounded-lg border border-slate-300 overflow-hidden text-xs">
            <button
              type="button"
              aria-pressed={setupMode === "folder"}
              onClick={() => setSetupMode("folder")}
              className={`px-3 py-1.5 font-medium ${
                setupMode === "folder" ? "bg-slate-900 text-white" : "bg-white text-slate-700"
              }`}
            >
              Scan One Society Folder
            </button>
            <button
              type="button"
              aria-pressed={setupMode === "slots"}
              onClick={() => setSetupMode("slots")}
              className={`px-3 py-1.5 font-medium ${
                setupMode === "slots" ? "bg-slate-900 text-white" : "bg-white text-slate-700"
              }`}
            >
              Pick Files Directly (3-Step)
            </button>
          </div>
        </div>

        {/* Society Name & Financial Year */}
        <div className="grid grid-cols-1 md:grid-cols-3 gap-4">
          <div className="md:col-span-2">
            <label htmlFor="society-name" className="block text-xs font-semibold text-slate-700 mb-1">
              Society / RWA Name
            </label>
            <input
              id="society-name"
              value={societyName}
              onChange={(e) => setSocietyName(e.target.value)}
              placeholder="e.g. Example Residents Association"
              className="w-full px-3 py-2 text-sm border border-slate-300 rounded-lg focus:outline-none focus:ring-2 focus:ring-blue-600"
            />
          </div>
          <div>
            <label htmlFor="financial-year" className="block text-xs font-semibold text-slate-700 mb-1">
              Financial Year
            </label>
            <select
              id="financial-year"
              value={fy}
              onChange={(e) => {
                setFy(e.target.value);
                setFyConflict(null);
              }}
              className="w-full px-2.5 py-2 text-sm border border-slate-300 rounded-lg bg-white focus:outline-none focus:ring-2 focus:ring-blue-600"
            >
              {FY_OPTIONS.map((o) => (
                <option key={o.label} value={o.label}>
                  {o.label}
                </option>
              ))}
            </select>
          </div>
        </div>

        {setupMode === "folder" ? (
          <div className="space-y-2">
            <div className="flex items-center gap-1.5">
              <label htmlFor="workspace-dir" className="text-xs font-semibold text-slate-700">
                Local Workspace Folder Path
              </label>
              <HelpTip
                align="left"
                label="What should be inside the workspace folder"
                text="Put your ICICI bank PDFs (in statements/ or root), Expense Tracker (.xlsx/.csv in register/ or root), and unzipped All Bills/ folder inside one dedicated society folder."
              />
            </div>
            <div className="flex gap-2">
              <input
                id="workspace-dir"
                value={workspaceDir}
                onChange={(e) => {
                  setWorkspaceDir(e.target.value);
                  setDetected(null);
                  setImportRes(null);
                }}
                placeholder="Select your dedicated society folder (do not pick Downloads directly)"
                className="flex-1 px-3 py-2 text-sm border border-slate-300 rounded-lg font-mono focus:outline-none focus:ring-2 focus:ring-blue-600"
              />
              {window.desktopBridge?.pickFolder && (
                <ProcessingButton
                  type="button"
                  onClick={() => pickFolderInto(setWorkspaceDir)}
                  pendingLabel="Choosing workspace folder..."
                  className="inline-flex items-center gap-1.5 px-4 py-2 rounded-lg border border-slate-300 bg-slate-50 text-sm font-medium text-slate-800 hover:bg-slate-100"
                >
                  <FolderOpen className="w-4 h-4" aria-hidden="true" /> Browse
                </ProcessingButton>
              )}
            </div>
            <p className="text-xs text-slate-600">
              Tip: Using Google Sheets? Click <strong>File → Download → Microsoft Excel (.xlsx)</strong>{" "}
              and save it inside your folder.
            </p>
            <p className="text-xs text-slate-600">
              Missing folders are created when you open this workspace, including one{" "}
              <code>All Bills/Month YYYY/</code> folder for each month in the selected financial
              year. Existing files are not moved.
            </p>
          </div>
        ) : (
          /* Guided 3-Slot Source Picker (Fixes F1) */
          <div className="space-y-3 border border-slate-200 rounded-xl p-4 bg-slate-50">
            <div className="space-y-1">
              <div className="text-xs font-semibold text-slate-800 flex items-center gap-1.5">
                <FileText className="w-3.5 h-3.5 text-blue-700" aria-hidden="true" />
                1. Bank Statements (ICICI / HDFC / SBI PDF or Any Bank CSV / Excel)
              </div>
              <div className="flex flex-wrap items-center gap-2">
                {window.desktopBridge?.pickFiles ? (
                  <ProcessingButton
                    type="button"
                    onClick={pickBankPdfs}
                    pendingLabel="Choosing bank statements..."
                    className="px-3 py-1.5 rounded-lg border border-slate-300 bg-white text-xs font-medium text-slate-800 hover:bg-slate-100"
                  >
                    Select Bank PDF(s)...
                  </ProcessingButton>
                ) : (
                  <input
                    aria-label="Bank PDF paths comma separated"
                    value={bankPdfPaths.join(", ")}
                    onChange={(e) =>
                      setBankPdfPaths(
                        e.target.value
                          .split(",")
                          .map((s) => s.trim())
                          .filter(Boolean)
                      )
                    }
                    placeholder="Full path(s) to ICICI statement PDFs"
                    className="flex-1 px-3 py-1.5 text-xs border border-slate-300 rounded-lg font-mono bg-white"
                  />
                )}
                {bankPdfPaths.length > 0 && (
                  <span className="text-xs text-emerald-800 font-medium">
                    {bankPdfPaths.length} PDF(s): {bankPdfPaths.map((p) => p.split(/[\\/]/).pop()).join(", ")}
                  </span>
                )}
              </div>
            </div>

            <div className="space-y-1 pt-2 border-t border-slate-200">
              <div className="text-xs font-semibold text-slate-800 flex items-center gap-1.5">
                <FileSpreadsheet className="w-3.5 h-3.5 text-emerald-700" aria-hidden="true" />
                2. Expense Tracker (.xlsx or .csv)
              </div>
              <div className="flex flex-wrap items-center gap-2">
                {window.desktopBridge?.pickFiles ? (
                  <ProcessingButton
                    type="button"
                    onClick={pickTrackerFile}
                    pendingLabel="Choosing expense tracker..."
                    className="px-3 py-1.5 rounded-lg border border-slate-300 bg-white text-xs font-medium text-slate-800 hover:bg-slate-100"
                  >
                    Select Expense File...
                  </ProcessingButton>
                ) : (
                  <input
                    aria-label="Expense tracker file path"
                    value={trackerPath}
                    onChange={(e) => setTrackerPath(e.target.value)}
                    placeholder="Full path to Expense_tracker_2026.xlsx"
                    className="flex-1 px-3 py-1.5 text-xs border border-slate-300 rounded-lg font-mono bg-white"
                  />
                )}
                {trackerPath && (
                  <span className="text-xs text-emerald-800 font-medium">
                    {trackerPath.split(/[\\/]/).pop()}
                  </span>
                )}
              </div>
              <p className="text-[11px] text-slate-600">
                From Google Sheets: <strong>File → Download → Microsoft Excel (.xlsx)</strong>.
              </p>
            </div>

            <div className="space-y-1 pt-2 border-t border-slate-200">
              <div className="text-xs font-semibold text-slate-800 flex items-center gap-1.5">
                <FolderOpen className="w-3.5 h-3.5 text-amber-700" aria-hidden="true" />
                3. Monthly Receipts / All Bills Folder (Optional)
              </div>
              <div className="flex flex-wrap items-center gap-2">
                <input
                  aria-label="Receipts folder path"
                  value={billsDirPath}
                  onChange={(e) => setBillsDirPath(e.target.value)}
                  placeholder="Optional: unzipped All Bills or Receipts folder"
                  className="flex-1 px-3 py-1.5 text-xs border border-slate-300 rounded-lg font-mono bg-white"
                />
                {window.desktopBridge?.pickFolder && (
                  <ProcessingButton
                    type="button"
                    onClick={() => pickFolderInto(setBillsDirPath)}
                    pendingLabel="Choosing bills folder..."
                    className="px-3 py-1.5 rounded-lg border border-slate-300 bg-white text-xs font-medium text-slate-800 hover:bg-slate-100"
                  >
                    Browse...
                  </ProcessingButton>
                )}
              </div>
            </div>
          </div>
        )}

        {/* Collapsible Optional Audit Policy (Fixes F8 — prevents entering Bank Balance in Opening Cash) */}
        <div className="border-t border-slate-100 pt-3">
          <div className="inline-flex items-center gap-1.5">
            <button
              type="button"
              onClick={() => setShowAdvancedPolicy((v) => !v)}
              className="inline-flex min-h-8 items-center gap-1.5 text-xs font-semibold text-slate-700 hover:text-slate-900"
            >
              {showAdvancedPolicy ? <ChevronDown className="w-4 h-4" /> : <ChevronRight className="w-4 h-4" />}
              Optional Audit Settings (Petty Cash Box &amp; MC Approval Limit)
            </button>
            <HelpTip
              align="left"
              label="About Optional Audit Settings"
              text="Set the physical petty cash box balance on 1st April (not bank balance) for cash roll-forward, and the rupee threshold (default ₹25,000) above which missing MC 'Approved By' sign-off is flagged."
            />
          </div>
          {showAdvancedPolicy && (
            <div className="grid grid-cols-1 sm:grid-cols-2 gap-4 mt-3 p-4 rounded-xl bg-slate-50 border border-slate-200">
              <div>
                <label htmlFor="opening-petty-cash" className="block text-xs font-semibold text-slate-800 mb-1">
                  Opening Cash (₹)
                </label>
                <input
                  id="opening-petty-cash"
                  type="number"
                  min="0"
                  value={openingCash}
                  onChange={(e) => setCashInput(e.target.value)}
                  className="w-full px-2.5 py-1.5 text-sm border border-slate-300 rounded-lg bg-white tabular-nums"
                />
                <p className="text-[11px] text-slate-600 mt-1">
                  Physical petty cash box on 1st April (<strong>NOT</strong> your bank balance).
                </p>
              </div>
              <div>
                <label htmlFor="approval-threshold" className="block text-xs font-semibold text-slate-800 mb-1">
                  Approval Limit (₹)
                </label>
                <input
                  id="approval-threshold"
                  type="number"
                  min="0"
                  value={approvalThreshold}
                  onChange={(e) => setLimitInput(e.target.value)}
                  className="w-full px-2.5 py-1.5 text-sm border border-slate-300 rounded-lg bg-white tabular-nums"
                />
                <p className="text-[11px] text-slate-600 mt-1">
                  Flag expenses ≥ this amount if &apos;Approved By&apos; is blank (default ₹25,000).
                </p>
              </div>
            </div>
          )}
        </div>

        {error && (
          <div
            role="alert"
            className="p-3 rounded-lg bg-rose-50 border border-rose-200 text-rose-800 text-xs font-medium"
          >
            {error}
          </div>
        )}

        {fyConflict && (
          <div role="alert" className="rounded-lg border border-amber-300 bg-amber-50 p-3 text-xs text-amber-950 space-y-2">
            <p className="font-medium">{fyConflict.message}</p>
            <div className="flex flex-wrap gap-2">
              <ProcessingButton
                type="button"
                onClick={() => {
                  setFy(fyConflict.saved);
                  return runOneClickSetup({ financialYear: fyConflict.saved });
                }}
                pendingLabel={busyLabel || "Importing workspace..."}
                className="rounded-md bg-blue-700 px-3 py-1.5 font-semibold text-white hover:bg-blue-800 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-blue-600"
              >
                Keep {fyConflict.saved}
              </ProcessingButton>
              <ProcessingButton
                type="button"
                onClick={() => runOneClickSetup({ confirmFyChange: true })}
                pendingLabel={busyLabel || "Updating financial year..."}
                className="rounded-md border border-amber-400 bg-white px-3 py-1.5 font-semibold text-amber-950 hover:bg-amber-100 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-blue-600"
              >
                Change to {fy}
              </ProcessingButton>
            </div>
          </div>
        )}

        <ProcessingButton
          type="button"
          onClick={() => runOneClickSetup()}
          busy={busy}
          pendingLabel={busyLabel || "Importing, verifying & reconciling..."}
          disabled={busy || !canRun}
          className="inline-flex items-center gap-2 px-5 py-2.5 rounded-lg bg-blue-700 text-white text-sm font-semibold transition-colors duration-150 hover:bg-blue-800 disabled:opacity-50 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-blue-600 focus-visible:ring-offset-2"
        >
          <Play className="w-4 h-4" aria-hidden="true" />
          {busy ? busyLabel || "Processing..." : "Import, Verify & Reconcile All Months"}
        </ProcessingButton>
      </section>

      {/* Detected Files Summary (Expanded by default — Fixes F14) */}
      {detected && (
        <section className="bg-white border border-slate-200 rounded-xl p-4 text-xs space-y-2">
          <div className="font-semibold text-slate-900">
            Imported Sources: {detected.bank_pdfs.length} Bank PDF(s) · {detected.trackers.length}{" "}
            Expense Tracker(s) · Bills: {detected.bills_dir ? "Found" : "Not linked"}
          </div>
          <p role="status" className="text-slate-700">
            Workspace folders are ready.{" "}
            {detected.created_folders.length > 0
              ? `Created ${detected.created_folders.length} folder(s), including ${createdBillMonthCount} monthly folder(s) under All Bills.`
              : "Existing folders were reused."}{" "}
            Source files were not moved.
          </p>
          {detected.warnings && detected.warnings.length > 0 && (
            <div className="p-2.5 rounded-lg bg-amber-50 border border-amber-300 text-amber-950 space-y-1">
              {detected.warnings.map((w, i) => (
                <div key={i} className="flex items-start gap-1.5">
                  <AlertTriangle className="w-3.5 h-3.5 shrink-0 mt-0.5 text-amber-700" aria-hidden="true" />
                  <span>{w}</span>
                </div>
              ))}
            </div>
          )}
        </section>
      )}

      {/* Honest Import Result Card (Fixes F2, F4, F9, F11) */}
      {importRes && (
        <section
          aria-live="polite"
          className={`border rounded-2xl p-5 space-y-4 ${
            needsAttention ? "bg-amber-50 border-amber-300" : "bg-emerald-50 border-emerald-200"
          }`}
        >
          <div
            className={`flex items-center gap-2 font-semibold text-sm ${
              needsAttention ? "text-amber-950" : "text-emerald-900"
            }`}
          >
            {needsAttention ? (
              <>
                <AlertTriangle className="w-5 h-5 shrink-0" aria-hidden="true" />
                Action Required Before Proceeding
              </>
            ) : (
              <>
                <CheckCircle2 className="w-5 h-5 shrink-0" aria-hidden="true" />
                Balances Verified &amp; {reconciledCount} Month(s) Reconciled
              </>
            )}
          </div>

          {hasNoBankStatements && (
            <p className="text-xs text-amber-950">
              No bank statements were imported. Add statements before relying on bank balance verification.
            </p>
          )}
          {hasUnverifiedBank && (
            <p className="text-xs text-amber-950">
              Bank balances could not be verified for every imported statement. Review the account details below.
            </p>
          )}

          {hasZeroExpenses && (
            <div role="alert" className="p-3 rounded-lg bg-rose-50 border border-rose-200 text-rose-900 text-xs">
              <strong>0 expense rows were loaded.</strong> Make sure your Excel/CSV has{" "}
              <code>Date</code> and <code>Amount</code> columns on its main expense tab (e.g.,{" "}
              <code>Expense Entry 2026</code>).
            </div>
          )}

          <div className="grid grid-cols-1 md:grid-cols-2 gap-3 text-xs">
            {importRes.bank_statements.map((b: any, idx: number) => (
              <div
                key={`${b.account_no}-${idx}`}
                className="bg-white p-3.5 rounded-xl border border-slate-200 space-y-1.5"
              >
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <div className="font-semibold text-slate-900">
                    {b.bank_name ? `${b.bank_name} · ` : ""}
                    {b.fund_type} ({b.account_no})
                  </div>
                  {b.account_id && (
                    <ProcessingButton
                      type="button"
                      onClick={() => handleToggleAccountFund(b.account_id, b.fund_type)}
                      pendingLabel="Updating account fund..."
                      className="px-2 py-0.5 rounded border border-slate-300 bg-slate-50 text-[11px] font-medium text-slate-700 hover:bg-slate-100"
                    >
                      Switch to {b.fund_type === "CORPUS" ? "Operating" : "Corpus"}
                    </ProcessingButton>
                  )}
                </div>
                <div className="text-slate-700 tabular-nums">
                  {b.txns} txns · Closing: {formatInrFromPaise(b.closing_balance_paise)}
                </div>
                {b.balance_verified && b.variance_paise === 0 ? (
                  <div className="text-emerald-800 font-semibold">
                    Verified: ₹0.00 running-balance variance
                  </div>
                ) : !b.balance_verified && b.variance_paise === 0 ? (
                  <div className="text-slate-600 font-medium">
                    Imported (CSV had no Balance column)
                  </div>
                ) : (
                  <div className="text-rose-700 font-semibold">
                    Balance mismatch: {formatInrFromPaise(b.variance_paise)}
                  </div>
                )}
              </div>
            ))}
          </div>

          {hasUnmappedBank && (
            <div className="bg-amber-50 border border-amber-300 rounded-xl p-4 space-y-3 text-xs">
              <div className="font-semibold text-amber-950">
                1-Time Column Mapping Required ({importRes.unmapped_bank_files.length} bank file(s))
              </div>
              <p className="text-slate-700">
                Map either Debit + Credit columns or single Amount + Dr/Cr columns once — the app
                remembers this bank format for all future imports.
              </p>
              {importRes.unmapped_bank_files.map((u: any) => {
                const cfg = csvMaps[u.header_signature] || {};
                const nonEmptyHeaders = (u.headers || []).filter((h: string) => Boolean(h?.trim()));
                const setField = (k: string, v: string) =>
                  setCsvMaps((prev) => ({
                    ...prev,
                    [u.header_signature]: { ...(prev[u.header_signature] || {}), [k]: v },
                  }));
                return (
                  <div
                    key={u.file_path || u.header_signature}
                    className="bg-white border border-amber-200 rounded-lg p-3.5 space-y-3"
                  >
                    <div className="font-mono font-semibold text-slate-900">{u.file_name}</div>
                    {u.sample_rows && u.sample_rows.length > 0 && (
                      <div className="text-[11px] font-mono text-slate-600 bg-slate-50 px-2.5 py-1.5 rounded border border-slate-200 truncate">
                        Sample row: {u.sample_rows[0].filter(Boolean).slice(0, 6).join(" | ")}
                      </div>
                    )}
                    <div className="grid grid-cols-1 sm:grid-cols-3 gap-2">
                      <input
                        aria-label={`Bank Name for ${u.file_name}`}
                        placeholder="Bank Name (e.g. Canara Bank)"
                        value={cfg.bank_name || ""}
                        onChange={(e) => setField("bank_name", e.target.value)}
                        className="px-2.5 py-1.5 border border-slate-300 rounded text-xs"
                      />
                      <input
                        aria-label={`Account Number for ${u.file_name}`}
                        placeholder="Account Number"
                        value={cfg.account_no || ""}
                        onChange={(e) => setField("account_no", e.target.value)}
                        className="px-2.5 py-1.5 border border-slate-300 rounded text-xs"
                      />
                      <select
                        aria-label={`Fund Type for ${u.file_name}`}
                        value={cfg.fund_type || "OPERATING"}
                        onChange={(e) => setField("fund_type", e.target.value)}
                        className="px-2.5 py-1.5 border border-slate-300 rounded text-xs bg-white"
                      >
                        <option value="OPERATING">OPERATING Account</option>
                        <option value="CORPUS">CORPUS Account</option>
                      </select>
                    </div>
                    <div className="grid grid-cols-2 sm:grid-cols-4 gap-2">
                      {[
                        ["date_col", "Date *"],
                        ["narration_col", "Narration"],
                        ["debit_col", "Debit / Outflow"],
                        ["credit_col", "Credit / Inflow"],
                        ["amount_col", "Amount (1-col)"],
                        ["drcr_col", "Dr / Cr (1-col)"],
                        ["balance_col", "Balance"],
                      ].map(([fieldKey, label]) => (
                        <label key={fieldKey} className="block text-[11px] font-medium text-slate-700">
                          {label}
                          <select
                            value={cfg[fieldKey] || ""}
                            onChange={(e) => setField(fieldKey, e.target.value)}
                            className="mt-0.5 w-full px-2 py-1 border border-slate-300 rounded text-xs bg-white"
                          >
                            <option value="">-- Select --</option>
                            {nonEmptyHeaders.map((h: string) => (
                              <option key={h} value={h}>
                                {h}
                              </option>
                            ))}
                          </select>
                        </label>
                      ))}
                    </div>
                    <ProcessingButton
                      type="button"
                      disabled={busy}
                      onClick={() => handleSaveCsvProfileAndReimport(u)}
                      pendingLabel="Saving mapping & importing..."
                      className="px-3.5 py-1.5 rounded-lg bg-slate-900 text-white text-xs font-semibold hover:bg-slate-800 disabled:opacity-50"
                    >
                      Save Mapping &amp; Re-Import
                    </ProcessingButton>
                  </div>
                );
              })}
            </div>
          )}

          <div className="text-xs text-slate-800 tabular-nums">
            Expense entries loaded: <strong>{totalExpLoaded}</strong> · Receipts indexed:{" "}
            <strong>{importRes.vouchers_added + importRes.vouchers_existing}</strong>
            {(importRes.skipped_unsupported_files ?? 0) > 0 && (
              <span className="ml-2 text-amber-900">
                ({importRes.skipped_unsupported_files} unsupported file(s), e.g. iPhone .HEIC, skipped)
              </span>
            )}
          </div>
          {importRes.audit_scope && (
            <p className="text-xs text-slate-700">
              Audit period: <strong>{importRes.audit_scope.financial_year}</strong> (
              {importRes.audit_scope.start_date} to {importRes.audit_scope.end_date}). Out-of-period
              records remain stored but are excluded from this audit:{" "}
              <strong>{importRes.audit_scope.out_of_scope.bank_transactions}</strong> bank
              transaction(s), <strong>{importRes.audit_scope.out_of_scope.expense_entries}</strong>{" "}
              expense(s), and <strong>{importRes.audit_scope.out_of_scope.vouchers}</strong> receipt(s).
            </p>
          )}

          {hasLockedPdfs && (
            <div className="bg-slate-50 border border-slate-200 rounded-xl p-3.5 space-y-2.5 text-xs">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div className="text-slate-800">
                  <strong>{importRes.password_required_files.length} password-protected PDF(s)</strong>{" "}
                  in <code>All Bills/</code> (e.g. Corporate Credit Card statements) were{" "}
                  <strong>flagged in the Final Audit Report</strong> for manual verification. Your
                  main bank statements and expense entries are already reconciled.
                  New passwords are kept only for this app session and must be re-entered after restart.
                </div>
                <button
                  type="button"
                  onClick={() => setShowPdfUnlock((v) => !v)}
                  className="text-xs font-medium text-blue-700 hover:underline whitespace-nowrap"
                >
                  {showPdfUnlock ? "Hide password unlock" : "Unlock with password (optional)"}
                </button>
              </div>
              {showPdfUnlock && (
                <div className="space-y-2 pt-2 border-t border-slate-200">
                  {importRes.password_required_files.map((fp: string, idx: number) => {
                    const relLabel = formatLockedPdfLabel(fp);
                    const inputId = `pdf-pw-${idx}`;
                    return (
                      <div key={fp} className="flex flex-wrap items-center gap-2">
                        <label
                          htmlFor={inputId}
                          title={fp}
                          className="font-mono text-slate-800 min-w-[260px] max-w-full break-all"
                        >
                          {relLabel}
                        </label>
                        <input
                          id={inputId}
                          type="password"
                          placeholder="Enter PDF password (optional)"
                          value={pdfPasswords[fp] || ""}
                          onChange={(e) => setPdfPasswords((p) => ({ ...p, [fp]: e.target.value }))}
                          className="px-2.5 py-1.5 border border-slate-300 rounded-lg bg-white flex-1 min-w-[180px]"
                        />
                      </div>
                    );
                  })}
                  {passwordRetryError && (
                    <div role="alert" className="text-rose-700 font-medium">
                      {passwordRetryError}
                    </div>
                  )}
                  <ProcessingButton
                    type="button"
                    onClick={handleUnlockPdfs}
                    pendingLabel="Unlocking & re-scanning PDFs..."
                    disabled={busy || !hasAnyEnteredPassword}
                    title={
                      hasAnyEnteredPassword
                        ? "Unlock and re-scan the encrypted All Bills PDFs"
                        : "Enter at least one PDF password above to unlock"
                    }
                    className="px-3.5 py-1.5 rounded-lg bg-amber-800 text-white font-semibold hover:bg-amber-900 disabled:opacity-50"
                  >
                    Unlock &amp; Re-Scan PDFs
                  </ProcessingButton>
                </div>
              )}
            </div>
          )}

          {(importRes.unreadable_pdf_files?.length ?? 0) > 0 && (
            <div role="alert" className="rounded-lg border border-amber-300 bg-amber-50 p-3 text-xs text-amber-950">
              <p>These PDFs could not be read and may be damaged or unsupported:</p>
              <ul className="mt-1 list-disc pl-5">
                {importRes.unreadable_pdf_files.map((file: string) => <li key={file} className="break-all">{formatLockedPdfLabel(file)}</li>)}
              </ul>
            </div>
          )}

          <div className="flex flex-wrap items-center gap-3">
            <button
              type="button"
              onClick={() => onWorkspaceReady(detected!.societyId, detected!.societyName)}
              className={
                needsAttention
                  ? "px-4 py-2 rounded-lg border border-slate-400 bg-white text-slate-800 text-xs font-semibold hover:bg-slate-50"
                  : "px-4 py-2 rounded-lg bg-emerald-700 text-white text-sm font-semibold hover:bg-emerald-800 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-emerald-700 focus-visible:ring-offset-2"
              }
            >
              {needsAttention
                ? "Skip Warnings & Open Workbench Anyway →"
                : "Open Monthly Audit Workbench →"}
            </button>
            {onGoLogExpense && (
              <button
                type="button"
                onClick={() => onGoLogExpense(detected!.societyId, detected!.societyName)}
                className="px-4 py-2 rounded-lg border border-slate-300 bg-white text-slate-800 text-sm font-semibold hover:bg-slate-50 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-blue-600"
              >
                Log Daily Expenses →
              </button>
            )}
          </div>
        </section>
      )}
    </main>
  );
};
