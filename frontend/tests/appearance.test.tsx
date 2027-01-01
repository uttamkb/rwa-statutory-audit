// @vitest-environment jsdom
import React from "react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { App } from "../src/App";
import { AuditApiClient } from "../src/api/client";

beforeEach(() => {
  const values = new Map<string, string>();
  Object.defineProperty(window, "localStorage", {
    configurable: true,
    value: {
      getItem: (key: string) => values.get(key) ?? null,
      setItem: (key: string, value: string) => values.set(key, value),
      removeItem: (key: string) => values.delete(key),
    },
  });
  sessionStorage.clear();
  document.cookie = "rwa_audit_appearance=; Max-Age=0; Path=/; SameSite=Strict";
  vi.spyOn(AuditApiClient.prototype, "listWorkspaces").mockResolvedValue({ workspaces: [] });
});

afterEach(() => {
  cleanup();
  document.documentElement.removeAttribute("data-theme");
  vi.restoreAllMocks();
});

describe("appearance", () => {
  it("switches appearance and restores it when the application is reopened", async () => {
    const app = render(<App />);
    expect((await screen.findByRole("button", { name: "Light appearance" })).getAttribute("aria-pressed")).toBe("true");
    fireEvent.click(screen.getByRole("button", { name: "Dark appearance" }));
    await waitFor(() => expect(document.documentElement.dataset.theme).toBe("dark"));
    expect(screen.getByRole("button", { name: "Dark appearance" }).getAttribute("aria-pressed")).toBe("true");
    app.unmount();
    render(<App />);
    expect((await screen.findByRole("button", { name: "Dark appearance" })).getAttribute("aria-pressed")).toBe("true");
    fireEvent.click(screen.getByRole("button", { name: "Light appearance" }));
    await waitFor(() => expect(document.documentElement.dataset.theme).toBe("light"));
  });

  it("falls back to light for an unsupported saved appearance", async () => {
    localStorage.setItem("appearance", '"unknown"');
    render(<App />);
    expect((await screen.findByRole("button", { name: "Light appearance" })).getAttribute("aria-pressed")).toBe("true");
    expect(document.documentElement.dataset.theme).toBe("light");
  });

  it("restores the appearance when origin-specific storage is unavailable after a port change", async () => {
    const app = render(<App />);
    fireEvent.click(await screen.findByRole("button", { name: "Dark appearance" }));
    app.unmount();
    localStorage.removeItem("appearance");
    render(<App />);
    expect((await screen.findByRole("button", { name: "Dark appearance" })).getAttribute("aria-pressed")).toBe("true");
  });

  it("warns when the browser refuses to save the preference across restarts", async () => {
    vi.spyOn(document, "cookie", "set").mockImplementation(() => {});
    vi.spyOn(console, "warn").mockImplementation(() => {});
    render(<App />);
    fireEvent.click(await screen.findByRole("button", { name: "Dark appearance" }));
    expect((await screen.findByRole("alert")).textContent).toContain("Could not remember appearance");
    expect(document.documentElement.dataset.theme).toBe("dark");
  });
});
