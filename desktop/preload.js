const { contextBridge, ipcRenderer } = require("electron");

contextBridge.exposeInMainWorld("desktopBridge", {
  getApiBaseUrl: () => ipcRenderer.sendSync("get-api-base-url"),
  pickFolder: () => ipcRenderer.invoke("pick-folder"),
  pickFiles: (options) => ipcRenderer.invoke("pick-files", options || {}),
  openPath: (targetPath) => ipcRenderer.invoke("open-path", targetPath),
  openGoogleCloudConsole: () => ipcRenderer.invoke("open-google-cloud-console"),
});
