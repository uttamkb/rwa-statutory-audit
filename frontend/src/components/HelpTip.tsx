import React, { useEffect, useId, useRef, useState } from "react";
import { HelpCircle } from "lucide-react";

interface HelpTipProps {
  /** Concise plain-English explanation shown in the tooltip popover. */
  text: string;
  /** Accessible label describing what this help icon explains. */
  label?: string;
  /** Preferred horizontal alignment relative to the icon. */
  align?: "left" | "center" | "right";
  /** Preferred vertical placement relative to the icon. */
  side?: "top" | "bottom";
  /** Optional tone for dark header surfaces vs light cards. */
  tone?: "light" | "dark";
}

/**
 * Accessible, keyboard- and pointer-friendly contextual help tooltip.
 * Opens on hover, focus, or click; closes on Escape or outside click.
 */
export const HelpTip: React.FC<HelpTipProps> = ({
  text,
  label = "More information",
  align = "center",
  side = "top",
  tone = "light",
}) => {
  const [open, setOpen] = useState(false);
  const [pinned, setPinned] = useState(false);
  const id = useId();
  const rootRef = useRef<HTMLSpanElement>(null);

  useEffect(() => {
    if (!open) return;
    function onDocPointerDown(e: MouseEvent) {
      if (rootRef.current && !rootRef.current.contains(e.target as Node)) {
        setOpen(false);
        setPinned(false);
      }
    }
    function onKeyDown(e: KeyboardEvent) {
      if (e.key === "Escape") {
        setOpen(false);
        setPinned(false);
      }
    }
    document.addEventListener("mousedown", onDocPointerDown);
    document.addEventListener("keydown", onKeyDown);
    return () => {
      document.removeEventListener("mousedown", onDocPointerDown);
      document.removeEventListener("keydown", onKeyDown);
    };
  }, [open]);

  const alignClasses =
    align === "left"
      ? "left-0"
      : align === "right"
      ? "right-0"
      : "left-1/2 -translate-x-1/2";

  const sideClasses = side === "bottom" ? "top-full mt-2" : "bottom-full mb-2";

  return (
    <span
      ref={rootRef}
      className="relative inline-flex items-center align-middle"
      onMouseEnter={() => setOpen(true)}
      onMouseLeave={() => {
        if (!pinned) setOpen(false);
      }}
    >
      <button
        type="button"
        aria-label={label}
        aria-expanded={open}
        aria-describedby={open ? id : undefined}
        onFocus={() => setOpen(true)}
        onBlur={() => {
          if (!pinned) setOpen(false);
        }}
        onClick={(e) => {
          e.preventDefault();
          e.stopPropagation();
          setPinned((prev) => {
            const next = !prev;
            setOpen(next);
            return next;
          });
        }}
        className={`inline-flex h-6 w-6 items-center justify-center rounded-full transition-colors duration-150 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-blue-600 ${
          tone === "dark"
            ? "text-slate-300 hover:bg-slate-800 hover:text-white"
            : "text-slate-500 hover:bg-slate-200/70 hover:text-slate-900"
        }`}
      >
        <HelpCircle className="w-3.5 h-3.5" aria-hidden="true" />
      </button>

      {open && (
        <span
          id={id}
          role="tooltip"
          className={`absolute z-50 ${sideClasses} ${alignClasses} w-64 max-w-[80vw] rounded-lg bg-slate-900 text-slate-50 border border-slate-700 px-3 py-2 text-xs font-normal leading-relaxed shadow-lg text-left pointer-events-auto whitespace-normal`}
        >
          {text}
        </span>
      )}
    </span>
  );
};
