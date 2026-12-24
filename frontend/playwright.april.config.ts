import { defineConfig } from "@playwright/test";
import path from "path";
import { fileURLToPath } from "url";

// Runs the built UI against a COPY of a real workspace (APRIL_DATA_DIR). Never point this at live data.
const currentDir = path.dirname(fileURLToPath(import.meta.url));
const repoRoot = path.resolve(currentDir, "..");
const dataDir = process.env.APRIL_DATA_DIR!;

export default defineConfig({
  testDir: "./e2e-real",
  timeout: 60_000,
  use: { baseURL: "http://127.0.0.1:8766", headless: true, viewport: { width: 1360, height: 900 } },
  webServer: {
    command: `"${path.join(repoRoot, "backend", ".venv", "bin", "python")}" -m rwa_audit.api.entry --port 8766 --data-dir "${dataDir}" --static-dir "${path.join(currentDir, "dist")}"`,
    env: { ...process.env, PYTHONPATH: path.join(repoRoot, "backend") },
    url: "http://127.0.0.1:8766/health",
    reuseExistingServer: false,
    timeout: 20_000,
  },
});
