/* Regard Pur - SUPPORTS de sortie (etape 4) : PDF, Book (impression), Diaporama video, Page web.
   Ce fichier ne sait rien de l'ecran : il recoit des photos deja developpees (comme dans Edition) et fabrique le support.
   Aucun reseau, aucune bibliotheque : le PDF est ecrit a la main (une image JPEG par page), la video par MediaRecorder. */
(function () {
"use strict";
var MM = 72 / 25.4, SERIF = "Georgia,'Times New Roman',serif", SANS = "'Segoe UI',Arial,sans-serif";

function esc(s) { return String(s == null ? "" : s).replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;").replace(/"/g, "&quot;"); }
function cv(w, h, bg) { var c = new OffscreenCanvas(Math.max(1, Math.round(w)), Math.max(1, Math.round(h))), x = c.getContext("2d"); x.imageSmoothingQuality = "high"; x.fillStyle = bg || "#fff"; x.fillRect(0, 0, c.width, c.height); return {c: c, x: x}; }
async function jpegOf(c, q) { var b = await c.convertToBlob({type: "image/jpeg", quality: q}); return new Uint8Array(await b.arrayBuffer()); }
function drawCover(x, b, dx, dy, dw, dh) { var s = Math.max(dw / b.width, dh / b.height), sw = dw / s, sh = dh / s; x.drawImage(b, (b.width - sw) / 2, (b.height - sh) / 2, sw, sh, dx, dy, dw, dh); }
function drawContain(x, b, dx, dy, dw, dh) { var s = Math.min(dw / b.width, dh / b.height), w = b.width * s, h = b.height * s, px = dx + (dw - w) / 2, py = dy + (dh - h) / 2; x.drawImage(b, px, py, w, h); return {x: px, y: py, w: w, h: h}; }
function wrap(x, text, maxW) {
  var out = [];
  String(text || "").split(/\n/).forEach(function (par) {
    if (!par.trim()) { out.push(""); return; }
    var l = ""; par.split(/\s+/).forEach(function (t) { var tt = l ? l + " " + t : t; if (x.measureText(tt).width > maxW && l) { out.push(l); l = t; } else l = tt; }); if (l) out.push(l);
  });
  return out;
}
// filigrane en diagonale (comme PROTEGER BOOK PDF) : texte clair avec contour sombre, repete sur 3 lignes
function wmark(x, W, H, txt) {
  if (!txt) return; var fs = Math.min(W, H) * 0.075;
  x.save(); x.translate(W / 2, H / 2); x.rotate(-Math.atan2(H, W)); x.font = "700 " + fs + "px " + SANS; x.textAlign = "center"; x.textBaseline = "middle";
  x.lineWidth = fs * 0.05; x.strokeStyle = "rgba(0,0,0,.28)"; x.fillStyle = "rgba(255,255,255,.4)";
  [-2.6, 0, 2.6].forEach(function (k) { x.strokeText(txt, 0, k * fs); x.fillText(txt, 0, k * fs); });
  x.restore();
}
function pdfHex(s) { var h = "FEFF"; for (var i = 0; i < s.length; i++) h += ("0000" + s.charCodeAt(i).toString(16)).slice(-4); return "<" + h + ">"; }

/* ---------- ecriture d'un PDF : une image JPEG pleine page par page ---------- */
function Pdf() { this.parts = []; this.pos = 0; this.off = [0]; this.n = 2; this.kids = []; this.te = new TextEncoder(); this.put(new Uint8Array([37, 80, 68, 70, 45, 49, 46, 52, 10, 37, 226, 227, 207, 211, 10])); }
Pdf.prototype.put = function (d) { if (typeof d === "string") d = this.te.encode(d); this.parts.push(d); this.pos += d.length; };
Pdf.prototype.obj = function () { var id = ++this.n; this.off[id] = this.pos; return id; };
Pdf.prototype.addPage = function (jpg, wpx, hpx, wpt, hpt, front) {
  var im = this.obj(); this.put(im + " 0 obj\n<</Type/XObject/Subtype/Image/Width " + wpx + "/Height " + hpx + "/ColorSpace/DeviceRGB/BitsPerComponent 8/Filter/DCTDecode/Length " + jpg.length + ">>\nstream\n"); this.put(jpg); this.put("\nendstream\nendobj\n");
  var ct = this.obj(), s = "q " + wpt.toFixed(2) + " 0 0 " + hpt.toFixed(2) + " 0 0 cm /Im0 Do Q";
  this.put(ct + " 0 obj\n<</Length " + s.length + ">>\nstream\n" + s + "\nendstream\nendobj\n");
  var pg = this.obj(); this.put(pg + " 0 obj\n<</Type/Page/Parent 2 0 R/MediaBox[0 0 " + wpt.toFixed(2) + " " + hpt.toFixed(2) + "]/Resources<</XObject<</Im0 " + im + " 0 R>>>>/Contents " + ct + " 0 R>>\nendobj\n");
  if (front) this.kids.splice(front - 1, 0, pg); else this.kids.push(pg);
};
Pdf.prototype.finish = function (title) {
  this.off[2] = this.pos; this.put("2 0 obj\n<</Type/Pages/Kids[" + this.kids.map(function (k) { return k + " 0 R"; }).join(" ") + "]/Count " + this.kids.length + ">>\nendobj\n");
  var info = ++this.n; this.off[info] = this.pos; this.put(info + " 0 obj\n<</Title " + pdfHex(title || "Regard Pur") + "/Producer(Regard Pur)>>\nendobj\n");
  this.off[1] = this.pos; this.put("1 0 obj\n<</Type/Catalog/Pages 2 0 R>>\nendobj\n");
  var xr = this.pos, s = "xref\n0 " + (this.n + 1) + "\n0000000000 65535 f \n";
  for (var i = 1; i <= this.n; i++) s += ("0000000000" + this.off[i]).slice(-10) + " 00000 n \n";
  this.put(s + "trailer\n<</Size " + (this.n + 1) + "/Root 1 0 R/Info " + info + " 0 R>>\nstartxref\n" + xr + "\n%%EOF\n");
  return new Blob(this.parts, {type: "application/pdf"});
};

/* ---------- PDF (montrer / envoyer) : une photo par page, A4 selon l'orientation, sans recadrage ---------- */
async function makePdf(o) {
  var dpi = o.dpi || 150, pdf = new Pdf(), q = dpi >= 300 ? 0.92 : 0.86, thumbs = [], bg = o.bg || "#ffffff", dark = bg !== "#ffffff", pages = 0;
  function px(mm) { return Math.round(mm / 25.4 * dpi); }
  for (var i = 0; i < o.n && !o.stopped(); i++) {
    o.onStep(i, o.n);
    var b = await o.getBitmap(i), land = b.width >= b.height, wmm = land ? 297 : 210, hmm = land ? 210 : 297, W = px(wmm), H = px(hmm), cap = o.caps ? o.cap(i) : "";
    var P = cv(W, H, bg), m = px(6), capH = cap ? px(12) : 0;
    drawContain(P.x, b, m, m, W - 2 * m, H - 2 * m - capH);
    if (cap) { P.x.font = "400 " + px(3.6) + "px " + SANS; P.x.fillStyle = dark ? "#cfcfcf" : "#555"; P.x.textAlign = "center"; P.x.textBaseline = "middle"; P.x.fillText(cap, W / 2, H - m - capH / 2 + px(1)); }
    wmark(P.x, W, H, o.wm);
    pdf.addPage(await jpegOf(P.c, q), P.c.width, P.c.height, wmm * MM, hmm * MM); pages++;
    if (o.contact) { var k = Math.min(1, 360 / Math.max(b.width, b.height)), t = cv(b.width * k, b.height * k, bg); t.x.drawImage(b, 0, 0, t.c.width, t.c.height); thumbs.push(t.c); }
    b.close && b.close();
  }
  if (o.contact && thumbs.length) { // planche contact numerotee au debut du PDF (A4 paysage, 6 x 4)
    var W2 = px(297), H2 = px(210), cols = 6, rows = 4, per = cols * rows, mg = px(10), cw = (W2 - 2 * mg) / cols, ch = (H2 - 2 * mg - px(8)) / rows, np = Math.ceil(thumbs.length / per);
    for (var pg = 0; pg < np; pg++) {
      var C = cv(W2, H2, bg); C.x.font = "600 " + px(4) + "px " + SANS; C.x.fillStyle = dark ? "#ddd" : "#333"; C.x.textAlign = "left"; C.x.textBaseline = "top";
      C.x.fillText((o.title || "Planche contact") + " — " + (pg + 1) + " / " + np, mg, px(5));
      for (var j = 0; j < per && pg * per + j < thumbs.length; j++) {
        var idx = pg * per + j, cx = mg + (j % cols) * cw, cy = mg + px(8) + Math.floor(j / cols) * ch;
        drawContain(C.x, thumbs[idx], cx + px(1.5), cy + px(1.5), cw - px(3), ch - px(8));
        C.x.font = "400 " + px(3) + "px " + SANS; C.x.fillStyle = dark ? "#aaa" : "#666"; C.x.textAlign = "center"; C.x.textBaseline = "bottom"; C.x.fillText(String(idx + 1), cx + cw / 2, cy + ch - px(1));
      }
      pdf.addPage(await jpegOf(C.c, q), C.c.width, C.c.height, 297 * MM, 210 * MM, pg + 1); pages++;
    }
  }
  return {blob: pdf.finish(o.title), pages: pages};
}

/* ---------- BOOK (imprimer) : A4 paysage 29,7 x 21 cm, 300 dpi, chapitres, legendes, doubles pages (DP), portraits par 2 ---------- */
async function makeBook(o) {
  var dpi = o.dpi || 300, W = Math.round(297 / 25.4 * dpi), H = Math.round(210 / 25.4 * dpi), pdf = new Pdf(), pages = 0, q = dpi >= 300 ? 0.93 : 0.88;
  function mm(v) { return Math.round(v / 25.4 * dpi); }
  async function emit(c) { pdf.addPage(await jpegOf(c, q), c.width, c.height, 297 * MM, 210 * MM); pages++; }
  async function blank() { await emit(cv(W, H).c); }
  function centered(x, lines, y, font, color, lh) { x.font = font; x.fillStyle = color; x.textAlign = "center"; x.textBaseline = "alphabetic"; lines.forEach(function (l, k) { x.fillText(l, W / 2, y + k * lh); }); }
  if (o.titlePage && (o.title || o.sub || o.author)) {
    var T = cv(W, H); var x = T.x, ls = wrap(x, o.title || "", W * 0.75); x.font = "400 " + mm(15) + "px " + SERIF;
    ls = wrap(x, o.title || "", W * 0.75); var y0 = H * 0.42 - (ls.length - 1) * mm(9);
    centered(x, ls, y0, "400 " + mm(15) + "px " + SERIF, "#1a1a1a", mm(18));
    if (o.sub) centered(x, [o.sub], y0 + ls.length * mm(18) + mm(4), "italic 400 " + mm(6.5) + "px " + SERIF, "#555", mm(8));
    if (o.author) centered(x, [o.author], H - mm(28), "400 " + mm(5) + "px " + SANS, "#666", mm(6));
    await emit(T.c);
  }
  if (o.preface && o.preface.trim()) {
    var tmp = cv(W, H).x; tmp.font = "400 " + mm(5) + "px " + SERIF; var ln = wrap(tmp, o.preface, mm(170)), lh = mm(8.2), per = Math.floor((H - mm(60)) / lh), k0 = 0, first = true;
    while (k0 < ln.length) {
      var Pp = cv(W, H), xx = Pp.x, start = mm(34);
      if (first) { centered(xx, [o.prefaceTitle || "Préface"], mm(26), "italic 400 " + mm(8) + "px " + SERIF, "#222", mm(9)); start = mm(48); first = false; }
      xx.font = "400 " + mm(5) + "px " + SERIF; xx.fillStyle = "#222"; xx.textAlign = "left"; xx.textBaseline = "alphabetic";
      var cnt = Math.floor((H - start - mm(22)) / lh);
      for (var r = 0; r < cnt && k0 < ln.length; r++, k0++) xx.fillText(ln[k0], (W - mm(170)) / 2, start + r * lh);
      await emit(Pp.c);
    }
  }
  var cache = {}; function get(i) { if (i >= o.n) return Promise.resolve(null); return cache[i] || (cache[i] = o.getBitmap(i)); }
  async function free(i) { var b = await cache[i]; delete cache[i]; b && b.close && b.close(); }
  var i = 0, lastG = null, gmm = mm(8);
  while (i < o.n && !o.stopped()) {
    o.onStep(i, o.n);
    var g = o.group ? o.group(i) : null;
    if (o.group && g !== lastG) {
      lastG = g; var Ch = cv(W, H), cx = Ch.x; centered(cx, wrap(cx, g, W * 0.7), H * 0.46, "400 " + mm(11) + "px " + SERIF, "#1a1a1a", mm(14));
      cx.fillStyle = "#999"; cx.fillRect(W / 2 - mm(14), H * 0.46 + mm(10), mm(28), Math.max(2, mm(0.4))); await emit(Ch.c);
    }
    var b = await get(i);
    if (o.isDP(i)) { // photo sur double page : doit commencer sur une page de gauche (numero pair)
      if ((pages + 1) % 2 === 1) await blank();
      var D = cv(W * 2, H), r = (b.width / b.height) / (2 * W / H);
      if (r > 0.75 && r < 1.34) drawCover(D.x, b, 0, 0, W * 2, H); else drawContain(D.x, b, 0, 0, W * 2, H);
      for (var h = 0; h < 2; h++) { var half = cv(W, H); half.x.drawImage(D.c, h * W, 0, W, H, 0, 0, W, H); wmark(half.x, W, H, o.wm); await emit(half.c); }
      await free(i); i++; continue;
    }
    if (b.height > b.width && i + 1 < o.n && !o.isDP(i + 1) && (!o.group || o.group(i + 1) === g)) {
      var b2 = await get(i + 1);
      if (b2.height > b2.width) { // deux portraits : une page, chacun sur sa moitie, bord a bord
        var Pr = cv(W, H); drawCover(Pr.x, b, 0, 0, W / 2, H); drawCover(Pr.x, b2, W / 2, 0, W / 2, H); wmark(Pr.x, W, H, o.wm); await emit(Pr.c);
        await free(i); await free(i + 1); i += 2; continue;
      }
    }
    var cap = o.caps ? o.cap(i) : "", S1 = cv(W, H), capZone = cap ? mm(20) : mm(8);
    drawContain(S1.x, b, gmm, gmm, W - 2 * gmm, H - gmm - capZone);
    if (cap) { S1.x.font = "400 " + mm(3.8) + "px " + SANS; S1.x.fillStyle = "#555"; S1.x.textAlign = "center"; S1.x.textBaseline = "middle"; S1.x.fillText(cap, W / 2, H - capZone / 2 - mm(1)); }
    wmark(S1.x, W, H, o.wm); await emit(S1.c); await free(i); i++;
  }
  for (var k in cache) { try { var bb = await cache[k]; bb && bb.close && bb.close(); } catch (e) {} }
  if (pages % 2) await blank();
  return {blob: pdf.finish(o.title), pages: pages};
}

/* ---------- DIAPORAMA VIDEO : fondu enchaine, mouvement doux, legendes, musique ; enregistre en temps reel ---------- */
async function makeVideo(o) {
  var Wv = o.h === 720 ? 1280 : 1920, Hv = o.h === 720 ? 720 : 1080, D = o.seconds || 4, T = Math.min(o.trans == null ? 1 : o.trans, D / 2), scenes = [];
  function sceneOf(c, cap) { return c.convertToBlob({type: "image/jpeg", quality: 0.9}).then(function (b) { return {blob: b, cap: cap || ""}; }); }
  if (o.titleCard && (o.title || o.sub)) {
    var tc = cv(Wv, Hv, "#000"), g = tc.x.createLinearGradient(0, 0, 0, Hv); g.addColorStop(0, "#15171c"); g.addColorStop(1, "#050506"); tc.x.fillStyle = g; tc.x.fillRect(0, 0, Wv, Hv);
    tc.x.textAlign = "center"; tc.x.fillStyle = "#f2efe8"; tc.x.font = "400 " + Hv * 0.09 + "px " + SERIF;
    var tl = wrap(tc.x, o.title || "", Wv * 0.8); tl.forEach(function (l, k) { tc.x.fillText(l, Wv / 2, Hv * 0.46 + k * Hv * 0.11); });
    if (o.sub) { tc.x.fillStyle = "#b9b4a8"; tc.x.font = "italic 400 " + Hv * 0.04 + "px " + SERIF; tc.x.fillText(o.sub, Wv / 2, Hv * 0.46 + tl.length * Hv * 0.11 + Hv * 0.03); }
    scenes.push(await sceneOf(tc.c, ""));
  }
  for (var i = 0; i < o.n && !o.stopped(); i++) { // phase 1 : developper chaque photo a la taille de l'image video
    o.onPrep(i, o.n); var b = await o.getBitmap(i), S1 = cv(Wv, Hv, "#000"); drawContain(S1.x, b, 0, 0, Wv, Hv); b.close && b.close();
    scenes.push(await sceneOf(S1.c, o.caps ? o.cap(i) : ""));
  }
  if (!scenes.length) throw new Error("aucune photo");
  var total = scenes.length * D, canvas = document.createElement("canvas"); canvas.width = Wv; canvas.height = Hv; var x = canvas.getContext("2d");
  var stream = canvas.captureStream(30), ac = null, gain = null, src = null;
  if (o.music) {
    ac = new (window.AudioContext || window.webkitAudioContext)(); var buf = await ac.decodeAudioData(await o.music.arrayBuffer()), dest = ac.createMediaStreamDestination();
    src = ac.createBufferSource(); src.buffer = buf; src.loop = true; gain = ac.createGain(); src.connect(gain); gain.connect(dest); stream.addTrack(dest.stream.getAudioTracks()[0]);
  }
  var cands = o.music ? ["video/mp4;codecs=avc1.640028,mp4a.40.2", "video/mp4", "video/webm;codecs=vp9,opus", "video/webm;codecs=vp8,opus", "video/webm"] : ["video/mp4;codecs=avc1.640028", "video/mp4", "video/webm;codecs=vp9", "video/webm;codecs=vp8", "video/webm"];
  var mime = cands.filter(function (m) { try { return MediaRecorder.isTypeSupported(m); } catch (e) { return false; } })[0];
  if (!mime) throw new Error("Cet ordinateur ne sait pas enregistrer de vidéo.");
  var rec = new MediaRecorder(stream, {mimeType: mime, videoBitsPerSecond: o.h === 720 ? 5e6 : 9e6}), chunks = []; rec.ondataavailable = function (e) { if (e.data && e.data.size) chunks.push(e.data); };
  var bm = {}, pend = {};
  function ensure(j) { if (j < 0 || j >= scenes.length || bm[j] || pend[j]) return; pend[j] = createImageBitmap(scenes[j].blob).then(function (m) { bm[j] = m; delete pend[j]; }); }
  ensure(0); ensure(1); await pend[0]; if (pend[1]) await pend[1];
  var done = new Promise(function (r) { rec.onstop = r; });
  function clamp(v) { return v < 0 ? 0 : v > 1 ? 1 : v; }
  function frame(t) {
    x.globalAlpha = 1; x.fillStyle = "#000"; x.fillRect(0, 0, Wv, Hv);
    var j0 = Math.floor((t + T) / D);
    for (var j = Math.max(0, j0 - 1); j <= Math.min(scenes.length - 1, j0); j++) {
      if (t < j * D - T || t >= (j + 1) * D || !bm[j]) continue;
      var a = j === 0 ? clamp(t / T) : clamp((t - (j * D - T)) / T), k = clamp((t - (j * D - T)) / (D + T)), s = o.zoom ? (j % 2 ? 1.06 - 0.06 * k : 1 + 0.06 * k) : 1;
      x.globalAlpha = a; x.drawImage(bm[j], (Wv - Wv * s) / 2, (Hv - Hv * s) / 2, Wv * s, Hv * s);
      if (scenes[j].cap) {
        x.globalAlpha = a * clamp((t - (j * D + 0.4)) / 0.6); x.font = "500 " + Hv * 0.034 + "px " + SANS; x.textAlign = "left"; x.textBaseline = "alphabetic";
        x.shadowColor = "rgba(0,0,0,.8)"; x.shadowBlur = Hv * 0.01; x.fillStyle = "#fff"; x.fillText(scenes[j].cap, Wv * 0.04, Hv * 0.94); x.shadowBlur = 0;
      }
    }
    x.globalAlpha = 1; if (t > total - T) { x.fillStyle = "rgba(0,0,0," + clamp((t - (total - T)) / T) + ")"; x.fillRect(0, 0, Wv, Hv); }
    ensure(j0 + 1); ensure(j0 + 2);
    Object.keys(bm).forEach(function (k2) { if (+k2 < j0 - 1) { try { bm[k2].close(); } catch (e) {} delete bm[k2]; } });
  }
  frame(0); rec.start(1000); if (src) { src.start(); gain.gain.setValueAtTime(1, ac.currentTime + Math.max(0, total - 2)); gain.gain.linearRampToValueAtTime(0, ac.currentTime + total); }
  var t0 = performance.now(), t = 0;
  while (t < total && !o.stopped()) { await new Promise(function (r) { setTimeout(r, 1000 / 30); }); t = (performance.now() - t0) / 1000; frame(Math.min(t, total - 0.001)); o.onRec(Math.min(1, t / total), t, total); }
  if (t < total) { x.fillStyle = "#000"; x.fillRect(0, 0, Wv, Hv); }
  await new Promise(function (r) { setTimeout(r, 300); }); rec.stop(); await done;
  try { src && src.stop(); ac && ac.close(); } catch (e) {} Object.keys(bm).forEach(function (k2) { try { bm[k2].close(); } catch (e) {} });
  stream.getTracks().forEach(function (tr) { tr.stop(); });
  return {blob: new Blob(chunks, {type: mime.split(";")[0]}), ext: /mp4/.test(mime) ? "mp4" : "webm", mime: mime, seconds: Math.round(total), scenes: scenes.length};
}

/* ---------- PAGE WEB : une seule page autonome (photos comprises), grille + grande vue + diaporama, sans coeurs ---------- */
var WT = {
  fr: {play: "▶ Diaporama", pause: "❚❚ Pause", fs: "⛶ Plein écran", dl: "⬇ Télécharger", close: "✕", n: "photos", made: "Page créée avec Regard Pur", keys: "← → pour changer · Espace : diaporama · Échap : fermer"},
  en: {play: "▶ Slideshow", pause: "❚❚ Pause", fs: "⛶ Full screen", dl: "⬇ Download", close: "✕", n: "photos", made: "Page made with Regard Pur", keys: "← → to browse · Space: slideshow · Esc: close"}
};
function buildWeb(o) {
  var t = WT[o.lang === "en" ? "en" : "fr"], data = JSON.stringify(o.items.map(function (it) { return {t: it.th, b: it.big, c: it.cap || "", w: it.w, h: it.h, n: it.name}; })).replace(/</g, "\\u003c");
  var css = "*{box-sizing:border-box}html,body{margin:0;background:#0e0f12;color:#ece9e2;font:16px/1.45 'Segoe UI',system-ui,sans-serif}header{text-align:center;padding:48px 20px 26px}h1{font:400 clamp(28px,5vw,52px) Georgia,serif;margin:0 0 8px}.sub{color:#b4afa4;font-style:italic;font-family:Georgia,serif;font-size:1.1em;max-width:720px;margin:0 auto}.cnt{color:#8b8678;font-size:13px;margin-top:10px}" +
    ".bar{display:flex;gap:10px;justify-content:center;margin:18px 0 6px}button{font:inherit;color:#ece9e2;background:#1d2026;border:1px solid #333845;border-radius:8px;padding:8px 14px;cursor:pointer}button:hover{background:#262a32}" +
    ".grid{columns:3 280px;column-gap:10px;padding:10px 12px 40px;max-width:1500px;margin:0 auto}.grid figure{margin:0 0 10px;break-inside:avoid;cursor:zoom-in;position:relative;overflow:hidden;border-radius:4px;background:#16181d}.grid img{width:100%;display:block;transition:transform .35s,opacity .3s}.grid figure:hover img{transform:scale(1.03)}" +
    ".grid figcaption{position:absolute;left:0;right:0;bottom:0;padding:18px 10px 8px;font-size:12.5px;color:#fff;background:linear-gradient(transparent,rgba(0,0,0,.65));opacity:0;transition:opacity .25s}.grid figure:hover figcaption{opacity:1}footer{text-align:center;color:#6f6b60;font-size:12px;padding:10px 0 30px}" +
    "#lb{position:fixed;inset:0;background:#000;display:none;flex-direction:column;z-index:10}#lb.on{display:flex}#lbimg{flex:1;min-height:0;display:flex;align-items:center;justify-content:center;position:relative}#lbimg img{max-width:100%;max-height:100%;object-fit:contain;transition:opacity .35s}" +
    "#lbcap{text-align:center;color:#d6d2c8;padding:8px 14px 2px;min-height:28px}#lbtop{display:flex;gap:8px;justify-content:space-between;align-items:center;padding:10px 12px;color:#9a9588;font-size:13px}#lbtop .r{display:flex;gap:8px}#lbtop a{color:inherit;text-decoration:none}" +
    ".nv{position:absolute;top:50%;transform:translateY(-50%);font-size:34px;background:rgba(0,0,0,.35);border:0;color:#fff;padding:14px 12px;border-radius:8px}.nv.l{left:8px}.nv.r{right:8px}#keys{text-align:center;color:#6f6b60;font-size:12px;padding:0 0 10px}";
  var js = "var D=" + data + ",DL=" + (o.allowDl ? "true" : "false") + ",T=" + JSON.stringify(t) + ",cur=0,timer=null;" +
    "var g=document.getElementById('g');D.forEach(function(d,i){var f=document.createElement('figure');f.innerHTML='<img loading=\"lazy\" alt=\"\">'+(d.c?'<figcaption></figcaption>':'');f.querySelector('img').src=d.t;if(d.c)f.querySelector('figcaption').textContent=d.c;f.onclick=function(){show(i)};g.appendChild(f)});" +
    "var lb=document.getElementById('lb'),im=document.getElementById('im'),cap=document.getElementById('cap'),ct=document.getElementById('ct'),dl=document.getElementById('dl'),pl=document.getElementById('pl');" +
    "function show(i){cur=(i+D.length)%D.length;lb.classList.add('on');im.style.opacity=0;setTimeout(function(){im.src=D[cur].b;im.style.opacity=1},120);cap.textContent=D[cur].c||'';ct.textContent=(cur+1)+' / '+D.length;if(DL){dl.href=D[cur].b;dl.download=D[cur].n||'photo.jpg';dl.style.display=''}else dl.style.display='none'}" +
    "function hide(){lb.classList.remove('on');stop()}function stop(){if(timer){clearInterval(timer);timer=null}pl.textContent=T.play}function play(){if(timer){stop();return}if(!lb.classList.contains('on'))show(cur);pl.textContent=T.pause;timer=setInterval(function(){show(cur+1)},4000)}" +
    "document.getElementById('all').onclick=function(){show(0);play()};pl.onclick=play;document.getElementById('x').onclick=hide;document.getElementById('pv').onclick=function(){stop();show(cur-1)};document.getElementById('nx').onclick=function(){stop();show(cur+1)};" +
    "document.getElementById('fs').onclick=function(){var e=document.documentElement;if(document.fullscreenElement)document.exitFullscreen();else if(e.requestFullscreen)e.requestFullscreen()};" +
    "document.addEventListener('keydown',function(e){if(!lb.classList.contains('on'))return;if(e.key==='ArrowRight'){stop();show(cur+1)}else if(e.key==='ArrowLeft'){stop();show(cur-1)}else if(e.key==='Escape')hide();else if(e.key===' '){e.preventDefault();play()}});" +
    "var sx=null;lb.addEventListener('touchstart',function(e){sx=e.touches[0].clientX});lb.addEventListener('touchend',function(e){if(sx==null)return;var d=e.changedTouches[0].clientX-sx;if(Math.abs(d)>50){stop();show(cur+(d<0?1:-1))}sx=null});";
  return "<!DOCTYPE html><html lang='" + (o.lang === "en" ? "en" : "fr") + "'><head><meta charset='utf-8'><meta name='viewport' content='width=device-width,initial-scale=1'><title>" + esc(o.title) + "</title><style>" + css + "</style></head><body>" +
    "<header><h1>" + esc(o.title) + "</h1>" + (o.sub ? "<div class='sub'>" + esc(o.sub).replace(/\n/g, "<br>") + "</div>" : "") + "<div class='cnt'>" + o.items.length + " " + t.n + "</div><div class='bar'><button id='all'>" + t.play + "</button></div></header>" +
    "<div class='grid' id='g'></div><footer>" + esc(o.credit || t.made) + "</footer>" +
    "<div id='lb'><div id='lbtop'><span id='ct'></span><span class='r'><button id='pl'>" + t.play + "</button><button id='fs'>" + t.fs + "</button><a id='dl' href='#'><button>" + t.dl + "</button></a><button id='x'>" + t.close + "</button></span></div>" +
    "<div id='lbimg'><button class='nv l' id='pv'>‹</button><img id='im' alt=''><button class='nv r' id='nx'>›</button></div><div id='lbcap'><span id='cap'></span></div><div id='keys'>" + t.keys + "</div></div>" +
    "<script>" + js + "<\/script></body></html>";
}

window.RPALB = {makePdf: makePdf, makeBook: makeBook, makeVideo: makeVideo, buildWeb: buildWeb};
})();
