import { describe, expect, it } from "vitest";
import fs from "node:fs";
import { startQaServer } from "../qa/runtime";

describe("synthetic QA sidecar", () => {
  it("isolates concurrent servers and removes their app data after shutdown", async () => {
    const first = await startQaServer();
    try {
      const second = await startQaServer();
      try {
        expect(first.baseURL).not.toBe(second.baseURL);
        expect(first.dataDir).not.toBe(second.dataDir);
        expect((await fetch(`${first.baseURL}/health`)).ok).toBe(true);
        expect((await fetch(`${second.baseURL}/health`)).ok).toBe(true);
      } finally {
        await second.close();
      }
      expect(fs.existsSync(second.dataDir)).toBe(false);
    } finally {
      await first.close();
    }
    expect(fs.existsSync(first.dataDir)).toBe(false);
  }, 30_000);

  it("reports an unavailable Python executable instead of reusing another server", async () => {
    await expect(startQaServer({ python: "/nonexistent/rwa-qa-python" })).rejects.toThrow();
  });
});
