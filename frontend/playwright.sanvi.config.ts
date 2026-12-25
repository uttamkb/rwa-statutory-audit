import { defineConfig } from "@playwright/test";

// Desktop journeys on a temp COPY of a real society workspace (SANVI_AUDIT_SOURCE).
// Expected values live outside git in qa-private/sanvi/expected.json.
export default defineConfig({
  testDir: "./e2e-real/sanvi",
  testMatch: /\.spec\.ts$/,
  timeout: 600_000,
  expect: { timeout: 20_000 },
  retries: 0,
  workers: 1,
  reporter: [["list"], ["html", { outputFolder: "../qa-private/sanvi/report", open: "never" }]],
  outputDir: "../qa-private/sanvi/results",
  use: { screenshot: "only-on-failure", trace: "retain-on-failure" },
});
