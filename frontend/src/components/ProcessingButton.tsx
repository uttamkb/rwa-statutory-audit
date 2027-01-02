import React, { useRef, useState } from "react";
import { Loader2 } from "lucide-react";

interface Props extends Omit<React.ButtonHTMLAttributes<HTMLButtonElement>, "onClick"> {
  busy?: boolean;
  pendingLabel?: string;
  onClick?: (event: React.MouseEvent<HTMLButtonElement>) => void | Promise<unknown>;
}

export const ProcessingButton = React.forwardRef<HTMLButtonElement, Props>(
  ({ busy = false, pendingLabel = "Processing...", onClick, disabled, className = "", children, type = "button", ...props }, ref) => {
    const [pending, setPending] = useState(false);
    const [error, setError] = useState("");
    const inFlight = useRef(false);
    const active = busy || pending;

    async function handleClick(event: React.MouseEvent<HTMLButtonElement>) {
      if (!onClick || inFlight.current || busy || disabled) return;
      inFlight.current = true;
      setPending(true);
      setError("");
      try {
        await onClick(event);
      } catch (reason) {
        setError(reason instanceof Error ? reason.message : "The action failed. Please try again.");
      } finally {
        inFlight.current = false;
        setPending(false);
      }
    }

    return (
      <>
        <button
          {...props}
          ref={ref}
          type={type}
          className={`processing-button ${className}`}
          disabled={disabled || active}
          aria-busy={active}
          aria-label={active ? pendingLabel : props["aria-label"]}
          onClick={onClick ? handleClick : undefined}
        >
          {active ? (
            <span className="inline-flex items-center justify-center gap-1.5">
              <Loader2 className="processing-spinner h-4 w-4 shrink-0" aria-hidden="true" />
              {pendingLabel}
            </span>
          ) : children}
        </button>
        {active && <span role="status" className="sr-only">{pendingLabel}</span>}
        {error && <span role="alert" className="text-xs text-rose-800">{error}</span>}
      </>
    );
  },
);

ProcessingButton.displayName = "ProcessingButton";
