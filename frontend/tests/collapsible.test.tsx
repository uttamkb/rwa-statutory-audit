// @vitest-environment jsdom
import React, { useState } from "react";
import { afterEach, beforeEach, describe, expect, it } from "vitest";
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { Collapsible } from "../src/components/Collapsible";
import { useUiPref } from "../src/lib/useUiPref";

let preferenceStore: Map<string, string>;

beforeEach(() => {
  preferenceStore = new Map();
  Object.defineProperty(window, "localStorage", {
    configurable: true,
    value: {
      getItem: (key: string) => preferenceStore.get(key) ?? null,
      setItem: (key: string, value: string) => preferenceStore.set(key, value),
      removeItem: (key: string) => preferenceStore.delete(key),
      clear: () => preferenceStore.clear(),
    },
  });
});

afterEach(() => {
  cleanup();
});

describe("Collapsible", () => {
  it("hides children when collapsed and reports expanded state accessibly", () => {
    function Harness() {
      const [collapsed, setCollapsed] = useState(false);
      return (
        <Collapsible
          label="Receipt list"
          collapsed={collapsed}
          onToggle={() => setCollapsed((value) => !value)}
        >
          <div>Receipt thumbnails</div>
        </Collapsible>
      );
    }

    render(<Harness />);
    expect(screen.getByText("Receipt thumbnails")).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Collapse Receipt list" }));
    expect(screen.queryByText("Receipt thumbnails")).toBeNull();
    expect(screen.getByRole("button", { name: "Expand Receipt list" }).getAttribute("aria-expanded")).toBe(
      "false"
    );
  });

  it("persists UI preference state across remounts", () => {
    function Harness() {
      const [collapsed, setCollapsed] = useUiPref("test-rail-collapsed", false);
      return (
        <button type="button" onClick={() => setCollapsed(!collapsed)}>
          {collapsed ? "Collapsed" : "Expanded"}
        </button>
      );
    }

    const first = render(<Harness />);
    fireEvent.click(screen.getByRole("button"));
    expect(screen.getByText("Collapsed")).toBeTruthy();
    first.unmount();

    render(<Harness />);
    expect(screen.getByText("Collapsed")).toBeTruthy();
  });
});
