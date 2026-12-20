/* Regard Pur - galerie pour le client (comme la galerie d'Aftershoot, mais sans serveur ni abonnement).
   build() fabrique UNE page HTML autonome (photos comprises) : le client l'ouvre dans son navigateur, met un coeur sur
   ses photos preferees, ecrit un mot s'il veut, puis renvoie ses choix (e-mail, copier-coller ou petit fichier).
   parse() relit ces choix dans Regard Pur. Aucun chemin du PC n'est mis dans la page. */
(function () {
"use strict";
var TAG = "RP-CHOIX-1:";

function b64(str) { var u = new TextEncoder().encode(str), s = ""; for (var i = 0; i < u.length; i += 8192) s += String.fromCharCode.apply(null, u.subarray(i, i + 8192)); return btoa(s); }
function unb64(b) { var s = atob(b), u = new Uint8Array(s.length); for (var i = 0; i < s.length; i++) u[i] = s.charCodeAt(i); return new TextDecoder().decode(u); }
function escH(s) { return String(s == null ? "" : s).replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;").replace(/"/g, "&quot;"); }

/* lecture des choix renvoyes par le client : le code RP-CHOIX (meme coupe en plusieurs lignes par la messagerie),
   sinon les noms de fichiers ecrits dans le texte */
function parse(text, known) {
  text = String(text || "");
  var i = text.indexOf(TAG);
  if (i >= 0) {
    var rest = text.slice(i + TAG.length), m = rest.match(/^[\sA-Za-z0-9+\/=>]*/), raw = (m ? m[0] : "").replace(/[\s>]+/g, "");
    // le code se termine au premier caractere qui n'est pas du base64 ; on essaie en raccourcissant si la messagerie a colle du texte
    for (var cut = raw.length; cut > 8; cut--) {
      try { var o = JSON.parse(unb64(raw.slice(0, cut))); if (o && o.f) return {client: o.c || "", gid: o.g || "", files: o.f.map(function (id) { return {id: id, note: (o.n && o.n[id]) || ""}; })}; } catch (e) {}
      if (cut < raw.length - 400) break;
    }
  }
  // sans code : on cherche les noms des photos de la galerie dans le texte
  if (known && known.length) {
    var low = text.toLowerCase(), files = known.filter(function (k) { return k.name && low.indexOf(k.name.toLowerCase()) >= 0; }).map(function (k) { return {id: k.id, note: ""}; });
    if (files.length) { var cm = text.match(/Client\s*:\s*(.+)/i); return {client: cm ? cm[1].trim() : "", gid: "", files: files}; }
  }
  return null;
}

var TXT = {
  fr: {fav: "Mes favorites", all: "Toutes les photos", send: "Envoyer mes choix", sel: "photo(s) choisie(s)", none: "Touchez le cœur ♡ des photos que vous aimez.",
    note: "Un mot pour le photographe (recadrage, noir et blanc, tirage…)", dl: "Télécharger cette photo", prev: "Précédente", next: "Suivante", close: "Fermer",
    sendT: "Envoyer mes choix", name: "Votre nom", mail: "📧 Envoyer par e-mail", copy: "📋 Copier mes choix", file: "💾 Enregistrer le fichier",
    howTo: "Envoyez vos choix au photographe : par e-mail (bouton ci-dessous), ou copiez-les et collez-les dans un message, ou enregistrez le petit fichier et joignez-le.",
    copied: "Choix copiés : collez-les dans votre message.", nothing: "Vous n'avez encore choisi aucune photo.", long: "Liste longue : si le message est coupé, joignez aussi le fichier (bouton « Enregistrer le fichier »).",
    hdr: "Choix de photos", cl: "Client", ph: "photo(s)", keys: "← → pour changer de photo · F pour le cœur · Échap pour fermer", saved: "Vos choix sont gardés dans ce navigateur, vous pouvez revenir plus tard.", made: "Galerie créée avec Regard Pur"},
  en: {fav: "My favourites", all: "All photos", send: "Send my choices", sel: "photo(s) chosen", none: "Tap the heart ♡ on the photos you like.",
    note: "A note for the photographer (crop, black and white, print…)", dl: "Download this photo", prev: "Previous", next: "Next", close: "Close",
    sendT: "Send my choices", name: "Your name", mail: "📧 Send by e-mail", copy: "📋 Copy my choices", file: "💾 Save the file",
    howTo: "Send your choices to the photographer: by e-mail (button below), or copy them and paste them in a message, or save the small file and attach it.",
    copied: "Choices copied: paste them into your message.", nothing: "You have not chosen any photo yet.", long: "Long list: if the message is cut, also attach the file (« Save the file » button).",
    hdr: "Photo choices", cl: "Client", ph: "photo(s)", keys: "← → to change photo · F for the heart · Esc to close", saved: "Your choices are kept in this browser, you can come back later.", made: "Gallery made with Regard Pur"}
};

/* la page du client : tout est dedans (styles, photos, programme) ; elle marche sans internet */
function build(o) {
  var data = {gid: o.gid, title: o.title || "", msg: o.message || "", client: o.client || "", mail: o.email || "", dl: !!o.allowDl, lang: o.lang === "en" ? "en" : "fr", t: TXT[o.lang === "en" ? "en" : "fr"], tag: TAG,
    items: o.items.map(function (it) { return {id: it.id, name: it.name, w: it.w, h: it.h, th: it.th, big: it.big}; })};
  var json = JSON.stringify(data).replace(/</g, "\\u003c");
  return "<!doctype html>\n<html lang='" + data.lang + "'><head><meta charset='utf-8'><meta name='viewport' content='width=device-width,initial-scale=1'>" +
    "<meta name='robots' content='noindex'><title>" + escH(data.title || TXT[data.lang].hdr) + "</title><style>" + CSS + "</style></head><body>" +
    "<header><div class='hd'><h1 id='ti'></h1><p id='ms'></p></div><div class='bar'><button id='bAll' class='on'></button><button id='bFav'></button><span class='sp'></span><button id='bSend' class='pri'></button></div><p id='hint' class='small'></p></header>" +
    "<main id='grid'></main><footer class='small' id='ft'></footer>" +
    "<div id='lb' hidden><img id='lbI' alt=''><button id='lbP' class='nav' aria-label=''>‹</button><button id='lbN' class='nav' aria-label=''>›</button><button id='lbX' class='x' aria-label=''>✕</button>" +
    "<div class='lbBar'><button id='lbH' class='heart'>♡</button><span id='lbC'></span><textarea id='lbT' rows='1'></textarea><a id='lbD' class='btn' download hidden>⤓</a></div></div>" +
    "<div id='sd' hidden><div class='box'><h2 id='sdT'></h2><p id='sdH' class='small'></p><label><span id='sdNl'></span><input id='sdN' type='text'></label><textarea id='sdX' readonly rows='8'></textarea>" +
    "<p id='sdL' class='small warn' hidden></p><div class='row'><button id='sdM' class='pri'></button><button id='sdC'></button><button id='sdF'></button></div><div class='row'><button id='sdX2'>✕</button></div><p id='sdOk' class='small ok'></p></div></div>" +
    "<script type='application/json' id='data'>" + json + "</script><script>" + JS + "</script></body></html>";
}

var CSS = ":root{--bg:#121212;--bg2:#1c1c1c;--tx:#eee;--mut:#9a9a9a;--gold:#d8b45a;--line:#2e2e2e;--fav:#ff5a7a}" +
  "*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--tx);font:15px/1.45 system-ui,-apple-system,'Segoe UI',Roboto,sans-serif}" +
  "header{padding:22px 16px 8px;max-width:1400px;margin:0 auto}h1{margin:0;font-weight:600;font-size:26px;color:var(--gold)}#ms{margin:6px 0 0;white-space:pre-wrap;color:#ccc}" +
  ".bar{display:flex;gap:8px;align-items:center;flex-wrap:wrap;margin-top:14px}.sp{flex:1}button,.btn{background:var(--bg2);color:var(--tx);border:1px solid var(--line);border-radius:999px;padding:8px 14px;font:inherit;cursor:pointer;text-decoration:none}" +
  "button.on{border-color:var(--gold);color:var(--gold)}button.pri{background:var(--gold);color:#111;border-color:var(--gold);font-weight:600}.small{font-size:13px;color:var(--mut)}" +
  "main{display:grid;grid-template-columns:repeat(auto-fill,minmax(220px,1fr));gap:10px;padding:8px 16px 30px;max-width:1400px;margin:0 auto}" +
  ".t{position:relative;background:var(--bg2);border-radius:10px;overflow:hidden;cursor:zoom-in;aspect-ratio:3/2}.t img{width:100%;height:100%;object-fit:cover;display:block}" +
  ".t .heart{position:absolute;right:8px;bottom:8px}.heart{width:40px;height:40px;padding:0;border-radius:50%;font-size:22px;line-height:1;background:rgba(0,0,0,.55);border:1px solid rgba(255,255,255,.25);color:#fff}" +
  ".heart.f{color:var(--fav);border-color:var(--fav)}.t.f{outline:2px solid var(--fav)}.t .nm{position:absolute;left:8px;bottom:10px;font-size:11px;color:#ddd;text-shadow:0 1px 2px #000;opacity:.8}" +
  ".t .nt{position:absolute;left:8px;top:8px;background:rgba(0,0,0,.6);border-radius:6px;padding:1px 6px;font-size:12px}" +
  "#lb{position:fixed;inset:0;background:rgba(0,0,0,.94);z-index:9;display:flex;align-items:center;justify-content:center}#lb[hidden]{display:none}" +
  "#lbI{max-width:100vw;max-height:calc(100vh - 70px);object-fit:contain;user-select:none}.nav{position:absolute;top:45%;font-size:34px;width:52px;height:52px;padding:0;border-radius:50%;background:rgba(0,0,0,.5)}" +
  "#lbP{left:10px}#lbN{right:10px}.x{position:absolute;top:10px;right:10px}.lbBar{position:absolute;left:0;right:0;bottom:0;display:flex;gap:10px;align-items:center;padding:10px 14px;background:rgba(0,0,0,.6)}" +
  "#lbC{color:var(--mut);font-size:13px;white-space:nowrap}#lbT{flex:1;background:#1a1a1a;color:var(--tx);border:1px solid var(--line);border-radius:8px;padding:7px 9px;font:inherit;resize:none;min-width:0}" +
  "#sd{position:fixed;inset:0;background:rgba(0,0,0,.7);z-index:10;display:flex;align-items:center;justify-content:center;padding:16px}#sd[hidden]{display:none}" +
  ".box{background:var(--bg2);border:1px solid var(--line);border-radius:14px;padding:18px;max-width:560px;width:100%;max-height:100%;overflow:auto}.box h2{margin:0 0 6px;color:var(--gold)}" +
  ".box label{display:flex;flex-direction:column;gap:4px;margin:10px 0}.box input,.box textarea{background:#111;color:var(--tx);border:1px solid var(--line);border-radius:8px;padding:8px;font:inherit;width:100%}" +
  ".box textarea{font:12px/1.4 ui-monospace,Consolas,monospace}.row{display:flex;gap:8px;flex-wrap:wrap;margin-top:10px}.warn{color:#e8b04a}.ok{color:#7fd17f}" +
  "footer{text-align:center;padding:0 16px 24px}@media(max-width:600px){main{grid-template-columns:repeat(2,1fr);gap:6px;padding:6px 8px 24px}h1{font-size:21px}.lbBar{flex-wrap:wrap}#lbT{flex-basis:100%;order:3}}";

/* programme de la page du client (ecrit en ES5 : marche aussi sur les vieux telephones) */
var JS = "(function(){var D=JSON.parse(document.getElementById('data').textContent),T=D.t,$=function(i){return document.getElementById(i)},K='rpgal_'+D.gid,st={f:{},n:{},c:D.client||''};" +
  "try{var s=JSON.parse(localStorage.getItem(K));if(s&&s.f)st=s;}catch(e){}" +
  "function save(){try{localStorage.setItem(K,JSON.stringify(st));}catch(e){}}" +
  "var onlyFav=false,cur=-1,view=[];" +
  "$('ti').textContent=D.title||T.hdr;$('ms').textContent=D.msg||'';$('bAll').textContent=T.all;$('bSend').textContent=T.send;$('hint').textContent=T.none+' '+T.saved;$('ft').textContent=T.made;" +
  "$('lbT').placeholder=T.note;$('lbP').title=T.prev;$('lbN').title=T.next;$('lbX').title=T.close;$('lbD').title=T.dl;$('lb').title=T.keys;" +
  "$('sdT').textContent=T.sendT;$('sdH').textContent=T.howTo;$('sdNl').textContent=T.name;$('sdM').textContent=T.mail;$('sdC').textContent=T.copy;$('sdF').textContent=T.file;$('sdL').textContent=T.long;" +
  "function nFav(){return D.items.filter(function(it){return st.f[it.id];}).length;}" +
  "function counts(){$('bFav').textContent='\\u2665 '+T.fav+' ('+nFav()+')';$('bFav').className=onlyFav?'on':'';$('bAll').className=onlyFav?'':'on';}" +
  "function heart(b,on){b.textContent=on?'\\u2665':'\\u2661';b.className='heart'+(on?' f':'');}" +
  "function draw(){var g=$('grid');g.innerHTML='';view=D.items.filter(function(it){return !onlyFav||st.f[it.id];});" +
  "view.forEach(function(it,i){var d=document.createElement('div');d.className='t'+(st.f[it.id]?' f':'');d.style.aspectRatio=it.w+'/'+it.h;" +
  "var im=document.createElement('img');im.loading='lazy';im.alt=it.name;im.src=it.th;d.appendChild(im);" +
  "var nm=document.createElement('span');nm.className='nm';nm.textContent=it.name;d.appendChild(nm);" +
  "if(st.n[it.id]){var nt=document.createElement('span');nt.className='nt';nt.textContent='\\u270e';d.appendChild(nt);}" +
  "var h=document.createElement('button');heart(h,st.f[it.id]);h.onclick=function(e){e.stopPropagation();tog(it);};d.appendChild(h);" +
  "d.onclick=function(){open(i);};g.appendChild(d);});counts();}" +
  "function tog(it){if(st.f[it.id])delete st.f[it.id];else st.f[it.id]=1;save();if(cur>=0)show();draw();}" +
  "function open(i){cur=i;$('lb').hidden=false;show();}" +
  "function show(){var it=view[cur];if(!it)return close();$('lbI').src=it.big;$('lbI').alt=it.name;heart($('lbH'),st.f[it.id]);$('lbC').textContent=it.name+' \\u00b7 '+(cur+1)+' / '+view.length;" +
  "$('lbT').value=st.n[it.id]||'';if(D.dl){$('lbD').hidden=false;$('lbD').href=it.big;$('lbD').setAttribute('download',it.name.replace(/\\.[^.]+$/,'')+'.jpg');}}" +
  "function close(){$('lb').hidden=true;cur=-1;draw();}" +
  "function mv(d){if(!view.length)return;cur=(cur+d+view.length)%view.length;show();}" +
  "$('lbP').onclick=function(){mv(-1);};$('lbN').onclick=function(){mv(1);};$('lbX').onclick=close;$('lbH').onclick=function(){tog(view[cur]);};" +
  "$('lbT').oninput=function(){var it=view[cur];if(!it)return;var v=this.value.trim();if(v)st.n[it.id]=v;else delete st.n[it.id];save();};" +
  "$('lb').onclick=function(e){if(e.target===this)close();};" +
  "var x0=null;$('lb').addEventListener('touchstart',function(e){x0=e.touches[0].clientX;},{passive:true});" +
  "$('lb').addEventListener('touchend',function(e){if(x0==null)return;var dx=e.changedTouches[0].clientX-x0;x0=null;if(Math.abs(dx)>50)mv(dx<0?1:-1);});" +
  "document.addEventListener('keydown',function(e){if(!$('sd').hidden){if(e.key==='Escape')$('sd').hidden=true;return;}if($('lb').hidden||document.activeElement===$('lbT'))return;" +
  "if(e.key==='ArrowRight')mv(1);else if(e.key==='ArrowLeft')mv(-1);else if(e.key==='Escape')close();else if(e.key==='f'||e.key==='F')tog(view[cur]);});" +
  "$('bAll').onclick=function(){onlyFav=false;draw();};$('bFav').onclick=function(){onlyFav=true;draw();};" +
  "function b64(s){var u=new TextEncoder().encode(s),r='';for(var i=0;i<u.length;i+=8192)r+=String.fromCharCode.apply(null,u.subarray(i,i+8192));return btoa(r);}" +
  "function txt(){var f=D.items.filter(function(it){return st.f[it.id];}),n={};f.forEach(function(it){if(st.n[it.id])n[it.id]=st.n[it.id];});" +
  "var code=D.tag+b64(JSON.stringify({v:1,g:D.gid,c:st.c||'',f:f.map(function(it){return it.id;}),n:n}));" +
  "var L=[T.hdr+' \\u2014 '+(D.title||''),T.cl+' : '+(st.c||''),f.length+' '+T.ph+' :'];f.forEach(function(it){L.push('- '+it.name+(st.n[it.id]?' \\u2014 '+st.n[it.id]:''));});" +
  "L.push('');L.push(code);return{t:L.join('\\n'),n:f.length};}" +
  "function upd(){var r=txt();$('sdX').value=r.t;$('sdL').hidden=r.t.length<1800;$('sdOk').textContent=r.n?'':T.nothing;}" +
  "$('bSend').onclick=function(){$('sdN').value=st.c||'';upd();$('sdOk').textContent=nFav()?'':T.nothing;$('sd').hidden=false;};" +
  "$('sdN').oninput=function(){st.c=this.value.trim();save();upd();};$('sdX2').onclick=function(){$('sd').hidden=true;};$('sd').onclick=function(e){if(e.target===this)this.hidden=true;};" +
  "$('sdM').onclick=function(){var r=txt(),b=r.t.length>1800?r.t.split('\\n').slice(0,3).join('\\n')+'\\n\\n'+r.t.split('\\n').pop():r.t;" +
  "location.href='mailto:'+encodeURIComponent(D.mail||'')+'?subject='+encodeURIComponent(T.hdr+' \\u2014 '+(D.title||''))+'&body='+encodeURIComponent(b);};" +
  "$('sdC').onclick=function(){var t=txt().t;function ok(){$('sdOk').textContent=T.copied;}if(navigator.clipboard&&navigator.clipboard.writeText)navigator.clipboard.writeText(t).then(ok,function(){$('sdX').select();document.execCommand('copy');ok();});else{$('sdX').select();document.execCommand('copy');ok();}};" +
  "$('sdF').onclick=function(){var a=document.createElement('a'),u=URL.createObjectURL(new Blob([txt().t],{type:'text/plain'}));a.href=u;a.download='choix-'+((st.c||'client').replace(/[^\\w\\-]+/g,'_'))+'.txt';document.body.appendChild(a);a.click();setTimeout(function(){URL.revokeObjectURL(u);a.remove();},500);};" +
  "draw();})();";

window.RPGAL = {build: build, parse: parse, TAG: TAG, b64: b64};
})();
