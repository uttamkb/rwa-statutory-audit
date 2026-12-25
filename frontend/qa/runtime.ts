import { spawn } from "node:child_process";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import { fileURLToPath } from "node:url";

const root = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "../..");

export function qaPython(): string {
  if (process.env.RWA_QA_PYTHON) return process.env.RWA_QA_PYTHON;
  const local = process.platform === "win32"
    ? path.join(root, "backend", ".venv", "Scripts", "python.exe")
    : path.join(root, "backend", ".venv", "bin", "python");
  return fs.existsSync(local) ? local : process.platform === "win32" ? "python" : "python3";
}

export async function startQaServer(options: { python?: string; env?: Record<string, string> } = {}) {
  const dataDir = fs.mkdtempSync(path.join(os.tmpdir(), "rwa-qa-appdata-"));
  const child = spawn(options.python ?? qaPython(), [
    path.join(root, "frontend", "qa", "server.py"), "--data-dir", dataDir,
    "--static-dir", path.join(root, "frontend", "dist"),
  ], {
    cwd: root,
    env: { ...process.env, ...(options.env ?? {}), PYTHONPATH: path.join(root, "backend") },
    stdio: ["ignore", "pipe", "pipe"],
  });
  let output = "";
  let spawnError: Error | undefined;
  child.stdout.on("data", (chunk: Buffer) => { output += chunk.toString(); });
  child.stderr.on("data", (chunk: Buffer) => { output += chunk.toString(); });
  child.on("error", (error) => { spawnError = error; });
  let exited = false;
  const closed = new Promise<void>((resolve) => child.once("close", () => {
    exited = true;
    resolve();
  }));
  const close = async () => {
    if (!exited && child.pid) child.kill();
    await closed;
    fs.rmSync(dataDir, { recursive: true, force: true });
  };

  try {
    const deadline = Date.now() + 30_000;
    let lastError = "";
    while (Date.now() < deadline) {
      if (spawnError) throw spawnError;
      if (exited) throw new Error(`QA sidecar exited before readiness: ${output}`);
      const match = output.match(/READY:(\d+)/);
      if (match) {
        const baseURL = `http://127.0.0.1:${match[1]}`;
        try {
          const response = await fetch(`${baseURL}/health`, { signal: AbortSignal.timeout(1_000) });
          if (response.ok) return { baseURL, dataDir, close };
          lastError = `health returned ${response.status}`;
        } catch (error) {
          lastError = String(error);
        }
      }
      await new Promise((resolve) => setTimeout(resolve, 100));
    }
    throw new Error(`QA sidecar readiness timed out: ${lastError}\n${output}`);
  } catch (error) {
    await close();
    throw error;
  }
}
