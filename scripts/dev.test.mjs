import { test } from "node:test";
import assert from "node:assert/strict";
import { spawn } from "node:child_process";
import { mkdtemp, rm, stat } from "node:fs/promises";
import { createServer } from "node:net";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { fileURLToPath } from "node:url";
import { setTimeout as delay } from "node:timers/promises";

const launcher = fileURLToPath(new URL("./dev.mjs", import.meta.url));

function launch(dataDir, useShell = false) {
  const shellLauncher = fileURLToPath(new URL("../dev.sh", import.meta.url));
  const child = spawn(useShell ? "bash" : process.execPath, [useShell ? shellLauncher : launcher, "--no-open"], {
    cwd: tmpdir(),
    env: { ...process.env, RWA_DEV_DATA_DIR: dataDir },
    stdio: ["ignore", "pipe", "pipe"],
  });
  let output = "";
  child.stdout.on("data", (chunk) => { output += chunk; });
  child.stderr.on("data", (chunk) => { output += chunk; });
  const closed = new Promise((resolve) => child.once("close", resolve));
  return { child, closed, output: () => output };
}

test("one command starts the live UI with isolated data and stops both services", { timeout: 45_000 }, async (t) => {
  const dataDir = await mkdtemp(join(tmpdir(), "rwa-dev-test-"));
  const app = launch(dataDir, process.platform !== "win32");
  t.after(async () => {
    if (app.child.exitCode === null) app.child.kill("SIGTERM");
    await app.closed;
    await rm(dataDir, { recursive: true, force: true });
  });
  const deadline = Date.now() + 30_000;
  while (!app.output().includes("Ready: http://127.0.0.1:5173") && Date.now() < deadline && app.child.exitCode === null) {
    await delay(100);
  }
  assert.match(app.output(), /Ready: http:\/\/127\.0\.0\.1:5173/);
  const health = await fetch("http://127.0.0.1:8000/health");
  assert.equal(health.status, 200);
  const ui = await fetch("http://127.0.0.1:5173/src/App.tsx");
  assert.equal(ui.status, 200);
  assert.match(await ui.text(), /MonthlyAudit/);
  assert.ok((await stat(join(dataDir, "rwa_audit.db"))).isFile());
  app.child.kill("SIGTERM");
  assert.equal(await app.closed, 0);
  for (const port of [8000, 5173]) {
    await assert.rejects(fetch(`http://127.0.0.1:${port}`, { signal: AbortSignal.timeout(1_000) }));
  }
});

for (const port of [8000, 5173]) test(`occupied port ${port} is reported without disturbing its existing server`, { timeout: 10_000 }, async (t) => {
  const dataDir = await mkdtemp(join(tmpdir(), "rwa-dev-port-test-"));
  const server = createServer();
  await new Promise((resolve, reject) => {
    server.once("error", reject);
    server.listen(port, "127.0.0.1", resolve);
  });
  t.after(async () => {
    await new Promise((resolve) => server.close(resolve));
    await rm(dataDir, { recursive: true, force: true });
  });
  const app = launch(dataDir);
  assert.equal(await app.closed, 1);
  assert.ok(app.output().includes(`Port ${port} is already in use`), app.output());
  assert.equal(server.listening, true);
});
