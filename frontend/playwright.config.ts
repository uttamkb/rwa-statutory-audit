import { defineConfig } from "@playwright/test";

export default defineConfig({
  testDir: "./e2e",
  testIgnore: /electron-desktop\.spec\.ts/,
  timeout: 30_000,
  retries: 0,
  use: {
    headless: true,
    viewport: { width: 1360, height: 860 },
    trace: "retain-on-failure",
    screenshot: "only-on-failure",
  },
});
