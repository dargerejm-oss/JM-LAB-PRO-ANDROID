# -*- coding: utf-8 -*-
"""
LIVRE DE L'ANNEE PRO  -  JM.DARGERE
-----------------------------------
Analyse une année de photos (appareil + téléphone), repère les PÉRIODES D'ACTIVITÉ,
écarte les shootings portrait, propose le nombre de photos par période (plus de photos
= période plus importante), te laisse CHOISIR visuellement les photos, puis exporte :
  - un dossier par période (copies, jamais de déplacement ni de suppression),
  - toutes les photos au même ratio / même taille en pixels (option),
  - un PDF de prévisualisation (pages de chapitre + photos + légendes date).
Dépendance : Pillow (pillow-heif en option pour les HEIC du téléphone).
"""
import os, re, sys, io, json, math, time, queue, shutil, threading, hashlib
import datetime as dt
from collections import defaultdict, Counter
from concurrent.futures import ThreadPoolExecutor, as_completed
import tkinter as tk
from tkinter import ttk, filedialog, messagebox

from PIL import Image, ImageOps, ImageFilter, ImageStat, ImageTk, ImageDraw, ImageFont
try:
    import pillow_heif
    pillow_heif.register_heif_opener()
except Exception:
    pass
Image.MAX_IMAGE_PIXELS = None

EXTS = {'.jpg', '.jpeg', '.png', '.tif', '.tiff', '.webp', '.heic', '.heif'}
PHONE_MAKES = ('apple', 'samsung', 'xiaomi', 'huawei', 'google', 'oppo', 'oneplus', 'honor',
               'motorola', 'realme', 'vivo', 'redmi', 'poco', 'nothing', 'asus', 'nokia', 'tecno', 'infinix')
PHONE_NAME = re.compile(r'^(PXL_|IMG_\d{8}|\d{8}_\d{6}|PHOTO-|Screenshot|IMG-\d{8})', re.I)
NAME_DATE = re.compile(r'(20\d{2})[-_]?([01]\d)[-_]?([0-3]\d)')
EXIF_DT = re.compile(r'(\d{4}):(\d{2}):(\d{2})[ T](\d{2}):(\d{2}):(\d{2})')
FR_MONTHS = ['janvier', 'février', 'mars', 'avril', 'mai', 'juin', 'juillet', 'août',
             'septembre', 'octobre', 'novembre', 'décembre']
RATIOS = {'3:2 (appareil photo)': 3 / 2, '4:3 (téléphone)': 4 / 3, '5:4': 5 / 4,
          '1:1 (carré)': 1.0, '16:9': 16 / 9}


# ======================================================================================
#  OUTILS DE BASE
# ======================================================================================
def fdate(d):
    return "%d %s %d" % (d.day, FR_MONTHS[d.month - 1], d.year)


def haversine(a, b):
    la1, lo1, la2, lo2 = map(math.radians, (a[0], a[1], b[0], b[1]))
    h = math.sin((la2 - la1) / 2) ** 2 + math.cos(la1) * math.cos(la2) * math.sin((lo2 - lo1) / 2) ** 2
    return 6371 * 2 * math.asin(min(1, math.sqrt(h)))


def _dms(v):
    d, m, s = [float(x) for x in v]
    return d + m / 60 + s / 3600


def read_info(path):
    """Lit date / appareil / GPS / orientation sans décoder l'image (rapide)."""
    d = None
    src = 'fichier'
    make = ''
    gps = None
    w = h = 0
    orient = 1
    try:
        with Image.open(path) as im:
            w, h = im.size
            ex = im.getexif()
            make = str(ex.get(271) or '').strip()
            orient = ex.get(274) or 1
            s = None
            try:
                sub = ex.get_ifd(0x8769)
                s = sub.get(36867) or sub.get(36868)
            except Exception:
                pass
            s = s or ex.get(306)
            if s:
                m = EXIF_DT.search(str(s))
                if m:
                    try:
                        cand = dt.datetime(*[int(x) for x in m.groups()])
                        if 1995 <= cand.year <= 2100:
                            d, src = cand, 'exif'
                    except ValueError:
                        pass
            try:
                g = ex.get_ifd(0x8825)
                if g and 2 in g and 4 in g:
                    lat = _dms(g[2]) * (-1 if str(g.get(1, 'N')).upper().startswith('S') else 1)
                    lon = _dms(g[4]) * (-1 if str(g.get(3, 'E')).upper().startswith('W') else 1)
                    if abs(lat) > 0.001 or abs(lon) > 0.001:
                        gps = (lat, lon)
            except Exception:
                pass
    except Exception:
        pass
    if orient in (5, 6, 7, 8):
        w, h = h, w
    if d is None:
        m = NAME_DATE.search(os.path.basename(path))
        if m:
            try:
                d = dt.datetime(int(m.group(1)), int(m.group(2)), int(m.group(3)), 12, 0, 0)
                src = 'nom'
            except ValueError:
                d = None
    if d is None:
        try:
            d = dt.datetime.fromtimestamp(os.path.getmtime(path))
        except Exception:
            d = dt.datetime(2000, 1, 1)
        src = 'fichier'
    mk = make.lower()
    phone = any(mk.startswith(p) for p in PHONE_MAKES) or bool(PHONE_NAME.match(os.path.basename(path)))
    return {'path': path, 'dt': d, 'make': make, 'phone': phone, 'gps': gps,
            'w': w, 'h': h, 'port': h > w, 'src': src}


def list_files(root, skip_words):
    out = []
    for dp, dn, fn in os.walk(root):
        dn[:] = [x for x in dn if not x.upper().startswith('LIVRE_ANNEE')
                 and not any(w and w in x.lower() for w in skip_words)]
        if 'projet_livre.json' in fn:      # c'est un dossier de sortie du logiciel : on n'y relit pas ses propres copies
            names_ = set()
            sj = os.path.join(dp, 'LIVRE_PHOTO_PRO_structure.json')
            try:
                with open(sj, 'r', encoding='utf-8') as fh_:
                    for ch_ in json.load(fh_).get('chapters', []):
                        for ph_ in ch_.get('photos', []):
                            names_.add(os.path.basename(os.path.dirname(ph_.get('file', ''))))
            except Exception:
                pass
            dn[:] = [x for x in dn if x not in names_ and x not in ('EXPO', 'INSTAGRAM', 'A_VENDRE', 'BEST_OF',
                                                                    'PHOTOS_REMISES_A_RESOLUTION', '_ANCIENNES_VERSIONS')]
        for f in fn:
            if os.path.splitext(f)[1].lower() in EXTS:
                out.append(os.path.join(dp, f))
    return out


def scan_folder(root, year, skip_words, prog, stop):
    files = list_files(root, skip_words)
    total = len(files)
    records = []
    tous = []
    SCAN_NOTE[0] = ""
    if not total:
        return records
    done = 0
    last = 0
    with ThreadPoolExecutor(max_workers=4) as ex:
        futs = [ex.submit(read_info, p) for p in files]
        for f in as_completed(futs):
            if stop.is_set():
                for g in futs:
                    g.cancel()
                break
            r = f.result()
            done += 1
            tous.append(r)
            if not year or r['dt'].year == year:
                records.append(r)
            if time.time() - last > 0.15:
                last = time.time()
                prog(100.0 * done / total, "Lecture des photos : %d / %d" % (done, total))
    if year and not records and tous and not stop.is_set():
        # l'année demandée ne correspond à aucune photo : on garde tout plutôt que de ne rien trouver
        SCAN_NOTE[0] = "Aucune photo de %d : j'ai pris toutes les photos du dossier (%s)." % (
            year, ", ".join(str(a) for a in sorted({x['dt'].year for x in tous})[:6]))
        records = tous
    return records


SCAN_NOTE = [""]


# ======================================================================================
#  ANALYSE : shootings, périodes, répartition
# ======================================================================================
def analyse(records, S):
    by_day = defaultdict(list)
    for r in records:
        by_day[r['dt'].date()].append(r)
    kept, shoots, shoot_photos = [], {}, 0
    for day, lst in by_day.items():
        if S['excl_shoot']:
            cam = [r for r in lst if not r['phone']] if S['cam_only'] else lst
            if len(cam) >= S['shoot_thr']:
                shoots[day] = len(cam)
                if S['cam_only'] and not S['excl_phone']:
                    kept += [r for r in lst if r['phone']]
                    shoot_photos += len(cam)
                else:
                    shoot_photos += len(lst)
                continue
        kept += lst
    kept.sort(key=lambda r: r['dt'])
    groups, cur = [], []
    for r in kept:
        if cur:
            prev = cur[-1]
            gap = (r['dt'].date() - prev['dt'].date()).days
            split = gap > S['gap_days']
            if (not split and S['use_gps'] and prev['gps'] and r['gps'] and gap >= 1
                    and haversine(prev['gps'], r['gps']) > S['gps_km']):
                split = True
            if split:
                groups.append(cur)
                cur = []
        cur.append(r)
    if cur:
        groups.append(cur)
    periods = [make_period(g, i) for i, g in enumerate(groups)]
    allocate(periods, S['total'], S['kmin'], S['kmax'])
    return periods, shoots, shoot_photos


_uid = [0]


JUNK_RE = re.compile(r'(screenshot|screen[ _-]?shot|capture|scan|re[cç]u|facture|receipt|invoice|document|whatsapp|telegram|signal|ticket|boarding|billet|passport|passeport)', re.I)


def is_junk(rec):
    """Capture d'écran, document, reçu, image reçue par messagerie : jamais une photo du livre (sauf si tu la choisis)."""
    nm = os.path.basename(rec['path'])
    ext = os.path.splitext(nm)[1].lower()
    return bool(JUNK_RE.search(nm)) or ext in ('.png', '.gif', '.bmp', '.webp')


def make_period(photos, _i=0):
    _uid[0] += 1
    photos = sorted(photos, key=lambda r: r['dt'])
    folders = Counter(os.path.basename(os.path.dirname(r['path'])) for r in photos)
    return {'uid': _uid[0], 'photos': photos, 'start': photos[0]['dt'].date(),
            'end': photos[-1]['dt'].date(), 'excluded': False, 'keep': 1,
            'folder': folders.most_common(1)[0][0] if folders else ''}


IMP_W = {1: 0.6, 2: 1.0, 3: 1.6}


def allocate(periods, total, kmin=1, kmax=15, pct=None):
    """Plus de photos dans une période = période plus importante = série plus grosse (courbe adoucie)."""
    if kmax <= 0:
        kmax = 10 ** 9          # 0 = pas de maximum
    locked = sum(p['keep'] for p in periods if p.get('locked') and not p['excluded'])
    act = [p for p in periods if not p['excluded'] and p['photos'] and not p.get('locked')]
    if not act:
        return
    if pct:                                  # pourcentage fixe : X % des photos de CHAQUE période (min / max respectés)
        for p in act:
            n = len(p['photos'])
            p['keep'] = min(n, max(kmin, min(kmax, int(round(n * pct / 100.0)))))
        return
    total = max(len(act) if kmin > 0 else 0, total - locked)   # les périodes verrouillées gardent leur nombre

    def val(p, s):
        n = len(p['photos'])
        w = IMP_W.get(p.get('imp', 2), 1.0)          # importance du chapitre : 1 quotidien, 2 normal, 3 temps fort
        return min(n, max(kmin, min(kmax, int(round(s * w * n ** 0.6)))))

    lo, hi = 0.0, 1000.0
    for _ in range(60):
        mid = (lo + hi) / 2
        if sum(val(p, mid) for p in act) < total:
            lo = mid
        else:
            hi = mid
    for p in act:
        p['keep'] = val(p, hi)


def period_label(p):
    a, b = p['start'], p['end']
    if (a.year, a.month) == (b.year, b.month):
        return "%s %d" % (FR_MONTHS[a.month - 1].capitalize(), a.year)
    if a.year == b.year:
        return "%s – %s %d" % (FR_MONTHS[a.month - 1].capitalize(), FR_MONTHS[b.month - 1], a.year)
    return "%s %d – %s %d" % (FR_MONTHS[a.month - 1].capitalize(), a.year, FR_MONTHS[b.month - 1], b.year)


def period_dates_text(p):
    a, b = p['start'], p['end']
    if a == b:
        return "Le %s" % fdate(a)
    if (a.year, a.month) == (b.year, b.month):
        return "Du %d au %s" % (a.day, fdate(b))
    return "Du %s au %s" % (fdate(a), fdate(b))


def month_report(records_kept, periods):
    ph = Counter()
    days = defaultdict(set)
    for p in periods:
        for r in p['photos']:
            k = (r['dt'].year, r['dt'].month)
            ph[k] += 1
            days[k].add(r['dt'].date())
    pc = Counter()
    for p in periods:
        a, b = p['start'], p['end']
        y, m = a.year, a.month
        while (y, m) <= (b.year, b.month):
            pc[(y, m)] += 1
            m += 1
            if m == 13:
                y, m = y + 1, 1
    lines = ["%-16s %8s %9s %12s" % ("Mois", "Photos", "Périodes", "Jours actifs")]
    byyear = defaultdict(lambda: [0, 0, 0])
    for k in sorted(set(ph) | set(pc)):
        lines.append("%-16s %8d %9d %12d" % ("%s %d" % (FR_MONTHS[k[1] - 1].capitalize(), k[0]),
                                            ph[k], pc[k], len(days[k])))
        byyear[k[0]][0] += ph[k]
        byyear[k[0]][2] += len(days[k])
    for y in sorted(byyear):
        npy = len([p for p in periods if p['start'].year == y])
        lines.append("")
        lines.append("ANNÉE %d : %d photos personnelles, %d périodes d'activité, %d jours actifs"
                     % (y, byyear[y][0], npy, byyear[y][2]))
    return "\n".join(lines)


