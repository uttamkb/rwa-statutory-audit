import React, { useState } from "react";
import { AuditApiClient } from "../api/client";
import { FileText, Link2, ZoomIn, ZoomOut } from "lucide-react";

interface Props {
  api: AuditApiClient;
  societyId: number;
  vouchers: any[];
  selectedExpense: { id: number; label: string } | null;
  onLinkVoucher: (voucherId: number) => Promise<void>;
}

export const ReceiptViewer: React.FC<Props> = ({
  api,
  societyId,
  vouchers,
  selectedExpense,
  onLinkVoucher,
}) => {
  const [activeId, setActiveId] = useState<number | null>(vouchers[0]?.id ?? null);
  const [zoom, setZoom] = useState(1);
  const [linking, setLinking] = useState(false);

  const active = vouchers.find((v) => v.id === activeId) || vouchers[0] || null;
  const fileUrl = active ? api.voucherFileUrl(societyId, active.id) : "";
  const isPdf = active?.file_type === "pdf";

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
    <div className="flex flex-col h-full border border-slate-200 rounded-xl bg-white overflow-hidden">
      <div className="px-4 py-3 border-b border-slate-200 flex items-center justify-between bg-slate-50">
        <div>
          <h3 className="text-sm font-semibold text-slate-800">Receipt Gallery & Viewer</h3>
          <p className="text-xs text-slate-500">
            {vouchers.length} bill(s) indexed for this month (100% offline)
          </p>
        </div>
        <div className="flex items-center gap-2">
          {!isPdf && active && (
            <>
              <button
                onClick={() => setZoom((z) => Math.max(0.5, z - 0.25))}
                className="p-1.5 rounded border border-slate-300 bg-white hover:bg-slate-100"
                title="Zoom out"
              >
                <ZoomOut className="w-4 h-4" />
              </button>
              <button
                onClick={() => setZoom((z) => Math.min(3, z + 0.25))}
                className="p-1.5 rounded border border-slate-300 bg-white hover:bg-slate-100"
                title="Zoom in"
              >
                <ZoomIn className="w-4 h-4" />
              </button>
            </>
          )}
          {active && selectedExpense && (
            <button
              onClick={handleLink}
              disabled={linking}
              className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-emerald-600 text-white text-xs font-medium hover:bg-emerald-700 disabled:opacity-50"
            >
              <Link2 className="w-3.5 h-3.5" />
              {linking ? "Linking..." : `Link to ${selectedExpense.label}`}
            </button>
          )}
        </div>
      </div>

      <div className="flex-1 overflow-auto bg-slate-100 flex items-center justify-center p-4 min-h-[320px]">
        {!active ? (
          <p className="text-sm text-slate-500">No receipts found in this month's folder.</p>
        ) : isPdf ? (
          <iframe src={fileUrl} title={active.file_name} className="w-full h-[460px] bg-white rounded border" />
        ) : (
          <img
            src={fileUrl}
            alt={active.file_name}
            style={{ transform: `scale(${zoom})`, transformOrigin: "top center" }}
            className="max-w-full rounded shadow transition-transform"
          />
        )}
      </div>

      {active && (
        <div className="px-4 py-2 border-t border-slate-200 bg-slate-50 text-xs text-slate-600 flex justify-between">
          <span className="font-mono font-semibold">{active.voucher_code}</span>
          <span className="truncate max-w-[260px]">{active.file_name}</span>
        </div>
      )}

      <div className="p-2 border-t border-slate-200 bg-white flex gap-2 overflow-x-auto">
        {vouchers.map((v) => (
          <button
            key={v.id}
            onClick={() => {
              setActiveId(v.id);
              setZoom(1);
            }}
            className={`shrink-0 px-2.5 py-1.5 rounded-lg border text-xs flex items-center gap-1.5 ${
              active?.id === v.id
                ? "border-blue-600 bg-blue-50 text-blue-800 font-semibold"
                : "border-slate-200 bg-slate-50 text-slate-700 hover:bg-slate-100"
            }`}
          >
            <FileText className="w-3.5 h-3.5" />
            <span>{v.voucher_code}</span>
          </button>
        ))}
      </div>
    </div>
  );
};
