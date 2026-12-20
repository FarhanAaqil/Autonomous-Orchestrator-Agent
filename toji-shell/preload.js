'use strict';
const {contextBridge,ipcRenderer} = require('electron');
if (process.isMainFrame) {
  contextBridge.exposeInMainWorld('tojiDesktop', {
    authorize: url => ipcRenderer.invoke('provider:authorize',url),
    cancel: () => ipcRenderer.send('provider:cancel')
  });
}
