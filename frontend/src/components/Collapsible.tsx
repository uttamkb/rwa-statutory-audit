import React from "react";
import { ChevronDown, ChevronRight } from "lucide-react";

interface Props {
  label: string;
  collapsed: boolean;
  onToggle: () => void;
  children: React.ReactNode;
  collapsedContent?: React.ReactNode;
  className?: string;
}

export const Collapsible: React.FC<Props> = ({
  label,
  collapsed,
  onToggle,
  children,
  collapsedContent,
  className = "",
}) => (
  <section className={className}>
    <button
      type="button"
      aria-label={`${collapsed ? "Expand" : "Collapse"} ${label}`}
      aria-expanded={!collapsed}
      onClick={onToggle}
      className="flex min-h-10 w-full items-center gap-2 rounded-t-xl px-3 text-left text-xs font-semibold text-slate-700 transition-colors duration-150 hover:bg-slate-100/80 hover:text-slate-900 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-inset focus-visible:ring-blue-600"
    >
      {collapsed ? (
        <ChevronRight className="h-4 w-4 shrink-0" aria-hidden="true" />
      ) : (
        <ChevronDown className="h-4 w-4 shrink-0" aria-hidden="true" />
      )}
      {!collapsed && <span>{label}</span>}
    </button>
    {collapsed ? collapsedContent : children}
  </section>
);
