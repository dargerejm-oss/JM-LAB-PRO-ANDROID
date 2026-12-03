#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
VHS VERS MP4 — transforme tes cassettes VHS en fichiers MP4.
Assistant en pages : branchements → carte de capture → réglages → enregistrement → résultat.
Développé par JM.DARGERE avec Claude Code.   Nécessite FFmpeg (fourni avec l'installateur).
"""
import os, re, sys, time, queue, threading, subprocess, shutil, datetime
import tkinter as tk
from tkinter import ttk, filedialog, messagebox

APP = "VHS VERS MP4"
INSTAGRAM = "https://www.instagram.com/jean_michel_dargere/"
CREDIT = "Développé par JM.DARGERE avec Claude Code"
W_COL = ['#455A64', '#1e88e5', '#fb8c00', '#c62828', '#2e7d32']
W_NAMES = ["1 · Branchements", "2 · La carte", "3 · Réglages", "4 · Enregistrer", "5 · Résultat"]
NOWIN = getattr(subprocess, 'CREATE_NO_WINDOW', 0)
TEST = os.environ.get('VHS_TEST') == '1'


def find_tool(name):
    exe = name + ('.exe' if sys.platform == 'win32' else '')
    bases = [getattr(sys, '_MEIPASS', ''), os.path.dirname(os.path.abspath(sys.argv[0])), os.path.dirname(os.path.abspath(__file__)), os.getcwd()]
    for b in bases:
        if b and os.path.isfile(os.path.join(b, exe)):
            return os.path.join(b, exe)
    return shutil.which(name)


def parse_dshow(text):
    """Liste des périphériques vidéo / audio dans la sortie « ffmpeg -list_devices true -f dshow -i dummy »."""
    vid, aud, sect = [], [], None
    for ln in text.splitlines():
        if 'Alternative name' in ln:
            continue
        if 'DirectShow video devices' in ln:
            sect = 'v'
            continue
        if 'DirectShow audio devices' in ln:
            sect = 'a'
            continue
        m = re.search(r'"([^"]+)"\s*\((video|audio|none)\)', ln)
        if m:
            kind = m.group(2)
            if kind == 'video' and m.group(1) not in vid:
                vid.append(m.group(1))
            elif kind == 'audio' and m.group(1) not in aud:
                aud.append(m.group(1))
            elif kind == 'none':
                (vid if sect == 'v' else aud).append(m.group(1)) if sect else None
            continue
        m = re.search(r'\]\s+"([^"]+)"\s*$', ln)
        if m and sect:
            (vid if sect == 'v' else aud).append(m.group(1))
    return vid, aud


def sec(hms):
    m = re.match(r'(\d+):(\d+):(\d+(?:\.\d+)?)', hms)
    return int(m.group(1)) * 3600 + int(m.group(2)) * 60 + float(m.group(3)) if m else 0.0


def nom_fichier(s):
    s = re.sub(r'[\\/:*?"<>|]+', ' ', s or '').strip().strip('.')
    return s or "Cassette"


def _bez(p0, p1, p2, p3, n=48):
    pts = []
    for i in range(n + 1):
        u = i / float(n)
        a, b, c, d = (1 - u) ** 3, 3 * u * (1 - u) ** 2, 3 * u * u * (1 - u), u ** 3
        pts.append((a * p0[0] + b * p1[0] + c * p2[0] + d * p3[0], a * p0[1] + b * p1[1] + c * p2[1] + d * p3[1]))
    return pts


HG_HAUT = _bez((120, 28), (120, 70), (88, 92), (80, 110))
HG_BAS = _bez((80, 110), (88, 128), (120, 150), (120, 192))
HG_CONT_H = HG_HAUT + [(150 - x, y) for x, y in reversed(HG_HAUT)]
HG_CONT_B = HG_BAS + [(150 - x, y) for x, y in reversed(HG_BAS)]


def _interp(tab, y):
    if y <= tab[0][1]:
        return tab[0][0]
    for (x0, y0), (x1, y1) in zip(tab, tab[1:]):
        if y <= y1:
            return x0 + (x1 - x0) * ((y - y0) / (y1 - y0) if y1 != y0 else 0)
    return tab[-1][0]


def _mix(c1, c2, f):
    a = [int(c1[i:i + 2], 16) for i in (1, 3, 5)]
    b = [int(c2[i:i + 2], 16) for i in (1, 3, 5)]
    return "#%02x%02x%02x" % tuple(int(a[i] + (b[i] - a[i]) * f) for i in range(3))


def _sand_color(f):
    stops = [(0.0, (229, 57, 53)), (0.45, (251, 140, 0)), (0.75, (253, 216, 53)), (1.0, (67, 160, 71))]
    f = max(0.0, min(1.0, f))
    for (f0, c0), (f1, c1) in zip(stops, stops[1:]):
        if f <= f1:
            k = (f - f0) / (f1 - f0)
            return "#%02x%02x%02x" % tuple(int(c0[j] + (c1[j] - c0[j]) * k) for j in range(3))
    return "#43a047"


def draw_sablier3d(c, ox, oy, k, f, running):
    """Sablier 3D (même dessin que NETTOYAGE ANDROID PRO) : sable rouge → orange → jaune → vert foncé."""
    def P(pts):
        out = []
        for x, y in pts:
            out += [ox + x * k, oy + y * k]
        return out

    def R(x0, y0, x1, y1, **kw):
        c.create_rectangle(ox + x0 * k, oy + y0 * k, ox + x1 * k, oy + y1 * k, **kw)
    f = max(0.0, min(1.0, f))
    col = _sand_color(f)
    clair = _mix(col, "#ffffff", 0.35)
    c.create_oval(ox + 14 * k, oy + 205 * k, ox + 136 * k, oy + 219 * k, fill="#0b1014", outline="")
    R(16, 196, 134, 212, fill="#7b4a1d", outline="#4e2c0e")
    R(16, 196, 134, 200, fill="#a1672f", outline="")
    c.create_polygon(P(HG_CONT_H), fill="#22313c", outline="")
    c.create_polygon(P(HG_CONT_B), fill="#22313c", outline="")
    pas = 1.5
    y = max(28.0, 110 - 82 * (1 - f))
    while y < 110:
        xr = _interp(HG_HAUT, y)
        xl = 150 - xr
        R(xl, y, xr, y + pas, fill=col, outline=col)
        R(xl, y, xl + (xr - xl) * 0.28, y + pas, fill=clair, outline=clair)
        y += pas
    if f > 0.004:
        bord, apex = 192 - 58 * f, 192 - 70 * f - 6
        mont = []
        for i in range(31):
            u = i / 30.0
            mx = (1 - u) ** 2 * 75 + 2 * u * (1 - u) * 100 + u * u * 130
            my = (1 - u) ** 2 * apex + 2 * u * (1 - u) * bord + u * u * bord
            mont.append((mx - 75, my))
        y = apex
        while y < 192:
            gl = _interp(HG_BAS, y) - 75
            hw = gl if y >= bord else min(gl, _interp(mont, y))
            hw = max(hw, 0.0)
            R(75 - hw, y, 75 + hw, y + pas, fill=col, outline=col)
            R(75 - hw, y, 75 - hw + 2 * hw * 0.28, y + pas, fill=clair, outline=clair)
            y += pas
    if running and 0 < f < 1:
        c.create_line(ox + 75 * k, oy + 108 * k, ox + 75 * k, oy + (192 - 70 * f - 6) * k, fill=col, width=2)
    c.create_polygon(P(HG_CONT_H), fill="", outline="#8fb9cc", width=2)
    c.create_polygon(P(HG_CONT_B), fill="", outline="#8fb9cc", width=2)
    c.create_line(P(_bez((40, 36), (42, 66), (60, 84), (66, 104), 12)), fill="#e8f4fa", width=3, smooth=True)
    R(18, 14, 132, 30, fill="#7b4a1d", outline="#4e2c0e")
    R(18, 14, 132, 18, fill="#a1672f", outline="")
    R(18, 27, 132, 30, fill="#4e2c0e", outline="")


def fmt_dur(sec):
    if sec is None or sec < 0:
        return "--:--"
    sec = int(sec)
    h, r = divmod(sec, 3600)
    m, s_ = divmod(r, 60)
    return "%d:%02d:%02d" % (h, m, s_) if h else "%02d:%02d" % (m, s_)


class RunnerPro(tk.Canvas):
    """Sablier 3D + grosse barre (bleue pendant le travail, verte à la fin) + % + temps écoulé + temps restant.
    Même interface que l'ancien « petit coureur » (reset / set / finish / wait_on / wait_off)."""

    def __init__(self, master, **kw):
        super().__init__(master, height=96, bg='#1d272f', highlightthickness=0, **kw)
        self.pct, self.step, self.done = 0.0, 0, False
        self.wait = None
        self.t0 = None
        self.t1 = None
        self.bind('<Configure>', lambda e: self.redraw())
        self._tick()

    def _tick(self):
        try:
            if self.t0 and not self.done and self.t1 is None:
                self.redraw()
            self.after(500, self._tick)
        except tk.TclError:
            pass

    def wait_on(self, label, t0, maxsec):
        self.wait = (label, t0, float(maxsec))
        self.redraw()

    def wait_off(self):
        if self.wait:
            self.wait = None
            self.redraw()

    def set(self, pct):
        if self.t0 is None:
            self.t0 = time.time()
        self.pct = max(0.0, min(100.0, pct))
        self.step += 1
        self.done = False
        self.redraw()

    def finish(self):
        if self.t0 is None:
            self.t0 = time.time()
        self.pct, self.done = 100.0, True
        self.t1 = time.time()
        self.redraw()

    def reset(self):
        self.pct, self.step, self.done = 0.0, 0, False
        self.t0, self.t1 = time.time(), None
        self.redraw()

    def redraw(self):
        self.delete('all')
        W = self.winfo_width() or 900
        k = 0.40
        draw_sablier3d(self, 10, 2, k, self.pct / 100.0, bool(self.t0) and not self.done)
        x0, x1 = 90, W - 20
        yb0, yb1 = 54, 78
        self.create_rectangle(x0, yb0, x1, yb1, fill='#33414b', outline='#5d6f7b')
        xe = x0 + (x1 - x0) * self.pct / 100.0
        self.create_rectangle(x0, yb0, xe, yb1, fill='#2e9e3e' if self.done else '#1976d2', outline='')
        self.create_text(x0, 24, text="%d %%" % int(self.pct), anchor='w', font=('Segoe UI', 22, 'bold'), fill='white')
        now = self.t1 or time.time()
        el = (now - self.t0) if self.t0 else 0
        reste = None
        if self.done:
            reste = 0
        elif self.t0 and self.pct > 3 and el > 2:
            reste = el * (100.0 - self.pct) / self.pct
        self.create_text(x0 + 150, 18, text="⏱ ÉCOULÉ  " + fmt_dur(el if self.t0 else 0), anchor='w',
                         font=('Consolas', 14, 'bold'), fill='#80DEEA')
        self.create_text(x0 + 150, 42, text="⌛ RESTE  " + (fmt_dur(reste) if self.t0 else "--:--"), anchor='w',
                         font=('Consolas', 14, 'bold'), fill='#FFE082')
        if self.wait:
            label, t0, mx = self.wait
            e2 = max(0.0, time.time() - t0)
            self.create_text(W - 20, 28, anchor='e', fill='#FFCC80', font=('Segoe UI', 11, 'bold'),
                             text="%s · %d:%02d écoulées (max %d min)" % (label, e2 // 60, e2 % 60, mx // 60))
            fr = min(1.0, e2 / mx) if mx else 0.0
            self.create_rectangle(x0, 84, x1, 90, fill='#5d4037', outline='')
            self.create_rectangle(x0, 84, x0 + (x1 - x0) * fr, 90, fill='#fb8c00', outline='')




W_TITRES = ["Branche ton magnétoscope", "Choisis ta carte de capture", "Réglages de l'enregistrement", "Enregistre ta cassette", "Ta vidéo est prête"]
W_EXPL = [
    "Avant de commencer, branche le magnétoscope à la carte USB comme sur le schéma, puis la carte au PC. Rien d'autre à faire ici.",
    "Clique sur « Chercher ma carte ». Le logiciel trouve tout seul la carte et le son. Clique ensuite sur « Voir l'image » pour vérifier que la cassette s'affiche.",
    "Donne un nom à la cassette, choisis la durée et le dossier où mettre le fichier MP4. Les réglages proposés conviennent à presque tout le monde.",
    "1) Rembobine la cassette.  2) Clique sur « ENREGISTRER ».  3) Appuie sur PLAY sur le magnétoscope.  Le logiciel s'arrête tout seul à la fin de la cassette.",
    "Voici ton fichier MP4. Tu peux le regarder tout de suite, ouvrir son dossier, ou passer à la cassette suivante.",
]
W_AIDE = [
    "Branchements :\n• Magnétoscope (sortie jaune / blanc / rouge, ou Péritel avec adaptateur) → carte de capture USB.\n"
    "• Jaune = image, blanc et rouge = son gauche et droit.\n• Carte USB → ordinateur.\n• Allume le magnétoscope et mets une cassette.\n\n"
    "Cassettes françaises : souvent en SECAM. Il faut un magnétoscope PAL/SECAM pour avoir la couleur.",
    "« Chercher ma carte » demande à Windows la liste des cartes vidéo et des micros.\n"
    "Choisis dans la liste la carte « USB Video » (ou « AV TO USB ») et le son « USB Audio ».\n"
    "« Voir l'image » ouvre une petite fenêtre avec l'image du magnétoscope (sans son, pour éviter l'écho). Mets la cassette en lecture pour voir.\n"
    "Pas d'image ? Essaie un autre port USB, ou un autre nom dans la liste.",
    "• Qualité : « Normale » = fichier plus petit, « Haute » = meilleure image, fichier un peu plus gros.\n"
    "• Redresser l'image (désentrelacer) : supprime l'effet de lignes qui bougent sur les mouvements. À laisser coché.\n"
    "• Réduire le bruit : adoucit le grain des vieilles cassettes (un peu plus long).\n"
    "• Arrêt automatique : le logiciel s'arrête quand l'image reste figée ou bleue 20 secondes (fin de cassette).\n"
    "• Durée de la cassette : sert à afficher l'avancement et à s'arrêter au plus tard.",
    "Le bandeau et le sablier montrent l'avancement. Le temps est celui de la cassette (pas plus vite que la lecture).\n"
    "STOP arrête et garde ce qui est déjà enregistré. Ne mets pas l'ordinateur en veille pendant l'enregistrement.\n"
    "Une cassette enregistrée est faite d'un seul fichier : tu pourras le couper ensuite avec COUPE VIDEO PRO.",
    "Le fichier est un MP4 (H.264 + AAC) lisible partout : PC, téléphone, télé.\nLa cassette d'origine n'est jamais modifiée.",
]
PRESETS = {"Normale (fichier plus petit)": 22, "Haute (recommandée)": 19, "Très haute (gros fichier)": 16}
DUREES = {"1 heure (E-60)": 60, "2 heures (E-120)": 120, "3 heures (E-180)": 180, "4 heures (E-240)": 240, "Je ne sais pas (arrêt manuel)": 0}
NORMES = {"PAL / SECAM (Europe, Thaïlande) — 720×576": ("720x576", "25"), "NTSC (USA, Japon) — 720×480": ("720x480", "30000/1001")}


class App(tk.Tk):
    NP = 5

    def __init__(self):
        super().__init__()
        self.page, self.maxpage = 0, 0
        self.proc = None
        self.q = queue.Queue()
        self.recording = False
        self.v_video = tk.StringVar()
        self.v_audio = tk.StringVar()
        self.v_norme = tk.StringVar(value=list(NORMES)[0])
        self.v_titre = tk.StringVar(value="Cassette 1")
        self.v_dur = tk.StringVar(value=list(DUREES)[1])
        self.v_qual = tk.StringVar(value=list(PRESETS)[1])
        self.v_out = tk.StringVar(value=os.path.join(os.path.expanduser('~'), 'Videos', 'VHS'))
        self.v_deint = tk.BooleanVar(value=True)
        self.v_denoise = tk.BooleanVar(value=False)
        self.v_autostop = tk.BooleanVar(value=True)
        self.v_sound = tk.BooleanVar(value=True)
        self.result = None
        self.ffmpeg = find_tool('ffmpeg')
        self.ffplay = find_tool('ffplay')
        self.ffprobe = find_tool('ffprobe')
        self.build_ui()
        self.show_page(0)
        self.after(150, self.pump)
        self.protocol('WM_DELETE_WINDOW', self.quit_app)

    # ------------------------------------------------------------------ interface
    def build_ui(self):
        try:
            sw, sh = self.winfo_screenwidth(), self.winfo_screenheight()
            self.geometry("%dx%d+0+0" % (min(1200, sw - 10), min(780, sh - 70)))
            self.minsize(min(940, sw - 10), min(600, sh - 70))
            if not TEST:
                self.state('zoomed')
        except Exception:
            pass
        self.title(APP + "  —  JM.DARGERE")
        h = tk.Frame(self, bg='#1d272f')
        h.pack(fill='x')
        g = tk.Frame(h, bg='#1d272f')
        g.pack(side='left', padx=12, pady=4)
        tk.Label(g, text="📼 VHS VERS MP4", bg='#1d272f', fg='white', font=('Segoe UI', 20, 'bold')).pack(anchor='w')
        c = tk.Frame(g, bg='#1d272f')
        c.pack(anchor='w')
        tk.Label(c, text=CREDIT + " · ", bg='#1d272f', fg='#B0BEC5', font=('Segoe UI', 10)).pack(side='left')
        ig = tk.Label(c, text="@jean_michel_dargere", bg='#1d272f', fg='#FFCC80', cursor='hand2', font=('Segoe UI', 10, 'underline'))
        ig.pack(side='left')
        ig.bind('<Button-1>', lambda e: self.open_url(INSTAGRAM))
        r = tk.Frame(h, bg='#1d272f')
        r.pack(side='right', padx=10)
        tk.Button(r, text="📖 Mode d'emploi (PDF)", bg='#5D4037', fg='white', font=('Segoe UI', 11, 'bold'), relief='flat', padx=10, pady=6,
                  command=self.open_pdf).pack(side='right', padx=4)
        tk.Button(r, text="❓ Aide", bg='#F9A825', fg='black', font=('Segoe UI', 13, 'bold'), relief='flat', padx=14, pady=6,
                  command=self.show_help).pack(side='right', padx=4)
        sb = tk.Frame(self)
        sb.pack(fill='x', padx=8, pady=(6, 0))
        self.tab_btns = []
        for i, nm in enumerate(W_NAMES):
            b = tk.Button(sb, text=nm, bg=W_COL[i], fg='white', activebackground=W_COL[i], activeforeground='white',
                          font=('Segoe UI', 12, 'bold'), relief='raised', bd=3, pady=5, command=lambda k=i: self.goto(k))
            b.pack(side='left', fill='x', expand=True, padx=2)
            self.tab_btns.append(b)
        self.pied = tk.Frame(self, bg='#1d272f')
        self.pied.pack(fill='x', side='bottom')
        self.b_prec = tk.Button(self.pied, text="◀ Précédent", bg='#455A64', fg='white', font=('Segoe UI', 14, 'bold'), relief='flat',
                                padx=20, pady=8, command=lambda: self.goto(self.page - 1))
        self.b_prec.pack(side='left', padx=10, pady=6)
        self.btn_next = tk.Button(self.pied, text="Suivant ▶", bg='#2e7d32', fg='white', font=('Segoe UI', 15, 'bold'), relief='flat',
                                  padx=30, pady=8, command=lambda: self.goto(self.page + 1))
        self.btn_next.pack(side='right', padx=10, pady=6)
        self.lbl_guide = tk.Label(self.pied, text="", bg='#1d272f', fg='#FFE082', font=('Segoe UI', 11, 'bold'), anchor='e', justify='right', wraplength=700)
        self.lbl_guide.pack(side='right', padx=10)
        bot = tk.Frame(self, bd=2, relief='groove', padx=6, pady=2, bg='#1d272f')
        bot.pack(fill='x', side='bottom')
        top = tk.Frame(bot, bg='#1d272f')
        top.pack(fill='x')
        self.banner = tk.Label(top, text="PRÊT", bg='#cfd8dc', fg='#37474f', font=('Segoe UI', 15, 'bold'), pady=1)
        self.banner.pack(side='left', fill='x', expand=True)
        self.btn_stop = tk.Button(top, text="■  STOP", bg='#c62828', fg='white', activebackground='#b71c1c', activeforeground='white',
                                  font=('Segoe UI', 13, 'bold'), padx=18, command=self.stop_rec)
        self.btn_stop.pack(side='right', padx=(8, 0))
        self.runner = RunnerPro(bot)
        self.runner.pack(fill='x', pady=(3, 1))
        self.msg = tk.Label(bot, text="", anchor='w', font=('Segoe UI', 10), bg='#1d272f', fg='#ECEFF1')
        self.msg.pack(fill='x')
        self.body = tk.Frame(self)
        self.body.pack(fill='both', expand=True)
        self.body.rowconfigure(0, weight=1)
        self.body.columnconfigure(0, weight=1)
        self.pages = []
        for i in range(self.NP):
            f = tk.Frame(self.body)
            f.grid(row=0, column=0, sticky='nsew')
            self.pages.append(f)
        for i, fn in enumerate((self._p0, self._p1, self._p2, self._p3, self._p4)):
            fn(self.pages[i])

    def open_url(self, u):
        try:
            import webbrowser
            webbrowser.open(u)
        except Exception:
            pass

    def _bar(self, p, i):
        b = tk.Frame(p, bg=W_COL[i])
        b.pack(fill='x')
        tk.Label(b, text=W_TITRES[i], bg=b['bg'], fg='white', font=('Segoe UI', 20, 'bold'), anchor='w', padx=12, pady=4).pack(side='left')
        tk.Label(p, text=W_EXPL[i], font=('Segoe UI', 11), anchor='w', justify='left', wraplength=1100, padx=10, pady=4).pack(fill='x')

    def _big(self, parent, text, color, cmd, size=16, **kw):
        return tk.Button(parent, text=text, bg=color, fg='white', activebackground=color, activeforeground='white',
                         font=('Segoe UI', size, 'bold'), relief='raised', bd=3, cursor='hand2', command=cmd, **kw)

    # ------------------------------------------------------------------ page 0 : branchements
    def _p0(self, p):
        self._bar(p, 0)
        cv = tk.Canvas(p, height=205, bg='white', highlightthickness=1, highlightbackground='#cfd8dc')
        cv.pack(fill='x', padx=14, pady=8)
        self.after(100, lambda: self._schema(cv))
        cv.bind('<Configure>', lambda e: self._schema(cv))
        row = tk.Frame(p)
        row.pack(fill='x', padx=14)
        info = ("🛒 Il te faut :  ① un magnétoscope VHS qui fonctionne   ② une carte de capture USB (« AV to USB », 10 à 25 €)   "
                "③ les câbles jaune / blanc / rouge   ④ ton PC.\n"
                "⚠ Cassettes françaises (SECAM) : prends un magnétoscope PAL/SECAM pour avoir la couleur.  "
                "Les cassettes se dégradent avec le temps : numérise les plus précieuses en premier.")
        tk.Label(row, text=info, justify='left', anchor='w', wraplength=1100, font=('Segoe UI', 11), fg='#37474f').pack(fill='x')
        self.lbl_ff = tk.Label(p, text="", font=('Segoe UI', 11, 'bold'), anchor='w', padx=14)
        self.lbl_ff.pack(fill='x', pady=4)
        self._big(p, "✔  C'est branché  →  continuer", '#2e7d32', lambda: self.goto(1), 18, padx=30, pady=8).pack(pady=6)
        self.after(300, self._check_ffmpeg)

    def _schema(self, c):
        c.delete('all')
        W = c.winfo_width() or 1000
        xs = [W * 0.14, W * 0.50, W * 0.86]

        def box(x, y, w, h, fill, txt, sub):
            c.create_rectangle(x - w / 2, y - h / 2, x + w / 2, y + h / 2, fill=fill, outline='#263238', width=3)
            c.create_text(x, y - 8, text=txt, font=('Segoe UI', 14, 'bold'), fill='white')
            c.create_text(x, y + 18, text=sub, font=('Segoe UI', 10), fill='#ECEFF1')
        box(xs[0], 125, 190, 110, '#455A64', "📼 Magnétoscope", "avec la cassette")
        box(xs[1], 125, 190, 110, '#1e88e5', "🔌 Carte USB", "« AV to USB »")
        box(xs[2], 125, 190, 110, '#2e7d32', "💻 Ton PC", "port USB")
        for k, (col, nm, dy) in enumerate((('#fdd835', 'jaune : image', -22), ('#eeeeee', 'blanc : son G', 0), ('#e53935', 'rouge : son D', 22))):
            c.create_line(xs[0] + 95, 125 + dy, xs[1] - 95, 125 + dy, fill=col, width=7)
            c.create_text((xs[0] + xs[1]) / 2, 125 + dy - 9, text=nm, font=('Segoe UI', 9, 'bold'), fill='#37474f') if k != 1 else None
        c.create_text((xs[0] + xs[1]) / 2, 125 + 22 + 16, text="câbles jaune / blanc / rouge", font=('Segoe UI', 10, 'italic'), fill='#455A64')
        c.create_line(xs[1] + 95, 125, xs[2] - 95, 125, fill='#37474f', width=7)
        c.create_text((xs[1] + xs[2]) / 2, 108, text="câble USB", font=('Segoe UI', 10, 'bold'), fill='#37474f')
        c.create_text(W / 2, 22, text="Schéma de branchement", font=('Segoe UI', 13, 'bold'), fill='#263238')

    def _check_ffmpeg(self):
        if self.ffmpeg:
            self.lbl_ff.config(text="✔ Le moteur vidéo (FFmpeg) est présent.", fg='#2e7d32')
        else:
            self.lbl_ff.config(text="⛔ Le moteur vidéo (FFmpeg) est introuvable : réinstalle le logiciel avec son installateur.", fg='#c62828')

    # ------------------------------------------------------------------ page 1 : carte
    def _p1(self, p):
        self._bar(p, 1)
        self._big(p, "🔍  Chercher ma carte", '#1e88e5', self.find_devices, 18, padx=24, pady=8).pack(pady=8)
        f = tk.Frame(p)
        f.pack(padx=20, pady=6, fill='x')
        f.columnconfigure(1, weight=1)
        tk.Label(f, text="Carte vidéo :", font=('Segoe UI', 13, 'bold')).grid(row=0, column=0, sticky='w', pady=6)
        self.cb_v = ttk.Combobox(f, textvariable=self.v_video, font=('Segoe UI', 13), state='readonly')
        self.cb_v.grid(row=0, column=1, sticky='ew', padx=8)
        tk.Label(f, text="Son :", font=('Segoe UI', 13, 'bold')).grid(row=1, column=0, sticky='w', pady=6)
        self.cb_a = ttk.Combobox(f, textvariable=self.v_audio, font=('Segoe UI', 13), state='readonly')
        self.cb_a.grid(row=1, column=1, sticky='ew', padx=8)
        tk.Label(f, text="Norme :", font=('Segoe UI', 13, 'bold')).grid(row=2, column=0, sticky='w', pady=6)
        ttk.Combobox(f, textvariable=self.v_norme, values=list(NORMES), font=('Segoe UI', 13), state='readonly').grid(row=2, column=1, sticky='ew', padx=8)
        self.lbl_dev = tk.Label(p, text="", font=('Segoe UI', 12, 'bold'), anchor='w', padx=20, justify='left', wraplength=1100)
        self.lbl_dev.pack(fill='x')
        self._big(p, "👁  Voir l'image", '#fb8c00', self.preview, 16, padx=20, pady=6).pack(pady=8)
        tk.Label(p, text="Mets la cassette en lecture sur le magnétoscope : l'image doit apparaître dans la petite fenêtre. "
                         "Ferme la fenêtre avec la croix quand c'est bon.", fg='#666', font=('Segoe UI', 10)).pack()

    def find_devices(self):
        if not self.ffmpeg:
            self.lbl_dev.config(text="⛔ FFmpeg introuvable.", fg='#c62828')
            return
        if TEST:
            vid, aud = ["USB Video (test)"], ["Microphone USB (test)"]
        else:
            try:
                r = subprocess.run([self.ffmpeg, '-hide_banner', '-list_devices', 'true', '-f', 'dshow', '-i', 'dummy'],
                                   capture_output=True, text=True, encoding='utf-8', errors='replace', timeout=25, creationflags=NOWIN)
                vid, aud = parse_dshow(r.stdout + "\n" + r.stderr)
            except Exception as e:
                self.lbl_dev.config(text="⛔ Impossible de lister les cartes : %s" % e, fg='#c62828')
                return
        self.cb_v['values'], self.cb_a['values'] = vid, aud

        def pick(lst, words):
            for w in words:
                for x in lst:
                    if w in x.lower():
                        return x
            return lst[0] if lst else ''
        self.v_video.set(pick(vid, ('usb', 'av', 'capture', 'video grabber', 'grabber')))
        self.v_audio.set(pick(aud, ('usb', 'av', 'capture', 'grabber', 'digital')))
        if vid:
            self.lbl_dev.config(text="✔ %d carte(s) vidéo et %d entrée(s) son trouvées. Vérifie les noms ci-dessus." % (len(vid), len(aud)), fg='#2e7d32')
        else:
            self.lbl_dev.config(text="⛔ Aucune carte trouvée. Vérifie que la carte USB est bien branchée (essaie un autre port USB), puis clique de nouveau.", fg='#c62828')

    def _src_args(self, preview=False):
        size, fps = NORMES.get(self.v_norme.get(), list(NORMES.values())[0])
        if TEST:
            return ['-f', 'lavfi', '-i', 'testsrc2=s=%s:r=25:d=4,tpad=stop_mode=clone:stop_duration=60' % size,
                    '-f', 'lavfi', '-i', 'sine=frequency=440:duration=64']
        dev = 'video=%s' % self.v_video.get()
        if self.v_audio.get() and not preview:
            dev += ':audio=%s' % self.v_audio.get()
        return ['-f', 'dshow', '-rtbufsize', '512M', '-video_size', size, '-framerate', fps, '-i', dev]

    def preview(self):
        if not self.v_video.get():
            self.lbl_dev.config(text="⛔ Clique d'abord sur « Chercher ma carte ».", fg='#c62828')
            return
        if not self.ffplay:
            self.lbl_dev.config(text="⛔ Le lecteur d'aperçu (ffplay) est introuvable.", fg='#c62828')
            return
        size, fps = NORMES.get(self.v_norme.get(), list(NORMES.values())[0])
        cmd = [self.ffplay, '-hide_banner', '-loglevel', 'error', '-window_title', "Aperçu — ferme avec la croix", '-f', 'dshow',
               '-rtbufsize', '256M', '-video_size', size, '-framerate', fps, '-fflags', 'nobuffer', '-i', 'video=%s' % self.v_video.get(),
               '-vf', 'yadif']
        try:
            subprocess.Popen(cmd, creationflags=NOWIN)
        except Exception as e:
            self.lbl_dev.config(text="⛔ L'aperçu ne démarre pas : %s" % e, fg='#c62828')

    # ------------------------------------------------------------------ page 2 : réglages
    def _p2(self, p):
        self._bar(p, 2)
        f = tk.Frame(p)
        f.pack(fill='x', padx=20, pady=6)
        f.columnconfigure(1, weight=1)
        tk.Label(f, text="Nom de la cassette :", font=('Segoe UI', 13, 'bold')).grid(row=0, column=0, sticky='w', pady=6)
        tk.Entry(f, textvariable=self.v_titre, font=('Segoe UI', 14)).grid(row=0, column=1, sticky='ew', padx=8, ipady=4)
        tk.Label(f, text="Durée de la cassette :", font=('Segoe UI', 13, 'bold')).grid(row=1, column=0, sticky='w', pady=6)
        ttk.Combobox(f, textvariable=self.v_dur, values=list(DUREES), font=('Segoe UI', 13), state='readonly').grid(row=1, column=1, sticky='ew', padx=8)
        tk.Label(f, text="Qualité :", font=('Segoe UI', 13, 'bold')).grid(row=2, column=0, sticky='w', pady=6)
        ttk.Combobox(f, textvariable=self.v_qual, values=list(PRESETS), font=('Segoe UI', 13), state='readonly').grid(row=2, column=1, sticky='ew', padx=8)
        tk.Label(f, text="Dossier des vidéos :", font=('Segoe UI', 13, 'bold')).grid(row=3, column=0, sticky='w', pady=6)
        o = tk.Frame(f)
        o.grid(row=3, column=1, sticky='ew', padx=8)
        tk.Entry(o, textvariable=self.v_out, font=('Segoe UI', 11)).pack(side='left', fill='x', expand=True, ipady=4)
        tk.Button(o, text="Choisir…", font=('Segoe UI', 11, 'bold'), command=self.pick_out).pack(side='left', padx=6)
        lf = tk.LabelFrame(p, text=" Options ", font=('Segoe UI', 11, 'bold'), padx=12, pady=6)
        lf.pack(fill='x', padx=20, pady=10)
        for txt, var in (("Redresser l'image (supprime l'effet de lignes qui bougent)", self.v_deint),
                         ("Arrêt automatique quand l'image reste figée ou bleue 20 secondes (fin de cassette)", self.v_autostop),
                         ("Réduire le bruit (adoucit le grain des vieilles cassettes, un peu plus long)", self.v_denoise),
                         ("Faire un bip et mettre la fenêtre au premier plan à la fin", self.v_sound)):
            tk.Checkbutton(lf, text=txt, variable=var, font=('Segoe UI', 12), anchor='w').pack(anchor='w')
        self.lbl_disk = tk.Label(p, text="", font=('Segoe UI', 11), fg='#37474f', anchor='w', padx=20)
        self.lbl_disk.pack(fill='x')

    def pick_out(self):
        d = filedialog.askdirectory(title="Dossier des vidéos")
        if d:
            self.v_out.set(d)
            self.upd_disk()

    def upd_disk(self):
        try:
            d = self.v_out.get()
            while d and not os.path.isdir(d):
                d = os.path.dirname(d)
            free = shutil.disk_usage(d or '.').free / 1e9
            mins = DUREES.get(self.v_dur.get(), 0) or 120
            need = mins * 0.12 * 2
            self.lbl_disk.config(text="💾 Place libre : %.0f Go. Il faut environ %.0f Go pour une cassette de %d minutes (enregistrement + MP4)." % (free, need, mins),
                                 fg='#2e7d32' if free > need * 1.2 else '#c62828')
        except Exception:
            pass

    # ------------------------------------------------------------------ page 3 : enregistrer
    def _p3(self, p):
        self._bar(p, 3)
        self.big_rec = self._big(p, "●  ENREGISTRER", '#c62828', self.start_rec, 30, padx=60, pady=18)
        self.big_rec.pack(pady=18)
        self.lbl_state = tk.Label(p, text="Prêt. Rembobine la cassette, clique sur ENREGISTRER, puis appuie sur PLAY.", font=('Segoe UI', 15, 'bold'),
                                  fg='#37474f', wraplength=1100, justify='center')
        self.lbl_state.pack(pady=8)
        self.lbl_stats = tk.Label(p, text="", font=('Consolas', 16, 'bold'), fg='#1565c0')
        self.lbl_stats.pack(pady=4)
        tk.Label(p, text="Ne mets pas l'ordinateur en veille. Tu peux arrêter à tout moment avec STOP : ce qui est enregistré est gardé.",
                 fg='#666', font=('Segoe UI', 10)).pack(pady=6)

    def start_rec(self):
        if self.recording:
            return
        if not self.ffmpeg:
            self.lbl_state.config(text="⛔ FFmpeg introuvable : réinstalle le logiciel.", fg='#c62828')
            return
        if not TEST and not self.v_video.get():
            self.lbl_state.config(text="⛔ Choisis d'abord ta carte (page 2).", fg='#c62828')
            return
        out = self.v_out.get().strip()
        try:
            os.makedirs(out, exist_ok=True)
        except OSError as e:
            self.lbl_state.config(text="⛔ Dossier impossible : %s" % e, fg='#c62828')
            return
        base = nom_fichier(self.v_titre.get())
        n, name = 1, base
        while os.path.exists(os.path.join(out, name + '.mp4')):
            n += 1
            name = "%s (%d)" % (base, n)
        self.final = os.path.join(out, name + '.mp4')
        self.tmp = os.path.join(out, name + '.enregistrement.mkv')
        mins = DUREES.get(self.v_dur.get(), 0)
        self.total = mins * 60 if mins else 0
        vf = []
        if self.v_deint.get():
            vf.append('yadif=0')
        if self.v_denoise.get():
            vf.append('hqdn3d=3:2:4:3')
        if self.v_autostop.get():
            vf.append('freezedetect=n=-60dB:d=%s' % os.environ.get('VHS_FREEZE', '20'))
        cmd = [self.ffmpeg, '-hide_banner', '-y'] + self._src_args()
        if vf:
            cmd += ['-vf', ','.join(vf)]
        cmd += ['-c:v', 'libx264', '-preset', 'veryfast', '-crf', str(PRESETS.get(self.v_qual.get(), 19)), '-pix_fmt', 'yuv420p',
                '-c:a', 'aac', '-b:a', '192k', '-af', 'aresample=async=1:first_pts=0']
        if self.total:
            cmd += ['-t', str(self.total + 120)]
        cmd += [self.tmp]
        self.freeze_at = None
        self.last_err = []
        try:
            self.proc = subprocess.Popen(cmd, stdin=subprocess.PIPE, stderr=subprocess.PIPE, stdout=subprocess.DEVNULL, creationflags=NOWIN)
        except Exception as e:
            self.lbl_state.config(text="⛔ L'enregistrement ne démarre pas : %s" % e, fg='#c62828')
            return
        self.recording = True
        self.stopped_by_user = False
        self.runner.reset()
        self.set_state('run')
        self.big_rec.config(state='disabled')
        self.lbl_state.config(text="● ENREGISTREMENT EN COURS — appuie sur PLAY sur le magnétoscope", fg='#c62828')
        threading.Thread(target=self._read_err, args=(self.proc,), daemon=True).start()

    def _read_err(self, proc):
        buf = b''
        while True:
            ch = proc.stderr.read(1)
            if not ch:
                break
            if ch in (b'\r', b'\n'):
                if buf:
                    self.q.put(('ln', buf.decode('utf-8', 'replace')))
                buf = b''
            else:
                buf += ch
        proc.wait()
        self.q.put(('end', proc.returncode))

    def stop_rec(self):
        if self.recording and self.proc:
            self.stopped_by_user = True
            self.send_q()
            self.msg.config(text="Arrêt en cours…")

    def send_q(self):
        try:
            self.proc.stdin.write(b'q')
            self.proc.stdin.flush()
        except Exception:
            try:
                self.proc.terminate()
            except Exception:
                pass

    def pump(self):
        try:
            while True:
                k, v = self.q.get_nowait()
                if k == 'ln':
                    self._line(v)
                elif k == 'end':
                    self._rec_end(v)
                elif k == 'fin':
                    self._finished(v)
                elif k == 'prog':
                    self.runner.set(v[0])
                    self.msg.config(text=v[1])
        except queue.Empty:
            pass
        self.after(150, self.pump)

    def _line(self, s):
        m = re.search(r'freeze_start:\s*([\d.]+)', s)
        if m and self.freeze_at is None and self.v_autostop.get():
            self.freeze_at = float(m.group(1))
            if self.freeze_at > 20:
                self.msg.config(text="Image figée détectée : fin de cassette, j'arrête.")
                self.send_q()
        m = re.search(r'time=(\d+:\d+:\d+(?:\.\d+)?).*?size=\s*(\d+)\s*[kK]i?B', s) or re.search(r'size=\s*(\d+)\s*[kK]i?B\s+time=(\d+:\d+:\d+(?:\.\d+)?)', s)
        if m and 'time=' in s:
            tm = re.search(r'time=(\d+:\d+:\d+(?:\.\d+)?)', s).group(1)
            sz = int(re.search(r'size=\s*(\d+)', s).group(1))
            el = sec(tm)
            self.cur_t = el
            pct = min(99.0, 100.0 * el / self.total) if self.total else min(99.0, (el / 60.0) % 100)
            self.runner.set(pct)
            self.lbl_stats.config(text="⏱ %s     💾 %.0f Mo" % (fmt_dur(el), sz / 1024.0))
            self.msg.config(text="Enregistrement : %s%s" % (fmt_dur(el), (" sur %s" % fmt_dur(self.total)) if self.total else ""))
            if self.total and el >= self.total + 60 and not self.stopped_by_user:
                self.stopped_by_user = True
                self.send_q()
        elif s.strip() and 'frame=' not in s:
            self.last_err = (self.last_err + [s.strip()])[-6:]

    def _rec_end(self, rc):
        self.recording = False
        if not os.path.isfile(self.tmp) or os.path.getsize(self.tmp) < 2000:
            self.set_state('stop')
            self.big_rec.config(state='normal')
            self.lbl_state.config(text="⛔ Rien n'a été enregistré. " + (" / ".join(self.last_err[-2:]) or "Vérifie la carte, le câble jaune et que le magnétoscope est en lecture."), fg='#c62828')
            self.runner.reset()
            return
        self.lbl_state.config(text="Création du fichier MP4…", fg='#1565c0')
        self.msg.config(text="Finalisation du MP4 (quelques secondes)…")
        cut = None
        if self.freeze_at and not (self.stopped_by_user and self.freeze_at is None):
            cut = max(1.0, self.freeze_at)
        threading.Thread(target=self._remux, args=(cut,), daemon=True).start()

    def _remux(self, cut):
        cmd = [self.ffmpeg, '-hide_banner', '-y', '-i', self.tmp, '-c', 'copy', '-movflags', '+faststart']
        if cut:
            cmd += ['-t', '%.2f' % cut]
        cmd += [self.final]
        try:
            r = subprocess.run(cmd, capture_output=True, creationflags=NOWIN, timeout=3600)
            ok = r.returncode == 0 and os.path.isfile(self.final)
        except Exception:
            ok = False
        res = {'ok': ok, 'cut': cut}
        if ok:
            try:
                os.remove(self.tmp)
            except OSError:
                pass
            res['size'] = os.path.getsize(self.final)
            res['dur'] = self._duration(self.final)
        self.q.put(('fin', res))

    def _duration(self, f):
        try:
            if self.ffprobe:
                r = subprocess.run([self.ffprobe, '-v', 'error', '-show_entries', 'format=duration', '-of', 'csv=p=0', f],
                                   capture_output=True, text=True, creationflags=NOWIN, timeout=30)
                return float(r.stdout.strip())
        except Exception:
            pass
        return getattr(self, 'cur_t', 0)

    def _finished(self, res):
        self.result = res
        self.big_rec.config(state='normal')
        if not res['ok']:
            self.set_state('stop')
            self.lbl_state.config(text="⚠ Le MP4 n'a pas pu être créé. L'enregistrement brut est ici : %s" % self.tmp, fg='#c62828')
            return
        self.runner.finish()
        self.set_state('done')
        self.lbl_state.config(text="✔ Enregistrement terminé.", fg='#2e7d32')
        self.fill_result()
        if self.v_sound.get():
            self.beep()
        self.goto(4)
        self.show_summary_win(res)

    def beep(self):
        try:
            import winsound
            for fr in (880, 1175, 1568):
                winsound.Beep(fr, 160)
        except Exception:
            try:
                self.bell()
            except Exception:
                pass
        try:
            self.attributes('-topmost', True)
            self.after(700, lambda: self.attributes('-topmost', False))
            self.lift()
        except Exception:
            pass

    def set_state(self, st):
        cfg = {'run': ("⏳ ENREGISTREMENT EN COURS…", '#fff59d', '#5d4037', 15), 'done': ("✔  TERMINÉ", '#2e7d32', 'white', 26),
               'stop': ("■  ARRÊTÉ", '#ef6c00', 'white', 22)}.get(st, ("PRÊT", '#cfd8dc', '#37474f', 15))
        self.banner.config(text=cfg[0], bg=cfg[1], fg=cfg[2], font=('Segoe UI', cfg[3], 'bold'))

    # ------------------------------------------------------------------ page 4 : résultat
    def _p4(self, p):
        self._bar(p, 4)
        self.lbl_res = tk.Label(p, text="Pas encore de vidéo.", font=('Segoe UI', 14), justify='left', anchor='w', wraplength=1100, padx=20)
        self.lbl_res.pack(fill='x', pady=10)
        b = tk.Frame(p)
        b.pack(pady=10)
        self._big(b, "▶  Regarder la vidéo", '#2e7d32', self.play, 18, padx=24, pady=10).pack(side='left', padx=8)
        self._big(b, "📂  Ouvrir le dossier", '#1565c0', self.open_dir, 16, padx=20, pady=10).pack(side='left', padx=8)
        self._big(b, "📼  Cassette suivante", '#fb8c00', self.next_tape, 16, padx=20, pady=10).pack(side='left', padx=8)

    def fill_result(self):
        r = self.result
        if not r or not r.get('ok'):
            return
        txt = "✔ Fichier créé :\n%s\n\nDurée : %s    Taille : %.0f Mo\nFormat : MP4 (H.264 + AAC), lisible partout." % (
            self.final, fmt_dur(r.get('dur')), r['size'] / 1e6)
        if r.get('cut'):
            txt += "\n\nL'arrêt a été automatique à la fin de la cassette (image figée) : la fin vide a été retirée."
        txt += "\n\nLa cassette d'origine n'a pas été modifiée."
        self.lbl_res.config(text=txt)

    def show_summary_win(self, res):
        w = tk.Toplevel(self)
        w.title("Résumé")
        w.geometry("640x380")
        tk.Label(w, text="TERMINÉ", bg='#2e7d32', fg='white', font=('Segoe UI', 32, 'bold'), pady=14).pack(fill='x')
        t = tk.Text(w, font=('Consolas', 12), wrap='word', padx=10, pady=8)
        t.pack(fill='both', expand=True, padx=8, pady=8)
        t.insert('end', "Cassette : %s\nFichier : %s\nDurée : %s\nTaille : %.0f Mo\n" % (self.v_titre.get(), self.final, fmt_dur(res.get('dur')), res['size'] / 1e6))
        t.config(state='disabled')
        tk.Button(w, text="Fermer", font=('Segoe UI', 12, 'bold'), command=w.destroy).pack(pady=6)
        try:
            w.attributes('-topmost', True)
            w.after(600, lambda: w.attributes('-topmost', False))
        except Exception:
            pass

    def play(self):
        self._open(getattr(self, 'final', ''))

    def open_dir(self):
        self._open(self.v_out.get())

    def _open(self, path):
        if path and os.path.exists(path):
            try:
                if sys.platform == 'win32':
                    os.startfile(path)
                else:
                    subprocess.Popen(['xdg-open', path])
            except Exception:
                pass

    def next_tape(self):
        m = re.search(r'(\d+)\s*$', self.v_titre.get())
        self.v_titre.set(re.sub(r'\d+\s*$', str(int(m.group(1)) + 1), self.v_titre.get()) if m else self.v_titre.get() + " 2")
        self.runner.reset()
        self.lbl_stats.config(text="")
        self.lbl_state.config(text="Prêt. Rembobine la cassette suivante, clique sur ENREGISTRER, puis appuie sur PLAY.", fg='#37474f')
        self.set_state('ready')
        self.goto(3)

    # ------------------------------------------------------------------ aide, pdf, navigation
    def show_help(self):
        w = tk.Toplevel(self)
        w.title("Aide")
        w.geometry("760x520")
        tk.Label(w, text="❓ " + W_TITRES[self.page], bg='#F9A825', fg='black', font=('Segoe UI', 16, 'bold'), pady=8, anchor='w', padx=12).pack(fill='x')
        t = tk.Text(w, font=('Segoe UI', 12), wrap='word', padx=12, pady=8)
        t.pack(fill='both', expand=True, padx=8, pady=6)
        t.insert('end', W_AIDE[self.page])
        t.config(state='disabled')
        tk.Button(w, text="📖 Ouvrir le mode d'emploi (PDF)", bg='#5D4037', fg='white', font=('Segoe UI', 11, 'bold'), command=self.open_pdf).pack(side='left', padx=10, pady=8)
        tk.Button(w, text="Fermer", font=('Segoe UI', 11, 'bold'), command=w.destroy).pack(side='right', padx=10, pady=8)

    def open_pdf(self):
        nom = "VHS_VERS_MP4_mode_emploi.pdf"
        for b in (os.path.dirname(os.path.abspath(sys.argv[0])), getattr(sys, '_MEIPASS', ''), os.path.dirname(os.path.abspath(__file__)), os.getcwd()):
            if b and os.path.isfile(os.path.join(b, nom)):
                self._open(os.path.join(b, nom))
                return
        messagebox.showinfo("Mode d'emploi", "Le fichier « %s » n'est pas à côté du logiciel." % nom)

    def goto(self, i):
        i = max(0, min(self.NP - 1, i))
        if self.recording and i != 3:
            self.lbl_guide.config(text="⛔ Un enregistrement est en cours : clique sur STOP d'abord.")
            return
        if i >= 2 and not TEST and not self.v_video.get():
            self.lbl_guide.config(text="⛔ Choisis d'abord ta carte (page 2 : « Chercher ma carte »).")
            self.show_page(1)
            return
        if i == 4 and not self.result:
            self.lbl_guide.config(text="⛔ Enregistre d'abord une cassette (page 4).")
            return
        self.show_page(i)

    def show_page(self, i):
        self.page = i
        self.maxpage = max(self.maxpage, i)
        self.lbl_guide.config(text="")
        self.pages[i].tkraise()
        if i == 2:
            self.upd_disk()
        for k, b in enumerate(self.tab_btns):
            b.config(relief='sunken' if k == i else 'raised', bd=5 if k == i else 3)
        self.b_prec.config(state='normal' if i > 0 else 'disabled')
        self.btn_next.config(text='Suivant ▶' if i < 3 else ('Résultat ▶' if i == 3 else 'Fin'), state='normal' if i < 4 else 'disabled')

    def quit_app(self):
        if self.recording:
            if not messagebox.askyesno("Enregistrement en cours", "Un enregistrement est en cours. Arrêter et quitter ?"):
                return
            self.send_q()
            time.sleep(1.5)
        self.destroy()


if __name__ == '__main__':
    App().mainloop()
