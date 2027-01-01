const { contextBridge, ipcRenderer } = require("electron");

contextBridge.exposeInMainWorld("setupBridge", {
  choose: (choice) => ipcRenderer.invoke("setup-choice", choice),
});
