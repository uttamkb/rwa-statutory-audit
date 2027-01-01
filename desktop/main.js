const { app, BrowserWindow, dialog, ipcMain, shell } = require("electron");
const { spawn, spawnSync } = require("child_process");
const fs = require("fs");
const originalFs = require("original-fs");
const http = require("http");
const path = require("path");
const { getSetupStatus, saveSetupChoice } = require("./setup-state");

let sidecarProc = null;
let splashWin = null;
let apiBaseUrl = "http://127.0.0.1:8000";
let engineRestarts = 0;
let activeDataDir = null;
let starting = true;
const MAX_ENGINE_RESTARTS = 3;

function installationIdentity() {
  const appPath = app.getAppPath();
  const installFile = app.isPackaged ? appPath : path.join(appPath, "main.js");
  const info = (app.isPackaged ? originalFs : fs).statSync(installFile);
  return JSON.stringify([app.getVersion(), installFile, info.ino, info.birthtimeMs, info.mtimeMs, info.size]);
}

function chooseSetup(root, installation) {
  return new Promise((resolve) => {
    const win = new BrowserWindow({
      width: 660,
      height: 580,
      minWidth: 480,
      minHeight: 480,
      title: "RWA Statutory Audit — Setup",
      show: false,
      webPreferences: {
        preload: path.join(__dirname, "setup-preload.js"),
        contextIsolation: true,
        nodeIntegration: false,
        sandbox: true,
      },
    });
    let completed = false;
    ipcMain.handle("setup-choice", (event, choice) => {
      if (event.sender !== win.webContents) throw new Error("Invalid setup request.");
      if (choice === "cancel") {
        completed = true;
        resolve(null);
        win.close();
        return;
      }
      const directory = saveSetupChoice(root, installation, choice);
      completed = true;
      resolve(directory);
      win.close();
    });
    win.on("closed", () => {
      ipcMain.removeHandler("setup-choice");
      if (!completed) resolve(null);
    });
    win.webContents.setWindowOpenHandler(() => ({ action: "deny" }));
    win.webContents.on("will-navigate", (event) => event.preventDefault());
    win.once("ready-to-show", () => win.show());
    win.loadFile(path.join(__dirname, "setup.html")).catch((error) => {
      dialog.showErrorBox("Could not open setup", error.message);
      win.close();
    });
  });
}

function createSplashWindow() {
  splashWin = new BrowserWindow({
    width: 420,
    height: 220,
    frame: false,
    resizable: false,
    center: true,
    alwaysOnTop: true,
    backgroundColor: "#0f172a",
    webPreferences: { contextIsolation: true, nodeIntegration: false },
  });
  const html = `
    <html><body style="margin:0;height:100vh;display:flex;flex-direction:column;align-items:center;justify-content:center;background:#0f172a;color:#f8fafc;font-family:-apple-system,BlinkMacSystemFont,'Segoe UI',sans-serif;text-align:center;padding:24px;">
      <div style="font-size:18px;font-weight:700;margin-bottom:8px;">RWA Statutory Audit</div>
      <div style="font-size:13px;color:#93c5fd;">Starting offline audit engine...</div>
      <div style="font-size:11px;color:#94a3b8;margin-top:12px;">100% Local · Zero Cloud Uploads</div>
    </body></html>
  `;
  splashWin.loadURL(`data:text/html;charset=utf-8,${encodeURIComponent(html)}`);
}

function getStaticDir() {
  const resourcesRenderer = path.join(process.resourcesPath || "", "renderer");
  if (app.isPackaged && fs.existsSync(path.join(resourcesRenderer, "index.html"))) {
    return resourcesRenderer;
  }
  const devDir = path.join(__dirname, "..", "frontend", "dist");
  if (fs.existsSync(path.join(devDir, "index.html"))) return devDir;
  return "";
}

function getSidecarCommand(port) {
  const exeName = process.platform === "win32" ? "rwa-audit-backend.exe" : "rwa-audit-backend";
  const staticDir = getStaticDir();
  // --exit-with-parent: the engine stops when this process, and so its stdin pipe, goes away
  const baseArgs = ["--port", String(port), "--data-dir", activeDataDir, "--exit-with-parent"];
  if (staticDir) baseArgs.push("--static-dir", staticDir);

  const packagedBin = path.join(process.resourcesPath || "", "backend", exeName);
  if (app.isPackaged && fs.existsSync(packagedBin)) {
    return { cmd: packagedBin, args: baseArgs };
  }
  const localBin = path.join(__dirname, "resources", "backend", exeName);
  if (fs.existsSync(localBin)) {
    return { cmd: localBin, args: baseArgs };
  }
  const venvPy =
    process.platform === "win32"
      ? path.join(__dirname, "..", "backend", ".venv", "Scripts", "python.exe")
      : path.join(__dirname, "..", "backend", ".venv", "bin", "python");
  const fallbackPy = process.platform === "win32" ? "python" : "python3";
  return {
    cmd: fs.existsSync(venvPy) ? venvPy : fallbackPy,
    args: ["-m", "rwa_audit.api.entry", ...baseArgs],
  };
}

