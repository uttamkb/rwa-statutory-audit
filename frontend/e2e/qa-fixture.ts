import { test as base, expect } from "@playwright/test";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import { startQaServer } from "../qa/runtime";

export const test = base.extend({
  baseURL: async ({}, use) => {
    const server = await startQaServer();
    const workspaceRoot = fs.mkdtempSync(path.join(os.tmpdir(), "rwa-qa-workspaces-"));
    const previous = { TMPDIR: process.env.TMPDIR, TEMP: process.env.TEMP, TMP: process.env.TMP };
    process.env.TMPDIR = workspaceRoot;
    process.env.TEMP = workspaceRoot;
    process.env.TMP = workspaceRoot;
    try {
      await use(server.baseURL);
    } finally {
      for (const [key, value] of Object.entries(previous)) {
        if (value === undefined) delete process.env[key];
        else process.env[key] = value;
      }
      try {
        await server.close();
      } finally {
        fs.rmSync(workspaceRoot, { recursive: true, force: true });
      }
    }
  },
});

export { expect };
