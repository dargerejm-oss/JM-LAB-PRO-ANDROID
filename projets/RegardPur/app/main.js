// Regard Pur - partie PC (fenetre, acces aux dossiers et aux fichiers)
const {app, BrowserWindow, ipcMain, dialog, shell, Menu, protocol} = require('electron');
const {spawn} = require('child_process');
const fs = require('fs'), fsp = fs.promises, path = require('path'), AI = require('./ai');

const HEIC = new Set(['.heic', '.heif', '.hif']);
const IMG = new Set(['.heic', '.heif', '.hif', '.jpg', '.jpeg', '.png', '.webp', '.bmp', '.gif', '.tif', '.tiff']);
const RAW = new Set(['.cr2', '.cr3', '.nef', '.nrw', '.arw', '.srf', '.sr2', '.raf', '.orf', '.rw2', '.pef', '.dng', '.srw', '.x3f', '.3fr', '.iiq', '.rwl', '.mrw', '.kdc', '.erf']);
let win;
// les pages de l'appli sont servies par une adresse interne (app://rp/...) : le module visages peut ainsi charger ses fichiers
const MIME = {'.html': 'text/html', '.js': 'text/javascript', '.css': 'text/css', '.png': 'image/png', '.wasm': 'application/wasm', '.task': 'application/octet-stream', '.json': 'application/json'};
protocol.registerSchemesAsPrivileged([{scheme: 'app', privileges: {standard: true, secure: true, supportFetchAPI: true, corsEnabled: true}}]);

// Version d'essai de 30 jours (comme Clean Smart) : essai.json vaut {"jours": 30} dans l'installateur d'essai, 0 pour la version complete.
// Le compte a rebours part du premier lancement ; si l'heure du PC est reculee, on garde la date la plus recente deja vue.
function joursEssai() {
  let total = 0;
  try { total = JSON.parse(fs.readFileSync(path.join(__dirname, 'essai.json'), 'utf8')).jours || 0; } catch (e) {}
  if (!total) return null;
  const f = path.join(app.getPath('userData'), 'essai_etat.json'), now = Date.now();
  let e = {}; try { e = JSON.parse(fs.readFileSync(f, 'utf8')); } catch (x) {}
  if (!e.debut) e.debut = now;
  e.vu = Math.max(now, e.vu || 0);
  try { fs.writeFileSync(f, JSON.stringify(e)); } catch (x) {}
  return Math.max(0, total - Math.floor((e.vu - e.debut) / 86400000));
}
const PAGE_ESSAI_FINI = `<!doctype html><html lang="fr"><head><meta charset="utf-8"><title>Regard Pur</title><style>
body{margin:0;height:100vh;display:grid;place-items:center;background:#0d0f12;color:#e8edf5;font-family:"Segoe UI",system-ui,sans-serif}
main{max-width:560px;padding:32px;text-align:center}h1{font-size:30px;margin:0 0 14px}p{color:#aab4c5;font-size:17px;line-height:1.55}
.c{margin-top:22px;padding:16px;border-radius:14px;background:#1a1f27;font-size:18px;font-weight:600;user-select:all;line-height:1.8}</style></head>
<body><main><h1>Regard Pur</h1><p><b>Ta période d'essai de 30 jours est terminée.</b></p>
<p>Merci d'avoir essayé Regard Pur ! Pour continuer, installe la version complète. Tes photos et tes exports restent dans leurs dossiers, rien n'a été effacé.</p>
<p>Pour obtenir la version complète, écris-moi :</p>
<div class="c">WhatsApp / téléphone : +33 6 13 37 10 42<br>E-mail : dargerejm@gmail.com<br>Instagram : @jean_michel_dargere</div></main></body></html>`;

