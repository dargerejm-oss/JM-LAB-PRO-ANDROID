// pont entre la fenetre et le PC
const {contextBridge, ipcRenderer, webFrame} = require('electron');
const call = (n) => (...a) => ipcRenderer.invoke(n, ...a);
contextBridge.exposeInMainWorld('RPNative', {
  versionOfficielle: call('versionOfficielle'), miseAJourDispo: call('miseAJourDispo'), installerMiseAJour: call('installerMiseAJour'), pickFolder: call('pickFolder'), list: call('list'), read: call('read'), readHead: call('readHead'), readText: call('readText'), writeText: call('writeText'), setZoom: (f) => webFrame.setZoomFactor(f), getZoom: () => webFrame.getZoomFactor(), writeTextSync: (p, s) => ipcRenderer.sendSync('writeTextSync', p, s), writeBin: call('writeBin'), exists: call('exists'),
  copy: call('copy'), copyAs: call('copyAs'), pickDir: call('pickDir'), picturesDir: call('picturesDir'), join: call('join'), openPath: call('openPath'), showItem: call('showItem'), trash: call('trash'), aiOk: call('aiOk'), sdCard: call('sdCard'), openManual: call('openManual'), styleFiles: call('styleFiles'), placeName: call('placeName'), aiRun: call('aiRun'), aiWarm: call('aiWarm'), onAiProg: (f) => { ipcRenderer.removeAllListeners('aiProg'); ipcRenderer.on('aiProg', (e, a, b) => f(a, b)); }, sep: process.platform === 'win32' ? '\\' : '/'
});
