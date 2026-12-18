import React, { useEffect, useState } from "react";
import { AuditApiClient, formatInrFromPaise } from "../api/client";
import { CheckCircle2, ChevronLeft, ChevronRight, FileText, Link2, RotateCw, ZoomIn, ZoomOut } from "lucide-react";
import { HelpTip } from "./HelpTip";

interface Props {
  api: AuditApiClient;
  societyId: number;
  vouchers: any[];
  focusVoucherId?: number | null;
  selectedExpense: { id: number; month_key: string; label: string } | null;
  onLinkVoucher: (voucherId: number) => Promise<void>;
}

export const ReceiptViewer: React.FC<Props> = ({
  api,
  societyId,
  vouchers,
  focusVoucherId,
  selectedExpense,
  onLinkVoucher,
}) => {
  const [filterMode, setFilterMode] = useState<"all" | "unlinked">("all");
  const [search, setSearch] = useState("");
  const [activeId, setActiveId] = useState<number | null>(vouchers[0]?.id ?? null);
  const [zoomPct, setZoomPct] = useState(100);
  const [rotation, setRotation] = useState(0);
  const [imgError, setImgError] = useState(false);
  const [linking, setLinking] = useState(false);

  useEffect(() => {
    if (focusVoucherId && vouchers.some((v) => v.id === focusVoucherId)) {
      setActiveId(focusVoucherId);
      setZoomPct(100);
      setRotation(0);
      setImgError(false);
    }
  }, [focusVoucherId, vouchers]);

  const visibleVouchers = vouchers.filter((v) => {
    if (filterMode === "unlinked" && v.is_linked) return false;
    if (search.trim()) {
      const q = search.toLowerCase();
      const hay = `${v.voucher_code} ${v.file_name} ${v.ocr_invoice_no || ""} ${
        v.ocr_amount_paise ? formatInrFromPaise(v.ocr_amount_paise) : ""
      }`.toLowerCase();
      if (!hay.includes(q)) return false;
    }
    return true;
  });

  const activeIdx = visibleVouchers.findIndex((v) => v.id === activeId);
  const active =
    (activeIdx >= 0 ? visibleVouchers[activeIdx] : visibleVouchers[0]) || null;
  const resolvedIdx = active ? visibleVouchers.findIndex((v) => v.id === active.id) : -1;

  const fileUrl = active ? api.voucherFileUrl(societyId, active.id) : "";
  const isPdf = active?.file_type === "pdf";

  function stepVoucher(delta: number) {
    if (visibleVouchers.length === 0) return;
    const next = (resolvedIdx + delta + visibleVouchers.length) % visibleVouchers.length;
    setActiveId(visibleVouchers[next].id);
    setZoomPct(100);
    setRotation(0);
    setImgError(false);
  }

  async function handleLink() {
    if (!active || !selectedExpense) return;
    setLinking(true);
    try {
      await onLinkVoucher(active.id);
    } finally {
      setLinking(false);
    }
  }

  return (
    <section
      aria-label="Receipt viewer"
      onKeyDown={(e) => {
        if (e.target instanceof HTMLInputElement) return;
        if (e.key === "ArrowLeft") stepVoucher(-1);
        if (e.key === "ArrowRight") stepVoucher(1);
      }}
      tabIndex={0}
      className="flex flex-col h-full border border-slate-200 rounded-xl bg-white overflow-hidden focus:outline-none focus-visible:ring-2 focus-visible:ring-blue-600"
    >
      <div className="px-4 py-3 border-b border-slate-200 flex flex-wrap items-center justify-between gap-2 bg-slate-50">
        <div>
          <h3 className="text-sm font-semibold text-slate-900 inline-flex items-center gap-1.5">
            Receipt Gallery &amp; Viewer
            <HelpTip
              align="left"
              side="bottom"
              label="How to vouch and link receipts"
              text="Click 'Attach Bill' on any expense row on the left, step through bills here with ← / → keys (zoom or rotate as needed), then click the green 'Link to ...' button to permanently vouch that bill."
            />
          </h3>
          <p className="text-xs text-slate-600">
            {visibleVouchers.length} of {vouchers.length} bill(s) · Use ← / → keys to step
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-1.5">
          {!isPdf && active && (
            <>
              <button
                type="button"
                aria-label="Zoom out receipt"
                onClick={() => setZoomPct((z) => Math.max(50, z - 25))}
                className="p-1.5 rounded border border-slate-300 bg-white text-slate-700 hover:bg-slate-100 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-blue-600"
              >
                <ZoomOut className="w-4 h-4" aria-hidden="true" />
              </button>
              <span className="text-xs text-slate-600 tabular-nums w-10 text-center">
                {zoomPct}%
              </span>
              <button
                type="button"
                aria-label="Zoom in receipt"
                onClick={() => setZoomPct((z) => Math.min(250, z + 25))}
                className="p-1.5 rounded border border-slate-300 bg-white text-slate-700 hover:bg-slate-100 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-blue-600"
              >
                <ZoomIn className="w-4 h-4" aria-hidden="true" />
              </button>
              <button
                type="button"
                aria-label="Rotate receipt 90 degrees"
                onClick={() => setRotation((r) => (r + 90) % 360)}
                className="p-1.5 rounded border border-slate-300 bg-white text-slate-700 hover:bg-slate-100 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-blue-600"
              >
                <RotateCw className="w-4 h-4" aria-hidden="true" />
              </button>
            </>
          )}

          {visibleVouchers.length > 1 && (
            <>
              <button
                type="button"
                aria-label="Previous receipt"
                onClick={() => stepVoucher(-1)}
                className="p-1.5 rounded border border-slate-300 bg-white text-slate-700 hover:bg-slate-100"
              >
                <ChevronLeft className="w-4 h-4" aria-hidden="true" />
              </button>
              <button
                type="button"
                aria-label="Next receipt"
                onClick={() => stepVoucher(1)}
                className="p-1.5 rounded border border-slate-300 bg-white text-slate-700 hover:bg-slate-100"
              >
                <ChevronRight className="w-4 h-4" aria-hidden="true" />
              </button>
            </>
          )}

          {active && selectedExpense && (
            <button
              type="button"
              onClick={handleLink}
              disabled={linking}
              className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-emerald-700 text-white text-xs font-semibold hover:bg-emerald-800 disabled:opacity-50 max-w-[220px]"
            >
              <Link2 className="w-3.5 h-3.5 shrink-0" aria-hidden="true" />
              <span className="truncate">
                {linking ? "Linking..." : `Link to ${selectedExpense.label}`}
              </span>
            </button>
          )}
        </div>
      </div>

      {!selectedExpense && vouchers.length > 0 && (
        <div className="px-4 py-2 bg-blue-50 border-b border-blue-200 text-xs text-blue-900">
          Select <strong>Attach Bill</strong> on any expense row on the left to link the displayed
          receipt.
        </div>
      )}

      {/* Scrollable Receipt Canvas (Layout-based zoom prevents clipping — F19) */}
      <div className="flex-1 overflow-auto bg-slate-100 p-4 min-h-[340px]">
        {!active ? (
          <div className="h-full flex items-center justify-center text-sm text-slate-700">
            No receipts match this filter for the selected month.
          </div>
        ) : isPdf ? (
          active.ocr_confidence === "PASSWORD_REQUIRED" ? (
            <div className="h-full flex items-center justify-center p-6 text-center text-xs text-amber-900 bg-amber-50 border border-amber-300 rounded-lg">
              This PDF is password-protected. Unlock it in the Workspace screen to preview its
              contents.
            </div>
          ) : (
            <iframe
              src={fileUrl}
              title={active.file_name}
              className="w-full h-full min-h-[420px] bg-white rounded border border-slate-200"
            />
          )
        ) : imgError ? (
          <div className="h-full flex items-center justify-center text-xs text-rose-700">
            Unable to render image ({active.file_name}).
          </div>
        ) : (
          <div className="flex justify-center items-start min-w-full">
            <img
              src={fileUrl}
              alt={`Receipt ${active.voucher_code}: ${active.file_name}`}
              onError={() => setImgError(true)}
              style={{
                width: `${zoomPct}%`,
                maxWidth: "none",
                transform: rotation ? `rotate(${rotation}deg)` : undefined,
              }}
              className="rounded shadow bg-white"
            />
          </div>
        )}
      </div>

      {active && (
        <div className="px-4 py-2 border-t border-slate-200 bg-slate-50 text-xs text-slate-700 flex flex-wrap items-center justify-between gap-2">
          <div className="flex items-center gap-2">
            <span className="font-mono font-semibold text-slate-900">{active.voucher_code}</span>
            {active.is_linked && (
              <span className="inline-flex items-center gap-1 px-1.5 py-0.5 rounded bg-emerald-100 text-emerald-800 font-semibold">
                <CheckCircle2 className="w-3 h-3" aria-hidden="true" /> Linked
              </span>
            )}
            {active.ocr_amount_paise > 0 && (
              <span className="tabular-nums text-slate-700">
                Hint: {formatInrFromPaise(active.ocr_amount_paise)}
              </span>
            )}
          </div>
          <span className="truncate max-w-[240px] text-slate-600">{active.file_name}</span>
        </div>
      )}

      {/* Filter + Voucher Pill Strip */}
      <div className="p-2.5 border-t border-slate-200 bg-white space-y-2">
        <div className="flex items-center gap-2">
          <div className="flex rounded-lg border border-slate-300 overflow-hidden text-xs">
            <button
              type="button"
              aria-pressed={filterMode === "all"}
              onClick={() => setFilterMode("all")}
              className={`px-2.5 py-1 ${
                filterMode === "all" ? "bg-slate-900 text-white font-semibold" : "bg-white text-slate-700"
              }`}
            >
              All ({vouchers.length})
            </button>
            <button
              type="button"
              aria-pressed={filterMode === "unlinked"}
              onClick={() => setFilterMode("unlinked")}
              className={`px-2.5 py-1 ${
                filterMode === "unlinked"
                  ? "bg-slate-900 text-white font-semibold"
                  : "bg-white text-slate-700"
              }`}
            >
              Unlinked ({vouchers.filter((v) => !v.is_linked).length})
            </button>
          </div>
          <input
            aria-label="Filter receipts by filename or voucher code"
            value={search}
            onChange={(e) => setSearch(e.target.value)}
            placeholder="Find bill..."
            className="flex-1 text-xs px-2.5 py-1 border border-slate-300 rounded-lg"
          />
        </div>

        <div className="flex gap-2 overflow-x-auto pb-1">
          {visibleVouchers.map((v) => (
            <button
              key={v.id}
              type="button"
              aria-pressed={active?.id === v.id}
              onClick={() => {
                setActiveId(v.id);
                setZoomPct(100);
                setRotation(0);
                setImgError(false);
              }}
              className={`shrink-0 px-2.5 py-1.5 rounded-lg border text-xs flex items-center gap-1.5 ${
                active?.id === v.id
                  ? "border-blue-600 bg-blue-50 text-blue-900 font-semibold"
                  : "border-slate-200 bg-slate-50 text-slate-700 hover:bg-slate-100"
              }`}
            >
              <FileText className="w-3.5 h-3.5 shrink-0" aria-hidden="true" />
              <span className="truncate max-w-[140px]">{v.file_name}</span>
              {v.is_linked && (
                <CheckCircle2 className="w-3.5 h-3.5 text-emerald-700 shrink-0" aria-hidden="true" />
              )}
            </button>
          ))}
        </div>
      </div>
    </section>
  );
};