function waitForHealth(url, timeoutMs = 15000) {
  const start = Date.now();
  return new Promise((resolve, reject) => {
    function ping() {
      http
        .get(`${url}/health`, (res) => {
          if (res.statusCode === 200) {
            resolve();
          } else if (Date.now() - start > timeoutMs) {
            reject(new Error(`Health check returned ${res.statusCode}`));
          } else {
            setTimeout(ping, 200);
          }
        })
        .on("error", () => {
          if (Date.now() - start > timeoutMs) {
            reject(new Error("Timed out waiting for local audit engine"));
          } else {
            setTimeout(ping, 200);
          }
        });
    }
    ping();
  });
}

function startSidecar(port = 0) {
  return new Promise((resolve, reject) => {
    const { cmd, args } = getSidecarCommand(port);
    const proc = spawn(cmd, args, { stdio: ["pipe", "pipe", "pipe"] });
    sidecarProc = proc;
    proc.stdin.on("error", () => {});
    let resolved = false;

    sidecarProc.stdout.on("data", async (chunk) => {
      const text = chunk.toString();
      const match = text.match(/READY:(\d+)/);
      if (match && !resolved) {
        resolved = true;
        apiBaseUrl = `http://127.0.0.1:${match[1]}`;
        try {
          await waitForHealth(apiBaseUrl);
          resolve(apiBaseUrl);
        } catch (err) {
          reject(err);
        }
      }
    });

    sidecarProc.stderr.on("data", () => {
      // Drain stderr to prevent OS pipe buffer deadlock on large PDF runs
    });

    sidecarProc.on("error", (err) => {
      if (!resolved) reject(err);
    });

    sidecarProc.on("exit", (code) => {
      if (!resolved) reject(new Error(`Audit engine exited early with code ${code}`));
      // stopSidecar() clears sidecarProc first, so this is only true for an unexpected death
      else if (proc === sidecarProc) restartSidecar();
    });
  });
}

async function restartSidecar() {
  sidecarProc = null;
  try {
    if (engineRestarts >= MAX_ENGINE_RESTARTS) throw new Error("It stopped repeatedly.");
    engineRestarts += 1;
    // Same port, so the loaded page keeps its origin
    await startSidecar(Number(new URL(apiBaseUrl).port));
    for (const win of BrowserWindow.getAllWindows()) win.reload();
  } catch (err) {
    dialog.showErrorBox("The audit engine stopped", `${err.message} Quit and reopen the app.`);
    app.quit();
  }
}

function stopSidecar() {
  if (sidecarProc && !sidecarProc.killed) {
    if (process.platform === "win32" && sidecarProc.pid) {
      spawnSync("taskkill", ["/pid", String(sidecarProc.pid), "/T", "/F"], { windowsHide: true });
    } else {
      sidecarProc.kill("SIGTERM");
    }
    sidecarProc = null;
  }
}

function createWindow() {
  const win = new BrowserWindow({
    width: 1360,
    height: 860,
    title: "RWA Statutory Audit",
    webPreferences: {
      preload: path.join(__dirname, "preload.js"),
      contextIsolation: true,
      nodeIntegration: false,
    },
  });

  win.webContents.setWindowOpenHandler(() => ({ action: "deny" }));
  win.webContents.on("will-navigate", (event, url) => {
    if (new URL(url).origin !== new URL(apiBaseUrl).origin) event.preventDefault();
  });

  // Load UI same-origin from local FastAPI sidecar (avoids file:// Origin: null CORS issues)
  win.loadURL(apiBaseUrl);
}

ipcMain.on("get-api-base-url", (event) => {
  event.returnValue = apiBaseUrl;
});

ipcMain.handle("pick-folder", async () => {
  const res = await dialog.showOpenDialog({ properties: ["openDirectory"] });
  if (res.canceled || res.filePaths.length === 0) return null;
  return res.filePaths[0];
});

ipcMain.handle("pick-files", async (_event, options = {}) => {
  const props = ["openFile"];
  if (options.multi) props.push("multiSelections");
  const res = await dialog.showOpenDialog({
    properties: props,
    filters: Array.isArray(options.filters) ? options.filters : undefined,
  });
  if (res.canceled || res.filePaths.length === 0) return [];
  return res.filePaths;
});

ipcMain.handle("open-path", async (_event, targetPath) => {
  if (targetPath) await shell.openPath(targetPath);
});

ipcMain.handle("open-google-cloud-console", async () => {
  await shell.openExternal("https://console.cloud.google.com/");
});

async function launch() {
  try {
    const root = app.getPath("userData");
    const installation = installationIdentity();
    const setup = getSetupStatus(root, installation);
    activeDataDir = setup.needsChoice ? await chooseSetup(root, installation) : setup.dataDir;
    if (!activeDataDir) {
      app.quit();
      return;
    }
    createSplashWindow();
    await startSidecar();
    createWindow();
    starting = false;
    if (splashWin && !splashWin.isDestroyed()) {
      splashWin.close();
      splashWin = null;
    }
  } catch (err) {
    if (splashWin && !splashWin.isDestroyed()) {
      splashWin.close();
      splashWin = null;
    }
    dialog.showErrorBox("Failed to start RWA Statutory Audit Engine", String(err));
    app.quit();
  }
}

// Two engines must never write the same audit database
if (app.requestSingleInstanceLock()) {
  app.on("second-instance", () => {
    const [win] = BrowserWindow.getAllWindows();
    if (!win) return;
    if (win.isMinimized()) win.restore();
    win.focus();
  });
  app.whenReady().then(launch);
} else {
  app.quit();
}

app.on("before-quit", stopSidecar);
app.on("window-all-closed", () => {
  if (starting) return;
  stopSidecar();
  app.quit();
});
