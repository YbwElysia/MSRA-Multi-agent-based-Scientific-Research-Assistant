const { contextBridge } = require('electron')

contextBridge.exposeInMainWorld('dianzianli', {
  platform: process.platform,
})
