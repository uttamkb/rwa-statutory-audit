import React, { useEffect, useRef, useState } from "react";
import type {
  PDFDocumentLoadingTask,
  PDFDocumentProxy,
  RenderTask,
} from "pdfjs-dist";
import pdfWorkerUrl from "pdfjs-dist/build/pdf.worker.min.mjs?url";
import {
  ChevronLeft,
  ChevronRight,
  Maximize2,
  Minimize2,
  RotateCw,
  Search,
  ZoomIn,
  ZoomOut,
} from "lucide-react";
import { lensSource } from "../lib/lens";

type InspectorMode = "inline" | "window";

interface Props {
  fileUrl: string;
  fileType: string;
  filePath?: string;
  mode: InspectorMode;
  onModeChange: (mode: InspectorMode) => void;
  pinned?: React.ReactNode;
  onPrev?: () => void;
  onNext?: () => void;
  fileErrorHint?: string;
}

interface LensState {
  x: number;
  y: number;
  sourceX: number;
  sourceY: number;
  width: number;
  height: number;
  sourceUrl: string;
}

function displayError(error: unknown): string {
  return error instanceof Error ? error.message : "The file could not be opened.";
}

export const ReceiptInspector: React.FC<Props> = ({
  fileUrl,
  fileType,
  filePath,
  mode,
  onModeChange,
  pinned,
  onPrev,
  onNext,
  fileErrorHint,
}) => {
  const [zoomPct, setZoomPct] = useState(100);
  const [rotation, setRotation] = useState<0 | 90 | 180 | 270>(0);
  const [magnifierOn, setMagnifierOn] = useState(false);
  const [lens, setLens] = useState<LensState | null>(null);
  const [pdf, setPdf] = useState<PDFDocumentProxy | null>(null);
  const [pageNo, setPageNo] = useState(1);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");
  const [passwordPrompt, setPasswordPrompt] = useState<"needed" | "incorrect" | null>(null);
  const [password, setPassword] = useState("");
  const passwordCallbackRef = useRef<((password: string) => void) | null>(null);
  const loadingTaskRef = useRef<PDFDocumentLoadingTask | null>(null);
  const passwordCancelledRef = useRef(false);
  const imageRef = useRef<HTMLImageElement>(null);
  const canvasRef = useRef<HTMLCanvasElement>(null);
  const stageRef = useRef<HTMLDivElement>(null);
  const isPdf = fileType.toLowerCase() === "pdf";
  const canOpenSystem = Boolean(filePath && window.desktopBridge?.openPath);

  useEffect(() => {
    setZoomPct(100);
    setRotation(0);
    setMagnifierOn(false);
    setLens(null);
    setPageNo(1);
    setPdf(null);
    setPassword("");
    setPasswordPrompt(null);
    passwordCallbackRef.current = null;
    passwordCancelledRef.current = false;
    setError(fileErrorHint || "");
    if (!isPdf || fileErrorHint) return;

    let cancelled = false;
    let loadingTask: PDFDocumentLoadingTask | null = null;
    setLoading(true);
    import("pdfjs-dist")
      .then((pdfjs) => {
        if (cancelled) return;
        pdfjs.GlobalWorkerOptions.workerSrc = pdfWorkerUrl;
        loadingTask = pdfjs.getDocument(fileUrl);
        loadingTaskRef.current = loadingTask;
        loadingTask.onPassword = (updatePassword: (password: string) => void, reason: number) => {
          if (!cancelled) {
            passwordCallbackRef.current = updatePassword;
            setPassword("");
            setPasswordPrompt(reason === pdfjs.PasswordResponses.NEED_PASSWORD ? "needed" : "incorrect");
            setLoading(false);
          }
        };
        return loadingTask.promise;
      })
      .then((document) => {
        if (!cancelled && document) {
          setPdf(document);
          setLoading(false);
        }
      })
      .catch((loadError: unknown) => {
        if (cancelled || passwordCancelledRef.current) return;
        setError(`Unable to render PDF: ${displayError(loadError)}`);
        setLoading(false);
      });

    return () => {
      cancelled = true;
      passwordCallbackRef.current = null;
      loadingTaskRef.current = null;
      void loadingTask?.destroy().catch((destroyError: unknown) => {
        console.error("Could not stop the PDF loading task.", destroyError);
      });
    };
  }, [fileUrl, fileErrorHint, isPdf]);

  useEffect(() => {
    if (!pdf || !isPdf || error) return;
    let cancelled = false;
    let renderTask: RenderTask | null = null;
    setLoading(true);
    pdf
      .getPage(pageNo)
      .then((page) => {
        if (cancelled) return;
        const viewport = page.getViewport({ scale: 1 });
        const canvas = canvasRef.current;
        const context = canvas?.getContext("2d");
        if (!canvas || !context) {
          setError("This browser could not create a canvas to render the PDF.");
          setLoading(false);
          return;
        }
        canvas.width = viewport.width;
        canvas.height = viewport.height;
        renderTask = page.render({ canvasContext: context, viewport });
        return renderTask.promise;
      })
      .then(() => {
        if (!cancelled) setLoading(false);
      })
      .catch((renderError: unknown) => {
        if (cancelled) return;
        setError(`Unable to render PDF page ${pageNo}: ${displayError(renderError)}`);
        setLoading(false);
      });
    return () => {
      cancelled = true;
      renderTask?.cancel();
    };
  }, [pdf, pageNo, isPdf, error]);

  useEffect(() => {
    if (mode !== "window") return;
    function onKeyDown(event: KeyboardEvent) {
      if (event.key === "Escape") onModeChange("inline");
    }
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [mode, onModeChange]);

  function setZoom(delta: number) {
    setZoomPct((current) => Math.min(500, Math.max(50, current + delta)));
  }

  function stepPage(delta: number) {
    if (!pdf) return;
    setPageNo((current) => Math.min(pdf.numPages, Math.max(1, current + delta)));
  }

  function handlePointerMove(event: React.MouseEvent<HTMLElement>) {
    if (!magnifierOn) return;
    const element = isPdf ? canvasRef.current : imageRef.current;
    if (!element) return;
    const bounds = element.getBoundingClientRect();
    const source = lensSource(
      { x: event.clientX - bounds.left, y: event.clientY - bounds.top },
      { w: bounds.width, h: bounds.height },
      rotation
    );
    const image = imageRef.current;
    const canvas = canvasRef.current;
    const sourceUrl = isPdf ? canvas?.toDataURL() : fileUrl;
    const width = isPdf ? canvas?.width || 0 : image?.naturalWidth || 0;
    const height = isPdf ? canvas?.height || 0 : image?.naturalHeight || 0;
    if (!sourceUrl || !width || !height) return;
    setLens({
      x: event.clientX,
      y: event.clientY,
      sourceX: source.x,
      sourceY: source.y,
      width,
      height,
      sourceUrl,
    });
  }

  async function openInSystemViewer() {
    if (!filePath || !window.desktopBridge?.openPath) return;
    try {
      await window.desktopBridge.openPath(filePath);
    } catch (openError: unknown) {
      setError(`Could not open the file in the system viewer: ${displayError(openError)}`);
    }
  }

  const magnifierBackgroundSize = lens
    ? `${lens.width * 3}px ${lens.height * 3}px`
    : undefined;
  const content = (
    <div
      ref={stageRef}
      className={`relative flex min-h-[280px] flex-1 items-start justify-center overflow-auto bg-slate-100 p-4 ${
        mode === "window" ? "min-h-0" : ""
      }`}
      onMouseMove={handlePointerMove}
      onMouseLeave={() => setLens(null)}
    >
      {passwordPrompt ? (
        <form
          className="m-auto w-full max-w-sm space-y-3 rounded-lg border border-amber-300 bg-amber-50 p-5 text-sm text-amber-950"
          onSubmit={(event) => {
            event.preventDefault();
            const callback = passwordCallbackRef.current;
            if (!callback || !password) return;
            const value = password;
            passwordCallbackRef.current = null;
            setPassword("");
            setPasswordPrompt(null);
            setLoading(true);
            callback(value);
          }}
        >
          <p role="status">{passwordPrompt === "incorrect" ? "The PDF password was rejected. Try again." : "This PDF is password-protected."}</p>
          <label className="block font-semibold">
            PDF password
            <input type="password" autoComplete="off" value={password}
              onChange={(event) => setPassword(event.target.value)}
              className="mt-1 block w-full rounded border border-slate-400 bg-white px-3 py-2 text-slate-900" />
          </label>
          <div className="flex flex-wrap gap-2">
            <button type="submit" disabled={!password} className="inspector-button text-xs font-semibold">Unlock PDF</button>
            <button type="button" className="inspector-button text-xs" onClick={() => {
              passwordCancelledRef.current = true;
              passwordCallbackRef.current = null;
              setPassword("");
              setPasswordPrompt(null);
              setLoading(false);
              setError("Password entry cancelled. Open the PDF in the system viewer or select it again to retry.");
              void loadingTaskRef.current?.destroy().catch((destroyError: unknown) => {
                console.error("Could not stop the PDF loading task.", destroyError);
              });
            }}>Cancel</button>
          </div>
        </form>
      ) : error ? (
        <div role="alert" className="m-auto max-w-xl rounded-lg border border-rose-300 bg-rose-50 p-5 text-center text-sm text-rose-900">
          <p>{error}</p>
        </div>
      ) : isPdf ? (
        <canvas
          ref={canvasRef}
          aria-label={`PDF page ${pageNo}`}
          style={{
            width: `${zoomPct}%`,
            maxWidth: "none",
            transform: rotation ? `rotate(${rotation}deg)` : undefined,
            transformOrigin: "top center",
          }}
          className="rounded bg-white shadow"
        />
      ) : (
        <img
          ref={imageRef}
          src={fileUrl}
          alt={`Receipt image${filePath ? ` ${filePath.split(/[\\/]/).pop()}` : ""}`}
          onError={() => setError("Unable to render this image file.")}
          style={{
            width: `${zoomPct}%`,
            maxWidth: "none",
            transform: rotation ? `rotate(${rotation}deg)` : undefined,
            transformOrigin: "top center",
          }}
          className="rounded bg-white shadow"
        />
      )}
      {loading && !error && (
        <div role="status" className="absolute left-1/2 top-5 -translate-x-1/2 rounded bg-white/90 px-3 py-1 text-xs text-slate-700 shadow">
          Loading…
        </div>
      )}
      {magnifierOn && lens && (
        <div
          aria-hidden="true"
          data-testid="receipt-magnifier-lens"
          style={{
            position: "fixed",
            left: lens.x - 110,
            top: lens.y - 110,
            width: 220,
            height: 220,
            pointerEvents: "none",
            backgroundImage: `url("${lens.sourceUrl}")`,
            backgroundRepeat: "no-repeat",
            backgroundSize: magnifierBackgroundSize,
            backgroundPosition: `${110 - lens.sourceX * lens.width * 3}px ${110 - lens.sourceY * lens.height * 3}px`,
          }}
          className="z-50 rounded-full border-4 border-blue-700 bg-white shadow-2xl"
        />
      )}
    </div>
  );

  return (
    <section
      aria-label="Receipt inspector"
      role={mode === "window" ? "dialog" : undefined}
      aria-modal={mode === "window" ? true : undefined}
      tabIndex={0}
      onKeyDown={(event) => {
        if (event.target instanceof HTMLInputElement) return;
        if (event.key === "[" && onPrev) onPrev();
        if (event.key === "]" && onNext) onNext();
        if (zoomPct === 100 && event.key === "ArrowLeft" && onPrev) onPrev();
        if (zoomPct === 100 && event.key === "ArrowRight" && onNext) onNext();
      }}
      className={
        mode === "window"
          ? "fixed inset-0 z-[100] flex flex-col bg-white"
          : "flex h-full min-h-[320px] flex-col overflow-hidden"
      }
    >
      {mode === "window" && pinned && (
        <div className="shrink-0 border-b border-slate-300 bg-white p-3">{pinned}</div>
      )}
      <header className="flex shrink-0 flex-wrap items-center gap-1.5 border-b border-slate-200 bg-slate-50 px-3 py-2">
        <button type="button" aria-label="Zoom out receipt" onClick={() => setZoom(-25)} className="inspector-button">
          <ZoomOut className="h-4 w-4" aria-hidden="true" />
        </button>
        <span aria-live="polite" className="w-12 text-center text-xs tabular-nums">{zoomPct}%</span>
        <button type="button" aria-label="Zoom in receipt" onClick={() => setZoom(25)} className="inspector-button">
          <ZoomIn className="h-4 w-4" aria-hidden="true" />
        </button>
        <button type="button" aria-label="Fit receipt to width" onClick={() => setZoomPct(100)} className="inspector-button text-xs">
          Fit width
        </button>
        <button type="button" aria-label="Rotate receipt 90 degrees" onClick={() => setRotation((current) => ((current + 90) % 360) as 0 | 90 | 180 | 270)} className="inspector-button">
          <RotateCw className="h-4 w-4" aria-hidden="true" />
        </button>
        <button
          type="button"
          aria-label="Magnifier"
          aria-pressed={magnifierOn}
          onClick={() => {
            setMagnifierOn((current) => !current);
            setLens(null);
          }}
          className={`inspector-button ${magnifierOn ? "border-blue-700 bg-blue-700 text-white" : ""}`}
        >
          <Search className="h-4 w-4" aria-hidden="true" />
        </button>
        {isPdf && pdf && (
          <div className="inline-flex items-center gap-1 text-xs">
            <button type="button" aria-label="Previous PDF page" onClick={() => stepPage(-1)} disabled={pageNo <= 1} className="inspector-button">
              <ChevronLeft className="h-4 w-4" aria-hidden="true" />
            </button>
            <span>Page {pageNo} of {pdf.numPages}</span>
            <button type="button" aria-label="Next PDF page" onClick={() => stepPage(1)} disabled={pageNo >= pdf.numPages} className="inspector-button">
              <ChevronRight className="h-4 w-4" aria-hidden="true" />
            </button>
          </div>
        )}
        {canOpenSystem && (
          <button type="button" onClick={openInSystemViewer} className="inspector-button text-xs">
            Open in System Viewer
          </button>
        )}
        <button
          type="button"
          aria-label={mode === "window" ? "Close full window" : "Open in full window"}
          onClick={() => onModeChange(mode === "window" ? "inline" : "window")}
          className="inspector-button ml-auto"
        >
          {mode === "window" ? <Minimize2 className="h-4 w-4" aria-hidden="true" /> : <Maximize2 className="h-4 w-4" aria-hidden="true" />}
        </button>
      </header>
      {content}
      <style>{`.inspector-button{display:inline-flex;align-items:center;justify-content:center;gap:.35rem;min-height:2rem;min-width:2rem;border:1px solid #cbd5e1;border-radius:.375rem;background:#fff;color:#334155;padding:.375rem .5rem}.inspector-button:hover:not(:disabled){background:#f1f5f9}.inspector-button:disabled{opacity:.45}`}</style>
    </section>
  );
};