def auto_choose(photos, k, score=None):
    """Répartit k choix dans le temps (1 par tranche). Sans score : la photo du milieu de chaque
    tranche (les photos floues/ratées sont déjà triées par les autres outils). Avec score : la plus nette."""
    photos = sorted(photos, key=lambda r: r['dt'])
    n = len(photos)
    k = max(0, min(k, n))
    out = []
    for i in range(k):
        a, b = i * n // k, (i + 1) * n // k
        sl = photos[a:max(b, a + 1)]
        if score is None:
            out.append(sl[len(sl) // 2]['path'])
        else:
            out.append(max(sl, key=lambda r: score(r['path']))['path'])
    return out


def sample_even(photos, m):
    """m photos réparties régulièrement dans le temps."""
    photos = sorted(photos, key=lambda r: r['dt'])
    n = len(photos)
    if m >= n:
        return photos
    idx = sorted({min(n - 1, int(i * n / m + n / (2.0 * m))) for i in range(m)})
    return [photos[i] for i in idx]


def score_photo(path):
    try:
        with Image.open(path) as im:
            try:
                im.draft('RGB', (400, 400))
            except Exception:
                pass
            im = ImageOps.exif_transpose(im).convert('L')
            im.thumbnail((400, 400))
            sharp = ImageStat.Stat(im.filter(ImageFilter.FIND_EDGES)).var[0]
            mean = ImageStat.Stat(im).mean[0]
        return sharp * (1.0 if 35 < mean < 220 else 0.4)
    except Exception:
        return 0.0


def make_thumb(path, size=(200, 150)):
    try:
        with Image.open(path) as im:
            try:
                im.draft('RGB', (size[0] * 2, size[1] * 2))
            except Exception:
                pass
            im = upright(im, path).convert('RGB')
            im.thumbnail(size)
            return im
    except Exception:
        return Image.new('RGB', size, (90, 90, 90))


# ---------------------------------------------------------------------- redressement automatique (visages)
AUTOROT = [False]       # désactivé par défaut : il se trompe trop souvent (cocher l'option pour l'essayer)
MANUAL_ROT = {}          # chemin -> rotation choisie à la main (degrés, sens horaire), ajoutée à l'automatique
ROT_PATH = os.path.join(os.path.expanduser('~'), '.livre_annee_pro_rot.json')
_ROT = {}
_ROT_NEW = [0]
_ROT_LOCK = threading.Lock()
_CASC = []


def _rot_load():
    if not _ROT:
        try:
            _ROT.update(json.load(open(ROT_PATH, encoding='utf-8')))
        except Exception:
            pass
        _ROT['_loaded'] = 1


def save_rot_cache():
    try:
        with _ROT_LOCK:
            json.dump({k: v for k, v in _ROT.items() if k != '_loaded'}, open(ROT_PATH, 'w', encoding='utf-8'))
            _ROT_NEW[0] = 0
    except Exception:
        pass


def _cascades():
    if not _CASC:
        try:
            import cv2
            for n in ('haarcascade_frontalface_default.xml', 'haarcascade_frontalface_alt2.xml',
                      'haarcascade_profileface.xml'):
                c = cv2.CascadeClassifier(os.path.join(cv2.data.haarcascades, n))
                if not c.empty():
                    _CASC.append(c)
        except Exception:
            pass
        _CASC.append(None)                      # marqueur « déjà essayé »
    return [c for c in _CASC if c is not None]


def detect_upright_deg(im):
    """Angle (0/90/180/270, sens horaire) à appliquer pour que les visages soient à l'endroit.
    0 si aucun visage n'est trouvé (une photo sans visage n'est jamais touchée)."""
    try:
        import cv2
        import numpy as np
        cs = _cascades()
        if not cs:
            return 0
        g = im.convert('L')
        g.thumbnail((640, 640))
        a = np.asarray(g)
        a = cv2.equalizeHist(a)
        mn = min(a.shape[:2])
        scores = {}
        for deg, k in ((0, 0), (90, 3), (180, 2), (270, 1)):      # k : np.rot90 anti-horaire
            r = np.ascontiguousarray(np.rot90(a, k))
            sc = 0
            for c in cs[:2]:                                     # de face (2 réglages)
                for (x, y, w, h) in c.detectMultiScale(r, scaleFactor=1.15, minNeighbors=6,
                                                       minSize=(max(24, mn // 14),) * 2):
                    sc += w * h
            scores[deg] = sc
        best = max(scores, key=scores.get)
        if scores[best] <= 0 or best == 0:
            return 0
        if scores[0] > 0 and scores[0] * 2 >= scores[best]:
            return 0                                             # déjà à l'endroit (ou doute)
        others = sorted((v for d, v in scores.items() if d != best), reverse=True)
        if others and scores[best] < 1.8 * others[0]:
            return 0                                             # trop incertain : on ne touche pas
        return best
    except Exception:
        return 0


def upright(im, path=None):
    """Remplace ImageOps.exif_transpose : orientation EXIF, puis (option) redressement d'après les visages.
    La décision est mémorisée par photo ; l'original n'est jamais modifié."""
    im = ImageOps.exif_transpose(im)
    if not path:
        return im
    man = MANUAL_ROT.get(path, 0)
    if not AUTOROT[0]:
        return pivote_pil_cw(im, man) if man else im
    try:
        _rot_load()
        st = os.stat(path)
        key = '%s|%d|%d' % (path, st.st_size, int(st.st_mtime))
        deg = _ROT.get(key)
        if deg is None:
            deg = detect_upright_deg(im)
            with _ROT_LOCK:
                _ROT[key] = deg
                _ROT_NEW[0] += 1
            if _ROT_NEW[0] >= 25:
                save_rot_cache()
        if deg or man:
            return pivote_pil_cw(im, deg + man)
    except Exception:
        pass
    return pivote_pil_cw(im, man) if man else im


def total_rot(path):
    """Rotation totale (degrés, sens horaire) ajoutée à la photo : manuelle + automatique (si activée)."""
    deg = MANUAL_ROT.get(path, 0)
    if AUTOROT[0]:
        try:
            st = os.stat(path)
            deg += _ROT.get('%s|%d|%d' % (path, st.st_size, int(st.st_mtime)), 0) or 0
        except Exception:
            pass
    return deg % 360


def is_port(r):
    """Portrait tel que la photo sera VRAIMENT montrée (tient compte des rotations faites à la main)."""
    p = bool(r['port'])
    return (not p) if total_rot(r['path']) in (90, 270) else p


def pivote_pil_cw(img, deg):
    deg %= 360
    m = {90: Image.ROTATE_270, 180: Image.ROTATE_180, 270: Image.ROTATE_90}.get(deg)
    return img.transpose(m) if m is not None else img


def render_photo(path, ratio, long_side, uniform):
    im = Image.open(path)
    ex = im.getexif()
    im = upright(im, path)
    if im.mode != 'RGB':
        im = im.convert('RGB')
    if uniform:
        w, h = im.size
        r = ratio if w >= h else 1.0 / ratio
        cur = w / h
        if abs(cur - r) / r > 0.01:
            if cur > r:
                nw = int(round(h * r))
                x = (w - nw) // 2
                im = im.crop((x, 0, x + nw, h))
            else:
                nh = int(round(w / r))
                y = int((h - nh) * 0.4)
                im = im.crop((0, y, w, y + nh))
        w, h = im.size
        sc = long_side / float(max(w, h))
        if abs(sc - 1) > 0.001:
            im = im.resize((max(1, int(round(w * sc))), max(1, int(round(h * sc)))), Image.LANCZOS)
    return im, ex


def backup_before_overwrite(path):
    """Avant d'écraser un projet_livre.json : copie datée dans _SAUVEGARDES_PROJET (rien n'est jamais perdu)."""
    try:
        if not os.path.exists(path):
            return
        yr = ''
        try:
            with open(path, 'r', encoding='utf-8') as f:
                _st = json.load(f).get('settings', {})
                yr = str(_st.get('titleyear') or _st.get('year', '')).strip()
        except Exception:
            pass
        d = os.path.join(os.path.dirname(os.path.abspath(path)), '_SAUVEGARDES_PROJET')
        os.makedirs(d, exist_ok=True)
        base = os.path.splitext(os.path.basename(path))[0]
        shutil.copy2(path, os.path.join(d, '%s_AVANT_%s%s.json' % (base, time.strftime('%Y%m%d_%H%M%S'), ('_annee' + yr) if yr else '')))
    except Exception:
        pass


def safe_name(s, n=28):
    s = re.sub(r'[^0-9A-Za-zÀ-ÿ_-]+', '_', s).strip('_')
    return s[:n]


# ======================================================================================
#  PDF minimal (JPEG intégrés, aucune dépendance, peu de mémoire)
# ======================================================================================
# ======================================================================================
#  RECONSTRUIRE UN PROJET À PARTIR D'UN PDF DU LOGICIEL
# ======================================================================================
def pdf_page_images(path):
    """Pages d'un PDF produit par ce logiciel (une image JPEG par page), dans l'ordre. Générateur d'images PIL."""
    pat = re.compile(rb'/Subtype /Image /Width (\d+) /Height (\d+) /ColorSpace /DeviceRGB /BitsPerComponent 8 /Filter /DCTDecode /Length (\d+) >>\nstream\n')
    with open(path, 'rb') as f:
        data = f.read()
    pos = 0
    while True:
        m = pat.search(data, pos)
        if not m:
            break
        n = int(m.group(3))
        jpg = data[m.end():m.end() + n]
        pos = m.end() + n
        try:
            im = Image.open(io.BytesIO(jpg))
            im.load()
            yield im.convert('RGB')
        except Exception:
            continue


def _desc(pil):
    """Empreinte d'une image : 14x14 niveaux de gris, centrée et normalisée (insensible à la luminosité/échelle)."""
    import numpy as np
    g = pil.convert('L').resize((14, 14), Image.BILINEAR)
    a = np.asarray(g, dtype='float32').ravel()
    a = a - a.mean()
    n = float(np.linalg.norm(a))
    return a / n if n > 1e-3 else a


def photo_descs(path):
    """4 empreintes (0/90/180/270 degrés, sens horaire) de la photo redressée par son EXIF."""
    im = Image.open(path)
    try:
        im.draft('RGB', (160, 160))
    except Exception:
        pass
    im = ImageOps.exif_transpose(im).convert('RGB')
    im.thumbnail((96, 96))
    return [_desc(pivote_pil_cw(im, d)) for d in (0, 90, 180, 270)]


def page_photo_boxes(page):
    """Rectangles de la page qui ressemblent à des photos (grandes zones différentes du fond)."""
    import numpy as np
    import cv2
    a = np.asarray(page)
    H, W = a.shape[:2]
    bg = a[2, 2].astype('int16')
    diff = (np.abs(a.astype('int16') - bg).sum(axis=2) > 36).astype('uint8')
    k = max(9, W // 90)
    closed = cv2.morphologyEx(diff, cv2.MORPH_CLOSE, np.ones((k, k), 'uint8'))
    n, lab, stats, _c = cv2.connectedComponentsWithStats(closed, connectivity=8)
    out = []
    for i in range(1, n):
        x, y, w, h, area = stats[i]
        if area < 0.04 * W * H or w < W * 0.12 or h < H * 0.12:
            continue
        sub = diff[y:y + h, x:x + w]
        if sub.mean() < 0.55:
            continue
        rows = np.where(sub.mean(axis=1) > 0.6)[0]          # on retire les légendes collées à la photo
        cols = np.where(sub.mean(axis=0) > 0.6)[0]
        if len(rows) < 20 or len(cols) < 20:
            continue
        out.append((int(x + cols[0]), int(y + rows[0]), int(x + cols[-1] + 1), int(y + rows[-1] + 1)))
    out.sort()
    return out


def rebuild_from_pdf(pdf_path, photos, progress=None, stop=None, thr=0.80):
    """photos : liste de chemins. Retourne (pages, trouvees) où pages = [[(chemin, rotation), ...], ...] (une liste par page
    contenant des photos, dans l'ordre du PDF) et trouvees = nb de photos reconnues."""
    import numpy as np
    if progress:
        progress("Préparation des %d photos du dossier…" % len(photos), 0)
    M, owners = [], []
    for i, pa in enumerate(photos):
        if stop and stop():
            return [], 0
        try:
            for k, d in enumerate(photo_descs(pa)):
                M.append(d)
                owners.append((pa, k * 90))
        except Exception:
            pass
        if progress and i % 50 == 0:
            progress("Préparation des photos : %d / %d" % (i, len(photos)), 0.4 * i / max(1, len(photos)))
    if not M:
        return [], 0
    M = np.vstack(M).astype('float32')
    pages, seen = [], set()
    for pi, page in enumerate(pdf_page_images(pdf_path)):
        if stop and stop():
            break
        row = []
        for (x0, y0, x1, y1) in page_photo_boxes(page):
            v = _desc(page.crop((x0, y0, x1, y1)))
            sc = M @ v
            j = int(np.argmax(sc))
            if sc[j] >= thr:
                pa, rot = owners[j]
                row.append((pa, rot))
        if row:
            pages.append(row)
            seen.update(p for p, _r in row)
        if progress and pi % 5 == 0:
            progress("Lecture du PDF : page %d" % (pi + 1), 0.4 + 0.6 * min(0.99, pi / 400.0))
    return pages, len(seen)


class MiniPDF:
    def __init__(self, path, w_pt=842, h_pt=595):
        self.f = open(path, 'wb')
        self.offs = []
        self.pages = []
        self.w, self.h = w_pt, h_pt
        self.n = 2
        self.f.write(b'%PDF-1.4\n%\xe2\xe3\xcf\xd3\n')

    def _obj(self, data):
        self.n += 1
        self.offs.append((self.n, self.f.tell()))
        self.f.write(b'%d 0 obj\n' % self.n + data + b'\nendobj\n')
        return self.n

    def add_jpeg(self, jpg, pw, ph):
        img = self._obj(b'<< /Type /XObject /Subtype /Image /Width %d /Height %d /ColorSpace /DeviceRGB '
                        b'/BitsPerComponent 8 /Filter /DCTDecode /Length %d >>\nstream\n' % (pw, ph, len(jpg))
                        + jpg + b'\nendstream')
        content = b'q %d 0 0 %d 0 0 cm /Im0 Do Q' % (self.w, self.h)
        c = self._obj(b'<< /Length %d >>\nstream\n' % len(content) + content + b'\nendstream')
        pg = self._obj(b'<< /Type /Page /Parent 2 0 R /MediaBox [0 0 %d %d] '
                       b'/Resources << /XObject << /Im0 %d 0 R >> >> /Contents %d 0 R >>' % (self.w, self.h, img, c))
        self.pages.append(pg)

    def close(self):
        kids = b' '.join(b'%d 0 R' % p for p in self.pages)
        self.offs.append((2, self.f.tell()))
        self.f.write(b'2 0 obj\n<< /Type /Pages /Kids [%s] /Count %d >>\nendobj\n' % (kids, len(self.pages)))
        self.offs.append((1, self.f.tell()))
        self.f.write(b'1 0 obj\n<< /Type /Catalog /Pages 2 0 R >>\nendobj\n')
        xref = self.f.tell()
        total = self.n + 1
        offs = dict(self.offs)
        self.f.write(b'xref\n0 %d\n0000000000 65535 f \n' % total)
        for i in range(1, total):
            self.f.write(b'%010d 00000 n \n' % offs[i])
        self.f.write(b'trailer\n<< /Size %d /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF\n' % (total, xref))
        self.f.close()


PW, PH = 1754, 1240   # A4 paysage à 150 dpi


def get_font(sz):
    for n in ('georgia.ttf', 'Georgia.ttf', 'arial.ttf', 'DejaVuSerif.ttf', 'DejaVuSans.ttf'):
        try:
            return ImageFont.truetype(n, sz)
        except Exception:
            pass
    try:
        return ImageFont.load_default(size=sz)
    except TypeError:
        return ImageFont.load_default()


def center_text(draw, cx, cy, txt, font, fill):
    try:
        draw.text((cx, cy), txt, font=font, fill=fill, anchor='mm')
    except Exception:
        w = draw.textlength(txt, font=font)
        draw.text((cx - w / 2, cy - 10), txt, font=font, fill=fill)


def cover_page(title, year, key_path=None, author="JM DARGÈRE"):
    """Page de couverture : photo clé en pleine page, voile sombre en bas, titre + année + auteur."""
    im = None
    if key_path:
        try:
            with Image.open(key_path) as ph:
                try:
                    ph.draft('RGB', (PW * 2, PH * 2))
                except Exception:
                    pass
                ph = upright(ph, key_path).convert('RGB')
                im = cover_into(ph, (PW, PH))
        except Exception:
            im = None
    if im is None:
        im = Image.new('RGB', (PW, PH), (30, 28, 26))
    im = im.convert('RGB')
    veil = Image.new('L', (PW, PH), 0)
    vd = ImageDraw.Draw(veil)
    for y in range(int(PH * 0.45), PH):
        vd.line((0, y, PW, y), fill=int(210 * (y - PH * 0.45) / (PH * 0.55)))
    im = Image.composite(Image.new('RGB', (PW, PH), (10, 10, 10)), im, veil)
    d = ImageDraw.Draw(im)
    center_text(d, PW / 2, PH * 0.80, "%s %d" % (title, year), get_font(110), (250, 246, 238))
    center_text(d, PW / 2, PH * 0.91, author, get_font(40), (215, 205, 190))
    return im


def back_cover_page(year, author="JM DARGÈRE"):
    im = Image.new('RGB', (PW, PH), (24, 22, 20))
    d = ImageDraw.Draw(im)
    center_text(d, PW / 2, PH * 0.46, author, get_font(64), (232, 224, 210))
    d.line((PW / 2 - 90, PH * 0.53, PW / 2 + 90, PH * 0.53), fill=(150, 130, 100), width=3)
    center_text(d, PW / 2, PH * 0.60, str(year), get_font(40), (170, 160, 148))
    return im


def chapter_page(p, n_sel):
    im = Image.new('RGB', (PW, PH), (244, 239, 230))
    d = ImageDraw.Draw(im)
    title = chap_title(p)
    sub, txt, place = p.get('subtitle', ''), p.get('text', ''), chap_place(p)
    tf = get_font(104 if len(title) < 22 else 76)
    if not sub and not txt:
        center_text(d, PW / 2, PH * 0.40, title, tf, (40, 36, 32))
        d.line((PW / 2 - 140, PH * 0.50, PW / 2 + 140, PH * 0.50), fill=(150, 130, 100), width=3)
        center_text(d, PW / 2, PH * 0.57, period_dates_text(p), get_font(44), (90, 80, 70))
        if place and place != title:
            center_text(d, PW / 2, PH * 0.65, place, get_font(36), (130, 120, 108))
        elif title != period_label(p):
            center_text(d, PW / 2, PH * 0.65, period_label(p), get_font(36), (130, 120, 108))
        return im
    center_text(d, PW / 2, PH * 0.22, title, tf, (40, 36, 32))
    d.line((PW / 2 - 140, PH * 0.31, PW / 2 + 140, PH * 0.31), fill=(150, 130, 100), width=3)
    y = PH * 0.38
    if sub:
        center_text(d, PW / 2, y, sub, get_font(48), (90, 80, 70))
        y += 90
    if txt:
        f = get_font(32)
        for ln in wrap_lines(d, txt, f, PW * 0.62)[:9]:
            center_text(d, PW / 2, y, ln, f, (70, 64, 58))
            y += 46
    foot = (place + ' · ' if place and place != title else '') + period_dates_text(p)
    center_text(d, PW / 2, PH * 0.92, foot, get_font(30), (130, 120, 108))
    return im


def fit_into(im, box):
    bw, bh = box[2] - box[0], box[3] - box[1]
    sc = min(bw / im.width, bh / im.height)
    nw, nh = max(1, int(im.width * sc)), max(1, int(im.height * sc))
    return im.resize((nw, nh), Image.LANCZOS), (box[0] + (bw - nw) // 2, box[1] + (bh - nh) // 2)


def photo_page(items, legend):
    """items : liste de (image PIL, date). 1 paysage ou 2 portraits côte à côte."""
    im = Image.new('RGB', (PW, PH), (255, 255, 255))
    d = ImageDraw.Draw(im)
    m = 70
    bottom = PH - m - (70 if legend else 0)
    if len(items) == 1:
        boxes = [(m, m, PW - m, bottom)]
    else:
        gap = 50
        half = (PW - 2 * m - gap) // 2
        boxes = [(m, m, m + half, bottom), (m + half + gap, m, PW - m, bottom)]
    for it, box in zip(items, boxes):
        pil, when = it[0], it[1]
        cap = it[2] if len(it) > 2 and it[2] else fdate(when.date())
        small, pos = fit_into(pil, box)
        im.paste(small, pos)
        if legend:
            center_text(d, (box[0] + box[2]) / 2, PH - m - 25, cap, get_font(30), (110, 110, 110))
    return im


def full_page(pil):
    return cover_into(pil.convert('RGB'), (PW, PH))


def jpeg_bytes(im, q=85):
    b = io.BytesIO()
    im.save(b, 'JPEG', quality=q)
    return b.getvalue()


# ======================================================================================
#  RÉGLAGES MÉMORISÉS, LIEUX GPS, DATES QUI COMPTENT, DISPOSITION, CONTRÔLE D'IMPRESSION
# ======================================================================================
CFG_PATH = os.path.join(os.path.expanduser('~'), '.livre_annee_pro.json')
GEO_PATH = os.path.join(os.path.expanduser('~'), '.livre_annee_pro_geo.json')
PAGE_CM = (29.7, 21.0)          # A4 paysage


def load_json(path, default):
    try:
        with open(path, 'r', encoding='utf-8') as f:
            return json.load(f)
    except Exception:
        return default


def save_json(path, data):
    try:
        with open(path, 'w', encoding='utf-8') as f:
            json.dump(data, f, ensure_ascii=False, indent=1)
    except Exception:
        pass


def median_gps(photos):
    pts = [r['gps'] for r in photos if r.get('gps')]
    if not pts:
        return None
    return (sorted(p[0] for p in pts)[len(pts) // 2], sorted(p[1] for p in pts)[len(pts) // 2])


def reverse_geocode(lat, lon, cache):
    """Nom du lieu (ville, pays) via OpenStreetMap/Nominatim. Nécessite Internet."""
    key = '%.2f,%.2f' % (lat, lon)
    if key in cache:
        return cache[key]
    import urllib.request, urllib.parse
    url = 'https://nominatim.openstreetmap.org/reverse?' + urllib.parse.urlencode(
        {'format': 'jsonv2', 'lat': lat, 'lon': lon, 'zoom': 10, 'accept-language': 'fr,en'})
    req = urllib.request.Request(url, headers={'User-Agent': 'LivreAnneePro/1.0 (outil personnel)'})
    with urllib.request.urlopen(req, timeout=12) as resp:
        data = json.loads(resp.read().decode('utf-8'))
    a = data.get('address', {})
    place = ''
    for k in ('city', 'town', 'village', 'municipality', 'suburb', 'county', 'state_district', 'state'):
        if a.get(k) and all(ord(c) < 0x250 for c in a[k]):
            place = a[k]
            break
    country = a.get('country', '')
    name = (place + ', ' + country) if place and country else (place or country)
    cache[key] = name
    return name


def geocode_periods(periods, prog, stop):
    """Remplit p['place'] avec le lieu GPS. Retourne (trouvés, échecs, hors_ligne)."""
    cache = load_json(GEO_PATH, {})
    n = errs = consec = 0
    offline = False
    for i, p in enumerate(periods):
        if stop.is_set():
            break
        g = median_gps(p['photos'])
        if g:
            fresh = ('%.2f,%.2f' % g) not in cache
            try:
                name = reverse_geocode(g[0], g[1], cache)
                consec = 0
                if name:
                    p['place'] = name
                    n += 1
            except Exception:
                errs += 1
                consec += 1
                if consec >= 3:
                    offline = True
                    break
            if fresh:
                time.sleep(1.1)           # Nominatim : 1 requête par seconde au maximum
        prog(100.0 * (i + 1) / max(1, len(periods)), "Lieu : période %d / %d" % (i + 1, len(periods)))
    save_json(GEO_PATH, cache)
    return n, errs, offline


def parse_dates(text):
    """« 13/04 Songkran, 31/12 Nouvel An » -> [(mois, jour, nom)]"""
    out = []
    for part in re.split(r'[;,\n]+', text or ''):
        m = re.match(r'\s*(\d{1,2})[/.\-](\d{1,2})\s*(.*)$', part)
        if m:
            d, mo = int(m.group(1)), int(m.group(2))
            if 1 <= d <= 31 and 1 <= mo <= 12:
                out.append((mo, d, m.group(3).strip()))
    return out


def important_days(p, dates):
    res = []
    for mo, d, name in dates:
        recs = [r for r in p['photos'] if r['dt'].month == mo and r['dt'].day == d]
        if recs:
            res.append((mo, d, name, recs))
    return res


def ensure_dates(p, selected, dates, k=0, protect=()):
    """Garantit au moins une photo choisie les jours qui comptent. Retourne (sélection, ajouts).
    Si la sélection est déjà pleine (k photos), la photo choisie la plus proche dans le temps est remplacée."""
    sel = set(selected)
    added = []
    byp = {r['path']: r for r in p['photos']}
    protected = set(protect)
    days = important_days(p, dates)
    for mo, d, name, recs in days:
        protected.update(r['path'] for r in recs if r['path'] in sel)
    for mo, d, name, recs in days:
        if not any(r['path'] in sel for r in recs):
            new = recs[len(recs) // 2]
            if k and len(sel) >= k:
                cand = [x for x in sel if x not in protected and x in byp]
                if cand:
                    sel.discard(min(cand, key=lambda x: abs((byp[x]['dt'] - new['dt']).total_seconds())))
            sel.add(new['path'])
            protected.add(new['path'])
            added.append("%02d/%02d %s" % (d, mo, name))
    return sel, added


def layout_pages(chosen, key_path=None, big=()):
    """Disposition : photo clé en premier (pleine page si paysage), portraits groupés par 2.
    Les photos de `big` (3 étoiles) ont leur page à elles : pleine page si paysage, seules si portrait."""
    pages, rest = [], list(chosen)
    if key_path:
        k = [r for r in rest if r['path'] == key_path]
        if k:
            pages.append(('single' if is_port(k[0]) else 'full', [k[0]]))
            rest = [r for r in rest if r['path'] != key_path]
    j = 0
    while j < len(rest):
        a = rest[j]
        if a['path'] in big:
            pages.append(('single' if is_port(a) else 'full', [a]))
            j += 1
            continue
        if is_port(a) and j + 1 < len(rest) and is_port(rest[j + 1]) and rest[j + 1]['path'] not in big:
            pages.append(('pair', [a, rest[j + 1]]))
            j += 2
        else:
            pages.append(('single', [a]))
            j += 1
    return pages


def place_width_cm(ratio, mode):
    """Largeur (cm) occupée par la photo sur une page A4 paysage selon sa disposition."""
    if mode == 'full':
        return max(PAGE_CM[0], PAGE_CM[1] * ratio)
    if mode == 'pair':
        return min(13.85, 19.0 * ratio)
    return min(27.7, 19.0 * ratio)


def est_dpi(r, mode):
    """Résolution réelle de la photo d'origine une fois imprimée à cet emplacement (A4 paysage)."""
    w, h = r.get('w', 0), r.get('h', 0)
    if r.get('path') and total_rot(r['path']) in (90, 270):
        w, h = h, w
    if w <= 0 or h <= 0:
        return 9999.0
    return w / (place_width_cm(w / float(h), mode) / 2.54)


_RESTO = [None, False]
_RESTO_ERR = ['']


def app_dirs():
    """Dossiers où chercher les outils voisins. En version .exe (PyInstaller), __file__ est un dossier temporaire :
    on prend donc surtout le dossier du .exe lui-même."""
    here = os.path.dirname(os.path.abspath(__file__))
    cand = []
    if getattr(sys, 'frozen', False):
        cand.append(os.path.dirname(os.path.abspath(sys.executable)))
    try:
        cand.append(os.path.dirname(os.path.abspath(sys.argv[0])))
    except Exception:
        pass
    cand += [os.getcwd(), here, os.path.dirname(here)]
    cand += [os.path.join(os.path.expanduser('~'), x) for x in ('Desktop', 'Bureau', 'Documents', 'Downloads', 'Téléchargements')]
    out = []
    for d in cand:
        if d and d not in out and os.path.isdir(d):
            out.append(d)
    return out


def app_home():
    d = app_dirs()
    return d[0] if d else os.getcwd()


def _load_resto_embedded():
    """RESTAURATION PHOTOS PRO intégré dans ce fichier (rien à copier à côté). Le moteur IA s'installe dans
    un dossier fixe de ton profil : ~/.livre_annee_pro/moteur_ia"""
    import types, zlib, base64
    home = os.path.join(os.path.expanduser('~'), '.livre_annee_pro')
    os.makedirs(home, exist_ok=True)
    m = types.ModuleType("RESTAURATION_PHOTOS_PRO")
    m.__file__ = os.path.join(home, "RESTAURATION_PHOTOS_PRO.py")
    src = zlib.decompress(base64.b64decode(_RESTO_B64)).decode('utf-8')
    sys.modules["RESTAURATION_PHOTOS_PRO"] = m
    exec(compile(src, m.__file__, 'exec'), m.__dict__)
    return m


def load_resto():
    """RESTAURATION PHOTOS PRO : d'abord un fichier voisin (si tu en as une version plus récente), sinon la version intégrée."""
    if _RESTO[0]:
        return _RESTO[0]
    import importlib.util
    _RESTO_ERR[0] = ''
    for d in app_dirs():
        try:
            names = sorted(os.listdir(d))
        except Exception:
            continue
        cands = [n for n in names if n.lower().endswith('.py') and
                 re.sub(r'[^a-z]', '', n.lower()).startswith('restaurationphotospro')]
        cands.sort(key=lambda n: (n != "RESTAURATION_PHOTOS_PRO.py", len(n)))
        for n in cands:
            f = os.path.join(d, n)
            try:
                spec = importlib.util.spec_from_file_location("RESTAURATION_PHOTOS_PRO", f)
                m = importlib.util.module_from_spec(spec)
                spec.loader.exec_module(m)
                if hasattr(m, "restaurer"):
                    _RESTO[0] = m
                    return m
            except Exception:
                pass
    try:
        m = _load_resto_embedded()
        if hasattr(m, "restaurer"):
            _RESTO[0] = m
            return m
    except Exception as e:
        _RESTO_ERR[0] = "la restauration intégrée ne se charge pas : %s" % e
    return None


_RESTO_B64 = (
"""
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
Sre+jG48O7IQBVGYwweLRGxEN15Wk/+i8C7IVW
""").replace("\n", "")


def resto_ia_ready(m):
    try:
        return bool(m and m.ia_exe())
    except Exception:
        return False


def resto_resolution(pil, mode, dpi, use_ia, cap=4.0):
    """Même but que fix_resolution, mais avec le moteur de RESTAURATION PHOTOS PRO.
    Retourne (image, facteur, remarque). Sans le module : agrandissement classique."""
    m = load_resto()
    need = int(math.ceil(place_width_cm(pil.width / float(pil.height), mode) / 2.54 * dpi))
    if pil.width >= need:
        return pil, 1.0, ""
    f = min(cap, need / float(pil.width))
    if m is None:
        im, f = fix_resolution(pil, mode, dpi, cap)[:2]
        return im, f, "agrandissement classique (RESTAURATION_PHOTOS_PRO.py introuvable à côté du logiciel)"
    try:
        ia = {"agrandir": "photo"} if (use_ia and resto_ia_ready(m)) else {}
        # lumière/couleur : aucune retouche (le choix artistique reste le tien) ; seulement débruitage/déblocage + agrandissement
        im, note = m.restaurer(pil.convert("RGB"), f, force="normal",
                               couleur=dict(m.REGLAGES_DEFAUT, mode="aucun"), texture=False, ia=ia)
        return im, f, note
    except Exception as e:
        im, f = fix_resolution(pil, mode, dpi, cap)[:2]
        return im, f, "agrandissement classique (restauration impossible : %s)" % str(e)[:60]


def fix_resolution(pil, mode, dpi, cap=4.0):
    """Agrandit (LANCZOS + léger accent) la photo pour atteindre `dpi` à son emplacement. Retourne (image, facteur)."""
    need = int(math.ceil(place_width_cm(pil.width / float(pil.height), mode) / 2.54 * dpi))
    if pil.width >= need:
        return pil, 1.0
    f = min(cap, need / float(pil.width))
    im = pil.resize((int(round(pil.width * f)), int(round(pil.height * f))), Image.LANCZOS)
    im = im.filter(ImageFilter.UnsharpMask(radius=1.4, percent=40, threshold=3))
    return im, f


def make_thumb_info(path, size=(110, 85)):
    im = make_thumb(path, size)
    try:
        bw = ImageStat.Stat(im.convert('HSV')).mean[1] < 18
    except Exception:
        bw = False
    return im, bw


def cover_into(im, size):
    sc = max(size[0] / float(im.width), size[1] / float(im.height))
    nw, nh = int(math.ceil(im.width * sc)), int(math.ceil(im.height * sc))
    r = im.resize((nw, nh), Image.LANCZOS)
    x, y = (nw - size[0]) // 2, int((nh - size[1]) * 0.4)
    return r.crop((x, y, x + size[0], y + size[1]))


def dhash(pil):
    """Empreinte visuelle 64 bits (dHash) : deux photos de la même scène ont des empreintes proches."""
    g = pil.convert('L').resize((9, 8), Image.LANCZOS)
    px = list(g.getdata())
    v = 0
    for y in range(8):
        for x in range(8):
            v = (v << 1) | (1 if px[y * 9 + x] > px[y * 9 + x + 1] else 0)
    return v


def similar_pairs(chosen, dh, strict=6, near=12, secs=600):
    """Paires de photos choisies qui se ressemblent : très proches (<= strict) ou proches ET prises à moins de 10 min."""
    out = []
    ph = [(r, dh[r['path']], r['dt'].timestamp()) for r in chosen if r['path'] in dh]
    n = len(ph)
    for i in range(n):
        ri, hi, ti = ph[i]
        for j in range(i + 1, n):
            rj, hj, tj = ph[j]
            d = bin(hi ^ hj).count('1')
            if d <= near and (d <= strict or abs(ti - tj) <= secs):
                out.append((ri, rj, d))
    return out


def best_pick(rows, stars, flags, hints_of, n=10, per_period=2):
    """Les n photos les plus fortes de l'année : étoiles d'abord, puis photo clé, marqueurs (expo/vente), moments forts.
    Pas plus de `per_period` photos par chapitre au premier passage, pour que le best-of couvre l'année."""
    cand = []
    for row in rows:
        h = hints_of(row['p'])
        for r in row['chosen']:
            sc = (stars.get(r['path'], 0), 1 if r['path'] == row['key'] else 0,
                  len(flags.get(r['path'], ())), len(h.get(r['path'], ())))
            cand.append((sc, r, row))
    cand.sort(key=lambda x: (x[0], -x[1]['dt'].toordinal()), reverse=True)
    out, cnt, left = [], Counter(), []
    for sc, r, row in cand:
        if len(out) >= n:
            break
        if cnt[row['i']] < per_period:
            out.append((r, row))
            cnt[row['i']] += 1
        else:
            left.append((r, row))
    for r, row in left:
        if len(out) >= n:
            break
        out.append((r, row))
    return sorted(out, key=lambda x: x[0]['dt'])


def contact_sheet(items, title, cols=5):
    """items : [(PIL, légende)] -> planche d'ensemble."""
    cw, ch = 380, 320
    rows_n = max(1, int(math.ceil(len(items) / float(cols))))
    im = Image.new('RGB', (cols * cw + 40, rows_n * ch + 120), (244, 239, 230))
    d = ImageDraw.Draw(im)
    center_text(d, im.width / 2, 55, title, get_font(46), (40, 36, 32))
    for k, (pil, cap) in enumerate(items):
        x, y = 20 + (k % cols) * cw, 110 + (k // cols) * ch
        small, pos = fit_into(pil, (x + 10, y, x + cw - 10, y + ch - 52))
        im.paste(small, pos)
        center_text(d, x + cw / 2, y + ch - 28, cap, get_font(20), (90, 80, 70))
    return im


def chap_place(p):
    return p.get('place') or (p.get('title', '').split(',')[0] if p.get('title') else '')


def chap_title(p):
    return p.get('title') or p.get('place') or period_label(p)


POETIC = [("Premières lumières", "Quand l'année ouvre les yeux"), ("Souffle de chaleur", "Le temps ralentit, la peau se souvient"),
          ("Eaux de fête", "On rit, on s'éclabousse, on recommence"), ("Chemins de traverse", "Ce qu'on trouve en s'égarant"),
          ("Pluie d'or", "Quand le ciel lave les jours"), ("Visages d'ici", "Des sourires qui ne demandent rien"),
          ("Marées de lumière", "Le soir pose ses couleurs"), ("Entre deux saisons", "Le temps hésite, et c'est beau"),
          ("Un peu d'ailleurs", "Partir pour mieux regarder"), ("Instants volés", "Ce qui passe et que l'on retient"),
          ("Fil des jours", "Rien d'extraordinaire, tout est précieux"), ("Lanternes", "Les nuits qui brillent doucement"),
          ("Derniers feux", "L'année referme ses paupières")]


def wrap_lines(draw, text, font, width):
    lines = []
    for para in (text or '').split('\n'):
        cur = ''
        for w in para.split():
            t = (cur + ' ' + w).strip()
            if draw.textlength(t, font=font) <= width:
                cur = t
            else:
                lines.append(cur)
                cur = w
        lines.append(cur)
    return [x for x in lines if x is not None]


def priority_pick(p, k, stars, dates, score=None):
    """Choix automatique qui respecte l'importance : 3 étoiles toujours prises, puis 2 et 1 étoiles,
    puis le reste réparti dans le temps ; les jours qui comptent restent garantis."""
    st = [(stars[r['path']], r) for r in p['photos'] if stars.get(r['path'])]
    top = [r['path'] for s_, r in st if s_ >= 3]
    low = sorted([(s_, r) for s_, r in st if s_ < 3], key=lambda x: (-x[0], x[1]['dt']))
    sel = list(top)
    for s_, r in low:
        if len(sel) >= k:
            break
        sel.append(r['path'])
    rest = k - len(sel)
    if rest > 0:
        taken = set(sel)
        others = [r for r in p['photos'] if r['path'] not in taken]
        sel += auto_choose(others, rest, score)
    out, _a = ensure_dates(p, set(sel), dates, max(k, len(top)), protect=set(top) | {r['path'] for _s, r in low})
    return out


def event_hints(p, home=None, home_km=50):
    """Repère les moments forts d'une période : J = jour le plus chargé, M = rafale (moment), L = lieu inhabituel."""
    ph = p['photos']
    out = defaultdict(set)
    if not ph:
        return out
    days = defaultdict(list)
    for r in ph:
        days[r['dt'].date()].append(r)
    if len(days) > 1:
        mean = len(ph) / float(len(days))
        top = max(days.values(), key=len)
        if len(top) >= max(3, 1.5 * mean):
            out[top[len(top) // 2]['path']].add('J')
    cl, cur = [], [ph[0]]
    for r in ph[1:]:
        if (r['dt'] - cur[-1]['dt']).total_seconds() <= 600:
            cur.append(r)
        else:
            cl.append(cur)
            cur = [r]
    cl.append(cur)
    for c in cl:
        if len(c) >= 5:
            out[c[len(c) // 2]['path']].add('M')
    if home:
        for lst in days.values():
            g = [r for r in lst if r.get('gps') and haversine(home, r['gps']) > home_km]
            if g:
                out[g[len(g) // 2]['path']].add('L')
    return out


def chapter_page_photo(p, pil):
    """Page de chapitre = photo clé en pleine page, titre dessus."""
    bg = cover_into(pil.convert('RGB'), (PW, PH)).convert('RGBA')
    ov = Image.new('RGBA', (PW, PH), (0, 0, 0, 0))
    ImageDraw.Draw(ov).rectangle((0, int(PH * 0.68), PW, PH), fill=(0, 0, 0, 150))
    im = Image.alpha_composite(bg, ov).convert('RGB')
    d = ImageDraw.Draw(im)
    sub = p.get('subtitle', '')
    center_text(d, PW / 2, PH * (0.75 if sub else 0.78), chap_title(p), get_font(84), (255, 255, 255))
    if sub:
        center_text(d, PW / 2, PH * 0.84, sub, get_font(40), (240, 236, 228))
    place = chap_place(p)
    center_text(d, PW / 2, PH * (0.92 if sub else 0.88),
                (place + ' · ' if place and place != chap_title(p) else '') + period_dates_text(p), get_font(30), (225, 225, 225))
    return im


def heat_color(n, mx):
    if n <= 0:
        return (226, 222, 214)
    t = min(1.0, 0.25 + 0.75 * math.log(1 + n) / math.log(1 + max(2, mx)))
    base = (224, 122, 40)
    return tuple(int(255 - (255 - b) * t) for b in base)


def calendar_page(year, counts, title):
    import calendar
    im = Image.new('RGB', (PW, PH), (250, 247, 241))
    d = ImageDraw.Draw(im)
    center_text(d, PW / 2, 90, title, get_font(60), (40, 36, 32))
    cols, rows = 4, 3
    mw, mh = (PW - 160) // cols, (PH - 250) // rows
    cell = min((mw - 30) // 7, (mh - 70) // 6)
    mx = max(counts.values()) if counts else 1
    for m in range(1, 13):
        cx, cy = 80 + ((m - 1) % cols) * mw, 180 + ((m - 1) // cols) * mh
        d.text((cx, cy), FR_MONTHS[m - 1].capitalize(), font=get_font(30), fill=(70, 60, 50))
        first, ndays = calendar.monthrange(year, m)
        for day in range(1, ndays + 1):
            idx = first + day - 1
            x, y = cx + (idx % 7) * cell, cy + 45 + (idx // 7) * cell
            n = counts.get(dt.date(year, m, day), 0)
            d.rectangle((x, y, x + cell - 4, y + cell - 4), fill=heat_color(n, mx))
    center_text(d, PW / 2, PH - 40, "Plus la case est foncée, plus il y a eu de photos ce jour-là",
                get_font(24), (120, 110, 100))
    return im


def stats_page(title, items, lines):
    im = Image.new('RGB', (PW, PH), (244, 239, 230))
    d = ImageDraw.Draw(im)
    center_text(d, PW / 2, 110, title, get_font(64), (40, 36, 32))
    cols = 3
    cw = (PW - 200) // cols
    for i, (val, label) in enumerate(items):
        cx, cy = 100 + (i % cols) * cw + cw // 2, 300 + (i // cols) * 260
        center_text(d, cx, cy, str(val), get_font(96), (200, 100, 30))
        center_text(d, cx, cy + 80, label, get_font(32), (80, 72, 64))
    y = PH - 70 - 38 * len(lines)
    for ln in lines:
        center_text(d, PW / 2, y, ln, get_font(28), (100, 90, 80))
        y += 38
    return im


LAND_PATH = os.path.join(os.path.expanduser('~'), '.livre_annee_pro_land.json')
LAND_URLS = ('https://cdn.jsdelivr.net/npm/world-atlas@2/land-50m.json',
             'https://unpkg.com/world-atlas@2/land-50m.json',
             'https://cdn.jsdelivr.net/npm/world-atlas@2/land-110m.json')


def decode_topojson_land(topo):
    """TopoJSON (world-atlas, objet « land ») -> liste de contours [[(lon, lat), ...], ...]."""
    sc, tr = (topo.get('transform') or {}).get('scale', (1, 1)), (topo.get('transform') or {}).get('translate', (0, 0))
    arcs = []
    for arc in topo['arcs']:
        x = y = 0
        pts = []
        for dx, dy in arc:
            x += dx
            y += dy
            pts.append((x * sc[0] + tr[0], y * sc[1] + tr[1]))
        arcs.append(pts)

    def ring(idx):
        out = []
        for i in idx:
            a = arcs[i] if i >= 0 else arcs[~i][::-1]
            out.extend(a if not out else a[1:])
        return out
    rings = []
    obj = topo['objects'].get('land') or next(iter(topo['objects'].values()))
    geoms = obj.get('geometries') or [obj]
    for g in geoms:
        polys = g['arcs'] if g['type'] == 'MultiPolygon' else [g['arcs']] if g['type'] == 'Polygon' else []
        for poly in polys:
            if poly:
                rings.append(ring(poly[0]))      # contour extérieur uniquement
    return rings


_LAND = []


def load_land(allow_download=True):
    """Fond de carte (terres émergées, domaine public Natural Earth). Téléchargé une fois, gardé sur le PC."""
    if _LAND:
        return _LAND[0]
    rings = None
    try:
        if os.path.exists(LAND_PATH):
            rings = [[tuple(p) for p in r] for r in json.load(open(LAND_PATH, encoding='utf-8'))]
    except Exception:
        rings = None
    if not rings and allow_download:
        import urllib.request
        for url in LAND_URLS:
            try:
                req = urllib.request.Request(url, headers={'User-Agent': 'LivreAnneePro/1.0 (outil personnel)'})
                with urllib.request.urlopen(req, timeout=20) as resp:
                    rings = decode_topojson_land(json.loads(resp.read().decode('utf-8')))
                if rings:
                    try:
                        json.dump([[(round(a, 2), round(b, 2)) for a, b in r] for r in rings],
                                  open(LAND_PATH, 'w', encoding='utf-8'))
                    except Exception:
                        pass
                    break
            except Exception:
                rings = None
    _LAND.append(rings or [])
    return _LAND[0]


def latin_only(s):
    """Vrai si le texte n'a que des lettres latines (la police du livre n'a pas le thaï, l'arabe, etc.)."""
    return all(ord(c) < 0x250 or c in '’–—·…' for c in s or '')


def clean_places(labels):
    """[(lat, lon, nom)] -> [{'lat','lon','name','n'}] : doublons fusionnés, noms non latins remplacés,
    titres poétiques ignorés."""
    poetic = {t for t, _s in POETIC}
    agg = {}
    for lat, lon, name in labels:
        name = (name or '').strip()
        if not name or name in poetic or (', ' not in name and name.lower() in {t.lower() for t in poetic}):
            continue
        a = agg.setdefault(name, {'lat': 0.0, 'lon': 0.0, 'name': name, 'n': 0})
        a['lat'] += lat
        a['lon'] += lon
        a['n'] += 1
    good = []
    for a in agg.values():
        a['lat'] /= a['n']
        a['lon'] /= a['n']
        good.append(a)
    ok = [a for a in good if latin_only(a['name'])]
    for a in good:
        if latin_only(a['name']):
            continue
        country = (a['name'].split(',')[-1].strip() if ',' in a['name'] else '')
        near = [b for b in ok if haversine((a['lat'], a['lon']), (b['lat'], b['lon'])) < 120]
        if near:
            min(near, key=lambda b: haversine((a['lat'], a['lon']), (b['lat'], b['lon'])))['n'] += a['n']
        elif country and latin_only(country):
            a['name'] = country
            ok.append(a)
    return ok


def _nice_step(span):
    for s in (0.5, 1, 2, 5, 10, 20, 30):
        if span / s <= 7:
            return s
    return 45


def _draw_view(im, box, bbox, land, markers, numbered, ttl_font=None):
    """Dessine une vue cartographique dans `box` ; bbox = (lat0, lat1, lon0, lon1). Retourne la fonction de projection."""
    d0 = ImageDraw.Draw(im)
    x0, y0, x1, y1 = box
    bw, bh = x1 - x0, y1 - y0
    la0, la1, lo0, lo1 = bbox
    kx = math.cos(math.radians((la0 + la1) / 2))
    w, h = (lo1 - lo0) * kx, (la1 - la0)
    if w / h < bw / float(bh):                       # trop étroit : on élargit la longitude
        w2 = h * bw / float(bh)
        lo0 -= (w2 - w) / kx / 2
        lo1 += (w2 - w) / kx / 2
    else:
        h2 = w * bh / float(bw)
        la0 -= (h2 - h) / 2
        la1 += (h2 - h) / 2
    sc = bw / ((lo1 - lo0) * kx)

    def proj(lat, lon):
        return (lon - lo0) * kx * sc, (la1 - lat) * sc
    sub = Image.new('RGB', (bw, bh), (206, 224, 236))
    d = ImageDraw.Draw(sub)
    if land:
        for r in land:
            xs = [p[0] for p in r]
            ys = [p[1] for p in r]
            if max(xs) < lo0 or min(xs) > lo1 or max(ys) < la0 or min(ys) > la1:
                continue
            pp = [proj(b, a) for a, b in r]
            if len(pp) >= 3:
                d.polygon(pp, fill=(244, 238, 222), outline=(150, 150, 140))
    st = _nice_step(max(lo1 - lo0, la1 - la0))
    f_small = get_font(17)
    v = math.floor(lo0 / st) * st
    while v <= lo1:
        px = proj(la1, v)[0]
        d.line((px, 0, px, bh), fill=(190, 205, 216), width=1)
        if px > 70:
            d.text((px + 3, bh - 22), "%g°E" % v, font=f_small, fill=(110, 125, 140))
        v += st
    v = math.floor(la0 / st) * st
    while v <= la1:
        py = proj(v, lo0)[1]
        d.line((0, py, bw, py), fill=(190, 205, 216), width=1)
        if py < bh - 40:
            d.text((4, py - 20), "%g°N" % v, font=f_small, fill=(110, 125, 140))
        v += st
    im.paste(sub, (x0, y0))
    d0.rectangle((x0, y0, x1, y1), outline=(90, 100, 110), width=3)
    P = lambda lat, lon: (x0 + proj(lat, lon)[0], y0 + proj(lat, lon)[1])
    return P, (la0, la1, lo0, lo1)


def _group_markers(places, P, min_px):
    """Regroupe les lieux dont les repères se toucheraient à l'écran. Retourne [(x, y, [lieux])] triés de l'ouest vers l'est."""
    groups = []
    for pl in sorted(places, key=lambda a: -a['n']):
        x, y = P(pl['lat'], pl['lon'])
        for g in groups:
            if math.hypot(g[0] - x, g[1] - y) < min_px:
                g[2].append(pl)
                break
        else:
            groups.append([x, y, [pl]])
    return sorted(groups, key=lambda g: g[0])


def _regions(places, limit=3):
    """Regroupe les lieux en zones (France / Grèce / Asie du Sud-Est…) : 3 zones au maximum."""
    for thr in (400, 900, 1600, 2500, 4000, 8000, 20000):
        regs = []
        for pl in places:
            hit = [r for r in regs if any(haversine((pl['lat'], pl['lon']), (q['lat'], q['lon'])) < thr for q in r)]
            for r in hit[1:]:
                hit[0].extend(r)
                regs.remove(r)
            if hit:
                hit[0].append(pl)
            else:
                regs.append([pl])
        if len(regs) <= limit:
            break
    return sorted(regs, key=lambda r: sum(p['lon'] for p in r) / len(r))


def _fit_text(d, txt, font, maxw):
    while d.textlength(txt, font=font) > maxw and len(txt) > 4:
        txt = txt[:-2].rstrip(', ') + '…'
    return txt


def map_page(title, pts, labels):
    places = clean_places(labels)
    if not places and not pts:
        return None
    if not places:                              # pas de noms : points GPS seuls, regroupés
        places = [{'lat': a, 'lon': b, 'name': 'Lieu %d' % (i + 1), 'n': 1}
                  for i, (a, b) in enumerate(sorted({(round(p[0], 1), round(p[1], 1)) for p in pts})[:40])]
    land = load_land()
    im = Image.new('RGB', (PW, PH), (250, 247, 240))
    d = ImageDraw.Draw(im)
    center_text(d, PW / 2, 70, title, get_font(56), (40, 50, 60))
    regs = _regions(places)
    f_num, f_leg, f_reg = get_font(24), get_font(25), get_font(30)
    r_mk = 17
    num = [0]
    allp = [p for r in regs for p in r]
    # ---- carte d'ensemble (si plusieurs zones) ----
    if len(regs) > 1:
        ob = (100, 125, PW - 100, 585)
        la = [p['lat'] for p in allp]
        lo = [p['lon'] for p in allp]
        pad = 0.18
        bb = (min(la) - 6 - pad * (max(la) - min(la)), max(la) + 6 + pad * (max(la) - min(la)),
              min(lo) - 10 - pad * (max(lo) - min(lo)), max(lo) + 10 + pad * (max(lo) - min(lo)))
        bb = (max(bb[0], -60), min(bb[1], 80), max(bb[2], -180), min(bb[3], 180))
        P0, _ = _draw_view(im, ob, bb, land, [], False)
        boxes = []
        for r in regs:
            la_ = [p['lat'] for p in r]
            lo_ = [p['lon'] for p in r]
            xa, ya = P0(max(la_), min(lo_))
            xb, yb = P0(min(la_), max(lo_))
            xa, ya, xb, yb = xa - 22, ya - 22, xb + 22, yb + 22
            d.rectangle((xa, ya, xb, yb), outline=(190, 80, 40), width=3)
            boxes.append((xa, ya, xb, yb))
        for r in regs:
            for p in r:
                x, y = P0(p['lat'], p['lon'])
                d.ellipse((x - 6, y - 6, x + 6, y + 6), fill=(224, 122, 40), outline=(255, 255, 255), width=2)
        top = 625
        n = len(regs)
        gap = 36
        vw = (PW - 200 - gap * (n - 1)) // n
        views = [((100 + i * (vw + gap), top, 100 + i * (vw + gap) + vw, top + 400)) for i in range(n)]
        leg_y = top + 420
        leg_lines = 6
    else:
        views = [(100, 140, PW - 560, PH - 130)]
        leg_y = None
        leg_lines = 0
    # ---- une vue par zone ----
    for ri, r in enumerate(regs):
        la_ = [p['lat'] for p in r]
        lo_ = [p['lon'] for p in r]
        sp = max(max(la_) - min(la_), (max(lo_) - min(lo_)) * math.cos(math.radians(sum(la_) / len(la_))), 4.5)
        cla, clo = (max(la_) + min(la_)) / 2, (max(lo_) + min(lo_)) / 2
        hl = sp * 0.62 + 0.4
        bb = (cla - hl, cla + hl, clo - hl / math.cos(math.radians(cla)), clo + hl / math.cos(math.radians(cla)))
        P, _ = _draw_view(im, views[ri], bb, land, r, True)
        groups = _group_markers(r, P, 2 * r_mk - 2)
        # nom de la zone (pays) au-dessus de la vue
        countries = Counter(p['name'].split(',')[-1].strip() for p in r)
        zone = ' · '.join(c for c, _ in countries.most_common(3))
        center_text(d, (views[ri][0] + views[ri][2]) / 2, views[ri][1] - 24, zone, f_reg, (60, 70, 80))
        legend = []
        for g in groups:
            num[0] += 1
            x, y = g[0], g[1]
            d.ellipse((x - r_mk, y - r_mk, x + r_mk, y + r_mk), fill=(224, 122, 40), outline=(255, 255, 255), width=3)
            center_text(d, x, y, str(num[0]), f_num, (255, 255, 255))
            names = sorted(g[2], key=lambda a: -a['n'])
            nm = names[0]['name'] + (' et environs' if len(names) > 1 else '')
            legend.append((num[0], nm, sum(a['n'] for a in g[2])))
        vx, vy = views[ri][0], views[ri][1]
        if leg_y:
            yy = leg_y
            for k, nm, cnt in legend[:leg_lines]:
                d.ellipse((vx, yy + 2, vx + 28, yy + 30), fill=(224, 122, 40))
                center_text(d, vx + 14, yy + 16, str(k), get_font(18), (255, 255, 255))
                d.text((vx + 38, yy + 1), _fit_text(d, nm, f_leg, views[ri][2] - vx - 40), font=f_leg, fill=(40, 50, 60))
                yy += 34
            if len(legend) > leg_lines:
                d.text((vx + 38, yy), "… et %d autres lieux" % (len(legend) - leg_lines), font=get_font(21), fill=(110, 120, 130))
        else:
            yy = views[ri][1]
            lx = views[ri][2] + 40
            d.text((lx, yy), "Les lieux", font=get_font(36), fill=(40, 50, 60))
            yy += 60
            for k, nm, cnt in legend[:18]:
                d.ellipse((lx, yy + 2, lx + 32, yy + 34), fill=(224, 122, 40))
                center_text(d, lx + 16, yy + 18, str(k), get_font(20), (255, 255, 255))
                d.text((lx + 44, yy + 2), _fit_text(d, nm, f_leg, PW - 100 - lx - 44), font=f_leg, fill=(40, 50, 60))
                yy += 42
            if len(legend) > 18:
                d.text((lx + 44, yy), "… et %d autres lieux" % (len(legend) - 18), font=get_font(21), fill=(110, 120, 130))
    foot = "Carte des lieux de prise de vue" + ("" if land else "  (fond de carte : connexion Internet requise une fois)")
    center_text(d, PW / 2, PH - 40, foot, get_font(22), (120, 130, 140))
    if land:
        center_text(d, PW / 2, PH - 16, "Données : Natural Earth (domaine public)", get_font(16), (150, 155, 160))
    return im


def compare_lines(cur, prev):
    out = []
    for key, label in (('personal', 'photos personnelles'), ('kept', 'photos dans le livre'),
                       ('periods', 'périodes'), ('pages', 'pages'), ('active_days', 'jours actifs')):
        a, b = cur.get(key, 0), prev.get(key, 0)
        pc = '' if not b else ', %+d %%' % int(round(100.0 * (a - b) / b))
        out.append("%s : %d (contre %d en %s%s)" % (label, a, b, prev.get('year', '?'), pc))
    return out


DEFAULT_MUSIC = [True]
MUSIC_TITLE = "Canon in D Major"
MUSIC_FILE = "Canon in D Major.mp3"
MUSIC_URLS = ('https://incompetech.com/music/royalty-free/mp3-royaltyfree/Canon%20in%20D%20Major.mp3',
              'http://aux.incompetech.com/music/royalty-free/mp3-royaltyfree/Canon%20in%20D%20Major.mp3',
              'https://commons.wikimedia.org/wiki/Special:FilePath/Canon_in_D_Major_(ISRC_USUAN1100301).mp3')
MUSIC_CREDIT = ("%s Kevin MacLeod (incompetech.com)\n"
                "Licensed under Creative Commons: By Attribution 4.0\n"
                "https://creativecommons.org/licenses/by/4.0/\n") % MUSIC_TITLE


def default_music_path():
    """Musique par défaut (Canon in D Major, Kevin MacLeod, CC BY). Téléchargée UNE fois puis gardée sur le PC.
    Retourne le chemin du fichier, ou '' si impossible (pas d'Internet) : le film est alors fait sans musique."""
    import urllib.request
    d = os.path.join(os.path.expanduser('~'), '.livre_annee_pro', 'musique')
    f = os.path.join(d, MUSIC_FILE)
    try:
        if os.path.isfile(f) and os.path.getsize(f) > 200000:
            return f
        os.makedirs(d, exist_ok=True)
    except Exception:
        return ''
    for url in MUSIC_URLS:
        try:
            req = urllib.request.Request(url, headers={'User-Agent': 'LivreAnneePro/1.0'})
            with urllib.request.urlopen(req, timeout=40) as r:
                data = r.read()
            if len(data) > 200000 and (data[:3] == b'ID3' or data[:2] in (b'\xff\xfb', b'\xff\xf3', b'\xff\xf2')):
                with open(f + '.part', 'wb') as g:
                    g.write(data)
                os.replace(f + '.part', f)
                return f
        except Exception:
            continue
    return ''


def make_film(items, out_path, sec, music, prog, stop):
    """Diaporama MP4 avec fondus enchaînés. items : ('title', texte, sous-titre) ou ('photo', chemin)."""
    import cv2
    import numpy as np
    import shutil as _sh, subprocess
    W, H, FPS = 1920, 1080, 25
    tmp = out_path + '.tmp.mp4'
    used_default = False
    if not (music and os.path.isfile(music)) and DEFAULT_MUSIC[0]:
        prog(0, "Film : musique par défaut (%s)…" % MUSIC_TITLE)
        music = default_music_path()
        used_default = bool(music)
        if not music:
            prog(0, "Film : musique par défaut indisponible (pas d'Internet ?) — film sans musique")
    if used_default:        # crédit obligatoire (licence CC BY) : affiché à la fin du film
        items = list(items) + [('title', "Musique : %s" % MUSIC_TITLE, "Kevin MacLeod (incompetech.com) — CC BY 4.0")]
    vw = cv2.VideoWriter(tmp, cv2.VideoWriter_fourcc(*'mp4v'), FPS, (W, H))
    if not vw.isOpened():
        raise RuntimeError("impossible de créer la vidéo (codec mp4v indisponible)")

    def frame_from(im):
        im = im.convert('RGB')
        sc = min(W / float(im.width), H / float(im.height))
        r = im.resize((max(1, int(im.width * sc)), max(1, int(im.height * sc))), Image.LANCZOS)
        bg = Image.new('RGB', (W, H), (0, 0, 0))
        bg.paste(r, ((W - r.width) // 2, (H - r.height) // 2))
        return cv2.cvtColor(np.array(bg), cv2.COLOR_RGB2BGR)

    def load(it):
        if it[0] == 'title':
            im = Image.new('RGB', (W, H), (18, 18, 18))
            d = ImageDraw.Draw(im)
            center_text(d, W / 2, H * 0.45, it[1], get_font(90), (245, 240, 230))
            center_text(d, W / 2, H * 0.58, it[2], get_font(44), (180, 170, 160))
            return frame_from(im)
        with Image.open(it[1]) as im:
            try:
                im.draft('RGB', (W * 2, H * 2))
            except Exception:
                pass
            im = upright(im, it[1])
            im.load()
            return frame_from(im)

    fade = int(0.8 * FPS)
    prev = None
    nframes = 0
    try:
        for i, it in enumerate(items):
            if stop.is_set():
                break
            f = load(it)
            hold = int((sec if it[0] == 'photo' else 2.2) * FPS)
            if prev is not None:
                for k in range(1, fade + 1):
                    a = k / float(fade)
                    vw.write(cv2.addWeighted(prev, 1 - a, f, a, 0))
                nframes += fade
                hold = max(1, hold - fade)
            for _ in range(hold):
                vw.write(f)
            prev = f
            nframes += hold
            prog(70.0 * (i + 1) / len(items), "Film : image %d / %d" % (i + 1, len(items)))
    finally:
        vw.release()
    if stop.is_set():
        try:
            os.remove(tmp)
        except Exception:
            pass
        return None
    ff = _sh.which('ffmpeg')
    flags = 0x08000000 if os.name == 'nt' else 0
    if ff:
        prog(70, "Film : encodage final (ffmpeg) — la barre avance, patience…")
        cmd = [ff, '-y', '-i', tmp]
        if music and os.path.isfile(music):
            # la musique tourne en boucle jusqu'à la fin du film (sinon le film serait coupé quand elle s'arrête)
            dur_ = max(1.0, nframes / float(FPS))
            cmd += ['-stream_loop', '-1', '-i', music, '-map', '0:v', '-map', '1:a', '-c:a', 'aac', '-b:a', '192k',
                    '-af', 'afade=t=out:st=%.2f:d=4' % max(0.0, dur_ - 4), '-shortest']
        cmd += ['-c:v', 'libx264', '-pix_fmt', 'yuv420p', '-crf', '20', '-progress', 'pipe:1', '-nostats', out_path]
        dur = max(1.0, nframes / float(FPS))
        proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True, creationflags=flags)
        try:
            for line in proc.stdout:
                if stop.is_set():
                    proc.kill()
                    break
                line = line.strip()
                if line.startswith('out_time_us=') or line.startswith('out_time_ms='):
                    try:
                        sec = float(line.split('=')[1]) / 1e6
                    except ValueError:
                        continue
                    f_ = min(1.0, sec / dur)
                    prog(70 + 29.0 * f_, "Film : encodage final (ffmpeg) %d %%" % int(100 * f_))
        finally:
            proc.wait()
        if proc.returncode == 0 and not stop.is_set():
            os.remove(tmp)
            if used_default:
                try:
                    with open(os.path.join(os.path.dirname(os.path.abspath(out_path)), 'CREDITS_MUSIQUE.txt'), 'w', encoding='utf-8') as cf:
                        cf.write("Musique du film :\n\n" + MUSIC_CREDIT + "\nÀ mettre dans la description de la vidéo si tu la publies.\n")
                except Exception:
                    pass
            return out_path
        if stop.is_set():
            for pth in (tmp, out_path):
                try:
                    os.remove(pth)
                except Exception:
                    pass
            return None
        prog(99, "Film : ffmpeg a échoué, version sans musique")
    os.replace(tmp, out_path)       # sans ffmpeg : vidéo sans musique
    return out_path


def rebuild_from_folders(out, do_pdf, do_film, opt, prog, stop):
    """Refait le PDF et/ou le film à partir de ce qui reste dans les dossiers de chapitres NN_titre/ du dossier de sortie.
    Une photo supprimée d'un dossier disparaît du livre ; l'ordre, les titres, la photo clé et les étoiles viennent de
    LIVRE_PHOTO_PRO_structure.json (sinon : ordre des noms de fichiers, titres de TITRES.txt)."""
    import datetime as _dt
    out = os.path.abspath(out)
    if not os.path.isdir(out):
        return {'summary': "Le dossier de sortie n'existe pas : %s" % out}
    struct = load_json(os.path.join(out, "LIVRE_PHOTO_PRO_structure.json"), {})
    proj = load_json(os.path.join(out, "projet_livre.json"), {})
    year = int(struct.get('year') or (proj.get('stats') or {}).get('year') or _dt.date.today().year)
    exts = ('.jpg', '.jpeg', '.png', '.tif', '.tiff', '.webp')
    dirs = {}
    for nm in os.listdir(out):
        m = re.match(r'^(\d\d)_', nm)
        if m and os.path.isdir(os.path.join(out, nm)):
            dirs[int(m.group(1))] = os.path.join(out, nm)
    if not dirs:
        return {'summary': "Aucun dossier de chapitre (01_..., 02_...) dans %s.\nCoche « Copier les photos choisies dans un dossier par période » puis exporte une première fois." % out}
    titles = {}
    tp = os.path.join(out, "TITRES.txt")
    if os.path.isfile(tp):
        with open(tp, 'r', encoding='utf-8-sig') as fh:
            for ln in fh:
                if ln.startswith('#') or ';' not in ln:
                    continue
                a = [x.strip() for x in ln.rstrip('\n').split(';')]
                if a[0].isdigit():
                    titles[int(a[0])] = (a + ['', '', ''])[1:4]
    chap_meta = {c['number']: c for c in struct.get('chapters', [])}
    chapters = []
    for num in sorted(dirs):
        d = dirs[num]
        files = sorted(f for f in os.listdir(d) if f.lower().endswith(exts))
        if not files:
            continue
        meta = chap_meta.get(num, {})
        entries = {os.path.basename(ph['file']): ph for ph in meta.get('photos', [])}
        known = sorted([f for f in files if f in entries], key=lambda f: entries[f].get('order', 0))
        unknown = [f for f in files if f not in entries]
        recs = []
        for f in known + unknown:
            pa = os.path.join(d, f)
            ph = entries.get(f)
            try:
                with Image.open(pa) as im:
                    w, h = im.size
                    try:
                        o = im.getexif().get(274, 1)
                    except Exception:
                        o = 1
                    if o in (5, 6, 7, 8):
                        w, h = h, w
            except Exception:
                continue
            when = None
            if ph:
                try:
                    when = _dt.datetime.strptime(ph['date'], '%Y-%m-%d %H:%M')
                except Exception:
                    when = None
            if when is None:
                when = _dt.datetime.fromtimestamp(os.path.getmtime(pa))
            recs.append({'path': pa, 'dt': when, 'port': h > w, 'w': w, 'h': h, 'stars': (ph or {}).get('stars', 0),
                         'caption': (ph or {}).get('caption', ''), 'phone': (ph or {}).get('phone', False)})
        if not recs:
            continue
        t = titles.get(num, [meta.get('title', ''), meta.get('subtitle', ''), meta.get('text', '')])
        try:
            st_d = _dt.date.fromisoformat(meta['start']) if meta.get('start') else min(r['dt'] for r in recs).date()
            en_d = _dt.date.fromisoformat(meta['end']) if meta.get('end') else max(r['dt'] for r in recs).date()
        except Exception:
            st_d, en_d = min(r['dt'] for r in recs).date(), max(r['dt'] for r in recs).date()
        folder_title = re.sub(r'^\d\d_', '', os.path.basename(d)).replace('_', ' ')
        pp = {'start': st_d, 'end': en_d, 'title': t[0] or ('' if meta.get('title') is None else meta.get('title', '')) or '',
              'subtitle': t[1], 'text': t[2], 'place': meta.get('place', ''), 'photos': recs, 'folder': folder_title}
        if not pp['title'] and not pp['place']:
            pp['title'] = folder_title
        key = None
        kp = meta.get('key_photo')
        if kp:
            kb = os.path.basename(kp)
            key = next((r['path'] for r in recs if os.path.basename(r['path']) == kb), None)
        chapters.append({'num': num, 'p': pp, 'recs': recs, 'key': key})
    if not chapters:
        return {'summary': "Aucune photo restante dans les dossiers de chapitres."}
    n_photos = sum(len(c['recs']) for c in chapters)
    notes = []
    stamp = time.strftime('%Y%m%d_%H%M%S')
    arch = os.path.join(out, '_ANCIENNES_VERSIONS', stamp)

    def put_aside(path):
        if os.path.exists(path):
            os.makedirs(arch, exist_ok=True)
            shutil.move(path, os.path.join(arch, os.path.basename(path)))

    # ---- PDF
    n_pages = 0
    if do_pdf:
        pdf_path = os.path.join(out, "LIVRE_APERCU_%s.pdf" % _dt.date.today().strftime('%Y%m%d'))
        put_aside(pdf_path)
        pdf = MiniPDF(pdf_path)

        def add_page(pg, q=85):
            nonlocal n_pages
            pdf.add_jpeg(jpeg_bytes(pg, q), pg.width, pg.height)
            n_pages += 1
        done = 0
        try:
            if opt.get('open'):
                prog(1, "PDF : pages d'ouverture…")
                cal = Counter()
                for k_, v_ in (struct.get('calendar') or {}).items():
                    try:
                        cal[_dt.date.fromisoformat(k_)] = v_
                    except Exception:
                        pass
                if not cal:
                    cal = Counter(r['dt'].date() for c in chapters for r in c['recs'])
                add_page(calendar_page(year, cal, "%d — les jours où j'ai photographié" % year))
                stt = dict(struct.get('stats') or proj.get('stats') or {})
                items = [(stt.get('personal', n_photos), "photos prises"), (stt.get('active_days', len(cal)), "jours de photo"),
                         (stt.get('periods', len(chapters)), "périodes d'activité"), (n_photos, "photos dans ce livre"),
                         (0, "pages"), (struct.get('places', 0), "lieux")]
                n_pg_est = 0
                for c in chapters:
                    n_pg_est += len(layout_pages(c['recs'], c['key'], set()))
                items[4] = (n_pg_est + len(chapters) + 3, "pages")
                add_page(stats_page("%d en chiffres" % year, items, []))
                mp = map_page("%d — les lieux" % year, [tuple(x) for x in struct.get('map_points', [])],
                              [tuple(x) for x in struct.get('map_labels', [])])
                if mp is not None:
                    add_page(mp)
            for c in chapters:
                if stop.is_set():
                    break
                recs, key, pp = c['recs'], c['key'], c['p']
                big = {r['path'] for r in recs if r.get('stars', 0) >= 3} if opt.get('starfull') else set()
                pages = layout_pages(recs, key if opt.get('keychap') else key, big)
                pil_of = {}
                for r in recs:
                    if stop.is_set():
                        break
                    try:
                        with Image.open(r['path']) as im:
                            try:
                                im.draft('RGB', (3000, 3000))
                            except Exception:
                                pass
                            im = upright(im, r['path']).convert('RGB')
                            im.thumbnail((2400, 2400))
                            pil_of[r['path']] = im.copy()
                    except Exception:
                        pass
                    done += 1
                    prog(2 + 58.0 * done / max(1, n_photos), "PDF : chapitre %02d — photo %d / %d" % (c['num'], done, n_photos))
                cap_place = (chap_place(pp) + ' · ') if chap_place(pp) else ''
                if opt.get('chap'):
                    if opt.get('keychap') and key and key in pil_of:
                        add_page(chapter_page_photo(pp, pil_of[key]), 88)
                    else:
                        add_page(chapter_page(pp, len(recs)), 88)
                for mode, its in pages:
                    its = [r for r in its if r['path'] in pil_of]
                    if not its:
                        continue
                    if mode == 'full' and opt.get('keychap') or (mode == 'full' and opt.get('starfull')):
                        add_page(full_page(pil_of[its[0]['path']]), 88)
                    elif mode == 'full':
                        add_page(photo_page([(pil_of[its[0]['path']], its[0]['dt'], cap_place + fdate(its[0]['dt'].date()))], opt.get('legend', True)))
                    else:
                        add_page(photo_page([(pil_of[r['path']], r['dt'], cap_place + fdate(r['dt'].date())) for r in its],
                                            opt.get('legend', True)))
                pil_of.clear()
        finally:
            pdf.close()
        prog(60, "✔ PDF terminé (%d pages) : %s" % (n_pages, os.path.basename(pdf_path)))
        notes.append("PDF refait : %s (%d pages, %d photos)" % (os.path.basename(pdf_path), n_pages, n_photos))
    # ---- LEGENDES / TITRES / structure à jour (pour LIVRE PHOTO PRO)
    try:
        with open(os.path.join(out, "LEGENDES.txt"), 'w', encoding='utf-8-sig') as fh:
            fh.write("# nom du fichier ; légende  (lu par LIVRE PHOTO PRO)\n")
            for c in chapters:
                cp = (chap_place(c['p']) + ' · ') if chap_place(c['p']) else ''
                for r in c['recs']:
                    fh.write("%s ; %s\n" % (os.path.basename(r['path']), r.get('caption') or (cp + fdate(r['dt'].date()))))
        if struct.get('chapters'):
            keep_names = {os.path.basename(r['path']) for c in chapters for r in c['recs']}
            put_copy = os.path.join(arch, "LIVRE_PHOTO_PRO_structure.json")
            os.makedirs(arch, exist_ok=True)
            shutil.copy2(os.path.join(out, "LIVRE_PHOTO_PRO_structure.json"), put_copy)
            new_ch = []
            for ch in struct['chapters']:
                ph2 = [ph for ph in ch.get('photos', []) if os.path.basename(ph['file']) in keep_names]
                for n_, ph in enumerate(ph2, 1):
                    ph['order'] = n_
                if ph2:
                    ch['photos'] = ph2
                    new_ch.append(ch)
            struct['chapters'] = new_ch
            save_json(os.path.join(out, "LIVRE_PHOTO_PRO_structure.json"), struct)
    except Exception:
        pass
    # ---- Film
    if do_film and not stop.is_set():
        film_items = [('title', "L'année %d" % year, "%d photos" % n_photos)]
        for c in chapters:
            film_items.append(('title', chap_title(c['p']), c['p'].get('subtitle') or period_dates_text(c['p'])))
            order = ([r for r in c['recs'] if r['path'] == c['key']] + [r for r in c['recs'] if r['path'] != c['key']]) if c['key'] else c['recs']
            film_items += [('photo', r['path']) for r in order]
        film_items.append(('title', "Fin", str(year)))
        fpath = os.path.join(out, "FILM_ANNEE_%d.mp4" % year)
        put_aside(fpath)
        try:
            r_ = make_film(film_items, fpath, opt.get('filmsec', 3.0), opt.get('music', ''),
                           lambda pc, m: prog((60 if do_pdf else 0) + (39.0 if do_pdf else 99.0) * pc / 100.0, m), stop)
            if r_:
                notes.append("Film refait : %s" % os.path.basename(fpath))
        except ImportError:
            notes.append("Film non créé : installer OpenCV (pip install opencv-python)")
        except Exception as e:
            notes.append("Film non créé : %s" % e)
    if os.path.isdir(arch):
        notes.append("Anciens fichiers mis de côté (rien n'est supprimé) : _ANCIENNES_VERSIONS/%s" % stamp)
    return {'summary': "Dossier : %s\nChapitres : %d · photos retrouvées dans les dossiers : %d\n" % (out, len(chapters), n_photos) + "\n".join(notes)}


# ======================================================================================
#  CANVAS : barre de progression + petit coureur photographe
# ======================================================================================
class Runner(tk.Canvas):
    def __init__(self, master, **kw):
        super().__init__(master, height=58, bg='white', highlightthickness=1,
                         highlightbackground='#777777', **kw)
        self.pct, self.step, self.done = 0.0, 0, False
        self.wait = None            # (texte, t0, durée max en s) quand l'IA travaille : sablier animé
        self.bind('<Configure>', lambda e: self.redraw())

    def wait_on(self, label, t0, maxsec):
        self.wait = (label, t0, float(maxsec))
        self.redraw()

    def wait_off(self):
        if self.wait:
            self.wait = None
            self.redraw()

    def draw_hourglass(self, cx, cy, frac, flip):
        """Sablier animé : le sable du haut descend, un filet tombe, le bas se remplit."""
        w, h = 11, 15
        c = '#5d4037'
        top_f = max(0.0, 1.0 - frac)           # sable restant en haut
        bot_f = min(1.0, frac)
        # sable du haut (triangle qui rétrécit vers le bas)
        th = h * top_f
        if th > 0.5:
            self.create_polygon(cx - w * top_f, cy - h + (h - th), cx + w * top_f, cy - h + (h - th), cx, cy, fill='#f9a825', outline='')
        # sable du bas (triangle qui grandit)
        bh = h * bot_f
        if bh > 0.5:
            self.create_polygon(cx - w * bot_f, cy + h, cx + w * bot_f, cy + h, cx, cy + h - bh, fill='#f9a825', outline='')
        if frac < 0.995:
            self.create_line(cx, cy, cx, cy + h - bh, fill='#f9a825', width=2, dash=(2, 1) if flip else (1, 2))
        # verre
        self.create_polygon(cx - w, cy - h, cx + w, cy - h, cx, cy, cx + w, cy + h, cx - w, cy + h, cx, cy,
                            outline=c, fill='', width=2)
        self.create_rectangle(cx - w - 3, cy - h - 4, cx + w + 3, cy - h, fill=c, outline=c)
        self.create_rectangle(cx - w - 3, cy + h, cx + w + 3, cy + h + 4, fill=c, outline=c)

    def set(self, pct):
        self.pct = max(0.0, min(100.0, pct))
        self.step += 1
        self.done = False
        self.redraw()

    def finish(self):
        self.pct, self.done = 100.0, True
        self.redraw()

    def reset(self):
        self.pct, self.step, self.done = 0.0, 0, False
        self.redraw()

    def redraw(self):
        self.delete('all')
        W = self.winfo_width() or 700
        x0, x1 = 30, W - 30
        self.create_rectangle(x0, 44, x1, 54, fill='#dddddd', outline='#999999')
        xe = x0 + (x1 - x0) * self.pct / 100.0
        self.create_rectangle(x0, 44, xe, 54, fill='#2e9e3e', outline='')
        self.create_text(W - 4, 8, text="%d %%" % int(self.pct), anchor='ne',
                         font=('Segoe UI', 11, 'bold'), fill='#1b5e20')
        if self.wait:
            label, t0, mx = self.wait
            el = max(0.0, time.time() - t0)
            fr = min(1.0, el / mx) if mx else 0.0
            sx = W - 110
            self.draw_hourglass(sx, 22, fr, int(el * 3) % 2)
            self.create_text(sx - 22, 6, anchor='ne', fill='#4e342e', font=('Segoe UI', 10, 'bold'),
                             text="%s · %d:%02d écoulées (max %d min)" % (label, el // 60, el % 60, mx // 60))
            self.create_rectangle(x0, 36, x1, 41, fill='#ffe0b2', outline='')
            self.create_rectangle(x0, 36, x0 + (x1 - x0) * fr, 41, fill='#fb8c00', outline='')
        x, y = xe, 42
        c = '#222222'
        self.create_oval(x - 5, y - 38, x + 5, y - 28, outline=c, width=2, fill='#ffe0b2')
        self.create_line(x, y - 28, x, y - 14, width=3, fill=c)
        if self.done:
            self.create_line(x, y - 14, x - 5, y, width=3, fill=c)
            self.create_line(x, y - 14, x + 5, y, width=3, fill=c)
            self.create_line(x, y - 26, x - 10, y - 40, width=3, fill=c)
            self.create_line(x, y - 26, x + 10, y - 40, width=3, fill=c)
            self.create_rectangle(x + 6, y - 50, x + 16, y - 43, fill='black', outline='black')
            self.create_oval(x + 9, y - 49, x + 13, y - 45, fill='#90caf9', outline='')
        else:
            ph = self.step % 2
            a, b = (8, -8) if ph else (-8, 8)
            self.create_line(x, y - 14, x + a, y, width=3, fill=c)
            self.create_line(x, y - 14, x + b, y, width=3, fill=c)
            self.create_line(x, y - 26, x + 9, y - 20, width=3, fill=c)
            self.create_line(x, y - 26, x - 7, y - 19, width=3, fill=c)
            self.create_rectangle(x + 8, y - 26, x + 18, y - 19, fill='black', outline='black')
            self.create_oval(x + 11, y - 25, x + 15, y - 21, fill='#90caf9', outline='')


# ======================================================================================
#  APPLICATION
# ======================================================================================
OV_PORT, OV_LAND, OV_BW = '#1e88e5', '#fb8c00', '#546e7a'
TAB_COLORS = ['#1e88e5', '#fb8c00', '#8e24aa', '#00897b', '#2e7d32']
TAB_NAMES = ['1  ANALYSE', '2  PÉRIODES', '3  CHOIX DES PHOTOS', "4  VUE D'ENSEMBLE", '5  EXPORT + PDF']
HINT = "Clic/Espace = choisir · 1 2 3 = étoiles d'importance (0 = retirer) · K photo clé · E expo · I Insta · V vente · flèches · Entrée = grand · PgUp/PgDn"
GUIDE = ["ÉTAPE 1/5 — Choisis le dossier de l'année, règle si besoin, clique SCANNER et lis le rapport.",
         "ÉTAPE 2/5 — Fixe la taille du livre, donne à chaque période son importance, son titre, son sous-titre ; note les dates qui comptent.",
         "ÉTAPE 3/5 — Période par période : étoiles 1·2·3 sur les photos importantes, K = photo clé, espace = garder/écarter, N = valider et période suivante, P = précédente.",
         "ÉTAPE 4/5 — Relis le livre d'un coup d'œil : alertes, ordre des photos, ruban de l'année. Coche « relu » quand c'est bon.",
         "ÉTAPE 5/5 — Vérifie la liste de contrôle, règle les options et EXPORTE."]
IMP_LABELS = ['1 – quotidien', '2 – normal', '3 – temps fort']
CFG_VARS = ['v_root', 'v_year', 'v_titleyear', 'v_gap', 'v_usegps', 'v_gpskm', 'v_shoot', 'v_thr', 'v_camonly', 'v_exphone',
            'v_skipdir', 'v_skipwords', 'v_total', 'v_kmin', 'v_kmax', 'v_mode', 'v_pages', 'v_ration', 'v_sharp',
            'v_cand', 'v_out', 'v_copy', 'v_uniform', 'v_ratio', 'v_long', 'v_pdf', 'v_chap', 'v_legend',
            'v_dates', 'v_open', 'v_keychap', 'v_json', 'v_expo', 'v_insta', 'v_vente', 'v_film', 'v_filmsec',
            'v_music', 'v_mdef', 'v_cover', 'v_booktitle', 'v_junk', 'v_autosave', 'v_autoresume', 'v_flagrot', 'v_prev', 'v_guided', 'v_hints', 'v_starfull', 'v_dup', 'v_best', 'v_bestn', 'v_fixdpi', 'v_dpi', 'v_autoplace', 'v_resto', 'v_resto_ia', 'v_pct_on', 'v_pct', 'v_ia_min', 'v_archive', 'v_autodedup']


class AppExpert(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title("LIVRE DE L'ANNÉE PRO  —  JM.DARGERE")
        sw, sh = self.winfo_screenwidth(), self.winfo_screenheight()      # petit écran / zoom 150 % : la fenêtre s'adapte
        self.geometry("%dx%d+0+0" % (min(1150, sw - 10), min(650, sh - 70)))
        self.minsize(min(920, sw - 10), min(520, sh - 70))
        self.records, self.periods, self.shoots, self.shoot_photos = [], [], {}, 0
        self.selections, self.scores, self.thumbs = {}, {}, {}
        self.cur = None
        self.token = 0
        self.q3 = queue.Queue()
        self.jobq = queue.Queue()
        self.job = None
        self.on_done = None
        self.stop_evt = threading.Event()
        self.t3_widgets = {}
        self.flags, self.keys, self.focus, self.cand_order, self.rec_by_path = {}, {}, None, [], {}
        self.stars, self.stars_ver, self.visited, self.step_ok = {}, 0, set(), [False] * 5
        self.hint_cache, self.tl_lbl, self.home = {}, {}, None
        self.poet_i = 0
        self.dh = {}
        self.cur_tab = 0
        self.ov_pil, self.ov_img, self.ov_lbl, self.ov_owner = {}, {}, {}, {}
        self.q4 = queue.Queue()
        self.tok4 = 0
        self.auto_cache = {}
        self.prev_stats = None
        self.make_vars()
        self.load_config()
        self.build_ui()
        self.show_tab(0)
        self.load_prev_quiet()
        self.update_counter()
        self.protocol('WM_DELETE_WINDOW', self.on_close)
        self.bind('<Key>', self.on_key)
        self.bind('<Control-z>', lambda e: self.undo_last() if self.cur_tab == 2 else None)
        self.after(80, self.poll_job)
        self.after(60, self.poll3)
        self.after(80, self.poll4)

    # ---------------------------------------------------------------- réglages mémorisés
    def load_config(self):
        cfg = load_json(CFG_PATH, {})
        for name in CFG_VARS:
            if name in cfg:
                try:
                    getattr(self, name).set(cfg[name])
                except Exception:
                    pass

    def on_close(self):
        cfg = {}
        for name in CFG_VARS:
            try:
                cfg[name] = getattr(self, name).get()
            except Exception:
                pass
        save_json(CFG_PATH, cfg)
        self.destroy()

    # ---------------------------------------------------------------- variables
    def make_vars(self):
        self.v_root = tk.StringVar()
        self.v_year = tk.StringVar()
        self.v_titleyear = tk.StringVar()      # année AFFICHÉE dans les titres (couverture, film, chiffres) si elle diffère des dates des photos
        self.v_gap = tk.IntVar(value=3)
        self.v_usegps = tk.BooleanVar(value=True)
        self.v_gpskm = tk.IntVar(value=100)
        self.v_shoot = tk.BooleanVar(value=True)
        self.v_thr = tk.IntVar(value=60)
        self.v_camonly = tk.BooleanVar(value=True)
        self.v_exphone = tk.BooleanVar(value=False)
        self.v_skipdir = tk.BooleanVar(value=True)
        self.v_skipwords = tk.StringVar(value="shooting")
        self.v_total = tk.IntVar(value=120)
        self.v_kmin = tk.IntVar(value=1)
        self.v_kmax = tk.IntVar(value=20)
        self.v_mode = tk.StringVar(value='photos')      # photos / pages / auto
        self.v_pages = tk.IntVar(value=80)
        self.v_ration = tk.IntVar(value=25)
        self.v_sharp = tk.BooleanVar(value=False)
        self.v_cand = tk.StringVar(value="Proposées ×4")
        self.v_out = tk.StringVar()
        self.v_copy = tk.BooleanVar(value=True)
        self.v_archive = tk.BooleanVar(value=True)
        self.v_uniform = tk.BooleanVar(value=True)
        self.v_ratio = tk.StringVar(value='3:2 (appareil photo)')
        self.v_long = tk.IntVar(value=4200)
        self.v_pdf = tk.BooleanVar(value=True)
        self.v_chap = tk.BooleanVar(value=True)
        self.v_legend = tk.BooleanVar(value=True)
        self.v_dates = tk.StringVar(value="")
        self.v_open = tk.BooleanVar(value=True)
        self.v_keychap = tk.BooleanVar(value=True)
        self.v_json = tk.BooleanVar(value=True)
        self.v_expo = tk.BooleanVar(value=True)
        self.v_insta = tk.BooleanVar(value=True)
        self.v_vente = tk.BooleanVar(value=True)
        self.v_film = tk.BooleanVar(value=False)
        self.v_filmsec = tk.DoubleVar(value=3.0)
        self.v_music = tk.StringVar(value="")
        self.v_mdef = tk.BooleanVar(value=True)
        self.v_cover = tk.BooleanVar(value=True)         # couverture + dos dans le PDF
        self.v_booktitle = tk.StringVar(value="L'année")
        self.v_junk = tk.BooleanVar(value=True)          # ne pas proposer captures d'écran / documents
        self.v_search = tk.StringVar(value="")
        self.journal = []
        self.v_autosave = tk.BooleanVar(value=True)      # sauvegarde automatique du projet
        self.v_autoresume = tk.BooleanVar(value=True)    # reprise automatique après le scan
        self.v_flagrot = tk.BooleanVar(value=True)       # repère « ↻? » sur les photos qui semblent couchées
        self.v_filter = tk.StringVar(value="Toutes les photos")
        self.sidew = {}
        self.sidew_cache = {}
        self._last_autosave = 0.0
        self.v_prev = tk.StringVar(value="")
        self.v_title = tk.StringVar(value="")
        self.v_sub = tk.StringVar(value="")
        self.v_txt = tk.StringVar(value="")
        self.v_imp = tk.StringVar(value=IMP_LABELS[1])
        self.v_guided = tk.BooleanVar(value=True)
        self.v_hints = tk.BooleanVar(value=True)
        self.v_starfull = tk.BooleanVar(value=True)
        self.v_reviewed = tk.BooleanVar(value=False)
        self.v_dup = tk.BooleanVar(value=True)
        self.v_best = tk.BooleanVar(value=True)
        self.v_fixdpi = tk.BooleanVar(value=True)
        self.v_autorot = tk.BooleanVar(value=False)
        self.v_autodedup = tk.BooleanVar(value=False)
        self.v_autorot.trace_add('write', lambda *a: AUTOROT.__setitem__(0, bool(self.v_autorot.get())))
        self.v_autoplace = tk.BooleanVar(value=True)
        self.v_resto = tk.BooleanVar(value=False)
        self.v_pct_on = tk.BooleanVar(value=False)
        self.v_ia_min = tk.StringVar(value='4')
        self.v_pct = tk.StringVar(value='10')
        self.v_resto_ia = tk.BooleanVar(value=True)
        self.v_autopoet = tk.BooleanVar(value=False)
        self.v_dpi = tk.IntVar(value=300)
        self.v_bestn = tk.IntVar(value=10)

    def settings(self):
        def gi(v, d):
            try:
                return int(v.get())
            except Exception:
                return d
        y = self.v_year.get().strip()
        return {'gap_days': gi(self.v_gap, 3), 'use_gps': self.v_usegps.get(), 'gps_km': gi(self.v_gpskm, 100),
                'excl_shoot': self.v_shoot.get(), 'shoot_thr': gi(self.v_thr, 60),
                'cam_only': self.v_camonly.get(), 'excl_phone': self.v_exphone.get(),
                'total': gi(self.v_total, 120), 'kmin': max(0, gi(self.v_kmin, 1)), 'kmax': max(0, gi(self.v_kmax, 20)),
                'year': int(y) if y.isdigit() else 0,
                'skip': [w.strip().lower() for w in self.v_skipwords.get().split(',')
                         if w.strip()] if self.v_skipdir.get() else []}

    def pct_value(self):
        """Pourcentage fixe par période si la case est cochée, sinon None."""
        if not self.v_pct_on.get():
            return None
        try:
            return max(0.5, min(100.0, float(str(self.v_pct.get()).replace(',', '.'))))
        except Exception:
            return None

    def compute_total(self):
        """Taille du livre voulue (en photos), selon le mode choisi : photos / pages / automatique."""
        def gi(v, d):
            try:
                return int(v.get())
            except Exception:
                return d
        pers = [p for p in self.periods if not p['excluded']]
        allp = [r for p in pers for r in p['photos']]
        n = len(allp)
        if not n:
            return 0
        mode = self.v_mode.get()
        if mode == 'pages':
            f = sum(1 for r in allp if is_port(r)) / float(n)
            chap = len(pers) if self.v_chap.get() else 0
            tot = int(round(max(0, gi(self.v_pages, 80) - chap) / max(0.3, 1 - f / 2.0)))
        elif mode == 'auto':
            tot = int(round(n / float(max(1, gi(self.v_ration, 25)))))
        else:
            tot = gi(self.v_total, 120)
        return max(1, min(tot, n))

    # ---------------------------------------------------------------- interface
    def build_ui(self):
        topbar = tk.Frame(self, bg='#263238')
        topbar.pack(fill='x')
        self.btn_next = tk.Button(topbar, text="ÉTAPE SUIVANTE ▶", bg='#2e7d32', fg='white', activebackground='#1b5e20',
                                  activeforeground='white', font=('Segoe UI', 12, 'bold'), padx=14, bd=3,
                                  command=self.validate_step)
        self.btn_next.pack(side='right', padx=6, pady=3)
        self.lbl_counter = tk.Label(topbar, text="", bg='#263238', fg='#ffe082', font=('Segoe UI', 11, 'bold'),
                                    anchor='w', padx=10, pady=3)
        self.lbl_counter.pack(side='left', fill='x', expand=True)
        bar = tk.Frame(self)
        bar.pack(fill='x')
        self.tab_btns = []
        for i, (n, col) in enumerate(zip(TAB_NAMES, TAB_COLORS)):
            b = tk.Button(bar, text=n, bg=col, fg='white', activebackground=col, activeforeground='white',
                          font=('Segoe UI', 12, 'bold'), bd=3, relief='raised', pady=5,
                          command=lambda k=i: self.show_tab(k))
            b.pack(side='left', fill='x', expand=True)
            self.tab_btns.append(b)
        self.lbl_guide = tk.Label(self, text="", bg='#fff8e1', fg='#4e342e', font=('Segoe UI', 10, 'bold'),
                                  anchor='w', padx=10, pady=2, wraplength=1000, justify='left')
        self.lbl_guide.pack(fill='x')
        bot = tk.Frame(self, bd=2, relief='groove', padx=6, pady=2)
        bot.pack(fill='x', side='bottom')               # emballé d'abord : le coureur et la barre restent toujours visibles
        self.body = tk.Frame(self)
        self.body.pack(fill='both', expand=True)
        self.frames = []
        for i in range(5):
            f = tk.Frame(self.body, padx=8, pady=4)
            f.grid(row=0, column=0, sticky='nsew')
            self.frames.append(f)
        self.body.rowconfigure(0, weight=1)
        self.body.columnconfigure(0, weight=1)
        self.build_tab1(self.frames[0])
        self.build_tab2(self.frames[1])
        self.build_tab3(self.frames[2])
        self.build_tab4(self.frames[3])
        # onglet 5 : très rempli -> défilement vertical si l'écran est petit (13 pouces, zoom 150 %)
        c5 = tk.Canvas(self.frames[4], highlightthickness=0)
        v5 = tk.Scrollbar(self.frames[4], command=c5.yview)
        c5.config(yscrollcommand=v5.set)
        v5.pack(side='right', fill='y')
        c5.pack(side='left', fill='both', expand=True)
        inner5 = tk.Frame(c5)
        win5 = c5.create_window((0, 0), window=inner5, anchor='nw')
        inner5.bind('<Configure>', lambda e: c5.config(scrollregion=c5.bbox('all')))
        c5.bind('<Configure>', lambda e: c5.itemconfigure(win5, width=e.width))
        c5.bind_all('<MouseWheel>', lambda e: c5.yview_scroll(int(-e.delta / 120) * 2, 'units') if self.cur_tab == 4 and not isinstance(e.widget, (tk.Listbox, ttk.Treeview)) else None, add='+')
        self.build_tab5(inner5)
        # bandeau bas (créé plus haut)
        top = tk.Frame(bot)
        top.pack(fill='x')
        self.banner = tk.Label(top, text="PRÊT", bg='#cfd8dc', fg='#37474f', font=('Segoe UI', 15, 'bold'), pady=1)
        self.banner.pack(side='left', fill='x', expand=True)
        self.btn_stop = tk.Button(top, text="■  STOP", bg='#c62828', fg='white', activebackground='#b71c1c',
                                  activeforeground='white', font=('Segoe UI', 12, 'bold'), padx=14,
                                  command=self.stop_job)
        self.btn_stop.pack(side='right', padx=(8, 0))
        self.runner = Runner(bot)
        self.runner.pack(fill='x', pady=(4, 2))
        self.msg = tk.Label(bot, text="", anchor='w', font=('Segoe UI', 10))
        self.msg.pack(fill='x')

    def allowed(self, i):
        return (not self.v_guided.get()) or all(self.step_ok[:i])

    def refresh_tabs(self):
        for k, b in enumerate(self.tab_btns):
            locked = not self.allowed(k)
            done = self.v_guided.get() and self.step_ok[k]
            col = '#9e9e9e' if locked else TAB_COLORS[k]
            b.config(text=('🔒 ' if locked else ('✔ ' if done else '')) + TAB_NAMES[k], bg=col, activebackground=col)
        i = getattr(self, 'cur_tab', 0)
        if hasattr(self, 'btn_next'):
            if i >= 4:
                self.btn_next.config(text="▶  EXPORTER", bg='#1b5e20')
            else:
                self.btn_next.config(text="VALIDER · ÉTAPE %d ▶" % (i + 2), bg='#2e7d32')
            self.lbl_guide.config(text=GUIDE[i] if self.v_guided.get() else "Mode libre : tu peux aller d'un onglet à l'autre.",
                                  bg='#fff8e1')

    def step_check(self, i):
        act = [p for p in self.periods if not p['excluded']]
        if i == 0 and not self.periods:
            return False, "Scanne d'abord le dossier de l'année (bouton ▶ 1. SCANNER)."
        if i == 1:
            if not act:
                return False, "Garde au moins une période (aucune n'est active)."
        if i == 2:
            todo = [p for p in act if p['uid'] not in self.visited]
            if todo:
                return False, "Il reste %d période(s) à parcourir : utilise « Période suivante ▶ » dans l'onglet 3." % len(todo)
            # une période sans aucune photo est permise : tu n'es jamais obligé d'en mettre une
        if i == 3 and not self.v_reviewed.get():
            return False, "Coche « J'ai relu la vue d'ensemble » pour continuer."
        return True, ""

    def validate_step(self):
        i = self.cur_tab
        if i >= 4:
            self.do_export()
            return
        if self.v_guided.get():
            ok, msg = self.step_check(i)
            if not ok:
                self.lbl_guide.config(text="⛔ " + msg, bg='#ffcdd2')
                self.msg.config(text=msg)
                self.bell()
                return
        if i == 1 and self.v_autopoet.get() and self.fill_poetic():
            self.msg.config(text="Titres poétiques proposés aux chapitres sans titre : tu peux les changer dans l'onglet 2.")
        self.step_ok[i] = True
        self.refresh_tabs()
        self.show_tab(i + 1)

    def show_tab(self, i):
        if not self.allowed(i):
            first = next((k for k in range(5) if not self.step_ok[k]), 0)
            self.lbl_guide.config(text="🔒 Termine d'abord l'étape %d (« %s ») puis clique « VALIDER »." % (first + 1, TAB_NAMES[first][3:]),
                                  bg='#ffcdd2')
            self.bell()
            return
        for k, b in enumerate(self.tab_btns):
            b.config(relief='sunken' if k == i else 'raised', bd=5 if k == i else 3)
        self.frames[i].tkraise()
        self.cur_tab = i
        if i == 1:
            self.refresh_tree()
        if i == 2:
            self.refresh_plist()
            if self.cur is None and getattr(self, 'plist_map', None):
                first = next((n for n, pi in enumerate(self.plist_map)
                              if self.periods[pi]['uid'] not in self.visited), 0)
                self.plist.selection_set(first)
                self.on_plist_sel()
        if i == 3:
            self.refresh_overview()
        if i == 4:
            self.refresh_checklist()
        self.refresh_tabs()
        self.update_counter()

    # ---------------- onglet 1
    def build_tab1(self, f):
        r = tk.Frame(f)
        r.pack(fill='x')
        tk.Label(r, text="Dossier de l'année :", font=('Segoe UI', 10, 'bold')).pack(side='left')
        tk.Entry(r, textvariable=self.v_root, width=62).pack(side='left', padx=6)
        tk.Button(r, text="Parcourir…", command=self.pick_root).pack(side='left')
        tk.Label(r, text="  Année (vide = toutes) :").pack(side='left')
        tk.Entry(r, textvariable=self.v_year, width=6).pack(side='left')
        tk.Label(r, text="  Année à AFFICHER dans les titres :", font=('Segoe UI', 9, 'bold')).pack(side='left')
        tk.Entry(r, textvariable=self.v_titleyear, width=6).pack(side='left')

        lf = tk.LabelFrame(f, text=" Périodes d'activité ", padx=6, pady=3)
        lf.pack(fill='x', pady=3)
        tk.Label(lf, text="Nouvelle période après").pack(side='left')
        tk.Spinbox(lf, from_=1, to=30, width=4, textvariable=self.v_gap).pack(side='left', padx=3)
        tk.Label(lf, text="jours sans photo").pack(side='left')
        tk.Checkbutton(lf, text="   et si le lieu (GPS) change de plus de", variable=self.v_usegps).pack(side='left')
        tk.Spinbox(lf, from_=10, to=2000, increment=10, width=5, textvariable=self.v_gpskm).pack(side='left', padx=3)
        tk.Label(lf, text="km").pack(side='left')

        lf2 = tk.LabelFrame(f, text=" Shootings portrait (écartés du livre) ", padx=6, pady=3)
        lf2.pack(fill='x', pady=3)
        a = tk.Frame(lf2)
        a.pack(fill='x')
        tk.Checkbutton(a, text="Écarter les journées de shooting à partir de", variable=self.v_shoot).pack(side='left')
        tk.Spinbox(a, from_=10, to=1000, increment=10, width=5, textvariable=self.v_thr).pack(side='left', padx=3)
        tk.Label(a, text="photos dans la journée").pack(side='left')
        b = tk.Frame(lf2)
        b.pack(fill='x')
        tk.Checkbutton(b, text="Compter seulement les photos d'appareil photo (pas le téléphone)",
                       variable=self.v_camonly).pack(side='left')
        tk.Checkbutton(b, text="Écarter aussi les photos du téléphone ces jours-là",
                       variable=self.v_exphone).pack(side='left', padx=10)
        c = tk.Frame(lf2)
        c.pack(fill='x')
        tk.Checkbutton(c, text="Ignorer les dossiers dont le nom contient (séparés par des virgules) :",
                       variable=self.v_skipdir).pack(side='left')
        tk.Entry(c, textvariable=self.v_skipwords, width=26).pack(side='left', padx=4)

        gf = tk.Frame(f)
        gf.pack(fill='x')
        tk.Checkbutton(gf, text="Mode guidé : le logiciel impose le déroulé étape par étape (décocher = liberté totale)",
                       variable=self.v_guided, command=self.refresh_tabs, font=('Segoe UI', 10, 'bold')).pack(side='left')
        gf2 = tk.Frame(f)
        gf2.pack(fill='x')
        tk.Checkbutton(gf2, text="📍 Chercher les noms de lieux (GPS + Internet) après l'analyse", variable=self.v_autoplace).pack(side='left')
        tk.Checkbutton(gf2, text="✨ Titres poétiques automatiques (désactivé par défaut : sinon le titre = le lieu, avec les dates)", variable=self.v_autopoet).pack(side='left', padx=10)
        tk.Button(gf2, text="Effacer les titres poétiques", command=lambda: self.clear_poetic(True)).pack(side='left', padx=6)
        btns = tk.Frame(f)
        btns.pack(fill='x', pady=4)
        tk.Button(btns, text="▶  1. SCANNER LE DOSSIER", bg='#1e88e5', fg='white', activebackground='#1565c0',
                  activeforeground='white', font=('Segoe UI', 12, 'bold'), padx=14, pady=3,
                  command=self.do_scan).pack(side='left')
        tk.Button(btns, text="↻  Ré-analyser avec ces réglages (sans rescanner)", font=('Segoe UI', 10, 'bold'),
                  padx=8, pady=3, command=self.do_reanalyse).pack(side='left', padx=10)
        tk.Button(btns, text="📂  Reprendre un projet enregistré", bg='#fb8c00', fg='white', activebackground='#ef6c00',
                  activeforeground='white', font=('Segoe UI', 11, 'bold'), padx=10, pady=3,
                  command=self.resume_project).pack(side='left')
        tk.Button(btns, text="📄  Reconstruire depuis un PDF", bg='#6d4c41', fg='white', activebackground='#4e342e',
                  activeforeground='white', font=('Segoe UI', 11, 'bold'), padx=10, pady=3,
                  command=self.rebuild_pdf_project).pack(side='left', padx=10)
        tx = tk.Frame(f)
        tx.pack(fill='both', expand=True)
        self.report = tk.Text(tx, font=('Consolas', 10), wrap='none', height=8)
        sb = tk.Scrollbar(tx, command=self.report.yview)
        self.report.config(yscrollcommand=sb.set)
        sb.pack(side='right', fill='y')
        self.report.pack(side='left', fill='both', expand=True)
        self.report.insert('end', "Choisis le dossier de l'année puis clique sur « SCANNER ».\n"
                                  "Le scan ne modifie, ne déplace et ne supprime aucune photo.")

    def pick_root(self):
        d = filedialog.askdirectory(title="Dossier de l'année")
        if d:
            self.v_root.set(d)
            if not self.v_out.get():
                self.v_out.set(os.path.join(d, "LIVRE_ANNEE"))

    # ---------------- onglet 2
    def build_tab2(self, f):
        lf = tk.LabelFrame(f, text=" TAILLE DU LIVRE : c'est toi qui décides ", padx=6, pady=2,
                           font=('Segoe UI', 10, 'bold'))
        lf.pack(fill='x')
        r1 = tk.Frame(lf)
        r1.pack(fill='x')
        tk.Radiobutton(r1, text="Nombre de photos :", variable=self.v_mode, value='photos',
                       command=self.do_allocate).pack(side='left')
        tk.Spinbox(r1, from_=10, to=3000, increment=10, width=6, textvariable=self.v_total,
                   command=self.do_allocate).pack(side='left', padx=3)
        tk.Radiobutton(r1, text="    Nombre de pages :", variable=self.v_mode, value='pages',
                       command=self.do_allocate).pack(side='left')
        tk.Spinbox(r1, from_=8, to=600, increment=8, width=5, textvariable=self.v_pages,
                   command=self.do_allocate).pack(side='left', padx=3)
        tk.Radiobutton(r1, text="    Automatique : 1 photo gardée sur", variable=self.v_mode, value='auto',
                       command=self.do_allocate).pack(side='left')
        tk.Spinbox(r1, from_=2, to=500, width=4, textvariable=self.v_ration,
                   command=self.do_allocate).pack(side='left', padx=3)
        tk.Label(r1, text="(année chargée = livre plus gros)", fg='#666666').pack(side='left')
        rp = tk.Frame(lf)
        rp.pack(fill='x')
        tk.Checkbutton(rp, text="Pourcentage fixe : garder", variable=self.v_pct_on, command=self.do_allocate,
                       font=('Segoe UI', 10, 'bold')).pack(side='left')
        tk.Spinbox(rp, from_=1, to=100, increment=1, width=4, textvariable=self.v_pct,
                   command=self.do_allocate).pack(side='left', padx=3)
        tk.Label(rp, text="% des photos de CHAQUE période (remplace le nombre ci-dessus ; min / max ci-dessous respectés)",
                 fg='#666666').pack(side='left')
        r2 = tk.Frame(lf)
        r2.pack(fill='x')
        tk.Label(r2, text="Par période : min (0 = une période peut n'avoir aucune photo)").pack(side='left')
        tk.Spinbox(r2, from_=0, to=10, width=3, textvariable=self.v_kmin).pack(side='left', padx=2)
        tk.Label(r2, text="max (0 = illimité)").pack(side='left')
        tk.Spinbox(r2, from_=0, to=200, width=4, textvariable=self.v_kmax).pack(side='left', padx=2)
        tk.Button(r2, text="⚖  Répartir (les périodes 🔒 ne bougent pas)", bg='#fb8c00', fg='white',
                  font=('Segoe UI', 10, 'bold'), command=self.do_allocate).pack(side='left', padx=10)
        r3 = tk.Frame(lf)
        r3.pack(fill='x')
        tk.Label(r3, text="📅 Dates qui comptent (jj/mm Nom, séparées par des virgules) :").pack(side='left')
        e = tk.Entry(r3, textvariable=self.v_dates, width=48)
        e.pack(side='left', padx=4)
        e.bind('<FocusOut>', lambda ev: self.update_counter())
        tk.Label(r3, text="ex : 13/04 Songkran, 31/12 Nouvel An", fg='#666666').pack(side='left')
        cols = ('n', 'periode', 'dates', 'jours', 'photos', 'dossier', 'imp', 'keep', 'lock', 'etat')
        heads = ('N°', 'Période', 'Dates', 'Jours', 'Photos', 'Titre (lieu) ou dossier', 'Imp.', 'À garder', '🔒', 'État')
        widths = (34, 140, 100, 42, 50, 210, 46, 58, 28, 140)
        tf = tk.Frame(f)
        tf.pack(fill='both', expand=True, pady=4)
        self.tree = ttk.Treeview(tf, columns=cols, show='headings', selectmode='browse', height=4)
        for c, h, w in zip(cols, heads, widths):
            self.tree.heading(c, text=h)
            self.tree.column(c, width=w, anchor='center' if c != 'dossier' else 'w')
        sb = tk.Scrollbar(tf, command=self.tree.yview)
        self.tree.config(yscrollcommand=sb.set)
        sb.pack(side='right', fill='y')
        self.tree.pack(side='left', fill='both', expand=True)
        self.tree.bind('<<TreeviewSelect>>', self.on_tree_sel)
        row = tk.Frame(f)
        row.pack(fill='x')
        tk.Label(row, text="Période sélectionnée → photos à garder :").pack(side='left')
        self.v_keep = tk.IntVar(value=1)
        tk.Spinbox(row, from_=0, to=200, width=4, textvariable=self.v_keep).pack(side='left', padx=4)
        tk.Button(row, text="Appliquer (verrouille)", command=self.apply_keep).pack(side='left')
        self.v_keep_pct = tk.StringVar(value='10')
        tk.Label(row, text=" ou").pack(side='left')
        tk.Spinbox(row, from_=1, to=100, width=3, textvariable=self.v_keep_pct).pack(side='left', padx=2)
        tk.Button(row, text="% de la période", command=self.apply_keep_pct).pack(side='left')
        tk.Button(row, text="🔒 Verrouiller / déverrouiller", command=self.toggle_lock).pack(side='left', padx=6)
        tk.Button(row, text="Exclure / Inclure la période", command=self.toggle_excl).pack(side='left', padx=2)
        tk.Button(row, text="Fusionner avec la suivante", command=self.merge_next).pack(side='left')
        row2 = tk.Frame(f)
        row2.pack(fill='x', pady=(2, 0))
        tk.Label(row2, text="Titre du chapitre :").pack(side='left')
        tk.Entry(row2, textvariable=self.v_title, width=34).pack(side='left', padx=4)
        tk.Button(row2, text="Appliquer le titre", command=self.apply_title).pack(side='left')
        tk.Button(row2, text="📍 Noms de lieux depuis le GPS (Internet)", bg='#00897b', fg='white',
                  font=('Segoe UI', 10, 'bold'), command=self.do_geocode).pack(side='left', padx=10)
        tk.Label(row2, text="Importance :").pack(side='left', padx=(10, 2))
        ttk.Combobox(row2, textvariable=self.v_imp, values=IMP_LABELS, width=14, state='readonly').pack(side='left')
        row3 = tk.Frame(f)
        row3.pack(fill='x', pady=(2, 0))
        tk.Label(row3, text="Sous-titre :").pack(side='left')
        tk.Entry(row3, textvariable=self.v_sub, width=34).pack(side='left', padx=4)
        tk.Label(row3, text="Petit texte :").pack(side='left')
        tk.Entry(row3, textvariable=self.v_txt, width=40).pack(side='left', padx=4)
        tk.Button(row3, text="✨ Idée poétique", command=self.poetic_idea).pack(side='left', padx=6)
        self.lbl_tot = tk.Label(f, text="", font=('Segoe UI', 11, 'bold'), fg='#bf360c', anchor='w')
        self.lbl_tot.pack(fill='x', pady=(4, 0))

    # ---------------- onglet 3
    def build_tab3(self, f):
        left = tk.Frame(f)
        left.pack(side='left', fill='y')
        tk.Label(left, text="Périodes", font=('Segoe UI', 10, 'bold')).pack(anchor='w')
        lf = tk.Frame(left)
        lf.pack(fill='y', expand=True)
        self.plist = tk.Listbox(lf, width=27, font=('Consolas', 10), exportselection=False, activestyle='none')
        sb = tk.Scrollbar(lf, command=self.plist.yview)
        self.plist.config(yscrollcommand=sb.set)
        sb.pack(side='right', fill='y')
        self.plist.pack(side='left', fill='y', expand=True)
        self.plist.bind('<<ListboxSelect>>', self.on_plist_sel)
        right = tk.Frame(f)
        right.pack(side='left', fill='both', expand=True, padx=(8, 0))
        hl = tk.Frame(right)
        hl.pack(fill='x')
        self.lbl_sel = tk.Label(hl, text="Choisis une période à gauche", font=('Segoe UI', 12, 'bold'), anchor='w', justify='left', wraplength=820)
        self.lbl_sel.pack(side='left', fill='x', expand=True)
        # ligne 1 : les actions principales (toujours visibles, rien n'est poussé hors de l'écran)
        hdr = tk.Frame(right)
        hdr.pack(fill='x', pady=(2, 0))
        tk.Button(hdr, text="Tout désélectionner", bg='#fff3e0', command=self.clear_sel).pack(side='left')
        tk.Button(hdr, text="Choix auto", command=self.auto_this).pack(side='left', padx=6)
        tk.Button(hdr, text="Vider toute l'année", fg='#c62828', command=self.clear_all).pack(side='left')
        tk.Button(hdr, text="✔ Valider · Période suivante ▶ (N)", bg='#8e24aa', fg='white', font=('Segoe UI', 10, 'bold'),
                  command=lambda: self.next_period(1)).pack(side='right', padx=(6, 0))
        tk.Button(hdr, text="◀", command=lambda: self.next_period(-1)).pack(side='right')
        # ligne 2 : affichage
        hdr2 = tk.Frame(right)
        hdr2.pack(fill='x', pady=(2, 0))
        tk.Label(hdr2, text="Afficher :").pack(side='left')
        cb = ttk.Combobox(hdr2, textvariable=self.v_cand, width=14, state='readonly',
                          values=["Proposées ×3", "Proposées ×4", "Proposées ×8", "Toutes"])
        cb.pack(side='left', padx=4)
        cb.bind('<<ComboboxSelected>>', lambda e: (self.reload_period(), self.take_keys()))
        fcb = ttk.Combobox(hdr2, textvariable=self.v_filter, width=16, state='readonly',
                           values=["Toutes les photos", "Non retenues", "Retenues", "Doublons ≈", "Couchées ↻?"])
        fcb.pack(side='left', padx=(0, 6))
        fcb.bind('<<ComboboxSelected>>', lambda e: (self.regrid(), self.take_keys()))
        tk.Button(hdr2, text="↔ Fusionner avec la précédente", command=self.merge_prev).pack(side='left', padx=6)
        rb = tk.Frame(right)
        rb.pack(fill='x', pady=(2, 0))
        tk.Label(rb, text="Tourner : survole une vignette et tape G / D / X (sans cliquer), ou clic droit, ou Maj+clic puis bouton :", font=('Segoe UI', 9, 'bold')).pack(side='left')
        for txt, d_ in (("⟲ Gauche (G)", -90), ("Droite ⟳ (D)", 90), ("180° (X)", 180)):
            tk.Button(rb, text=txt, bg='#34495e', fg='white', font=('Segoe UI', 9, 'bold'),
                      command=lambda d=d_: self.rotate_photo(None, d)).pack(side='left', padx=3)
        tb = tk.Frame(right)
        tb.pack(fill='x', pady=(2, 0))
        tk.Label(tb, text="🔎 Aller à :", font=('Segoe UI', 9, 'bold')).pack(side='left')
        se = tk.Entry(tb, textvariable=self.v_search, width=16)
        se.pack(side='left', padx=3)
        se.bind('<Return>', lambda e: (self.goto_search(), self.take_keys()))
        tk.Button(tb, text="OK", command=self.goto_search).pack(side='left')
        tk.Label(tb, text="(25/07, « 25 juillet », un lieu, un mois, un n°)", fg='#777777', font=('Segoe UI', 8)).pack(side='left', padx=4)
        tk.Button(tb, text="↶ Annuler (Ctrl+Z)", command=self.undo_last).pack(side='left', padx=(10, 3))
        tk.Button(tb, text="📜 Journal", command=self.show_journal).pack(side='left')
        tk.Button(tb, text="🔍 Photos couchées (tout le livre)", bg='#e65100', fg='white', command=self.scan_sideways_all).pack(side='left', padx=(10, 0))
        tk.Checkbutton(tb, text="masquer captures/documents", variable=self.v_junk, command=self.reload_period).pack(side='left', padx=(10, 0))
        tk.Checkbutton(tb, text="repère ↻?", variable=self.v_flagrot).pack(side='left')
        tk.Button(rb, text="Annuler la rotation", command=lambda: self.rotate_photo(None, 0)).pack(side='left', padx=8)
        tk.Checkbutton(hdr, text="Aide netteté", variable=self.v_sharp,
                       command=self.reload_period).pack(side='right', padx=6)
        tk.Checkbutton(hdr, text="Moments forts 🔥⏱📍", variable=self.v_hints,
                       command=self.reload_period).pack(side='right', padx=6)
        self.lbl_load = tk.Label(right, text=HINT, anchor='w', fg='#555555')
        self.lbl_load.pack(fill='x')
        cf = tk.Frame(right)
        cf.pack(fill='both', expand=True)
        self.cv = tk.Canvas(cf, bg='#2b2b2b', highlightthickness=0)
        vs = tk.Scrollbar(cf, command=self.cv.yview)
        self.cv.config(yscrollcommand=vs.set)
        vs.pack(side='right', fill='y')
        self.cv.pack(side='left', fill='both', expand=True)
        self.grid_fr = tk.Frame(self.cv, bg='#2b2b2b')
        self.cv.create_window((0, 0), window=self.grid_fr, anchor='nw')
        self.grid_fr.bind('<Configure>', lambda e: self.cv.config(scrollregion=self.cv.bbox('all')))
        self._regrid_job = None
        self.cv.bind('<Configure>', self.on_cv_resize)
        self.cv.bind('<MouseWheel>', lambda e: self.cv.yview_scroll(int(-e.delta / 120) * 2, 'units'))
        self.grid_fr.bind('<MouseWheel>', lambda e: self.cv.yview_scroll(int(-e.delta / 120) * 2, 'units'))

    # ---------------- onglet 4 : vue d'ensemble
    def build_tab4(self, f):
        top = tk.Frame(f)
        top.pack(fill='x')
        tk.Button(top, text="↻ Actualiser", command=self.refresh_overview).pack(side='left')
        tk.Checkbutton(top, text="≈ Alerte photos semblables", variable=self.v_dup, command=self.refresh_overview).pack(side='left', padx=4)
        tk.Button(top, text="≈ Retirer les doublons (garde la plus nette)", bg='#c62828', fg='white',
                  font=('Segoe UI', 9, 'bold'), command=self.dedup_click).pack(side='left', padx=4)
        tk.Button(top, text="↶ Annuler", command=self.dedup_undo).pack(side='left')
        tk.Checkbutton(top, text="✔ J'ai relu la vue d'ensemble", variable=self.v_reviewed, font=('Segoe UI', 10, 'bold'),
                       fg='#00695c').pack(side='left', padx=8)
        for txt, col in (("Portrait", OV_PORT), ("Paysage", OV_LAND), ("Noir & blanc", OV_BW)):
            tk.Label(top, text="  " + txt + "  ", bg=col, fg='white', font=('Segoe UI', 9, 'bold')).pack(side='left', padx=4)
        tk.Label(top, text="Glisse une photo sur une autre (même chapitre) pour changer l'ordre · clic droit = photo clé / expo / Instagram / vente · "
                           "⚠ = résolution trop faible pour la page", fg='#555555').pack(side='left', padx=8)
        self.lbl_alert = tk.Label(f, text="", anchor='w', justify='left', fg='#bf360c', font=('Segoe UI', 9, 'bold'),
                                  wraplength=1100)
        self.lbl_alert.pack(fill='x')
        cf = tk.Frame(f)
        cf.pack(fill='both', expand=True)
        self.ov_cv = tk.Canvas(cf, bg='#eceff1', highlightthickness=0)
        vs = tk.Scrollbar(cf, command=self.ov_cv.yview)
        self.ov_cv.config(yscrollcommand=vs.set)
        vs.pack(side='right', fill='y')
        self.ov_cv.pack(side='left', fill='both', expand=True)
        self.ov_fr = tk.Frame(self.ov_cv, bg='#eceff1')
        self.ov_cv.create_window((0, 0), window=self.ov_fr, anchor='nw')
        self.ov_fr.bind('<Configure>', lambda e: self.ov_cv.config(scrollregion=self.ov_cv.bbox('all')))
        self.ov_cv.bind('<MouseWheel>', lambda e: self.ov_cv.yview_scroll(int(-e.delta / 120) * 2, 'units'))

    # ---------------- onglet 5 : export
    def build_tab5(self, f):
        W1 = 560          # retour à la ligne des textes longs : rien n'est jamais coupé sur un petit écran
        r = tk.Frame(f)
        r.pack(fill='x')
        tk.Label(r, text="Dossier de sortie :", font=('Segoe UI', 10, 'bold')).pack(side='left')
        tk.Entry(r, textvariable=self.v_out).pack(side='left', padx=6, fill='x', expand=True)
        tk.Button(r, text="Parcourir…", command=self.pick_out).pack(side='left')
        # boutons d'action EN HAUT : toujours visibles sans descendre
        b = tk.Frame(f)
        b.pack(fill='x', pady=4)
        tk.Button(b, text="▶  5. EXPORTER", bg='#2e7d32', fg='white', activebackground='#1b5e20', activeforeground='white',
                  font=('Segoe UI', 13, 'bold'), padx=18, pady=3, command=self.do_export).pack(side='left')
        tk.Button(b, text="Sauvegarder le projet", command=self.save_project).pack(side='left', padx=12)
        tk.Button(b, text="Charger un projet", command=self.load_project).pack(side='left')
        tk.Button(b, text="📄 Reconstruire depuis un PDF", bg='#fb8c00', fg='white', command=self.rebuild_pdf_project).pack(side='left', padx=12)
        tk.Button(b, text="↻ Liste de contrôle", command=self.refresh_checklist).pack(side='left', padx=12)
        tk.Button(b, text="🔍 Vérifier avant l'export", bg='#1565c0', fg='white', command=self.check_export).pack(side='left')
        tk.Checkbutton(b, text="sauvegarde auto", variable=self.v_autosave).pack(side='left', padx=(12, 0))
        tk.Checkbutton(b, text="reprise auto", variable=self.v_autoresume).pack(side='left')
        rb = tk.LabelFrame(f, text=" ♻ Refaire le PDF et/ou le film depuis les dossiers (après avoir supprimé des photos dedans) ", padx=6, pady=2)
        rb.pack(fill='x', pady=3)
        self.v_rb_pdf = tk.BooleanVar(value=True)
        self.v_rb_film = tk.BooleanVar(value=True)
        rb1 = tk.Frame(rb)
        rb1.pack(anchor='w')
        tk.Checkbutton(rb1, text="PDF", variable=self.v_rb_pdf).pack(side='left')
        tk.Checkbutton(rb1, text="Film", variable=self.v_rb_film).pack(side='left', padx=8)
        tk.Button(rb1, text="♻  REFAIRE MAINTENANT", bg='#6d4c41', fg='white', activebackground='#4e342e', activeforeground='white',
                  font=('Segoe UI', 11, 'bold'), padx=10, command=self.do_rebuild).pack(side='left', padx=8)
        tk.Label(rb, text="Supprime à la main les photos que tu ne veux plus dans les dossiers 01_…, 02_… du dossier de sortie, puis clique. "
                          "L'ordre, les titres et la photo clé sont repris ; les options (légende, pages d'ouverture, s/photo, musique) sont celles ci-dessous.",
                 fg='#555555', wraplength=1000, justify='left').pack(anchor='w')
        cols = tk.Frame(f)
        cols.pack(fill='x', pady=3)
        cols.columnconfigure(0, weight=1, uniform='c5')
        cols.columnconfigure(1, weight=1, uniform='c5')
        lf = tk.LabelFrame(cols, text=" Livre ", padx=6, pady=2)
        lf.grid(row=0, column=0, sticky='nsew')
        rf = tk.LabelFrame(cols, text=" Extras (cochables) ", padx=6, pady=2)
        rf.grid(row=0, column=1, sticky='nsew', padx=(6, 0))

        def cb(parent, text, var, wrap=W1):
            c = tk.Checkbutton(parent, text=text, variable=var, wraplength=wrap, justify='left', anchor='w')
            c.pack(anchor='w')
            return c
        cb(lf, "Copier les photos choisies dans un dossier par période (originaux jamais touchés)", self.v_copy)
        cb(lf, "    Page de couverture (photo clé, titre, année) et 4e de couverture dans le PDF", self.v_cover)
        _bt = tk.Frame(lf)
        _bt.pack(anchor='w', fill='x')
        tk.Label(_bt, text="        Titre de la couverture :").pack(side='left')
        tk.Entry(_bt, textvariable=self.v_booktitle, width=24).pack(side='left', padx=4)
        cb(lf, "    Réexport propre : l'ancien résultat est mis de côté (dossier _ANCIENNES_VERSIONS, rien n'est supprimé)", self.v_archive)
        u = tk.Frame(lf)
        u.pack(anchor='w')
        tk.Checkbutton(u, text="Même ratio / taille (téléphone inclus) :", variable=self.v_uniform).pack(side='left')
        ttk.Combobox(u, textvariable=self.v_ratio, values=list(RATIOS), width=17, state='readonly').pack(side='left', padx=3)
        u2 = tk.Frame(lf)
        u2.pack(anchor='w', padx=(26, 0))
        tk.Label(u2, text="côté long").pack(side='left')
        tk.Spinbox(u2, from_=1000, to=9000, increment=200, width=5, textvariable=self.v_long).pack(side='left', padx=2)
        tk.Label(u2, text="pixels").pack(side='left')
        fx = tk.Frame(lf)
        fx.pack(anchor='w')
        tk.Checkbutton(fx, text="🔧 Remettre à la bonne résolution les photos trop petites :", variable=self.v_fixdpi).pack(side='left')
        tk.Spinbox(fx, from_=150, to=600, increment=50, width=4, textvariable=self.v_dpi).pack(side='left', padx=3)
        tk.Label(fx, text="dpi").pack(side='left')
        cb(lf, "    ↳ avec RESTAURATION PHOTOS PRO (débruitage + agrandissement)", self.v_resto)
        rx = tk.Frame(lf)
        rx.pack(anchor='w', padx=(26, 0))
        tk.Checkbutton(rx, text="IA si installée", variable=self.v_resto_ia).pack(side='left')
        tk.Label(rx, text="  Temps max IA par photo :").pack(side='left')
        tk.Spinbox(rx, from_=1, to=30, width=3, textvariable=self.v_ia_min).pack(side='left', padx=2)
        tk.Label(rx, text="min").pack(side='left')
        ry = tk.Frame(lf)
        ry.pack(anchor='w', padx=(26, 0))
        tk.Button(ry, text="👁 Aperçu avant / après…", command=self.resto_preview).pack(side='left')
        tk.Button(ry, text="↻ Vérifier", command=self.resto_status).pack(side='left', padx=6)
        tk.Button(ry, text="⬇ Installer le moteur IA", command=self.resto_install).pack(side='left')
        self.lbl_resto = tk.Label(lf, text="", anchor='w', font=('Segoe UI', 9, 'bold'), justify='left', wraplength=W1)
        self.lbl_resto.pack(anchor='w', padx=(26, 0))
        self.after(400, self.resto_status)
        cb(lf, "↻ Redresser automatiquement les photos couchées (EXPÉRIMENTAL : se trompe parfois, sinon tourne à la main dans l'onglet 3)", self.v_autorot)
        cb(lf, "PDF d'aperçu du livre (A4 paysage, 150 dpi)", self.v_pdf)
        cb(lf, "    Page de chapitre (titre = lieu GPS si connu)", self.v_chap)
        cb(lf, "    Photo clé = page de chapitre pleine page", self.v_keychap)
        cb(lf, "    Légende : lieu · date sous chaque photo", self.v_legend)
        cb(lf, "    ✦✦✦ (3 étoiles) = photo seule, pleine page", self.v_starfull)
        cb(lf, "    Pages d'ouverture : calendrier, chiffres, carte des lieux", self.v_open)
        cb(rf, "Structure du livre (JSON) pour LIVRE PHOTO PRO", self.v_json)
        cb(rf, "≈ Retirer automatiquement les doublons avant l'export (garde la plus nette)", self.v_autodedup)
        cb(rf, "Dossier EXPO (photos marquées E)", self.v_expo)
        cb(rf, "Dossier INSTAGRAM (marquées I, 1350 px)", self.v_insta)
        cb(rf, "Dossier A_VENDRE (marquées V, pleine taille)", self.v_vente)
        bf = tk.Frame(rf)
        bf.pack(anchor='w')
        tk.Checkbutton(bf, text="🏆 Best-of de l'année :", variable=self.v_best).pack(side='left')
        tk.Spinbox(bf, from_=3, to=40, width=4, textvariable=self.v_bestn).pack(side='left', padx=3)
        tk.Label(bf, text="photos").pack(side='left')
        tk.Label(rf, text="(dossier + planche + PDF)", fg='#666666').pack(anchor='w', padx=(26, 0))
        fl = tk.Frame(rf)
        fl.pack(anchor='w')
        tk.Checkbutton(fl, text="🎬 Film de l'année (MP4)", variable=self.v_film).pack(side='left')
        tk.Spinbox(fl, from_=1, to=10, increment=0.5, width=4, textvariable=self.v_filmsec).pack(side='left', padx=3)
        tk.Label(fl, text="s / photo").pack(side='left')
        mu = tk.Frame(rf)
        mu.pack(anchor='w', fill='x')
        tk.Label(mu, text="    Musique (option) :").pack(side='left')
        tk.Entry(mu, textvariable=self.v_music, width=16).pack(side='left', padx=3, fill='x', expand=True)
        tk.Button(mu, text="…", command=self.pick_music).pack(side='left')
        tk.Checkbutton(rf, text="    Sans fichier choisi : musique par défaut « Canon in D Major » (Kevin MacLeod, libre de droits, crédit ajouté à la fin du film)",
                       variable=self.v_mdef, command=lambda: DEFAULT_MUSIC.__setitem__(0, bool(self.v_mdef.get()))).pack(anchor='w')
        pv = tk.Frame(rf)
        pv.pack(anchor='w', pady=(2, 0))
        tk.Button(pv, text="Comparer avec l'an dernier…", command=self.compare_prev).pack(side='left')
        tk.Label(rf, text="(choisir son projet_livre.json)", fg='#666666').pack(anchor='w', padx=(4, 0))
        tk.Label(f, text="Liste de contrôle (conseils, l'export n'est jamais bloqué) :", font=('Segoe UI', 10, 'bold'),
                 anchor='w').pack(fill='x', pady=(6, 0))
        self.chk = tk.Text(f, height=8, font=('Segoe UI', 10), wrap='word', bg='#fafafa')
        self.chk.pack(fill='x', pady=(0, 10))
        self.chk.tag_configure('ok', foreground='#2e7d32')
        self.chk.tag_configure('warn', foreground='#c62828')

    def do_rebuild(self):
        out = self.v_out.get().strip()
        if not out or not os.path.isdir(out):
            self.msg.config(text="Choisis d'abord le dossier de sortie qui contient les dossiers 01_…, 02_… (déjà exporté).")
            return
        if not (self.v_rb_pdf.get() or self.v_rb_film.get()):
            self.msg.config(text="Coche PDF et/ou Film.")
            return
        def gf(v, d):
            try:
                return float(str(v.get()).replace(',', '.'))
            except Exception:
                return d
        o = {'open': self.v_open.get(), 'chap': self.v_chap.get(), 'keychap': self.v_keychap.get(), 'starfull': self.v_starfull.get(),
             'legend': self.v_legend.get(), 'filmsec': max(0.5, gf(self.v_filmsec, 3.0)), 'music': self.v_music.get().strip()}
        dp, df = self.v_rb_pdf.get(), self.v_rb_film.get()
        self.run_job(lambda prog, stop: rebuild_from_folders(out, dp, df, o, prog, stop), lambda r: None)

    def pick_out(self):
        d = filedialog.askdirectory(title="Dossier de sortie")
        if d:
            self.v_out.set(d)

    def pick_music(self):
        d = filedialog.askopenfilename(title="Musique", filetypes=[('Audio', '*.mp3 *.wav *.m4a *.aac *.ogg')])
        if d:
            self.v_music.set(d)

    # ---------------------------------------------------------------- état du livre (partagé)
    def year_guess(self):
        y = self.v_year.get().strip()
        if y.isdigit():
            return int(y)
        c = Counter(r['dt'].year for r in self.records) if self.records else None
        return c.most_common(1)[0][0] if c else dt.date.today().year

    def year_key(self):
        """Année qui nomme les sauvegardes : année affichée, sinon année du filtre, sinon 'annee'."""
        return (self.v_titleyear.get().strip() or self.v_year.get().strip() or 'annee')

    def title_year(self):
        """Année écrite sur la couverture, dans le film et les chiffres : celle que tu as saisie, sinon celle des photos."""
        y = self.v_titleyear.get().strip()
        return int(y) if y.isdigit() else self.year_guess()

    def dates_list(self):
        return parse_dates(self.v_dates.get())

    def auto_pick(self, p):
        key = (p['uid'], p['keep'], self.v_dates.get(), self.stars_ver)
        if key not in self.auto_cache:
            self.auto_cache[key] = priority_pick(p, p['keep'], self.stars, self.dates_list())
        return set(self.auto_cache[key])

    def big_set(self):
        return {pa for pa, v in self.stars.items() if v >= 3} if self.v_starfull.get() else set()

    def home_gps(self):
        if self.home is None:
            self.home = median_gps(self.records) or False
        return self.home or None

    def get_hints(self, p):
        if p['uid'] not in self.hint_cache:
            self.hint_cache[p['uid']] = event_hints(p, self.home_gps())
        return self.hint_cache[p['uid']]

    def set_stars(self, path, n):
        def _u(pa=path, old=self.stars.get(path, 0)):
            if old:
                self.stars[pa] = old
            else:
                self.stars.pop(pa, None)
            self.stars_ver += 1
            self.restyle(pa)
        self.jlog("Étoiles %d : %s" % (n, os.path.basename(path)), _u)
        if n <= 0 or self.stars.get(path) == n:
            self.stars.pop(path, None)
        else:
            self.stars[path] = n
        self.stars_ver += 1
        self.restyle(path)
        self.update_counter()

    def next_period(self, d):
        if self.cur is None or not getattr(self, 'plist_map', None):
            return
        if d > 0:
            self.visited.add(self.periods[self.cur]['uid'])
        self.autosave(force=True)
        j = self.plist_map.index(self.cur) + d if self.cur in self.plist_map else 0
        if j >= len(self.plist_map):
            self.refresh_plist()
            self.lbl_load.config(text="✔ Toutes les périodes ont été parcourues : clique « VALIDER · ÉTAPE 4 ▶ » en haut à droite.")
            self.update_counter()
            return
        j = max(0, j)
        self.plist.selection_clear(0, 'end')
        self.plist.selection_set(j)
        self.on_plist_sel()

    def ordered_records(self, p, paths):
        order = {pa: n for n, pa in enumerate(p.get('order', []))}
        rec = [r for r in p['photos'] if r['path'] in paths]
        rec.sort(key=lambda r: (order.get(r['path'], 10 ** 6), r['dt']))
        return rec

    def period_pages(self, p, chosen):
        """Retourne (clé, page_de_chapitre_photo?, pages [(mode, [photos])])."""
        key = self.keys.get(p['uid'])
        if key not in {r['path'] for r in chosen}:
            key = None
        keypage = bool(key and self.v_chap.get() and self.v_keychap.get())
        if keypage:
            return key, True, layout_pages([r for r in chosen if r['path'] != key], None, self.big_set())
        return key, False, layout_pages(chosen, key, self.big_set())

    def book_state(self):
        dates = self.dates_list()
        st = {'rows': [], 'total': 0, 'pages': 0, 'ready': 0, 'n': 0, 'missing': [], 'dpi': [], 'months': set(),
              'big': [], 'keys': 0, 'titles': 0, 'dups': [], 'empty': []}
        chap = 1 if self.v_chap.get() else 0
        opening = (3 if self.v_open.get() else 0) if self.periods else 0
        for i, p in enumerate(self.periods):
            if p['excluded']:
                continue
            has = p['uid'] in self.selections
            paths = set(self.selections[p['uid']]) if has else self.auto_pick(p)
            chosen = self.ordered_records(p, paths)
            key, keypage, pages = self.period_pages(p, chosen)
            miss = []
            for mo, d, name, recs in important_days(p, dates):
                if not any(r['path'] in paths for r in recs):
                    miss.append("%02d/%02d %s" % (d, mo, name))
            for mode, items in pages:
                for r in items:
                    v = est_dpi(r, mode)
                    if v < 200:
                        st['dpi'].append((r, v, mode, i))
            if keypage:
                kr = [r for r in chosen if r['path'] == key][0]
                v = est_dpi(kr, 'full')
                if v < 200:
                    st['dpi'].append((kr, v, 'full', i))
            ready = ((len(paths) == p['keep'] and not miss and (has or p['keep'] == 0)) or (has and len(paths) == 0))
            if not chosen:
                st['empty'].append(i)
            st['rows'].append({'i': i, 'p': p, 'chosen': chosen, 'key': key, 'keypage': keypage, 'pages': pages,
                               'has': has, 'ready': ready, 'missing': miss, 'n': len(chosen)})
            st['total'] += len(chosen)
            st['pages'] += len(pages) + chap
            st['n'] += 1
            st['ready'] += 1 if ready else 0
            st['missing'] += [(i, m) for m in miss]
            if self.v_dup.get():
                for ra, rb, dd in similar_pairs(chosen, self.dh):
                    st['dups'].append((i, ra, rb, dd))
            st['keys'] += 1 if key else 0
            st['titles'] += 1 if (p.get('title') or p.get('place')) else 0
            st['stars3'] = st.get('stars3', 0) + sum(1 for r in chosen if self.stars.get(r['path'], 0) >= 3)
            for r in chosen:
                st['months'].add((r['dt'].year, r['dt'].month))
        st['pages'] += opening
        for row in st['rows']:
            if st['total'] >= 9 and row['n'] > st['total'] / 3.0:
                st['big'].append(row)
        return st

    def empty_months(self, st):
        if not self.periods:
            return []
        y = self.year_guess()
        return [FR_MONTHS[m - 1] for m in range(1, 13) if (y, m) not in st['months']]

    def compute_stats(self, st=None):
        st = st or self.book_state()
        act = [p for p in self.periods if not p['excluded']]
        days = {r['dt'].date() for p in act for r in p['photos']}
        return {'year': self.title_year(), 'personal': sum(len(p['photos']) for p in act), 'kept': st['total'],
                'periods': len(act), 'pages': st['pages'], 'active_days': len(days)}

    def period_status(self, p):
        if p['excluded']:
            return 'EXCLUE'
        has = p['uid'] in self.selections
        if not has:
            s = '○ à choisir' if p['keep'] > 0 else '○ 0 photo (période sautée)'
        else:
            n = len(self.selections[p['uid']])
            s = ('○ aucune photo (sautée)' if n == 0 else ('✔ prête' if n == p['keep'] else '⚠ %d/%d' % (n, p['keep'])))
            dates = self.dates_list()
            if dates and any(not any(r['path'] in self.selections[p['uid']] for r in recs)
                             for _m, _d, _n, recs in important_days(p, dates)):
                s += ' 📅'
        if self.keys.get(p['uid']):
            s += ' ★'
        return s

    def update_counter(self):
        try:
            if not self.periods:
                self.lbl_counter.config(text="📘 LIVRE : scanne un dossier pour commencer")
                return
            st = self.book_state()
            want = self.compute_total()
            pg_ = st['pages'] + (2 if self.v_cover.get() else 0)
            try:
                goal_ = int(self.v_pages.get()) if self.v_mode.get() == 'pages' else 0
            except Exception:
                goal_ = 0
            pgtxt = "≈ %d pages" % pg_
            if goal_ > 0:
                pgtxt += " / objectif %d (%s)" % (goal_, ("reste %d" % (goal_ - pg_)) if pg_ <= goal_ else ("dépasse de %d" % (pg_ - goal_)))
            txt = "📘 LIVRE : %d photos choisies / %d voulues   %s   |   périodes prêtes %d / %d   |   ★ clés %d" % (
                st['total'], want, pgtxt, st['ready'], st['n'], st['keys'])
            if st.get('stars3'):
                txt += "   |   ✦✦✦ %d" % st['stars3']
            if self.v_guided.get() and self.cur_tab == 2:
                left = sum(1 for r in st['rows'] if r['p']['uid'] not in self.visited)
                txt += "   |   périodes à parcourir : %d" % left
            if st['missing']:
                txt += "   |   📅 %d date(s) qui comptent manquante(s)" % len(st['missing'])
            if st.get('empty'):
                txt += "   |   ○ %d période(s) VIDE(S)" % len(st['empty'])
            if st['dups']:
                txt += "   |   ≈ %d paire(s) semblable(s)" % len(st['dups'])
            if st['dpi']:
                txt += "   |   ⚠ %d photo(s) trop petites pour l'impression" % len(st['dpi'])
            self.lbl_counter.config(text=txt)
        except Exception:
            pass

    def refresh_checklist(self):
        if not hasattr(self, 'chk'):
            return
        self.chk.delete('1.0', 'end')
        if not self.periods:
            self.chk.insert('end', "Scanne d'abord un dossier.")
            return
        st = self.book_state()
        L = []
        L.append((st['ready'] == st['n'], "Périodes prêtes (nombre de photos choisi = nombre voulu) : %d / %d" % (st['ready'], st['n'])))
        L.append((not st['empty'], "Aucune période vide" + ("" if not st['empty'] else
                 " — %d période(s) sans AUCUNE photo (donc absentes du livre) : %s. Si ce n'est pas voulu : onglet 3, « Choix auto »." % (
                     len(st['empty']), ", ".join("%02d" % (i + 1) for i in st['empty'][:15])))))
        outp_ = self.v_out.get().strip().replace('\\', '/').rstrip('/').lower()
        rootp_ = self.v_root.get().strip().replace('\\', '/').rstrip('/').lower()
        if outp_ and outp_ == rootp_:
            L.append((False, "Le dossier de sortie est le même que celui des photos : conseillé un sous-dossier (ex. …/LIVRE_ANNEE) pour retrouver facilement le PDF et le film."))
        L.append((not st['missing'], "Dates qui comptent couvertes" + ("" if not st['missing'] else
                 " — manque : " + ", ".join(m for _i, m in st['missing'][:6]))))
        em = self.empty_months(st)
        L.append((not em, "Aucun mois sans photo" + ("" if not em else " — mois vides : " + ", ".join(em))))
        L.append((not st['big'], "Aucune période ne prend plus d'un tiers du livre" + (
            "" if not st['big'] else " — période(s) %s" % ", ".join("%02d" % (r['i'] + 1) for r in st['big']))))
        if self.v_dup.get():
            L.append((not st['dups'], "Aucune photo trop semblable à une autre" + (
                "" if not st['dups'] else " — %d paire(s) (voir onglet 4)" % len(st['dups']))))
        L.append((not st['dpi'], "Résolution suffisante pour l'impression" + (
            "" if not st['dpi'] else " — %d photo(s) sous 200 dpi (voir onglet 4)" % len(st['dpi']))))
        L.append((st['keys'] == st['n'], "Photo clé par chapitre : %d / %d" % (st['keys'], st['n'])))
        L.append((st['titles'] == st['n'], "Titres / lieux renseignés : %d / %d" % (st['titles'], st['n'])))
        out = self.v_out.get().strip()
        L.append((bool(out), "Dossier de sortie défini" if out else "Dossier de sortie à choisir"))
        for ok, t in L:
            self.chk.insert('end', ("✔  " if ok else "⚠  ") + t + "\n", 'ok' if ok else 'warn')
        self.chk.insert('end', "\n(L'export n'est jamais bloqué : ce sont des conseils.)")

    # ---------------------------------------------------------------- titres / lieux
    def apply_title(self):
        i = self.sel_index()
        if i is None:
            return
        p = self.periods[i]
        p['title'] = self.v_title.get().strip()
        p['subtitle'] = self.v_sub.get().strip()
        p['text'] = self.v_txt.get().strip()
        try:
            imp = IMP_LABELS.index(self.v_imp.get()) + 1
        except ValueError:
            imp = 2
        changed = imp != p.get('imp', 2)
        p['imp'] = imp
        if changed and self.periods:
            allocate(self.periods, self.compute_total(), self.settings()['kmin'], self.settings()['kmax'], self.pct_value())
        self.refresh_tree()
        self.tree.selection_set(str(i))

    def resto_status(self):
        _RESTO[1] = False
        m = load_resto()
        if m is None:
            txt, col = ("✘ " + (_RESTO_ERR[0] or "RESTAURATION_PHOTOS_PRO.py introuvable") + ". Mets-le dans le même dossier que ce logiciel (" + app_home() + "), puis clique Vérifier (sinon agrandissement classique)."), '#c62828'
        elif resto_ia_ready(m):
            txt, col = "✔ RESTAURATION trouvé · ✔ moteur IA installé : l'IA sera utilisée (photos < 7,5 millions de pixels).", '#2e7d32'
        else:
            txt, col = "✔ RESTAURATION trouvé · ✘ moteur IA PAS installé : seul le traitement classique sera appliqué (bouton ⬇ à droite).", '#e65100'
        self.lbl_resto.config(text=txt, fg=col)

    def resto_install(self):
        m = load_resto()
        if m is None:
            self.resto_status()
            return
        self.lbl_resto.config(text="Téléchargement du moteur IA en cours (45 Mo)…", fg='#1565c0')

        def work():
            ok = False
            try:
                ok = bool(m.ia_installer(lambda t: None))
            except Exception:
                ok = False
            self.after(0, lambda: (self.resto_status(), None if ok else self.lbl_resto.config(
                text="✘ Téléchargement impossible (Internet ? pare-feu ?). Installe-le depuis RESTAURATION PHOTOS PRO.", fg='#c62828')))
        threading.Thread(target=work, daemon=True).start()

    def resto_preview(self):
        """Montre, sur une photo que tu choisis, la différence entre l'agrandissement classique et RESTAURATION PHOTOS PRO."""
        path = filedialog.askopenfilename(title="Choisis une photo pour comparer",
                                          filetypes=[("Photos", "*.jpg *.jpeg *.png *.tif *.tiff"), ("Tous", "*.*")])
        if not path:
            return
        try:
            dpi = max(100, int(self.v_dpi.get() or 300))
            src = ImageOps.exif_transpose(Image.open(path)).convert("RGB")
            src.thumbnail((900, 900))            # on simule une photo petite : ×(besoin) sur un petit format
            a, fa = fix_resolution(src, 'single', dpi * 2)[:2]
            b, fb, note = resto_resolution(src, 'single', dpi * 2, self.v_resto_ia.get())
        except Exception as e:
            messagebox.showerror("Aperçu", str(e))
            return
        win = tk.Toplevel(self)
        win.title("Avant / après — %s" % note[:90])
        cw, ch = 600, 450
        self._resto_imgs = []
        for k, (im, lab) in enumerate(((a, "Agrandissement classique"), (b, "RESTAURATION PHOTOS PRO"))):
            w, h = im.size
            cx, cy = w // 2, h // 2
            crop = im.crop((max(0, cx - cw // 2), max(0, cy - ch // 2), min(w, cx + cw // 2), min(h, cy + ch // 2)))
            ph = ImageTk.PhotoImage(crop)
            self._resto_imgs.append(ph)
            tk.Label(win, text=lab, font=('Segoe UI', 11, 'bold')).grid(row=0, column=k)
            tk.Label(win, image=ph).grid(row=1, column=k, padx=4, pady=4)
        tk.Label(win, text="Zoom 100 % au centre. L'IA peut inventer des détails (visages) : compare avant de cocher.",
                 fg='#555').grid(row=2, column=0, columnspan=2, pady=4)

    def clear_poetic(self, say=False):
        """Efface les titres/sous-titres poétiques générés automatiquement (jamais ceux que tu as écrits :
        il faut que le titre ET le sous-titre soient exactement ceux de la liste du logiciel)."""
        tt = {t for t, _s in POETIC}
        ss = {s_ for _t, s_ in POETIC} | {''}
        n = 0
        for p in self.periods:
            if p.get('title') in tt and p.get('subtitle', '') in ss:
                p['title'] = ''
                p['subtitle'] = ''
                n += 1
        if n:
            try:
                self.refresh_plist()
                self.refresh_tree()
            except Exception:
                pass
        if say:
            self.msg.config(text="%d titre(s) poétique(s) effacé(s) : les chapitres affichent le lieu et les dates (écris tes titres à la main dans l'onglet 2)." % n)
        return n

    def fill_poetic(self):
        """Donne un titre + sous-titre poétiques aux chapitres qui n'en ont pas (jamais ceux que tu as écrits)."""
        used = {p.get('title') for p in self.periods if p.get('title')}
        free = [t for t in POETIC if t[0] not in used] or POETIC
        n = 0
        for p in self.periods:
            if p['excluded'] or p.get('title'):
                continue
            t, sub = free[n % len(free)]
            p['title'] = t
            if not p.get('subtitle'):
                p['subtitle'] = sub
            n += 1
        return n

    def poetic_idea(self):
        i = self.sel_index()
        if i is None:
            return
        t, sub = POETIC[self.poet_i % len(POETIC)]
        self.poet_i += 1
        self.v_title.set(t)
        self.v_sub.set(sub)

    def do_geocode(self):
        if not self.periods:
            self.msg.config(text="Scanne d'abord un dossier.")
            return
        pers = [p for p in self.periods if not p['excluded']]

        def func(prog, stop):
            n, errs, offline = geocode_periods(pers, prog, stop)
            s = "Noms de lieux trouvés : %d sur %d périodes." % (n, len(pers))
            if offline:
                s += "\nInternet semble indisponible : les titres restent les dates / dossiers."
            elif errs:
                s += "\n%d recherche(s) sans réponse." % errs
            return {'summary': s}

        self.run_job(func, lambda r: self.refresh_tree())

    # ---------------------------------------------------------------- comparaison avec l'an dernier
    def load_prev_quiet(self):
        pth = self.v_prev.get().strip()
        if pth and os.path.isfile(pth):
            d = load_json(pth, {})
            self.prev_stats = d.get('stats')

    def compare_prev(self):
        pth = filedialog.askopenfilename(title="projet_livre.json de l'an dernier", filetypes=[('Projet', '*.json')])
        if not pth:
            return
        d = load_json(pth, {})
        if not d.get('stats'):
            self.show_summary("COMPARAISON", "Ce projet ne contient pas de statistiques (exporté avec une ancienne version).", ok=False)
            return
        self.v_prev.set(pth)
        self.prev_stats = d['stats']
        if self.periods:
            cur = self.compute_stats()
            self.show_summary("COMPARAISON", "\n".join(compare_lines(cur, self.prev_stats)))
        else:
            self.show_summary("COMPARAISON", "Chargé. Scanne l'année en cours pour voir la comparaison.")

    # ---------------------------------------------------------------- marqueurs / photo clé
    def toggle_flag(self, path, f):
        s = self.flags.setdefault(path, set())
        s.symmetric_difference_update({f})
        if not s:
            self.flags.pop(path, None)
        self.restyle(path)

    def toggle_key(self, path):
        if self.cur is None:
            return
        p = self.periods[self.cur]
        old = self.keys.get(p['uid'])
        if old == path:
            self.keys.pop(p['uid'], None)
        else:
            self.keys[p['uid']] = path
            self.selections.setdefault(p['uid'], set()).add(path)
        for pa in (old, path):
            if pa:
                self.restyle(pa)
        self.update_sel_label()

    def restyle(self, path):
        lb = self.t3_widgets.get(path)
        if lb is None or self.cur is None:
            return
        p = self.periods[self.cur]
        sel = self.selections.get(p['uid'], ())
        lb.config(text=self.thumb_text(path),
                  highlightbackground='#ffd600' if path == self.focus else ('#2e7d32' if path in sel else '#2b2b2b'))

    def dup_paths_cached(self):
        """Photos de la sélection courante qui ont un sosie dans la sélection (calcul unique par état de sélection)."""
        p = self.periods[self.cur]
        sel = self.selections.get(p['uid'], ())
        key = (p['uid'], frozenset(sel), len(self.dh))
        c = getattr(self, '_dupc', None)
        if c and c[0] == key:
            return c[1]
        selr = [self.rec_by_path[x] for x in sel if x in self.rec_by_path]
        prs = similar_pairs(selr, self.dh)
        self._dupc_pairs = len(prs)
        out = set()
        for a, b, _d in prs:
            out.add(a['path']); out.add(b['path'])
        self._dupc = (key, out)
        return out

    def thumb_text(self, path):
        r = self.rec_by_path.get(path)
        txt = r['dt'].strftime('%d/%m %H:%M') if r else ''
        marks = ''
        if self.cur is not None and self.keys.get(self.periods[self.cur]['uid']) == path:
            marks += '★'
        fl = self.flags.get(path, ())
        for f, sym in (('E', 'E'), ('I', 'I'), ('V', 'V')):
            if f in fl:
                marks += ' ' + sym
        if self.stars.get(path):
            marks += ' ' + '✦' * self.stars[path]
        if self.v_dup.get() and self.cur is not None and path in self.dh:
            sel = self.selections.get(self.periods[self.cur]['uid'], ())
            if path in sel:
                if path in self.dup_paths_cached():
                    marks += ' ≈'
        if path in self.sidew and path not in MANUAL_ROT:
            marks += ' ↻?'
        if self.v_hints.get() and self.cur is not None:
            h = self.get_hints(self.periods[self.cur]).get(path, ())
            marks += ''.join({'J': ' 🔥', 'M': ' ⏱', 'L': ' 📍'}[x] for x in sorted(h))
        return (txt + '  ' + marks).strip()

    def focus_only(self, path):
        """Maj + clic : entoure la vignette (pour la tourner) SANS la sélectionner ni la désélectionner."""
        old, self.focus = self.focus, path
        if old and old != path:
            self.restyle(old)
        self.restyle(path)

    def rotate_photo(self, path, delta):
        """Tourne une photo à la main (delta 0 = annuler). Valable pour le PDF, les dossiers, le film, tout le livre."""
        path = path or self.focus
        if not path:
            self.lbl_load.config(text="Survole une vignette et tape G / D / X, ou clic droit sur la vignette, ou Maj+clic puis un bouton.")
            return
        def _ur(pa=path, old=MANUAL_ROT.get(path, 0)):
            if old:
                MANUAL_ROT[pa] = old
            else:
                MANUAL_ROT.pop(pa, None)
            threading.Thread(target=lambda: self.q3.put(('thumb', self.token, pa, make_thumb(pa))), daemon=True).start()
        self.jlog("Rotation %s : %s" % ({0: 'annulée', 90: '90° droite', -90: '90° gauche', 180: '180°'}.get(delta, delta), os.path.basename(path)), _ur)
        if delta == 0:
            MANUAL_ROT.pop(path, None)
        else:
            MANUAL_ROT[path] = (MANUAL_ROT.get(path, 0) + delta) % 360
        tok = self.token

        def work():
            self.q3.put(('thumb', tok, path, make_thumb(path)))
        threading.Thread(target=work, daemon=True).start()
        self.lbl_load.config(text="↻ Photo tournée (%d°) — enregistrée avec le projet et appliquée à l'export." % MANUAL_ROT.get(path, 0))

    def thumb_menu(self, event, path):
        m = tk.Menu(self, tearoff=0)
        m.add_command(label="★  Photo clé du chapitre   (K)", command=lambda: self.toggle_key(path))
        for n_ in (1, 2, 3):
            m.add_command(label="✦" * n_ + "  importance %d   (%d)" % (n_, n_), command=lambda n=n_: self.set_stars(path, n))
        m.add_command(label="Expo   (E)", command=lambda: self.toggle_flag(path, 'E'))
        m.add_command(label="Instagram   (I)", command=lambda: self.toggle_flag(path, 'I'))
        m.add_command(label="À vendre   (V)", command=lambda: self.toggle_flag(path, 'V'))
        m.add_separator()
        m.add_command(label="⟲ Tourner à gauche   (G)", command=lambda: self.rotate_photo(path, -90))
        m.add_command(label="Tourner à droite ⟳   (D)", command=lambda: self.rotate_photo(path, 90))
        m.add_command(label="Tourner de 180°   (X)", command=lambda: self.rotate_photo(path, 180))
        m.add_separator()
        m.add_command(label="Voir en grand   (Entrée)", command=lambda: self.big_view(path))
        m.tk_popup(event.x_root, event.y_root)

    # ---------------------------------------------------------------- clavier (onglet 3)
    def set_focus(self, path):
        old, self.focus = self.focus, path
        if old:
            self.restyle(old)
        if path:
            self.restyle(path)
            lb = self.t3_widgets.get(path)
            try:
                tot = max(1, self.grid_fr.winfo_height())
                self.cv.yview_moveto(max(0.0, (lb.winfo_y() - 30) / float(tot)))
            except Exception:
                pass

    def on_key(self, e):
        if self.cur_tab != 2 or self.cur is None:
            return
        w = self.focus_get()
        if isinstance(w, (tk.Entry, tk.Spinbox, tk.Text, ttk.Combobox)):
            # la souris est sur une vignette : l'intention est claire, on reprend le clavier (sinon le champ « Aller à »
            # ou un menu déroulant gardait le focus et bloquait G / D / X)
            if getattr(self, 'hover', None) and not isinstance(w, tk.Text):
                self.take_keys()
            else:
                return
        k = e.keysym
        order = self.cand_order
        if k in ('Left', 'Right', 'Up', 'Down') and order:
            i = order.index(self.focus) if self.focus in order else -1
            step = {'Left': -1, 'Right': 1, 'Up': -5, 'Down': 5}[k]
            i = max(0, min(len(order) - 1, (i + step) if i >= 0 else 0))
            self.set_focus(order[i])
        elif k.lower() == 'n':
            self.next_period(1)
        elif k.lower() == 'p':
            self.next_period(-1)
        elif k == 'space' and self.focus:
            self.toggle_photo(self.focus)
        elif k == 'Return' and self.focus:
            self.big_view(self.focus)
        elif k in ('0', '1', '2', '3') and self.focus:
            self.set_stars(self.focus, int(k))
        elif k.lower() == 'k' and self.focus:
            self.toggle_key(self.focus)
        elif k.lower() in ('g', 'd', 'x') and (self.focus or getattr(self, 'hover', None)):
            self.rotate_photo(getattr(self, 'hover', None) or self.focus, {'g': -90, 'd': 90, 'x': 180}[k.lower()])
        elif k.lower() in ('e', 'i', 'v') and self.focus:
            self.toggle_flag(self.focus, k.upper())
        elif k in ('Prior', 'Next') and getattr(self, 'plist_map', None):
            s = self.plist.curselection()
            j = (s[0] if s else -1) + (-1 if k == 'Prior' else 1)
            j = max(0, min(len(self.plist_map) - 1, j))
            self.plist.selection_clear(0, 'end')
            self.plist.selection_set(j)
            self.on_plist_sel()

    # ---------------------------------------------------------------- vue d'ensemble
    def refresh_overview(self):
        self.tok4 += 1
        tok = self.tok4
        for w in self.ov_fr.winfo_children():
            w.destroy()
        self.ov_lbl, self.ov_owner = {}, {}
        if not self.periods:
            self.lbl_alert.config(text="Scanne d'abord un dossier.")
            return
        st = self.book_state()
        A = []
        em = self.empty_months(st)
        if em:
            A.append("⚠ Mois sans aucune photo : " + ", ".join(em))
        for r in st['big']:
            A.append("⚠ La période %02d prend %d%% du livre (%d photos sur %d)" % (
                r['i'] + 1, round(100.0 * r['n'] / st['total']), r['n'], st['total']))
        if st['dpi']:
            bad = sum(1 for x in st['dpi'] if x[1] < 150)
            A.append("⚠ %d photo(s) sous 200 dpi dont %d sous 150 dpi (trop petites : téléphone en grand ?)" % (len(st['dpi']), bad))
        if st['missing']:
            A.append("📅 Dates qui comptent sans photo : " + ", ".join(m for _i, m in st['missing'][:6]))
        self.ov_alert_base = A
        self.show_overview_alert(st)
        dpi_of = {x[0]['path']: x[1] for x in st['dpi']}
        dup_paths = {self.dup_loser(x[0], x[1], x[2])['path'] for x in st['dups']}
        dup_keep = {x[1]['path'] for x in st['dups']} | {x[2]['path'] for x in st['dups']}
        todo = []
        # ruban de l'année : la photo la plus forte de chaque mois
        best = {}
        for row in st['rows']:
            hints = self.get_hints(row['p']) if self.v_hints.get() else {}
            for r in row['chosen']:
                kk = (self.stars.get(r['path'], 0), 1 if r['path'] == row['key'] else 0, len(hints.get(r['path'], ())))
                mm = (r['dt'].year, r['dt'].month)
                if mm not in best or kk > best[mm][0]:
                    best[mm] = (kk, r)
        tl = tk.Frame(self.ov_fr, bg='#eceff1')
        tl.pack(fill='x', anchor='w')
        tk.Label(tl, text="Ruban de l'année — la photo la plus forte de chaque mois", bg='#eceff1',
                 font=('Segoe UI', 10, 'bold')).grid(row=0, column=0, columnspan=12, sticky='w')
        y = self.year_guess()
        jobs = []
        self.tl_lbl = {}
        for m in range(1, 13):
            tk.Label(tl, text=FR_MONTHS[m - 1][:4].capitalize(), bg='#eceff1', font=('Segoe UI', 8)).grid(row=1, column=m - 1)
            if (y, m) in best:
                r = best[(y, m)][1]
                lb = tk.Label(tl, bg='#eceff1', width=9, height=3, highlightthickness=2, highlightbackground='#00897b',
                              text='✦' * self.stars.get(r['path'], 0), compound='top', font=('Segoe UI', 7))
                self.tl_lbl[r['path']] = lb
                jobs.append((('t', r['path']), r['path'], (72, 54)))
            else:
                lb = tk.Label(tl, bg='#ffcdd2', text="—", width=9, height=3)
            lb.grid(row=2, column=m - 1, padx=1, pady=1)
        for row in st['rows']:
            p, i = row['p'], row['i']
            hdr = tk.Label(self.ov_fr, bg='#eceff1', anchor='w', font=('Segoe UI', 10, 'bold'),
                           text="%02d  %s — %s   (%d photos)  %s" % (i + 1, chap_title(p),
                                                                  period_dates_text(p), row['n'], self.period_status(p)))
            hdr.pack(fill='x', anchor='w', pady=(6, 0))
            fr = tk.Frame(self.ov_fr, bg='#eceff1')
            fr.pack(fill='x', anchor='w')
            for n, r in enumerate(row['chosen']):
                path = r['path']
                lb = tk.Label(fr, bg='#eceff1', compound='top', font=('Segoe UI', 7), width=14, height=5,
                              highlightthickness=4, highlightbackground=OV_PORT if is_port(r) else OV_LAND)
                lb.grid(row=n // 11, column=n % 11, padx=2, pady=2)
                self.ov_lbl[path] = lb
                self.ov_owner[lb] = (path, p)
                lb.bind('<ButtonRelease-1>', self.ov_drop)
                lb.bind('<Double-Button-1>', lambda e, pa=path: self.big_view(pa))
                lb.bind('<Button-3>', lambda e, pa=path, pp=p: self.ov_menu(e, pa, pp))
                lb.bind('<MouseWheel>', lambda e: self.ov_cv.yview_scroll(int(-e.delta / 120) * 2, 'units'))
                tag = ('%d' % (n + 1)) + ('★' if path == row['key'] else '') + (' ⚠%d' % int(dpi_of[path]) if path in dpi_of else '') + (' ≈ DOUBLON' if path in dup_paths else (' ≈' if path in dup_keep else ''))
                lb.config(text=tag)
                if path in dup_paths:
                    lb.config(highlightbackground='#d32f2f', fg='#b71c1c', font=('Segoe UI', 7, 'bold'))
                todo.append((r, lb, path in dpi_of))
        jobs += [(r['path'], r['path'], (96, 72)) for r, _l, _d in todo]
        threading.Thread(target=self.ov_worker, args=(tok, jobs), daemon=True).start()
        for ck, _pa, _sz in jobs:
            if ck in self.ov_pil:
                self.ov_apply(ck)

    def show_overview_alert(self, st=None):
        A = list(getattr(self, 'ov_alert_base', []))
        if self.v_dup.get():
            st = st or self.book_state()
            for i, ra, rb, dd in st['dups'][:6]:
                A.append("≈ Période %02d : %s ressemble à %s (bouton rouge « Retirer les doublons » ci-dessus)" % (
                    i + 1, os.path.basename(ra['path']), os.path.basename(rb['path'])))
            if len(st['dups']) > 6:
                A.append("≈ … et %d autre(s) paire(s) semblable(s)" % (len(st['dups']) - 6))
        self.lbl_alert.config(text="\n".join(A) if A else "✔ Aucune alerte : le livre est équilibré.",
                              fg='#bf360c' if A else '#2e7d32')

    def ov_worker(self, tok, jobs):
        for ck, path, size in jobs:
            if tok != self.tok4:
                return
            if ck in self.ov_pil:
                continue
            try:
                im, bw = make_thumb_info(path, size)
                try:
                    self.dh[path] = dhash(im)
                except Exception:
                    pass
                self.q4.put((tok, ck, im, bw))
            except Exception:
                pass

    def poll4(self):
        got = False
        try:
            while True:
                tok, ck, im, bw = self.q4.get_nowait()
                self.ov_pil[ck] = (im, bw)
                got = True
                if tok == self.tok4:
                    self.ov_apply(ck)
        except queue.Empty:
            pass
        if got and self.cur_tab == 3 and self.q4.empty():
            try:
                self.show_overview_alert()
                self.update_counter()
            except Exception:
                pass
        self.after(80, self.poll4)

    def ov_apply(self, ck):
        timeline = isinstance(ck, tuple)
        path = ck[1] if timeline else ck
        lb = (self.tl_lbl if timeline else self.ov_lbl).get(path)
        if lb is None or ck not in self.ov_pil:
            return
        try:
            im, bw = self.ov_pil[ck]
            ph = ImageTk.PhotoImage(im)
            self.ov_img[ck] = ph
            if timeline:
                lb.config(image=ph, width=ph.width() + 2, height=ph.height() + 16)
            else:
                col = OV_BW if bw else lb.cget('highlightbackground')
                lb.config(image=ph, width=ph.width() + 2, height=ph.height() + 18, highlightbackground=col)
        except Exception:
            pass

    def ov_drop(self, e):
        w = self.winfo_containing(e.x_root, e.y_root)
        src = e.widget
        if w is None or w is src or src not in self.ov_owner or w not in self.ov_owner:
            return
        (sp, p1), (tp, p2) = self.ov_owner[src], self.ov_owner[w]
        if p1 is not p2:
            return
        paths = set(self.selections[p1['uid']]) if p1['uid'] in self.selections else self.auto_pick(p1)
        order = [r['path'] for r in self.ordered_records(p1, paths)]
        order.remove(sp)
        order.insert(order.index(tp) if tp in order else len(order), sp)
        p1['order'] = order
        self.selections.setdefault(p1['uid'], set(paths))
        self.refresh_overview()

    def dup_rank(self, path, uid):
        """Plus le tuple est grand, plus la photo mérite d'être gardée : étoiles, photo clé, marqueurs, netteté."""
        sc = self.scores.get(path)
        if sc is None:
            try:
                sc = self.scores[path] = score_photo(path)
            except Exception:
                sc = 0.0
        try:
            size = os.path.getsize(path)
        except Exception:
            size = 0
        return (self.stars.get(path, 0), 1 if self.keys.get(uid) == path else 0,
                len(self.flags.get(path, ())), round(sc, 1), size)

    def dup_loser(self, i, ra, rb):
        uid = self.periods[i]['uid']
        ka, kb = self.dup_rank(ra['path'], uid), self.dup_rank(rb['path'], uid)
        return ra if ka < kb else rb          # à égalité on retire la plus tardive

    def dedup_all(self):
        """Retire du livre, dans chaque paire de photos semblables, la moins bonne. -> (nombre, annulation)."""
        st = self.book_state()
        undo, gone, n = {}, set(), 0
        for i, ra, rb, dd in st['dups']:
            if ra['path'] in gone or rb['path'] in gone:
                continue
            p = self.periods[i]
            uid = p['uid']
            lose = self.dup_loser(i, ra, rb)
            cur = set(self.selections[uid]) if uid in self.selections else set(self.auto_pick(p))
            if lose['path'] not in cur:
                continue
            if uid not in undo:
                undo[uid] = set(self.selections[uid]) if uid in self.selections else None
            cur.discard(lose['path'])
            self.selections[uid] = cur
            gone.add(lose['path'])
            n += 1
        return n, undo

    def dedup_click(self):
        n, undo = self.dedup_all()
        self._dedup_undo = undo
        if n:
            self.refresh_overview()
            self.update_counter()
            self.msg.config(text="≈ %d doublon(s) retiré(s) du livre (la photo la plus nette, étoilée ou clé est gardée). « ↶ Annuler » pour revenir." % n)
        else:
            self.msg.config(text="Aucun doublon à retirer.")

    def dedup_undo(self):
        undo = getattr(self, '_dedup_undo', None)
        if not undo:
            self.msg.config(text="Rien à annuler.")
            return
        for uid, prev in undo.items():
            if prev is None:
                self.selections.pop(uid, None)
            else:
                self.selections[uid] = prev
        self._dedup_undo = None
        self.refresh_overview()
        self.update_counter()
        self.msg.config(text="Retrait des doublons annulé.")

    def ov_menu(self, event, path, p):
        m = tk.Menu(self, tearoff=0)

        def key():
            old = self.cur
            self.cur = self.periods.index(p)
            self.toggle_key(path)
            self.cur = old
            self.refresh_overview()

        def flag(f):
            self.toggle_flag(path, f)
            self.refresh_overview()
        def retire():
            paths = set(self.selections[p['uid']]) if p['uid'] in self.selections else self.auto_pick(p)
            paths.discard(path)
            self.selections[p['uid']] = paths
            self.refresh_overview()
            self.update_counter()
        m.add_command(label="✖  Retirer cette photo du livre", command=retire)
        m.add_separator()
        m.add_command(label="★  Photo clé du chapitre", command=key)
        m.add_command(label="Expo", command=lambda: flag('E'))
        m.add_command(label="Instagram", command=lambda: flag('I'))
        m.add_command(label="À vendre", command=lambda: flag('V'))
        m.tk_popup(event.x_root, event.y_root)

    # ================================================================ JOBS
    def set_state(self, state, text=""):
        cfg = {'idle': ('PRÊT', '#cfd8dc', '#37474f'), 'run': ('EN COURS…', '#ffb300', 'black'),
               'done': ('TERMINÉ', '#2e7d32', 'white'), 'stop': ('ARRÊTÉ', '#c62828', 'white')}[state]
        self.banner.config(text=cfg[0], bg=cfg[1], fg=cfg[2])
        if text:
            self.msg.config(text=text)

    def run_job(self, func, on_done=None):
        if self.job and self.job.is_alive():
            self.msg.config(text="Un traitement est déjà en cours.")
            return
        try:
            DEFAULT_MUSIC[0] = bool(self.v_mdef.get())
        except Exception:
            pass
        self.stop_evt.clear()
        self.on_done = on_done
        self.runner.reset()
        self.set_state('run', "Démarrage…")

        def prog(pct, msg=""):
            self.jobq.put(('p', pct, msg))

        def work():
            try:
                res = func(prog, self.stop_evt)
                self.jobq.put(('done', res))
            except Exception:
                import traceback
                self.jobq.put(('err', traceback.format_exc()))

        self.job = threading.Thread(target=work, daemon=True)
        self.job.start()

    def stop_job(self):
        if self.job and self.job.is_alive():
            self.stop_evt.set()
            self.msg.config(text="Arrêt demandé…")

    def poll_job(self):
        try:
            while True:
                m = self.jobq.get_nowait()
                if m[0] == 'p':
                    self.runner.set(m[1])
                    self.msg.config(text=m[2])
                elif m[0] == 'wait':
                    self.runner.wait_on(m[1], m[2], m[3])
                elif m[0] == 'waitoff':
                    self.runner.wait_off()
                elif m[0] == 'done':
                    self.finish_job(m[1])
                elif m[0] == 'err':
                    self.set_state('stop', "Erreur")
                    self.show_summary("ERREUR", m[1])
        except queue.Empty:
            pass
        if self.runner.wait:
            self.runner.redraw()                  # fait tourner le sablier pendant que l'IA calcule
        self.after(80, self.poll_job)

    def finish_job(self, res):
        self.runner.wait_off()
        stopped = self.stop_evt.is_set()
        if self.on_done:
            try:
                self.on_done(res)
            except Exception:
                pass
        if stopped:
            self.set_state('stop', "Traitement arrêté.")
            self.show_summary("ARRÊTÉ", (res or {}).get('summary', 'Arrêté avant la fin.'), ok=False)
            return
        self.runner.finish()
        self.set_state('done', "Terminé.")
        self.attention()
        self.show_summary("TERMINÉ", (res or {}).get('summary', ''), ok=True)

    def attention(self):
        try:
            import winsound
            for fr in (880, 1100, 1320):
                winsound.Beep(fr, 160)
        except Exception:
            self.bell()
        try:
            self.deiconify()
            self.lift()
            self.attributes('-topmost', True)
            self.after(700, lambda: self.attributes('-topmost', False))
            self.focus_force()
        except Exception:
            pass

    def show_summary(self, title, text, ok=True):
        w = tk.Toplevel(self)
        w.title("Résumé")
        w.geometry("640x420")
        tk.Label(w, text=title, bg='#2e7d32' if ok else '#c62828', fg='white',
                 font=('Segoe UI', 26, 'bold'), pady=10).pack(fill='x')
        t = tk.Text(w, font=('Consolas', 10), wrap='word')
        t.pack(fill='both', expand=True, padx=8, pady=6)
        t.insert('end', text)
        t.config(state='disabled')
        tk.Button(w, text="Fermer", font=('Segoe UI', 11, 'bold'), command=w.destroy).pack(pady=6)
        try:
            w.lift()
            w.attributes('-topmost', True)
            w.after(600, lambda: w.attributes('-topmost', False))
        except Exception:
            pass

    # ================================================================ ONGLET 1 : scan / analyse
    def do_scan(self):
        root = self.v_root.get().strip()
        if not os.path.isdir(root):
            self.msg.config(text="Choisis d'abord un dossier valide.")
            return
        S = self.settings()
        self.v_out.set(self.v_out.get() or os.path.join(root, "LIVRE_ANNEE"))

        def func(prog, stop):
            recs = scan_folder(root, S['year'], S['skip'], prog, stop)
            return {'records': recs, 'summary': "%d photos lues." % len(recs)}

        def done(res):
            self.records = res['records']
            self.do_reanalyse()
            pend = getattr(self, '_pending_project', None)
            if not pend and self.v_autoresume.get() and not self.selections:
                ap = self.autosave_path()
                if os.path.exists(ap):
                    pend = ap
                    self.msg.config(text="↻ Projet de cette année repris automatiquement (sauvegarde auto).")
            if pend:
                self._pending_project = None
                self.load_project(pend)
                if getattr(self, '_pending_jump', False):
                    self._pending_jump = False
                    # reprise d'un livre déjà fait : on saute directement à la vue d'ensemble pour retirer une photo, puis EXPORTER
                    self.step_ok[2] = self.step_ok[3] = True
                    self.v_reviewed.set(True)
                    self.refresh_tabs()
                    self.show_tab(3)
                    self.refresh_overview()
                    self.msg.config(text="Projet repris. Clic droit sur une photo = « ✖ Retirer cette photo du livre ». Puis ÉTAPE SUIVANTE ▶ et EXPORTER.")

        self.run_job(func, done)

    def do_reanalyse(self):
        if not self.records:
            self.msg.config(text="Aucune photo en mémoire : lance d'abord le scan.")
            return
        S = self.settings()
        self.periods, self.shoots, self.shoot_photos = analyse(self.records, S)
        allocate(self.periods, self.compute_total(), S['kmin'], S['kmax'], self.pct_value())
        self.selections = {}
        self.keys, self.auto_cache = {}, {}
        self.visited, self.hint_cache, self.home = set(), {}, None
        self.step_ok = [False] * 5
        self.cur = None
        self.v_reviewed.set(False)
        self.refresh_tabs()
        src = Counter(r['src'] for r in self.records)
        kept = sum(len(p['photos']) for p in self.periods)
        L = []
        L.append("PHOTOS LUES : %d   (dates : %d EXIF, %d dans le nom du fichier, %d date du fichier)"
                 % (len(self.records), src['exif'], src['nom'], src['fichier']))
        if src['fichier'] > 0.2 * len(self.records):
            L.append("⚠ Beaucoup de photos n'ont pas de date EXIF : leurs périodes peuvent être imprécises.")
        L.append("SHOOTINGS ÉCARTÉS : %d journées, %d photos" % (len(self.shoots), self.shoot_photos))
        for d in sorted(self.shoots):
            L.append("     %s : %d photos" % (fdate(d), self.shoots[d]))
        L.append("PHOTOS PERSONNELLES GARDÉES : %d, en %d périodes d'activité" % (kept, len(self.periods)))
        L.append("")
        L.append(month_report(self.records, self.periods))
        L.append("")
        L.append("➜ Étape suivante : onglet « 2  PÉRIODES » pour régler le nombre de photos par période.")
        self.report.delete('1.0', 'end')
        self.report.insert('end', "\n".join(L))
        self.msg.config(text="Analyse faite : %d périodes." % len(self.periods))
        if self.v_autoplace.get() and any(r.get('gps') for r in self.records):
            self.after(500, self.do_geocode)

    # ================================================================ ONGLET 2 : périodes
    def refresh_tree(self):
        t = self.tree
        t.delete(*t.get_children())
        for i, p in enumerate(self.periods):
            t.insert('', 'end', iid=str(i), tags=('ex',) if p['excluded'] else (),
                     values=(i + 1, period_label(p), "%s → %s" % (p['start'].strftime('%d/%m'), p['end'].strftime('%d/%m')),
                             (p['end'] - p['start']).days + 1, len(p['photos']), p.get('title') or p.get('place') or p['folder'],
                             '✦' * p.get('imp', 2), '—' if p['excluded'] else p['keep'], '🔒' if p.get('locked') else '',
                             self.period_status(p)))
        t.tag_configure('ex', foreground='#9e9e9e')
        self.update_totals()

    def update_totals(self):
        act = [p for p in self.periods if not p['excluded']]
        total = sum(p['keep'] for p in act)
        pages = 0.0
        for p in act:
            n = max(1, len(p['photos']))
            port = sum(1 for r in p['photos'] if is_port(r)) / float(n)
            pages += p['keep'] * ((1 - port) + port / 2.0)
        chap = len(act) if self.v_chap.get() else 0
        npers = sum(len(p['photos']) for p in act)
        self.lbl_tot.config(text="LIVRE : %d photos (sur %d personnelles, 1 sur %d) dans %d périodes  ≈ %d pages "
                                 "(%d de photos + %d de chapitre ; portraits groupés par 2)"
                                 % (total, npers, round(npers / float(max(1, total))), len(act),
                                    math.ceil(pages) + chap, math.ceil(pages), chap))
        self.update_counter()

    def on_tree_sel(self, e=None):
        s = self.tree.selection()
        if s:
            self.v_keep.set(self.periods[int(s[0])]['keep'])
            pp = self.periods[int(s[0])]
            self.v_title.set(pp.get('title', ''))
            self.v_sub.set(pp.get('subtitle', ''))
            self.v_txt.set(pp.get('text', ''))
            self.v_imp.set(IMP_LABELS[pp.get('imp', 2) - 1])

    def sel_index(self):
        s = self.tree.selection()
        return int(s[0]) if s else None

    def do_allocate(self):
        if not self.periods:
            return
        S = self.settings()
        allocate(self.periods, self.compute_total(), S['kmin'], S['kmax'], self.pct_value())
        self.refresh_tree()

    def toggle_lock(self):
        i = self.sel_index()
        if i is None:
            return
        self.periods[i]['locked'] = not self.periods[i].get('locked', False)
        self.refresh_tree()
        self.tree.selection_set(str(i))

    def apply_keep_pct(self):
        i = self.sel_index()
        if i is None:
            return
        try:
            pc = float(str(self.v_keep_pct.get()).replace(',', '.'))
        except Exception:
            return
        n = len(self.periods[i]['photos'])
        self.v_keep.set(max(1, min(n, int(round(n * pc / 100.0)))))
        self.apply_keep()

    def apply_keep(self):
        i = self.sel_index()
        if i is None:
            return
        try:
            k = int(self.v_keep.get())
        except Exception:
            return
        self.periods[i]['keep'] = max(0, min(k, len(self.periods[i]['photos'])))
        self.periods[i]['locked'] = True      # un nombre fixé à la main n'est plus modifié par « Répartir »
        self.refresh_tree()
        self.tree.selection_set(str(i))

    def toggle_excl(self):
        i = self.sel_index()
        if i is None:
            return
        self.periods[i]['excluded'] = not self.periods[i]['excluded']
        self.refresh_tree()
        self.tree.selection_set(str(i))

    def merge_next(self):
        i = self.sel_index()
        if i is None or i + 1 >= len(self.periods):
            return
        a, b = self.periods[i], self.periods[i + 1]
        m = make_period(a['photos'] + b['photos'])
        m['keep'] = min(len(m['photos']), a['keep'] + b['keep'])
        m['excluded'] = a['excluded'] and b['excluded']
        self.selections.pop(a['uid'], None)
        self.selections.pop(b['uid'], None)
        self.periods[i:i + 2] = [m]
        self.refresh_tree()
        self.tree.selection_set(str(i))

    # ================================================================ ONGLET 3 : choix visuel
    def active_periods(self):
        return [(i, p) for i, p in enumerate(self.periods) if not p['excluded']]

    def refresh_plist(self):
        self.plist.delete(0, 'end')
        self.plist_map = []
        for i, p in self.active_periods():
            n = len(self.selections.get(p['uid'], ()))
            stt = self.period_status(p)
            mark = '○' if p['uid'] not in self.visited else ('✔' if stt.startswith('✔') else '⚠')
            extra = (' ★' if self.keys.get(p['uid']) else '') + (' 📅' if '📅' in stt else '')
            self.plist.insert('end', "%s %02d %s→%s  %d/%d%s" % (mark, i + 1, p['start'].strftime('%d/%m'),
                                                                p['end'].strftime('%d/%m'), n, p['keep'], extra))
            self.plist_map.append(i)

    def on_plist_sel(self, e=None):
        s = self.plist.curselection()
        if s:
            self.cur = self.plist_map[s[0]]
            self.reload_period()

    def cand_count(self, p):
        v = self.v_cand.get()
        n = len(p['photos'])
        if v == 'Toutes':
            return n
        mult = {'Proposées ×3': 3, 'Proposées ×4': 4, 'Proposées ×8': 8}.get(v, 4)
        return min(n, max(24, mult * max(1, p['keep'])))

    def reload_period(self):
        if self.cur is None or self.cur >= len(self.periods):
            return
        p = self.periods[self.cur]
        self.token += 1
        tok = self.token
        for w in self.grid_fr.winfo_children():
            w.destroy()
        self.t3_widgets = {}
        self.rec_by_path = {r['path']: r for r in p['photos']}
        self.focus = None
        if getattr(self, '_last_uid', None) != p['uid']:         # autre période : on repart en haut de la liste
            self._last_uid = p['uid']
            self._scroll_top = True
            self.cv.yview_moveto(0)
        self.lbl_sel.config(text="%s — %s" % (period_label(p), period_dates_text(p)))
        photos = list(p['photos'])
        M = self.cand_count(p)
        k = p['keep']
        have_sel = p['uid'] in self.selections
        keep_paths = set(self.selections.get(p['uid'], ()))
        sharp = self.v_sharp.get()

        def worker():
            sc = None
            if sharp:
                def sc(path):
                    if path not in self.scores:
                        self.scores[path] = score_photo(path)
                    return self.scores[path]
                for i, r in enumerate(photos):
                    if tok != self.token:
                        return
                    sc(r['path'])
                    if i % 5 == 0:
                        self.q3.put(('st', tok, "Analyse de la netteté : %d / %d" % (i + 1, len(photos))))
                top = sorted(photos, key=lambda r: -self.scores.get(r['path'], 0))[:M]
            else:
                top = sample_even(photos, M)       # photos réparties dans le temps
            auto = None
            if not have_sel:
                auto = priority_pick(p, k, self.stars, self.dates_list(), sc)
            flagged = {r['path'] for r in photos if r['path'] in self.flags or r['path'] in self.stars}
            if self.v_hints.get():
                flagged |= set(self.get_hints(p))
            if self.keys.get(p['uid']):
                flagged.add(self.keys[p['uid']])
            wanted = set(auto or ()) | keep_paths | flagged
            byp = {r['path']: r for r in top}
            for r in photos:
                if r['path'] in wanted:
                    byp[r['path']] = r
            for _mo, _d, _nm, recs in important_days(p, self.dates_list()):
                for r in recs[:6]:
                    byp.setdefault(r['path'], r)      # les jours qui comptent sont toujours proposés
            if self.v_junk.get():
                keep_ = set(keep_paths) | set(auto or ()) | {r['path'] for r in photos if r['path'] in self.stars}
                cl_ = [r for r in byp.values() if r['path'] in keep_ or not is_junk(r)]
                if len(byp) - len(cl_):
                    self.q3.put(('st', tok, "%d capture(s)/document(s) masqué(s) des propositions" % (len(byp) - len(cl_))))
                byp = {r['path']: r for r in cl_}
            cands = sorted(byp.values(), key=lambda r: r['dt'])
            self.q3.put(('cands', tok, cands, auto))
            for r in cands:
                if tok != self.token:
                    return
                self.q3.put(('thumb', tok, r['path'], make_thumb(r['path'])))
            self.q3.put(('st', tok, HINT))
            if self.v_flagrot.get():
                for r in cands:
                    if tok != self.token:
                        return
                    pa = r['path']
                    if pa not in self.sidew_cache:
                        try:
                            with Image.open(pa) as im_:
                                try:
                                    im_.draft('RGB', (700, 700))
                                except Exception:
                                    pass
                                self.sidew_cache[pa] = detect_upright_deg(ImageOps.exif_transpose(im_).convert('RGB'))
                        except Exception:
                            self.sidew_cache[pa] = 0
                    if self.sidew_cache[pa]:
                        self.q3.put(('rot', tok, pa, self.sidew_cache[pa]))

        threading.Thread(target=worker, daemon=True).start()

    def poll3(self):
        t0 = time.time()
        try:
            while time.time() - t0 < 0.04:          # max ~40 ms par passage : la fenêtre reste fluide
                m = self.q3.get_nowait()
                if m[1] != self.token:
                    continue
                if m[0] == 'st':
                    self.lbl_load.config(text=m[2])
                elif m[0] == 'cands':
                    self.build_grid(m[2], m[3])
                elif m[0] == 'thumb':
                    self.set_thumb(m[2], m[3])
                elif m[0] == 'rot':
                    self.sidew[m[2]] = m[3]
                    self.restyle(m[2])
        except queue.Empty:
            pass
        self.after(15, self.poll3)

    def take_keys(self):
        """Redonne le clavier à la grille de vignettes (sort d'un champ de saisie ou d'un menu déroulant)."""
        try:
            w = self.focus_get()
            if isinstance(w, (tk.Entry, tk.Spinbox, ttk.Combobox)):
                self.cv.focus_set()
        except Exception:
            pass

    def build_grid(self, cands, auto):
        p = self.periods[self.cur]
        if auto is not None:
            self.selections[p['uid']] = set(auto)
        sel = self.selections.setdefault(p['uid'], set())
        cols = self.grid_cols()
        self.cand_order = [r['path'] for r in cands]
        for n, r in enumerate(cands):
            path = r['path']
            lb = tk.Label(self.grid_fr, text=self.thumb_text(path), compound='top', bg='#2b2b2b', fg='#dddddd',
                          width=24, height=11, highlightthickness=4,
                          highlightbackground='#2e7d32' if path in sel else '#2b2b2b', font=('Segoe UI', 8))
            lb.grid(row=n // cols, column=n % cols, padx=3, pady=3)
            lb.bind('<Button-1>', lambda e, pa=path: (self.take_keys(), self.toggle_photo(pa)))
            lb.bind('<Shift-Button-1>', lambda e, pa=path: self.focus_only(pa))
            lb.bind('<Enter>', lambda e, pa=path: (setattr(self, 'hover', pa), self.take_keys()))
            lb.bind('<Leave>', lambda e, pa=path: setattr(self, 'hover', None) if getattr(self, 'hover', None) == pa else None)
            lb.bind('<Double-Button-1>', lambda e, pa=path: self.big_view(pa))
            lb.bind('<Button-3>', lambda e, pa=path: self.thumb_menu(e, pa))
            lb.bind('<MouseWheel>', lambda e: self.cv.yview_scroll(int(-e.delta / 120) * 2, 'units'))
            self.t3_widgets[path] = lb
        self.update_sel_label()
        if self.v_filter.get() != "Toutes les photos":
            self.regrid()
        if getattr(self, '_scroll_top', False):
            self._scroll_top = False
            self.after(50, lambda: self.cv.yview_moveto(0))
            self.after(300, lambda: self.cv.yview_moveto(0))

    def grid_cols(self):
        """Nombre de colonnes de vignettes qui tient dans la largeur visible (jamais coupé à droite)."""
        w = self.cv.winfo_width()
        if w < 50:
            w = 760
        return max(1, (w - 6) // 224)

    def on_cv_resize(self, e=None):
        if self._regrid_job:
            self.after_cancel(self._regrid_job)
        self._regrid_job = self.after(150, self.regrid)

    def regrid(self):
        self._regrid_job = None
        order = getattr(self, 'cand_order', [])
        cols = self.grid_cols()
        mode = self.v_filter.get()
        vis = order
        if self.cur is not None and mode != "Toutes les photos":
            sel = self.selections.get(self.periods[self.cur]['uid'], ())
            if mode == "Non retenues":
                vis = [x for x in order if x not in sel]
            elif mode == "Retenues":
                vis = [x for x in order if x in sel]
            elif mode == "Doublons ≈":
                try:
                    dp = self.dup_paths_cached()
                except Exception:
                    dp = set()
                vis = [x for x in order if x in dp]
            elif mode == "Couchées ↻?":
                vis = [x for x in order if x in self.sidew and x not in MANUAL_ROT]
        visset = set(vis)
        n = 0
        for pa in order:
            lb = self.t3_widgets.get(pa)
            if lb is None:
                continue
            if pa in visset:
                lb.grid(row=n // cols, column=n % cols, padx=3, pady=3)
                n += 1
            else:
                lb.grid_remove()

    def set_thumb(self, path, pil):
        lb = self.t3_widgets.get(path)
        if lb is None:
            return
        ph = ImageTk.PhotoImage(pil)
        self.thumbs[path] = ph
        try:
            self.dh[path] = dhash(pil)
        except Exception:
            pass
        lb.config(image=ph, width=ph.width() + 4, height=ph.height() + 22)

    def toggle_photo(self, path):
        p = self.periods[self.cur]
        sel = self.selections.setdefault(p['uid'], set())
        self.jlog("%s : %s" % ('Retirée' if path in sel else 'Gardée', os.path.basename(path)),
                  lambda u=p['uid'], pa=path, was=(path in sel): self._undo_sel(u, pa, was))
        if path in sel:
            sel.discard(path)
        else:
            sel.add(path)
        self.focus, old = path, self.focus
        if old and old != path:
            self.restyle(old)
        self.restyle(path)
        if self.v_dup.get():
            for pa in list(self.t3_widgets):
                if pa != path:
                    self.restyle(pa)
        self.update_sel_label()

    def update_sel_label(self):
        p = self.periods[self.cur]
        n = len(self.selections.get(p['uid'], ()))
        col = '#2e7d32' if n == p['keep'] else ('#e65100' if n < p['keep'] else '#c62828')
        extra = ""
        if self.keys.get(p['uid']):
            extra += "    ★ clé"
        if self.v_dup.get():
            self.dup_paths_cached()
            nd = getattr(self, '_dupc_pairs', 0)
            if nd:
                extra += "    ≈ %d paire(s) de photos semblables" % nd
        miss = [x for _m, _d, x, recs in important_days(p, self.dates_list())
                if not any(r['path'] in self.selections.get(p['uid'], ()) for r in recs)]
        if miss:
            extra += "    📅 manque : " + ", ".join(miss)
        self.lbl_sel.config(text="%s%s — %s    ✔ %d / %d%s" % (period_label(p), (" · " + chap_title(p)) if (p.get('title') or p.get('place')) else "",
                                                              period_dates_text(p), n, p['keep'], extra), fg=col)
        self.update_counter_later()

    def update_counter_later(self):
        """Le recalcul du livre entier (38 périodes) est regroupé : 1 fois, 350 ms après le dernier clic."""
        j = getattr(self, '_ctr_job', None)
        if j:
            try:
                self.after_cancel(j)
            except Exception:
                pass
        self._ctr_job = self.after(350, self._do_counter)

    def jlog(self, text, undo=None):
        """Journal des modifications (fichier + liste). undo = fonction qui annule cette modification."""
        self.journal.append((time.strftime('%H:%M:%S'), text, undo))
        del self.journal[:-500]
        try:
            d = os.path.join(os.path.expanduser('~'), '.livre_annee_pro')
            os.makedirs(d, exist_ok=True)
            with open(os.path.join(d, 'journal_%s.txt' % self.year_key()), 'a', encoding='utf-8') as f:
                f.write("%s %s\n" % (time.strftime('%Y-%m-%d %H:%M:%S'), text))
        except Exception:
            pass

    def undo_last(self, idx=None):
        cand = [i for i, e in enumerate(self.journal) if e[2]] if idx is None else [idx]
        if not cand:
            self.lbl_load.config(text="Rien à annuler.")
            return
        i = cand[-1]
        t, text, fn = self.journal[i]
        if fn is None:
            return
        try:
            fn()
        except Exception:
            pass
        self.journal[i] = (t, "↶ annulé : " + text, None)
        self.lbl_load.config(text="↶ Annulé : " + text)

    def show_journal(self):
        w = tk.Toplevel(self)
        w.title("Journal des modifications")
        w.geometry("700x480")
        fr = tk.Frame(w)
        fr.pack(fill='both', expand=True, padx=8, pady=8)
        lb = tk.Listbox(fr, font=('Consolas', 10), activestyle='none')
        sb = tk.Scrollbar(fr, command=lb.yview)
        lb.config(yscrollcommand=sb.set)
        sb.pack(side='right', fill='y')
        lb.pack(side='left', fill='both', expand=True)
        order = list(reversed(range(len(self.journal))))
        for i in order:
            t, text, fn = self.journal[i]
            lb.insert('end', "%s  %s%s" % (t, text, "" if fn is None else "   [annulable]"))

        def undo_sel():
            s_ = lb.curselection()
            if s_:
                self.undo_last(order[s_[0]])
                w.destroy()
        tk.Button(w, text="↶ Annuler la modification sélectionnée", command=undo_sel).pack(pady=6)

    def _undo_sel(self, uid, path, was):
        sel = self.selections.setdefault(uid, set())
        (sel.add if was else sel.discard)(path)
        if self.cur is not None and self.periods[self.cur]['uid'] == uid:
            self.restyle(path)
            self.update_sel_label()

    def goto_search(self, e=None):
        """Va à la période qui correspond : numéro, date (25/07 ou « 25 juillet »), mois, lieu ou titre."""
        import unicodedata
        norm = lambda t: ''.join(c for c in unicodedata.normalize('NFD', str(t).lower()) if unicodedata.category(c) != 'Mn')
        q = norm(self.v_search.get()).strip()
        if not q or not self.periods:
            return
        hit = None
        m = re.match(r'^(\d{1,2})[/ .-](\d{1,2})$', q)
        m2 = re.match(r'^(\d{1,2}) +([a-z]+)$', q)
        day = mon = None
        if m:
            day, mon = int(m.group(1)), int(m.group(2))
        elif m2:
            names = [norm(x) for x in FR_MONTHS]
            for k_, n_ in enumerate(names):
                if n_.startswith(m2.group(2)[:3]):
                    day, mon = int(m2.group(1)), k_ + 1
                    break
        act = [(i, p) for i, p in self.active_periods()]
        if day and mon:
            for i, p in act:
                for y in {p['start'].year, p['end'].year}:
                    try:
                        d_ = dt.date(y, mon, day)
                    except ValueError:
                        continue
                    if p['start'] <= d_ <= p['end']:
                        hit = i
                        break
                if hit is not None:
                    break
        if hit is None and q.isdigit():
            n = int(q)
            if 1 <= n <= len(self.periods) and not self.periods[n - 1]['excluded']:
                hit = n - 1
        if hit is None:
            for i, p in act:
                hay = norm(' '.join([period_label(p), period_dates_text(p), chap_title(p) if (p.get('title') or p.get('place')) else '', p.get('place', ''), p.get('folder', '')]))
                if q in hay:
                    hit = i
                    break
        if hit is None:
            self.lbl_load.config(text="Aucune période ne correspond à « %s »." % self.v_search.get())
            return
        self.cur = hit
        self.refresh_plist()
        self.plist_map_select(hit)
        self.reload_period()

    def autosave_path(self):
        d = os.path.join(os.path.expanduser('~'), '.livre_annee_pro', 'autosave')
        return os.path.join(d, 'projet_%s.json' % self.year_key())

    def autosave(self, force=False):
        """Enregistre le projet tout seul (au plus toutes les 15 s). Une copie d'avant est gardée si elle a plus de 10 min."""
        if not self.periods or not self.v_autosave.get():
            return
        if not force and time.time() - self._last_autosave < 15:
            return
        try:
            p = self.autosave_path()
            if os.path.exists(p) and not self.selections:
                return              # rien de choisi : on n'écrase pas une bonne sauvegarde par un projet vide
            os.makedirs(os.path.dirname(p), exist_ok=True)
            if os.path.exists(p) and time.time() - os.path.getmtime(p) > 600:
                shutil.copy2(p, p[:-5] + '_precedent.json')
            tmp = p + '.tmp'
            self.write_project(tmp, _nobackup=True)
            os.replace(tmp, p)
            self._last_autosave = time.time()
        except Exception:
            pass

    def _do_counter(self):
        self._ctr_job = None
        self.autosave()
        self.update_counter()
        s = self.plist.curselection()
        top = self.plist.yview()[0]
        self.refresh_plist()
        if s:
            self.plist.selection_set(s[0])
        self.plist.yview_moveto(top)

    def check_export(self):
        """Un seul écran : tout ce qui mérite un coup d'œil avant d'exporter. Double-clic = aller à la période. N'empêche rien."""
        if not self.periods:
            self.msg.config(text="Scanne d'abord un dossier.")
            return
        st = self.book_state()
        L = []
        for i in st['empty']:
            L.append((i, "○ Période %02d VIDE (aucune photo choisie)" % (i + 1)))
        for row in st['rows']:
            if row['p']['uid'] not in self.visited and row['n']:
                L.append((row['i'], "👁 Période %02d jamais parcourue" % (row['i'] + 1)))
            if row['n'] != row['p']['keep'] and row['has']:
                L.append((row['i'], "≠ Période %02d : %d photos choisies pour %d voulues" % (row['i'] + 1, row['n'], row['p']['keep'])))
        for i, m in st['missing']:
            L.append((i, "📅 Période %02d : date qui compte sans photo — %s" % (i + 1, m)))
        for r_, v, mode, i in st['dpi']:
            L.append((i, "⚠ Période %02d : %s trop petite pour l'impression (%d dpi)" % (i + 1, os.path.basename(r_['path']), v)))
        seen = set()
        for i, ra, rb, dd in st['dups']:
            L.append((i, "≈ Période %02d : photos semblables %s / %s" % (i + 1, os.path.basename(ra['path']), os.path.basename(rb['path']))))
        for pa, deg in self.sidew.items():
            if pa not in MANUAL_ROT:
                for row in st['rows']:
                    if any(r['path'] == pa for r in row['chosen']):
                        L.append((row['i'], "↻ Période %02d : %s semble couchée" % (row['i'] + 1, os.path.basename(pa))))
                        break
        w = tk.Toplevel(self)
        w.title("Vérification avant l'export")
        w.geometry("820x520")
        tk.Label(w, text=("✔ Rien à signaler : tu peux exporter." if not L else "%d point(s) à regarder (double-clic = aller à la période) :" % len(L)),
                 font=('Segoe UI', 12, 'bold'), fg='#2e7d32' if not L else '#e65100').pack(anchor='w', padx=10, pady=6)
        fr = tk.Frame(w)
        fr.pack(fill='both', expand=True, padx=10, pady=4)
        lb = tk.Listbox(fr, font=('Segoe UI', 10), activestyle='none')
        sb = tk.Scrollbar(fr, command=lb.yview)
        lb.config(yscrollcommand=sb.set)
        sb.pack(side='right', fill='y')
        lb.pack(side='left', fill='both', expand=True)
        for _i, t in L:
            lb.insert('end', t)

        def go(e=None):
            s_ = lb.curselection()
            if not s_:
                return
            self.show_tab(2)
            self.cur = L[s_[0]][0]
            self.refresh_plist()
            self.plist_map_select(self.cur)
            self.reload_period()
        lb.bind('<Double-Button-1>', go)
        tk.Button(w, text="Fermer", command=w.destroy).pack(pady=6)

    def scan_sideways_all(self):
        """Cherche, dans TOUTES les photos choisies du livre, celles qui semblent couchées (détection des visages),
        puis les affiche ensemble : un clic pour les redresser. Sans visage, une photo ne peut pas être repérée."""
        if not self.periods:
            return
        paths = []
        for i, p in self.active_periods():
            paths += [r['path'] for r in self.ordered_records(p, self.selections.get(p['uid'], set()) or self.auto_pick(p))]
        paths = list(dict.fromkeys(paths))
        if not paths:
            self.lbl_load.config(text="Aucune photo choisie à examiner.")
            return
        q = queue.Queue()

        def work():
            for n, pa in enumerate(paths, 1):
                if pa not in self.sidew_cache:
                    try:
                        with Image.open(pa) as im_:
                            try:
                                im_.draft('RGB', (700, 700))
                            except Exception:
                                pass
                            self.sidew_cache[pa] = detect_upright_deg(ImageOps.exif_transpose(im_).convert('RGB'))
                    except Exception:
                        self.sidew_cache[pa] = 0
                if n % 10 == 0:
                    q.put(('p', n))
            q.put(('done', None))
        threading.Thread(target=work, daemon=True).start()

        def poll():
            try:
                while True:
                    m = q.get_nowait()
                    if m[0] == 'p':
                        self.lbl_load.config(text="🔍 Recherche des photos couchées : %d / %d" % (m[1], len(paths)))
                    else:
                        self._show_sideways(paths)
                        return
            except queue.Empty:
                pass
            self.after(200, poll)
        poll()

    def _show_sideways(self, paths):
        bad = [pa for pa in paths if self.sidew_cache.get(pa) and pa not in MANUAL_ROT]
        for pa in bad:
            self.sidew[pa] = self.sidew_cache[pa]
        self.lbl_load.config(text="🔍 %d photo(s) semblent couchées sur %d examinées." % (len(bad), len(paths)))
        w = tk.Toplevel(self)
        w.title("Photos qui semblent couchées")
        w.geometry("1100x700")
        tk.Label(w, text=("%d photo(s) semblent couchées (sur %d choisies). Clique sur « Redresser » (rotation proposée), ou tourne à la main."
                          % (len(bad), len(paths))) if bad else "Aucune photo avec visage n'est couchée. (Les photos sans visage ne peuvent pas être repérées.)",
                 font=('Segoe UI', 11, 'bold'), fg='#e65100' if bad else '#2e7d32').pack(anchor='w', padx=8, pady=6)
        if not bad:
            return
        top = tk.Frame(w)
        top.pack(fill='x', padx=8)
        cv_ = tk.Canvas(w, bg='#2b2b2b')
        sb = tk.Scrollbar(w, command=cv_.yview)
        cv_.config(yscrollcommand=sb.set)
        sb.pack(side='right', fill='y')
        cv_.pack(side='left', fill='both', expand=True)
        fr = tk.Frame(cv_, bg='#2b2b2b')
        cv_.create_window((0, 0), window=fr, anchor='nw')
        fr.bind('<Configure>', lambda e: cv_.config(scrollregion=cv_.bbox('all')))
        cv_.bind_all('<MouseWheel>', lambda e: cv_.yview_scroll(int(-e.delta / 120) * 2, 'units'))
        thumbs = {}
        labs = {}

        def refresh(pa):
            try:
                ph = ImageTk.PhotoImage(make_thumb(pa, (200, 150)))
                thumbs[pa] = ph
                labs[pa].config(image=ph)
            except Exception:
                pass

        def apply(pa, d):
            self.rotate_photo(pa, -90 if d == 270 else d)
            w.after(500, lambda: refresh(pa))

        def apply_all():
            for pa in bad:
                apply(pa, self.sidew_cache[pa])
        tk.Button(top, text="Redresser TOUTES (rotation proposée)", bg='#2e7d32', fg='white', font=('Segoe UI', 10, 'bold'),
                  command=apply_all).pack(side='left')
        cols = 5
        for n, pa in enumerate(bad):
            c = tk.Frame(fr, bg='#2b2b2b')
            c.grid(row=n // cols, column=n % cols, padx=4, pady=4)
            lb = tk.Label(c, bg='#2b2b2b')
            lb.pack()
            labs[pa] = lb
            refresh(pa)
            tk.Label(c, text=os.path.basename(pa)[-24:], fg='#cccccc', bg='#2b2b2b', font=('Segoe UI', 7)).pack()
            bf = tk.Frame(c, bg='#2b2b2b')
            bf.pack()
            d0 = self.sidew_cache[pa]
            tk.Button(bf, text="Redresser (%s)" % {90: '⟳ 90°', 180: '180°', 270: '⟲ 90°'}.get(d0, d0),
                      command=lambda pa=pa, d=d0: apply(pa, d)).pack(side='left')
            tk.Button(bf, text="⟲", command=lambda pa=pa: apply(pa, 270)).pack(side='left')
            tk.Button(bf, text="⟳", command=lambda pa=pa: apply(pa, 90)).pack(side='left')

    def merge_prev(self):
        """Fusionne la période courante avec la période active précédente (utile pour les périodes presque vides)."""
        if self.cur is None:
            return
        act = [i for i, p in self.active_periods()]
        if self.cur not in act or act.index(self.cur) == 0:
            self.lbl_load.config(text="Pas de période précédente à fusionner.")
            return
        prev = self.periods[act[act.index(self.cur) - 1]]
        cur = self.periods[self.cur]
        prev['photos'] = sorted(prev['photos'] + cur['photos'], key=lambda r: r['dt'])
        prev['start'], prev['end'] = prev['photos'][0]['dt'].date(), prev['photos'][-1]['dt'].date()
        prev['keep'] = prev['keep'] + cur['keep']
        sel = set(self.selections.get(prev['uid'], ())) | set(self.selections.get(cur['uid'], ()))
        if sel or prev['uid'] in self.selections or cur['uid'] in self.selections:
            self.selections[prev['uid']] = sel
        self.selections.pop(cur['uid'], None)
        cur['excluded'] = True
        self.jlog("Périodes fusionnées : %s + %s" % (period_label(prev), period_dates_text(cur)))
        self.hint_cache.pop(prev['uid'], None)
        self.auto_cache.clear()
        self.cur = self.periods.index(prev)
        self.refresh_plist()
        self.plist_map_select(self.cur)
        self.reload_period()
        self.update_counter()
        self.lbl_load.config(text="↔ Période fusionnée avec la précédente (%d photos)." % len(prev['photos']))

    def plist_map_select(self, idx):
        if idx in getattr(self, 'plist_map', []):
            j = self.plist_map.index(idx)
            self.plist.selection_clear(0, 'end')
            self.plist.selection_set(j)
            self.plist.see(j)

    def clear_sel(self):
        if self.cur is None:
            return
        p = self.periods[self.cur]
        _old = set(self.selections.get(p['uid'], ()))
        self.jlog("Période vidée (%d photos)" % len(_old), lambda u=p['uid'], o=_old: (self.selections.__setitem__(u, set(o)), self.reload_period()))
        self.selections[p['uid']] = set()
        for path in list(self.t3_widgets):
            self.restyle(path)
        self.update_sel_label()

    def clear_all(self):
        """Désélectionne les photos de TOUTES les périodes (les étoiles et les photos clés restent)."""
        if not self.periods:
            return
        n = sum(len(v) for v in self.selections.values())
        if not messagebox.askyesno("Vider toute l'année",
                                   "Désélectionner les %d photos choisies dans toutes les périodes ?\n"
                                   "(Aucune photo n'est supprimée de ton disque ; les étoiles restent.)" % n):
            return
        for p in self.periods:
            self.selections[p['uid']] = set()
        for path in list(self.t3_widgets):
            self.restyle(path)
        if self.cur is not None:
            self.update_sel_label()
        self.refresh_plist()
        self.update_counter()
        self.msg.config(text="Toutes les sélections ont été vidées (%d photos). « Choix auto » ou un clic pour recommencer." % n)

    def auto_this(self):
        if self.cur is None:
            return
        p = self.periods[self.cur]
        self.selections.pop(p['uid'], None)
        self.reload_period()

    def big_view(self, path):
        """Grande vue : ← → pour passer à la photo voisine, espace = garder/écarter, 1-2-3 étoiles, K clé, G/D/X tourner, Échap = fermer."""
        w = tk.Toplevel(self)
        w.title(os.path.basename(path))
        st = {'path': path}
        lb = tk.Label(w)
        lb.pack()
        info = tk.Label(w, font=('Segoe UI', 11, 'bold'))
        info.pack(fill='x')
        tk.Label(w, text="← → photo voisine   |   espace garder/écarter   |   1 2 3 étoiles   |   K clé   |   G D X tourner   |   Échap fermer",
                 fg='#555555').pack()

        def show():
            pa = st['path']
            try:
                with Image.open(pa) as im:
                    try:
                        im.draft('RGB', (1800, 1400))
                    except Exception:
                        pass
                    im = upright(im, pa).convert('RGB')
                    im.thumbnail((1100, 700))
            except Exception:
                return
            ph = ImageTk.PhotoImage(im)
            lb.config(image=ph)
            lb.image = ph
            w.title(os.path.basename(pa))
            sel = self.selections.get(self.periods[self.cur]['uid'], ()) if self.cur is not None else ()
            r = self.rec_by_path.get(pa)
            info.config(text="%s    %s    %s" % ('✔ GARDÉE' if pa in sel else '✘ écartée', r['dt'].strftime('%d/%m %H:%M') if r else '',
                                                 '✦' * self.stars.get(pa, 0)), fg='#2e7d32' if pa in sel else '#c62828')

        def move(d):
            o = getattr(self, 'cand_order', [])
            if st['path'] in o:
                i = max(0, min(len(o) - 1, o.index(st['path']) + d))
                st['path'] = o[i]
                self.set_focus(st['path']) if hasattr(self, 'set_focus') else None
                show()

        def act(fn):
            fn(st['path'])
            show()
        w.bind('<Left>', lambda e: move(-1))
        w.bind('<Right>', lambda e: move(1))
        w.bind('<space>', lambda e: act(self.toggle_photo))
        for k_ in '0123':
            w.bind(k_, lambda e, n=int(k_): act(lambda pa: self.set_stars(pa, n)))
        w.bind('k', lambda e: act(self.toggle_key))
        for k_, d_ in (('g', -90), ('d', 90), ('x', 180)):
            w.bind(k_, lambda e, dd=d_: (self.rotate_photo(st['path'], dd), w.after(400, show)))
        w.bind('<Escape>', lambda e: w.destroy())
        lb.bind('<Button-1>', lambda e: w.destroy())
        w.focus_force()
        show()

    # ================================================================ EXPORT
    def do_export(self):
        if not self.periods:
            self.msg.config(text="Rien à exporter : scanne et analyse d'abord.")
            return
        out = self.v_out.get().strip() or os.path.join(self.v_root.get().strip() or '.', "LIVRE_ANNEE")
        self.v_out.set(out)

        def gf(v, d):
            try:
                return float(v.get())
            except Exception:
                return d
        opt = {'copy': self.v_copy.get(), 'archive': self.v_archive.get(), 'uniform': self.v_uniform.get(), 'ratio': RATIOS.get(self.v_ratio.get(), 1.5),
               'long': max(500, int(self.v_long.get() or 4200)), 'pdf': self.v_pdf.get(),
               'chap': self.v_chap.get(), 'legend': self.v_legend.get(), 'sharp': self.v_sharp.get(),
               'open': self.v_open.get(), 'json': self.v_json.get(), 'expo': self.v_expo.get(),
               'insta': self.v_insta.get(), 'vente': self.v_vente.get(), 'film': self.v_film.get(),
               'filmsec': max(0.5, gf(self.v_filmsec, 3.0)), 'music': self.v_music.get().strip(),
               'fixdpi': self.v_fixdpi.get(), 'resto': self.v_resto.get(), 'resto_ia': self.v_resto_ia.get(), 'ia_min': max(1, int(gf(self.v_ia_min, 4))), 'dpi': max(100, int(gf(self.v_dpi, 300))),
               'cover': self.v_cover.get(), 'booktitle': self.v_booktitle.get().strip(),
               'dedup': self.v_autodedup.get(), 'best': self.v_best.get(), 'bestn': max(1, int(gf(self.v_bestn, 10))),
               'dates': self.dates_list(), 'prev': self.prev_stats}
        periods = [(i, p) for i, p in enumerate(self.periods) if not p['excluded']]

        def func(prog, stop):
            return self.export_work(out, opt, periods, prog, stop)

        self.run_job(func, lambda r: (save_rot_cache(), self.refresh_plist(), self.update_counter()))

    def export_work(self, out, opt, periods, prog, stop):
        os.makedirs(out, exist_ok=True)
        if opt.get('archive') and os.path.exists(os.path.join(out, 'projet_livre.json')):
            # réexport : l'ancien résultat est MIS DE CÔTÉ (jamais supprimé) pour ne pas mélanger anciennes et nouvelles photos
            ts_ = time.strftime('%Y%m%d_%H%M%S')
            arch_ = os.path.join(out, '_ANCIENNES_VERSIONS', ts_)
            moved_ = 0
            chap_dirs_ = set()
            try:
                for ch_ in load_json(os.path.join(out, 'LIVRE_PHOTO_PRO_structure.json'), {}).get('chapters', []):
                    for ph_ in ch_.get('photos', []):
                        chap_dirs_.add(os.path.basename(os.path.dirname(ph_.get('file', ''))))
            except Exception:
                pass
            for nm_ in sorted(os.listdir(out)):
                full_ = os.path.join(out, nm_)
                ours_ = ((os.path.isdir(full_) and (nm_ in chap_dirs_ or nm_ in ('EXPO', 'INSTAGRAM', 'A_VENDRE', 'BEST_OF')))
                         or (os.path.isfile(full_) and (re.match(r'^(LIVRE_APERCU_.*\.pdf|FILM_ANNEE_.*\.mp4)$', nm_)
                                                          or nm_ in ('LEGENDES.txt', 'TITRES.txt', 'LIVRE_PHOTO_PRO_structure.json'))))
                if ours_:
                    os.makedirs(arch_, exist_ok=True)
                    try:
                        shutil.move(full_, os.path.join(arch_, nm_))
                        moved_ += 1
                    except Exception:
                        pass
            try:
                shutil.copy2(os.path.join(out, 'projet_livre.json'), os.path.join(arch_, 'projet_livre.json'))
            except Exception:
                pass
        dates = opt['dates']
        if self.v_autopoet.get():
            self.fill_poetic()

        def sc(path):
            if path not in self.scores:
                self.scores[path] = score_photo(path)
            return self.scores[path]

        # 1) choix automatique des périodes sans choix manuel (jours qui comptent garantis)
        todo = [(i, p) for i, p in periods if p['uid'] not in self.selections]
        nb = sum(len(p['photos']) for i, p in todo)
        c = 0
        for n_t, (i, p) in enumerate(todo, 1):
            if stop.is_set():
                return {'summary': "Arrêté pendant le choix automatique."}
            if opt.get('sharp'):
                for r in p['photos']:
                    sc(r['path'])
                    c += 1
                    if c % 8 == 0:
                        prog(8.0 * c / max(1, nb), "Choix automatique (netteté) : %d / %d" % (c, nb))
                sel = priority_pick(p, p['keep'], self.stars, dates, sc)
            else:
                prog(8.0 * n_t / max(1, len(todo)), "Choix automatique : période %d / %d" % (n_t, len(todo)))
                sel = priority_pick(p, p['keep'], self.stars, dates)
            self.selections[p['uid']] = sel
        if self.v_dup.get():
            for i_, p_ in periods:
                for r_ in self.ordered_records(p_, self.selections.get(p_['uid'], ())):
                    if r_['path'] not in self.dh and not stop.is_set():
                        try:
                            self.dh[r_['path']] = dhash(make_thumb(r_['path'], (96, 72)))
                        except Exception:
                            pass
        _dd_n = 0
        if opt.get('dedup') and self.v_dup.get():
            _dd_n, _u = self.dedup_all()
        st = self.book_state()
        stats = self.compute_stats(st)
        rows = {r['i']: r for r in st['rows']}
        total = max(1, st['total'])
        done = 0
        pdf = None
        n_files, n_pages, errors, n_per = 0, 0, [], 0
        chapters = []
        film_items = []
        fixlog = []
        resto_notes = []
        src_of = {}
        year = stats['year']
        # PRÉPARATION : toute photo qui sortira (livre, EXPO, A_VENDRE, best-of) et qui est trop petite pour son
        # emplacement est remise à la bonne résolution UNE fois ; toutes les sorties utilisent ensuite cette version.
        if opt.get('fixdpi'):
            need_mode = {}
            for row_ in st['rows']:
                for mode_, its_ in row_['pages']:
                    for r_ in its_:
                        need_mode[r_['path']] = mode_
                if row_['keypage'] and row_['key']:
                    need_mode[row_['key']] = 'full'
            recs_by = {r_['path']: r_ for p_ in self.periods for r_ in p_['photos']}
            for letter_, flag_ in (('E', opt['expo']), ('V', opt['vente'])):
                if flag_:
                    for pa_, fl_ in self.flags.items():
                        if letter_ in fl_ and pa_ in recs_by and pa_ not in need_mode:
                            need_mode[pa_] = 'single'
            if opt.get('resto'):
                _rm = load_resto()
                if _rm is not None:
                    try:
                        _rm.IA_DELAI = int(opt.get('ia_min', 4)) * 60       # au-delà : l'IA est abandonnée pour le reste du lot
                        _rm._IA_OFF[0] = False
                    except Exception:
                        pass
            todo_ = [(pa_, m_) for pa_, m_ in need_mode.items() if pa_ in recs_by and est_dpi(recs_by[pa_], m_) < opt['dpi']]
            prep_dir = os.path.join(out, "PHOTOS_REMISES_A_RESOLUTION")
            prep_cache = load_json(os.path.join(prep_dir, 'cache.json'), {})
            for n_, (pa_, m_) in enumerate(todo_, 1):
                if stop.is_set():
                    break
                _ia_on = bool(opt.get('resto') and opt.get('resto_ia', True) and resto_ia_ready(load_resto())
                              and not (load_resto() and load_resto()._IA_OFF[0]))
                _t0 = time.time()
                prog(3 + 9.0 * (n_ - 1) / max(1, len(todo_)),
                     "Remise à la bonne résolution : photo %d / %d%s" % (
                         n_, len(todo_), " — IA en cours (jusqu'à %d min par photo, patience : la barre avance photo par photo)" % opt.get('ia_min', 4) if _ia_on else ""))
                try:
                    try:
                        ck_ = hashlib.sha1(("%s|%s|%s|%s|%s|%s|%s" % (pa_, os.path.getsize(pa_), int(os.path.getmtime(pa_)), m_, opt['dpi'],
                                                                      (bool(opt.get('resto')), bool(opt.get('resto_ia'))),
                                                                      (MANUAL_ROT.get(pa_, 0), bool(AUTOROT[0])))).encode()).hexdigest()[:10]
                    except Exception:
                        ck_ = None
                    dest_ = os.path.join(prep_dir, "%s_%s.jpg" % (safe_name(os.path.splitext(os.path.basename(pa_))[0], 40), ck_))
                    hit_ = prep_cache.get(ck_) if ck_ else None
                    if hit_ and os.path.exists(dest_):          # déjà agrandie lors d'un export précédent : on la réutilise (pas de nouvelle attente IA)
                        src_of[pa_] = dest_
                        fixlog.append((recs_by[pa_], hit_['before'], hit_['after'], hit_['f']))
                        if opt.get('resto'):
                            resto_notes.append((os.path.basename(pa_), hit_.get('note', '') + " (déjà faite, réutilisée)"))
                        prog(3 + 9.0 * n_ / max(1, len(todo_)), "Photo %d / %d : déjà agrandie, réutilisée" % (n_, len(todo_)))
                        continue
                    note_ = ""
                    big_, _ex = render_photo(pa_, 1.5, 0, False)
                    before_ = est_dpi(recs_by[pa_], m_)
                    if opt.get('resto'):
                        if _ia_on:
                            self.jobq.put(('wait', "⏳ IA photo %d/%d" % (n_, len(todo_)), time.time(), int(opt.get('ia_min', 4)) * 60))
                        try:
                            big_, f_, note_ = resto_resolution(big_, m_, opt['dpi'], opt.get('resto_ia', True))
                        finally:
                            self.jobq.put(('waitoff',))
                        resto_notes.append((os.path.basename(pa_), note_ or "?"))
                        _off = load_resto() is not None and load_resto()._IA_OFF[0]
                        prog(3 + 9.0 * n_ / max(1, len(todo_)),
                             "Photo %d / %d terminée en %d s — %s" % (
                                 n_, len(todo_), time.time() - _t0,
                                 "⚠ IA ABANDONNÉE (trop lente ou indisponible) : la suite est faite en classique" if _off
                                 else ("IA utilisée" if (note_ or "").startswith("IA") else "traitement classique")))
                    else:
                        big_, f_ = fix_resolution(big_, m_, opt['dpi'])
                    if f_ > 1.0:
                        os.makedirs(prep_dir, exist_ok=True)
                        big_.save(dest_, 'JPEG', quality=95, subsampling=0)
                        src_of[pa_] = dest_
                        after_ = big_.width / (place_width_cm(big_.width / float(big_.height), m_) / 2.54)
                        fixlog.append((recs_by[pa_], before_, after_, f_))
                        if ck_:
                            prep_cache[ck_] = {'before': before_, 'after': after_, 'f': f_, 'note': note_}
                            save_json(os.path.join(prep_dir, 'cache.json'), prep_cache)
                except Exception as e:
                    errors.append("%s : remise à la résolution impossible (%s)" % (os.path.basename(pa_), e))
        if opt['pdf']:
            pdf = MiniPDF(os.path.join(out, "LIVRE_APERCU_%s.pdf" % dt.date.today().strftime('%Y%m%d')))

        def add_page(pg, q=85):
            nonlocal n_pages
            pdf.add_jpeg(jpeg_bytes(pg, q), pg.width, pg.height)
            n_pages += 1

        try:
            if pdf and opt.get('cover'):
                _chosen_all = [r_['path'] for row_ in rows.values() for r_ in row_['chosen']]
                _kp = next((pa_ for pa_, v_ in sorted(self.stars.items(), key=lambda x: -x[1]) if v_ >= 3 and pa_ in _chosen_all), None)
                if not _kp:
                    _kp = next((row_['key'] for row_ in rows.values() if row_.get('key')), None) or (_chosen_all[0] if _chosen_all else None)
                add_page(cover_page(opt.get('booktitle') or "L'année", year, _kp))
            # 2) pages d'ouverture : l'année en un coup d'œil
            if pdf and opt['open']:
                act = [p for _i, p in periods]
                counts = Counter(r['dt'].date() for p in act for r in p['photos'])
                add_page(calendar_page(year, counts, "%d — les jours où j'ai photographié" % year))
                places = len({chap_place(p) for p in act if chap_place(p)}) or len(
                    {(round(r['gps'][0] * 2), round(r['gps'][1] * 2)) for p in act for r in p['photos'] if r.get('gps')})
                items = [(stats['personal'], "photos prises"), (stats['active_days'], "jours de photo"),
                         (stats['periods'], "périodes d'activité"), (stats['kept'], "photos dans ce livre"),
                         (stats['pages'], "pages"), (places, "lieux")]
                lines = compare_lines(stats, opt['prev']) if opt.get('prev') else []
                add_page(stats_page("%d en chiffres" % year, items, lines))
                pts = [r['gps'] for p in act for r in p['photos'] if r.get('gps')]
                labels = []
                for p in act:
                    g = median_gps(p['photos'])
                    if g and chap_place(p):
                        labels.append((g[0], g[1], chap_place(p)))
                mp = map_page("%d — les lieux" % year, pts, labels)
                if mp is not None:
                    add_page(mp)
            for i, p in periods:
                if stop.is_set():
                    break
                row = rows.get(i)
                if not row or not row['chosen']:
                    continue
                chosen, key = row['chosen'], row['key']
                n_per += 1
                title = chap_title(p) if (p.get('title') or p.get('place')) else ''
                _per = safe_name(period_label(p), 30)               # mois + année : « Février_2025 »
                _tit = safe_name(title, 30) if title else ''
                if _tit and _tit.lower() == _per.lower():
                    _tit = ''
                folder = os.path.join(out, "%02d_%s%s" % (i + 1, _per, ('_' + _tit) if _tit else ''))
                if opt['copy']:
                    os.makedirs(folder, exist_ok=True)
                pil_of, dest_of = {}, {}
                mode_of = {}
                for mode_, its_ in row['pages']:
                    for r_ in its_:
                        mode_of[r_['path']] = mode_
                if row['keypage'] and key:
                    mode_of[key] = 'full'
                for k, r in enumerate(chosen, 1):
                    if stop.is_set():
                        break
                    stem = safe_name(os.path.splitext(os.path.basename(r['path']))[0], 40)
                    pil = None
                    try:
                        if opt['uniform']:
                            pil, ex = render_photo(src_of.get(r['path'], r['path']), opt['ratio'], opt['long'], True)
                            if opt.get('fixdpi'):
                                pil, _f = fix_resolution(pil, mode_of.get(r['path'], 'single'), opt['dpi'])
                            if opt['copy']:
                                dest = os.path.join(folder, "%02d_%03d_%s.jpg" % (i + 1, k, stem))
                                try:
                                    ex[274] = 1
                                    pil.save(dest, 'JPEG', quality=95, subsampling=0, exif=ex.tobytes())
                                except Exception:
                                    pil.save(dest, 'JPEG', quality=95, subsampling=0)
                                dest_of[r['path']] = dest
                                n_files += 1
                        else:
                            if opt['copy']:
                                sp_ = src_of.get(r['path'], r['path'])
                                ext = os.path.splitext(sp_)[1]
                                dest = os.path.join(folder, "%02d_%03d_%s%s" % (i + 1, k, stem, ext))
                                shutil.copy2(sp_, dest)
                                dest_of[r['path']] = dest
                                n_files += 1
                            if pdf:
                                pil, _ex = render_photo(r['path'], 1.5, 2000, False)
                        if pdf and pil is not None:
                            small = pil.copy()
                            small.thumbnail((2400, 2400))
                            pil_of[r['path']] = small
                    except Exception as e:
                        errors.append("%s : %s" % (os.path.basename(r['path']), e))
                    done += 1
                    prog(8.0 + 62.0 * done / total, "Période %02d — photo %d / %d" % (i + 1, k, len(chosen)))
                cap_place = (chap_place(p) + ' · ') if chap_place(p) else ''
                if pdf:
                    if opt['chap']:
                        if row['keypage'] and key in pil_of:
                            add_page(chapter_page_photo(p, pil_of[key]), 88)
                        else:
                            add_page(chapter_page(p, len(chosen)), 88)
                    for mode, its in row['pages']:
                        its = [r for r in its if r['path'] in pil_of]
                        if not its:
                            continue
                        if mode == 'full':
                            add_page(full_page(pil_of[its[0]['path']]), 88)
                        else:
                            add_page(photo_page([(pil_of[r['path']], r['dt'], cap_place + fdate(r['dt'].date()))
                                                 for r in its], opt['legend']))
                # ordre « livre » : photo clé d'abord
                book_order = ([r for r in chosen if r['path'] == key] + [r for r in chosen if r['path'] != key]) if key else chosen
                chapters.append({'number': i + 1, 'title': chap_title(p), 'subtitle': p.get('subtitle', ''), 'text': p.get('text', ''),
                                 'place': chap_place(p), 'importance': p.get('imp', 2), 'dates': period_dates_text(p),
                                 'start': str(p['start']), 'end': str(p['end']), 'key_photo': dest_of.get(key, key) if key else None,
                                 'photos': [{'order': n + 1, 'file': dest_of.get(r['path'], r['path']), 'original': r['path'],
                                             'date': r['dt'].strftime('%Y-%m-%d %H:%M'),
                                             'caption': (cap_place + fdate(r['dt'].date())),
                                             'stars': self.stars.get(r['path'], 0),
                                             'orientation': 'portrait' if is_port(r) else 'paysage',
                                             'phone': bool(r.get('phone'))} for n, r in enumerate(book_order)]})
                film_items.append(('title', chap_title(p), p.get('subtitle') or period_dates_text(p)))
                film_items += [('photo', r['path']) for r in book_order]
        finally:
            if pdf:
                if opt.get('cover') and not stop.is_set():
                    try:
                        add_page(back_cover_page(year))
                    except Exception:
                        pass
                pdf.close()
        if pdf:
            prog(72, "✔ PDF terminé (%d pages) : %s" % (n_pages, os.path.basename(pdf.f.name)))
        notes = []
        if _dd_n:
            notes.append("%d doublon(s) retiré(s) automatiquement du livre" % _dd_n)
        # 3) dossiers EXPO / INSTAGRAM / A_VENDRE
        try:
            for letter, name, flag in (('E', 'EXPO', opt['expo']), ('I', 'INSTAGRAM', opt['insta']), ('V', 'A_VENDRE', opt['vente'])):
                paths = [pa for pa, fl in self.flags.items() if letter in fl and os.path.isfile(pa)]
                if not flag or not paths or stop.is_set():
                    continue
                d = os.path.join(out, name)
                os.makedirs(d, exist_ok=True)
                for n, pa in enumerate(sorted(paths), 1):
                    stem = safe_name(os.path.splitext(os.path.basename(pa))[0], 40)
                    try:
                        if letter == 'I':
                            with Image.open(pa) as im:
                                try:
                                    im.draft('RGB', (3000, 3000))
                                except Exception:
                                    pass
                                im = upright(im, pa).convert('RGB')
                                im.thumbnail((1350, 1350), Image.LANCZOS)
                                im.save(os.path.join(d, "%03d_%s.jpg" % (n, stem)), 'JPEG', quality=92)
                        else:
                            sp_ = src_of.get(pa, pa)
                            shutil.copy2(sp_, os.path.join(d, "%03d_%s%s" % (n, stem, os.path.splitext(sp_)[1])))
                    except Exception as e:
                        errors.append("%s : %s" % (os.path.basename(pa), e))
                if letter == 'I':
                    try:
                        own_ = {r_['path']: p_ for p_ in self.periods for r_ in p_['photos']}
                        rc_ = {r_['path']: r_ for p_ in self.periods for r_ in p_['photos']}
                        lines_ = []
                        for n, pa in enumerate(sorted(paths), 1):
                            p_ = own_.get(pa)
                            plc = chap_place(p_) if p_ else ''
                            r_ = rc_.get(pa)
                            tags = ['#photographie', '#voyage', '#photographe', '#jmdargere']
                            for w_ in re.findall(r'[A-Za-zÀ-ÿ]{4,}', plc):
                                tags.append('#' + re.sub(r'[^a-z]', '', w_.lower().translate(str.maketrans('àâäéèêëîïôöùûüç', 'aaaeeeeiioouuuc'))))
                            lines_.append("%03d  %s\n%s%s\n%s\n" % (n, os.path.basename(pa),
                                          plc + (' — ' if plc and r_ else ''), fdate(r_['dt'].date()) if r_ else '',
                                          '📸 @jean_michel_dargere  ' + ' '.join(dict.fromkeys(tags))))
                        with open(os.path.join(d, 'LEGENDES_INSTAGRAM.txt'), 'w', encoding='utf-8-sig') as f_:
                            f_.write("\n".join(lines_))
                    except Exception as e_:
                        errors.append("Légendes Instagram : %s" % e_)
                notes.append("Dossier %s : %d photos" % (name, len(paths)))
        except Exception as e:
            errors.append("Dossiers expo/insta/vente : %s" % e)
        # best-of de l'année
        if opt.get('best') and st['rows'] and not stop.is_set():
            try:
                prog(86, "Best-of de l'année…")
                picks = best_pick(st['rows'], self.stars, self.flags, self.get_hints, opt['bestn'])
                bd = os.path.join(out, "BEST_OF")
                os.makedirs(bd, exist_ok=True)
                sheet, bpdf = [], MiniPDF(os.path.join(bd, "BEST_OF_%d.pdf" % year))
                try:
                    intro = stats_page("Best-of %d" % year, [(len(picks), "photos"), (stats['periods'], "périodes"),
                                                             (stats['active_days'], "jours de photo")], [])
                    bpdf.add_jpeg(jpeg_bytes(intro, 88), intro.width, intro.height)
                    for k, (r, row) in enumerate(picks, 1):
                        pil, _ex = render_photo(src_of.get(r['path'], r['path']), 1.5, 3000, False)
                        stem = safe_name(os.path.splitext(os.path.basename(r['path']))[0], 40)
                        pil.save(os.path.join(bd, "%02d_%s.jpg" % (k, stem)), 'JPEG', quality=93)
                        pl = chap_place(row['p'])
                        cap = (pl + ' · ' if pl else '') + fdate(r['dt'].date())
                        small = pil.copy()
                        small.thumbnail((1800, 1800))
                        pg = photo_page([(small, r['dt'], cap)], True)
                        bpdf.add_jpeg(jpeg_bytes(pg, 88), pg.width, pg.height)
                        sheet.append((small, cap))
                finally:
                    bpdf.close()
                contact_sheet(sheet, "Best-of %d" % year).save(os.path.join(bd, "PLANCHE_BEST_OF_%d.jpg" % year), 'JPEG', quality=90)
                notes.append("Best-of : %d photos dans BEST_OF (dossier, planche, PDF)" % len(picks))
            except Exception as e:
                errors.append("Best-of : %s" % e)
        prog(88, "Structure du livre…")
        # titres / sous-titres / petits textes de chapitre, lus par LIVRE PHOTO PRO (TITRES.txt)
        if chapters:
            try:
                with open(os.path.join(out, "TITRES.txt"), 'w', encoding='utf-8-sig') as fh:
                    fh.write("# numéro ; titre ; sous-titre ; petit texte  (lu par LIVRE PHOTO PRO)\n")
                    for ch in chapters:
                        fh.write("%d ; %s ; %s ; %s\n" % (ch['number'], ch['title'].replace(';', ','), ch['subtitle'].replace(';', ','),
                                                         ch['text'].replace(';', ',').replace('\n', ' ')))
                notes.append("Titres de chapitres : TITRES.txt")
            except Exception as e:
                errors.append("TITRES.txt : %s" % e)
        # légendes lisibles directement par LIVRE PHOTO PRO (LEGENDES.txt : « fichier ; légende »)
        if opt['copy'] and chapters:
            try:
                with open(os.path.join(out, "LEGENDES.txt"), 'w', encoding='utf-8-sig') as fh:
                    fh.write("# nom du fichier ; légende  (lu par LIVRE PHOTO PRO)\n")
                    for ch in chapters:
                        for ph in ch['photos']:
                            if ph['file'] != ph['original']:
                                fh.write("%s ; %s\n" % (os.path.basename(ph['file']), ph['caption']))
                notes.append("Légendes pour LIVRE PHOTO PRO : LEGENDES.txt")
            except Exception as e:
                errors.append("LEGENDES.txt : %s" % e)
        # 4) structure pour LIVRE PHOTO PRO + projet
        if opt['json'] and chapters:
            try:
                act_ = [p_ for _i_, p_ in periods]
                cal_ = Counter(r_['dt'].date().isoformat() for p_ in act_ for r_ in p_['photos'])
                pts_ = sorted({(round(r_['gps'][0], 3), round(r_['gps'][1], 3)) for p_ in act_ for r_ in p_['photos'] if r_.get('gps')})
                lab_ = []
                for p_ in act_:
                    g_ = median_gps(p_['photos'])
                    if g_ and chap_place(p_):
                        lab_.append((g_[0], g_[1], chap_place(p_)))
                places_ = len({chap_place(p_) for p_ in act_ if chap_place(p_)}) or len(
                    {(round(a_[0] * 2), round(a_[1] * 2)) for a_ in pts_})
                save_json(os.path.join(out, "LIVRE_PHOTO_PRO_structure.json"),
                          {'format': 'LIVRE_ANNEE_PRO/1', 'year': year, 'page_cm': list(PAGE_CM), 'stats': stats,
                           'opening_pages': ['calendrier', 'chiffres', 'carte'] if opt['open'] else [],
                           'calendar': dict(cal_), 'map_points': pts_, 'map_labels': lab_, 'places': places_,
                           'chapters': chapters})
                notes.append("Structure du livre : LIVRE_PHOTO_PRO_structure.json")
            except Exception as e:
                errors.append("Structure JSON : %s" % e)
        try:
            self.write_project(os.path.join(out, "projet_livre.json"))
        except Exception:
            pass
        # 5) film de l'année
        if opt['film'] and film_items and not stop.is_set():
            try:
                film_items = [('title', "L'année %d" % year, "%d photos" % stats['kept'])] + film_items + [('title', "Fin", str(year))]
                res_f = make_film(film_items, os.path.join(out, "FILM_ANNEE_%d.mp4" % year), opt['filmsec'], opt['music'],
                                  lambda pc, m: prog(89 + 10.0 * pc / 100.0, m), stop)
                if res_f:
                    notes.append("Film : FILM_ANNEE_%d.mp4" % year)
            except ImportError:
                notes.append("Film non créé : installer OpenCV (pip install opencv-python)")
            except Exception as e:
                notes.append("Film non créé : %s" % e)
        S = ["Dossier de sortie : %s" % out, "Périodes exportées : %d" % n_per,
             "Photos copiées : %d" % n_files, "Pages du PDF d'aperçu : %d" % n_pages] + notes
        if st.get('empty'):
            S += ["", "○ %d période(s) sans aucune photo (absentes du livre) : %s" % (
                len(st['empty']), ", ".join("%02d" % (i + 1) for i in st['empty'][:20]))]
        if st['missing']:
            S += ["", "📅 Dates qui comptent sans photo : " + ", ".join(m for _i, m in st['missing'])]
        if opt.get('resto'):
            if not resto_notes:
                S += ['', "🛠 RESTAURATION PHOTOS PRO : aucune photo n'avait besoin d'être agrandie."]
            else:
                n_ia = sum(1 for _n, t in resto_notes if t.startswith('IA'))
                S += ['', "🛠 RESTAURATION PHOTOS PRO : %d photo(s) traitées, dont %d avec l'IA et %d en classique." % (len(resto_notes), n_ia, len(resto_notes) - n_ia)]
                if n_ia == 0:
                    S += ["     ⚠ l'IA n'a servi sur aucune photo (moteur non installé, photo > 7,5 millions de pixels, ou IA désactivée) — voir le détail ci-dessous."]
                S += ["     %s : %s" % (n, t[:110]) for n, t in resto_notes[:6]]
                try:
                    with open(os.path.join(out, "PHOTOS_REMISES_A_RESOLUTION", "RESTAURATION_DETAIL.txt"), 'w', encoding='utf-8') as lf_:
                        lf_.write("\n".join("%s ; %s" % x for x in resto_notes))
                except Exception:
                    pass
        if opt.get('fixdpi') and fixlog:
            gros = [x for x in fixlog if x[3] > 2.0]
            S += ["", "🔧 %d photo(s) trop petites remises à la bonne résolution (%d dpi) AVANT toutes les sorties" % (len(fixlog), opt['dpi']),
                  "     (livre, EXPO, A_VENDRE, best-of ; copies dans PHOTOS_REMISES_A_RESOLUTION) :"]
            S += ["     %s : %d dpi -> %d dpi (agrandie ×%.1f)" % (os.path.basename(x[0]['path']), int(x[1]), int(x[2]), x[3])
                  for x in sorted(fixlog, key=lambda y: -y[3])[:8]]
            if gros:
                S += ["     (%d photo(s) agrandies de plus de ×2 : la taille est bonne mais le détail reste celui de l'original)" % len(gros)]
        if st['dups']:
            S += ["", "≈ %d paire(s) de photos très semblables dans le livre :" % len(st['dups'])]
            S += ["     période %02d : %s ≈ %s" % (x[0] + 1, os.path.basename(x[1]['path']), os.path.basename(x[2]['path'])) for x in st['dups'][:10]]
        if st['dpi']:
            S += ["", "⚠ %d photo(s) sous 200 dpi à l'impression (téléphone sur grande page ?) :" % len(st['dpi'])]
            S += ["     %s — %d dpi" % (os.path.basename(x[0]['path']), int(x[1])) for x in st['dpi'][:10]]
        S += ["", "Aucun fichier original n'a été déplacé ni supprimé."]
        if errors:
            S += ["", "%d photo(s) illisible(s) :" % len(errors)] + errors[:15]
        return {'summary': "\n".join(S)}

    # ---------------------------------------------------------------- projet
    def write_project(self, path, _nobackup=False):
        data = {'settings': {k: v.get() for k, v in (
            ('gap', self.v_gap), ('gpskm', self.v_gpskm), ('thr', self.v_thr), ('total', self.v_total),
            ('kmin', self.v_kmin), ('kmax', self.v_kmax), ('dates', self.v_dates),
            ('root', self.v_root), ('year', self.v_year), ('titleyear', self.v_titleyear), ('out', self.v_out))},
            'stats': self.compute_stats(),
            'flags': {pa: sorted(fl) for pa, fl in self.flags.items()},
            'stars': self.stars,
            'rot': {pa: d for pa, d in MANUAL_ROT.items() if d},
            'periods': [{'start': str(p['start']), 'end': str(p['end']), 'keep': p['keep'], 'excluded': p['excluded'],
                         'locked': bool(p.get('locked')), 'title': p.get('title', ''), 'place': p.get('place', ''),
                         'subtitle': p.get('subtitle', ''), 'text': p.get('text', ''), 'imp': p.get('imp', 2),
                         'order': p.get('order', []),
                         'key': self.keys.get(p['uid']),
                         'selected': sorted(self.selections.get(p['uid'], []))} for p in self.periods]}
        if not _nobackup:
            backup_before_overwrite(path)
        with open(path, 'w', encoding='utf-8') as f:
            json.dump(data, f, ensure_ascii=False, indent=1)

    def save_project(self):
        p = filedialog.asksaveasfilename(defaultextension='.json', initialfile='projet_livre_%s.json' % (self.year_key() if self.year_key() != 'annee' else ''),
                                         filetypes=[('Projet', '*.json')])
        if p and self.periods:
            if os.path.exists(p):
                try:
                    with open(p, 'r', encoding='utf-8') as f:
                        _st = json.load(f).get('settings', {})
                        old_year = str(_st.get('titleyear') or _st.get('year', '')).strip()
                except Exception:
                    old_year = ''
                cur_year = self.year_key() if self.year_key() != 'annee' else ''
                if old_year and cur_year and old_year != cur_year:
                    if not messagebox.askyesno("Projet", "Ce fichier contient le projet de l'année %s, et tu es sur l'année %s.\n\n"
                                               "Écraser quand même ? (l'ancien sera gardé dans _SAUVEGARDES_PROJET)" % (old_year, cur_year)):
                        return
            self.write_project(p)
            self.msg.config(text="Projet sauvegardé (l'ancienne version est gardée dans _SAUVEGARDES_PROJET).")

    def rebuild_pdf_project(self):
        """À partir d'un PDF fait par ce logiciel : retrouve les photos de chaque page (dans le dossier scanné),
        remet la sélection de chaque période et les rotations faites à la main. Le PDF n'est pas modifié."""
        if not self.periods:
            messagebox.showinfo("PDF", "Scanne d'abord le dossier de photos de l'année (onglet 1), puis reviens ici.")
            return
        pdf = filedialog.askopenfilename(title="Choisis le PDF du livre (LIVRE_APERCU_….pdf)", filetypes=[('PDF', '*.pdf')])
        if not pdf:
            return
        photos = [r['path'] for p in self.periods if not p['excluded'] for r in p['photos']]
        owner = {}
        for p in self.periods:
            for r in p['photos']:
                owner[r['path']] = p
        q = queue.Queue()
        flag = {'stop': False}

        def work():
            try:
                res = rebuild_from_pdf(pdf, photos, lambda t, f: q.put(('p', t, f)), lambda: flag['stop'])
                q.put(('done', res))
            except Exception as e:
                q.put(('err', str(e)))
        threading.Thread(target=work, daemon=True).start()

        def poll():
            try:
                while True:
                    m = q.get_nowait()
                    if m[0] == 'p':
                        self.msg.config(text="📄 " + m[1])
                    elif m[0] == 'err':
                        self.msg.config(text="PDF : erreur — %s" % m[1])
                        messagebox.showerror("PDF", "Reconstruction impossible : %s" % m[1])
                        return
                    elif m[0] == 'done':
                        self._apply_pdf_rebuild(m[1], owner)
                        return
            except queue.Empty:
                pass
            self.after(150, poll)
        poll()

    def _apply_pdf_rebuild(self, res, owner):
        pages, found = res
        if not pages:
            self.msg.config(text="PDF : aucune photo reconnue (ce n'est pas le bon dossier, ou ce PDF n'a pas été fait par ce logiciel).")
            messagebox.showwarning("PDF", "Aucune photo reconnue. Vérifie que le dossier scanné est celui de ce livre.")
            return
        sel, order, rots = {}, {}, 0
        for row in pages:
            for pa, rot in row:
                p = owner.get(pa)
                if not p:
                    continue
                sel.setdefault(p['uid'], set()).add(pa)
                order.setdefault(p['uid'], []).append(pa)
                if rot:
                    MANUAL_ROT[pa] = rot
                    rots += 1
                else:
                    MANUAL_ROT.pop(pa, None)
        for p in self.periods:
            if p['uid'] in sel:
                self.selections[p['uid']] = sel[p['uid']]
                p['order'] = order[p['uid']]
                p['keep'] = len(sel[p['uid']])
                p['excluded'] = False
                self.visited.add(p['uid'])
        self.stars_ver += 1
        self.step_ok[0] = self.step_ok[1] = True
        try:
            self.refresh_tabs()
            self.show_tab(2)                    # directement à l'onglet 3 (choix des photos) pour contrôler et retourner
        except Exception:
            pass
        self.refresh_plist()
        self.update_counter()
        txt = ("PDF relu : %d photo(s) retrouvée(s) dans %d période(s), %d rotation(s) remise(s). "
               "Tu es maintenant dans l'onglet 3 : retourne ce qui reste, puis exporte." % (found, len(sel), rots))
        self.msg.config(text=txt)
        messagebox.showinfo("PDF", txt)

    def resume_project(self):
        """Depuis l'onglet 1 : choisis projet_livre.json ; le logiciel retrouve le dossier, rescanne, puis remet tout en place."""
        p = filedialog.askopenfilename(title="Choisis le projet_livre.json enregistré", filetypes=[('Projet', '*.json')])
        if not p:
            return
        try:
            with open(p, 'r', encoding='utf-8') as f:
                st = json.load(f).get('settings', {})
        except Exception as e:
            messagebox.showerror("Projet", "Fichier illisible : %s" % e)
            return
        for k, var in (('gap', self.v_gap), ('gpskm', self.v_gpskm), ('thr', self.v_thr), ('total', self.v_total),
                       ('kmin', self.v_kmin), ('kmax', self.v_kmax), ('year', self.v_year), ('titleyear', self.v_titleyear), ('out', self.v_out)):
            if st.get(k) not in (None, ''):
                try:
                    var.set(st[k])
                except Exception:
                    pass
        if st.get('root') and os.path.isdir(st['root']):
            self.v_root.set(st['root'])
        elif not os.path.isdir(self.v_root.get().strip()):
            d = filedialog.askdirectory(title="Où sont les photos de l'année ? (le dossier d'origine n'est plus là)")
            if not d:
                return
            self.v_root.set(d)
        self._pending_project = p
        self._pending_jump = True
        self.msg.config(text="Projet trouvé : rescan du dossier, puis remise en place de tes choix…")
        self.do_scan()

    def load_project(self, path=None):
        p = path or filedialog.askopenfilename(filetypes=[('Projet', '*.json')])
        if not p or not self.periods:
            self.msg.config(text="Scanne d'abord le dossier, puis charge le projet.")
            return
        with open(p, 'r', encoding='utf-8') as f:
            data = json.load(f)
        idx = {(d['start'], d['end']): d for d in data.get('periods', [])}
        n = 0
        if data.get('settings', {}).get('dates') and not self.v_dates.get():
            self.v_dates.set(data['settings']['dates'])
        for pa, fl in data.get('flags', {}).items():
            if os.path.exists(pa):
                self.flags[pa] = set(fl)
        for pa, v in data.get('stars', {}).items():
            if os.path.exists(pa):
                self.stars[pa] = int(v)
        for pa, v in data.get('rot', {}).items():
            if os.path.exists(pa):
                MANUAL_ROT[pa] = int(v) % 360
        self.stars_ver += 1
        for per in self.periods:
            d = idx.get((str(per['start']), str(per['end'])))
            if d:
                per['keep'], per['excluded'] = d['keep'], d['excluded']
                per['locked'] = d.get('locked', False)
                per['title'] = d.get('title', '')
                per['place'] = d.get('place', '')
                per['subtitle'] = d.get('subtitle', '')
                per['text'] = d.get('text', '')
                per['imp'] = d.get('imp', 2)
                per['order'] = [x for x in d.get('order', []) if os.path.exists(x)]
                if d.get('key') and os.path.exists(d['key']):
                    self.keys[per['uid']] = d['key']
                sel = {x for x in d['selected'] if os.path.exists(x)}
                if sel:
                    self.selections[per['uid']] = sel
                n += 1
        act = [q for q in self.periods if not q['excluded']]
        self.step_ok[0] = self.step_ok[1] = True
        if act and all(q['uid'] in self.selections for q in act):
            self.visited = {q['uid'] for q in act}
            self.step_ok[2] = True
        self.refresh_tabs()
        self.refresh_tree()
        self.update_counter()
        k_ = 0 if self.v_autopoet.get() else self.clear_poetic()
        self.msg.config(text="Projet chargé : %d périodes retrouvées. Les étapes déjà faites sont déverrouillées.%s" % (
            n, (" %d titre(s) poétique(s) automatique(s) effacé(s) (lieu + dates à la place)." % k_) if k_ else ""))




# ======================================================================================
#  ASSISTANT EN PAGES  —  le moteur et le « mode expert » ci-dessus ne sont pas modifiés
# ======================================================================================
INSTAGRAM = "https://www.instagram.com/jean_michel_dargere/"
CREDIT = "Développé par JM.DARGERE avec Claude Code"
W_COL = ['#455A64', '#1e88e5', '#fb8c00', '#00897b', '#8e24aa', '#546e7a', '#2e7d32']
W_NAMES = ["1 · Ton année", "2 · Tes moments", "3 · La taille", "4 · Les photos", "5 · Le contrôle", "6 · Ton livre"]
W_TITRES = ["Bienvenue", "Où sont les photos de ton année ?", "Voici les moments de ton année",
            "Quelle taille pour ton livre ?", "Vérifie les photos choisies", "Dernier contrôle", "Crée ton livre"]
W_EXPL = [
    "",
    "Choisis le dossier qui contient les photos de l'année (appareil photo + téléphone). Le logiciel les lit, écarte "
    "tout seul les shootings portrait et repère les moments forts de l'année. Aucune photo n'est modifiée.",
    "Chaque ligne est un moment de ton année (un voyage, un événement…). Le logiciel les a trouvés tout seul. "
    "Tu peux leur donner un titre, en fusionner deux ou en écarter un. Si tu ne touches à rien, tout est déjà prêt.",
    "Dis simplement combien de photos tu veux dans le livre. Les années chargées donnent un livre plus gros. "
    "Le logiciel répartit ensuite les photos entre les moments, en gardant plus de place pour les temps forts.",
    "Le logiciel a DÉJÀ choisi les photos les plus importantes de chaque moment (cadre vert). Tu corriges seulement : "
    "clic = garder ou retirer, étoiles 1·2·3 = importance (3 étoiles = pleine page). Puis « Valider · Moment suivant ».",
    "Le logiciel vérifie la cohérence du livre : photos trop semblables, résolution trop faible, ordre des photos. "
    "Tu peux glisser les photos pour changer l'ordre. Si tout te va, clique sur « Suivant ».",
    "Tout est prêt. Donne un titre à ton livre, puis clique sur le gros bouton. Le logiciel crée le PDF et les dossiers, "
    "remet à la bonne résolution les photos trop petites, et te montre un grand bandeau vert à la fin.",
]
W_AIDE = [
    "Cet assistant te mène pas à pas vers ton livre de l'année : 6 pages, une question par page.\n\n"
    "Rien n'est jamais supprimé ni déplacé : les photos d'origine ne sont que lues. Le livre est fait de COPIES.\n\n"
    "Le bouton « ⚙ Mode expert » ouvre tous les anciens réglages si tu veux aller plus loin.",
    "Clique sur « Choisir le dossier de l'année » : c'est le dossier où se trouvent tes photos de l'année (il peut contenir des sous-dossiers).\n"
    "Vérifie l'année (elle est cherchée toute seule). Puis clique sur « ANALYSER MON ANNÉE ».\n\n"
    "Le logiciel lit la date de chaque photo, écarte les shootings (les jours avec beaucoup de photos d'appareil), "
    "et regroupe le reste en moments : une nouvelle période commence après quelques jours sans photo.",
    "Un « moment » est une période d'activité photo (un voyage, une fête…). Pour chacun tu vois les dates, le lieu trouvé "
    "grâce au GPS, le nombre de photos et combien en iront dans le livre.\n\n"
    "• Titre : écris ton propre titre (sinon le titre sera le lieu avec les dates).\n"
    "• Écarter / Remettre : un moment écarté n'apparaît pas dans le livre.\n"
    "• Fusionner : colle le moment avec le suivant.\nUn moment peut rester sans photo.",
    "Choisis soit un nombre de photos, soit un des 3 formats : compact, équilibré, généreux.\n"
    "Le nombre de pages approximatif s'affiche. Le logiciel donne plus de photos aux moments les plus fournis, "
    "tout en gardant un minimum de photos par moment.",
    "Chaque moment s'ouvre avec ses photos déjà préchoisies (cadre vert). Pour corriger :\n"
    "• clic sur une photo = la garder ou la retirer ; double-clic = l'agrandir ;\n"
    "• touches 1, 2, 3 = étoiles (3 = photo seule en pleine page), K = photo clé du chapitre ;\n"
    "• G / D / X = tourner la photo ; N = valider et passer au moment suivant, P = précédent.\n"
    "Tu peux aussi ne rien faire : les photos proposées seront utilisées.",
    "Cette vue montre tout le livre d'un coup. Les alertes signalent les photos trop semblables, trop petites pour l'impression, "
    "ou les dates qui comptent sans photo. Clic droit sur une photo = la retirer ou la marquer. "
    "Glisse une photo sur une autre pour changer l'ordre.",
    "Le titre est écrit sur la couverture. Le dossier du livre contient le PDF, un dossier par moment (copies des photos choisies) "
    "et un fichier projet pour pouvoir tout reprendre. Les cases en dessous sont des bonus (film, best-of, Expo, Instagram, vente).",
]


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


class App(AppExpert):
    """Assistant : accueil → année → moments → taille → photos → contrôle → création."""
    NP = 7

    def __init__(self):
        self.page = 0
        self.maxpage = 0
        super().__init__()

    # ---------------------------------------------------------------- variables : réglages par défaut simples
    def make_vars(self):
        super().make_vars()
        self.v_mode.set('auto')
        self.v_ration.set(25)
        self.v_expo.set(False)
        self.v_insta.set(False)
        self.v_vente.set(False)
        self.v_best.set(False)
        self.v_film.set(False)
        self.v_autorot.set(False)
        self.v_guided.set(False)
        self.v_booktitle.set("L'année")
        self.v_skipdir.set(False)
        self.v_autoplace.set(False)

    # ---------------------------------------------------------------- construction
    def build_ui(self):
        self.v_year.set('')
        self.v_skipdir.set(False)
        self.v_autoplace.set(False)      # la recherche des lieux (Internet, 1 s par moment) ne se lance que sur demande
        self._geo = False
        try:
            sw, sh = self.winfo_screenwidth(), self.winfo_screenheight()
            self.geometry("%dx%d+0+0" % (min(1240, sw - 10), min(800, sh - 70)))
            self.minsize(min(960, sw - 10), min(600, sh - 70))
            self.state("zoomed")
        except Exception:
            pass
        self.title("LIVRE DE L'ANNÉE PRO  —  JM.DARGERE")
        # ----- en-tête
        h = tk.Frame(self, bg='#1d272f')
        h.pack(fill='x')
        g = tk.Frame(h, bg='#1d272f')
        g.pack(side='left', padx=12, pady=4)
        tk.Label(g, text="📘 LIVRE DE L'ANNÉE PRO", bg='#1d272f', fg='white', font=('Segoe UI', 20, 'bold')).pack(anchor='w')
        c = tk.Frame(g, bg='#1d272f')
        c.pack(anchor='w')
        tk.Label(c, text=CREDIT + " · ", bg='#1d272f', fg='#B0BEC5', font=('Segoe UI', 10)).pack(side='left')
        ig = tk.Label(c, text="@jean_michel_dargere", bg='#1d272f', fg='#FFCC80', cursor='hand2',
                      font=('Segoe UI', 10, 'underline'))
        ig.pack(side='left')
        ig.bind('<Button-1>', lambda e: self._open_url(INSTAGRAM))
        r = tk.Frame(h, bg='#1d272f')
        r.pack(side='right', padx=10)
        tk.Button(r, text="⚙ Mode expert", bg='#455A64', fg='white', font=('Segoe UI', 11, 'bold'), relief='flat',
                  padx=10, pady=6, command=self.open_expert).pack(side='right', padx=4)
        tk.Button(r, text="📖 Mode d'emploi (PDF)", bg='#5D4037', fg='white', font=('Segoe UI', 11, 'bold'), relief='flat',
                  padx=10, pady=6, command=self.open_pdf).pack(side='right', padx=4)
        tk.Button(r, text="❓ Aide", bg='#F9A825', fg='black', font=('Segoe UI', 13, 'bold'), relief='flat',
                  padx=14, pady=6, command=self.show_help).pack(side='right', padx=4)
        # ----- étapes colorées
        self.step_bar = tk.Frame(self)
        self.step_bar.pack(fill='x', padx=8, pady=(6, 0))
        self.tab_btns = []
        for i, nm in enumerate(W_NAMES):
            b = tk.Button(self.step_bar, text=nm, bg=W_COL[i], fg='white', activebackground=W_COL[i], activeforeground='white',
                          font=('Segoe UI', 12, 'bold'), relief='raised', bd=3, pady=5, command=lambda k=i + 1: self.goto(k))
            b.pack(side='left', fill='x', expand=True, padx=2)
            self.tab_btns.append(b)
        # ----- pied : précédent / suivant
        self.pied = tk.Frame(self, bg='#1d272f')
        self.pied.pack(fill='x', side='bottom')
        self.b_prec = tk.Button(self.pied, text="◀ Précédent", bg='#455A64', fg='white', font=('Segoe UI', 14, 'bold'),
                                relief='flat', padx=20, pady=8, command=lambda: self.goto(self.page - 1))
        self.b_prec.pack(side='left', padx=10, pady=6)
        self.btn_next = tk.Button(self.pied, text="Suivant ▶", bg='#2e7d32', fg='white', font=('Segoe UI', 15, 'bold'),
                                  relief='flat', padx=30, pady=8, command=self.validate_step)
        self.btn_next.pack(side='right', padx=10, pady=6)
        self.lbl_guide = tk.Label(self.pied, text="", bg='#1d272f', fg='#FFE082', font=('Segoe UI', 11, 'bold'),
                                  anchor='e', justify='right', wraplength=700)
        self.lbl_guide.pack(side='right', padx=10)
        # ----- état du travail (bandeau TERMINÉ, STOP, sablier, message)
        bot = tk.Frame(self, bd=2, relief='groove', padx=6, pady=2, bg='#1d272f')
        bot.pack(fill='x', side='bottom')
        top = tk.Frame(bot, bg='#1d272f')
        top.pack(fill='x')
        self.banner = tk.Label(top, text="PRÊT", bg='#cfd8dc', fg='#37474f', font=('Segoe UI', 15, 'bold'), pady=1)
        self.banner.pack(side='left', fill='x', expand=True)
        self.btn_stop = tk.Button(top, text="■  STOP", bg='#c62828', fg='white', activebackground='#b71c1c',
                                  activeforeground='white', font=('Segoe UI', 13, 'bold'), padx=18,
                                  command=self.stop_job)
        self.btn_stop.pack(side='right', padx=(8, 0))
        self.runner = RunnerPro(bot)
        self.runner.pack(fill='x', pady=(3, 1))
        self.msg = tk.Label(bot, text="", anchor='w', font=('Segoe UI', 10), bg='#1d272f', fg='#ECEFF1')
        self.msg.pack(fill='x')
        # ----- corps : une page à la fois
        self.lbl_counter = tk.Label(self, text="", bg='#fff8e1', fg='#4e342e', font=('Segoe UI', 10, 'bold'), anchor='w', padx=10)
        self.lbl_counter.pack(fill='x')
        self.body = tk.Frame(self)
        self.body.pack(fill='both', expand=True)
        self.body.rowconfigure(0, weight=1)
        self.body.columnconfigure(0, weight=1)
        self.pages = []
        for i in range(self.NP):
            f = tk.Frame(self.body)
            f.grid(row=0, column=0, sticky='nsew')
            self.pages.append(f)
        self.frames = self.pages
        self._p0(self.pages[0])
        self._p1(self.pages[1])
        self._p2(self.pages[2])
        self._p3(self.pages[3])
        self._p4(self.pages[4])
        self._p5(self.pages[5])
        self._p6(self.pages[6])
        self._build_expert()

    # ---------------------------------------------------------------- outils d'interface
    def _open_url(self, u):
        try:
            import webbrowser
            webbrowser.open(u)
        except Exception:
            pass

    def _bar(self, p, i):
        b = tk.Frame(p, bg=W_COL[i - 1 if i else 0] if i else '#455A64')
        b.pack(fill='x')
        tk.Label(b, text=W_TITRES[i], bg=b['bg'], fg='white', font=('Segoe UI', 20, 'bold'), anchor='w',
                 padx=12, pady=4).pack(side='left')
        if W_EXPL[i]:
            tk.Label(p, text=W_EXPL[i], font=('Segoe UI', 11), anchor='w', justify='left', wraplength=1100,
                     padx=10, pady=4).pack(fill='x')

    def _big(self, parent, text, color, cmd, size=16, **kw):
        return tk.Button(parent, text=text, bg=color, fg='white', activebackground=color, activeforeground='white',
                         font=('Segoe UI', size, 'bold'), relief='raised', bd=3, cursor='hand2', command=cmd, **kw)

    # ---------------------------------------------------------------- page 0 : accueil
    def _p0(self, p):
        tk.Label(p, text="Ton livre de l'année, en 6 pages", font=('Segoe UI', 28, 'bold')).pack(pady=(24, 4))
        tk.Label(p, text="Un livre par année : les meilleures photos, mais aussi les souvenirs des événements et des activités.",
                 font=('Segoe UI', 13), fg='#455A64').pack()
        row = tk.Frame(p)
        row.pack(pady=22)
        cartes = [("📂", "1 · Ton année", "Tu choisis le dossier de l'année."), ("🗓", "2 · Tes moments", "Le logiciel trouve voyages et événements."),
                  ("📏", "3 · La taille", "Tu dis combien de photos."), ("🖼", "4 · Les photos", "Déjà préchoisies : tu corriges."),
                  ("🔎", "5 · Le contrôle", "Doublons, résolution, ordre."), ("📘", "6 · Ton livre", "PDF + dossiers par moment.")]
        for i, (ic, t1, t2) in enumerate(cartes):
            c = tk.Frame(row, bg=W_COL[i], padx=10, pady=8)
            c.pack(side='left', padx=5, fill='y')
            tk.Label(c, text=ic, bg=W_COL[i], fg='white', font=('Segoe UI', 26)).pack()
            tk.Label(c, text=t1, bg=W_COL[i], fg='white', font=('Segoe UI', 12, 'bold')).pack()
            tk.Label(c, text=t2, bg=W_COL[i], fg='#ECEFF1', font=('Segoe UI', 10), wraplength=150).pack()
        sf = tk.LabelFrame(p, text=" 🛡 Tes photos sont en sécurité ", font=('Segoe UI', 11, 'bold'), padx=12, pady=6)
        sf.pack(padx=80, fill='x')
        tk.Label(sf, justify='left', anchor='w', font=('Segoe UI', 11),
                 text="• Tes photos d'origine ne sont que LUES : rien n'est déplacé, rien n'est supprimé.\n"
                      "• Le livre est fait de COPIES, dans un dossier à part.\n"
                      "• Le travail est sauvegardé automatiquement : tu peux fermer et reprendre plus tard.\n"
                      "• Le logiciel choisit les photos à ta place ; tu corriges seulement ce qui ne te plaît pas.").pack(anchor='w')
        self._big(p, "▶  COMMENCER", '#2e7d32', lambda: self.goto(1), 22, padx=50, pady=10).pack(pady=22)
        tk.Button(p, text="📂 Reprendre un livre déjà commencé…", font=('Segoe UI', 12, 'bold'), bg='#fb8c00', fg='white',
                  relief='flat', padx=12, pady=6, command=self._resume_wiz).pack()

    def _resume_wiz(self):
        self.goto(1)
        self.resume_project()

    # ---------------------------------------------------------------- page 1 : année
    def _p1(self, p):
        self._bar(p, 1)
        f = tk.Frame(p)
        f.pack(fill='x', padx=14, pady=(10, 4))
        self._big(f, "📂  Choisir le dossier de l'année", W_COL[0], self._pick_root_wiz, 16, padx=18, pady=8).pack(side='left')
        tk.Entry(f, textvariable=self.v_root, font=('Segoe UI', 12)).pack(side='left', fill='x', expand=True, padx=10, ipady=6)
        y = tk.Frame(p)
        y.pack(fill='x', padx=14, pady=4)
        tk.Label(y, text="Année du livre :", font=('Segoe UI', 12, 'bold')).pack(side='left')
        tk.Entry(y, textvariable=self.v_year, width=7, font=('Segoe UI', 14, 'bold'), justify='center').pack(side='left', padx=6, ipady=3)
        tk.Label(y, text="(laisse vide pour prendre toutes les photos du dossier)", fg='#666').pack(side='left')
        self.v_scanmsg = tk.StringVar(value="")
        self._big(p, "🔍  ANALYSER MON ANNÉE", '#1e88e5', self.do_scan, 20, padx=40, pady=10).pack(pady=14)
        self.lbl_scan = tk.Label(p, textvariable=self.v_scanmsg, font=('Segoe UI', 14, 'bold'), fg='#1b5e20',
                                 justify='left', anchor='w', wraplength=1100)
        self.lbl_scan.pack(fill='x', padx=16)
        tk.Label(p, text="L'analyse peut durer quelques minutes si le dossier est gros : le sablier en bas montre l'avancement.",
                 fg='#666', font=('Segoe UI', 10)).pack(pady=6)

    def _pick_root_wiz(self):
        d = filedialog.askdirectory(title="Dossier de l'année")
        if d:
            self.v_root.set(d)
            self.v_out.set(os.path.join(d, "LIVRE_ANNEE"))
            m = re.search(r'(20\d{2})', os.path.basename(d))
            if m and not self.v_year.get().strip():
                self.v_year.set(m.group(1))
            self.v_scanmsg.set("")

    # ---------------------------------------------------------------- page 2 : moments
    def _p2(self, p):
        self._bar(p, 2)
        tf = tk.Frame(p)
        tf.pack(fill='both', expand=True, padx=10, pady=4)
        cols = ('n', 'moment', 'dates', 'photos', 'livre', 'titre', 'etat')
        heads = ('N°', 'Moment', 'Dates', 'Photos', 'Dans le livre', 'Titre / lieu', 'État')
        widths = (40, 190, 130, 70, 100, 330, 110)
        self.tree_s = ttk.Treeview(tf, columns=cols, show='headings', selectmode='browse', height=10)
        st = ttk.Style(self)
        st.configure('Treeview', rowheight=26, font=('Segoe UI', 11))
        st.configure('Treeview.Heading', font=('Segoe UI', 11, 'bold'))
        for c, h, w in zip(cols, heads, widths):
            self.tree_s.heading(c, text=h)
            self.tree_s.column(c, width=w, anchor='w' if c in ('moment', 'titre') else 'center')
        sb = tk.Scrollbar(tf, command=self.tree_s.yview)
        self.tree_s.config(yscrollcommand=sb.set)
        sb.pack(side='right', fill='y')
        self.tree_s.pack(side='left', fill='both', expand=True)
        self.tree_s.tag_configure('ex', foreground='#9e9e9e')
        self.tree_s.bind('<<TreeviewSelect>>', self._on_sel_s)
        r = tk.Frame(p)
        r.pack(fill='x', padx=10, pady=4)
        tk.Label(r, text="Titre du moment sélectionné :", font=('Segoe UI', 11, 'bold')).pack(side='left')
        tk.Entry(r, textvariable=self.v_title, width=34, font=('Segoe UI', 12)).pack(side='left', padx=6, ipady=3)
        tk.Button(r, text="✔ Appliquer le titre", bg='#00897b', fg='white', font=('Segoe UI', 11, 'bold'), relief='flat',
                  padx=10, pady=4, command=self.apply_title).pack(side='left')
        tk.Button(r, text="📍 Chercher les noms de lieux (GPS)", bg='#455A64', fg='white', font=('Segoe UI', 11, 'bold'),
                  relief='flat', padx=10, pady=4, command=self.do_geocode).pack(side='left', padx=10)
        r2 = tk.Frame(p)
        r2.pack(fill='x', padx=10, pady=(0, 6))
        tk.Button(r2, text="🚫 Écarter / remettre ce moment", bg='#c62828', fg='white', font=('Segoe UI', 11, 'bold'), relief='flat',
                  padx=10, pady=4, command=self.toggle_excl).pack(side='left')
        tk.Button(r2, text="↔ Fusionner avec le moment suivant", bg='#fb8c00', fg='white', font=('Segoe UI', 11, 'bold'), relief='flat',
                  padx=10, pady=4, command=self.merge_next).pack(side='left', padx=10)
        tk.Label(r2, text="Sous-titre :").pack(side='left', padx=(14, 2))
        tk.Entry(r2, textvariable=self.v_sub, width=22).pack(side='left')
        tk.Label(r2, text="Petit texte :").pack(side='left', padx=(10, 2))
        tk.Entry(r2, textvariable=self.v_txt, width=30).pack(side='left')

    def _on_sel_s(self, e=None):
        s = self.tree_s.selection()
        if s and hasattr(self, 'tree'):
            try:
                self.tree.selection_set(s[0])
                self.on_tree_sel()
            except tk.TclError:
                pass

    def refresh_tree(self):
        super().refresh_tree()
        if not hasattr(self, 'tree_s'):
            return
        sel = self.tree_s.selection()
        self.tree_s.delete(*self.tree_s.get_children())
        for i, p in enumerate(self.periods):
            self.tree_s.insert('', 'end', iid=str(i), tags=('ex',) if p['excluded'] else (),
                               values=(i + 1, period_label(p), "%s → %s" % (p['start'].strftime('%d/%m'), p['end'].strftime('%d/%m')),
                                       len(p['photos']), '—' if p['excluded'] else p['keep'],
                                       p.get('title') or p.get('place') or '', 'écarté' if p['excluded'] else self.period_status(p)))
        if sel and self.tree_s.exists(sel[0]):
            self.tree_s.selection_set(sel[0])

    def sel_index(self):
        s = self.tree_s.selection() if hasattr(self, 'tree_s') else ()
        if s:
            return int(s[0])
        return super().sel_index()

    def toggle_excl(self):
        i = self.sel_index()
        if i is None:
            self.msg.config(text="Clique d'abord sur un moment dans la liste.")
            return
        self.periods[i]['excluded'] = not self.periods[i]['excluded']
        self.refresh_tree()
        self.tree_s.selection_set(str(i))

    # ---------------------------------------------------------------- page 3 : taille
    def _p3(self, p):
        self._bar(p, 3)
        self.lbl_big = tk.Label(p, text="", font=('Segoe UI', 18, 'bold'), fg='#bf360c', justify='left', anchor='w', wraplength=1100)
        self.lbl_big.pack(fill='x', padx=16, pady=(10, 4))
        row = tk.Frame(p)
        row.pack(pady=10)
        for ration, nom, desc, col in ((40, "Compact", "1 photo sur 40", '#00897b'), (25, "Équilibré", "1 photo sur 25", '#1e88e5'),
                                       (15, "Généreux", "1 photo sur 15", '#8e24aa')):
            c = tk.Frame(row, bg=col, padx=18, pady=10)
            c.pack(side='left', padx=10)
            tk.Label(c, text=nom, bg=col, fg='white', font=('Segoe UI', 18, 'bold')).pack()
            tk.Label(c, text=desc, bg=col, fg='#ECEFF1', font=('Segoe UI', 12)).pack()
            tk.Button(c, text="Choisir", font=('Segoe UI', 12, 'bold'), command=lambda r=ration: self._set_ration(r)).pack(pady=(6, 0))
        m = tk.LabelFrame(p, text=" ou je choisis moi-même ", font=('Segoe UI', 11, 'bold'), padx=12, pady=8)
        m.pack(pady=8)
        tk.Label(m, text="Nombre de photos dans le livre :", font=('Segoe UI', 13)).pack(side='left')
        tk.Spinbox(m, from_=10, to=3000, increment=10, width=6, textvariable=self.v_total, font=('Segoe UI', 14, 'bold'),
                   command=self._set_total).pack(side='left', padx=8)
        tk.Button(m, text="Appliquer", font=('Segoe UI', 11, 'bold'), bg='#fb8c00', fg='white', command=self._set_total).pack(side='left')
        tk.Label(m, text="   ou nombre de pages :", font=('Segoe UI', 13)).pack(side='left')
        tk.Spinbox(m, from_=8, to=600, increment=8, width=5, textvariable=self.v_pages, font=('Segoe UI', 14, 'bold'),
                   command=self._set_pages).pack(side='left', padx=8)
        tk.Button(m, text="Appliquer", font=('Segoe UI', 11, 'bold'), bg='#fb8c00', fg='white', command=self._set_pages).pack(side='left')
        self.lbl_tot2 = tk.Label(p, text="", font=('Segoe UI', 13), justify='left', anchor='w', wraplength=1100, fg='#37474f')
        self.lbl_tot2.pack(fill='x', padx=16, pady=10)
        tk.Label(p, text="Les moments très fournis reçoivent plus de photos. Tu pourras toujours ajouter ou retirer des photos à l'étape 4.",
                 fg='#666').pack()

    def _set_ration(self, r):
        self.v_mode.set('auto')
        self.v_ration.set(r)
        self.do_allocate()

    def _set_total(self):
        self.v_mode.set('photos')
        self.do_allocate()

    def _set_pages(self):
        self.v_mode.set('pages')
        self.do_allocate()

    def update_totals(self):
        super().update_totals()
        try:
            self.lbl_tot2.config(text=self.lbl_tot.cget('text'))
            act = [p for p in self.periods if not p['excluded']]
            npers = sum(len(p['photos']) for p in act)
            total = sum(p['keep'] for p in act)
            self.lbl_big.config(text="Ton livre : %d photos choisies parmi %d, en %d moments." % (total, npers, len(act)))
        except (AttributeError, tk.TclError):
            pass

    # ---------------------------------------------------------------- page 4 : photos
    def _p4(self, p):
        self._bar(p, 4)
        tk.Label(p, text="🟩 Cadre vert = photo gardée   ·   clic = garder / retirer   ·   1 2 3 = étoiles   ·   K = photo clé   ·   "
                         "N = moment suivant   ·   double-clic = agrandir", font=('Segoe UI', 10, 'bold'), fg='#2e7d32',
                 anchor='w', padx=10).pack(fill='x')
        f = tk.Frame(p, padx=6, pady=2)
        f.pack(fill='both', expand=True)
        self.build_tab3(f)

    # ---------------------------------------------------------------- page 5 : contrôle
    def _p5(self, p):
        self._bar(p, 5)
        self.chk = tk.Text(p, height=6, font=('Segoe UI', 10), wrap='word', bg='#fafafa')
        self.chk.pack(fill='x', padx=10)
        self.chk.tag_configure('ok', foreground='#2e7d32')
        self.chk.tag_configure('warn', foreground='#c62828')
        f = tk.Frame(p, padx=6, pady=2)
        f.pack(fill='both', expand=True)
        self.build_tab4(f)

    # ---------------------------------------------------------------- page 6 : création
    def _p6(self, p):
        self._bar(p, 6)
        r = tk.Frame(p)
        r.pack(fill='x', padx=14, pady=(10, 4))
        tk.Label(r, text="Titre du livre :", font=('Segoe UI', 13, 'bold')).pack(side='left')
        tk.Entry(r, textvariable=self.v_booktitle, width=34, font=('Segoe UI', 14)).pack(side='left', padx=8, ipady=4)
        r2 = tk.Frame(p)
        r2.pack(fill='x', padx=14, pady=4)
        tk.Label(r2, text="Dossier du livre :", font=('Segoe UI', 13, 'bold')).pack(side='left')
        tk.Entry(r2, textvariable=self.v_out, font=('Segoe UI', 11)).pack(side='left', fill='x', expand=True, padx=8, ipady=4)
        tk.Button(r2, text="Choisir…", font=('Segoe UI', 11, 'bold'), command=self.pick_out).pack(side='left')
        lf = tk.LabelFrame(p, text=" Ce qui sera créé ", font=('Segoe UI', 11, 'bold'), padx=10, pady=6)
        lf.pack(fill='x', padx=14, pady=8)

        def cb(parent, text, var):
            tk.Checkbutton(parent, text=text, variable=var, font=('Segoe UI', 12), anchor='w').pack(anchor='w')
        cb(lf, "📄 Le PDF du livre (couverture, chapitres, photos avec lieu et date)", self.v_pdf)
        cb(lf, "📁 Un dossier par moment avec les photos choisies (des copies : rien n'est touché)", self.v_copy)
        cb(lf, "🔧 Remettre automatiquement à la bonne résolution les photos trop petites", self.v_fixdpi)
        lf2 = tk.LabelFrame(p, text=" Bonus (facultatifs) ", font=('Segoe UI', 11, 'bold'), padx=10, pady=6)
        lf2.pack(fill='x', padx=14, pady=4)
        cb(lf2, "🎬 Film de l'année (MP4, musique libre de droits)", self.v_film)
        cb(lf2, "🏆 Best-of de l'année (les meilleures photos)", self.v_best)
        cb(lf2, "🖼 Dossier EXPO (photos marquées E)  ·  📱 INSTAGRAM (marquées I)  ·  💶 A_VENDRE (marquées V)", self.v_expo)
        self.v_expo.trace_add('write', lambda *a: (self.v_insta.set(self.v_expo.get()), self.v_vente.set(self.v_expo.get())))
        self.lbl_final = tk.Label(p, text="", font=('Segoe UI', 12), fg='#37474f', justify='left', anchor='w', wraplength=1100)
        self.lbl_final.pack(fill='x', padx=16, pady=4)
        b = tk.Frame(p)
        b.pack(pady=8)
        self._big(b, "📘  CRÉER MON LIVRE", '#2e7d32', self.do_export, 24, padx=50, pady=12).pack(side='left', padx=8)
        tk.Button(b, text="📂 Ouvrir le dossier du livre", font=('Segoe UI', 12, 'bold'), bg='#1565c0', fg='white', relief='flat',
                  padx=14, pady=10, command=self._open_out).pack(side='left', padx=8)
        tk.Button(b, text="💾 Enregistrer le projet", font=('Segoe UI', 12, 'bold'), bg='#455A64', fg='white', relief='flat',
                  padx=14, pady=10, command=self.save_project).pack(side='left', padx=8)

    def _open_out(self):
        d = self.v_out.get().strip()
        if d and os.path.isdir(d):
            try:
                if sys.platform == 'win32':
                    os.startfile(d)
                else:
                    import subprocess
                    subprocess.Popen(['xdg-open', d])
            except Exception:
                pass
        else:
            self.msg.config(text="Le dossier du livre n'existe pas encore : clique d'abord sur « CRÉER MON LIVRE ».")

    # ---------------------------------------------------------------- mode expert (anciens réglages)
    def _build_expert(self):
        w = tk.Toplevel(self)
        w.title("Mode expert — tous les réglages")
        w.geometry("1150x650")
        w.withdraw()
        w.protocol('WM_DELETE_WINDOW', w.withdraw)
        nb = ttk.Notebook(w)
        nb.pack(fill='both', expand=True)
        e1, e2, e5 = tk.Frame(nb, padx=8, pady=4), tk.Frame(nb, padx=8, pady=4), tk.Frame(nb)
        nb.add(e1, text="  Analyse  ")
        nb.add(e2, text="  Périodes  ")
        nb.add(e5, text="  Export + options  ")
        self.build_tab1(e1)
        self.build_tab2(e2)
        c5 = tk.Canvas(e5, highlightthickness=0)
        v5 = tk.Scrollbar(e5, command=c5.yview)
        c5.config(yscrollcommand=v5.set)
        v5.pack(side='right', fill='y')
        c5.pack(side='left', fill='both', expand=True)
        inner5 = tk.Frame(c5)
        win5 = c5.create_window((0, 0), window=inner5, anchor='nw')
        inner5.bind('<Configure>', lambda e: c5.config(scrollregion=c5.bbox('all')))
        c5.bind('<Configure>', lambda e: c5.itemconfigure(win5, width=e.width))
        keep_chk = getattr(self, 'chk', None)
        self.build_tab5(inner5)
        if keep_chk is not None:
            self.chk_expert = self.chk
            self.chk = keep_chk
        self.expert = w

    def open_expert(self):
        self.expert.deiconify()
        self.expert.lift()
        try:
            self.refresh_tree()
        except Exception:
            pass

    # ---------------------------------------------------------------- aide + PDF
    def show_help(self):
        w = tk.Toplevel(self)
        w.title("Aide")
        w.geometry("760x520")
        tk.Label(w, text="❓ " + W_TITRES[self.page], bg='#F9A825', fg='black', font=('Segoe UI', 16, 'bold'), pady=8,
                 anchor='w', padx=12).pack(fill='x')
        t = tk.Text(w, font=('Segoe UI', 12), wrap='word', padx=12, pady=8)
        t.pack(fill='both', expand=True, padx=8, pady=6)
        t.insert('end', W_AIDE[self.page])
        t.config(state='disabled')
        tk.Button(w, text="📖 Ouvrir le mode d'emploi (PDF)", bg='#5D4037', fg='white', font=('Segoe UI', 11, 'bold'),
                  command=self.open_pdf).pack(side='left', padx=10, pady=8)
        tk.Button(w, text="Fermer", font=('Segoe UI', 11, 'bold'), command=w.destroy).pack(side='right', padx=10, pady=8)

    def open_pdf(self):
        nom = "LIVRE_ANNEE_PRO_mode_emploi.pdf"
        bases = []
        try:
            bases.append(os.path.dirname(os.path.abspath(__file__)))
        except NameError:
            pass
        bases += [os.path.dirname(os.path.abspath(sys.argv[0])), getattr(sys, '_MEIPASS', ''), os.getcwd()]
        for b in bases:
            if b and os.path.isfile(os.path.join(b, nom)):
                try:
                    if sys.platform == 'win32':
                        os.startfile(os.path.join(b, nom))
                    else:
                        import subprocess
                        subprocess.Popen(['xdg-open', os.path.join(b, nom)])
                except Exception:
                    pass
                return
        messagebox.showinfo("Mode d'emploi", "Le fichier « %s » n'est pas à côté du logiciel.\nMets-le dans le même dossier que LIVRE ANNEE PRO." % nom)

    # ---------------------------------------------------------------- navigation
    def allowed(self, i):
        return True

    def goto(self, i):
        if self.job and self.job.is_alive() and not getattr(self, '_geo', False):
            self.msg.config(text="Un traitement est en cours : attends la fin ou clique sur STOP.")
            return
        i = max(0, min(self.NP - 1, i))
        if i > self.page:
            ok, msg = self.step_check(self.page, i)
            if not ok:
                self.lbl_guide.config(text="⛔ " + msg)
                self.bell()
                return
        self._leave(self.page)
        self.show_page(i)

    def step_check(self, i, target=None):
        act = [p for p in self.periods if not p['excluded']]
        need = target if target is not None else i + 1
        if need >= 2 and not self.periods:
            return False, "Clique d'abord sur « ANALYSER MON ANNÉE » (page 1)."
        if need >= 3 and not act:
            return False, "Garde au moins un moment dans le livre (page 2)."
        return True, ""

    def _leave(self, i):
        if i == 4:
            for p in self.periods:
                if not p['excluded']:
                    self.visited.add(p['uid'])
            self.v_reviewed.set(True)
            try:
                self.autosave(force=True)
            except Exception:
                pass

    def validate_step(self):
        if self.page == self.NP - 1:
            self.do_export()
            return
        self.goto(self.page + 1)

    def refresh_tabs(self):
        try:
            i = self.page
            for k, b in enumerate(self.tab_btns):
                cur = (k + 1 == i)
                b.config(relief='sunken' if cur else 'raised', bd=5 if cur else 3,
                         bg=W_COL[k] if (k + 1 <= self.maxpage + 1) else '#9e9e9e',
                         activebackground=W_COL[k] if (k + 1 <= self.maxpage + 1) else '#9e9e9e')
            self.b_prec.config(state='normal' if i > 0 else 'disabled')
            if i == 0:
                self.btn_next.config(text="Commencer ▶")
            elif i == self.NP - 1:
                self.btn_next.config(text="📘 CRÉER ▶", bg='#1b5e20')
            else:
                self.btn_next.config(text="Suivant ▶", bg='#2e7d32')
            if not self.lbl_guide.cget('text').startswith('⛔'):
                self.lbl_guide.config(text="")
        except (AttributeError, tk.TclError):
            pass

    def show_page(self, i):
        self.page = i
        self.maxpage = max(self.maxpage, i)
        self.cur_tab = {0: 0, 1: 0, 2: 1, 3: 1, 4: 2, 5: 3, 6: 4}[i]
        self.lbl_guide.config(text="")
        self.pages[i].tkraise()
        if i == 2:
            self.refresh_tree()
        elif i == 3:
            self.do_allocate_safe()
        elif i == 4:
            self.refresh_plist()
            if self.cur is None and getattr(self, 'plist_map', None):
                first = next((n for n, pi in enumerate(self.plist_map) if self.periods[pi]['uid'] not in self.visited), 0)
                self.plist.selection_set(first)
                self.on_plist_sel()
        elif i == 5:
            self.refresh_overview()
            self.refresh_checklist()
        elif i == 6:
            self.refresh_final()
        self.refresh_tabs()
        self.update_counter()

    def do_allocate_safe(self):
        try:
            if self.periods and not getattr(self, '_alloc_done', False):
                self._alloc_done = True
                self.do_allocate()
            self.refresh_tree()
            self.update_totals()
        except Exception:
            pass

    def refresh_final(self):
        try:
            st = self.book_state()
            pg = st['pages'] + (2 if self.v_cover.get() else 0)
            self.lbl_final.config(text="Ton livre : %d photos, environ %d pages, %d moments. Le PDF sera dans : %s" % (
                st['total'], pg, st['n'], self.v_out.get() or os.path.join(self.v_root.get(), 'LIVRE_ANNEE')))
            if not self.v_out.get().strip() and self.v_root.get().strip():
                self.v_out.set(os.path.join(self.v_root.get().strip(), "LIVRE_ANNEE"))
        except Exception:
            pass

    def show_tab(self, i):
        """Compatibilité avec l'ancien code : onglet 0..4 → page de l'assistant."""
        self.show_page({0: 1, 1: 2, 2: 4, 3: 5, 4: 6}.get(i, 1))

    # ---------------------------------------------------------------- scan : après l'analyse on passe à la page suivante
    def do_reanalyse(self):
        if not self.records:
            self.v_scanmsg.set("⚠ 0 photo trouvée dans ce dossier. Vérifie que tu as choisi le bon dossier : "
                               "les photos (JPG, HEIC, PNG…) doivent être dedans ou dans ses sous-dossiers.")
            self.lbl_scan.config(fg='#c62828')
            return
        self.lbl_scan.config(fg='#1b5e20')
        super().do_reanalyse()
        try:
            kept = sum(len(p['photos']) for p in self.periods)
            self.v_scanmsg.set("✔ %d photos lues · %d moments trouvés · %d journées de shooting écartées (%d photos)" % (
                len(self.records), len(self.periods), len(self.shoots), self.shoot_photos)
                + (("\n" + SCAN_NOTE[0]) if SCAN_NOTE[0] else ""))
        except Exception:
            pass
        if self.page == 1 and self.periods:
            self.after(1200, lambda: self.page == 1 and self.goto(2))

    def do_geocode(self):
        self._geo = True
        super().do_geocode()

    def do_scan(self):
        self._geo = False
        super().do_scan()

    def do_export(self):
        if self.job and self.job.is_alive() and getattr(self, '_geo', False):
            self.stop_evt.set()                     # on arrête la recherche des lieux avant de créer le livre
            self.msg.config(text="J'arrête la recherche des lieux, puis je crée le livre…")
            self.after(1500, self.do_export)
            return
        self._geo = False
        super().do_export()

    def show_summary(self, title, text, ok=True):
        if getattr(self, '_geo', False):
            return
        # pendant l'analyse (page 1) : pas de fenêtre qui cache l'assistant, le bandeau vert et le message suffisent
        if self.page == 1 and ok:
            return
        super().show_summary(title, text, ok)

    def set_state(self, state, text=""):
        super().set_state(state, text)
        try:
            if state == 'done':
                self.banner.config(text="✔  TERMINÉ", font=('Segoe UI', 24, 'bold'))
            elif state == 'stop':
                self.banner.config(text="■  ARRÊTÉ", font=('Segoe UI', 24, 'bold'))
            elif state == 'run':
                self.banner.config(text="⏳ EN COURS…", font=('Segoe UI', 15, 'bold'))
            else:
                self.banner.config(font=('Segoe UI', 15, 'bold'))
        except tk.TclError:
            pass


if __name__ == '__main__':
    App().mainloop()
