import { defineConfig } from "@playwright/test";

// Open desktop defects reproduced on synthetic data (expected failures until fixed).
export default defineConfig({
  testDir: "./e2e-defects",
  testMatch: /electron-known-defects\.spec\.ts/,
  timeout: 120_000,
  retries: 0,
  workers: 1,
  outputDir: "test-results/known-defects",
  use: { screenshot: "only-on-failure", trace: "retain-on-failure" },
});
