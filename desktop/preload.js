const { contextBridge, ipcRenderer } = require("electron");

contextBridge.exposeInMainWorld("desktopBridge", {
  getApiBaseUrl: () => ipcRenderer.sendSync("get-api-base-url"),
  pickFolder: () => ipcRenderer.invoke("pick-folder"),
  openPath: (targetPath) => ipcRenderer.invoke("open-path", targetPath),
});
