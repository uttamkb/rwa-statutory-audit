// @vitest-environment jsdom
import React from "react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { StagingTray } from "../src/components/StagingTray";
import type { ExpenseCandidate } from "../src/lib/receiptMatch";

afterEach(cleanup);

const row = (id: number, amountPaise: number): ExpenseCandidate => ({
  id,
  vendor: `Vendor ${id}`,
  amountPaise,
  date: "2026-04-01",
  description: "Repair",
  label: `Vendor ${id} · expense`,
});

describe("StagingTray", () => {
  it("shows the staged count and exact total, then links each row to the active bill", async () => {
    const onLinkVoucher = vi.fn().mockResolvedValue(undefined);
    const onClear = vi.fn();
    render(
      <StagingTray
        rows={[row(1, 4_000_000), row(2, 6_000_000)]}
        activeVoucherId={42}
        onClear={onClear}
        onLinkVoucher={onLinkVoucher}
      />
    );

    expect(screen.getByText("2 rows · ₹1,00,000.00")).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: /Link bill to all/ }));
    await waitFor(() => expect(onLinkVoucher).toHaveBeenCalledTimes(2));
    expect(onLinkVoucher).toHaveBeenNthCalledWith(1, 42, expect.objectContaining({ id: 1 }));
    expect(onLinkVoucher).toHaveBeenNthCalledWith(2, 42, expect.objectContaining({ id: 2 }));
    expect(onClear).toHaveBeenCalledOnce();
  });

  it("reports how many rows linked when a later link fails", async () => {
    const onLinkVoucher = vi
      .fn()
      .mockResolvedValueOnce(undefined)
      .mockRejectedValueOnce(new Error("Permission denied"));
    render(
      <StagingTray
        rows={[row(1, 100), row(2, 200)]}
        activeVoucherId={7}
        onClear={() => {}}
        onLinkVoucher={onLinkVoucher}
      />
    );

    fireEvent.click(screen.getByRole("button", { name: /Link bill to all/ }));
    expect((await screen.findByRole("alert")).textContent).toContain(
      "Linked 1 of 2. Failed on Vendor 2 · expense: Permission denied"
    );
    expect(onLinkVoucher).toHaveBeenCalledTimes(2);
  });

  it("saves the link for a payment that only had the bill suggested", async () => {
    const onLinkVoucher = vi.fn().mockResolvedValue(undefined);
    render(
      <StagingTray
        rows={[{ ...row(1, 100), linkedVoucherId: 7 }, row(2, 200)]}
        activeVoucherId={7}
        onClear={() => {}}
        onLinkVoucher={onLinkVoucher}
      />
    );
    fireEvent.click(screen.getByRole("button", { name: /Link bill to all/ }));
    await waitFor(() => expect(onLinkVoucher).toHaveBeenCalledTimes(2));
  });

  it("shows staged payments and blocks replacing a different existing receipt", () => {
    const onLinkVoucher = vi.fn();
    render(
      <StagingTray
        rows={[{ ...row(1, 100), linkedVoucherId: 99 }, row(2, 200)]}
        activeVoucherId={7}
        onClear={() => {}}
        onLinkVoucher={onLinkVoucher}
      />
    );
    expect(screen.getByText(/Vendor 1.*2026-04-01/)).toBeTruthy();
    expect(screen.getByText(/already linked to another receipt/i)).toBeTruthy();
    expect((screen.getByRole("button", { name: /Link bill to all/ }) as HTMLButtonElement).disabled).toBe(true);
    expect(onLinkVoucher).not.toHaveBeenCalled();
  });
});
