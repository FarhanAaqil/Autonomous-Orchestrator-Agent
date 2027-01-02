'use strict';
const {handoff} = require('./handoff');
const { Tray, Menu, globalShortcut, ipcMain, app, BrowserWindow, dialog, shell, session } = require('electron');
const path = require('node:path');
const { createHash } = require('node:crypto');
const { accountExport, apiOrigin, healthy, internal, external } = require('./endpoint');
let window;
if (!app.requestSingleInstanceLock()) app.quit();
else {
  app.on('second-instance', () => {if (window) {if (window.isMinimized()) window.restore(); window.show(); window.focus();}});
  app.whenReady().then(async () => {
    let origin;
    try {origin = apiOrigin(process.env.TOJI_API_URL);}
    catch (error) {dialog.showErrorBox('Invalid backend address', error.message); app.quit(); return;}
    // Cookies normally span ports. Keep each configured backend in its own profile.
    const scope = createHash('sha256').update(origin).digest('hex');
    const workspace = session.fromPartition('persist:toji-' + scope, {cache: false});
    // Chromium batches writes. Commit the last login or logout even on immediate exit.
    let flushing = false;
    app.on('before-quit', event => {
      if (flushing) return;
      event.preventDefault();
      flushing = true;
      workspace.cookies.flushStore().catch(() => {
        console.warn('Unable to save workspace cookies before exit.');
      }).finally(() => app.quit());
    });
    workspace.setPermissionRequestHandler((_webContents, _permission, callback) => callback(false));
    workspace.setPermissionCheckHandler(() => false);
    let ready = false;
    while (!ready) {
      try {const response = await fetch(origin + '/health', {signal: AbortSignal.timeout(3000), redirect: 'error'}); ready = response.ok && healthy(await response.json());} catch {ready = false;}
      if (!ready) {
        const result = await dialog.showMessageBox({type:'warning', title:'Start your workspace', message:'Toji cannot reach its backend.', detail:'Start Docker Desktop and run docker compose up -d in your project. Check TOJI_API_URL if using another server. No duplicate backend will be started.', buttons:['Retry','Quit'], defaultId:0, cancelId:1});
        if (result.response === 1) {app.quit(); return;}
      }
    }
    window = new BrowserWindow({show:!app.commandLine.hasSwitch('smoke-test'),width:1360,height:920,minWidth:390,minHeight:620,title:'Toji',backgroundColor:'#e4dac8',icon:path.join(__dirname,'assets/toji-tray.ico'),webPreferences:{preload:path.join(__dirname,'preload.js'),session:workspace,devTools:!app.isPackaged,sandbox:true,contextIsolation:true,nodeIntegration:false,webSecurity:true,allowRunningInsecureContent:false}});
    window.removeMenu();
    if (!app.commandLine.hasSwitch('smoke-test')) {
      const tray = new Tray(path.join(__dirname,'assets/toji-tray.ico'));
      const show = () => {
        if (window.isDestroyed()) return;
        if (window.isMinimized()) window.restore();
        window.show();
        window.focus();
      };
      const shortcut = 'CommandOrControl+Shift+Space';
      tray.setToolTip('Toji · Personal workspace');
      tray.on('click', show);
      tray.setContextMenu(Menu.buildFromTemplate([
        {label:'Open Toji', click:show},
        {label:'Hide window', click:()=>window.hide()},
        {type:'separator'},
        {label:'Launch when I sign in', type:'checkbox', checked:app.getLoginItemSettings().openAtLogin,
          click:item=>app.setLoginItemSettings({openAtLogin:item.checked})},
        {label:'Ctrl+Shift+Space to show Toji this session', type:'checkbox', click:item=>{
          if (!item.checked) globalShortcut.unregister(shortcut);
          else if (!globalShortcut.register(shortcut,show)) {
            item.checked=false;
            dialog.showErrorBox('Shortcut unavailable','Another application may already use this shortcut.');
          }
        }},
        {label:'Check workspace connection', click:async()=>{
          let message='Backend unavailable';
          try {
            const response=await fetch(origin+'/health',{signal:AbortSignal.timeout(3000),redirect:'error'});
            if (response.ok && healthy(await response.json())) message='Backend connected';
          } catch { /* Keep the diagnostic local. */ }
          await dialog.showMessageBox({title:'Toji',message,detail:'Desktop '+app.getVersion()+' · '+origin});
        }},
        {label:'Quit Toji',click:()=>app.quit()}
      ]));
      app.once('will-quit',()=>{globalShortcut.unregister(shortcut);tray.destroy();});
    }
    let pending;
    function trusted(event) {
      return !window.isDestroyed() && event.sender === window.webContents
        && event.senderFrame === window.webContents.mainFrame && new URL(event.senderFrame.url).origin === origin;
    }
    ipcMain.handle('models:list', async event => {
      if (!trusted(event)) throw new Error('Workspace unavailable.');
      const response = await fetch('http://127.0.0.1:11434/api/tags', {
        redirect: 'error', signal: AbortSignal.timeout(3000)
      });
      if (!response.ok) throw new Error('Ollama unavailable.');
      const body = await response.json();
      if (!Array.isArray(body.models)) throw new Error('Invalid model list.');
      return body.models.slice(0,100).map(model => model?.name)
        .filter(name => typeof name === 'string' && name.length < 256);
    });
    ipcMain.handle('provider:authorize', async (event,url) => {
      if (!trusted(event) || pending || typeof url !== 'string') throw new Error('Sign-in unavailable.');
      pending = new AbortController();
      try {
        const result = await handoff(url,target => shell.openExternal(target),pending.signal);
        if (!trusted(event)) throw new Error('Workspace changed.');
        window.focus();
        return result;
      } finally {pending = undefined;}
    });
    ipcMain.on('provider:cancel', event => {if (trusted(event)) pending?.abort();});
    window.webContents.on('did-start-navigation', () => pending?.abort());
    window.on('closed', () => pending?.abort());
    // Keep keyboard input in the sandboxed page when Windows reactivates Toji.
    window.on('focus', () => {
      if (!window.isDestroyed()) window.webContents.focus();
    });
    window.webContents.on('will-navigate', (event,url) => {if (!internal(url,origin)) event.preventDefault();});
    window.webContents.on('will-redirect', (event,url) => {if (!internal(url,origin)) event.preventDefault();});
    window.webContents.on('will-attach-webview', event => event.preventDefault());
    window.webContents.setWindowOpenHandler(({url}) => {if (external(url)) void shell.openExternal(url);return {action:'deny'};});
    workspace.on('will-download', (event, item, source) => {
      if (source !== window.webContents || !internal(source.getURL(), origin) || !accountExport(item, origin)) {
        event.preventDefault();
        return;
      }
      if (item.getFilename() === 'toji-response.md') {
        item.setSaveDialogOptions({title:'Save response', defaultPath:'toji-response.md',
          filters:[{name:'Markdown',extensions:['md']}]});
        return;
      }
      item.setSaveDialogOptions({title:'Save account export', defaultPath:'toji-account.json',
        filters:[{name:'Account data',extensions:['json']}]});
    });
    await window.loadURL(origin);
    if (app.commandLine.hasSwitch('smoke-test')) app.quit();
  }).catch(() => {dialog.showErrorBox('Workspace unavailable','Unable to open the configured workspace. Check the backend and restart Toji.'); app.quit();});
  app.on('window-all-closed', () => app.quit());
}
