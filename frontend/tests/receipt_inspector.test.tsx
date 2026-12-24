// @vitest-environment jsdom
import React from "react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { act, cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { ReceiptInspector } from "../src/components/ReceiptInspector";

const pdfjs = vi.hoisted(() => ({ getDocument: vi.fn() }));

vi.mock("pdfjs-dist", () => ({
  getDocument: pdfjs.getDocument,
  GlobalWorkerOptions: { workerSrc: "" },
  PasswordResponses: { NEED_PASSWORD: 1, INCORRECT_PASSWORD: 2 },
}));

afterEach(() => {
  cleanup();
  vi.clearAllMocks();
  delete window.desktopBridge;
});

function renderInspector(fileType: string, filePath?: string) {
  return render(
    <ReceiptInspector
      fileUrl="http://127.0.0.1:8000/receipt"
      fileType={fileType}
      filePath={filePath}
      mode="inline"
      onModeChange={() => {}}
    />
  );
}

describe("ReceiptInspector", () => {
  it("allows retrying a protected PDF password and cancelling the prompt", async () => {
    const task: {
      promise: Promise<never>;
      destroy: () => Promise<void>;
      onPassword?: (update: (password: string) => void, reason: number) => void;
    } = { promise: new Promise(() => {}), destroy: vi.fn().mockResolvedValue(undefined) };
    pdfjs.getDocument.mockReturnValue(task);
    renderInspector("pdf");
    await waitFor(() => expect(task.onPassword).toBeTypeOf("function"));
    const update = (password: string) => {
      if (password === "wrong") task.onPassword?.(update, 2);
    };
    act(() => task.onPassword?.(update, 1));
    const password = await screen.findByLabelText("PDF password");
    fireEvent.change(password, { target: { value: "wrong" } });
    fireEvent.click(screen.getByRole("button", { name: "Unlock PDF" }));
    expect(await screen.findByText(/password was rejected/i)).toBeTruthy();
    expect((screen.getByLabelText("PDF password") as HTMLInputElement).value).toBe("");
    fireEvent.click(screen.getByRole("button", { name: "Cancel" }));
    expect(screen.queryByLabelText("PDF password")).toBeNull();
    expect(screen.getByRole("alert").textContent).toMatch(/cancelled/i);
  });

  it("shows the common inspection controls for an image", () => {
    renderInspector("jpg");
    expect(screen.getByRole("button", { name: "Zoom out receipt" })).toBeTruthy();
    expect(screen.getByRole("button", { name: "Zoom in receipt" })).toBeTruthy();
    expect(screen.getByRole("button", { name: "Fit receipt to width" })).toBeTruthy();
    expect(screen.getByRole("button", { name: "Rotate receipt 90 degrees" })).toBeTruthy();
    expect(screen.getByRole("button", { name: "Magnifier" })).toBeTruthy();
    expect(screen.getByRole("button", { name: "Open in full window" })).toBeTruthy();
  });

  it("shows the same controls and a clear fallback when PDF rendering fails", async () => {
    pdfjs.getDocument.mockReturnValue({
      promise: Promise.reject(new Error("Invalid PDF")),
      destroy: vi.fn().mockResolvedValue(undefined),
    });
    Object.defineProperty(window, "desktopBridge", {
      configurable: true,
      value: { openPath: vi.fn().mockResolvedValue(undefined) },
    });

    renderInspector("pdf", "/workspace/bill.pdf");

    expect(screen.getByRole("button", { name: "Zoom in receipt" })).toBeTruthy();
    expect(screen.getByRole("button", { name: "Magnifier" })).toBeTruthy();
    expect(await screen.findByRole("alert")).toBeTruthy();
    expect(screen.getByRole("button", { name: "Open in System Viewer" })).toBeTruthy();
  });

  it("renders a magnifier after rotating an image and opens the source path externally", async () => {
    const openPath = vi.fn().mockResolvedValue(undefined);
    Object.defineProperty(window, "desktopBridge", {
      configurable: true,
      value: { openPath },
    });
    const { container } = renderInspector("png", "/workspace/receipt.png");
    const image = container.querySelector("img");
    expect(image).not.toBeNull();
    Object.defineProperties(image, {
      naturalWidth: { configurable: true, value: 300 },
      naturalHeight: { configurable: true, value: 200 },
    });
    image!.getBoundingClientRect = () =>
      ({
        left: 10,
        top: 20,
        width: 200,
        height: 100,
        right: 210,
        bottom: 120,
        x: 10,
        y: 20,
        toJSON: () => ({}),
      }) as DOMRect;

    fireEvent.click(screen.getByRole("button", { name: "Magnifier" }));
    fireEvent.click(screen.getByRole("button", { name: "Rotate receipt 90 degrees" }));
    fireEvent.mouseMove(image!, { clientX: 20, clientY: 30 });
    expect(await screen.findByTestId("receipt-magnifier-lens")).toBeTruthy();

    fireEvent.click(screen.getByRole("button", { name: "Open in System Viewer" }));
    await waitFor(() => expect(openPath).toHaveBeenCalledWith("/workspace/receipt.png"));
  });

  it("does not offer the system viewer without a desktop path bridge", () => {
    renderInspector("pdf", "/workspace/receipt.pdf");
    expect(screen.queryByRole("button", { name: "Open in System Viewer" })).toBeNull();
  });
});
