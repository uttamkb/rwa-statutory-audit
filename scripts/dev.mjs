import { spawn } from "node:child_process";
import { existsSync } from "node:fs";
import { createServer } from "node:net";
import { homedir } from "node:os";
import { join, resolve } from "node:path";
import { fileURLToPath } from "node:url";
import { setTimeout as delay } from "node:timers/promises";

const root = fileURLToPath(new URL("../", import.meta.url));
const url = "http://127.0.0.1:5173";
const dataDir = resolve(process.env.RWA_DEV_DATA_DIR || join(homedir(), ".rwa_audit-dev"));
const children = [];
let stopping = false;
let shutdown;

function stop(code) {
  if (shutdown) return shutdown;
  stopping = true;
  process.exitCode = code;
  shutdown = Promise.all(children.map(async ({ child, closed }) => {
    child.stdin?.destroy();
    if (child.exitCode === null && child.signalCode === null) child.kill("SIGTERM");
    const timer = setTimeout(() => child.kill("SIGKILL"), 5_000);
    timer.unref();
    await closed;
    clearTimeout(timer);
  }));
  return shutdown;
}

function fail(error) {
  if (stopping) return;
  console.error(`Development preview failed: ${error.message}`);
  void stop(1);
}

function start(name, command, args, cwd) {
  console.log(`Starting ${name}...`);
  const child = spawn(command, args, {
    cwd,
    env: { ...process.env, PYTHONPATH: join(root, "backend") },
    stdio: ["pipe", "pipe", "pipe"],
    windowsHide: true,
  });
  const closed = new Promise((resolveClosed) => child.once("close", (code, signal) => {
    if (!stopping) fail(new Error(`${name} stopped (${signal || `exit ${code}`}). See its output above.`));
    resolveClosed();
  }));
  children.push({ child, closed });
  child.on("error", (error) => fail(new Error(`Could not start ${name}: ${error.message}`)));
  child.stdin.on("error", (error) => {
    if (!stopping) fail(new Error(`${name} input pipe failed: ${error.message}`));
  });
  child.stdout.on("data", (chunk) => process.stdout.write(chunk));
  child.stderr.on("data", (chunk) => process.stderr.write(chunk));
  return child;
}

async function checkPort(port) {
  const server = createServer();
  await new Promise((resolvePort, reject) => {
    server.once("error", (error) => reject(new Error(
      error.code === "EADDRINUSE"
        ? `Port ${port} is already in use. Close the other development server and try again; it was not stopped.`
        : `Could not check port ${port}: ${error.message}`,
    )));
    server.listen(port, "127.0.0.1", () => server.close(resolvePort));
  });
}

async function waitFor(address, started = () => true) {
  const deadline = Date.now() + 30_000;
  let lastError = "Server has not signalled readiness.";
  while (!stopping && Date.now() < deadline) {
    if (started()) {
      try {
        const response = await fetch(address, { signal: AbortSignal.timeout(1_000) });
        if (response.ok) return;
        lastError = `HTTP ${response.status}`;
      } catch (error) {
        lastError = error.message;
      }
    }
    await delay(100);
  }
  if (!stopping) throw new Error(`Timed out waiting for ${address}: ${lastError}`);
}

async function main() {
  if (process.argv.slice(2).some((arg) => arg !== "--no-open")) {
    throw new Error("Usage: node scripts/dev.mjs [--no-open]");
  }
  const python = process.platform === "win32"
    ? join(root, "backend", ".venv", "Scripts", "python.exe")
    : join(root, "backend", ".venv", "bin", "python");
  const vite = join(root, "frontend", "node_modules", "vite", "bin", "vite.js");
  if (!existsSync(python)) throw new Error("Backend virtualenv is missing. Complete the backend development setup first.");
  if (!existsSync(vite)) throw new Error("Frontend dependencies are missing. Run npm --prefix frontend install first.");
  await Promise.all([checkPort(8000), checkPort(5173)]);
  if (stopping) return;
  console.log(`Separate development data: ${dataDir}`);
  console.log("Use synthetic files or copied workspaces. Press Ctrl+C to stop both services.");
  let backendOutput = "";
  const backend = start("backend", python, [
    "-m", "rwa_audit.api.entry", "--port", "8000", "--data-dir", dataDir, "--exit-with-parent",
  ], root);
  backend.stdout.on("data", (chunk) => { backendOutput += chunk; });
  await waitFor("http://127.0.0.1:8000/health", () => backendOutput.includes("READY:8000"));
  if (stopping) return;
  start("live UI", process.execPath, [vite, "--host", "127.0.0.1", "--port", "5173", "--strictPort"], join(root, "frontend"));
  await waitFor(url);
  if (stopping) return;
  console.log(`Ready: ${url}\nFrontend edits refresh automatically. No installer build needed.`);
  if (!process.argv.includes("--no-open")) {
    const command = process.platform === "darwin" ? "open" : process.platform === "win32" ? "rundll32.exe" : "xdg-open";
    const args = process.platform === "win32" ? ["url.dll,FileProtocolHandler", url] : [url];
    const browser = spawn(command, args, { stdio: "ignore", windowsHide: true });
    browser.on("error", (error) => console.error(`Could not open the browser: ${error.message}. Open ${url} manually.`));
    browser.on("exit", (code) => {
      if (code !== 0) console.error(`Browser opener exited with ${code}. Open ${url} manually.`);
    });
  }
}

process.on("SIGINT", () => { void stop(0); });
process.on("SIGTERM", () => { void stop(0); });
main().catch(fail);
