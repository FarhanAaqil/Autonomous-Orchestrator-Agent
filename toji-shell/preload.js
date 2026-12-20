'use strict';
const {contextBridge,ipcRenderer} = require('electron');
if (process.isMainFrame) {
  contextBridge.exposeInMainWorld('tojiDesktop', {
    models: () => ipcRenderer.invoke('models:list'),
    authorize: url => ipcRenderer.invoke('provider:authorize',url),
    cancel: () => ipcRenderer.send('provider:cancel')
  });
}