function createWindow() {
  const essai = joursEssai();
  win = new BrowserWindow({
    width: 1500, height: 950, minWidth: 700, minHeight: 460, backgroundColor: '#0d0f12', title: 'Regard Pur',
    icon: path.join(__dirname, 'renderer', 'icon.png'),
    webPreferences: {preload: path.join(__dirname, 'preload.js'), contextIsolation: true, nodeIntegration: false, sandbox: false, backgroundThrottling: false}
  });
  Menu.setApplicationMenu(null);
  win.webContents.setWindowOpenHandler(({url}) => { if (/^https:\/\/www\.instagram\.com\//.test(url)) shell.openExternal(url); return {action: 'deny'}; });
  win.maximize();
  if (essai === 0) { win.loadURL('data:text/html;charset=utf-8,' + encodeURIComponent(PAGE_ESSAI_FINI)); return; }
  if (essai !== null) {
    // le titre de la fenetre rappelle les jours d'essai restants
    const titre = `Regard Pur — version d'essai : ${essai} jour${essai > 1 ? 's' : ''} restant${essai > 1 ? 's' : ''}`;
    win.on('page-title-updated', (e) => e.preventDefault());
    win.setTitle(titre);
  }
  win.loadURL('app://rp/index.html');
  win.webContents.on('before-input-event', (e, i) => { if (i.type === 'keyDown' && i.key === 'F12') win.webContents.toggleDevTools(); });
}
app.whenReady().then(() => {
  AI.init(app);
  const ROOT = path.join(__dirname, 'renderer');
  protocol.handle('app', async (req) => {
    const u = new URL(req.url), f = path.normalize(path.join(ROOT, decodeURIComponent(u.pathname)));
    if (!f.startsWith(ROOT)) return new Response('interdit', {status: 403});
    try { const b = await fsp.readFile(f); return new Response(b, {headers: {'content-type': MIME[path.extname(f).toLowerCase()] || 'application/octet-stream', 'Cross-Origin-Opener-Policy': 'same-origin', 'Cross-Origin-Embedder-Policy': 'require-corp', 'Cross-Origin-Resource-Policy': 'same-origin'}}); }
    catch (e) { return new Response('introuvable', {status: 404}); }
  });
  createWindow();
  // mise a jour : on regarde une fois, quelques secondes apres le demarrage (sans gener l'ouverture)
  setTimeout(() => { verifierMiseAJour().catch(() => {}); }, 6000);
});

// ---------------------------------------------------------------- mise a jour (comme les applis Android)
// GitHub publie version.json a cote des installateurs. Si une version plus recente existe, une fenetre le propose :
// l'installateur (complet ou essai, selon la version installee) est telecharge, lance, et Regard Pur se ferme.
// Rien n'est envoye : on lit seulement le petit fichier de version.
const DEPOT_RP = 'https://github.com/dargerejm-oss/JM-LAB-PRO-ANDROID/releases/download/regardpur/';
// bouton A propos : numero de la derniere version publiee (lu par le PC, pas par la page)
ipcMain.handle('versionOfficielle', async () => {
  try { const r = await fetch(DEPOT_RP + 'version.json', {cache: 'no-store'}); if (!r.ok) return null; return String((await r.json()).version || '') || null; }
  catch (e) { return null; }
});
function plusRecente(a, b) {
  const x = String(a).split('.').map(n => parseInt(n, 10) || 0), y = String(b).split('.').map(n => parseInt(n, 10) || 0);
  for (let i = 0; i < Math.max(x.length, y.length); i++) { if ((x[i] || 0) !== (y[i] || 0)) return (x[i] || 0) > (y[i] || 0); }
  return false;
}
// numero de la version publiee, si elle est plus recente que celle installee (sinon null)
async function miseAJourDispo() {
  if (!app.isPackaged) return null;
  try {
    const r = await fetch(DEPOT_RP + 'version.json', {cache: 'no-store'});
    if (!r.ok) return null;
    const v = String((await r.json()).version || '');
    return v && plusRecente(v, app.getVersion()) ? v : null;
  } catch (e) { return null; }
}
let telechargementEnCours = false;
// telecharge la version v et lance son installateur (version d'essai ou complete selon l'installation)
async function installerMiseAJour(v, silencieux) {
  if (!win || telechargementEnCours) return;
  telechargementEnCours = true;
  const essai = joursEssai() !== null;
  const portable = !!process.env.PORTABLE_EXECUTABLE_FILE;
  if (portable) { telechargementEnCours = false; shell.openExternal(DEPOT_RP + (essai ? 'RegardPur_Essai_30_jours.zip' : 'RegardPur.zip')); return; }
  const nom = essai ? 'RegardPur_Essai_30_jours_Installation.exe' : 'RegardPur_Installation.exe';
  const dest = path.join(app.getPath('temp'), nom);
  const titreAvant = win.getTitle();
  try {
    const rep = await fetch(DEPOT_RP + nom);
    if (!rep.ok || !rep.body) throw new Error('téléchargement refusé');
    const total = Number(rep.headers.get('content-length')) || 0;
    const out = fs.createWriteStream(dest);
    let recu = 0, dernier = -1;
    const lecteur = rep.body.getReader();
    for (;;) {
      const {done, value} = await lecteur.read();
      if (done) break;
      if (!out.write(Buffer.from(value))) await new Promise(ok => out.once('drain', ok));
      recu += value.length;
      if (total) {
        const pct = Math.floor(100 * recu / total);
        if (pct !== dernier) { dernier = pct; win.setProgressBar(recu / total); win.setTitle(`Regard Pur — téléchargement de la mise à jour : ${pct} %`); }
      }
    }
    await new Promise((ok, ko) => { out.end(ok); out.on('error', ko); });
    if (total && fs.statSync(dest).size !== total) throw new Error('fichier incomplet');
    win.setProgressBar(-1); win.setTitle(titreAvant);
    if (silencieux) {
      // installation automatique : l'installateur tourne sans fenetre (/S), puis Regard Pur se ferme
      win.setProgressBar(-1); win.setTitle(titreAvant);
      spawn(dest, ['/S'], {detached: true, stdio: 'ignore'}).unref();
      setTimeout(() => app.quit(), 1500);
      return;
    }
    await dialog.showMessageBox(win, {type: 'info', title: 'Regard Pur', buttons: ['OK'], message: 'Mise à jour téléchargée',
      detail: 'L\'installation va démarrer et Regard Pur va se fermer. Garde le même dossier d\'installation.'});
    const err = await shell.openPath(dest);
    if (err) throw new Error(err);
    setTimeout(() => app.quit(), 1500);
  } catch (e) {
    win.setProgressBar(-1); win.setTitle(titreAvant);
    try { fs.unlinkSync(dest); } catch (x) {}
    dialog.showMessageBox(win, {type: 'warning', title: 'Regard Pur', buttons: ['Ouvrir la page', 'Fermer'], message: 'La mise à jour n\'a pas pu se télécharger',
      detail: 'Tu peux la télécharger toi-même : le bouton ouvre le lien dans ton navigateur.'})
      .then(c => { if (c.response === 0) shell.openExternal(DEPOT_RP + nom); });
  } finally {
    telechargementEnCours = false;
  }
}
// au demarrage : la fenetre de proposition (si une version plus recente existe)
// installation automatique (sans clic) quand une version plus recente est publiee
const INSTALLATION_AUTO = true;
async function verifierMiseAJour() {
  const v = await miseAJourDispo();
  if (!v || !win) return;
  if (INSTALLATION_AUTO && !process.env.PORTABLE_EXECUTABLE_FILE) { await installerMiseAJour(v, true); return; }
  const portable = !!process.env.PORTABLE_EXECUTABLE_FILE;
  const choix = await dialog.showMessageBox(win, {
    type: 'info', title: 'Regard Pur', buttons: ['Installer maintenant', 'Plus tard'], defaultId: 0, cancelId: 1,
    message: `Nouvelle version ${v} disponible`,
    detail: portable
      ? 'Touche « Installer maintenant » : la nouvelle version (fichier ZIP) se télécharge dans ton navigateur. Tes photos ne bougent pas.'
      : 'Touche « Installer maintenant » : elle se télécharge, puis l\'installation démarre et Regard Pur se ferme. Tes photos et tes séances ne bougent pas.'
  });
  if (choix.response !== 0) return;
  await installerMiseAJour(v);
}
ipcMain.handle('miseAJourDispo', () => miseAJourDispo());
ipcMain.handle('installerMiseAJour', (e, v) => installerMiseAJour(v));
app.on('window-all-closed', () => app.quit());

async function walk(dir, out, depth) {
  let ents; try { ents = await fsp.readdir(dir, {withFileTypes: true}); } catch (e) { return; }
  for (const e of ents) {
    if (e.name.startsWith('.') || e.name === '_REGARD_PUR_EXPORT') continue;
    const p = path.join(dir, e.name);
    if (e.isDirectory()) { if (depth < 6 && !fs.existsSync(path.join(p, '.regardpur-export'))) await walk(p, out, depth + 1); continue; }
    const ext = path.extname(e.name).toLowerCase();
    if (!IMG.has(ext) && !RAW.has(ext)) continue;
    let st; try { st = await fsp.stat(p); } catch (x) { continue; }
    out.push({path: p, name: e.name, rel: path.relative(out.root, p), size: st.size, mtime: st.mtimeMs, raw: RAW.has(ext), heic: HEIC.has(ext)});
  }
}
// plus grande image JPEG cachee dans un fichier RAW (apercu de l'appareil)
function rawPreview(buf) {
  let best = null;
  for (let i = 0; i < buf.length - 4; i++) {
    if (buf[i] !== 0xFF || buf[i + 1] !== 0xD8 || buf[i + 2] !== 0xFF) continue;
    // parcourt les segments jusqu'au debut des donnees, puis cherche la fin
    let j = i + 2, ok = false;
    while (j < buf.length - 4) {
      if (buf[j] !== 0xFF) break;
      const m = buf[j + 1];
      if (m === 0xDA) { ok = true; break; }
      const len = buf.readUInt16BE(j + 2); j += 2 + len;
    }
    if (!ok) continue;
    let k = j; while (k < buf.length - 1 && !(buf[k] === 0xFF && buf[k + 1] === 0xD9)) k++;
    const len = k + 2 - i;
    if (!best || len > best.len) best = {start: i, len};
    i = k;
  }
  return best && best.len > 20000 ? buf.subarray(best.start, best.start + best.len) : null;
}

ipcMain.handle('pickFolder', async () => {
  const r = await dialog.showOpenDialog(win, {title: 'Choisir le dossier de photos (ou la carte SD)', properties: ['openDirectory']});
  return r.canceled ? null : r.filePaths[0];
});
ipcMain.handle('list', async (e, dir) => { const out = []; out.root = dir; await walk(dir, out, 0); return out.map(o => ({...o})); });
ipcMain.handle('read', async (e, p, raw) => {
  const b = await fsp.readFile(p);
  if (raw) { const j = rawPreview(b); if (j) return new Uint8Array(j); return null; }
  return new Uint8Array(b.buffer, b.byteOffset, b.byteLength);
});
ipcMain.handle('readHead', async (e, p, n) => {
  const fh = await fsp.open(p, 'r'); try { const b = Buffer.alloc(n); const r = await fh.read(b, 0, n, 0); return new Uint8Array(b.buffer, 0, r.bytesRead); } finally { await fh.close(); }
});
ipcMain.handle('readText', async (e, p) => { try { return await fsp.readFile(p, 'utf8'); } catch (x) { return null; } });
ipcMain.on('writeTextSync', (e, p, s) => { try { fs.mkdirSync(path.dirname(p), {recursive: true}); fs.writeFileSync(p, s, 'utf8'); e.returnValue = true; } catch (err) { e.returnValue = false; } });
ipcMain.handle('writeText', async (e, p, s) => { await fsp.mkdir(path.dirname(p), {recursive: true}); await fsp.writeFile(p, s, 'utf8'); return true; });
ipcMain.handle('writeBin', async (e, p, data) => { await fsp.mkdir(path.dirname(p), {recursive: true}); await fsp.writeFile(p, Buffer.from(data)); return true; });
ipcMain.handle('exists', (e, p) => fs.existsSync(p));
ipcMain.handle('copy', async (e, src, dstDir, move) => {
  await fsp.mkdir(dstDir, {recursive: true});
  // marque : ce dossier est un export, il n'est pas relu quand on rouvre le dossier principal
  const mk = path.join(dstDir, '.regardpur-export'); if (!fs.existsSync(mk)) await fsp.writeFile(mk, 'Dossier cree par Regard Pur').catch(() => {});
  let d = path.join(dstDir, path.basename(src)), n = 1;
  while (fs.existsSync(d)) { const x = path.parse(src); d = path.join(dstDir, x.name + '_' + (n++) + x.ext); }
  if (move) { try { await fsp.rename(src, d); } catch (x) { await fsp.copyFile(src, d); await fsp.unlink(src); } }
  else await fsp.copyFile(src, d);
  // le fichier XMP qui accompagne la photo suit aussi
  const sx = src.replace(/\.[^.]+$/, '.xmp');
  if (fs.existsSync(sx)) { const dx = d.replace(/\.[^.]+$/, '.xmp'); if (move) await fsp.rename(sx, dx).catch(() => {}); else await fsp.copyFile(sx, dx).catch(() => {}); }
  return d;
});
ipcMain.handle('pickDir', async (e, title, def) => {
  const r = await dialog.showOpenDialog(win, {title: title || 'Choisir un dossier', defaultPath: def || undefined, properties: ['openDirectory', 'createDirectory']});
  return r.canceled ? null : r.filePaths[0];
});
ipcMain.handle('picturesDir', () => app.getPath('pictures'));
// copie sous un nouveau nom ; si un fichier identique (meme taille) existe deja, on ne recopie pas
ipcMain.handle('copyAs', async (e, src, dst) => {
  await fsp.mkdir(path.dirname(dst), {recursive: true});
  const ss = await fsp.stat(src); let d = dst, n = 1;
  while (fs.existsSync(d)) {
    const st = await fsp.stat(d); if (st.size === ss.size) return {path: d, skipped: true};
    const x = path.parse(dst); d = path.join(x.dir, x.name + '_' + (n++) + x.ext);
  }
  await fsp.copyFile(src, d); await fsp.utimes(d, ss.atime, ss.mtime).catch(() => {});
  return {path: d, skipped: false};
});
ipcMain.handle('join', (e, ...a) => path.join(...a));
ipcMain.handle('openPath', (e, p) => shell.openPath(p));
ipcMain.handle('showItem', (e, p) => shell.showItemInFolder(p));
ipcMain.handle('aiOk', () => AI.available());
// mode d'emploi PDF : copie hors de l'archive du programme, puis ouverture avec le lecteur PDF de Windows
ipcMain.handle('openManual', async (e, lang) => {
  const f = lang === 'en' ? 'RegardPur_user_guide.pdf' : 'RegardPur_mode_emploi.pdf', dst = path.join(app.getPath('temp'), f);
  await fsp.writeFile(dst, await fsp.readFile(path.join(__dirname, 'renderer', 'manuel', f)));
  return shell.openPath(dst);
});
// style appris : reglages Lightroom (.xmp a cote des photos, ou XMP dans les JPEG exportes) et DxO (.dop)
ipcMain.handle('styleFiles', async (e, dir) => {
  const out = [];
  async function w(d, depth) {
    let ents; try { ents = await fsp.readdir(d, {withFileTypes: true}); } catch (x) { return; }
    for (const en of ents) {
      if (out.length >= 3000) return; if (en.name.startsWith('.')) continue; const p = path.join(d, en.name);
      if (en.isDirectory()) { if (depth < 6) await w(p, depth + 1); continue; }
      const ext = path.extname(en.name).toLowerCase();
      if (ext === '.xmp' || ext === '.dop') out.push({path: p, kind: ext.slice(1)});
      else if (ext === '.jpg' || ext === '.jpeg') out.push({path: p, kind: 'jpg'});
    }
  }
  await w(dir, 0); return out;
});
// carte SD / telephone : premier lecteur qui contient un dossier DCIM (repris d'ARCHIVAGE_TRI_PRO)
ipcMain.handle('sdCard', () => { if (process.platform !== 'win32') return null; for (const l of 'DEFGHIJKLMNOPQRSTUVWXYZ') { const r = l + ':\\'; try { if (fs.existsSync(r + 'DCIM')) return r; } catch (e) {} } return null; });
// lieux : GPS -> « Ville-Pays » avec OpenStreetMap (Nominatim), seulement si l'utilisateur l'active ; 1 demande par seconde, reponses memorisees
let placeCache = null, placeLast = 0, placeFail = 0;
ipcMain.handle('placeName', async (e, lat, lon) => {
  const f = path.join(app.getPath('userData'), 'lieux.json');
  if (!placeCache) { try { placeCache = JSON.parse(fs.readFileSync(f, 'utf8')); } catch (x) { placeCache = {}; } }
  const k = lat.toFixed(2) + ',' + lon.toFixed(2); if (k in placeCache) return placeCache[k];
  if (placeFail >= 3) return null;
  const wait = 1100 - (Date.now() - placeLast); if (wait > 0) await new Promise(r => setTimeout(r, wait)); placeLast = Date.now();
  try {
    const {net} = require('electron');
    const u = 'https://nominatim.openstreetmap.org/reverse?format=jsonv2&zoom=10&addressdetails=1&accept-language=fr&lat=' + lat.toFixed(2) + '&lon=' + lon.toFixed(2);
    const r = await net.fetch(u, {headers: {'User-Agent': 'RegardPur/3.9 (tri de photos, usage personnel)'}}); const j = await r.json(), a = j.address || {};
    const v = ['city', 'town', 'village', 'municipality', 'city_district', 'suburb', 'county', 'state_district', 'state'].map(c => a[c]).find(Boolean) || '';
    const res = [v, a.country || ''].filter(Boolean).join('-'); placeCache[k] = res; placeFail = 0;
    try { fs.writeFileSync(f, JSON.stringify(placeCache)); } catch (x) {}
    return res;
  } catch (x) { placeFail++; return null; }
});
// l'IA tourne dans un processus a part (Node), relance automatiquement s'il s'arrete
let aiProc = null, aiSeq = 0; const aiWait = {};
function aiChild() {
  if (aiProc && aiProc.connected) return aiProc;
  const {fork} = require('child_process');
  aiProc = fork(path.join(__dirname, 'ai_child.js'), [], {env: {...process.env, ELECTRON_RUN_AS_NODE: '1'}, serialization: 'advanced', stdio: ['ignore', 'ignore', 'ignore', 'ipc']});
  aiProc.send({init: true, dir: AI.dir()});
  aiProc.on('message', (r) => { const w = aiWait[r.id]; if (!w) return; if (r.prog != null) { w.prog(r.prog, r.ep); return; } delete aiWait[r.id]; if (r.err) w.rej(new Error(r.err)); else w.res(r.res); });
  aiProc.on('exit', (c) => { aiProc = null; Object.keys(aiWait).forEach(k => { aiWait[k].rej(new Error("le calcul IA s'est arrêté (mémoire insuffisante ?)")); delete aiWait[k]; }); });
  return aiProc;
}
ipcMain.handle('aiWarm', (e, list) => { try { aiChild().send({warm: list}); } catch (x) {} return true; });
ipcMain.handle('aiRun', (e, m, rgba, w, h, tw, th) => new Promise((res, rej) => {
  let last = 0; const id = ++aiSeq;
  aiWait[id] = {res, rej, prog: (f, ep) => { const t = Date.now(); if (t - last > 300 || f >= 1) { last = t; e.sender.send('aiProg', f, ep); } }};
  aiChild().send({id, m, rgba, w, h, tw, th});
}));
app.on('before-quit', () => { if (aiProc) aiProc.kill(); });
ipcMain.handle('trash', async (e, p) => { await shell.trashItem(p); return true; });
