// ybw [2026-05-23]: 暴露窗口控制 API 到渲染进程，供自定义标题栏使用
const { contextBridge, ipcRenderer } = require('electron')

contextBridge.exposeInMainWorld('dianzianli', {
  platform: process.platform,
  // 窗口控制（无边框模式）
  winMinimize: () => ipcRenderer.send('win-minimize'),
  winMaximize: () => ipcRenderer.send('win-maximize'),
  winClose: () => ipcRenderer.send('win-close'),
  winIsMaximized: () => ipcRenderer.invoke('win-is-maximized'),
  openLocalFile: (filePath) => ipcRenderer.invoke('open-local-file', filePath),
})
