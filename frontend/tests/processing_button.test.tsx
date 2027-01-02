// @vitest-environment jsdom
import React from "react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { ProcessingButton } from "../src/components/ProcessingButton";

afterEach(cleanup);

describe("ProcessingButton", () => {
  it("shows pending feedback immediately and blocks repeat clicks until the action settles", async () => {
    let finish!: () => void;
    const pending = new Promise<void>((resolve) => { finish = resolve; });
    const action = vi.fn(() => pending);
    render(<ProcessingButton onClick={action} pendingLabel="Reconciling all months...">Reconcile All</ProcessingButton>);
    fireEvent.click(screen.getByRole("button", { name: "Reconcile All" }));
    const button = screen.getByRole("button", { name: "Reconciling all months..." }) as HTMLButtonElement;
    expect(button.disabled).toBe(true);
    expect(button.getAttribute("aria-busy")).toBe("true");
    expect(screen.getByRole("status").textContent).toBe("Reconciling all months...");
    expect(button.querySelector(".processing-spinner")).toBeTruthy();
    fireEvent.click(button);
    expect(action).toHaveBeenCalledTimes(1);
    finish();
    await waitFor(() => expect((screen.getByRole("button", { name: "Reconcile All" }) as HTMLButtonElement).disabled).toBe(false));
  });

  it("reports a rejected action and restores the button for retry", async () => {
    render(<ProcessingButton onClick={async () => { throw new Error("Disk is full."); }} pendingLabel="Exporting...">Export</ProcessingButton>);
    fireEvent.click(screen.getByRole("button", { name: "Export" }));
    expect((await screen.findByRole("alert")).textContent).toBe("Disk is full.");
    expect((screen.getByRole("button", { name: "Export" }) as HTMLButtonElement).disabled).toBe(false);
  });

  it("shows a form's controlled pending state when submitted without clicking its button", async () => {
    let finish!: () => void;
    const pending = new Promise<void>((resolve) => { finish = resolve; });
    function Form() {
      const [busy, setBusy] = React.useState(false);
      return <form aria-label="Expense form" onSubmit={async (event) => {
        event.preventDefault();
        setBusy(true);
        await pending;
        setBusy(false);
      }}>
        <ProcessingButton type="submit" busy={busy} pendingLabel="Saving expense...">Save Expense</ProcessingButton>
      </form>;
    }
    render(<Form />);
    fireEvent.submit(screen.getByRole("form", { name: "Expense form" }));
    expect(screen.getByRole("button", { name: "Saving expense..." }).getAttribute("aria-busy")).toBe("true");
    expect(screen.getByRole("status").textContent).toBe("Saving expense...");
    finish();
    await waitFor(() => expect(screen.getByRole("button", { name: "Save Expense" }).getAttribute("aria-busy")).toBe("false"));
  });
});
