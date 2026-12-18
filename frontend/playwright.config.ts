import { defineConfig } from "@playwright/test";
import path from "path";
import { fileURLToPath } from "url";

const currentDir = path.dirname(fileURLToPath(import.meta.url));
const repoRoot = path.resolve(currentDir, "..");
const pythonBin = path.join(repoRoot, "backend", ".venv", "bin", "python");
const staticDir = path.join(currentDir, "dist");
const e2eDataDir = path.join(repoRoot, "frontend", "test-results", "e2e-appdata");

export default defineConfig({
  testDir: "./e2e",
  testIgnore: /electron-desktop\.spec\.ts/,
  timeout: 30_000,
  retries: 0,
  use: {
    baseURL: "http://127.0.0.1:8765",
    headless: true,
    viewport: { width: 1360, height: 860 },
  },
  webServer: {
    command: `"${pythonBin}" -m rwa_audit.api.entry --port 8765 --data-dir "${e2eDataDir}" --static-dir "${staticDir}"`,
    env: {
      ...process.env,
      PYTHONPATH: path.join(repoRoot, "backend"),
    },
    url: "http://127.0.0.1:8765/health",
    reuseExistingServer: false,
    timeout: 15_000,
  },
});
