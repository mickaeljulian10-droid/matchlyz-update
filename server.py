#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Foot Session — Serveur de tracking local (type LiveTag)
Détection YOLOv8 + tracker BoT-SORT (ré-identification) => suivi auto de TOUS les joueurs.
Tourne 100% en local. On analyse une PLAGE de temps choisie (une action), pas tout le match.
"""

import os, re, json, uuid, threading, traceback, subprocess, asyncio, shutil, time
from pathlib import Path
import sys as _sys0
# s73 WINDOWS : sous Windows, la sortie du moteur (tuyau vers l'app) est en cp1252. Un simple print
# contenant « ✅ » ou « → » levait alors une ERREUR -> ex. « PnLCalib chargé ✅ » faisait croire que le
# modèle de calibrage n'avait pas pu se charger -> Suivi IA sans PnLCalib -> 0 ancre valide -> arrêt au
# « recalage des lignes ». On passe la sortie en UTF-8 (caractère inconnu = remplacé, jamais d'erreur).
for _st0 in (_sys0.stdout, _sys0.stderr):
    try: _st0.reconfigure(encoding="utf-8", errors="replace")
    except Exception: pass
_IS_WIN = (_sys0.platform == "win32")
if _IS_WIN:
    # torch + autres bibliothèques peuvent charger 2 fois OpenMP sous Windows -> abandon brutal du moteur.
    os.environ.setdefault("KMP_DUPLICATE_LIB_OK", "TRUE")

# ===================== s99 : RÉPARATION AU DÉMARRAGE (Windows) =====================
# Un composant du moteur (numpy, cv2, fastapi…) peut être abîmé : installation coupée, fichier remplacé pendant
# que le moteur tournait… Avant s99, le moteur s'arrêtait aussitôt et l'app affichait « Le moteur n'a pas pu
# démarrer » pour toujours. Maintenant : 1) on contrôle ces composants ; 2) s'il y en a un d'abîmé, on le note et
# on s'arrête (l'app relance le moteur) ; 3) au redémarrage, AVANT de rien charger (fichiers non verrouillés),
# on affiche une page d'attente, on remplace le composant, puis le moteur démarre normalement.
_RP_ACTIF = _IS_WIN or os.environ.get("MLZ_TEST_REPARATION") == "1"
_RP_DIR = Path(__file__).resolve().parent
_RP_MK = _RP_DIR / ".mlz_reparation.json"
_RP_PORT = 8000
_RP_NUMPY = "numpy>=2.0,<2.6"      # OpenVINO refuse numpy 2.6 (sorti le 28/12/2026)
_RP_KW = {"creationflags": getattr(subprocess, "CREATE_NO_WINDOW", 0x08000000)} if _IS_WIN else {}
_RP_ETAT = {"etape": "verif", "echec": "", "detail": ""}
_RP_CLIC = threading.Event()
_RP_TESTS = {
    "numpy": "import numpy as n\nassert abs(float(n.linalg.inv(n.eye(3)).sum()) - 3.0) < 1e-6",
    "cv2": "import numpy as n, cv2\ncv2.cvtColor(n.zeros((4, 4, 3), 'uint8'), cv2.COLOR_BGR2GRAY)",
    "web": "import fastapi, uvicorn\nfrom fastapi.responses import HTMLResponse\ntry:\n import python_multipart\nexcept ImportError:\n import multipart",
}
_RP_PAGE = """<!doctype html><html><head><meta charset="utf-8"><title>MatchLyz</title><style>
*{box-sizing:border-box}body{margin:0;min-height:100vh;display:flex;align-items:center;justify-content:center;background:#0b0f0e;color:#eaf3ef;font-family:Montserrat,'Segoe UI',Arial,sans-serif}
.c{width:min(560px,88vw)}.l{font-size:26px;font-weight:800;letter-spacing:1px}.l b{color:#14F09A}
h1{font-size:28px;line-height:1.2;margin:34px 0 12px}p{font-size:16px;line-height:1.55;margin:0 0 14px;color:#b9cbc3}
.b{height:6px;border-radius:3px;background:#1b2622;overflow:hidden;margin:26px 0 12px}.b i{display:block;width:35%;height:100%;border-radius:3px;background:#14F09A;animation:g 1.4s ease-in-out infinite}
@keyframes g{0%{margin-left:-35%}100%{margin-left:100%}}#e{color:#eaf3ef;font-size:15px}
#d{display:none;margin:18px 0;padding:12px 14px;border-radius:10px;background:#141c19;font:12px/1.5 Consolas,Menlo,monospace;color:#b9cbc3;white-space:pre-wrap;word-break:break-word;max-height:170px;overflow:auto}
button{display:none;padding:13px 22px;border:0;border-radius:10px;background:#14F09A;color:#06100c;font:700 15px Montserrat,'Segoe UI',Arial,sans-serif;cursor:pointer}
</style></head><body><div class="c"><div class="l">MATCH<b>LYZ</b></div><h1 id="t"></h1><p id="p"></p><div class="b" id="b"><i></i></div><p id="e"></p><div id="d"></div><button id="r"></button></div><script>
var L=(navigator.language||'fr').slice(0,2),T={
fr:{t:"MatchLyz se remet en état",p:"Un élément de l'app est abîmé. MatchLyz le remplace tout seul : compte quelques minutes. Laisse l'app ouverte et l'ordinateur allumé.",
 verif:"Vérification…",telecharge:"Téléchargement de l'élément…",installe:"Mise en place…",outils:"Installation des outils d'analyse (plus long)…",demarre:"C'est réparé, MatchLyz démarre…",
 net:"Pas de connexion internet. MatchLyz reprendra tout seul dès qu'elle revient.",ft:"MatchLyz n'arrive pas à démarrer",fp:"La réparation automatique n'a pas suffi. Fais une photo de cet écran et envoie-la à MatchLyz.",r:"Réessayer"},
en:{t:"MatchLyz is repairing itself",p:"Part of the app is damaged. MatchLyz is replacing it on its own: allow a few minutes. Keep the app open and the computer on.",
 verif:"Checking…",telecharge:"Downloading the part…",installe:"Putting it in place…",outils:"Installing the analysis tools (takes longer)…",demarre:"Repaired, MatchLyz is starting…",
 net:"No internet connection. MatchLyz will carry on by itself as soon as it is back.",ft:"MatchLyz cannot start",fp:"The automatic repair was not enough. Take a photo of this screen and send it to MatchLyz.",r:"Try again"},
es:{t:"MatchLyz se está reparando",p:"Un elemento de la app está dañado. MatchLyz lo reemplaza solo: tarda unos minutos. Deja la app abierta y el ordenador encendido.",
 verif:"Comprobando…",telecharge:"Descargando el elemento…",installe:"Instalando…",outils:"Instalando las herramientas de análisis (tarda más)…",demarre:"Reparado, MatchLyz se inicia…",
 net:"Sin conexión a internet. MatchLyz seguirá solo en cuanto vuelva.",ft:"MatchLyz no consigue iniciarse",fp:"La reparación automática no ha bastado. Haz una foto de esta pantalla y envíala a MatchLyz.",r:"Reintentar"}};
var X=T[L]||T.fr;function $(i){return document.getElementById(i)}
function voir(s){var k=s.echec==='erreur';$('t').textContent=k?X.ft:X.t;$('p').textContent=k?X.fp:X.p;$('b').style.display=k?'none':'block';
 $('e').textContent=k?'':(s.echec==='net'?X.net:(X[s.etape]||''));$('d').style.display=k?'block':'none';$('d').textContent=s.detail||'';$('r').style.display=k?'inline-block':'none';}
$('r').textContent=X.r;$('r').onclick=function(){fetch('/reparation/relancer',{method:'POST'}).catch(function(){});voir({etape:'verif'});};
voir({etape:'verif'});
setInterval(function(){fetch('/alive',{cache:'no-store'}).then(function(r){if(r.status===200){location.reload();return;}return fetch('/reparation/etat',{cache:'no-store'}).then(function(q){return q.json()}).then(voir);}).catch(function(){});},1500);
</script></body></html>"""

def _rp_lire():
    try:
        d = json.loads(_RP_MK.read_text(encoding="utf-8"))
        return d if isinstance(d, dict) else {}
    except Exception:
        return {}

def _rp_ecrire(d):
    try: _RP_MK.write_text(json.dumps(d), encoding="utf-8")
    except Exception as e: print("réparation : note impossible :", e, flush=True)

def _rp_log(msg):
    """Journal à part : matchlyz_run.log est vidé par l'app à chaque lancement."""
    print("[réparation]", msg, flush=True)
    try:
        f = _RP_DIR / "mlz_reparation.log"
        if f.exists() and f.stat().st_size > 300000: f.unlink()
        with open(f, "a", encoding="utf-8") as h:
            h.write(time.strftime("%Y-%m-%d %H:%M:%S ") + str(msg) + "\n")
    except Exception:
        pass

def _rp_controle():
    """Contrôle dans CE processus : ces composants sont chargés de toute façon, donc aucun temps perdu."""
    for _n in ("numpy", "cv2", "web"):
        exec(_RP_TESTS[_n], {})

def _rp_tester(nom):
    """Contrôle dans un processus à part -> (ok, erreur)."""
    try:
        r = subprocess.run([_sys0.executable, "-c", _RP_TESTS[nom]], capture_output=True, timeout=300, cwd=str(_RP_DIR), **_RP_KW)
        if r.returncode == 0: return True, ""
        t = (r.stderr or b"").decode("utf-8", "replace").strip()
        return False, "%s : %s (code %s)" % (nom, t[-700:], r.returncode)
    except Exception as e:
        return False, "%s : %s" % (nom, e)

def _rp_pip(args, delai=2400):
    try:
        r = subprocess.run([_sys0.executable, "-m", "pip"] + args[:1] + ["--disable-pip-version-check", "--no-cache-dir", "--no-input", "-q"] + args[1:],
                           capture_output=True, timeout=delai, cwd=str(_RP_DIR), **_RP_KW)
        t = ((r.stderr or b"") + b"\n" + (r.stdout or b"")).decode("utf-8", "replace").strip()
        _rp_log("pip %s -> %s %s" % (" ".join(args), r.returncode, t[-500:] if r.returncode else ""))
        return r.returncode == 0, t[-700:]
    except Exception as e:
        _rp_log("pip %s -> %s" % (" ".join(args), e))
        return False, str(e)

def _rp_internet():
    """Simple prise de contact (pas de certificat à vérifier : pip s'en charge)."""
    try:
        import urllib.request as _u
        if _u.getproxies().get("https"): return True      # réseau avec proxy : on laisse pip essayer
    except Exception: pass
    import socket as _so
    for h in ("pypi.org", "files.pythonhosted.org"):
        try:
            _so.create_connection((h, 443), 12).close(); return True
        except Exception as e:
            _rp_log("internet (%s) : %s" % (h, e))
    return False

def _rp_paquets():
    """Dossier des composants, UNIQUEMENT s'il appartient au Python installé par MatchLyz (sinon None)."""
    try:
        import sysconfig
        p = Path(sysconfig.get_paths()["purelib"])
        m = _RP_DIR / "miniforge"
        for a in p.parents:
            if a.exists() and m.exists() and os.path.samefile(str(a), str(m)): return p
    except Exception as e:
        _rp_log("dossier des composants : %s" % e)
    return None

def _rp_retirer(motifs):
    """Retire un composant abîmé (le remplaçant est déjà téléchargé)."""
    site = _rp_paquets()
    if site is None: return
    for m in motifs:
        for p in list(site.glob(m)):
            for _i in range(4):
                try:
                    if p.is_dir(): shutil.rmtree(p)
                    elif p.exists(): p.unlink()
                    break
                except Exception as e:
                    if _i == 3: raise RuntimeError("impossible de retirer %s : %s" % (p.name, e))
                    time.sleep(3)

def _rp_remplacer(spec, motifs):
    """Télécharge D'ABORD, retire l'abîmé ENSUITE, installe depuis le disque : une coupure internet n'aggrave rien."""
    w = _RP_DIR / ".mlz_pieces"
    shutil.rmtree(w, ignore_errors=True)
    _RP_ETAT["etape"] = "telecharge"
    ok, err = _rp_pip(["download", "--no-deps", "--only-binary=:all:", "-d", str(w), spec])
    if not ok: return False, err
    _RP_ETAT["etape"] = "installe"
    _rp_retirer(motifs)
    pieces = [str(x) for x in w.glob("*.whl")]
    ok, err = _rp_pip(["install", "--no-deps", "--no-index", "--force-reinstall"] + pieces)
    shutil.rmtree(w, ignore_errors=True)
    return ok, err

def _rp_cycle():
    """Une tentative complète -> ('', '') si tout est bon, sinon ('net' | 'erreur', détail)."""
    import importlib.util as _iu
    _RP_ETAT.update(etape="verif", echec="", detail="")
    def _absent(m):
        try: return _iu.find_spec(m) is None
        except Exception: return True
    absents = [m for m in ("fastapi", "uvicorn", "numpy", "cv2", "ultralytics", "torch") if _absent(m)]
    etats = {n: _rp_tester(n) for n in ("numpy", "cv2", "web")}
    if not absents and all(v[0] for v in etats.values()): return "", ""
    _rp_log("absents=%s ; abîmés=%s" % (absents, [v[1] for v in etats.values() if not v[0]]))
    if not _rp_internet(): return "net", ""
    dernier = ""
    if len(absents) >= 2:      # l'installation de départ n'est pas allée au bout -> on la termine
        _RP_ETAT["etape"] = "outils"
        req = []
        for f in ("requirements-win.txt", "requirements.txt"):
            try:
                req = [l.strip() for l in (_RP_DIR / f).read_text(encoding="utf-8").splitlines()
                       if l.strip() and not l.strip().startswith("#") and "coremltools" not in l.lower()]
            except Exception: req = []
            if req: break
        if req:
            ok, dernier = _rp_pip(["install"] + req + [_RP_NUMPY], 5400)
            if not ok: ok, dernier = _rp_pip(["install"] + req, 5400)
    if not _rp_tester("numpy")[0]:
        ok, dernier = _rp_remplacer(_RP_NUMPY, ["numpy", "numpy.libs", "numpy-*.dist-info"])
        if not ok: ok, dernier = _rp_remplacer("numpy>=2.0", ["numpy", "numpy.libs", "numpy-*.dist-info"])
    if not _rp_tester("cv2")[0]:
        spec = "opencv-contrib-python"
        try:
            from importlib.metadata import version as _v
            spec += "==" + _v("opencv-contrib-python")
        except Exception: pass
        ok, dernier = _rp_remplacer(spec, ["cv2", "opencv_contrib_python-*.dist-info"])
        if not ok: ok, dernier = _rp_remplacer("opencv-contrib-python", ["cv2", "opencv_contrib_python-*.dist-info"])
    if not _rp_tester("web")[0]:
        _RP_ETAT["etape"] = "installe"
        ok, dernier = _rp_pip(["install", "--force-reinstall", "fastapi", "uvicorn", "python-multipart"])
    restes = [e for ok, e in (_rp_tester(n) for n in ("numpy", "cv2", "web")) if not ok]
    if restes:
        if not _rp_internet(): return "net", ""
        return "erreur", "\n".join(restes + ([dernier] if dernier else []))[-1800:]
    return "", ""

def _rp_serveur():
    """Petite page d'attente sur le port du moteur (bibliothèque standard seulement)."""
    from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
    class _H(BaseHTTPRequestHandler):
        def _rep(self, code, corps, typ):
            b = corps.encode("utf-8")
            self.send_response(code); self.send_header("Content-Type", typ + "; charset=utf-8")
            self.send_header("Content-Length", str(len(b))); self.send_header("Cache-Control", "no-store")
            self.end_headers(); self.wfile.write(b)
        def do_GET(self):
            p = self.path.split("?")[0]
            if p == "/alive": return self._rep(503, "{}", "application/json")
            if p == "/reparation/etat": return self._rep(200, json.dumps(_RP_ETAT), "application/json")
            self._rep(200, _RP_PAGE, "text/html")
        def do_POST(self):
            if self.path == "/reparation/relancer": _RP_CLIC.set(); return self._rep(200, "{}", "application/json")
            self._rep(503, "{}", "application/json")
        def log_message(self, *a): pass
    class _S(ThreadingHTTPServer):
        allow_reuse_address = not _IS_WIN
        daemon_threads = True
    for _i in range(20):
        try:
            srv = _S(("127.0.0.1", _RP_PORT), _H); break
        except OSError as e:
            if _i == 19: _rp_log("page d'attente impossible : %s" % e); return None
            time.sleep(1)
    threading.Thread(target=srv.serve_forever, kwargs={"poll_interval": 0.2}, daemon=True).start()
    return srv

def _rp_reparer(mk):
    srv = _rp_serveur()
    recents = [t for t in mk.get("essais", []) if time.time() - t < 86400]
    if len(recents) >= 3:      # déjà réparé 3 fois en 24 h sans succès -> on montre l'erreur au lieu de tourner en rond
        _RP_ETAT.update(echec="erreur", detail=str(mk.get("erreur", ""))[-1800:])
        _RP_CLIC.wait(); _RP_CLIC.clear(); recents = []
    while True:
        try: echec, detail = _rp_cycle()
        except Exception as e: echec, detail = "erreur", "%s\n%s" % (e, traceback.format_exc()[-900:])
        if not echec: break
        _rp_log("échec (%s) %s" % (echec, detail))
        _RP_ETAT.update(echec=echec, detail=detail)
        _RP_CLIC.wait(15 if echec == "net" else None); _RP_CLIC.clear()
    _RP_ETAT.update(etape="demarre", echec="", detail="")
    _rp_ecrire({"a_faire": False, "essais": recents + [time.time()], "erreur": mk.get("erreur", "")})
    _rp_log("réparation terminée, démarrage du moteur")
    if srv is not None:
        time.sleep(1.6); srv.shutdown(); srv.server_close()
    import importlib as _il; _il.invalidate_caches()

if __name__ == "__main__" and _RP_ACTIF:
    _rp_mk = _rp_lire()
    if _rp_mk.get("a_faire"): _rp_reparer(_rp_mk)
    try:
        _rp_controle()
    except Exception as _rp_e:
        _rp_mk = _rp_lire()
        _rp_mk.update(a_faire=True, erreur="%s: %s" % (type(_rp_e).__name__, _rp_e))
        _rp_ecrire(_rp_mk)
        _rp_log("composant abîmé -> réparation au prochain démarrage du moteur : " + _rp_mk["erreur"][:700])
        _sys0.exit(3)          # l'app relance le moteur en 1,5 s ; la réparation se fait avant tout chargement

from fastapi import FastAPI, UploadFile, File, Form
from fastapi.responses import HTMLResponse, JSONResponse, FileResponse, PlainTextResponse
from fastapi.middleware.cors import CORSMiddleware

BASE = Path(__file__).resolve().parent
# Dossier de TRAVAIL du moteur (cache des vidéos, rendus temporaires, sorties). Peut être placé sur un
# DISQUE EXTERNE via la variable MATCHLYZ_WORK_DIR -> le Mac ne se remplit plus avec les grosses vidéos.
# Repli AUTOMATIQUE sur le dossier local « jobs » si le chemin externe est absent/non inscriptible
# (disque débranché) -> l'app continue de fonctionner dans tous les cas.
def _pick_work_dir():
    ext = (os.environ.get("MATCHLYZ_WORK_DIR") or "").strip()
    # Fiabilité : si l'enveloppe (main.js) n'a pas passé la variable (ancienne app packagée), on lit
    # DIRECTEMENT le choix enregistré dans « engine-storage.txt » -> le disque externe est respecté
    # quel que soit le lanceur.
    if not ext:
        try:
            _sp = BASE / "engine-storage.txt"
            if _sp.exists():
                ext = _sp.read_text(encoding="utf-8").strip()
        except Exception:
            pass
    if ext:
        try:
            p = Path(ext)
            p.mkdir(parents=True, exist_ok=True)
            _t = p / ".mlz_wtest"
            _t.write_text("ok"); _t.unlink()
            print("Moteur : dossier de travail sur DISQUE EXTERNE ->", str(p), flush=True)
            return p
        except Exception as e:
            print("Dossier externe indisponible (", ext, ") -> repli local :", e, flush=True)
    return BASE / "jobs"
WORK = _pick_work_dir()
WORK.mkdir(parents=True, exist_ok=True)
# Version du MOTEUR : renvoyée à la fin du rendu pour vérifier que le serveur qui tourne est bien à jour
# (dessins en parallèle). Si le popup n'affiche PAS cette version, c'est qu'un ancien moteur est resté actif.
SERVER_VERSION = "s74-gpu-generique"
_LAST_ENC = "?"   # dernier encodeur vidéo utilisé (h264_videotoolbox = GPU, libx264 = CPU)
_LAST_WM = "?"    # dernier état filigrane : on=incrusté · none=aucun wm.png · fail=échec (vidéo d'origine gardée)
_LAST_WMERR = ""  # dernière erreur ffmpeg du filigrane (diagnostic)

# JOURNAL DE DIAGNOSTIC DU SUIVI (pour voir OÙ ça casse même si le moteur tombe). Écrit + vidé (flush) à
# chaque étape. Lisible via /track_diag ou le script DIAGNOSTIC-SUIVI.command.
_TRACK_DIAG = BASE / "_track_diag.log"
def _tlog(msg):
    try:
        with open(_TRACK_DIAG, "a", encoding="utf-8") as _f:
            _f.write(time.strftime("%H:%M:%S") + "  " + str(msg) + "\n")
            _f.flush()
    except Exception:
        pass

app = FastAPI(title="Foot Session Tracker")
app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_methods=["*"], allow_headers=["*"])

# s75 : un site web quelconque ouvert dans le navigateur ne doit pas pouvoir piloter le moteur
# (lire la sauvegarde, réécrire une vidéo…). Pas d'Origin (app Electron, outils locaux) = OK.
def _origin_ok(o):
    if not o or o == "null": return True
    try:
        from urllib.parse import urlparse as _up
        h = (_up(o).hostname or "").lower()
    except Exception:
        return False
    return h in ("127.0.0.1", "localhost", "::1", "matchlyz.com", "www.matchlyz.com") or h.endswith(".localhost")
_LIC_GATE = {"t": 0.0, "r": None}
_LIC_FREE = ("/license/", "/alive", "/status/", "/calib_progress", "/render_progress", "/vid_status/", "/have/",
             "/part_size/", "/cancel/", "/calib_cancel", "/render_cancel", "/import_convert_cancel", "/backup_",
             "/engine_diag", "/ai_status", "/studio")
_LIC_PRO = ("/track1", "/detect", "/autocal", "/snap_manual", "/calibrate_clip", "/calibrate_smart",
            "/propagate_calib", "/upload", "/shots", "/ai_debug", "/pnl_")
def _lic_gate_state():
    now = time.time()
    if _LIC_GATE["r"] is None or now - _LIC_GATE["t"] > 600:
        try: _LIC_GATE["r"] = license_status()
        except Exception: _LIC_GATE["r"] = {"ok": True, "offline": True}
        _LIC_GATE["t"] = now
    return _LIC_GATE["r"]
def _lic_gate_reset():
    _LIC_GATE["r"] = None

@app.middleware("http")
async def _origin_guard(request, call_next):
    if not _origin_ok(request.headers.get("origin")):
        return JSONResponse({"error": "origine refusée"}, status_code=403)
    # s77 : sans licence valide, le moteur ne calcule rien (pages, fichiers et licence restent accessibles)
    _pth = request.url.path or "/"
    if LICENSE_SERVER_URL and request.method == "POST" and not _pth.startswith(_LIC_FREE):
        import anyio
        _st = await anyio.to_thread.run_sync(_lic_gate_state)
        if not (isinstance(_st, dict) and _st.get("ok")):
            return JSONResponse({"error": "licence", "detail": (_st or {}).get("error")}, status_code=402)
        if _pth.startswith(_LIC_PRO) and _st.get("tier") == "essentiel":
            return JSONResponse({"error": "pro_requis"}, status_code=402)
    return await call_next(request)

JOBS = {}
VID = WORK / "_videos"; VID.mkdir(exist_ok=True)
VKEYS = {}   # vkey -> chemin de la vidéo en cache (upload une seule fois)

def _prune_video_cache(max_gb=20.0):
    """PLAFOND DU CACHE (façon cloud_media_cache de LiveTag) : garde le dossier _videos sous une taille max.
    - supprime d'abord les uploads interrompus (.part) de plus de 2 h ;
    - puis, si le cache dépasse le plafond, enlève les COPIES les plus ANCIENNES (jamais touchées depuis >30 min)
      jusqu'à repasser sous le plafond. Les vidéos RÉFÉRENCÉES (lecture directe) vivent à leur vrai emplacement,
      PAS dans _videos -> elles ne sont jamais supprimées par ce nettoyage."""
    try:
        now = time.time()
        files = []
        for f in VID.glob("*"):
            try:
                if not f.is_file():
                    continue
                st = f.stat()
                # .part interrompu depuis plus de 2 h -> on jette
                if f.name.endswith(".part") and (now - st.st_mtime) > 7200:
                    try: f.unlink()
                    except Exception: pass
                    continue
                files.append((f, st.st_size, st.st_mtime))
            except Exception:
                pass
        total = sum(s for _, s, _ in files)
        cap = max_gb * (1024 ** 3)
        if total <= cap:
            return
        # du plus ANCIEN au plus récent ; on garde ceux touchés il y a < 30 min (peut-être en cours d'usage)
        files.sort(key=lambda x: x[2])
        for f, sz, mt in files:
            if total <= cap:
                break
            if (now - mt) < 1800:
                continue
            try:
                f.unlink()
                # on retire aussi les clés qui pointaient dessus
                for k, v in list(VKEYS.items()):
                    if v == str(f):
                        VKEYS.pop(k, None)
                total -= sz
                print("Cache moteur : fichier ancien supprimé (plafond) ->", f.name, flush=True)
            except Exception:
                pass
    except Exception as e:
        try: print("prune cache err:", e, flush=True)
        except Exception: pass

def _prune_rec_cache(max_gb=3.0):
    """PLAFOND du dossier _rec (façon LiveTag). Dans _rec vivent surtout les VIDÉOS DE MONTAGE rendues (une par
    « Rendre »), qui s'accumulent au fil des générations. On garde _rec sous une taille max en retirant les plus
    ANCIENNES (jamais celles touchées depuis <30 min -> jamais le rendu en cours). La vidéo du DIRECT, elle,
    n'est PLUS copiée ici (Phase C : fichier référencé à son emplacement d'origine)."""
    try:
        rec = globals().get("REC")
        if not rec:
            return
        now = time.time(); files = []
        for f in rec.glob("*"):
            try:
                if not f.is_file():
                    continue
                st = f.stat()
                if f.name.endswith(".part") and (now - st.st_mtime) > 7200:
                    try: f.unlink()
                    except Exception: pass
                    continue
                files.append((f, st.st_size, st.st_mtime))
            except Exception:
                pass
        total = sum(s for _, s, _ in files)
        cap = max_gb * (1024 ** 3)
        if total <= cap:
            return
        files.sort(key=lambda x: x[2])   # du plus ancien au plus récent
        for f, sz, mt in files:
            if total <= cap:
                break
            if (now - mt) < 1800:   # touché il y a < 30 min -> peut-être le montage en cours, on garde
                continue
            try:
                f.unlink(); total -= sz
                print("Cache _rec : ancien montage supprimé (plafond) ->", f.name, flush=True)
            except Exception:
                pass
    except Exception as e:
        try: print("prune rec err:", e, flush=True)
        except Exception: pass

# ===== LICENCE / ACTIVATION (additif — INACTIF tant que LICENSE_SERVER_URL est vide) =====
import urllib.request as _ulr, urllib.parse as _ulp, platform as _plat
LICENSE_SERVER_URL = os.environ.get("LICENSE_SERVER_URL", "").rstrip("/")  # LOCAL: portail desactive (defaut vide). Client: definir la variable au lancement.
LICENSE_API_KEY = os.environ.get("LICENSE_API_KEY", "").strip()  # clé publiable Supabase (backend licence RPC)
# Config licence par FICHIER (licence.json dans le moteur) -> activable sans rebuild de l'app.
if not LICENSE_SERVER_URL:
    try:
        _lc = json.loads((BASE / "licence.json").read_text())
        LICENSE_SERVER_URL = (_lc.get("server_url") or "").rstrip("/")
        if not LICENSE_API_KEY:
            LICENSE_API_KEY = (_lc.get("api_key") or "").strip()
    except Exception:
        pass
_LIC_FILE = BASE / ".license.json"

def _machine_id():
    mid = None
    try:
        if _plat.system() == "Darwin":
            out = subprocess.check_output(["ioreg", "-rd1", "-c", "IOPlatformExpertDevice"], text=True)
            m = re.search(r'"IOPlatformUUID"\s*=\s*"([^"]+)"', out)
            if m: mid = m.group(1)
    except Exception:
        mid = None
    if not mid:
        try:
            if _LIC_FILE.exists(): mid = json.loads(_LIC_FILE.read_text()).get("mid")
        except Exception: mid = None
        if not mid and _plat.system() == "Windows":   # s77 : identifiant stable du PC (ne change pas en supprimant un fichier)
            try:
                import winreg as _wr
                _k = _wr.OpenKey(_wr.HKEY_LOCAL_MACHINE, r"SOFTWARE\Microsoft\Cryptography", 0, _wr.KEY_READ | getattr(_wr, "KEY_WOW64_64KEY", 0))
                _g = _wr.QueryValueEx(_k, "MachineGuid")[0]
                if _g: mid = "win-" + str(_g).strip().lower()
            except Exception:
                mid = None
        if not mid: mid = uuid.uuid4().hex
    return mid

def _hw_mid():
    """s78 : identifiant matériel seul (jamais lu dans un fichier modifiable). None si indisponible."""
    try:
        if _plat.system() == "Darwin":
            out = subprocess.check_output(["ioreg", "-rd1", "-c", "IOPlatformExpertDevice"], text=True)
            m = re.search(r'"IOPlatformUUID"\s*=\s*"([^"]+)"', out)
            return m.group(1) if m else None
        if _plat.system() == "Windows":
            import winreg as _wr
            _k = _wr.OpenKey(_wr.HKEY_LOCAL_MACHINE, r"SOFTWARE\Microsoft\Cryptography", 0, _wr.KEY_READ | getattr(_wr, "KEY_WOW64_64KEY", 0))
            _g = _wr.QueryValueEx(_k, "MachineGuid")[0]
            return ("win-" + str(_g).strip().lower()) if _g else None
    except Exception:
        return None
    return None

def _lic_load():
    try: return json.loads(_LIC_FILE.read_text())
    except Exception: return {}

def _lic_save(d):
    try:
        cur = _lic_load(); cur.update(d); _LIC_FILE.write_text(json.dumps(cur))
    except Exception: pass
    try: _LIC_GATE["r"] = None
    except Exception: pass

import ssl as _ssl
def _lic_ctx():
    try:
        import certifi as _certifi
        return _ssl.create_default_context(cafile=_certifi.where())
    except Exception:
        try:
            return _ssl.create_default_context()
        except Exception:
            return None

def _lic_post(path, data, verified_only=False):
    # Backend Supabase (RPC) : corps JSON + clé publiable dans les en-têtes.
    body = json.dumps(data).encode()
    req = _ulr.Request(LICENSE_SERVER_URL + path, data=body)
    req.add_header("Content-Type", "application/json")
    if LICENSE_API_KEY:
        req.add_header("apikey", LICENSE_API_KEY)
        req.add_header("Authorization", "Bearer " + LICENSE_API_KEY)
    try:
        with _ulr.urlopen(req, timeout=30, context=_lic_ctx()) as r:
            return json.loads(r.read().decode())
    except _ulr.HTTPError as e:
        # Réponse HTTP (404/402/409...) : on lit quand même le corps JSON du serveur.
        try:
            return json.loads(e.read().decode())
        except Exception:
            raise
    except Exception:
        if verified_only: raise   # s77 : vérification de licence -> jamais sans contrôle du certificat
        # Repli macOS (certificats système non installés) : contexte non vérifié, TLS toujours chiffré.
        _unv = _ssl.create_default_context(); _unv.check_hostname = False; _unv.verify_mode = _ssl.CERT_NONE
        with _ulr.urlopen(req, timeout=30, context=_unv) as r:
            return json.loads(r.read().decode())

@app.get("/license/machine")
def license_machine():
    return {"machine_id": _machine_id(), "machine_name": _plat.node(), "configured": bool(LICENSE_SERVER_URL)}

@app.post("/license/activate")
def license_activate(code: str = Form(...)):
    if not LICENSE_SERVER_URL: return {"ok": True, "disabled": True}
    mid = _machine_id()
    try:
        r = _lic_post("/rpc/mlz_activate", {"p_code": code.strip().upper(), "p_machine_id": mid, "p_machine_name": _plat.node()})
    except Exception:
        return JSONResponse({"ok": False, "error": "serveur_injoignable"}, status_code=503)
    if r.get("ok"): _lic_save({"code": code.strip().upper(), "mid": mid, "tier": (r.get("tier") or "pro"), "last_ok": time.time(), "exp": r.get("expires_at"), "kind": r.get("kind"), "trial": False})
    return r

@app.post("/license/trial")
def license_trial(email: str = Form(...)):
    if not LICENSE_SERVER_URL: return {"ok": True, "disabled": True}
    mid = _hw_mid() or _machine_id()   # s78 : l'essai est lié au matériel
    try:
        r = _lic_post("/rpc/mlz_trial", {"p_email": email.strip(), "p_machine_id": mid, "p_machine_name": _plat.node()})
    except Exception:
        return JSONResponse({"ok": False, "error": "serveur_injoignable"}, status_code=503)
    if r.get("ok"):
        _lic_save({"code": r.get("code"), "mid": mid, "trial": True, "tier": (r.get("tier") or "pro"), "last_ok": time.time(), "exp": r.get("expires_at"), "kind": "trial"})
    return r

@app.get("/license/status")
def license_status_route():
    r = license_status(); _LIC_GATE["r"] = r; _LIC_GATE["t"] = time.time(); return r

def license_status():
    if not LICENSE_SERVER_URL: return {"ok": True, "disabled": True}
    code = _lic_load().get("code")
    if not code: return {"ok": False, "error": "non_active"}
    try:
        r = _lic_post("/rpc/mlz_check", {"p_code": code, "p_machine_id": _machine_id()}, verified_only=True)
        # s69 : on mémorise l'offre (essentiel / pro) pour le mode hors-ligne
        if isinstance(r, dict) and r.get("ok") and r.get("kind") == "trial":   # s78 : essai = ce PC-là, matériel compris
            _hw = _hw_mid()
            if _hw and _hw != _machine_id():
                return {"ok": False, "error": "essai_deja_utilise_ordinateur"}
        if isinstance(r, dict) and r.get("ok"):
            _lic_save({"tier": (r.get("tier") or "pro"), "last_ok": time.time(), "exp": r.get("expires_at"), "kind": r.get("kind")})
        # s75 : réponse sans verdict (erreur 4xx/5xx du serveur de licences, maintenance…) = comme hors-ligne
        if not (isinstance(r, dict) and "ok" in r):
            return _lic_offline()
        return r
    except Exception:
        # tolérance hors-ligne : déjà activé -> on laisse travailler, mais pas indéfiniment (s77)
        return _lic_offline()

_LIC_GRACE_DAYS = 14
def _lic_offline():
    """s77 : sans réponse du serveur de licences -> on laisse travailler au plus 14 jours depuis la dernière
    vérification réussie, et jamais au-delà de la date de fin (essai terminé = bloqué même hors-ligne)."""
    d = _lic_load()
    now = time.time()
    last = d.get("last_ok")
    if not last:   # installations d'avant s77 : le délai démarre maintenant
        last = now; _lic_save({"last_ok": now})
    exp = d.get("exp")
    if exp:
        try:
            from datetime import datetime as _dt
            if _dt.fromisoformat(str(exp).replace("Z", "+00:00")).timestamp() < now:
                return {"ok": False, "error": ("essai_termine" if d.get("trial") or d.get("kind") == "trial" else "expire")}
        except Exception:
            pass
    if now - float(last) > _LIC_GRACE_DAYS * 86400:
        return {"ok": False, "error": "serveur_injoignable"}
    return {"ok": True, "offline": True, "tier": (d.get("tier") or "pro")}

@app.post("/license/release")
def license_release():
    if not LICENSE_SERVER_URL: return {"ok": True, "disabled": True}
    d = _lic_load(); code = d.get("code")
    if code:
        try: _lic_post("/rpc/mlz_release", {"p_code": code, "p_machine_id": _machine_id()})
        except Exception: pass
    _lic_save({"code": None}); _lic_gate_reset(); return {"ok": True}

def cut_segment(src, t0, dur, outp):
    """Découpe rapide [t0, t0+dur] avec ffmpeg (seek rapide + ré-encodage léger)."""
    try:
        import imageio_ffmpeg
        ff = imageio_ffmpeg.get_ffmpeg_exe()
    except Exception:
        ff = "ffmpeg"
    cmd = [ff, "-y", "-ss", f"{t0:.3f}", "-i", str(src), "-t", f"{dur:.3f}",
           "-an", "-c:v", "libx264", "-preset", "ultrafast", "-pix_fmt", "yuv420p", str(outp)]
    try:
        subprocess.run(cmd, capture_output=True, timeout=600)
    except Exception:
        return None
    return str(outp) if (os.path.exists(outp) and os.path.getsize(outp) > 0) else None

def _in_poly(x, y, poly):
    if not poly or len(poly) < 3: return True
    inside = False; n = len(poly); j = n - 1
    for i in range(n):
        xi, yi = poly[i]; xj, yj = poly[j]
        if ((yi > y) != (yj > y)) and (x < (xj - xi) * (y - yi) / ((yj - yi) or 1e-9) + xi):
            inside = not inside
        j = i
    return inside
def _inflate_poly(poly, m=1.15):
    # Agrandit le polygone autour de son centre (marge de sécurité pour ne pas couper les joueurs au bord).
    if not poly or len(poly) < 3 or m == 1.0:
        return poly
    cx = sum(p[0] for p in poly) / len(poly); cy = sum(p[1] for p in poly) / len(poly)
    return [[cx + (p[0] - cx) * m, cy + (p[1] - cy) * m] for p in poly]
def _parse_poly(s):
    try:
        import json as _j
        p = _j.loads(s) if s else None
        if p and len(p) >= 3:
            return [[float(a[0]), float(a[1])] for a in p]
    except Exception:
        pass
    return None
def _parse_cals(s):
    # liste [{t, poly:[[x,y],...]}, ...] triée par t (calibrations multi-plans)
    try:
        import json as _j
        arr = _j.loads(s) if s else None
        out = []
        for c in (arr or []):
            pg = c.get("poly")
            if pg and len(pg) >= 3:
                out.append({"t": float(c.get("t", 0.0)),
                            "poly": [[float(a[0]), float(a[1])] for a in pg]})
        out.sort(key=lambda c: c["t"])
        return out or None
    except Exception:
        return None
def _poly_at(cals, t):
    # polygone du dernier point-clé dont t<=instant (sinon le plus proche)
    if not cals:
        return None
    best = None
    for c in cals:
        if c["t"] <= t + 1e-6 and (best is None or c["t"] > best["t"]):
            best = c
    if best is None:
        best = min(cals, key=lambda c: abs(c["t"] - t))
    return best["poly"]
_MODELS = {}
def get_model(name):
    if name not in _MODELS:
        from ultralytics import YOLO
        _MODELS[name] = YOLO(name)
    return _MODELS[name]

# ---- DETECTION JOUEURS (suivi) — SEPARE du calibrage (ne touche pas calibrate_smart/propagate) ----
_PLAYER_MODEL = {}
# VERROU D'INFÉRENCE GPU : le GPU Apple (Metal/MPS) n'est PAS sûr en accès simultané. Deux prédictions YOLO
# lancées en même temps (ex. deux détections concurrentes) corrompent le tampon de commandes Metal et TUENT
# le moteur. Ce verrou sérialise toutes les inférences -> une seule à la fois -> plus de crash GPU.
_INFER_LOCK = threading.Lock()
# PENDANT UN SUIVI IA : compteur de suivis/calibrages en cours. Tant qu'il est > 0, on INTERDIT tout job
# ffmpeg GPU (VideoToolbox) en arrière-plan (proxys de montage _seekI3, conversions…) : deux clients Metal
# simultanés (modèle IA + encodeur vidéo GPU) = « command encoder already encoding » -> moteur tué. Les jobs
# ffmpeg basculent alors en CPU (libx264) le temps du suivi. _gpu_busy() est lu par les constructeurs de proxy.
_SUIVI_ACTIVE = 0
_SUIVI_LOCK = threading.Lock()
# UN SEUL JOB IA À LA FOIS : la calibration (calibrate_smart) et le suivi joueur (run_track1) sont des jobs
# GPU distincts sur des threads distincts. Sur Mac Apple, les faire tourner EN MÊME TEMPS (même avec les
# prédictions verrouillées) corrompt le tampon de commandes Metal (chargement d'un modèle pendant l'inférence
# d'un autre…) -> « setCurrentCommandEncoder » -> moteur tué. Ce mutex garantit qu'un seul job IA s'exécute à
# la fois : le second ATTEND la fin du premier. Fini les deux utilisateurs GPU simultanés.
_AI_JOB_LOCK = threading.Lock()
def _suivi_enter(tick=None, cancelled=None):
    """Attend son tour (un seul job IA à la fois). s75 : annulable pendant l'attente (renvoie False) et
    `tick` appelé toutes les 2 s -> l'app voit que le job est en file, pas planté."""
    global _SUIVI_ACTIVE
    while not _AI_JOB_LOCK.acquire(timeout=2.0):
        try:
            if cancelled and cancelled(): return False
        except Exception: pass
        try:
            if tick: tick()
        except Exception: pass
    try:
        if cancelled and cancelled():
            _AI_JOB_LOCK.release(); return False
    except Exception: pass
    with _SUIVI_LOCK: _SUIVI_ACTIVE += 1
    return True
def _ai_exclusive(fn):
    """s73b : route GPU -> attend qu'aucun autre job IA (calibrage, suivi, détection) ne tourne."""
    import functools as _ft, inspect as _insp
    if _insp.iscoroutinefunction(fn):
        @_ft.wraps(fn)
        async def _aw(*a, **k):
            import anyio
            await anyio.to_thread.run_sync(_suivi_enter)
            try: return await fn(*a, **k)
            finally: _suivi_exit()
        return _aw
    @_ft.wraps(fn)
    def _w(*a, **k):
        _suivi_enter()
        try: return fn(*a, **k)
        finally: _suivi_exit()
    return _w
def _suivi_exit():
    global _SUIVI_ACTIVE
    with _SUIVI_LOCK: _SUIVI_ACTIVE = max(0, _SUIVI_ACTIVE - 1)
    try: _AI_JOB_LOCK.release()
    except Exception: pass
def _gpu_busy():
    with _SUIVI_LOCK: return _SUIVI_ACTIVE > 0
_CAL_KEEP = [0]   # s68 : >0 pendant un calibrage -> on GARDE la mémoire GPU entre les images (vidée une fois à la fin)
def _gpu_sync():
    """Force le GPU Apple à TERMINER le calcul en cours avant de rendre la main. Sans ça, une prédiction peut
    rendre la main pendant que le GPU travaille encore -> la suivante démarre dessus -> « command encoder
    already encoding » -> moteur tué. À appeler dans le verrou, juste après chaque predict.
    s68 : pendant un calibrage, on ne VIDE plus la mémoire GPU 3 fois par image (tout devait être réalloué à
    l'image suivante, très lent sur un Mac à mémoire limitée) : la synchro reste, le vidage se fait une fois à la fin."""
    try:
        import torch
        if hasattr(torch, "mps") and torch.backends.mps.is_available():
            torch.mps.synchronize()
            if _CAL_KEEP[0] <= 0:
                try: torch.mps.empty_cache()   # libère la mémoire GPU accumulée -> évite la saturation au recalage
                except Exception: pass
    except Exception:
        pass
def _gpu_free():
    try:
        import torch
        if hasattr(torch, "mps") and torch.backends.mps.is_available():
            torch.mps.synchronize(); torch.mps.empty_cache()
    except Exception:
        pass
# s73 — PC WINDOWS SANS CARTE NVIDIA : PyTorch y tourne sur le PROCESSEUR seul (le Mac, lui, utilise le
# Neural Engine). Le détecteur joueurs y était donc 10 à 30x plus lent. Deux remèdes :
#  1) OpenVINO (Intel) : même modèle, exécuté 2 à 4x plus vite sur processeur Intel/AMD (et sur la puce
#     graphique Intel intégrée si présente). Préparé UNE fois en arrière-plan (~1 min), puis réutilisé.
#  2) en attendant / à défaut : détection à 640 au lieu de 960 sur processeur (~2x plus rapide).
_OV_PLAYER = ("yolo11m.pt", 960)
_OV_LOCK = threading.Lock()
_OV_STATE = {"msg": ""}
def _ov_dir(p=None):
    return BASE / (os.path.splitext(os.path.basename(p or _OV_PLAYER[0]))[0] + "_openvino_model")
def _ov_ready():
    try:
        d = _ov_dir()
        return d.is_dir() and (d / ".mlz_ok").exists() and any(d.glob("*.xml"))
    except Exception:
        return False
def _ov_available():
    try:
        import importlib.util as _iu
        return _iu.find_spec("openvino") is not None
    except Exception:
        return False
def _ov_prepare():
    """Exporte UNE FOIS le détecteur joueurs vers OpenVINO, puis le VALIDE (chargement + 1 détection)."""
    with _OV_LOCK:
        if _ov_ready(): return True
        if not _ov_available(): return False
        try:
            from ultralytics import YOLO
            pt = BASE / _OV_PLAYER[0]
            if not pt.exists():
                _OV_STATE["msg"] = "modèle %s absent" % _OV_PLAYER[0]; return False
            _OV_STATE["msg"] = "préparation…"
            print("Accélération PC : préparation du détecteur joueurs OpenVINO (une seule fois, ~1 min)…", flush=True)
            outp = YOLO(str(pt)).export(format="openvino", imgsz=_OV_PLAYER[1], half=False, dynamic=False, verbose=False)
            d = _ov_dir()
            if outp and os.path.isdir(str(outp)):
                d = Path(str(outp))
            import numpy as _np
            m = YOLO(str(d), task="detect")
            m.predict(_np.zeros((540, 960, 3), dtype="uint8"), imgsz=_OV_PLAYER[1], verbose=False)
            (_ov_dir() if _ov_dir().is_dir() else d).joinpath(".mlz_ok").write_text("ok")
            _OV_STATE["msg"] = "prêt"
            print("Accélération PC : détecteur joueurs OpenVINO PRÊT ✅ ->", d.name, flush=True)
            return _ov_ready()
        except Exception as e:
            _OV_STATE["msg"] = "échec : %s" % e
            print("Accélération PC (OpenVINO) indisponible :", e, flush=True)
            return False
def _pip_contraintes():
    """s99 : fige tous les composants déjà installés -> pip ne peut rien remplacer pendant que le moteur tourne."""
    from importlib.metadata import distributions
    vus = {}
    for d in distributions():
        try:
            n, v = str(d.metadata["Name"] or ""), str(d.version or "")
            k = re.sub(r"[-_.]+", "-", n).lower()
            if k and k not in vus and re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]*", n) and re.fullmatch(r"\d+(\.\d+)*((a|b|rc)\d+)?(\.post\d+)?(\.dev\d+)?(\+[A-Za-z0-9.]+)?", v):
                vus[k] = "%s==%s" % (n, v)
        except Exception:
            pass
    f = BASE / ".mlz_contraintes.txt"
    f.write_text("\n".join(sorted(vus.values())) + "\n", encoding="utf-8")
    return str(f)

def _torch_utilisable():
    """s99 : essai de PyTorch dans un processus À PART. Sur un processeur trop ancien, le charger ferme le moteur
    d'un coup, sans message : l'essai évite que la préparation automatique arrête l'app 25 s après l'ouverture."""
    mk = BASE / ".mlz_torch_ok"
    if mk.exists(): return True
    try:
        _kw = {"creationflags": getattr(subprocess, "CREATE_NO_WINDOW", 0x08000000)} if _IS_WIN else {}
        r = subprocess.run([_sys0.executable, "-c", "import torch; torch.zeros(4).sum().item()"], capture_output=True, timeout=600, **_kw)
        if r.returncode == 0:
            try: mk.write_text("1")
            except Exception: pass
            return True
        print("Accélération PC : PyTorch inutilisable sur ce PC (code %s) %s" % (r.returncode, (r.stderr or b"")[-300:]), flush=True)
    except Exception as e:
        print("Accélération PC : essai de PyTorch impossible :", e, flush=True)
    return False

def _ov_bg_prepare():
    """Windows : en arrière-plan, installe OpenVINO (si absent) puis prépare le détecteur accéléré.
    Ne fait RIEN si une carte NVIDIA est utilisée (déjà rapide) ou si c'est déjà prêt."""
    try:
        if pick_device() != "cpu" or _ov_ready():
            return
        if not _ov_available():
            mk = BASE / ".ov_pip_try"
            try:
                if mk.exists() and (time.time() - mk.stat().st_mtime) < 86400:
                    return   # déjà tenté il y a moins de 24 h
                mk.write_text(str(time.time()))
            except Exception:
                pass
            _OV_STATE["msg"] = "installation d'OpenVINO…"
            print("Accélération PC : installation d'OpenVINO en arrière-plan…", flush=True)
            _kw = {}
            if _IS_WIN:
                _kw["creationflags"] = getattr(subprocess, "CREATE_NO_WINDOW", 0x08000000)
            r = subprocess.run([_sys0.executable, "-m", "pip", "install", "--disable-pip-version-check", "-q",
                                "--no-deps", "openvino>=2024.0.0", "openvino-telemetry"], capture_output=True, timeout=1800, **_kw)   # s99 : --no-deps = ne touche pas à numpy
            if r.returncode != 0:
                _OV_STATE["msg"] = "installation OpenVINO échouée"
                print("Accélération PC : installation OpenVINO échouée :", (r.stderr or b"")[-300:], flush=True)
                return
            try:
                import importlib as _il; _il.invalidate_caches()
            except Exception:
                pass
        _ov_prepare()
    except Exception as e:
        print("Accélération PC :", e, flush=True)

def get_player_model():
    try:   # s73 : l'accélération OpenVINO vient d'être prête -> on quitte le modèle PyTorch-processeur
        _m0 = _PLAYER_MODEL.get("m")
        if _m0 is not None and getattr(_m0, "_cpu_pt", False) and _ov_ready():
            _PLAYER_MODEL.pop("m", None)
    except Exception:
        pass
    if "m" not in _PLAYER_MODEL:
        from ultralytics import YOLO
        mdl = None
        # 1) CoreML (Neural Engine) — chaque .mlpackage est figé à sa taille d'export.
        #    yolov8x exporté à 1280 = le plus précis ; replis 640 si seuls m/n existent.
        # Le détecteur SPÉCIALISÉ FOOT (classes 0:ballon 1:gardien 2:joueur 3:arbitre, @1280) d'abord :
        # entraîné foot + haute résolution -> détecte bien plus de joueurs. Puis replis COCO (classe 0).
        # _pcls = indices des classes "joueur" à garder pour CE modèle.
        for c, sz, pc in (("football-player-detection.mlpackage", 1280, [1, 2, 3]),
                          ("yolov8x.mlpackage", 1280, [0]),
                          ("yolov8m.mlpackage", 640, [0]),
                          ("yolov8n.mlpackage", 640, [0])):
            if os.path.exists(c):
                try:
                    mdl = YOLO(c, task="detect"); mdl._coreml = True; mdl._imgsz = sz; mdl._pcls = pc
                    print("Suivi joueur : CoreML (Neural Engine) ->", c, "@", sz, "classes joueur", pc); break
                except Exception as e:
                    print("CoreML chargement echec (", c, "), repli :", e); mdl = None
        # 2) repli PyTorch — modèle MODÉRÉ (yolo11m @ 960) : yolov8x @ 1280 faisait planter le GPU Metal d'un
        #    M1 8 Go (tampon de commandes corrompu). yolo11m est ~3x plus léger et tient sur ce GPU. Replis plus légers.
        _dev0 = pick_device()
        if mdl is None and _dev0 == "cpu" and _ov_ready():
            try:
                _d = _ov_dir()
                mdl = YOLO(str(_d), task="detect"); mdl._coreml = False; mdl._nodev = True; mdl._ov = True
                mdl._imgsz = _OV_PLAYER[1]; mdl._pcls = [0]
                print("Suivi joueur : OpenVINO (PC accéléré) ->", _d.name, "@", _OV_PLAYER[1], flush=True)
            except Exception as e:
                print("OpenVINO chargement échec, repli PyTorch :", e, flush=True); mdl = None
        if mdl is None:
            for p, sz in (("yolo11m.pt", 960), ("yolov8m.pt", 960), ("yolo11s.pt", 640), ("yolov8n.pt", 640)):
                try:
                    if _dev0 == "cpu": sz = min(sz, 640)   # s73 : processeur seul -> 640 (~2x plus rapide)
                    mdl = YOLO(p); mdl._coreml = False; mdl._imgsz = sz; mdl._pcls = [0]
                    mdl._cpu_pt = (_dev0 == "cpu")
                    print("Suivi joueur : PyTorch ->", p, "@", sz, "(", _dev0, ")"); break
                except Exception as e:
                    print("PT chargement echec (", p, "):", e); mdl = None
        _PLAYER_MODEL["m"] = mdl
    return _PLAYER_MODEL["m"]
_DET_SPEED = [0, 0.0]
def _pred_kw(model, imgsz, device):
    sz = getattr(model, "_imgsz", None) or imgsz
    if getattr(model, "_coreml", False) or getattr(model, "_nodev", False):
        return dict(imgsz=sz)
    return dict(imgsz=sz, device=device)

# ---- Calibration IA : modèle YOLOv8-pose de détection du terrain (32 points-clés) ----
# Poids Roboflow "football-pitch-detection" (YOLOv8x-pose). Ordre des points-clés =
# SoccerPitchConfiguration.vertices, ici exprimés dans le repère terrain 105x68 (mètres).
_FIELD_MODEL = None
FIELD_KP_PATH = BASE / "football-pitch-detection.pt"
FIELD_KP_GID = "1Ma5Kt86tgpdjCTKfum79YMgNnSjcoOyf"
FIELD_KP_MAP = [
    (0, 0), (0, 13.84), (0, 24.84), (0, 43.16), (0, 54.16), (0, 68),
    (5.5, 24.84), (5.5, 43.16), (11, 34),
    (16.5, 13.84), (16.5, 24.84), (16.5, 43.16), (16.5, 54.16),
    (52.5, 0), (52.5, 24.85), (52.5, 43.15), (52.5, 68),
    (88.5, 13.84), (88.5, 24.84), (88.5, 43.16), (88.5, 54.16),
    (94, 34), (99.5, 24.84), (99.5, 43.16),
    (105, 0), (105, 13.84), (105, 24.84), (105, 43.16), (105, 54.16), (105, 68),
    (43.35, 34), (61.65, 34),
]
def get_field_model():
    global _FIELD_MODEL
    if _FIELD_MODEL is not None:
        return _FIELD_MODEL
    # NEURAL ENGINE (CoreML) en priorité : accélère le placement des ancres (mêmes poids -> même précision).
    # Repli automatique sur PyTorch si le .mlpackage n'existe pas ou se charge mal.
    try:
        _ML = BASE / "football-pitch-detection.mlpackage"
        if _ML.exists():
            from ultralytics import YOLO
            m = YOLO(str(_ML), task="pose"); m._coreml = True; m._imgsz = 1280
            _FIELD_MODEL = m
            print("Calibration terrain : CoreML (Neural Engine) ->", _ML.name, flush=True)
            return _FIELD_MODEL
    except Exception as e:
        print("Terrain CoreML indisponible -> repli PyTorch :", e, flush=True)
    if not FIELD_KP_PATH.exists():
        try:
            import gdown
            gdown.download(id=FIELD_KP_GID, output=str(FIELD_KP_PATH), quiet=False)
        except Exception as e:
            print("Téléchargement modèle terrain IA échoué:", e)
            return None
    if not FIELD_KP_PATH.exists():
        return None
    try:
        from ultralytics import YOLO
        _FIELD_MODEL = YOLO(str(FIELD_KP_PATH))
    except Exception as e:
        print("Chargement modèle terrain IA échoué:", e)
        return None
    return _FIELD_MODEL
def ai_field_pts(im, conf=0.4, min_inliers=15):
    """Détecte les points-clés du terrain, PUIS valide géométriquement par homographie
    RANSAC : ne garde que les points cohérents (inliers). Renvoie None si le terrain
    n'est pas reconnu de façon fiable (l'app passe alors en correction manuelle)."""
    m = get_field_model()
    if m is None:
        return None
    try:
        import numpy as np, cv2
        H, W = im.shape[:2]
        _kw = dict(conf=0.2, imgsz=getattr(m, "_imgsz", 1280), verbose=False)
        if not getattr(m, "_coreml", False):
            _kw["device"] = pick_device()
        with _INFER_LOCK:
            r = m.predict(im, **_kw)[0]; _gpu_sync()
        kp = getattr(r, "keypoints", None)
        if kp is None or kp.xy is None or len(kp.xy) == 0:
            return None
        xy = kp.xy.cpu().numpy()
        cf = kp.conf.cpu().numpy() if getattr(kp, "conf", None) is not None else None
        # instance (terrain) avec le plus de points-clés fiables
        bi, bn = 0, -1
        for i in range(xy.shape[0]):
            n = int((cf[i] > conf).sum()) if cf is not None else xy.shape[1]
            if n > bn:
                bn, bi = n, i
        field, img = [], []
        for k in range(min(len(FIELD_KP_MAP), xy.shape[1])):
            c = float(cf[bi][k]) if cf is not None else 1.0
            if c < conf:
                continue
            x, y = float(xy[bi][k][0]), float(xy[bi][k][1])
            if x <= 1 and y <= 1:
                continue
            field.append(FIELD_KP_MAP[k]); img.append([x, y])
        if len(field) < min_inliers:
            return None
        F = np.array(field, dtype="float32"); I = np.array(img, dtype="float32")
        Hm, mask = cv2.findHomography(F, I, cv2.RANSAC, 6.0)
        if Hm is None or mask is None:
            return None
        inl = mask.ravel().astype(bool); n_inl = int(inl.sum())
        if n_inl < min_inliers:
            return None
        pts = [{"f": [float(F[j][0]), float(F[j][1])],
                "i": [round(float(I[j][0]) / W, 4), round(min(1.0, float(I[j][1]) / H), 4)], "c": 1.0}
               for j in range(len(field)) if inl[j]]
        return pts if len(pts) >= min_inliers else None
    except Exception as e:
        print("ai_field_pts err:", e)
        return None

def pick_device():
    try:
        import torch
        if torch.backends.mps.is_available():
            return "mps"
        if torch.cuda.is_available():
            return "cuda"
    except Exception:
        pass
    return "cpu"

# ---- EMPREINTE PROFONDE (ReID) — signature apparence apprise, bien plus fiable que la couleur ----
_REID = {}
OSNET_W = BASE / "osnet_x1_0_msmt17.pth"
OSNET_URL = ("https://huggingface.co/kaiyangzhou/osnet/resolve/main/"
             "osnet_x1_0_msmt17_combineall_256x128_amsgrad_ep150_stp60_lr0.0015_b64_fb10_"
             "softmax_labelsmooth_flip_jitter.pth")
def get_reid():
    """Empreinte "signature" d'un joueur. EN PRIORITÉ : OSNet, un VRAI modèle de ré-identification de
    personnes (entraîné MSMT17) -> deux images du même joueur = vecteurs proches, joueurs différents =
    éloignés, bien plus discriminant qu'un CNN généraliste. REPLI automatique sur MobileNetV3-small si
    OSNet indisponible (pas de réseau, GPU incompatible…) -> le suivi continue comme avant."""
    if "m" not in _REID:
        _REID["m"] = None
        # 0) OSNet CoreML (NEURAL ENGINE) — le plus rapide. Actif seulement si le .mlpackage
        #    a été généré (2-convertir-coreml.command). Sinon on passe au repli torch ci-dessous.
        try:
            OSNET_ML = BASE / "osnet_x1_0_msmt17.mlpackage"
            if OSNET_ML.exists():
                import coremltools as ct, numpy as _np
                mlm = ct.models.MLModel(str(OSNET_ML))
                _sp = mlm.get_spec()
                in_name = _sp.description.input[0].name
                out_name = _sp.description.output[0].name
                r = mlm.predict({in_name: _np.zeros((1, 3, 256, 128), dtype=_np.float32)})
                dim = int(_np.asarray(r[out_name]).reshape(-1).shape[0])
                if dim >= 128:
                    _REID["m"] = mlm; _REID["kind"] = "osnet-coreml"; _REID["in"] = in_name; _REID["out"] = out_name
                    print("ReID profond : OSNet CoreML (Neural Engine) ->", OSNET_ML.name, "dim", dim, flush=True)
                    return _REID["m"]
        except Exception as e:
            print("OSNet CoreML indisponible -> repli torch :", e, flush=True)
        # 1) OSNet (vrai ReID) --------------------------------------------------
        try:
            import torch, importlib.util, urllib.request
            spec = importlib.util.spec_from_file_location("reid_osnet", str(BASE / "reid_osnet.py"))
            mod = importlib.util.module_from_spec(spec); spec.loader.exec_module(mod)
            if not OSNET_W.exists():
                print("ReID OSNet : téléchargement des poids (~16 Mo, 1re fois)…", flush=True)
                urllib.request.urlretrieve(OSNET_URL, str(OSNET_W))
            net = mod.osnet_x1_0(num_classes=1000); net.eval()
            ck = torch.load(str(OSNET_W), map_location="cpu")
            sd = ck.get("state_dict", ck) if isinstance(ck, dict) else ck
            clean = {}
            for k, v in sd.items():
                kk = k[7:] if k.startswith("module.") else k
                if kk.startswith("classifier."):   # couche d'identités (inutile en eval) -> ignorée
                    continue
                clean[kk] = v
            net.load_state_dict(clean, strict=False)
            dev = pick_device()
            try: net.to(dev)
            except Exception: dev = "cpu"; net.to("cpu")
            # test d'inférence : si le GPU (MPS) refuse une couche, on bascule CPU ; si CPU échoue -> repli
            try:
                with torch.no_grad(): net(torch.zeros(1, 3, 256, 128).to(dev))
            except Exception:
                dev = "cpu"; net.to("cpu")
                with torch.no_grad(): net(torch.zeros(1, 3, 256, 128))
            from torchvision import transforms as _T
            tf = _T.Compose([_T.Resize((256, 128)), _T.ToTensor(),
                             _T.Normalize([0.485, 0.456, 0.406], [0.229, 0.224, 0.225])])
            _REID["m"] = net; _REID["dev"] = dev; _REID["tf"] = tf; _REID["kind"] = "osnet"
            print("ReID profond : OSNet x1.0 (MSMT17) ->", dev, flush=True)
            return _REID["m"]
        except Exception as e:
            print("OSNet indisponible -> repli MobileNet :", e, flush=True)
            try:
                if OSNET_W.exists() and OSNET_W.stat().st_size < 1_000_000:
                    OSNET_W.unlink()   # téléchargement partiel/corrompu -> on le supprime pour réessayer plus tard
            except Exception: pass
        # 2) REPLI : MobileNetV3-small (comportement d'origine) -----------------
        try:
            import torch
            from torchvision.models import mobilenet_v3_small, MobileNet_V3_Small_Weights
            w = MobileNet_V3_Small_Weights.DEFAULT
            net = mobilenet_v3_small(weights=w); net.classifier = torch.nn.Identity(); net.eval()
            dev = pick_device()
            try: net.to(dev)
            except Exception: dev = "cpu"; net.to("cpu")
            _REID["m"] = net; _REID["dev"] = dev; _REID["tf"] = w.transforms(); _REID["kind"] = "mobilenet"
            print("ReID : mobilenet_v3_small (repli) ->", dev)
        except Exception as e:
            print("ReID indisponible (repli couleur seule) :", e); _REID["m"] = None
    return _REID.get("m")
def reid_embed(im, boxes):
    """s57 : TOUT le ReID passe sous le verrou GPU (_INFER_LOCK) + synchro Metal. Avant, l'empreinte OSNet
    tournait sur le GPU EN MÊME TEMPS qu'une détection (/detect demandée par l'affichage des rectangles)
    -> « command encoder is already encoding » -> le moteur était TUÉ en plein suivi."""
    with _INFER_LOCK:
        try:
            return _reid_embed_unlocked(im, boxes)
        finally:
            _gpu_sync()

def _reid_embed_unlocked(im, boxes):
    """boxes = [(cx,cy,w,h), ...] en pixels. Renvoie une liste de vecteurs L2-normalisés
    (cosinus = produit scalaire) ou None par boîte si extraction impossible."""
    out = [None] * len(boxes)
    net = get_reid()
    if net is None:
        return out
    try:
        # --- Chemin NEURAL ENGINE (OSNet CoreML) : prétraitement identique, inférence sur l'ANE ---
        if _REID.get("kind") == "osnet-coreml":
            import numpy as np, cv2
            mlm = _REID["m"]; in_name = _REID["in"]; out_name = _REID["out"]
            mean = np.array([0.485, 0.456, 0.406], dtype=np.float32).reshape(3, 1, 1)
            std = np.array([0.229, 0.224, 0.225], dtype=np.float32).reshape(3, 1, 1)
            for i, (cx, cy, w, h) in enumerate(boxes):
                x0 = int(max(0, cx - w / 2)); x1 = int(min(im.shape[1], cx + w / 2))
                y0 = int(max(0, cy - h / 2)); y1 = int(min(im.shape[0], cy + h / 2))
                if x1 - x0 < 4 or y1 - y0 < 4:
                    continue
                rgb = cv2.cvtColor(im[y0:y1, x0:x1], cv2.COLOR_BGR2RGB)
                rgb = cv2.resize(rgb, (128, 256), interpolation=cv2.INTER_LINEAR).astype(np.float32) / 255.0
                arr = np.transpose(rgb, (2, 0, 1))            # HWC -> CHW
                arr = ((arr - mean) / std)[None].astype(np.float32)   # (1,3,256,128)
                try:
                    f = np.asarray(mlm.predict({in_name: arr})[out_name]).reshape(-1).astype(np.float32)
                    out[i] = f / (np.linalg.norm(f) + 1e-9)
                except Exception:
                    pass
            return out
        import torch, cv2
        from PIL import Image
        tf = _REID["tf"]; dev = _REID["dev"]
        crops, idx = [], []
        for i, (cx, cy, w, h) in enumerate(boxes):
            x0 = int(max(0, cx - w / 2)); x1 = int(min(im.shape[1], cx + w / 2))
            y0 = int(max(0, cy - h / 2)); y1 = int(min(im.shape[0], cy + h / 2))
            if x1 - x0 < 4 or y1 - y0 < 4:
                continue
            rgb = cv2.cvtColor(im[y0:y1, x0:x1], cv2.COLOR_BGR2RGB)
            crops.append(tf(Image.fromarray(rgb))); idx.append(i)
        if not crops:
            return out
        x = torch.stack(crops).to(dev)
        with torch.no_grad():
            f = net(x)
            f = torch.nn.functional.normalize(f, dim=1).cpu().numpy()
        for j, i in enumerate(idx):
            out[i] = f[j]
        return out
    except Exception as e:
        print("reid_embed err:", e); return out

BOTSORT_REID = """\
tracker_type: botsort
track_high_thresh: 0.5
track_low_thresh: 0.1
new_track_thresh: 0.6
track_buffer: 60
match_thresh: 0.8
fuse_score: true
gmc_method: sparseOptFlow
proximity_thresh: 0.5
appearance_thresh: 0.25
with_reid: true
model: auto
"""

PALETTE = ["#00e08f","#ff5d5d","#ffce3a","#4da6ff","#c879ff","#ff9d3a",
           "#36e0d0","#f25fb0","#9be33a","#5d7bff","#ff7a7a","#ffd86b"]
def color_for(tid): return PALETTE[int(tid) % len(PALETTE)]


_FT_CACHE = {}
def _frame_times(src):
    """Horodatages RÉELS (s) de chaque image, dans l'ordre d'affichage — gère la fréquence VARIABLE
    (enregistrements d'écran .mov/.mp4). Lu via ffprobe (métadonnées seules, AUCUN ré-encodage).
    Sert à dater les pistes par leur vrai temps au lieu de numéro/fps (qui dérive sur VFR).
    Renvoie [] si indisponible -> l'appelant retombe sur numéro/fps (fichiers à fps constant : OK)."""
    try:
        key = (src, int(os.path.getmtime(src)))
    except Exception:
        key = (src, 0)
    if key in _FT_CACHE:
        return _FT_CACHE[key]
    times = []
    import subprocess, re as _re
    # 1) ffprobe (rapide, métadonnées). On essaie chaque ffprobe voisin d'un ffmpeg connu + miniforge + PATH.
    probes = []
    for ff in _ffmpeg_bins():
        if ff.endswith("ffmpeg"):
            probes.append(ff[:-6] + "ffprobe")
    probes.append(str(BASE / "miniforge" / "bin" / "ffprobe"))
    probes.append("ffprobe")
    for probe in probes:
        try:
            out = subprocess.run([probe, "-v", "error", "-select_streams", "v:0",
                                  "-show_entries", "frame=best_effort_timestamp_time",
                                  "-of", "csv=p=0", src],
                                 stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                                 text=True, timeout=180).stdout
            for line in out.splitlines():
                line = line.strip().rstrip(",")
                if not line or line == "N/A":
                    continue
                try:
                    times.append(float(line))
                except Exception:
                    pass
            if times:
                break
        except Exception:
            times = []
            continue
    # 2) REPLI robuste : ffmpeg showinfo (fonctionne avec N'IMPORTE quel ffmpeg, même sans ffprobe).
    #    Décode et imprime pts_time de chaque image dans l'ordre d'affichage.
    if not times:
        for ff in _ffmpeg_bins():
            try:
                res = subprocess.run([ff, "-hide_banner", "-nostats", "-i", src,
                                      "-map", "0:v:0", "-vf", "showinfo", "-f", "null", "-"],
                                     stdout=subprocess.DEVNULL, stderr=subprocess.PIPE,
                                     text=True, timeout=600).stderr
                for mm in _re.finditer(r"pts_time:([0-9.]+)", res):
                    try:
                        times.append(float(mm.group(1)))
                    except Exception:
                        pass
                if times:
                    break
            except Exception:
                times = []
                continue
    if times:
        times.sort()   # ordre d'affichage (PTS croissant) = ordre de lecture OpenCV/Ultralytics
    try:
        print("  frame_times : %d horodatages lus (%s)" % (len(times), "vrais PTS" if times else "AUCUN -> repli numero/fps"), flush=True)
    except Exception:
        pass
    _FT_CACHE[key] = times
    return times

def run_tracking(job_id, video_path, model_name, conf, min_len, vid_stride, t0s, t1s, imgsz=640, poly=None, maxp=26, cals=None, ball=False):
    job = JOBS[job_id]
    try:
        import cv2
        from ultralytics import YOLO

        cap0 = cv2.VideoCapture(str(video_path))
        fps = cap0.get(cv2.CAP_PROP_FPS) or 25.0
        W = int(cap0.get(cv2.CAP_PROP_FRAME_WIDTH) or 0)
        H = int(cap0.get(cv2.CAP_PROP_FRAME_HEIGHT) or 0)
        total = int(cap0.get(cv2.CAP_PROP_FRAME_COUNT) or 0)
        cap0.release()
        job.update(fps=fps, w=W, h=H, frames=total, dur=(total/fps if fps else 0))

        dur_total = (total / fps) if fps else 0
        offset = 0.0
        src = str(video_path)
        t1eff = t1s if (t1s and t1s > 0) else dur_total
        need_cut = (t0s > 0.05) or (dur_total and t1eff < dur_total - 0.05)
        if need_cut and t1eff > t0s:
            job["msg"] = "Préparation de l'extrait (découpe rapide)…"
            outp = job["dir"] / "clip.mp4"
            cut = cut_segment(video_path, max(0.0, t0s), (t1eff - t0s), outp)
            if cut:
                src = cut; offset = max(0.0, t0s)
                c2 = cv2.VideoCapture(src)
                fps = c2.get(cv2.CAP_PROP_FPS) or fps
                W = int(c2.get(cv2.CAP_PROP_FRAME_WIDTH) or W)
                H = int(c2.get(cv2.CAP_PROP_FRAME_HEIGHT) or H)
                total = int(c2.get(cv2.CAP_PROP_FRAME_COUNT) or total)
                c2.release()
        start_f = 0
        end_f = total
        span = max(1, end_f - start_f)

        device = pick_device()
        if device == "cpu": ball = False   # s96 : sans carte graphique le ballon doublerait l'attente -> seulement avec le bouton « Trouver le ballon »
        job["msg"] = f"Chargement du modèle {model_name} sur {device.upper()}… (1er usage : téléchargement)"
        model = get_model(model_name)

        tracker_file = job["dir"] / "botsort_reid.yaml"
        tracker_file.write_text(BOTSORT_REID, encoding="utf-8")
        tracker_arg = str(tracker_file)

        job["state"] = "running"

        # Horodatages réels des images (gère la fréquence variable) -> pistes datées au VRAI temps,
        # même base que le suivi seedé et l'affichage : le dessin reste collé au rectangle à tout instant.
        ftimes = _frame_times(src)
        # Pipeline NATIF Ultralytics (le moteur qui marche bien) : on streame la vidéo
        # dans l'ordre et on ne RETIENT que les images de la plage [start_f, end_f].
        def run_loop(tracker_name):
            tracks = {}
            perframe = []
            ndet = 0
            gen = model.track(source=src, stream=True, persist=True,
                              conf=conf, iou=0.5, classes=getattr(model, "_pcls", [0]), tracker=tracker_name,
                              device=device, vid_stride=vid_stride, imgsz=imgsz, verbose=False)
            # s57 : chaque image est calculée SOUS le verrou GPU (une détection demandée par l'affichage peut
            # s'intercaler ENTRE deux images, jamais PENDANT) -> plus de collision Metal qui tue le moteur.
            def _locked_iter(g):
                it = iter(g)
                while True:
                    with _INFER_LOCK:
                        try:
                            r_ = next(it)
                        except StopIteration:
                            return
                        _gpu_sync()
                    yield r_
            fi = 0
            for r in _locked_iter(gen):
                if JOBS.get(job_id, {}).get("cancel"):
                    break
                frame_no = fi * vid_stride
                if frame_no < start_f:
                    fi += 1
                    continue
                if end_f and frame_no > end_f:
                    break
                b = r.boxes
                # temps réel de CETTE image (utilisé pour les pistes ET les détections image-par-image)
                t = ((ftimes[frame_no] if (ftimes and 0 <= frame_no < len(ftimes)) else (frame_no / fps)) + offset)
                if b is not None and b.id is not None:
                    ids = b.id.int().cpu().tolist()
                    xywh = b.xywh.cpu().tolist()
                    cfs = b.conf.cpu().tolist()
                    ndet += len(ids)
                    for (cx, cy, w, h), tid, c in zip(xywh, ids, cfs):
                        tracks.setdefault(tid, []).append(
                            {"t": round(t, 3), "x": round(cx / W, 4),
                             "y": round(min(1.0, (cy + h/2) / H), 4),
                             "w": round(w / W, 4), "h": round(h / H, 4), "c": round(c, 2)})
                # DÉTECTIONS IMAGE PAR IMAGE : on garde TOUTES les boîtes de la frame (même sans ID de suivi),
                # filtrées « sur le terrain » -> l'affichage montre TOUS les joueurs présents à l'instant, même
                # si le suiveur n'a pas réussi à relier leur piste (cas vue haute : suivi qui fragmente).
                if b is not None and getattr(b, "xywh", None) is not None and len(b.xywh):
                    # AUCUN filtre terrain ici : on renvoie TOUTES les détections de la frame pour l'affichage
                    # (l'utilisateur voit tous les joueurs et choisit lui-même). Garantit qu'aucun joueur n'est
                    # masqué par un polygone de calibrage manuel imparfait.
                    fb = []
                    for (cx, cy, w, h) in b.xywh.cpu().tolist():
                        fx = cx / W; fy = min(1.0, (cy + h/2) / H)
                        fb.append({"x": round(fx, 4), "y": round(fy, 4),
                                   "w": round(w / W, 4), "h": round(h / H, 4)})
                    if fb:
                        perframe.append({"t": round(t, 3), "b": fb})
                _part = (frame_no - start_f) / span
                if ball:   # s86 : une seule barre pour joueurs + ballon (joueurs = 0 -> 65 %)
                    _s86_bar(job, _part * _S86_J, "%d joueurs" % len(tracks))
                else:
                    job["progress"] = min(99, int(_part * 100))
                    job["msg"] = f"Analyse… {job['progress']}%  —  {len(tracks)} joueurs suivis"
                fi += 1
            job["_ndet"] = ndet
            job["_perframe"] = perframe
            return tracks

        try:
            tracks = run_loop(tracker_arg)
        except Exception:
            job["msg"] = "ReID indisponible — repli BoT-SORT standard…"
            tracks = run_loop("botsort.yaml")

        clean = []
        for tid, pts in tracks.items():
            if len(pts) >= min_len:
                pts.sort(key=lambda p: p["t"])
                clean.append({"id": int(tid), "n": len(pts), "color": color_for(tid), "points": pts})
        # 1) ne garder que les pistes majoritairement SUR le terrain (public/staff exclus)
        #    -> poly choisi PAR FRAME via les calibrations multi-plans (cals), sinon poly unique.
        if cals or poly:
            def _ratio(tr):
                ps = tr["points"]; ins = 0
                for p in ps:
                    pg = _poly_at(cals, p["t"]) if cals else poly
                    if pg is None or _in_poly(p["x"], p["y"], _inflate_poly(pg, 1.18)):
                        ins += 1
                return ins / max(1, len(ps))
            kept = [t for t in clean if _ratio(t) >= 0.35]
            # GARDE-FOU : on ne fait confiance au filtre terrain que s'il garde un nombre RAISONNABLE de joueurs.
            # Sinon (calibrage manuel imparfait -> polygone qui exclut presque tout le monde, cas « 1 seul joueur »),
            # on IGNORE le filtre et on garde toutes les pistes. Mieux vaut quelques personnes en trop que tout perdre.
            if len(kept) >= max(6, len(clean) // 3):
                clean = kept
        # 2) plafond : 22 joueurs + arbitre(s) (≈23) — on garde les pistes les plus longues
        clean.sort(key=lambda tr: -tr["n"])
        if maxp and len(clean) > maxp:
            clean = clean[:maxp]

        out = {"video": job["name"], "fps": fps, "width": W, "height": H,
               "frames": total, "duration": (total/fps if fps else 0),
               "range": [round(start_f/fps, 2), round(end_f/fps, 2)],
               "device": device, "model": model_name, "tracks": clean,
               "perframe": job.get("_perframe", [])}
        if ball and not job.get("cancel"):   # s83 : ballon dans le même calcul que les joueurs
            try:
                job["_bar"] = (_S86_J, "%d joueurs + ballon" % len(clean))
                b0 = start_f / fps if fps else 0.0; b1 = (end_f / fps) if (fps and end_f) else (total / fps if fps else 0)
                out["ball"] = _ball_track_video(job, src, b0, b1, offset, cals, poly, "Ballon")
            except Exception as _be:
                print("Ballon s83 : échec", _be, traceback.format_exc(), flush=True); out["ball"] = []
        (job["dir"] / "tracks.json").write_text(json.dumps(out), encoding="utf-8")

        job["progress"] = 100
        job["state"] = "done"
        if clean:
            job["msg"] = f"Terminé ✅  {len(clean)} joueurs suivis · {len(job.get('_perframe', []))} images détectées."
        else:
            job["msg"] = ("Terminé, mais 0 joueur retenu. Détections brutes: %d. "
                          "Essaie une séquence avec des joueurs bien visibles, baisse 'conf' (0.2), "
                          "ou réduis 'durée mini'." % job.get("_ndet", 0))
    except Exception as e:
        job["state"] = "error"
        job["msg"] = "Erreur : " + str(e)
        job["trace"] = traceback.format_exc()
        print(job["trace"])


# ===================== PnLCalib (calibration IA forte, SoccerNet) =====================
PNL_DIR = BASE / "pnlcalib"
PNL_RAW = "https://raw.githubusercontent.com/mguti97/PnLCalib/main/"
PNL_FILES = ["model/cls_hrnet.py", "model/cls_hrnet_l.py", "utils/utils_calib.py",
             "utils/utils_heatmap.py", "utils/utils_optimize.py",
             "config/hrnetv2_w48.yaml", "config/hrnetv2_w48_l.yaml"]
PNL_KP_W = PNL_DIR / "SV_kp"
PNL_LINES_W = PNL_DIR / "SV_lines"
_PNL = None  # None=inconnu, False=indispo, dict=chargé
_PNL_ERR = None  # dernière erreur de reprojection (px) d'une calibration PnL

def ensure_pnl_files():
    for rel in PNL_FILES:
        p = PNL_DIR / rel; p.parent.mkdir(parents=True, exist_ok=True)
        if not p.exists() or p.stat().st_size < 50:
            if not _dl(PNL_RAW + rel, p, min_size=50):
                print("PnL: échec téléchargement", rel); return False
    def big(url, path):
        if path.exists() and path.stat().st_size > 2e8:  # déjà ~253 Mo
            return True
        try:
            import torch
            torch.hub.download_url_to_file(url, str(path), progress=True)
        except Exception as e:
            print("PnL poids (torch) échec, repli urllib:", e)
            _dl(url, path, min_size=int(2e8))
        return path.exists() and path.stat().st_size > 2e8
    okk = big("https://github.com/mguti97/PnLCalib/releases/download/v1.0.0/SV_kp", PNL_KP_W)
    okl = big("https://github.com/mguti97/PnLCalib/releases/download/v1.0.0/SV_lines", PNL_LINES_W)
    return okk and okl

def get_pnl():
    global _PNL
    if _PNL is not None: return _PNL
    try:
        import sys, yaml, torch
        if not ensure_pnl_files(): _PNL = False; return False
        if str(PNL_DIR) not in sys.path: sys.path.insert(0, str(PNL_DIR))
        from model.cls_hrnet import get_cls_net
        from model.cls_hrnet_l import get_cls_net as get_cls_net_l
        from utils.utils_calib import FramebyFrameCalib, keypoint_world_coords_2D
        from utils.utils_heatmap import (get_keypoints_from_heatmap_batch_maxpool,
                                         get_keypoints_from_heatmap_batch_maxpool_l,
                                         complete_keypoints, coords_to_dict)
        dev = pick_device()
        cfg = yaml.safe_load(open(PNL_DIR / "config/hrnetv2_w48.yaml"))
        cfg_l = yaml.safe_load(open(PNL_DIR / "config/hrnetv2_w48_l.yaml"))
        m = get_cls_net(cfg); m.load_state_dict(torch.load(str(PNL_KP_W), map_location=dev)); m.to(dev).eval()
        ml = get_cls_net_l(cfg_l); ml.load_state_dict(torch.load(str(PNL_LINES_W), map_location=dev)); ml.to(dev).eval()
        _PNL = dict(m=m, ml=ml, dev=dev, Cal=FramebyFrameCalib, kw=keypoint_world_coords_2D,
                    kpf=get_keypoints_from_heatmap_batch_maxpool, kpf_l=get_keypoints_from_heatmap_batch_maxpool_l,
                    complete=complete_keypoints, c2d=coords_to_dict)
        try: print("PnLCalib chargé ✅ (appareil : %s)" % dev, flush=True)
        except Exception: pass
        return _PNL
    except Exception as e:
        import traceback; traceback.print_exc(); _PNL = False; return False

def _green_mask(im):
    """Masque de la pelouse (vert), dilaté pour inclure lignes/bords. Renvoie None si le vert ne
    couvre pas assez l'image (pour ne pas filtrer à tort sur une frame douteuse)."""
    import cv2, numpy as np
    hsv = cv2.cvtColor(im, cv2.COLOR_BGR2HSV)
    m = cv2.inRange(hsv, (30, 25, 25), (95, 255, 255))
    if int(m.sum() // 255) < 0.12 * im.shape[0] * im.shape[1]:
        return None
    m = cv2.morphologyEx(m, cv2.MORPH_CLOSE, np.ones((15, 15), np.uint8))
    k = max(8, int(0.035 * im.shape[0]))
    m = cv2.dilate(m, np.ones((k, k), np.uint8))
    return m

_PITCH_PTS = None
def _pitch_line_pts():
    """Points échantillonnés le long des lignes du MODÈLE de terrain (mètres, 105x68)."""
    import numpy as np, math
    pts = []
    def seg(p, q, nn=16):
        for s in range(nn + 1):
            a = s / nn; pts.append((p[0] + (q[0] - p[0]) * a, p[1] + (q[1] - p[1]) * a))
    seg((0, 0), (105, 0)); seg((105, 0), (105, 68)); seg((105, 68), (0, 68)); seg((0, 68), (0, 0))
    seg((52.5, 0), (52.5, 68))
    for k in range(40):
        a = 2 * math.pi * k / 40; pts.append((52.5 + 9.15 * math.cos(a), 34 + 9.15 * math.sin(a)))
    seg((0, 13.84), (16.5, 13.84)); seg((16.5, 13.84), (16.5, 54.16)); seg((16.5, 54.16), (0, 54.16))
    seg((105, 13.84), (88.5, 13.84)); seg((88.5, 13.84), (88.5, 54.16)); seg((88.5, 54.16), (105, 54.16))
    seg((0, 24.84), (5.5, 24.84)); seg((5.5, 24.84), (5.5, 43.16)); seg((5.5, 43.16), (0, 43.16))
    seg((105, 24.84), (99.5, 24.84)); seg((99.5, 24.84), (99.5, 43.16)); seg((99.5, 43.16), (105, 43.16))
    return np.array(pts, dtype="float32")

def line_overlap_score(im, corners_norm):
    """SCORE DE QUALITÉ RÉEL : fraction des points des lignes du modèle qui tombent sur du marquage
    blanc réellement présent (dans le vert). corners_norm = 4 coins terrain normalisés [0,1] dans
    l'ordre (0,0)(105,0)(105,68)(0,68). Renvoie None si trop peu de lignes sont dans le cadre."""
    import cv2, numpy as np
    global _PITCH_PTS
    if _PITCH_PTS is None: _PITCH_PTS = _pitch_line_pts()
    H0, W0 = im.shape[:2]
    sc = 960.0 / W0 if W0 > 960 else 1.0
    small = cv2.resize(im, (int(W0 * sc), int(H0 * sc))) if sc != 1.0 else im
    Hs2, Ws2 = small.shape[:2]
    src = np.array([[0, 0], [105, 0], [105, 68], [0, 68]], dtype="float32")
    dst = np.array([[c[0] * Ws2, c[1] * Hs2] for c in corners_norm], dtype="float32")
    try: Hf = cv2.getPerspectiveTransform(src, dst)
    except Exception: return None
    proj = cv2.perspectiveTransform(_PITCH_PTS.reshape(-1, 1, 2), Hf).reshape(-1, 2)
    gray = cv2.cvtColor(small, cv2.COLOR_BGR2GRAY)
    th = cv2.morphologyEx(gray, cv2.MORPH_TOPHAT, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (9, 9)))
    white = (th > 18).astype(np.uint8)
    gm = _green_mask(small)
    if gm is not None: white = cv2.bitwise_and(white, (gm > 0).astype(np.uint8))
    white = cv2.dilate(white, np.ones((7, 7), np.uint8))  # tolérance ~±3 px
    inb = 0; hit = 0
    for (x, y) in proj:
        xi = int(round(x)); yi = int(round(y))
        if xi < 0 or yi < 0 or xi >= Ws2 or yi >= Hs2: continue
        inb += 1
        if white[yi, xi] > 0: hit += 1
    if inb < 20: return None
    return hit / inb

def _suppress_blue(im):
    """VEO / terrains à DOUBLE tracé : efface la peinture BLEUE (2e terrain peint sur le
    synthétique) en la remplaçant par du gazon, pour que PnLCalib et le recalage lignes ne
    voient qu'UN SEUL tracé blanc (sinon les intersections bleues parasites font échouer le
    calage). Borné à la PELOUSE (plus grande zone verte) -> ne touche jamais ciel/arbres/joueurs.
    Critère bleu robuste : le bleu domine nettement le rouge (B-R>12) alors que le blanc a R≈B."""
    import cv2, numpy as np
    try:
        h, w = im.shape[:2]
        hsv = cv2.cvtColor(im, cv2.COLOR_BGR2HSV)
        green = cv2.inRange(hsv, (30, 18, 18), (95, 255, 255))
        gm = cv2.morphologyEx(green, cv2.MORPH_CLOSE, np.ones((21, 21), np.uint8))
        n, lab, stats, _ = cv2.connectedComponentsWithStats((gm > 0).astype(np.uint8), 8)
        if n <= 1:
            return im
        big = 1 + int(np.argmax(stats[1:, cv2.CC_STAT_AREA]))
        pitch = (lab == big).astype(np.uint8)
        # REMPLIR le contour du terrain : les lignes (bleues/blanches) et les joueurs créent des
        # trous DANS la pelouse -> sans remplissage, le bleu au milieu d'une ligne n'est pas couvert.
        # On remplit le plus grand contour (bord = horizon) : trous bouchés, ciel/arbres exclus.
        try:
            cnts, _ = cv2.findContours(pitch, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
            if cnts:
                cbig = max(cnts, key=cv2.contourArea)
                filled = np.zeros_like(pitch); cv2.drawContours(filled, [cbig], -1, 1, -1)
                pitch = filled
        except Exception:
            pass
        pitch = cv2.dilate(pitch, np.ones((7, 7), np.uint8))
        b = im[:, :, 0].astype(np.int16); g = im[:, :, 1].astype(np.int16); r = im[:, :, 2].astype(np.int16)
        blue = ((b - r > 12) & (b - g > -3) & (b > 60) & (g > 35)).astype(np.uint8)
        blue = cv2.bitwise_and(blue, pitch)                       # bleu UNIQUEMENT sur la pelouse
        blue = cv2.morphologyEx(blue, cv2.MORPH_CLOSE, np.ones((7, 7), np.uint8))
        mask = cv2.dilate(blue, np.ones((9, 9), np.uint8))
        mask = cv2.bitwise_and(mask, pitch)                       # ne jamais déborder hors pelouse
        if int(mask.sum()) < 20:
            return im
        turf = cv2.medianBlur(im, 23)                             # couleur de gazon locale
        out = im.copy(); out[mask > 0] = turf[mask > 0]
        out = cv2.inpaint(out, mask, 3, cv2.INPAINT_TELEA)        # lissage final
        return out
    except Exception:
        return im

def _white_dt(small):
    """Carte de distance aux lignes blanches du terrain (petite résolution).
    dt[y,x] = distance au pixel de marquage blanc le plus proche (0 sur une ligne)."""
    import cv2, numpy as np
    small = _suppress_blue(small)   # VEO double tracé : on retire le bleu avant de détecter le blanc
    gray = cv2.cvtColor(small, cv2.COLOR_BGR2GRAY)
    th = cv2.morphologyEx(gray, cv2.MORPH_TOPHAT, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (9, 9)))
    white = (th > 18).astype(np.uint8)
    gm = _green_mask(small)
    if gm is not None: white = cv2.bitwise_and(white, (gm > 0).astype(np.uint8))
    if int(white.sum()) < 50: return None
    inv = (white == 0).astype(np.uint8)
    return cv2.distanceTransform(inv, cv2.DIST_L2, 3)

def line_snap(dt, corners_px):
    """RECALAGE SUR LES LIGNES : ajuste (décalage + échelle en espace image) la projection du terrain
    pour la coller au mieux sur les lignes blanches réelles. Ne déforme pas (garde la perspective de
    l'ancre), pousse juste le terrain sur le blanc. Renvoie (nouveaux_coins_px, residu_px).
    s68 : MÊME recherche (mêmes angles, échelles, décalages, même coût, même ordre de choix), mais tous les
    décalages d'un couple angle/échelle sont évalués d'un coup (numpy) au lieu d'une boucle Python
    -> résultat IDENTIQUE, calcul bien plus rapide (l'ancienne version reste en repli : _line_snap_ref)."""
    try:
        return _line_snap_fast(dt, corners_px)
    except Exception:
        return _line_snap_ref(dt, corners_px)

def _line_snap_fast(dt, corners_px):
    import cv2, numpy as np
    global _PITCH_PTS
    if _PITCH_PTS is None: _PITCH_PTS = _pitch_line_pts()
    Hh, Ww = dt.shape[:2]
    src = np.array([[0, 0], [105, 0], [105, 68], [0, 68]], dtype="float32")
    dst = np.array(corners_px, dtype="float32")
    try: Hf = cv2.getPerspectiveTransform(src, dst)
    except Exception: return corners_px, None
    P = cv2.perspectiveTransform(_PITCH_PTS.reshape(-1, 1, 2), Hf).reshape(-1, 2)
    inb = (P[:, 0] >= 0) & (P[:, 0] < Ww) & (P[:, 1] >= 0) & (P[:, 1] < Hh)
    P = P[inb]
    if len(P) < 25: return corners_px, None
    cen = P.mean(axis=0)
    def _R(th):
        c = np.cos(th); s = np.sin(th); return np.array([[c, -s], [s, c]])
    def costs(s, th, dxs, dys):
        # mêmes opérations que cost(dx,dy,s,th), pour une grille de décalages (ordre dx puis dy)
        B = cen + s * ((P - cen) @ _R(th).T)
        DX = np.repeat(np.asarray(dxs, dtype="float64"), len(dys)); DY = np.tile(np.asarray(dys, dtype="float64"), len(dxs))
        Qx = B[:, 0][None, :] + DX[:, None]; Qy = B[:, 1][None, :] + DY[:, None]
        xi = np.clip(Qx.astype(int), 0, Ww - 1); yi = np.clip(Qy.astype(int), 0, Hh - 1)
        vals = dt[yi, xi]
        return [float(vals[k].mean()) for k in range(vals.shape[0])], DX, DY
    def cost1(dx, dy, s, th):
        Q = cen + s * ((P - cen) @ _R(th).T) + np.array([dx, dy])
        xi = np.clip(Q[:, 0].astype(int), 0, Ww - 1); yi = np.clip(Q[:, 1].astype(int), 0, Hh - 1)
        return float(dt[yi, xi].mean())
    best = (0.0, 0.0, 1.0, 0.0); bc = cost1(0, 0, 1.0, 0.0)
    for th in (-0.06, -0.03, 0.0, 0.03, 0.06):
        for s in (0.96, 1.0, 1.04):
            dxs = list(range(-28, 29, 7)); dys = list(range(-28, 29, 7))
            cl, DX, DY = costs(s, th, dxs, dys)
            for k, c in enumerate(cl):
                if c < bc: bc = c; best = (dxs[k // len(dys)], dys[k % len(dys)], s, th)
    bx, by, bs, bth = best
    for th in (bth - 0.02, bth - 0.01, bth, bth + 0.01, bth + 0.02):
        for s in (bs - 0.02, bs - 0.01, bs, bs + 0.01, bs + 0.02):
            dxs = list(range(int(bx) - 6, int(bx) + 7, 3)); dys = list(range(int(by) - 6, int(by) + 7, 3))
            cl, DX, DY = costs(s, th, dxs, dys)
            for k, c in enumerate(cl):
                if c < bc: bc = c; best = (dxs[k // len(dys)], dys[k % len(dys)], s, th)
    dx, dy, s, th = best; R = _R(th)
    new = [(cen + s * ((np.array(c, dtype="float64") - cen) @ R.T) + np.array([dx, dy])).tolist() for c in corners_px]
    return new, bc

def _line_snap_ref(dt, corners_px):
    """RECALAGE SUR LES LIGNES : ajuste (décalage + échelle en espace image) la projection du terrain
    pour la coller au mieux sur les lignes blanches réelles. Ne déforme pas (garde la perspective de
    l'ancre), pousse juste le terrain sur le blanc. Renvoie (nouveaux_coins_px, residu_px)."""
    import cv2, numpy as np
    global _PITCH_PTS
    if _PITCH_PTS is None: _PITCH_PTS = _pitch_line_pts()
    Hh, Ww = dt.shape[:2]
    src = np.array([[0, 0], [105, 0], [105, 68], [0, 68]], dtype="float32")
    dst = np.array(corners_px, dtype="float32")
    try: Hf = cv2.getPerspectiveTransform(src, dst)
    except Exception: return corners_px, None
    P = cv2.perspectiveTransform(_PITCH_PTS.reshape(-1, 1, 2), Hf).reshape(-1, 2)
    inb = (P[:, 0] >= 0) & (P[:, 0] < Ww) & (P[:, 1] >= 0) & (P[:, 1] < Hh)
    P = P[inb]
    if len(P) < 25: return corners_px, None
    cen = P.mean(axis=0)
    # RECALAGE RIGIDE (similitude) : translation + ROTATION + zoom UNIFORME seulement.
    # Le terrain garde ses proportions réelles (jamais étiré d'un côté), on le glisse/pivote/
    # zoome juste pour tomber sur les lignes blanches. La rotation redresse la médiane en biais.
    def _R(th):
        c = np.cos(th); s = np.sin(th); return np.array([[c, -s], [s, c]])
    def cost(dx, dy, s, th):
        Q = cen + s * ((P - cen) @ _R(th).T) + np.array([dx, dy])
        xi = np.clip(Q[:, 0].astype(int), 0, Ww - 1); yi = np.clip(Q[:, 1].astype(int), 0, Hh - 1)
        return float(dt[yi, xi].mean())
    best = (0.0, 0.0, 1.0, 0.0); bc = cost(0, 0, 1.0, 0.0)
    # passe grossière (angles en radians ≈ ±1,7° / ±3,4°) puis fine
    for th in (-0.06, -0.03, 0.0, 0.03, 0.06):
        for s in (0.96, 1.0, 1.04):
            for dx in range(-28, 29, 7):
                for dy in range(-28, 29, 7):
                    c = cost(dx, dy, s, th)
                    if c < bc: bc = c; best = (dx, dy, s, th)
    bx, by, bs, bth = best
    for th in (bth - 0.02, bth - 0.01, bth, bth + 0.01, bth + 0.02):
        for s in (bs - 0.02, bs - 0.01, bs, bs + 0.01, bs + 0.02):
            for dx in range(int(bx) - 6, int(bx) + 7, 3):
                for dy in range(int(by) - 6, int(by) + 7, 3):
                    c = cost(dx, dy, s, th)
                    if c < bc: bc = c; best = (dx, dy, s, th)
    dx, dy, s, th = best; R = _R(th)
    new = [(cen + s * ((np.array(c, dtype="float64") - cen) @ R.T) + np.array([dx, dy])).tolist() for c in corners_px]
    return new, bc

def line_refine(dt, corners_px, iters=5):
    """AFFINAGE FIN (ICP) : à partir d'un placement grossier, ré-ajuste l'homographie COMPLÈTE
    (translation + rotation + perspective) pour coller les lignes du modèle au pixel blanc le plus
    proche, en quelques itérations. Réduit l'écart résiduel -> bien plus précis sur les lignes."""
    import cv2, numpy as np
    global _PITCH_PTS
    if _PITCH_PTS is None: _PITCH_PTS = _pitch_line_pts()
    Hh, Ww = dt.shape[:2]
    gy, gx = np.gradient(dt)  # gradient (lignes=y, colonnes=x) : pointe vers l'éloignement du blanc
    field_c = np.array([[0, 0], [105, 0], [105, 68], [0, 68]], dtype="float32")
    src = _PITCH_PTS
    cur = np.array(corners_px, dtype="float32")
    best = [list(map(float, c)) for c in corners_px]; best_res = None
    for _ in range(iters):
        try: Hf = cv2.getPerspectiveTransform(field_c, cur.astype("float32"))
        except Exception: break
        P = cv2.perspectiveTransform(src.reshape(-1, 1, 2), Hf).reshape(-1, 2)
        inb = (P[:, 0] >= 0) & (P[:, 0] < Ww) & (P[:, 1] >= 0) & (P[:, 1] < Hh)
        if int(inb.sum()) < 25: break
        xi = np.clip(P[:, 0].astype(int), 0, Ww - 1); yi = np.clip(P[:, 1].astype(int), 0, Hh - 1)
        d = dt[yi, xi]
        # RÉSIDU ROBUSTE : moyenne des 55% de points les PLUS PROCHES du blanc (= les lignes
        # réellement visibles). On ignore les points sans ligne (hors-cadre, effacées, masquées)
        # qui fausseraient le %. -> le % reflète l'alignement des lignes vraiment présentes.
        din = np.sort(d[inb]); kkeep = max(10, int(0.55 * len(din)))
        res = float(din[:kkeep].mean())
        if best_res is None or res < best_res:
            best_res = res; best = [list(map(float, c)) for c in cur]
        g = np.stack([gx[yi, xi], gy[yi, xi]], axis=1)
        gn = np.linalg.norm(g, axis=1, keepdims=True) + 1e-6
        T = P - (g / gn) * d[:, None]  # cible : chaque point poussé vers le blanc le plus proche
        Hf2, _ = cv2.findHomography(src[inb], T[inb], 0)  # ré-ajustement (moindres carrés)
        if Hf2 is None: break
        cur = cv2.perspectiveTransform(field_c.reshape(-1, 1, 2), Hf2.astype("float32")).reshape(-1, 2)
        # garde-fou : si ça part trop loin, on arrête
        if float(np.linalg.norm(cur - np.array(corners_px), axis=1).max()) > 0.25 * max(Ww, Hh): break
    return best, best_res

def _cdiag(s):
    """Diagnostic calibrage : imprime dans le Terminal ET écrit dans calib_diag.log (lisible après coup)."""
    try: print(s, flush=True)
    except Exception: pass
    try:
        with open(str(BASE / "calib_diag.log"), "a", encoding="utf-8") as _f:
            import time as _t; _f.write(_t.strftime("%H:%M:%S ") + str(s) + "\n")
    except Exception: pass

def _json_safe(o):
    """Convertit récursivement tout objet (numpy float32/int64/arrays, etc.)
    en types Python natifs sérialisables en JSON. Évite les 500 silencieuses
    quand FastAPI ne sait pas encoder une valeur numpy du traitement 4K."""
    try:
        import numpy as _np
    except Exception:
        _np = None
    if isinstance(o, dict):
        return {str(k): _json_safe(v) for k, v in o.items()}
    if isinstance(o, (list, tuple)):
        return [_json_safe(v) for v in o]
    if _np is not None:
        if isinstance(o, _np.ndarray):
            return [_json_safe(v) for v in o.tolist()]
        if isinstance(o, _np.generic):
            o = o.item()
    if isinstance(o, float):
        # NaN / Inf ne sont pas du JSON valide -> on neutralise
        if o != o or o in (float("inf"), float("-inf")):
            return None
        return o
    if isinstance(o, (int, str, bool)) or o is None:
        return o
    try:
        return float(o)
    except Exception:
        return str(o)

def pnl_field_pts(im, kp_th=0.3434, line_th=0.7867, refine=True):
    """Calibration forte PnLCalib : image -> caméra -> 4 coins terrain (repère 105x68).
    refine=True : optimise l'homographie sur les lignes blanches (précis mais coûteux ~qq s).
    refine=False : homographie directe (rapide) — à utiliser quand une passe de recalage lignes
                   dédiée suit derrière (ancres), pour ne pas faire deux fois le même travail."""
    P = get_pnl()
    if not P: return None
    try:
        import torch, numpy as np, cv2
        import torchvision.transforms as T
        import torchvision.transforms.functional as f
        from PIL import Image
        import time as _tm
        _T = globals().setdefault("_PNL_T", {}); _T.clear(); _t0 = _tm.perf_counter()
        dev = P["dev"]; H0, W0 = im.shape[:2]
        im = _suppress_blue(im)   # VEO double tracé : PnLCalib ne doit voir qu'un seul tracé blanc
        t = f.to_tensor(Image.fromarray(cv2.cvtColor(im, cv2.COLOR_BGR2RGB))).float().unsqueeze(0)
        if t.shape[-1] != 960: t = T.Resize((540, 960))(t)
        if _IS_WIN and _pnl_ort_load() and tuple(t.shape[-2:]) != (540, 960): t = T.Resize((540, 960))(t)   # s74 : taille fixe carte graphique
        t = t.to(dev); _, _, h, w = t.shape
        _T["prep"] = _tm.perf_counter() - _t0
        # VERROU + SYNCHRO GPU : ces deux passes du modèle de calibrage tournent sur le GPU Apple. Sans
        # sérialisation + synchro, elles se chevauchaient avec une autre opération GPU -> « command encoder
        # already encoding » -> moteur tué pendant le recalage des lignes. On force une seule à la fois, finie.
        with _INFER_LOCK:
            with torch.no_grad():
                # SYNCHRO ENTRE LES DEUX PASSES : on FERME l'encodeur Metal de la 1re passe (modèle points-clés)
                # AVANT de lancer la 2e (modèle lignes). Sans ce sync intermédiaire, sur Mac Apple 8 Go sous
                # pression mémoire, la 2e passe démarrait pendant que la 1re encodait encore -> « command encoder
                # already encoding » -> moteur tué. Un sync après CHAQUE passe = plus aucun chevauchement Metal.
                _ta = _tm.perf_counter()
                hm = _pnl_run(P, "m", t); _gpu_sync()
                _tb = _tm.perf_counter(); _T["ia_points"] = _tb - _ta
                hml = _pnl_run(P, "ml", t); _gpu_sync()
                _tc = _tm.perf_counter(); _T["ia_lignes"] = _tc - _tb
                # post-traitement des heatmaps AUSSI sur le GPU -> on le fait dans le verrou, puis on resynchronise.
                kp = P["c2d"](P["kpf"](hm[:, :-1, :, :]), threshold=kp_th)
                ln = P["c2d"](P["kpf_l"](hml[:, :-1, :, :]), threshold=line_th)
                _gpu_sync()
                _T["post"] = _tm.perf_counter() - _tc
        # (Pas de filtrage par masque pelouse ici : il supprimait des détections valides et affaiblissait
        #  la reconnaissance. La confusion ligne/panneau est gérée en aval par la cohérence temporelle
        #  des ancres, qui n'enlève aucune détection.)
        kp_dict, lines_dict = P["complete"](kp[0], ln[0], w=w, h=h, normalize=True)
        try:
            _nk = sum(1 for _v in (kp_dict.values() if hasattr(kp_dict, "values") else []) if isinstance(_v, dict) and _v)
            _nl = sum(1 for _v in (lines_dict.values() if hasattr(lines_dict, "values") else []) if _v)
            _cdiag("    [PNL-DIAG] img=%dx%d  points-cles=%d  lignes=%d  (seuils kp=%.3f ligne=%.3f)" % (W0, H0, _nk, _nl, kp_th, line_th))
        except Exception as _de:
            _cdiag("    [PNL-DIAG] compteur err: %s" % _de)
        _tv = _tm.perf_counter()
        cam = P["Cal"](iwidth=W0, iheight=H0, denormalize=True)
        cam.update(kp_dict, lines_dict)
        # Homographie du SOL (terrain plat) + RAFFINEMENT PAR LES LIGNES : l'homographie est optimisée
        # pour que les lignes du modèle se superposent aux lignes blanches réellement détectées dans
        # l'image -> calibrage beaucoup plus net le long des lignes du terrain. Repli sans raffinement
        # si l'optimisation échoue sur une image (on ne perd pas l'ancre).
        try:
            res = cam.heuristic_voting_ground(refine_lines=refine)
            if (not res or res.get("homography") is None) and refine:
                res = cam.heuristic_voting_ground(refine_lines=False)
        except Exception:
            try:
                res = cam.heuristic_voting_ground(refine_lines=False)
            except Exception:
                res = None
        _T["calcul_terrain"] = _tm.perf_counter() - _tv
        if not res or res.get("homography") is None:
            _cdiag("    [PNL-DIAG] -> VOTE CAMERA ECHOUE (pas d'homographie) : terrain non reconnu sur cette image")
            return None
        globals()["_PNL_ERR"] = float(res.get("rep_err") or 0.0)
        _cdiag("    [PNL-DIAG] -> OK homographie, err reproj=%.4f" % (globals().get("_PNL_ERR") or 0.0))
        Hi2f = np.array(res["homography"], dtype="float64")   # image(px) -> terrain (centré m)
        Hf2i = np.linalg.inv(Hi2f)                              # terrain (centré m) -> image(px)
        out = []
        for (fx, fy) in [(0, 0), (105, 0), (105, 68), (0, 68)]:
            ip = Hf2i @ np.array([fx - 52.5, fy - 34, 1.0]); _w = ip[-1]; ip = ip / (_w if abs(_w) > 1e-9 else 1e-9)   # garde anti division par zero (coin projeté à l'horizon)
            out.append({"f": [fx, fy], "i": [round(float(ip[0]) / W0, 4), round(float(ip[1]) / H0, 4)]})
        return out
    except Exception as e:
        import traceback; traceback.print_exc(); return None

def _pts_field_H(pts, corners_f):
    """s73 : homographie terrain(m) -> image normalisée depuis les points renvoyés par field_pts.
    PnLCalib renvoie les 4 COINS dans l'ordre ; le repli YOLO-pose renvoie d'AUTRES points du terrain
    (surfaces, rond central…) -> avant, on les prenait pour les 4 coins = terrain aberrant = ancre rejetée."""
    import numpy as np, cv2
    try:
        if len(pts) >= 4 and all(abs(float(pts[k]["f"][0]) - corners_f[k][0]) < 1e-3 and abs(float(pts[k]["f"][1]) - corners_f[k][1]) < 1e-3 for k in range(4)):
            src = np.array([list(corners_f[k]) for k in range(4)], dtype="float32")
            dst = np.array([[pts[k]["i"][0], pts[k]["i"][1]] for k in range(4)], dtype="float32")
            return cv2.getPerspectiveTransform(src, dst)
        F = np.array([[float(p["f"][0]), float(p["f"][1])] for p in pts], dtype="float32")
        I = np.array([[float(p["i"][0]), float(p["i"][1])] for p in pts], dtype="float32")
        if len(F) < 4: return None
        Hm, _m = cv2.findHomography(F, I, cv2.RANSAC if len(F) > 4 else 0, 0.01)
        return Hm
    except Exception:
        return None

# s74 — CALIBRAGE SUR LA CARTE GRAPHIQUE, QUELLE QU'ELLE SOIT (PC Windows).
# PyTorch pour Windows n'utilise que le processeur (sauf NVIDIA avec une version spéciale de 3 Go). On
# convertit donc UNE FOIS les 2 réseaux PnLCalib au format ONNX et on les exécute avec ONNX Runtime +
# DirectML, qui fonctionne sur TOUTE carte graphique DirectX 12 (NVIDIA, AMD, Intel, intégrée ou non).
# Même réseau, mêmes poids -> même résultat (vérifié à la conversion), seulement plus rapide. Repli
# automatique sur l'ancien chemin (PyTorch) si quoi que ce soit échoue.
_PNL_ORT = {"kp": None, "ln": None, "state": "", "prov": "", "ms": None}
_PNL_ORT_LOCK = threading.Lock()
def _pnl_onnx_paths():
    return PNL_DIR / "pnl_kp_960x540.onnx", PNL_DIR / "pnl_lines_960x540.onnx", PNL_DIR / "pnl_onnx.ok"
def _ort_present():
    try:
        import importlib.util as _iu
        return _iu.find_spec("onnxruntime") is not None
    except Exception:
        return False
def _ort_dml_ok():
    try:
        import onnxruntime as _ort
        return "DmlExecutionProvider" in _ort.get_available_providers()
    except Exception:
        return False
def _pnl_ort_sessions(kp, ln):
    import onnxruntime as _ort
    so = _ort.SessionOptions()
    so.enable_mem_pattern = False                      # exigé par DirectML
    so.execution_mode = _ort.ExecutionMode.ORT_SEQUENTIAL
    so.graph_optimization_level = _ort.GraphOptimizationLevel.ORT_ENABLE_ALL
    last = None
    for pv in ([("DmlExecutionProvider", {"performance_preference": "high_performance", "device_filter": "gpu"}), "CPUExecutionProvider"],
               ["DmlExecutionProvider", "CPUExecutionProvider"]):
        try:
            return _ort.InferenceSession(str(kp), so, providers=pv), _ort.InferenceSession(str(ln), so, providers=pv)
        except Exception as e:
            last = e
    raise last
def _pnl_ort_load():
    """Charge les 2 réseaux DirectML si la conversion a été faite ET validée. True si prêt."""
    if not _IS_WIN:
        return False
    if _PNL_ORT.get("kp") is not None:
        return True
    kp, ln, okf = _pnl_onnx_paths()
    if not (kp.exists() and ln.exists() and okf.exists()) or not _ort_dml_ok():
        return False
    with _PNL_ORT_LOCK:
        if _PNL_ORT.get("kp") is not None:
            return True
        try:
            s1, s2 = _pnl_ort_sessions(kp, ln)
            _PNL_ORT.update(kp=s1, ln=s2, prov=(s1.get_providers() or ["?"])[0], state="prêt")
            print("Calibrage terrain : carte graphique (DirectML) ✅", flush=True)
            return True
        except Exception as e:
            _PNL_ORT["state"] = "chargement impossible : %s" % e
            print("Calibrage carte graphique indisponible -> processeur :", e, flush=True)
            return False
def _pnl_run(P, which, t):
    """Exécute un réseau PnLCalib : carte graphique (DirectML) si prête, sinon PyTorch (inchangé)."""
    sess = _PNL_ORT.get("kp" if which == "m" else "ln")
    if sess is not None and tuple(t.shape) == (1, 3, 540, 960):
        try:
            import torch
            y = sess.run(None, {sess.get_inputs()[0].name: t.detach().cpu().numpy()})[0]
            return torch.from_numpy(y)
        except Exception as e:
            _PNL_ORT.update(kp=None, ln=None, state="erreur, repli processeur : %s" % e)
            print("Calibrage carte graphique : erreur -> repli processeur :", e, flush=True)
    return P[which](t)
def _pnl_onnx_export():
    """Convertit les 2 réseaux PnLCalib en ONNX (960x540) puis VALIDE : mêmes sorties que PyTorch."""
    import torch, numpy as np, time as _tm
    was = bool(_PNL)
    P = get_pnl()
    if not P:
        return False
    kp, ln, okf = _pnl_onnx_paths()
    try:
        x0 = torch.zeros(1, 3, 540, 960)
        for key, path in (("m", kp), ("ml", ln)):
            part = str(path) + ".part"; done = False; last = None
            for kw in ({"dynamo": False}, {}, {"dynamo": True}):
                try:
                    with torch.no_grad():
                        torch.onnx.export(P[key], (x0,), part, input_names=["x"], output_names=["y"],
                                          opset_version=17, do_constant_folding=True, **kw)
                    done = True; break
                except Exception as e:
                    last = e
            if not done:
                raise RuntimeError("conversion %s : %s" % (key, last))
            os.replace(part, str(path))
        s1, s2 = _pnl_ort_sessions(kp, ln)
        xr = torch.rand(1, 3, 540, 960)
        with torch.no_grad():
            _t0 = _tm.perf_counter(); r1 = P["m"](xr).cpu().numpy(); r2 = P["ml"](xr).cpu().numpy(); _tpt = _tm.perf_counter() - _t0
        o1 = s1.run(None, {"x": xr.numpy()})[0]; o2 = s2.run(None, {"x": xr.numpy()})[0]
        e1 = float(np.abs(o1 - r1).max()) / (float(np.abs(r1).max()) + 1e-6)
        e2 = float(np.abs(o2 - r2).max()) / (float(np.abs(r2).max()) + 1e-6)
        if o1.shape != r1.shape or o2.shape != r2.shape or e1 > 0.02 or e2 > 0.02:
            _PNL_ORT["state"] = "résultat différent (écart %.4f / %.4f) -> non utilisé" % (e1, e2)
            print("Calibrage carte graphique : écart trop grand, on reste sur le processeur", e1, e2, flush=True)
            return False
        _t0 = _tm.perf_counter()
        for _ in range(3):
            s1.run(None, {"x": xr.numpy()}); s2.run(None, {"x": xr.numpy()})
        _tg = (_tm.perf_counter() - _t0) / 3
        okf.write_text("ok %.5f %.5f" % (e1, e2))
        _PNL_ORT["ms"] = [round(_tpt * 1000), round(_tg * 1000)]
        print("Calibrage terrain : carte graphique PRÊTE — par ancre : processeur %.0f ms -> carte graphique %.0f ms (x%.1f)"
              % (_tpt * 1000, _tg * 1000, _tpt / max(1e-3, _tg)), flush=True)
        return True
    finally:
        if not was:   # modèles chargés seulement pour la conversion -> mémoire rendue
            try:
                globals()["_PNL"] = None
                import gc; gc.collect()
            except Exception:
                pass
def _pnl_dml_bg_prepare():
    """Windows : prépare en arrière-plan le calibrage sur carte graphique (une seule fois)."""
    try:
        if pick_device() != "cpu":
            return                      # carte NVIDIA déjà utilisée par PyTorch (version CUDA)
        if _pnl_ort_load():
            return
        if not _ort_dml_ok():
            if _ort_present():
                _PNL_ORT["state"] = "onnxruntime sans DirectML déjà installé -> non modifié"
                return
            mk = BASE / ".dml_pip_try"
            try:
                if mk.exists() and (time.time() - mk.stat().st_mtime) < 86400:
                    return
                mk.write_text(str(time.time()))
            except Exception:
                pass
            _PNL_ORT["state"] = "installation…"
            print("Accélération PC : installation du calcul sur carte graphique (DirectML) en arrière-plan…", flush=True)
            _kw = {"creationflags": getattr(subprocess, "CREATE_NO_WINDOW", 0x08000000)} if _IS_WIN else {}
            r = subprocess.run([_sys0.executable, "-m", "pip", "install", "--disable-pip-version-check", "-q",
                                "-c", _pip_contraintes(), "onnxruntime-directml", "onnx", "onnxscript"], capture_output=True, timeout=2400, **_kw)
            if r.returncode != 0:
                _PNL_ORT["state"] = "installation échouée"
                print("Accélération PC : installation DirectML échouée :", (r.stderr or b"")[-300:], flush=True)
                return
            try:
                import importlib as _il; _il.invalidate_caches()
            except Exception:
                pass
            if not _ort_dml_ok():
                _PNL_ORT["state"] = "DirectML indisponible sur ce PC"
                return
        _PNL_ORT["state"] = "conversion…"
        if _pnl_onnx_export():
            _pnl_ort_load()
    except Exception as e:
        _PNL_ORT["state"] = "échec : %s" % e
        print("Accélération PC (calibrage carte graphique) :", e, flush=True)
def _win_accel_bg():
    time.sleep(25)            # s99 : laisse l'app s'ouvrir, puis vérifie que PyTorch marche sur ce PC
    if not _torch_utilisable(): return
    _ov_bg_prepare()          # suivi joueurs (OpenVINO)
    _pnl_dml_bg_prepare()     # calibrage terrain (DirectML, toute carte graphique)

def field_pts(im, minp=15, refine=True):
    """Calibration : PnLCalib (fort) en priorité, sinon repli YOLO-pose 32 points."""
    p = pnl_field_pts(im, refine=refine)
    if p and len(p) >= 4: return p
    return ai_field_pts(im, min_inliers=max(4, int(minp)))

def pnl_reproj_err(im, Hf):
    """Mesure le décalage RÉEL d'une homographie Hf (terrain 0..105 -> image normalisée) :
    re-détecte les points-clés du terrain et compare aux positions projetées. Renvoie l'erreur
    médiane normalisée (0 = parfait), ou None si pas assez de points détectés."""
    P = get_pnl()
    if not P:
        return None
    try:
        import torch, numpy as np, cv2
        import torchvision.transforms as T
        import torchvision.transforms.functional as f
        from PIL import Image
        t = f.to_tensor(Image.fromarray(cv2.cvtColor(im, cv2.COLOR_BGR2RGB))).float().unsqueeze(0)
        if t.shape[-1] != 960:
            t = T.Resize((540, 960))(t)
        if _IS_WIN and _pnl_ort_load() and tuple(t.shape[-2:]) != (540, 960): t = T.Resize((540, 960))(t)
        t = t.to(P["dev"]); _, _, h, w = t.shape
        # MÊME PROTECTION QUE L'INFÉRENCE PRINCIPALE : verrou + synchro GPU (cette passe n'était ni sérialisée
        # ni synchronisée -> pouvait chevaucher une autre opération Metal -> « command encoder already encoding »).
        with _INFER_LOCK:
            with torch.no_grad():
                hm = _pnl_run(P, "m", t); _gpu_sync()
                _kpc_t = P["kpf"](hm[:, :-1, :, :]); _gpu_sync()
        kpc = _kpc_t[0].cpu().numpy()  # (C,1,3) [x,y,score] px réseau
        kw = P["kw"]; errs = []
        for k in range(min(len(kw), kpc.shape[0])):
            if float(kpc[k, 0, 2]) < 0.5:
                continue
            dx = float(kpc[k, 0, 0]) / w; dy = float(kpc[k, 0, 1]) / h
            px, py = _aph(Hf, kw[k][0] + 52.5, kw[k][1] + 34.0)
            errs.append(((dx - px) ** 2 + (dy - py) ** 2) ** 0.5)
        if len(errs) < 4:
            return None
        errs.sort()
        return errs[len(errs) // 2]  # médiane (normalisée)
    except Exception as e:
        print("pnl_reproj_err err:", e)
        return None

NANO_BB = BASE / "nanotrack_backbone.onnx"
NANO_HEAD = BASE / "nanotrack_head.onnx"
def _dl(url, path, min_size=1000):
    try:
        import urllib.request, shutil
        req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
        with urllib.request.urlopen(req, timeout=120) as r, open(path, "wb") as f:
            shutil.copyfileobj(r, f, length=1 << 20)
        ok = path.exists() and path.stat().st_size > min_size
        if not ok:
            print("dl trop petit", url, path.stat().st_size if path.exists() else 0)
        return ok
    except Exception as e:
        print("dl fail", url, e)
        return False
_NANO_OK = None  # None=inconnu, False=indispo (ne plus réessayer)
def make_tracker(kind):
    """Crée un traqueur d'objet OpenCV : 'nano' (rapide, réseau) ou 'csrt' (précis)."""
    import cv2
    global _NANO_OK
    if kind == "nano" and _NANO_OK is not False:
        try:
            if not (NANO_BB.exists() and NANO_HEAD.exists()):
                for url in ("https://raw.githubusercontent.com/opencv/opencv_zoo/main/models/object_tracking_nanotrack/object_tracking_nanotrack_backbone_2022nov.onnx",
                            "https://media.githubusercontent.com/media/opencv/opencv_zoo/main/models/object_tracking_nanotrack/object_tracking_nanotrack_backbone_2022nov.onnx"):
                    if _dl(url, NANO_BB): break
                for url in ("https://raw.githubusercontent.com/opencv/opencv_zoo/main/models/object_tracking_nanotrack/object_tracking_nanotrack_head_2022nov.onnx",
                            "https://media.githubusercontent.com/media/opencv/opencv_zoo/main/models/object_tracking_nanotrack/object_tracking_nanotrack_head_2022nov.onnx"):
                    if _dl(url, NANO_HEAD): break
            if NANO_BB.exists() and NANO_HEAD.exists():
                p = cv2.TrackerNano_Params(); p.backbone = str(NANO_BB); p.neckhead = str(NANO_HEAD)
                _NANO_OK = True
                return cv2.TrackerNano_create(p)
            _NANO_OK = False  # téléchargement impossible -> on n'essaiera plus, repli CSRT
        except Exception as e:
            _NANO_OK = False
            print("nano indispo, repli CSRT:", e)
    for maker in ("TrackerCSRT_create",):
        try:
            return getattr(cv2, maker)()
        except Exception:
            pass
    try:
        return cv2.legacy.TrackerCSRT_create()
    except Exception:
        return None

_DET_CACHE = {}   # détections YOLO partagées entre joueurs d'un même clip : {(src, index_image): [(cx,cy,w,h),...]}
def _extract_light_segment(src, start, dur, out):
    """Extrait un court extrait RÉDUIT (<=720 px de large, GPU) du segment à suivre, pour NE PAS
    décoder la vidéo 4K entière en mémoire (cause de l'OOM qui tue le moteur sur un Mac 8 Go).
    -ss AVANT -i = seek rapide SANS tout décoder, sortie recalée à 0 = image 0 = instant 'start'.
    GPU videotoolbox d'abord, repli CPU libx264. Renvoie True si l'extrait est créé."""
    import subprocess
    try:
        if os.path.exists(out): os.remove(out)
    except Exception: pass
    vf = "scale='min(720,iw)':-2"
    attempts = [
        ["-hwaccel", "videotoolbox", "-ss", str(max(0.0, start)), "-i", src, "-t", str(max(0.1, dur)),
         "-an", "-vf", vf, "-c:v", "h264_videotoolbox", "-b:v", "5M", "-g", "30"],
        ["-ss", str(max(0.0, start)), "-i", src, "-t", str(max(0.1, dur)),
         "-an", "-vf", vf, "-c:v", "libx264", "-preset", "ultrafast", "-crf", "24"],
    ]
    for ff in _ffmpeg_bins():
        for tail in attempts:
            try:
                r = subprocess.run([ff, "-y"] + tail + [out],
                                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=120)
                if r.returncode == 0 and os.path.exists(out) and os.path.getsize(out) > 1000:
                    return True
            except Exception:
                continue
    return False


def _extract_lowres_frame(src, t, out):
    """Extrait UNE image réduite (<=720 px de large, GPU) à l'instant t, SANS décoder la 4K en mémoire
    (évite l'OOM du moteur sur un Mac 8 Go lors de la détection des joueurs). Renvoie True si créée."""
    import subprocess
    try:
        if os.path.exists(out): os.remove(out)
    except Exception: pass
    vf = "scale='min(720,iw)':-2"
    attempts = [
        ["-hwaccel", "videotoolbox", "-ss", str(max(0.0, t)), "-i", src, "-frames:v", "1", "-vf", vf],
        ["-ss", str(max(0.0, t)), "-i", src, "-frames:v", "1", "-vf", vf],
    ]
    for ff in _ffmpeg_bins():
        for tail in attempts:
            try:
                r = subprocess.run([ff, "-y"] + tail + [out],
                                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=30)
                if r.returncode == 0 and os.path.exists(out) and os.path.getsize(out) > 500:
                    return True
            except Exception:
                continue
    return False


def run_track1(job_id, video_path, t0s, t1s, seedx, seedy, model_name, imgsz, conf, poly=None, cals=None, tracker="csrt", seed_bw=0.0, seed_bh=0.0, t0min=None):
    """Suivi MONO-joueur type LiveTag : un traqueur d'objet (CSRT/Nano) VERROUILLÉ sur le
    joueur cliqué, suivi image par image, avec re-détection périodique anti-dérive."""
    job = JOBS[job_id]
    _tlog("TRACK1 enter job=%s light=%s t0=%.2f t1=%.2f" % (job_id, bool(JOBS.get(job_id, {}).get("light")), (t0s or 0), (t1s or 0)))
    try:
        import cv2
        # MÉTADONNÉES SANS DÉCODAGE (anti-OOM) : NE PAS ouvrir la 4K dans OpenCV juste pour lire fps/largeur/
        # hauteur -> ça allouait un décodeur 4K et pouvait tuer le moteur sur un Mac 8 Go. ffprobe ne décode rien.
        _vi = {}
        try: _vi = _probe_vinfo(str(video_path)) or {}
        except Exception: _vi = {}
        try: W = int(_vi.get("width") or 0); H = int(_vi.get("height") or 0)
        except Exception: W = 0; H = 0
        fps = 0.0
        try:
            _fr = _vi.get("avg_frame_rate") or _vi.get("r_frame_rate") or ""
            if "/" in str(_fr):
                _n, _d = str(_fr).split("/"); fps = (float(_n) / float(_d)) if float(_d) else 0.0
            elif _fr: fps = float(_fr)
        except Exception: fps = 0.0
        if not fps or fps <= 0: fps = 25.0
        try: dur_total = _src_dur(str(video_path)) or 0.0
        except Exception: dur_total = 0.0
        if W <= 0 or H <= 0:   # repli rare : OpenCV en DERNIER recours
            c0 = cv2.VideoCapture(str(video_path))
            _f2 = c0.get(cv2.CAP_PROP_FPS) or 0.0
            if _f2 and _f2 > 0: fps = _f2
            W = int(c0.get(cv2.CAP_PROP_FRAME_WIDTH) or 0); H = int(c0.get(cv2.CAP_PROP_FRAME_HEIGHT) or 0)
            _nt = int(c0.get(cv2.CAP_PROP_FRAME_COUNT) or 0); c0.release()
            if not dur_total and _nt and fps: dur_total = _nt / fps
        _tlog("TRACK1 meta W=%s H=%s fps=%s dur=%.1f" % (W, H, fps, dur_total or 0))
        # VITESSE : plus de ré-encodage du segment. On lit DIRECTEMENT dans la vidéo (seek),
        # on saute à l'instant de départ et on s'arrête à t1. Mêmes images d'origine = même qualité.
        offset = max(0.0, t0s); src = str(video_path)
        t1eff = t1s if (t1s and t1s > 0) else dur_total
        total = max(1, int(round((t1eff - offset) * fps)))   # nb d'images du segment (barre de progression)
        start_fi = int(round(offset * fps))
        device = pick_device(); job["state"] = "running"; job["msg"] = "Suivi IA…"

        # ===== MODE RAPIDE (correction LiveTag) : traqueur d'objet PUR (CSRT/Nano), SANS YOLO ni ReID.
        # Sur une correction, l'utilisateur guide lui-même -> on suit juste SA boîte, image par image, sur une
        # image réduite (rapide). Quasi temps réel au lieu de plusieurs minutes. S'il dérive, il re-corrige. =====
        if globals().get("_TRACK_LIGHT_FLAG") or JOBS[job_id].get("light"):
            try:
                import numpy as _np, time as _time
                _tlog("LIGHT start job=%s W=%s H=%s fps=%s off=%.2f t1=%.2f seed=(%.3f,%.3f) bw=%.3f bh=%.3f src=%s" % (
                    job_id, W, H, fps, offset, (t1eff or 0), seedx, seedy, seed_bw, seed_bh, os.path.basename(src)))
                # LOW-MEM (anti-OOM) : au lieu d'ouvrir le décodeur 4K (qui tue le moteur quand la RAM est
                # saturée), on extrait un petit extrait réduit du segment [offset, t1eff] et on suit DESSUS.
                # Mémoire ~16x plus faible. On garde le MÊME repère de temps (image 0 de l'extrait = 'offset').
                seg_path = str(job["dir"] / "_lightseg.mp4")
                seg_dur = max(0.2, (t1eff - offset) + 0.25)
                cap = None; _proxy_ok = False
                try:
                    if _extract_light_segment(src, offset, seg_dur, seg_path) and os.path.getsize(seg_path) > 1000:
                        cap = cv2.VideoCapture(seg_path)
                        _fps2 = cap.get(cv2.CAP_PROP_FPS) or fps; _w2 = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH) or 0); _h2 = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT) or 0)
                        if _w2 > 0 and _h2 > 0:
                            fps = _fps2 or fps; W = _w2; H = _h2; _proxy_ok = True
                            _tlog("LIGHT proxy seg ok W=%s H=%s fps=%s" % (W, H, fps))
                        else:
                            cap.release(); cap = None
                except Exception as _se:
                    _tlog("LIGHT proxy seg fail: " + str(_se)); cap = None
                if cap is None:
                    # repli : ancien chemin (lecture directe dans la source, avec seek)
                    cap = cv2.VideoCapture(src)
                    sfi = int(round(offset * fps)) if fps else 0
                    try: cap.set(cv2.CAP_PROP_POS_FRAMES, max(0, sfi))
                    except Exception: pass
                ret, frame = cap.read()
                _tlog("LIGHT seed-read ok=%s" % bool(ret))
                if not ret:
                    cap.release(); job["state"] = "error"; job["msg"] = "image de départ introuvable"; _tlog("LIGHT abort: seed introuvable"); return
                def _clampi(v, lo, hi): return int(max(lo, min(hi, v)))
                def _clampf(v, lo, hi): return max(lo, min(hi, v))
                # TAILLE AFFICHÉE = EXACTEMENT ta boîte dessinée (on ne l'agrandit plus).
                bw_px = (seed_bw * W) if (seed_bw and seed_bw > 0) else 0.045 * W
                bh_px = (seed_bh * H) if (seed_bh and seed_bh > 0) else 0.13 * H
                # TAILLE D'INIT du tracker : léger plancher UNIQUEMENT si ta boîte est minuscule (sinon CSRT
                # décroche), mais ça ne change PAS la taille affichée (on garde bw_px/bh_px pour le rendu).
                init_bw = max(bw_px, 0.022 * W, 12.0); init_bh = max(bh_px, 0.075 * H, 22.0)
                foot_y = seedy * H; cx0 = seedx * W; cy0 = foot_y - bh_px / 2.0
                bx = _clampf(cx0 - init_bw / 2.0, 0, W - 2); by = _clampf((foot_y - init_bh) , 0, H - 2)
                bw0 = max(2.0, min(init_bw, W - bx)); bh0 = max(2.0, min(init_bh, H - by))
                lpts = []
                def lrec(t, cxf, cyf, wwf, hhf, cc):
                    lpts.append({"t": round(t, 3), "x": round(cxf / W, 4), "y": round(min(1.0, (cyf + hhf / 2) / H), 4),
                                 "w": round(wwf / W, 4), "h": round(hhf / H, 4), "c": round(cc, 2)})
                lrec(offset, cx0, cy0, bw_px, bh_px, 0.95)
                # ===== TRAQUEUR D'OBJET CSRT (robuste, type LiveTag) sur l'extrait 720p (léger -> aucun risque
                # mémoire). Il SUIT réellement le joueur image par image. Repli = correspondance d'image. =====
                # ÉCHAUFFEMENT (une seule fois) : la TOUTE PREMIÈRE init CSRT d'OpenCV « démarre à froid » et peut
                # ne pas accrocher -> le 1er joueur ne suivait pas. On amorce le traqueur sur une image bidon une
                # fois pour toutes, pour que le 1er vrai suivi soit déjà chaud.
                if not globals().get("_CSRT_WARM"):
                    try:
                        _wt = make_tracker("csrt")
                        if _wt is not None:
                            _dum = _np.zeros((120, 120, 3), dtype="uint8"); _dum[40:90, 45:80] = 200
                            _wt.init(_dum, (45, 40, 32, 48)); _wt.update(_dum)
                    except Exception: pass
                    globals()["_CSRT_WARM"] = True
                trk = None
                try: trk = make_tracker("csrt")
                except Exception: trk = None
                use_csrt = False
                if trk is not None:
                    try:
                        trk.init(frame, (int(bx), int(by), int(bw0), int(bh0))); use_csrt = True
                    except Exception as _ie:
                        use_csrt = False; _tlog("LIGHT csrt init fail: " + str(_ie))
                _tlog("LIGHT tracker=%s" % ("csrt" if use_csrt else "template"))
                k = 0; nloss = 0
                if use_csrt:
                    # ===== s57 : PASSE CSRT ROBUSTE (anti-trous) =====
                    # Avant : au 1er décrochage du traqueur, plus aucun point n'était enregistré et, après 12 images
                    # perdues (~0,5 s), le suivi s'ARRÊTAIT -> le dessin disparaissait pour le reste du clip.
                    # Maintenant : (1) on ré-accroche le joueur par son APPARENCE (gabarit pris dans TA boîte) autour
                    # de la position prédite et on relance le traqueur ; (2) pendant la recherche on enregistre la
                    # position PRÉDITE (le dessin reste sur le joueur) ; (3) à la ré-accroche, le pont prédit est
                    # recalé en ligne droite sur la vraie position. On n'abandonne qu'après ~3 s sans le retrouver.
                    _fpsL = float(fps if fps else 25.0)
                    def _rec(tt, cxp, footp, cc):
                        return {"t": round(tt, 3), "x": round(_clampf(cxp, 0, W) / W, 4), "y": round(min(1.0, max(0.0, footp) / H), 4),
                                "w": round(bw_px / W, 4), "h": round(bh_px / H, 4), "c": round(cc, 2)}
                    def _bridge(pts, idxs, t_new, cx_new, foot_new):
                        i0 = idxs[0] - 1
                        if i0 < 0: return
                        A = pts[i0]; tA = A["t"]; span = max(1e-3, t_new - tA)
                        xn = _clampf(cx_new, 0, W) / W; yn = min(1.0, max(0.0, foot_new) / H)
                        for i in idxs:
                            f = (pts[i]["t"] - tA) / span
                            pts[i]["x"] = round(A["x"] + (xn - A["x"]) * f, 4); pts[i]["y"] = round(A["y"] + (yn - A["y"]) * f, 4); pts[i]["c"] = 0.5
                    def _crop_g(g, x, y, w, h):
                        x0 = _clampi(x, 0, g.shape[1] - 2); y0 = _clampi(y, 0, g.shape[0] - 2)
                        x1 = _clampi(x + w, x0 + 2, g.shape[1]); y1 = _clampi(y + h, y0 + 2, g.shape[0])
                        return g[y0:y1, x0:x1].copy()
                    def _jersey(img, cxp, footp, ww, hh):
                        # couleur du MAILLOT (haut du corps, pelouse exclue) -> refuse un obstacle / un adversaire
                        try:
                            x0 = _clampi(cxp - ww * 0.35, 0, img.shape[1] - 2); x1 = _clampi(cxp + ww * 0.35, x0 + 2, img.shape[1])
                            y0 = _clampi(footp - hh * 0.92, 0, img.shape[0] - 2); y1 = _clampi(footp - hh * 0.45, y0 + 2, img.shape[0])
                            hsv = cv2.cvtColor(img[y0:y1, x0:x1], cv2.COLOR_BGR2HSV)
                            msk = cv2.bitwise_not(cv2.inRange(hsv, (35, 40, 40), (85, 255, 255)))
                            hh_ = cv2.calcHist([hsv], [0, 1], msk, [18, 8], [0, 180, 0, 256])
                            if hh_.sum() < 1: return None
                            cv2.normalize(hh_, hh_, 0, 1, cv2.NORM_MINMAX); return hh_
                        except Exception:
                            return None
                    def _jsim(a, b):
                        if a is None or b is None: return 0.5
                        return max(0.0, min(1.0, (cv2.compareHist(a, b, cv2.HISTCMP_CORREL) + 1.0) / 2.0))
                    def _csrt_pass(capo, frame0, tr):
                        pts = [dict(lpts[0])]
                        tw_ = max(4, int(bw0)); th_ = max(6, int(bh0))
                        # gabarits en COULEUR (un obstacle gris ne ressemble plus à un joueur en maillot)
                        tmpl_seed = _crop_g(frame0, int(bx), int(by), tw_, th_); tmpl_last = tmpl_seed
                        jer_seed = _jersey(frame0, bx + bw0 / 2.0, by + bh0, bw0, bh0)
                        lcx = bx + bw0 / 2.0; lfoot = by + bh0; vx = 0.0; vy = 0.0
                        nl = 0; kk = 0; ngood = 0; pred_idx = []
                        MAXPRED = int(round(_fpsL * 1.2)); MAXLOSS = int(round(_fpsL * 3.0)); KEEP = int(round(_fpsL * 0.5))
                        while True:
                            if JOBS.get(job_id, {}).get("cancel"): break
                            rr, ff = capo.read()
                            if not rr: break
                            kk += 1; tt = offset + kk / _fpsL
                            if t1eff and tt > t1eff + 1e-3: break
                            okb = False; bb = None
                            if tr is not None:
                                try: okb, bb = tr.update(ff)
                                except Exception: okb = False
                            if okb and bb is not None and bb[2] > 1 and bb[3] > 1:
                                ncx = bb[0] + bb[2] / 2.0; nfoot = bb[1] + bb[3]
                                if pred_idx: _bridge(pts, pred_idx, tt, ncx, nfoot)
                                pred_idx = []
                                vx = 0.7 * vx + 0.3 * (ncx - lcx) / float(nl + 1); vy = 0.7 * vy + 0.3 * (nfoot - lfoot) / float(nl + 1)
                                lcx, lfoot = ncx, nfoot; nl = 0; ngood += 1
                                pts.append(_rec(tt, ncx, nfoot, 0.9))
                                if (ngood % 15) == 0:
                                    try: tmpl_last = _crop_g(ff, int(ncx - tw_ / 2.0), int(nfoot - th_), tw_, th_)
                                    except Exception: pass
                            else:
                                nl += 1
                                pcx = lcx + vx * nl * 0.85; pfoot = lfoot + vy * nl * 0.85
                                best = -1.0; bl = None
                                try:
                                    g = ff
                                    mx = tw_ * 1.5 + abs(vx) * nl; my = th_ * 0.8 + abs(vy) * nl
                                    rx0 = _clampi(pcx - tw_ / 2.0 - mx, 0, g.shape[1] - 2); ry0 = _clampi(pfoot - th_ - my, 0, g.shape[0] - 2)
                                    rx1 = _clampi(pcx + tw_ / 2.0 + mx, rx0 + tw_ + 1, g.shape[1]); ry1 = _clampi(pfoot + my, ry0 + th_ + 1, g.shape[0])
                                    region = g[ry0:ry1, rx0:rx1]
                                    for tp in (tmpl_last, tmpl_seed):
                                        if tp is None or region.shape[0] <= tp.shape[0] or region.shape[1] <= tp.shape[1]: continue
                                        res = cv2.matchTemplate(region, tp, cv2.TM_CCOEFF_NORMED); _, mval, _, mloc = cv2.minMaxLoc(res)
                                        if mval > best: best = mval; bl = (rx0 + mloc[0], ry0 + mloc[1], tp.shape[1], tp.shape[0])
                                except Exception:
                                    best = -1.0
                                ok_re = False
                                if best >= 0.60 and bl is not None:
                                    fx0, fy0, tpw, tph = bl
                                    ncx = fx0 + tpw / 2.0; nfoot = fy0 + tph
                                    # même MAILLOT exigé (sinon obstacle / joueur adverse) -> sinon on continue à prédire
                                    ok_re = (_jsim(jer_seed, _jersey(ff, ncx, nfoot, tpw, tph)) >= 0.60)
                                if ok_re:
                                    try:
                                        tr = make_tracker("csrt")
                                        if tr is not None: tr.init(ff, (int(fx0), int(fy0), int(tpw), int(tph)))
                                    except Exception:
                                        tr = None
                                    # ré-accroche PROVISOIRE : ce point sera recalé avec le pont dès que le traqueur
                                    # retient vraiment le joueur (anti fausse ré-accroche sur un bord d'obstacle).
                                    lcx, lfoot = ncx, nfoot; vx *= 0.5; vy *= 0.5
                                    pts.append(_rec(tt, ncx, nfoot, 0.6)); pred_idx.append(len(pts) - 1)
                                else:
                                    if nl <= MAXPRED:
                                        pts.append(_rec(tt, pcx, pfoot, 0.25)); pred_idx.append(len(pts) - 1)
                                    if nl > MAXLOSS:
                                        break
                            if total: job["progress"] = min(98, int(kk / float(total) * 100))
                            job["msg"] = f"Suivi rapide… {job['progress']}%"
                            if (kk % 12) == 0: _time.sleep(0.001)
                            if (kk % 25) == 0: _tlog("LIGHT frame k=%d t=%.2f pts=%d lost=%d" % (kk, tt, len(pts), nl))
                        # jamais retrouvé : on ne garde qu'un COURT pont prédit (non vérifié) puis la piste s'arrête
                        if pred_idx and len(pred_idx) > KEEP:
                            drop = set(pred_idx[KEEP:]); pts = [p for i, p in enumerate(pts) if i not in drop]
                        return pts, kk
                    lpts, k = _csrt_pass(cap, frame, trk)
                    # ===== 2e PASSE si la 1re est IMMOBILE : le tout 1er suivi CSRT peut rater « à froid » (boîte
                    # figée sur la graine). On relance alors UNE fois sur un traqueur neuf. =====
                    def _stat(pts):
                        if not pts or len(pts) <= 12: return False
                        _xs = [p["x"] for p in pts]; _ys = [p["y"] for p in pts]
                        return (max(_xs) - min(_xs) < 0.012) and (max(_ys) - min(_ys) < 0.012)
                    if _stat(lpts):
                        _tlog("LIGHT 1re passe immobile -> 2e passe CSRT (traqueur chaud)")
                        try:
                            c2 = cv2.VideoCapture(seg_path) if (_proxy_ok and os.path.exists(seg_path)) else cv2.VideoCapture(src)
                            if not (_proxy_ok and os.path.exists(seg_path)):
                                try: c2.set(cv2.CAP_PROP_POS_FRAMES, max(0, int(round(offset * fps))))
                                except Exception: pass
                            r2, f2 = c2.read(); t2 = make_tracker("csrt")
                            if r2 and t2 is not None:
                                t2.init(f2, (int(bx), int(by), int(bw0), int(bh0)))
                                lpts2, k2 = _csrt_pass(c2, f2, t2)
                                if (not _stat(lpts2)) and len(lpts2) > 12:
                                    lpts = lpts2; k = k2; _tlog("LIGHT 2e passe OK pts=%d" % len(lpts))
                            c2.release()
                        except Exception as _re2:
                            _tlog("LIGHT 2e passe échec: " + str(_re2))
                else:
                    # ---- REPLI : correspondance d'image (si CSRT indisponible sur ce build OpenCV) ----
                    scale = 1.0
                    if W > 640: scale = 640.0 / float(W)
                    SW = max(2, int(round(W * scale))); SH = max(2, int(round(H * scale)))
                    def _gray(im):
                        g = im if (scale >= 0.999) else cv2.resize(im, (SW, SH))
                        return cv2.cvtColor(g, cv2.COLOR_BGR2GRAY)
                    bws = max(10, int(round(bw_px * scale))); bhs = max(12, int(round(bh_px * scale)))
                    cxs = seedx * SW; cys = (seedy * SH) - bhs / 2.0
                    g0 = _gray(frame)
                    tx0 = _clampi(cxs - bws / 2.0, 0, SW - 2); ty0 = _clampi(cys - bhs / 2.0, 0, SH - 2)
                    tx1 = _clampi(tx0 + bws, tx0 + 2, SW); ty1 = _clampi(ty0 + bhs, ty0 + 2, SH)
                    tmpl = g0[ty0:ty1, tx0:tx1].copy(); tW = tx1 - tx0; tH = ty1 - ty0
                    cx = (tx0 + tW / 2.0); cy = (ty0 + tH / 2.0); vx = 0.0; vy = 0.0
                    while True:
                        if JOBS.get(job_id, {}).get("cancel"): break
                        ret, frame = cap.read()
                        if not ret: break
                        k += 1; t = offset + k / float(fps if fps else 25.0)
                        if t1eff and t > t1eff + 1e-3: break
                        locked = False
                        try:
                            g = _gray(frame); pcx = cx + vx; pcy = cy + vy
                            mx = tW * 0.6 + abs(vx) * 1.4; my = tH * 0.6 + abs(vy) * 1.4
                            rx0 = _clampi(pcx - tW / 2.0 - mx, 0, SW - 2); ry0 = _clampi(pcy - tH / 2.0 - my, 0, SH - 2)
                            rx1 = _clampi(pcx - tW / 2.0 + tW + mx, rx0 + tW + 1, SW); ry1 = _clampi(pcy - tH / 2.0 + tH + my, ry0 + tH + 1, SH)
                            region = g[ry0:ry1, rx0:rx1]
                            if region.shape[0] >= tH + 1 and region.shape[1] >= tW + 1:
                                res = cv2.matchTemplate(region, tmpl, cv2.TM_CCOEFF_NORMED); _, mxv, _, mxl = cv2.minMaxLoc(res)
                                if mxv >= 0.26:
                                    ncx = rx0 + mxl[0] + tW / 2.0; ncy = ry0 + mxl[1] + tH / 2.0
                                    vx = 0.6 * vx + 0.4 * (ncx - cx); vy = 0.6 * vy + 0.4 * (ncy - cy)
                                    cx = ncx; cy = ncy; nloss = 0; locked = True
                                    lrec(t, cx / scale, cy / scale, bw_px, bh_px, min(0.99, max(0.3, mxv)))
                        except Exception:
                            locked = False
                        if not locked:
                            nloss += 1; cx = _clampf(cx + vx, 0, SW); cy = _clampf(cy + vy, 0, SH); vx *= 0.7; vy *= 0.7
                            lrec(t, cx / scale, cy / scale, bw_px, bh_px, 0.22)
                        if nloss > 18: break
                        if total: job["progress"] = min(98, int(k / float(total) * 100))
                        if (k % 12) == 0: _time.sleep(0.001)
                        if (k % 25) == 0: _tlog("LIGHT frame k=%d t=%.2f pts=%d" % (k, t, len(lpts)))
                cap.release()
                # DIAGNOSTIC : si le traqueur est resté quasi IMMOBILE sur tout le segment (boîte "collée" à la
                # graine alors qu'il devrait suivre), on le note -> si ça se reproduit, on branchera un repli.
                if len(lpts) > 12:
                    _xs = [p["x"] for p in lpts]; _ys = [p["y"] for p in lpts]
                    if (max(_xs) - min(_xs) < 0.012) and (max(_ys) - min(_ys) < 0.012):
                        _tlog("LIGHT ATTENTION: suivi quasi immobile (dx=%.3f dy=%.3f, tracker=%s)" % (max(_xs)-min(_xs), max(_ys)-min(_ys), ("csrt" if use_csrt else "template")))
                lpts.sort(key=lambda p: p["t"])
                out = {"fps": fps, "width": W, "height": H, "tracks": [{"id": 0, "n": len(lpts), "color": "#00e08f", "points": lpts}]}
                (job["dir"] / "tracks.json").write_text(json.dumps(out), encoding="utf-8")
                job["progress"] = 100; job["state"] = "done"; job["msg"] = f"Joueur suivi ✅ ({len(lpts)} positions, rapide)"
                _tlog("LIGHT done k=%d pts=%d" % (k, len(lpts)))
                return
            except Exception as _le:
                job["state"] = "error"; job["msg"] = "Erreur suivi rapide : " + str(_le); job["trace"] = traceback.format_exc(); print(job["trace"]); _tlog("LIGHT EXCEPTION: " + str(_le)); return

        det_model = get_player_model()

        def detect_boxes(im, t, absfi=None):
            # seuil abaissé (min 0.18) : capte les joueurs peu visibles/partiellement cachés qui étaient
            # manqués. Les fausses détections éventuelles sont écartées par le portail + le ReID.
            # VITESSE MULTI-JOUEURS : la détection d'une image est IDENTIQUE pour tous les joueurs du même
            # clip -> on la calcule une seule fois et on la réutilise (cache par index d'image partagé).
            raw = None
            ckey = (src, int(absfi)) if absfi is not None else None
            if ckey is not None:
                raw = _DET_CACHE.get(ckey)
            if raw is None:
                _cf = min(float(conf), 0.18)
                _td0 = time.perf_counter()
                with _INFER_LOCK:
                    r = det_model.predict(im, conf=_cf, classes=getattr(det_model, "_pcls", [0]), verbose=False, **_pred_kw(det_model, imgsz, device))[0]; _gpu_sync()
                try:   # s73 : vitesse réelle du détecteur (diagnostic PC lent)
                    _dst = _DET_SPEED; _dst[0] += 1; _dst[1] += time.perf_counter() - _td0
                    if _dst[0] in (3, 40) or _dst[0] % 200 == 0:
                        _tlog("DETECT vitesse : %.0f ms/image (moyenne sur %d) — modèle %s @%s, appareil %s"
                              % (1000.0 * _dst[1] / _dst[0], _dst[0], ("OpenVINO" if getattr(det_model, "_ov", False) else ("CoreML" if getattr(det_model, "_coreml", False) else "PyTorch")),
                                 getattr(det_model, "_imgsz", imgsz), device))
                except Exception:
                    pass
                raw = r.boxes.xywh.cpu().tolist() if (r.boxes is not None) else []
                if ckey is not None:
                    if len(_DET_CACHE) > 8000:
                        _DET_CACHE.clear()
                    _DET_CACHE[ckey] = raw
            pg = (_poly_at(cals, t) if cals else poly)
            out = []
            for (cx, cy, w, h) in raw:
                fx, fy = cx, cy + h / 2.0
                if pg and not _in_poly(fx / W, fy / H, pg):
                    continue
                out.append((cx, cy, w, h, fx, fy))
            return out
        def nearest(boxes, px, py):
            best, bd = None, 1e18
            for bx in boxes:
                d = (bx[4] - px) ** 2 + (bx[5] - py) ** 2
                if d < bd: bd = d; best = bx
            return best, bd

        # ===== MOTEUR "VERROU IA" : détection 1280 + EMPREINTE PROFONDE (ReID) + couleur =====
        #   + COMPENSATION DU MOUVEMENT CAMÉRA (GMC, flux optique) + anti-occlusion.
        # À chaque image : YOLO détecte tous les joueurs ; on choisit celui dont l'empreinte
        # profonde + la couleur collent au joueur verrouillé ET dont la position colle à la
        # prédiction APRÈS avoir retiré le déplacement de la caméra. Si personne ne correspond
        # (occlusion), on n'attrape PAS un autre joueur : on avance en aveugle et on réacquiert
        # par l'apparence dès que possible.
        def torso_hist(im, cx, cy, w, h):
            x0 = int(max(0, cx - w * 0.30)); x1 = int(min(im.shape[1], cx + w * 0.30))
            y0 = int(max(0, cy - h * 0.45)); y1 = int(min(im.shape[0], cy - h * 0.05))
            if x1 - x0 < 3 or y1 - y0 < 3:
                return None
            hsv = cv2.cvtColor(im[y0:y1, x0:x1], cv2.COLOR_BGR2HSV)
            green = cv2.inRange(hsv, (35, 40, 40), (85, 255, 255))   # pelouse
            mask = cv2.bitwise_not(green)
            hist = cv2.calcHist([hsv], [0, 1], mask, [32, 32], [0, 180, 0, 256])
            if hist.sum() < 1:
                hist = cv2.calcHist([hsv], [0, 1], None, [32, 32], [0, 180, 0, 256])
            if hist.sum() < 1:
                return None
            cv2.normalize(hist, hist, 0, 1, cv2.NORM_MINMAX)
            return hist
        def hist_sim(a, b):
            if a is None or b is None:
                return 0.5
            v = cv2.compareHist(a, b, cv2.HISTCMP_CORREL)
            return max(0.0, min(1.0, (v + 1.0) / 2.0))
        def cos_sim(a, b):
            if a is None or b is None:
                return 0.5
            return max(0.0, min(1.0, float((a * b).sum())))
        def cam_shift(prev_gray, gray):
            """Transformation globale prev->courant (mouvement/zoom CAMÉRA) par flux optique.
            VITESSE : le flux optique tourne sur une image RÉDUITE (~960 px) au lieu de la pleine
            résolution (4K = ~16x plus de pixels) -> beaucoup plus rapide, précision identique (on
            remet la translation à l'échelle pleine résolution à la fin)."""
            try:
                W0 = gray.shape[1]
                sc = 960.0 / W0 if W0 > 960 else 1.0
                pg = cv2.resize(prev_gray, None, fx=sc, fy=sc) if sc != 1.0 else prev_gray
                cg = cv2.resize(gray, None, fx=sc, fy=sc) if sc != 1.0 else gray
                p0 = cv2.goodFeaturesToTrack(pg, 200, 0.01, 30)
                if p0 is None or len(p0) < 12:
                    return None
                p1, st, _ = cv2.calcOpticalFlowPyrLK(pg, cg, p0, None)
                if p1 is None:
                    return None
                st = st.ravel().astype(bool); a0 = p0[st]; a1 = p1[st]
                if len(a0) < 12:
                    return None
                M, _ = cv2.estimateAffinePartial2D(a0, a1, method=cv2.RANSAC)
                if M is not None and sc != 1.0:
                    M = M.copy(); M[0, 2] /= sc; M[1, 2] /= sc   # translation -> échelle pleine résolution
                return M
            except Exception:
                return None
        def apply_M(M, x, y):
            if M is None:
                return x, y
            return (M[0, 0] * x + M[0, 1] * y + M[0, 2], M[1, 0] * x + M[1, 1] * y + M[1, 2])

        cap = cv2.VideoCapture(src)
        # --- Positionnement au début du segment (méthode "LiveTag") ---
        # Sur les fichiers à fréquence VARIABLE (enregistrements d'écran, WebM), l'index d'image ne
        # correspond PAS au temps réel : frame_n / fps est faux. On se cale sur le vrai horodatage
        # (PTS) de chaque image lu en avançant -> aucune conversion nécessaire, calage exact.
        def _cap_pts():
            v = cap.get(cv2.CAP_PROP_POS_MSEC)
            return (v / 1000.0) if (v and v > 1e-6) else None
        USE_PTS = False
        seg_t0 = offset
        if start_fi > 0:
            cap.set(cv2.CAP_PROP_POS_FRAMES, start_fi)   # saut approximatif près du début du segment
        ret, frame = cap.read()
        if not ret:
            raise RuntimeError("vidéo illisible")
        _pts = _cap_pts()
        if _pts is not None:
            USE_PTS = True
            _fps_est = fps if fps else 25.0
            # a) on a DÉPASSÉ le début voulu (index trop grand sur VFR) -> on recule et on réessaie
            _tries = 0
            while _pts is not None and _pts > offset + 0.15 and start_fi > 0 and _tries < 6:
                start_fi = max(0, start_fi - (int((_pts - offset) * _fps_est) + 5))
                cap.set(cv2.CAP_PROP_POS_FRAMES, start_fi)
                ret, frame = cap.read()
                if not ret:
                    break
                _pts = _cap_pts(); _tries += 1
            # b) on est AVANT le début voulu -> on avance image par image jusqu'au bon temps réel
            _guard = 0
            while _pts is not None and _pts < offset - 0.05 and _guard < 200000:
                ret, frame = cap.read()
                if not ret:
                    break
                _n = _cap_pts()
                if _n is None:
                    break
                _pts = _n; _guard += 1
            if _pts is not None:
                seg_t0 = _pts
        prev_gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
        sx, sy = seedx * W, seedy * H
        _dets = detect_boxes(frame, offset, start_fi)
        seed_box = None
        # s57 — TA POSITION EST PRIORITAIRE. Le point reçu (sx, sy) = les PIEDS de ta boîte.
        # Avant : on départageait les détections par leur CENTRE (milieu du corps) comparé à tes PIEDS ->
        # un joueur placé un peu plus bas (devant) « gagnait » et le suivi partait sur ce voisin.
        def _footd(b): return (b[4] - sx) ** 2 + (b[5] - sy) ** 2
        _user_box = (seed_bw > 0 and seed_bh > 0)
        if _user_box:
            # 0) TA BOÎTE (taille connue) : on ne prend une détection QUE si elle recouvre nettement ta boîte
            #    (IoU >= 0.35) ; sinon on garde EXACTEMENT ta boîte comme graine (aucune aimantation).
            ux0 = sx - seed_bw * W / 2.0; ux1 = sx + seed_bw * W / 2.0; uy0 = sy - seed_bh * H; uy1 = sy
            _bi = 0.0
            for b in _dets:
                bx0 = b[0] - b[2] / 2.0; bx1 = b[0] + b[2] / 2.0; by0 = b[1] - b[3] / 2.0; by1 = b[1] + b[3] / 2.0
                iw = max(0.0, min(ux1, bx1) - max(ux0, bx0)); ih = max(0.0, min(uy1, by1) - max(uy0, by0))
                inter = iw * ih; uni = (ux1 - ux0) * (uy1 - uy0) + b[2] * b[3] - inter
                iou = inter / uni if uni > 0 else 0.0
                if iou > _bi: _bi = iou; seed_box = b if iou >= 0.35 else seed_box
        else:
            # 1) la détection dont la BOÎTE CONTIENT le point cliqué ; s'il y en a plusieurs, celle dont les
            #    PIEDS sont les plus proches de ton point (et non plus le centre du corps).
            for b in _dets:
                bx, by, bw2, bh2 = b[0], b[1], b[2], b[3]
                if abs(sx - bx) <= bw2 * 0.55 and (by - bh2 * 0.55) <= sy <= (by + bh2 * 0.60):
                    if seed_box is None or _footd(b) < _footd(seed_box):
                        seed_box = b
        # 2) sinon la plus proche (aux pieds), mais SEULEMENT si vraiment sous le clic (sinon gardien/arbitre
        #    non détecté : on ne saute pas sur un voisin, on garde la personne désignée).
        if seed_box is None and not _user_box:
            nb, _sd = nearest(_dets, sx, sy)
            _seed_r = max(W * 0.02, (seed_bw * W * 0.6) if seed_bw > 0 else (W * 0.035))
            if nb is not None and (_sd ** 0.5) <= _seed_r:
                seed_box = nb
        if seed_box is not None:
            cx, cy, w, h, _, _ = seed_box
        else:
            w = (seed_bw * W) if seed_bw > 0 else (W * 0.045)
            h = (seed_bh * H) if seed_bh > 0 else (H * 0.13)
            cx, cy = sx, sy - h / 2
        tgt_hist = torso_hist(frame, cx, cy, w, h)
        tgt_emb = reid_embed(frame, [(cx, cy, w, h)])[0]              # empreinte profonde de référence
        tw, th = w, h
        # ===== FILTRE DE KALMAN (vitesse constante) : état s=[x, y, vx, vy], covariance P =====
        # Prédit la position ET son incertitude -> gate adaptatif, trajectoire lissée, meilleur
        # re-verrouillage après occlusion. Combiné à l'apparence OSNet pour l'identité.
        import numpy as np
        s = np.array([cx, cy, 0.0, 0.0], dtype="float64")
        P = np.diag([25.0, 25.0, 400.0, 400.0]).astype("float64")
        Fm = np.array([[1, 0, 1, 0], [0, 1, 0, 1], [0, 0, 1, 0], [0, 0, 0, 1]], dtype="float64")
        Hm = np.array([[1, 0, 0, 0], [0, 1, 0, 0]], dtype="float64")
        Qm = np.diag([4.0, 4.0, 16.0, 16.0]).astype("float64")       # bruit de process
        Rm = np.diag([25.0, 25.0]).astype("float64")                 # bruit de mesure (px^2)
        I4 = np.eye(4)
        last_cx, last_cy = cx, cy
        diag = (W * W + H * H) ** 0.5
        pts = []
        def record(t, ccx, ccy, ww, hh, conf):
            fx = ccx / W; fy = min(1.0, (ccy + hh / 2) / H)
            pts.append({"t": round(t, 3), "x": round(fx, 4), "y": round(fy, 4),
                        "w": round(ww / W, 4), "h": round(hh / H, 4), "c": round(conf, 2)})
        record(seg_t0, cx, cy, w, h, 0.95)
        fi = 0; coast = 0; coast_idx = []
        STRIDE = max(1, int(round(fps / 10.0)))              # ~10 img/s analysées (le rendu interpole) -> plus rapide
        MAXCOAST = max(6, int(round(fps * 1.8 / STRIDE)))    # tolérance occlusion, en "pas" traités
        KEEPCOAST = max(2, int(round(fps * 0.6 / STRIDE)))   # s57 : pont gardé si le joueur n'est jamais retrouvé
        GATE_K = min(3.0, float(STRIDE))                     # le joueur bouge plus entre 2 images traitées
        # poids du coût : empreinte profonde (OSNet) TRÈS dominante maintenant qu'elle est fiable,
        # puis couleur, position, taille.
        W_EMB, W_COL, W_POS, W_SIZE = 2.2, 0.6, 1.0, 0.3
        # Traitement d'UNE image analysée — factorisé pour être rejoué en AVANT (départ->fin) ET en
        # ARRIÈRE (départ->début du clip), afin de calculer TOUJOURS le clip entier quel que soit
        # l'instant de départ choisi (précision identique à un suivi lancé depuis le début).
        def process(frame, t, absfi):
            nonlocal s, P, tw, th, tgt_hist, tgt_emb, last_cx, last_cy, coast, prev_gray, coast_idx
            gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
            M = cam_shift(prev_gray, gray); prev_gray = gray
            # 1) compensation caméra : on déplace l'état (position + vitesse) par le mouvement caméra
            if M is not None:
                A = M[:, :2]; tvec = M[:, 2]
                s[:2] = A.dot(s[:2]) + tvec
                s[2:] = A.dot(s[2:])
            # 2) prédiction Kalman (vitesse constante) : s = F·s ; P = F·P·Fᵀ + Q (l'incertitude grandit)
            s = Fm.dot(s)
            P = Fm.dot(P).dot(Fm.T) + Qm
            px, py = float(s[0]), float(s[1])
            boxes = detect_boxes(frame, t, absfi)
            # MODE RÉACQUISITION : si le joueur est perdu depuis longtemps (occlusion/sortie de cadre),
            # on ouvre la fenêtre à presque toute l'image et on se fie à l'APPARENCE pour le retrouver
            # sans sauter sur un autre joueur.
            LOST = coast > MAXCOAST
            if LOST:
                gate = diag * 0.85
            else:
                # gate ADAPTATIF (Kalman) : grandit avec l'incertitude de position -> large quand on vient
                # de perdre le joueur, serré quand on le suit bien. Anti-saut + meilleure réacquisition.
                sig = float(np.sqrt(max(1.0, P[0, 0] + P[1, 1])))
                gate = min(diag * 0.5, diag * 0.07 * GATE_K + 2.2 * sig)
            # VITESSE : le ReID (OSNet, coûteux) est calculé UNIQUEMENT sur les détections proches de la
            # prédiction (ou toutes si perdu). Les joueurs lointains ne sont pas candidats -> inutile.
            cand = [bi for bi, b in enumerate(boxes)
                    if LOST or ((b[0] - px) ** 2 + (b[1] - py) ** 2) ** 0.5 <= gate * 2.0]
            embs = {}
            if cand:
                ce = reid_embed(frame, [(boxes[bi][0], boxes[bi][1], boxes[bi][2], boxes[bi][3]) for bi in cand])
                for k, bi in enumerate(cand):
                    embs[bi] = ce[k]
            best = None; best_cost = 1e9; best_q = 0.0; best_bi = -1; best_semb = 0.0
            for bi in cand:
                bcx, bcy, bw, bh, _, _ = boxes[bi]
                dpos = ((bcx - px) ** 2 + (bcy - py) ** 2) ** 0.5
                semb = cos_sim(tgt_emb, embs.get(bi))
                scol = hist_sim(tgt_hist, torso_hist(frame, bcx, bcy, bw, bh))
                dsize = min(1.0, abs(bw - tw) / max(1.0, tw))
                if LOST:
                    cost = 1.4 * (1.0 - semb) + 0.6 * (1.0 - scol)   # apparence seule
                else:
                    cost = (W_EMB * (1.0 - semb) + W_COL * (1.0 - scol)
                            + W_POS * (dpos / max(1.0, gate)) + W_SIZE * dsize)
                q = 0.7 * semb + 0.3 * scol                          # qualité d'apparence [0..1]
                if cost < best_cost:
                    best_cost = cost; best = (bcx, bcy, bw, bh); best_q = q; best_bi = bi; best_semb = semb
            if LOST:                                                 # réacquisition : apparence TRÈS forte exigée
                accept = (best is not None) and (best_q > 0.62) and (best_semb > 0.60)
            else:
                # ANTI-TRANSFERT (renforcé) : on refuse une détection dont l'apparence (OSNet) n'est pas
                # NETTEMENT proche. Un joueur d'allure différente (autre maillot, gardien vs joueur de champ)
                # est refusé -> JAMAIS de saut d'identité. En cas de doute on préfère perdre (trou) que sauter.
                accept = (best is not None) and (best_cost < 1.4) and (best_semb > 0.45) and (best_q > 0.40 or coast == 0)
            if accept:
                bcx, bcy, bw, bh = best
                # s57 : le joueur est RETROUVÉ après une courte occlusion -> le pont de positions prédites est
                # recalé en douceur sur la vraie position (écart réparti linéairement) : aucun trou, aucun saut.
                if coast_idx and not LOST:
                    try:
                        _dx = (float(bcx) - px) / W; _dy = (float(bcy) - py) / H; _n = len(coast_idx)
                        for _j, _ix in enumerate(coast_idx):
                            _f = (_j + 1) / float(_n + 1)
                            pts[_ix]["x"] = round(min(1.0, max(0.0, pts[_ix]["x"] + _dx * _f)), 4)
                            pts[_ix]["y"] = round(min(1.0, max(0.0, pts[_ix]["y"] + _dy * _f)), 4)
                    except Exception:
                        pass
                coast_idx = []
                # MISE À JOUR KALMAN avec la détection mesurée -> corrige position + vitesse, réduit P.
                z = np.array([float(bcx), float(bcy)])
                if LOST:                                             # réacquisition : on repositionne franchement
                    s = np.array([float(bcx), float(bcy), 0.0, 0.0]); P = np.diag([25.0, 25.0, 400.0, 400.0]).astype("float64")
                else:
                    yk = z - Hm.dot(s); Sk = Hm.dot(P).dot(Hm.T) + Rm
                    Kk = P.dot(Hm.T).dot(np.linalg.inv(Sk))
                    s = s + Kk.dot(yk); P = (I4 - Kk.dot(Hm)).dot(P)
                last_cx, last_cy = float(s[0]), float(s[1])
                tw = 0.8 * tw + 0.2 * bw; th = 0.8 * th + 0.2 * bh
                if best_q > 0.6:                                      # MAJ lente des deux signatures
                    nh = torso_hist(frame, bcx, bcy, bw, bh)
                    if nh is not None and tgt_hist is not None:
                        tgt_hist = cv2.addWeighted(tgt_hist, 0.9, nh, 0.1, 0)
                    ne = embs.get(best_bi) if best_bi >= 0 else None
                    if ne is not None and tgt_emb is not None:
                        mix = 0.9 * tgt_emb + 0.1 * ne; n = float((mix * mix).sum()) ** 0.5
                        if n > 1e-6: tgt_emb = mix / n
                coast = 0
                record(t, last_cx, last_cy, tw, th, min(0.99, best_q))   # position LISSÉE par le Kalman
            else:                                                    # PERDU : on NE raccroche PAS un autre joueur
                coast += 1
                s[2:] *= 0.85                                         # amortit la vitesse (pas de dérive)
                last_cx = min(max(0.0, float(s[0])), W); last_cy = min(max(0.0, float(s[1])), H)
                # petit pont pour un trou de 1-2 images (anti-clignotement). AU-DELÀ : on n'enregistre plus
                # rien -> TROU dans la piste -> le rectangle DISPARAÎT (le joueur est absent, sorti du cadre).
                # On continue de prédire pour re-verrouiller le BON joueur s'il revient (apparence forte),
                # sinon la piste reste trouée. => jamais de transfert sur un autre joueur.
                # s57 : on enregistre la position PRÉDITE (Kalman + mouvement caméra compensé) pendant toute la
                # tolérance d'occlusion (~1,8 s) -> le dessin RESTE sur le joueur masqué. S'il est retrouvé, ce
                # pont est recalé (voir plus haut). S'il ne l'est pas (vraie sortie), on ne garde qu'un pont court.
                if coast <= MAXCOAST:
                    record(t, last_cx, last_cy, tw, th, 0.2); coast_idx.append(len(pts) - 1)
                elif coast_idx:
                    if len(coast_idx) > KEEPCOAST:
                        for _ix in sorted(coast_idx[KEEPCOAST:], reverse=True):
                            if 0 <= _ix < len(pts): pts.pop(_ix)
                    coast_idx = []

        # instantané de l'état APRÈS amorçage -> point de départ commun aux deux passes
        _seed_snap = dict(s=s.copy(), P=P.copy(), tw=tw, th=th,
                          hist=(None if tgt_hist is None else tgt_hist.copy()),
                          emb=(None if tgt_emb is None else tgt_emb.copy()),
                          gray=prev_gray.copy(), cx=last_cx, cy=last_cy)
        seed_fi = int(round(seg_t0 * fps)) if fps else start_fi
        # ===== PASSE AVANT : du point de départ jusqu'à la fin du segment =====
        while True:
            if JOBS.get(job_id, {}).get("cancel"): break
            for _ in range(STRIDE - 1):                   # saute (sans analyser) les images intermédiaires
                if not cap.grab(): break
                fi += 1
            ret, frame = cap.read()
            if not ret: break
            fi += 1
            if USE_PTS:
                _pm = cap.get(cv2.CAP_PROP_POS_MSEC)      # vrai horodatage de l'image (gère le VFR)
                t = (_pm / 1000.0) if (_pm and _pm > 1e-6) else (fi / fps + offset)
            else:
                t = fi / fps + offset
            if t1eff and t > t1eff + 1e-3: break          # fin du segment
            process(frame, t, start_fi + fi)
            if total: job["progress"] = min(98, int(fi / total * 100))
            job["msg"] = f"Suivi IA (ReID + caméra)… {job['progress']}%"
        # s57 : fin de passe pendant une occlusion jamais résolue -> on ne garde qu'un pont prédit COURT
        if coast_idx and len(coast_idx) > KEEPCOAST:
            for _ix in sorted(coast_idx[KEEPCOAST:], reverse=True):
                if 0 <= _ix < len(pts): pts.pop(_ix)
        coast_idx = []
        # ===== PASSE ARRIÈRE : du point de départ jusqu'au DÉBUT du clip (calcul complet) =====
        # -> le clip entier est calculé même si tu démarres à 5s : élargir la fenêtre d'affichage
        #    ensuite (p.ex. depuis 3s) ne relance AUCUN calcul, le suivi est déjà là et précis.
        floor_t = max(0.0, t0min) if t0min is not None else offset
        if fps and floor_t < seg_t0 - (float(STRIDE) / max(1.0, fps)) - 1e-3:
            s = _seed_snap['s'].copy(); P = _seed_snap['P'].copy()
            tw = _seed_snap['tw']; th = _seed_snap['th']
            tgt_hist = (None if _seed_snap['hist'] is None else _seed_snap['hist'].copy())
            tgt_emb = (None if _seed_snap['emb'] is None else _seed_snap['emb'].copy())
            prev_gray = _seed_snap['gray']; last_cx = _seed_snap['cx']; last_cy = _seed_snap['cy']; coast = 0; coast_idx = []
            fmin = int(round(floor_t * fps)); fib = seed_fi - STRIDE
            while fib >= fmin:
                if JOBS.get(job_id, {}).get("cancel"): break
                cap.set(cv2.CAP_PROP_POS_FRAMES, fib)
                ret, frame = cap.read()
                if not ret: break
                if USE_PTS:
                    _pm = cap.get(cv2.CAP_PROP_POS_MSEC)
                    tb = (_pm / 1000.0) if (_pm and _pm > 1e-6) else (fib / fps)
                else:
                    tb = fib / fps
                process(frame, tb, fib)
                fib -= STRIDE
            job["msg"] = "Suivi IA (début du clip)…"
            # s57 : fin de passe pendant une occlusion jamais résolue -> on ne garde qu'un pont prédit COURT
            if coast_idx and len(coast_idx) > KEEPCOAST:
                for _ix in sorted(coast_idx[KEEPCOAST:], reverse=True):
                    if 0 <= _ix < len(pts): pts.pop(_ix)
            coast_idx = []
        cap.release()
        pts.sort(key=lambda p: p["t"])   # avant + arrière fusionnés -> ordre chronologique
        out = {"fps": fps, "width": W, "height": H, "tracks": [{"id": 0, "n": len(pts), "color": "#00e08f", "points": pts}]}
        (job["dir"] / "tracks.json").write_text(json.dumps(out), encoding="utf-8")
        job["progress"] = 100; job["state"] = "done"; job["msg"] = f"Joueur suivi ✅ ({len(pts)} positions, verrou IA)"
    except Exception as e:
        job["state"] = "error"; job["msg"] = "Erreur : " + str(e); job["trace"] = traceback.format_exc(); print(job["trace"])

@app.post("/track1")
async def track1(vkey: str = Form(...), t0: float = Form(0.0), t1: float = Form(0.0),
                 x: float = Form(0.5), y: float = Form(0.5),
                 model: str = Form("yolo11s.pt"), imgsz: int = Form(640), conf: float = Form(0.25),
                 poly: str = Form(""), cals: str = Form(""), tracker: str = Form("csrt"),
                 bw: float = Form(0.0), bh: float = Form(0.0), t0min: float = Form(-1.0),
                 light: int = Form(0)):
    vp = VKEYS.get(vkey)
    if not vp or not os.path.exists(vp):
        return JSONResponse({"error": "video_absente", "need_file": True}, status_code=409)
    import asyncio as _aio
    vp = await _aio.to_thread(_ensure_seekable, vp); VKEYS[vkey] = vp   # direct WebM -> MP4 seekable (suivi image par image fiable)
    pg = _parse_poly(poly); cl = _parse_cals(cals)
    tk = "nano" if str(tracker).lower().startswith("nano") else "csrt"
    job_id = uuid.uuid4().hex[:10]; d = WORK / job_id; d.mkdir(parents=True, exist_ok=True)
    JOBS[job_id] = {"state": "queued", "progress": 0, "msg": "En file…", "dir": d, "video": vp,
                    "name": vkey, "fps": 0, "w": 0, "h": 0, "frames": 0, "dur": 0, "cancel": False,
                    "light": bool(int(light))}
    _t0min = None if (t0min is None or float(t0min) < 0) else float(t0min)
    def _run_track1_guarded(*_a):
        if not _suivi_enter(cancelled=lambda: JOBS.get(_a[0], {}).get("cancel")):   # s75 : annulé pendant l'attente
            try: JOBS[_a[0]].update(state="cancelled", msg="Arrêté.")
            except Exception: pass
            return
        try: run_track1(*_a)
        finally: _suivi_exit()
    threading.Thread(target=_run_track1_guarded, args=(job_id, vp, float(t0), float(t1), float(x), float(y),
                     model, int(imgsz), float(conf), pg, cl, tk, float(bw), float(bh), _t0min), daemon=True).start()
    return {"job": job_id}

@app.post("/detect")
@_ai_exclusive
def detect(vkey: str = Form(...), t: float = Form(0.0), model: str = Form("yolo11s.pt"),
           imgsz: int = Form(960), conf: float = Form(0.25), poly: str = Form(""), cals: str = Form("")):
    vp = VKEYS.get(vkey)
    if not vp or not os.path.exists(vp):
        return JSONResponse({"error": "video_absente", "need_file": True}, status_code=409)
    _tlog("DETECT start t=%.2f imgsz=%s" % (t, imgsz))
    try:
        import cv2
        cl = _parse_cals(cals)
        pg = _poly_at(cl, t) if cl else _parse_poly(poly)
        # LOW-MEM (anti-OOM) : on NE décode PAS la 4K dans OpenCV. On extrait une image réduite (<=720p, GPU)
        # et on détecte DESSUS. Les coordonnées renvoyées sont normalisées -> identiques à la pleine résolution.
        im = None; W = 0; H = 0
        try:
            _tmp = str(BASE / ("_detframe_%d.jpg" % (int(t * 1000) % 1000000)))
            if _extract_lowres_frame(vp, t, _tmp):
                im = cv2.imread(_tmp)
                try: os.remove(_tmp)
                except Exception: pass
                if im is not None: H, W = int(im.shape[0]), int(im.shape[1])
        except Exception:
            im = None
        if im is None:
            cap = cv2.VideoCapture(vp); fps = cap.get(cv2.CAP_PROP_FPS) or 25.0
            W = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH) or 0); H = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT) or 0)
            cap.set(cv2.CAP_PROP_POS_FRAMES, max(0, int(t * fps))); ret, im = cap.read(); cap.release()
            if not ret: return {"boxes": []}
        _tlog("DETECT frame ok W=%s H=%s -> chargement modèle…" % (W, H))
        with _INFER_LOCK:
            _pm = get_player_model()
            _tlog("DETECT modèle ok -> prédiction…")
            r = _pm.predict(im, conf=conf, classes=getattr(_pm, "_pcls", [0]), verbose=False, **_pred_kw(_pm, imgsz, pick_device()))[0]; _gpu_sync()
        _tlog("DETECT prédiction ok")
        rows = []
        if r.boxes is not None:
            xywh = r.boxes.xywh.cpu().tolist()
            cfs = r.boxes.conf.cpu().tolist() if r.boxes.conf is not None else [1.0] * len(xywh)
            for (cx, cy, w, h), c in zip(xywh, cfs):
                fx = cx / W; fy = min(1.0, (cy + h / 2) / H)
                if pg and not _in_poly(fx, fy, pg):
                    continue  # hors terrain → ignoré
                rows.append((c, {"x": round(fx, 4), "y": round(fy, 4),
                                 "w": round(w / W, 4), "h": round(h / H, 4)}))
        rows.sort(key=lambda r: -r[0])           # plus fiables d'abord
        boxes = [b for _, b in rows[:26]]        # plafond joueurs+arbitre
        return {"boxes": boxes, "w": W, "h": H}
    except Exception as e:
        return JSONResponse({"error": str(e)}, status_code=500)

@app.post("/shots")
def shots(vkey: str = Form(...), t0: float = Form(0.0), t1: float = Form(0.0)):
    """Détecte les changements de plan (coupures caméra) dans [t0,t1].
    Compare des images sous-échantillonnées ~4/s ; un pic de différence = nouvelle prise."""
    vp = VKEYS.get(vkey)
    if not vp or not os.path.exists(vp):
        return JSONResponse({"error": "video_absente", "need_file": True}, status_code=409)
    try:
        import cv2, numpy as np
        cap = cv2.VideoCapture(vp); fps = cap.get(cv2.CAP_PROP_FPS) or 25.0
        total = int(cap.get(cv2.CAP_PROP_FRAME_COUNT) or 0)
        dur = (total / fps) if fps else 0
        a = max(0.0, t0); b = t1 if (t1 and t1 > 0) else dur
        if b <= a: b = dur
        step = 0.25  # 4 images/s
        prev = None; cuts = []; tt = a
        while tt < b:
            cap.set(cv2.CAP_PROP_POS_MSEC, tt * 1000.0)
            ok, im = cap.read()
            if not ok: break
            g = cv2.cvtColor(cv2.resize(im, (64, 36)), cv2.COLOR_BGR2GRAY).astype("float32")
            if prev is not None:
                diff = float(np.mean(np.abs(g - prev))) / 255.0
                if diff > 0.18:  # seuil de coupure
                    cuts.append(round(tt, 2))
            prev = g; tt += step
        cap.release()
        # fusionne les pics trop proches (<0.6s)
        merged = []
        for c in cuts:
            if not merged or c - merged[-1] > 0.6:
                merged.append(c)
        return {"cuts": merged, "duration": round(dur, 2)}
    except Exception as e:
        return JSONResponse({"error": str(e)}, status_code=500)

def _mp4_ok(path):
    """True si le MP4 s'ouvre et se décode vraiment (rejette les fichiers .mp4 PARTIELS d'un
    encodage interrompu -> 'moov atom not found')."""
    try:
        if not (path and os.path.exists(path) and os.path.getsize(path) > 1024):
            return False
        try:
            import imageio_ffmpeg
            ff = imageio_ffmpeg.get_ffmpeg_exe()
        except Exception:
            ff = "ffmpeg"
        import subprocess
        r = subprocess.run([ff, "-v", "error", "-i", path, "-t", "0.1", "-f", "null", "-"],
                           capture_output=True, timeout=120)
        return r.returncode == 0
    except Exception:
        return False

def _src_dur(path):
    """Durée (s) d'un fichier vidéo, lue via ffmpeg (pour diagnostiquer un fichier optimisé trop court)."""
    try:
        try:
            import imageio_ffmpeg
            ff = imageio_ffmpeg.get_ffmpeg_exe()
        except Exception:
            ff = "ffmpeg"
        import subprocess, re as _re
        r = subprocess.run([ff, "-i", path], capture_output=True, timeout=60)
        s = (r.stderr or b"").decode("utf-8", "ignore")
        m = _re.search(r"Duration:\s*(\d+):(\d+):(\d+(?:\.\d+)?)", s)
        if m:
            return int(m.group(1)) * 3600 + int(m.group(2)) * 60 + float(m.group(3))
    except Exception:
        pass
    return 0.0

_SEEKC_LOCKS = {}
_SEEKC_LOCKS_G = threading.Lock()
def _ensure_seekable(vpath):
    """s74 : UNE SEULE conversion à la fois par vidéo. Avant, valider le calibrage lançait le recalage ET le
    calibrage en même temps : sur un enregistrement d'écran (fréquence variable) les deux ré-encodaient le
    MÊME fichier _seekc.mp4 en parallèle -> fichier cassé -> extrait vide -> « Failed to open video » et
    suivi des joueurs non calculé. Le 2e appel attend maintenant la fin du 1er et réutilise son fichier."""
    with _SEEKC_LOCKS_G:
        lk = _SEEKC_LOCKS.setdefault(os.path.abspath(str(vpath or "")), threading.Lock())
    with lk:
        return _ensure_seekable_unlocked(vpath)

def _ensure_seekable_unlocked(vpath):
    """Les enregistrements du DIRECT sont en WebM/VP9 (MediaRecorder) : le positionnement image par
    image (cap.set POS_MSEC) y est peu fiable (« Not all references are available ») -> le calibrage
    et le suivi extraient des images cassées. On ré-encode donc ces fichiers une fois en MP4 H.264
    avec des images-clés RÉGULIÈRES (seek fiable). Les MP4/MOV normaux sont laissés tels quels."""
    try:
        low = (vpath or "").lower()
        # WebM/MKV (direct) OU tout fichier à FRÉQUENCE VARIABLE (enregistrement d'écran .mov/.mp4) : on
        # normalise UNE fois en MP4 fréquence CONSTANTE (fichier ENTIER -> temps alignés avec la lecture).
        # Les MP4/MOV déjà à fréquence constante (match TV) sont laissés tels quels.
        if not (low.endswith(".webm") or low.endswith(".mkv") or _is_vfr(vpath)):
            return vpath
        out = os.path.splitext(vpath)[0] + "_seekc.mp4"
        if os.path.exists(out) and os.path.getsize(out) > 0:
            if _mp4_ok(out):
                return out
            try:
                os.remove(out)  # fichier partiel/corrompu -> on reconstruit
            except Exception:
                pass
        # -r 30 -vsync cfr : IMPOSE un framerate CONSTANT (WebM MediaRecorder = fps variable qu'OpenCV
        # lit mal). Encodeur : videotoolbox (Apple) puis repli libx264.
        part = out + ".part"
        print("Direct WebM -> ré-encodage MP4 seekable :", os.path.basename(vpath), flush=True)
        if _run_h264_seekable(["-y", "-fflags", "+genpts", "-i", vpath], part):
            try:
                os.replace(part, out)
            except Exception:
                pass
            if os.path.exists(out):
                print("  -> OK :", os.path.basename(out), flush=True)
                return out
        try:
            if os.path.exists(part):
                os.remove(part)
        except Exception:
            pass
        print("  -> échec ré-encodage (aucun encodeur H.264 dispo)", flush=True)
    except Exception as e:
        print("ensure_seekable err:", e, flush=True)
    return vpath

def _prepare_seekable_progress(vpath, pid=""):
    """Prépare UNE fois une copie MP4 propre et seekable du match (comme un fichier téléchargé),
    AVEC progression envoyée à l'app (%). Ré-encode via videotoolbox -> libx264 -> mpeg4, -f mp4
    imposé (sortie .part). Met en cache _seekc.mp4 : les fois suivantes = instantané."""
    low = (vpath or "").lower()
    if not (low.endswith(".webm") or low.endswith(".mkv")):
        return vpath                                  # déjà seekable (téléchargé) -> rien à faire
    out = os.path.splitext(vpath)[0] + "_seekc.mp4"
    if os.path.exists(out) and os.path.getsize(out) > 0 and _mp4_ok(out):
        return out
    import subprocess
    dur = _src_dur(vpath) or 0.0
    part = out + ".part"
    common = ["-pix_fmt", "yuv420p", "-r", "30", "-vsync", "cfr", "-an", "-movflags", "+faststart", "-f", "mp4"]
    variants = [
        ["-c:v", "h264_videotoolbox", "-b:v", "9M", "-g", "30"],
        ["-c:v", "libx264", "-preset", "veryfast", "-crf", "20", "-g", "30", "-keyint_min", "30", "-sc_threshold", "0"],
        ["-c:v", "mpeg4", "-q:v", "3", "-g", "30"],
    ]
    for ff in _ffmpeg_bins():
        for v in variants:
            try:
                if os.path.exists(part): os.remove(part)
            except Exception:
                pass
            cmd = [ff, "-y", "-fflags", "+genpts", "-i", vpath] + v + common + ["-progress", "pipe:1", "-nostats", part]
            try:
                p = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True)
            except Exception:
                continue
            try:
                for line in p.stdout:
                    if pid and dur > 0 and line.startswith("out_time_us="):
                        try:
                            us = int(line.strip().split("=")[1]); pct = min(0.99, us / 1e6 / dur)
                            _cp(pid, 1 + int(55 * pct), "préparation de la vidéo (1re fois)… %d%%" % int(pct * 100))
                        except Exception:
                            pass
                p.wait()
            except Exception:
                try: p.kill()
                except Exception: pass
            if os.path.exists(part) and os.path.getsize(part) > 0 and _mp4_ok(part):
                try: os.replace(part, out)
                except Exception: pass
                if os.path.exists(out):
                    print("  -> copie seekable prête :", os.path.basename(ff), v[1], flush=True)
                    return out
    return _ensure_seekable(vpath)

_VFR_CACHE = {}
def _is_vfr(path):
    """Détecte une vidéo à fréquence VARIABLE (enregistrements d'écran macOS, WebM…). On compare la
    fréquence moyenne et la fréquence de base : si elles diffèrent nettement -> VFR. Le calibrage doit
    alors travailler sur une copie à fréquence CONSTANTE, sinon le positionnement image par image (donc le
    suivi caméra du terrain) est imprécis. Mémorisé par fichier."""
    try:
        key = (path, int(os.path.getmtime(path)))
    except Exception:
        key = (path, 0)
    if key in _VFR_CACHE:
        return _VFR_CACHE[key]
    res = False
    import subprocess
    probes = []
    for ff in _ffmpeg_bins():
        if ff.endswith("ffmpeg"):
            probes.append(ff[:-6] + "ffprobe")
    probes.append(str(BASE / "miniforge" / "bin" / "ffprobe")); probes.append("ffprobe")
    def _f(s):
        try:
            s = s.strip()
            if "/" in s:
                n, d = s.split("/"); d = float(d); return (float(n) / d) if d else 0.0
            return float(s)
        except Exception:
            return 0.0
    for probe in probes:
        try:
            out = subprocess.run([probe, "-v", "error", "-select_streams", "v:0",
                                  "-show_entries", "stream=avg_frame_rate,r_frame_rate",
                                  "-of", "default=nw=1:nk=1", path],
                                 stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True, timeout=20).stdout.split()
            if len(out) >= 2:
                avg = _f(out[0]); r = _f(out[1])
                if avg > 0 and r > 0:
                    res = (abs(avg - r) / max(avg, r) > 0.05)
                    break
        except Exception:
            continue
    _VFR_CACHE[key] = res
    try:
        print("  _is_vfr(%s) = %s" % (os.path.basename(path), res), flush=True)
    except Exception:
        pass
    return res

def _seekable_for_window(vpath, a, b, margin=3.0):
    """Prépare une copie MP4 image-par-image UNIQUEMENT pour la FENÊTRE [a-margin, b+margin] du clip.
    Évite de ré-encoder un WebM de 47 min entier (plusieurs minutes) juste pour calibrer/recaler un
    clip de quelques secondes. Retourne (chemin, t_offset) : t_offset = début (s) de la fenêtre dans
    la vidéo d'origine (les temps LOCAUX du fichier = temps d'origine - t_offset)."""
    try:
        low = (vpath or "").lower()
        if not (low.endswith(".webm") or low.endswith(".mkv")):
            if _is_vfr(vpath):
                # VFR .mov/.mp4 (enregistrement d'écran) : copie CFR du FICHIER ENTIER (offset 0, temps
                # alignés avec la lecture) -> le calibrage ne décale plus. Pas de fenêtre -ss (qui décalait).
                return _ensure_seekable(vpath), 0.0
            return vpath, 0.0                       # MP4/MOV déjà à fréquence constante -> temps absolus
        seekc = os.path.splitext(vpath)[0] + "_seekc.mp4"
        if os.path.exists(seekc) and os.path.getsize(seekc) > 0 and _mp4_ok(seekc):
            return seekc, 0.0                       # version complète déjà prête -> temps absolus
        a0 = max(0.0, float(a) - margin)
        dur = ((float(b) - float(a)) if (b and b > a) else 60.0) + 2 * margin
        out = os.path.splitext(vpath)[0] + ("_win_%d_%d.mp4" % (int(round(a0)), int(round(dur))))
        if os.path.exists(out) and os.path.getsize(out) > 0 and _mp4_ok(out):
            return out, a0
        part = out + ".part"
        print("Calibrage : fenêtre seekable %.1f→%.1fs (au lieu de tout le match)…" % (a0, a0 + dur), flush=True)
        if _run_h264_seekable(["-y", "-ss", "%.3f" % a0, "-i", vpath, "-t", "%.3f" % dur], part):
            try: os.replace(part, out)
            except Exception: pass
            if os.path.exists(out):
                return out, a0
        try:
            if os.path.exists(part): os.remove(part)
        except Exception: pass
        print("  -> échec fenêtre, repli sur ré-encodage complet", flush=True)
    except Exception as e:
        print("seekable_window err:", e, flush=True)
    return _ensure_seekable(vpath), 0.0

def _calib_src(vpath, a, b, margin=3.0):
    """Source ALLÉGÉE pour le calibrage / suivi IA (logique LiveTag).

    Problème iPhone 4K HEVC : OpenCV décode le 4K HEVC sur le GPU (VideoToolbox) EN MÊME TEMPS
    que le modèle terrain tourne sur le GPU (Metal/MPS) -> deux clients Metal se télescopent ->
    « IOGPUMetalCommandBuffer setCurrentCommandEncoder » -> moteur tué (« connexion perdue »).
    La Véo (1080p H.264) est assez légère pour ne pas déclencher ce conflit.

    Correctif : pour une source LOURDE (HEVC/H265, 4K, ou HDR), on fabrique UNE SEULE FOIS un
    proxy 720p H.264 SDR de la FENÊTRE [a,b] (le build ffmpeg tourne seul, AVANT toute inférence,
    donc le décodage GPU est sans risque ici), et le calibrage lit ensuite ce proxy léger en CPU.
    Retourne (chemin, t_offset, heavy). Source LÉGÈRE -> comportement habituel, heavy=False."""
    try:
        info = _probe_vinfo(vpath)
    except Exception:
        info = {}
    codec = (info.get("codec_name") or "").lower()
    try:
        w = int(info.get("width") or 0); h = int(info.get("height") or 0)
    except Exception:
        w = h = 0
    trc = (info.get("color_transfer") or "").lower()
    heavy = (codec in ("hevc", "h265")) or (w >= 2560 or h >= 1600) or (trc in _HDR_TRC)
    if not heavy:
        _p, _off = _seekable_for_window(vpath, a, b, margin=margin)
        return _p, _off, False
    import subprocess
    a0 = max(0.0, float(a) - margin)
    dur = ((float(b) - float(a)) if (b and b > a) else 0.0)
    whole = (dur <= 0.0)
    if whole:
        out = os.path.splitext(vpath)[0] + "_calib720.mp4"; off = 0.0
    else:
        dur = dur + 2 * margin
        out = os.path.splitext(vpath)[0] + ("_calib720_%d_%d.mp4" % (int(round(a0)), int(round(dur))))
        off = a0
    try:
        if os.path.exists(out) and os.path.getsize(out) > 0 and _mp4_ok(out):
            return out, off, True
    except Exception:
        pass
    part = out + ".part"
    _hdr = trc in _HDR_TRC
    scale = "scale=-2:720"
    if _hdr:
        vf = (scale + ",zscale=t=linear:npl=100,format=gbrpf32le,zscale=p=bt709,"
              "tonemap=tonemap=hable:desat=0,zscale=t=bt709:m=bt709:r=tv,format=yuv420p")
    else:
        vf = scale + ",format=yuv420p"
    bt709 = ["-color_primaries", "bt709", "-color_trc", "bt709", "-colorspace", "bt709"]
    common = ["-an", "-vsync", "cfr", "-r", "30", "-movflags", "+faststart", "-f", "mp4"]
    VT   = ["-c:v", "h264_videotoolbox", "-b:v", "6M", "-g", "30", "-allow_sw", "1"]
    X264 = ["-c:v", "libx264", "-preset", "veryfast", "-crf", "22", "-g", "30", "-keyint_min", "30"]
    window = [] if whole else ["-ss", "%.3f" % a0, "-t", "%.3f" % dur]
    print("Calibrage : proxy 720p SDR (source lourde %s %dx%d) :" % (codec or "?", w, h),
          os.path.basename(vpath), flush=True)
    last = b""
    for ff in _ffmpeg_bins():
        # décodage GPU autorisé POUR LE BUILD (aucune inférence en cours) ; encodeur VT puis repli CPU.
        for (hw_dec, enc) in [(["-hwaccel", "videotoolbox"], VT), ([], VT), ([], X264)]:
            try:
                if os.path.exists(part): os.remove(part)
            except Exception:
                pass
            cmd = ([ff, "-y", "-fflags", "+genpts"] + hw_dec + window + ["-i", vpath, "-vf", vf]
                   + enc + ["-pix_fmt", "yuv420p"] + bt709 + common + [part])
            try:
                r = subprocess.run(cmd, capture_output=True, timeout=14400)
                last = r.stderr or b""
            except Exception as e:
                last = str(e).encode(); continue
            if os.path.exists(part) and os.path.getsize(part) > 0 and _mp4_ok(part):
                try: os.replace(part, out)
                except Exception: pass
                if os.path.exists(out):
                    print("  -> OK proxy calibrage 720p (%s) :" % enc[1], os.path.basename(out), flush=True)
                    return out, off, True
    try:
        if os.path.exists(part): os.remove(part)
    except Exception:
        pass
    print("  -> échec proxy 720p, repli source d'origine :", (last[-200:] if last else b""), flush=True)
    _p, _off = _seekable_for_window(vpath, a, b, margin=margin)
    return _p, _off, True

# ---- s95 : l'aperçu de montage ne doit jamais remplir le disque ----
_S95_MIN_FREE = 4 * 1024**3   # place toujours laissée libre (rendu final + système)
class _S95Full(Exception):
    pass

def _s95_free(path):
    try: return shutil.disk_usage(os.path.dirname(os.path.abspath(path))).free
    except Exception: return None

def _s95_room(vpath):
    free = _s95_free(vpath)
    if free is None: return True
    try: need = int(os.path.getsize(vpath) * 1.5)
    except Exception: need = 0
    return free >= need + _S95_MIN_FREE

def _s95_run(cmd, part, timeout):
    """Lance ffmpeg en surveillant le disque : arrêt et suppression du fichier partiel si la place manque."""
    import subprocess, tempfile, time as _t
    with tempfile.TemporaryFile() as err:
        pr = subprocess.Popen(cmd, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=err)
        t0 = _t.time(); full = False; late = False
        while pr.poll() is None:
            try: pr.wait(2)
            except subprocess.TimeoutExpired: pass
            if pr.poll() is not None: break
            free = _s95_free(part)
            full = free is not None and free < _S95_MIN_FREE
            late = _t.time() - t0 > timeout
            if full or late:
                pr.kill(); pr.wait(); break
        if full or late:
            try: os.remove(part)
            except Exception: pass
            if full: raise _S95Full()
            raise RuntimeError("délai dépassé")
        err.seek(0, 2); n = err.tell(); err.seek(max(0, n - 4000))
        return err.read()

def _ensure_intra(vpath):
    """Version TOUT-EN-IMAGES-CLÉS (all-intra, comme le Motion JPEG de LiveTag) : chaque image est
    autonome -> le positionnement image par image est QUASI INSTANTANÉ (aucune image à re-décoder
    depuis une image-clé lointaine). Utilisée UNIQUEMENT pour l'export rapide du montage."""
    try:
        low = (vpath or "").lower()
        # _seekI2 : nouvelle génération (sortie SDR/BT.709). On change le suffixe pour NE PAS réutiliser
        # d'anciens _seekI.mp4 encodés en HDR (qui s'affichaient noirs au montage).
        out = os.path.splitext(vpath)[0] + "_seekI3.mp4"
        if out.lower() == low:
            return vpath
        if os.path.exists(out) and os.path.getsize(out) > 0:
            if _mp4_ok(out):
                return out
            try:
                os.remove(out)  # partiel/corrompu -> reconstruction
            except Exception:
                pass
        # SUIVI IA EN COURS : on NE construit PAS ce proxy maintenant (il se fera plus tard, quand le GPU est
        # libre). Construire un proxy vidéo — même en CPU — pendant un suivi a provoqué des collisions Metal
        # sur Mac Apple. On rend la source telle quelle ; le montage reste utilisable, le proxy viendra après.
        if _gpu_busy():
            print("Export : proxy léger DIFFÉRÉ (suivi IA en cours) :", os.path.basename(vpath), flush=True)
            return vpath
        import subprocess
        # s95 : disque presque plein -> pas d'aperçu (il est facultatif, on lit la source).
        if not _s95_room(vpath):
            print("Export : aperçu léger IGNORÉ (disque presque plein) :", os.path.basename(vpath), flush=True)
            return vpath
        part = out + ".part"
        # DÉTECTION HDR : une source iPhone 4K HDR (HLG/HDR10) ré-encodée SANS retirer l'étiquette HDR
        # ressort NOIRE dans le navigateur (même cause qu'à l'import). On force donc une sortie SDR (BT.709),
        # avec conversion de couleurs (tonemap) si la source est HDR. Sinon l'image du montage est noire.
        try:
            _info = _probe_vinfo(vpath)
        except Exception:
            _info = {}
        _hdr = (_info.get("color_transfer") or "").lower() in _HDR_TRC
        common = ["-r", "30", "-vsync", "cfr", "-an", "-movflags", "+faststart", "-f", "mp4"]
        bt709 = ["-color_primaries", "bt709", "-color_trc", "bt709", "-colorspace", "bt709"]
        # LEVIER 2 — APERÇU DE RENDU LÉGER (ne convertit PAS la source, qui reste 4K et s'affiche en instantané
        # via /sdr). On fabrique juste un proxy accéléré GPU, PLAFONNÉ À 1080p : ~4x plus petit sur le disque,
        # bien plus rapide à construire ET à parcourir image par image -> génération du montage/clip rapide.
        # scale AVANT le tonemap = le tonemap travaille sur 1080p (beaucoup moins de calcul CPU).
        scale_pre = "scale=-2:'min(1080,ih)'"
        vf_tm = (scale_pre + ",zscale=t=linear:npl=100,format=gbrpf32le,zscale=p=bt709,"
                 "tonemap=tonemap=hable:desat=0,zscale=t=bt709:m=bt709:r=tv,format=yuv420p")
        vf_plain = scale_pre + ",format=yuv420p"
        # Encodeur matériel (GPU) EN PRIORITÉ = rapide. GOP court (g=12) au lieu de tout-image-clé 4K :
        # en 1080p le seek reste quasi instantané et le fichier est petit. libx264 = repli logiciel.
        VT   = ["-c:v", "h264_videotoolbox", "-b:v", "8M", "-g", "12", "-allow_sw", "1"]
        X264 = ["-c:v", "libx264", "-preset", "veryfast", "-crf", "20",
                "-g", "12", "-keyint_min", "12"]
        # ENCODAGE CPU UNIQUEMENT (libx264, jamais VideoToolbox) : ce proxy de montage pouvait démarrer en GPU
        # juste avant/pendant un suivi IA (course de threads impossible à fermer au timing) -> 2 clients Metal
        # simultanés -> « command encoder already encoding » -> moteur tué. En restant 100% CPU, le GPU est
        # TOUJOURS réservé au modèle IA : plus aucune collision possible, quel que soit l'ordre des tâches.
        # (Un peu plus lent à construire, en arrière-plan et une seule fois ; le confort de scrub est inchangé.)
        _ = VT  # (conservé pour mémoire ; non utilisé — encodage CPU imposé pour la stabilité GPU)
        attempts = [(vf_tm if _hdr else vf_plain, X264, False)]
        print("Export : création aperçu léger 1080p (CPU, stable)%s :" % (" [HDR->SDR]" if _hdr else ""),
              os.path.basename(vpath), flush=True)
        last = b""
        for ff in _ffmpeg_bins():
            for (vf, enc, hw) in attempts:
                try:
                    if os.path.exists(part): os.remove(part)
                except Exception:
                    pass
                pre = [ff, "-y", "-fflags", "+genpts"]
                if hw:
                    pre += ["-hwaccel", "videotoolbox"]
                cmd = (pre + ["-i", vpath, "-vf", vf]
                       + enc + ["-pix_fmt", "yuv420p"] + bt709 + common + [part])
                try:
                    last = _s95_run(cmd, part, 14400)
                except _S95Full:
                    print("Export : aperçu léger ARRÊTÉ (disque presque plein) :", os.path.basename(vpath), flush=True)
                    return vpath
                except Exception as e:
                    last = str(e).encode(); continue
                if os.path.exists(part) and os.path.getsize(part) > 0 and _mp4_ok(part):
                    try:
                        os.replace(part, out)
                    except Exception:
                        pass
                    if os.path.exists(out):
                        print("  -> OK aperçu léger (%s, %s, hw=%s) :" % (os.path.basename(ff), enc[1], hw), os.path.basename(out), flush=True)
                        return out
        try:
            if os.path.exists(part):
                os.remove(part)
        except Exception:
            pass
        print("  -> échec all-intra (on garde la source) :", (last[-300:] if last else b""), flush=True)
    except Exception as e:
        print("ensure_intra err:", e, flush=True)
    return vpath

import threading
FAST_INTRA = {}   # vkey -> chemin MP4 all-intra prêt, ou 'building' pendant l'encodage

def _is_real_video(c):
    """Vrai fichier vidéo utilisable — EXCLUT les temporaires/partiels (.part) et les fenêtres de
    calibrage (_win_*) qui, sinon, peuvent être choisis à la place du vrai match."""
    b = os.path.basename(c).lower()
    if b.endswith(".part") or "_win_" in b:
        return False
    return b.endswith((".webm", ".mkv", ".mp4", ".mov"))

def _resolve_vid(vkey):
    p = VKEYS.get(vkey)
    if p and os.path.exists(p) and _is_real_video(p):
        return p
    try:
        import glob
        safe = re.sub(r"[^a-zA-Z0-9_.-]", "_", vkey or "")
        if safe:
            cands = [c for c in glob.glob(os.path.join(str(VID), glob.escape(safe) + "*"))
                     if os.path.isfile(c) and _is_real_video(c)]
            seekc = [c for c in cands if c.endswith("_seekc.mp4") and _mp4_ok(c)]
            seek = [c for c in cands if c.endswith("_seek.mp4")]
            # "original" = ni _seekc, ni _seekI, ni _seek. (donc le WebM/MP4 source complet)
            orig = [c for c in cands if not any(s in os.path.basename(c) for s in ("_seekc", "_seekI", "_seek."))]
            pick = seekc or orig or seek or cands
            if pick:
                VKEYS[vkey] = pick[0]
                return pick[0]
    except Exception:
        pass
    return None

def _fast_source_for(p):
    """MP4 seekable DÉJÀ prêt (sans ré-encoder maintenant) pour la source p, sinon None."""
    low = (p or "").lower()
    if low.endswith(".mp4") or low.endswith(".mov"):
        return p
    if low.endswith(".webm") or low.endswith(".mkv"):
        seekc = os.path.splitext(p)[0] + "_seekc.mp4"
        if os.path.exists(seekc) and os.path.getsize(seekc) > 0 and _mp4_ok(seekc):
            return seekc
    return None

def _intra_existing(p):
    base = os.path.splitext(p or "")[0]
    for cand in (base + "_seekI3.mp4", base + "_seekc_seekI3.mp4"):
        if os.path.exists(cand) and os.path.getsize(cand) > 0:
            if _mp4_ok(cand):
                return cand
            try:
                os.remove(cand)  # fichier optimisé corrompu -> on l'écarte (sera reconstruit)
            except Exception:
                pass
    return None

def _build_intra_bg(vkey, p):
    """Construit (en arrière-plan) le MP4 all-intra rapide : d'abord _seekc.mp4 si WebM, puis all-intra."""
    try:
        s = p
        low = (p or "").lower()
        if low.endswith(".webm") or low.endswith(".mkv"):
            m = _ensure_seekable(s)
            if m and os.path.exists(m):
                s = m
        out = _ensure_intra(s)
        FAST_INTRA[vkey] = out if (out and os.path.exists(out) and out.lower().endswith(".mp4")) else None
    except Exception:
        FAST_INTRA[vkey] = None

@app.post("/put")
async def put(file: UploadFile = File(...), vkey: str = Form(...)):
    """Dépose la vidéo côté serveur SANS lancer d'analyse (pour /shots, /autocal)."""
    ext = os.path.splitext(file.filename or "video.mp4")[1] or ".mp4"
    safe = re.sub(r"[^a-zA-Z0-9_.-]", "_", vkey or uuid.uuid4().hex)
    vp = VID / (safe + ext)
    os.makedirs(VID, exist_ok=True)   # recrée le cache vidéo si absent (ex. après un nettoyage disque)
    with open(vp, "wb") as f:
        while True:
            chunk = await file.read(1 << 20)
            if not chunk:
                break
            f.write(chunk)
    import asyncio as _aio
    VKEYS[vkey] = await _aio.to_thread(_ensure_seekable, str(vp))
    return {"ok": True}

# ===== ENREGISTREMENT DIRECT : remux -> vidéo lisible/seekable pour le montage =====
REC = WORK / "_rec"; REC.mkdir(exist_ok=True)

def _ffexe():
    try:
        import imageio_ffmpeg
        return imageio_ffmpeg.get_ffmpeg_exe()
    except Exception:
        return "ffmpeg"

def _ffmpeg_bins():
    """Liste des ffmpeg à essayer, du plus COMPLET au moins complet : Homebrew (build complet avec
    libx264 + décodeur VP9), puis PATH, puis celui embarqué par imageio (souvent SANS libx264)."""
    bins = []
    try:
        import shutil
        for p in ("/opt/homebrew/bin/ffmpeg", "/usr/local/bin/ffmpeg"):
            if os.path.exists(p) and p not in bins:
                bins.append(p)
        w = shutil.which("ffmpeg")
        if w and w not in bins:
            bins.append(w)
    except Exception:
        pass
    try:
        import imageio_ffmpeg
        ie = imageio_ffmpeg.get_ffmpeg_exe()
        if ie and ie not in bins:
            bins.append(ie)
    except Exception:
        pass
    return bins or ["ffmpeg"]

def _run_h264_seekable(in_args, part):
    """Encode une copie H.264 SEEKABLE (fps constant 30). Essaie plusieurs ffmpeg (Homebrew complet
    -> embarqué) x plusieurs encodeurs (videotoolbox Apple -> libx264). Beaucoup de builds ffmpeg
    (dont imageio) n'ont PAS libx264 et/ou pas de décodeur VP9 -> on cherche une combinaison qui marche."""
    import subprocess
    # -f mp4 : IMPÉRATIF — le fichier de sortie finit par ".part", ffmpeg ne sait pas deviner le
    # format depuis cette extension ("Unable to find output format… Invalid argument"). On l'impose.
    common = ["-pix_fmt", "yuv420p", "-r", "30", "-vsync", "cfr", "-an", "-movflags", "+faststart", "-f", "mp4"]
    variants = [
        ["-c:v", "h264_videotoolbox", "-b:v", "9M", "-g", "30"],
        ["-c:v", "libx264", "-preset", "veryfast", "-crf", "20", "-g", "30", "-keyint_min", "30", "-sc_threshold", "0"],
        ["-c:v", "mpeg4", "-q:v", "3", "-g", "30"],   # dernier repli (toujours présent)
    ]
    last = b""
    for ff in _ffmpeg_bins():
        for v in variants:
            try:
                if os.path.exists(part): os.remove(part)
            except Exception:
                pass
            try:
                r = subprocess.run([ff] + in_args + v + common + [part], capture_output=True, timeout=14400)
                last = r.stderr or b""
            except Exception as e:
                last = str(e).encode(); continue
            if os.path.exists(part) and os.path.getsize(part) > 0 and _mp4_ok(part):
                print("  -> encodage OK : %s %s" % (os.path.basename(ff), v[1]), flush=True)
                return True
    try:
        print("  -> encodage IMPOSSIBLE. Dernière erreur ffmpeg :", (last[-400:] if last else b""), flush=True)
    except Exception:
        pass
    return False

def _remux_copy(src, out):
    """Ré-encapsule sans ré-encoder (rapide, sans perte) -> ajoute durée + index (cues)."""
    ff = _ffexe()
    cmd = [ff, "-y", "-fflags", "+genpts", "-i", str(src), "-c", "copy", str(out)]
    try:
        subprocess.run(cmd, capture_output=True, timeout=3600)
    except Exception:
        pass
    return os.path.exists(out) and os.path.getsize(out) > 0

def _copy_to_mp4(src, out):
    """FINALISATION QUASI INSTANTANÉE : remise en conteneur MP4 SANS ré-encodage (quelques secondes) quand
    le direct est déjà en H.264/AAC (nouveau moteur WebCodecs). Échoue proprement (retourne False) si la
    source n'est pas copiable telle quelle en MP4 (ex. VP8/WebM) -> on retombe alors sur le ré-encodage complet."""
    ff = _ffexe()
    cmd = [ff, "-y", "-fflags", "+genpts", "-i", str(src),
           "-c", "copy", "-movflags", "+faststart", "-f", "mp4", str(out)]
    try:
        subprocess.run(cmd, capture_output=True, timeout=1200)
    except Exception:
        pass
    return os.path.exists(out) and os.path.getsize(out) > 0 and _mp4_ok(out)

def _frame_luma(path, t):
    """Luminosité moyenne (0-255) d'une image à l'instant t (vignette 64x36 en gris). -1 si illisible."""
    try:
        r = subprocess.run([_ffexe(), "-v", "error", "-ss", "%.2f" % max(0.0, t), "-i", str(path), "-frames:v", "1",
                            "-vf", "scale=64:36,format=gray", "-f", "rawvideo", "-"], capture_output=True, timeout=60)
        b = r.stdout or b""
        return (sum(b) / float(len(b))) if b else -1.0
    except Exception:
        return -1.0

def _copy_valid(src, out, sd=None):
    """s61b : une « remise en conteneur » n'est acceptée que si elle est VRAIMENT complète : lisible, même durée,
    taille comparable à l'original (sinon la vidéo a été perdue -> écran noir, vu le 14/11 : 38 Mo -> 1 Mo),
    et des images décodables au début, au milieu et à la fin, non noires là où l'original ne l'est pas."""
    try:
        if sd is None:
            sd = _src_dur(str(src))
        si = os.path.getsize(str(src)); so = os.path.getsize(str(out)) if os.path.exists(str(out)) else 0
        if so < 0.6 * si:
            print("contrôle copie : taille %.1f Mo pour %.1f Mo d'origine -> REFUSÉE" % (so / 1048576.0, si / 1048576.0), flush=True)
            return False
        if not (_mp4_ok(str(out)) and _out_ok(out, sd)):
            print("contrôle copie : illisible ou durée incomplète -> REFUSÉE", flush=True)
            return False
        if sd and sd > 2:
            for frac in (0.1, 0.5, 0.9):
                b = _frame_luma(out, sd * frac)
                if b < 0:
                    print("contrôle copie : aucune image lisible à %d%% -> REFUSÉE" % int(frac * 100), flush=True)
                    return False
                if b < 6 and _frame_luma(src, sd * frac) > 20:
                    print("contrôle copie : image NOIRE à %d%% -> REFUSÉE" % int(frac * 100), flush=True)
                    return False
        return True
    except Exception as e:
        print("contrôle copie : erreur %s -> REFUSÉE" % e, flush=True)
        return False

def _dbg_keep_raw(src):
    """s61b (diagnostic) : garde une copie du direct BRUT quand la remise en conteneur échoue, pour comprendre
    pourquoi (uniquement les petits fichiers de test, < 400 Mo)."""
    try:
        if os.path.getsize(str(src)) < 400 * 1048576:
            dst = os.path.join(os.path.expanduser("~"), "Downloads", "_DEBUG-DIRECT-BRUT" + (os.path.splitext(str(src))[1] or ".mp4"))
            shutil.copyfile(str(src), str(dst))
            print("diagnostic : direct brut conservé -> %s" % dst, flush=True)
    except Exception:
        pass

def _audio_codec(path):
    try:
        for ff in _ffmpeg_bins() + [_ffexe()]:
            pr = (ff[:-6] + "ffprobe") if ff.endswith("ffmpeg") else None
            if not pr or not os.path.exists(pr):
                continue
            o = subprocess.run([pr, "-v", "error", "-select_streams", "a:0", "-show_entries", "stream=codec_name",
                                "-of", "default=nw=1:nk=1", str(path)], capture_output=True, text=True, timeout=60).stdout.strip()
            return o.lower()
        o = subprocess.run([_ffexe(), "-hide_banner", "-i", str(path)], capture_output=True, text=True, timeout=60).stderr
        m = re.search(r"Audio: (\w+)", o or "")
        return (m.group(1).lower() if m else "")
    except Exception:
        return ""

def _ts_remux(ff, src, out, timeout=7200, stall=120):
    """s61b — REMISE EN CONTENEUR VIA MPEG-TS (comme le .mts de LiveTag), SANS ré-encoder l'image.
    Pourquoi : le MP4 écrit par l'enregistreur de Chrome ne marque pas ses images clés ; une copie MP4->MP4
    jette alors TOUTE la vidéo (test du 14/11 : 38 Mo -> 1 Mo, écran noir). En passant par un flux TS,
    ffmpeg ré-analyse le H.264 et retrouve les images clés -> MP4 complet, seekable, horodatage intact.
    Le son AAC est copié tel quel (le ré-encoder coûtait ~2 min sur un match de 2 h)."""
    import tempfile, time as _tm
    ac = _audio_codec(src)
    ca = ["-c:a", "copy"] if ac == "aac" else ["-c:a", "aac", "-b:a", "160k"]
    c1 = [ff, "-v", "error", "-y", "-fflags", "+genpts", "-i", str(src), "-map", "0:v:0", "-map", "0:a:0?",
          "-c", "copy", "-copyinkf", "-f", "mpegts", "pipe:1"]
    c2 = [ff, "-v", "error", "-y", "-f", "mpegts", "-i", "pipe:0", "-map", "0:v:0", "-map", "0:a:0?",
          "-c:v", "copy"] + ca + ["-movflags", "+faststart", "-f", "mp4", str(out)]
    e1 = tempfile.TemporaryFile(); e2 = tempfile.TemporaryFile()
    p1 = subprocess.Popen(c1, stdout=subprocess.PIPE, stderr=e1)
    p2 = subprocess.Popen(c2, stdin=p1.stdout, stderr=e2)
    try: p1.stdout.close()
    except Exception: pass
    t0 = _tm.time(); last = None; chg = t0; why = ""
    while p2.poll() is None:
        _tm.sleep(1)
        try:
            st = os.stat(str(out)); cur = (st.st_size, st.st_mtime)
        except Exception:
            cur = None
        if cur != last:
            last = cur; chg = _tm.time()
        if _tm.time() - t0 > timeout or _tm.time() - chg > stall:
            why = "BLOQUÉ" if _tm.time() - chg > stall else "trop long"
            for p in (p1, p2):
                try: p.kill()
                except Exception: pass
            break
    try: p1.wait(timeout=30)
    except Exception:
        try: p1.kill()
        except Exception: pass
    try: p2.wait(timeout=30)
    except Exception: pass
    err = b""
    for e in (e1, e2):
        try: e.seek(0); err += e.read()[-3000:]
        except Exception: pass
    print("remux TS : audio=%s -> %s, %.1f s%s" % (ac or "?", "copie" if ac == "aac" else "AAC", _tm.time() - t0,
          (" (" + why + ")") if why else ""), flush=True)
    return (p2.returncode == 0 and not why), err

def _fast_mp4(src, out):
    """s61 — FINALISATION INSTANTANÉE DU DIRECT (principe LiveTag) : si la vidéo est DÉJÀ en H.264 (enregistrée
    par l'encodeur matériel), on la remet seulement en conteneur MP4 propre (index + faststart) SANS ré-encoder
    l'image : quelques secondes au lieu de plusieurs minutes. Le son est simplement converti en AAC (léger).
    Garde-fous (l'ancienne « copie » avait donné une vidéo noire sur certains fichiers) : la sortie doit se lire,
    avoir la MÊME durée que la source, et ne pas être noire là où la source ne l'est pas. Sinon -> False
    (on retombe sur le ré-encodage complet, comme avant)."""
    try:
        info = _probe_vinfo(str(src)) or {}
        vc = (info.get("codec_name") or "").lower()
        if vc not in ("h264", "avc1"):
            print("finalisation rapide : codec %s -> ré-encodage nécessaire" % (vc or "?"), flush=True)
            return False
        sd = _src_dur(str(src))
        try:
            if os.path.exists(out): os.remove(out)
        except Exception:
            pass
        import time as _tm
        t0 = _tm.time()
        _ok, _err = False, b""
        for ff in (_ffmpeg_bins() or [_ffexe()])[:2]:
            try:
                if os.path.exists(out): os.remove(out)
            except Exception: pass
            _rc, _err = _ts_remux(ff, src, out)
            if _copy_valid(src, out, sd):
                _ok = True; break
        if not _ok:
            try: print("finalisation rapide : ffmpeg -> " + (_err or b"").decode("utf-8", "ignore")[-700:].replace("\n", " | "), flush=True)
            except Exception: pass
            _dbg_keep_raw(src)
            print("finalisation rapide : sortie invalide -> ré-encodage", flush=True)
            return False
        print("finalisation rapide : ✅ OK en %.1f s (sans ré-encodage)" % (_tm.time() - t0), flush=True)
        return True
    except Exception as e:
        print("finalisation rapide : erreur %s -> ré-encodage" % e, flush=True)
        return False

_LOC_SKIP = {"Library", "node_modules", ".git", ".Trash", "System", "Applications", "private", "jobs", "_render",
             "miniforge", "dist", "__pycache__"}

def _locate_file(name, size, max_depth=6, budget=25.0):
    """s61 : retrouve le fichier d'un direct par son NOM + sa TAILLE exacte (Bureau, Téléchargements, Vidéos,
    Documents, dossier perso, disques externes). Sert quand l'app n'a pas pu lire le chemin du fichier choisi
    -> on peut alors le finaliser SUR PLACE en quelques secondes au lieu de tout recopier + ré-encoder."""
    import time as _tm
    home = os.path.expanduser("~")
    roots = []
    try:   # s61b : le dossier du DERNIER direct retrouvé d'abord (instantané les fois suivantes)
        _ld = (BASE / "jobs" / "_last_live_dir.txt").read_text(encoding="utf-8").strip()
        if _ld and os.path.isfile(os.path.join(_ld, name)) and (int(size) <= 0 or os.path.getsize(os.path.join(_ld, name)) == int(size)):
            return os.path.join(_ld, name)
    except Exception:
        pass
    try:
        roots += [os.path.join("/Volumes", v) for v in sorted(os.listdir("/Volumes"))]
    except Exception:
        pass
    roots += [os.path.join(home, d) for d in ("Desktop", "Movies", "Documents", "Downloads")]
    roots.append(home)
    t0 = _tm.time(); seen = set()
    for root in roots:
        if not os.path.isdir(root):
            continue
        base_depth = root.rstrip("/").count("/")
        for dp, dns, fns in os.walk(root):
            if _tm.time() - t0 > budget:
                return None
            if dp in seen:
                dns[:] = []; continue
            seen.add(dp)
            if dp.count("/") - base_depth >= max_depth:
                dns[:] = []
            dns[:] = [d for d in dns if not d.startswith(".") and d not in _LOC_SKIP]
            if name in fns:
                fp = os.path.join(dp, name)
                try:
                    if int(size) <= 0 or os.path.getsize(fp) == int(size):
                        return fp
                except Exception:
                    pass
    return None

@app.post("/locate_file")
def locate_file(name: str = Form(...), size: int = Form(0), mime: str = Form("")):
    import time as _tm
    t0 = _tm.time()
    p = _locate_file(os.path.basename(name or ""), size)
    if p:
        try: (BASE / "jobs" / "_last_live_dir.txt").write_text(os.path.dirname(p), encoding="utf-8")
        except Exception: pass
    print("locate_file : %s (%.0f Mo, enregistré en %s) -> %s en %.1f s" % (name, (size or 0) / 1048576.0, mime or "?",
          p or "INTROUVABLE", _tm.time() - t0), flush=True)
    return {"ok": bool(p), "path": p or ""}

def _reencode_mp4(src, out):
    """Ré-encode le direct en MP4 H.264 SEEKABLE (durée + index + faststart), framerate CONSTANT 30.
    1) accélération matérielle Apple (videotoolbox) = rapide ; 2) repli logiciel libx264."""
    ff = _ffexe()
    base = [ff, "-y", "-fflags", "+genpts", "-i", str(src)]
    tail = ["-pix_fmt", "yuv420p", "-r", "30", "-vsync", "cfr",
            "-movflags", "+faststart", "-c:a", "aac", "-b:a", "128k", str(out)]
    # 1) matériel (Mac Apple Silicon / Intel) — très rapide
    hw = base + ["-c:v", "h264_videotoolbox", "-b:v", "22M", "-maxrate", "26M", "-bufsize", "44M"] + tail
    try:
        subprocess.run(hw, capture_output=True, timeout=14400)
        if os.path.exists(out) and os.path.getsize(out) > 0:
            return True
    except Exception:
        pass
    # 2) logiciel (repli)
    try:
        if os.path.exists(out):
            os.remove(out)
    except Exception:
        pass
    sw = base + ["-c:v", "libx264", "-preset", "veryfast", "-crf", "17"] + tail
    try:
        subprocess.run(sw, capture_output=True, timeout=14400)
    except Exception:
        pass
    return os.path.exists(out) and os.path.getsize(out) > 0

@app.post("/rec_remux")
async def rec_remux(file: UploadFile = File(...), rid: str = Form(...)):
    """Reçoit la vidéo d'un direct et la prépare (seekable) pour le montage."""
    safe = re.sub(r"[^a-zA-Z0-9_.-]", "_", rid or uuid.uuid4().hex)
    os.makedirs(REC, exist_ok=True)
    src = REC / (safe + ".src.webm"); outw = REC / (safe + ".webm"); outm = REC / (safe + ".mp4")
    try:
        with open(src, "wb") as f:
            while True:
                chunk = await file.read(1 << 20)
                if not chunk:
                    break
                f.write(chunk)
    except Exception as e:
        return JSONResponse({"ok": False, "error": "upload: " + str(e)}, status_code=500)
    url = None
    try:
        print("rec_remux : DÉBUT (%.0f Mo reçus)" % (os.path.getsize(src) / 1048576.0), flush=True)
    except Exception:
        pass
    # s61 : d'abord la finalisation INSTANTANÉE si le direct est déjà en H.264 (contrôlée : durée + pas d'image
    # noire) ; sinon ré-encodage complet (matériel videotoolbox) -> vidéo toujours lisible.
    if await asyncio.to_thread(_fast_mp4, src, outm):
        url = "/rec/" + safe + ".mp4"
    elif await asyncio.to_thread(_reencode_mp4, src, outm):
        url = "/rec/" + safe + ".mp4"
    elif await asyncio.to_thread(_remux_copy, src, outw):
        url = "/rec/" + safe + ".webm"
    try:
        os.remove(src)
    except Exception:
        pass
    if not url:
        return JSONResponse({"ok": False, "error": "remux echoue (ffmpeg indisponible ?)"}, status_code=500)
    return {"ok": True, "url": url}

@app.post("/rec_remux_path")
def rec_remux_path(path: str = Form(...)):
    """PHASE C (modèle LiveTag, zéro copie) : finalise le direct SUR PLACE, à partir de son CHEMIN.

    Au lieu d'envoyer tout le fichier au moteur (copie complète dans jobs/_rec), on rend lisible/seekable
    le fichier que l'app a écrit en flux pendant l'enregistrement, LÀ où il est (Bureau, disque externe…),
    sans aucune 2e copie : remux rapide (sans ré-encodage) en MP4 faststart, repli ré-encodage si besoin,
    puis remplacement atomique. Le montage lira ensuite ce fichier directement par son chemin (register_local).
    """
    import subprocess
    try:
        if not path or not os.path.exists(path):
            print("rec_remux_path : FICHIER INTROUVABLE ->", path, flush=True)
            return JSONResponse({"ok": False, "error": "fichier introuvable"}, status_code=404)
        d = os.path.dirname(os.path.abspath(path))
        base = os.path.basename(path)
        try: _insz = os.path.getsize(path)
        except Exception: _insz = 0
        try:
            _info = _probe_vinfo(path); _vc = (_info.get("codec_name") or "?")
        except Exception:
            _vc = "?"
        print("rec_remux_path : DÉBUT  path=%s  (%.0f Mo, codec=%s)" % (path, _insz/1048576.0, _vc), flush=True)
        # Écriture du temporaire À CÔTÉ du fichier si possible ; si le dossier n'est pas accessible en
        # écriture au moteur (ex. TCC macOS), on bascule le temporaire dans le cache moteur (toujours
        # inscriptible) puis on remplace l'original — l'important est de ne PAS garder 2 fichiers.
        _wrok = os.access(d, os.W_OK)
        tmp = os.path.join(d if _wrok else str(REC), "." + re.sub(r"[^a-zA-Z0-9_.-]","_",base) + ".mlzfin.mp4")
        print("rec_remux_path : dossier inscriptible=%s  tmp=%s" % (_wrok, tmp), flush=True)
        try:
            if os.path.exists(tmp): os.remove(tmp)
        except Exception:
            pass
        bins = _ffmpeg_bins()
        # 1) remux rapide SANS ré-encodage (copie des flux) : marche si déjà H.264/AAC (MP4 fragmenté).
        _sd0 = _src_dur(path)
        # 2) ré-encodage propre (VP8/VP9/WebM, ou flux non copiables) : H.264 + AAC, faststart.
        enc_variants = [
            ["-c:v", "h264_videotoolbox", "-b:v", "12M", "-pix_fmt", "yuv420p"],
            ["-c:v", "libx264", "-preset", "veryfast", "-crf", "20", "-pix_fmt", "yuv420p"],
            ["-c:v", "mpeg4", "-q:v", "3"],
        ]
        ok = False; last = b""
        import time as _tm
        _t0 = _tm.time()
        if str(_vc).lower() in ("h264", "avc1"):
            for ff in bins[:2]:
                try:
                    if os.path.exists(tmp): os.remove(tmp)
                except Exception: pass
                try:
                    _rc, last = _ts_remux(ff, path, tmp)
                except Exception as e:
                    last = str(e).encode(); continue
                if os.path.exists(tmp) and os.path.getsize(tmp) > 0 and _copy_valid(path, tmp, _sd0):
                    ok = True
                    print("rec_remux_path : remux COPIE OK (%s, via TS) en %.1f s" % (os.path.basename(ff), _tm.time() - _t0), flush=True)
                    break
                try: print("rec_remux_path : copie refusée, ffmpeg -> " + (last or b"").decode("utf-8", "ignore")[-700:].replace("\n", " | "), flush=True)
                except Exception: pass
            if not ok:
                _dbg_keep_raw(path)
        if not ok:
            print("rec_remux_path : copie impossible -> ré-encodage… (dernier msg: %s)" % (last[-200:] if last else b""), flush=True)
            for ff in bins:
                for v in enc_variants:
                    try:
                        if os.path.exists(tmp): os.remove(tmp)
                    except Exception: pass
                    cmd = [ff, "-y", "-fflags", "+genpts", "-i", path, "-vf", "format=yuv420p"] + v + \
                          ["-r", "30", "-vsync", "cfr", "-movflags", "+faststart", "-c:a", "aac", "-b:a", "128k", "-f", "mp4", tmp]
                    # format=yuv420p peut gêner certains encodeurs -> on retire -vf si l'encodeur gère déjà pix_fmt
                    if "-pix_fmt" in v:
                        cmd = [ff, "-y", "-fflags", "+genpts", "-i", path] + v + \
                              ["-r", "30", "-vsync", "cfr", "-movflags", "+faststart", "-c:a", "aac", "-b:a", "128k", "-f", "mp4", tmp]
                    try:
                        r = subprocess.run(cmd, capture_output=True, timeout=14400); last = r.stderr or b""
                    except Exception as e:
                        last = str(e).encode(); continue
                    if os.path.exists(tmp) and os.path.getsize(tmp) > 0 and _mp4_ok(tmp):
                        ok = True; print("rec_remux_path : ré-encodage OK (%s, %s)" % (os.path.basename(ff), v[1]), flush=True); break
                if ok: break
        if not ok or not os.path.exists(tmp) or os.path.getsize(tmp) <= 0:
            try:
                if os.path.exists(tmp): os.remove(tmp)
            except Exception: pass
            print("rec_remux_path : ÉCHEC remux. Dernière erreur ffmpeg :", (last[-400:] if last else b""), flush=True)
            return JSONResponse({"ok": False, "error": "remux echoue"}, status_code=500)
        try:
            os.replace(tmp, path)   # même dossier -> atomique ; sinon copie puis suppression du tmp
        except Exception:
            try:
                import shutil; shutil.copyfile(tmp, path); os.remove(tmp)
            except Exception as e2:
                try:
                    if os.path.exists(tmp): os.remove(tmp)
                except Exception: pass
                print("rec_remux_path : ÉCHEC remplacement :", str(e2), flush=True)
                return JSONResponse({"ok": False, "error": "remplacement: " + str(e2)}, status_code=500)
        try: sz = os.path.getsize(path)
        except Exception: sz = 0
        print("rec_remux_path : ✅ FINALISÉ SUR PLACE (zéro copie) : %s  (%.0f Mo)" % (base, sz/1048576.0), flush=True)
        return {"ok": True, "size": sz, "path": path}
    except Exception as e:
        print("rec_remux_path : EXCEPTION :", str(e), flush=True)
        return JSONResponse({"ok": False, "error": str(e)}, status_code=500)

@app.post("/rec_drop")
def rec_drop(name: str = Form(...)):
    """Supprime un fichier intermédiaire de _rec (ex. la version propre renvoyée à l'app après réécriture
    du fichier choisi) -> on ne garde JAMAIS de 2e copie dans le cache moteur (objectif Phase C)."""
    try:
        safe = re.sub(r"[^a-zA-Z0-9_.-]", "_", name or "")
        if not safe:
            return {"ok": False}
        p = REC / safe
        if p.exists():
            try: os.remove(p)
            except Exception: pass
        return {"ok": True}
    except Exception as e:
        return JSONResponse({"ok": False, "error": str(e)}, status_code=500)

@app.get("/rec/{name}")
def rec_get(name: str):
    """Sert la vidéo préparée (FileResponse gère le Range -> seek fluide)."""
    safe = re.sub(r"[^a-zA-Z0-9_.-]", "_", name or "")
    p = REC / safe
    if not p.exists() or not safe:
        return JSONResponse({"error": "introuvable"}, status_code=404)
    mt = "video/mp4" if safe.endswith(".mp4") else ("video/quicktime" if safe.endswith(".mov") else "video/webm")
    return FileResponse(str(p), media_type=mt)

# s81 : enregistrement des rendus SANS passer par la mémoire de la page (gros montages de téléphone).
def _s81_safe(name):
    return re.sub(r"[^a-zA-Z0-9_.-]", "_", name or "")

def _s81_downloads():
    d = Path.home() / "Downloads"
    try: d.mkdir(exist_ok=True)
    except Exception: pass
    return d if d.is_dir() else Path.home()

@app.get("/rec_info")
def rec_info(name: str = ""):
    safe = _s81_safe(name); p = REC / safe
    if not safe or not p.is_file():
        return {"ok": False, "missing": True}
    return {"ok": True, "size": p.stat().st_size}

@app.post("/rec_save")
def rec_save(name: str = Form(...), fname: str = Form("")):
    """Copie le rendu terminé dans Téléchargements (lien dur si même disque, sinon copie) -> aucun transfert réseau."""
    try:
        safe = _s81_safe(name); src = REC / safe
        if not safe or not src.is_file():
            return JSONResponse({"ok": False, "error": "introuvable"}, status_code=404)
        ext = src.suffix or ".mp4"
        base = re.sub(r'[\\/:*?"<>|\x00-\x1f]', "_", (fname or "").strip()).strip(" .") or src.stem
        if base.lower().endswith(ext.lower()): base = base[:-len(ext)]
        dd = _s81_downloads(); dest = dd / (base + ext); k = 2
        while dest.exists():
            dest = dd / ("%s (%d)%s" % (base, k, ext)); k += 1
        want = src.stat().st_size
        try:
            os.link(str(src), str(dest))
        except Exception:
            tmp = dd / (".%s.mlzpart" % dest.name)
            shutil.copyfile(str(src), str(tmp)); os.replace(str(tmp), str(dest))
        got = dest.stat().st_size
        if got != want:
            try: os.remove(str(dest))
            except Exception: pass
            return JSONResponse({"ok": False, "error": "copie incomplète (%d/%d)" % (got, want)}, status_code=500)
        print("rec_save : ✅ %s -> %s (%.0f Mo)" % (safe, dest, got / 1048576.0), flush=True)
        return {"ok": True, "path": str(dest), "size": got}
    except Exception as e:
        print("rec_save : EXCEPTION :", str(e), flush=True)
        return JSONResponse({"ok": False, "error": str(e)}, status_code=500)

@app.post("/rec_reveal")
def rec_reveal(path: str = Form(...)):
    """Montre le fichier enregistré dans le Finder / l'Explorateur (seulement dans Téléchargements)."""
    try:
        p = Path(path).resolve(); dd = _s81_downloads().resolve()
        if dd not in p.parents or not p.exists():
            return {"ok": False}
        if _sys0.platform == "darwin": subprocess.Popen(["open", "-R", str(p)])
        elif os.name == "nt": subprocess.Popen(["explorer", "/select,", str(p)])
        else: subprocess.Popen(["xdg-open", str(p.parent)])
        return {"ok": True}
    except Exception as e:
        return {"ok": False, "error": str(e)}

# ============ CONVERSION AUTO À L'IMPORT (iPhone HEVC/HDR 10 bits -> H.264 1080p SDR) ============
# Le lecteur du navigateur (Chromium) n'affiche PAS le HEVC 10 bits HDR (vidéos iPhone 4K) : on a le
# son mais l'image reste noire. On transcode UNE fois en H.264 8 bits SDR (lisible partout), on met en
# cache (réutilisé à la réouverture) et on lit directement le fichier par son chemin (aucun envoi réseau).
CONV = WORK / "_convert"
try: CONV.mkdir(exist_ok=True)
except Exception: pass
_HDR_TRC = {"smpte2084", "arib-std-b67"}   # HDR10 (PQ) et HLG
_CONV_PROC = {}     # pid -> process ffmpeg en cours (pour pouvoir l'arrêter)
_CONV_CANCEL = set()  # pids demandés à l'arrêt
_LAST_CONV_ERR = ""   # dernière erreur de conversion (consultable via /conv_lasterr)

def _probe_vinfo(path):
    """Métadonnées de la 1re piste vidéo : codec, pix_fmt, transfert couleur, dimensions.
    1) ffprobe si dispo ; 2) REPLI « ffmpeg -i » (présent partout, même quand ffprobe manque
    dans le build embarqué -> sinon le codec restait vide et on ratait la conversion iPhone)."""
    import subprocess, re as _re
    probes = []
    for ff in _ffmpeg_bins():
        if ff.endswith("ffmpeg"): probes.append(ff[:-6] + "ffprobe")
    probes.append(str(BASE / "miniforge" / "bin" / "ffprobe")); probes.append("ffprobe")
    for probe in probes:
        try:
            out = subprocess.run([probe, "-v", "error", "-select_streams", "v:0",
                                  "-show_entries", "stream=codec_name,pix_fmt,color_transfer,width,height,r_frame_rate,avg_frame_rate",
                                  "-of", "default=noprint_wrappers=1", path],
                                 stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True, timeout=60).stdout
            d = {}
            for line in out.splitlines():
                if "=" in line:
                    k, v = line.split("=", 1); d[k.strip()] = v.strip()
            if d.get("codec_name"):
                return d
        except Exception:
            continue
    # REPLI : parse la sortie de « ffmpeg -i » (stderr). Exemple d'une vidéo iPhone HDR :
    #   Stream #0:0 ... Video: hevc (Main 10) ... yuv420p10le(tv, bt2020nc/bt2020/arib-std-b67), 3840x2160 ...
    for ff in _ffmpeg_bins():
        try:
            res = subprocess.run([ff, "-hide_banner", "-i", path], capture_output=True, text=True, timeout=90).stderr
        except Exception:
            continue
        m = _re.search(r"Stream #\d+:\d+.*?:\s*Video:\s*([A-Za-z0-9_]+)", res)
        if not m:
            continue
        line = res[m.start():m.start() + 400].split("\n")[0]
        d = {"codec_name": m.group(1).lower()}
        mp = _re.search(r"\b(yuv[0-9a-z]+|gbr[0-9a-z]+|nv[0-9a-z]+|p01[02][0-9a-z]*)\b", line)
        if mp: d["pix_fmt"] = mp.group(1)
        if "arib-std-b67" in line: d["color_transfer"] = "arib-std-b67"
        elif "smpte2084" in line:  d["color_transfer"] = "smpte2084"
        md = _re.search(r"\b(\d{2,5})x(\d{2,5})\b", line)
        if md: d["width"] = md.group(1); d["height"] = md.group(2)
        if d.get("codec_name"):
            return d
    return {}

def _vinfo_needs_h264(info):
    """True s'il faut transcoder : tout sauf du H.264 8 bits SDR (déjà lisible partout)."""
    if not info:
        return False   # illisible -> on ne touche à rien (flux normal)
    codec = (info.get("codec_name") or "").lower()
    pix   = (info.get("pix_fmt") or "").lower()
    trc   = (info.get("color_transfer") or "").lower()
    hdr   = trc in _HDR_TRC
    # H.264/VP8/VP9/AV1 en SDR : lisibles nativement partout -> rien à faire.
    # HEVC : Chromium le DÉCODE mais l'affiche souvent NOIR dans la page (bug d'overlay matériel), même en
    # SDR. Il faut donc TOUJOURS le prendre en charge (HDR -> /sdr instantané ; SDR -> proxy H.264). Sinon un
    # HEVC SDR (ex. vidéo de formation, GoPro…) reste noir alors que le son marche.
    if codec in ("hevc", "h265"):
        return True
    playable = codec in ("h264", "vp8", "vp9", "av1")
    if playable and not hdr:
        return False
    return True

def _conv_out_for(path, tag=""):
    import hashlib
    try:
        st = os.stat(path); key = "%s|%d|%d" % (os.path.abspath(path), st.st_size, int(st.st_mtime))
    except Exception:
        key = os.path.abspath(path or "")
    h = hashlib.sha1(key.encode("utf-8", "ignore")).hexdigest()[:16]
    return CONV / (h + (tag or "") + ".mp4")

def _convert_to_h264(vpath, pid="", target_h=1080, force_h264=False):
    """Transcode vpath -> H.264 8 bits SDR (<=1080p), tonemap HDR->SDR si besoin, progression -> _cp(pid).
    Essaie videotoolbox (GPU Apple) puis libx264 ; tonemap zscale puis repli simple. Cache réutilisé.
    s66 : force_h264=True -> VRAI proxy H.264 (on saute le remux HEVC, qui garde le HEVC et peut rester
    noir dans l'app) ; fichier de cache distinct (suffixe _h264) pour ne pas réutiliser un remux HEVC."""
    out = _conv_out_for(vpath, "_h264" if force_h264 else "")
    if out.exists() and out.stat().st_size > 0 and _mp4_ok(str(out)):
        _cp(pid, 100, "déjà converti"); return str(out)
    info = _probe_vinfo(vpath)
    codec = (info.get("codec_name") or "").lower()
    hdr = (info.get("color_transfer") or "").lower() in _HDR_TRC
    dur = _src_dur(vpath) or 0.0
    part = str(out) + ".part"
    import subprocess
    _cp(pid, 1, "préparation…")
    # ===== CAS RAPIDE (iPhone HEVC/HDR) : on RETIRE juste l'étiquette HDR, SANS ré-encoder =====
    # L'app décode le HEVC (8 et 10 bits) ; c'est uniquement le tag HDR qui la fait planter en noir.
    # On recopie le flux (quasi instantané) en réécrivant les métadonnées couleur en BT.709 (SDR).
    if codec in ("hevc", "h265") and not force_h264:
        # On retire les données Dolby Vision (NAL 62/63) PUIS on réécrit l'étiquette couleur en BT.709 (SDR).
        # Sans ré-encodage -> rapide. Si un essai échoue, on log l'erreur ffmpeg dans le Terminal.
        bsf_chain = ("filter_units=remove_types=62|63,"
                     "hevc_metadata=colour_primaries=1:transfer_characteristics=1:matrix_coefficients=1")
        for ff in _ffmpeg_bins():
            for bsf in (bsf_chain, "hevc_metadata=colour_primaries=1:transfer_characteristics=1:matrix_coefficients=1"):
                try:
                    if os.path.exists(part): os.remove(part)
                except Exception: pass
                errlog = str(out) + ".err.txt"
                # Conteneur .mov (QuickTime) : il ACCEPTE le flux métadonnées iPhone (mebx) que le MP4 refuse.
                # On garde tous les flux (image + son), on réécrit juste l'étiquette couleur en SDR. Sans ré-encodage.
                cmd = [ff, "-y", "-i", vpath, "-map", "0", "-c", "copy",
                       "-tag:v", "hvc1", "-bsf:v", bsf,
                       "-movflags", "+faststart", "-progress", "pipe:1", "-nostats", "-f", "mov", part]
                print("MLZ_REMUX_CMD >>>", " ".join(cmd), flush=True)   # DIAG : commande réellement exécutée
                try:
                    _ef = open(errlog, "w")
                    p = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=_ef, text=True)
                except Exception:
                    continue
                if pid: _CONV_PROC[pid] = p
                try:
                    for line in p.stdout:
                        if pid and pid in _CONV_CANCEL:
                            try: p.kill()
                            except Exception: pass
                            break
                        if pid and dur > 0 and line.startswith("out_time_us="):
                            try:
                                us = int(line.strip().split("=")[1]); pc = min(99, int(100 * (us / 1e6) / dur))
                                _cp(pid, pc, "préparation de la vidéo… %d%%" % pc)
                            except Exception: pass
                    p.wait()
                except Exception:
                    try: p.kill()
                    except Exception: pass
                finally:
                    try: _ef.close()
                    except Exception: pass
                    if pid: _CONV_PROC.pop(pid, None)
                if pid and pid in _CONV_CANCEL:
                    try:
                        if os.path.exists(part): os.remove(part)
                    except Exception: pass
                    _CONV_CANCEL.discard(pid); _cp(pid, 100, "conversion arrêtée"); return ""
                if os.path.exists(part) and os.path.getsize(part) > 0 and _mp4_ok(part):
                    try: os.replace(part, out)
                    except Exception: pass
                    if out.exists():
                        print("  -> HDR retiré par remux (sans ré-encodage, HEVC conservé) :", os.path.basename(ff), flush=True)
                        _cp(pid, 100, "prête")
                        try: os.remove(errlog)
                        except Exception: pass
                        try: _prune_video_cache()
                        except Exception: pass
                        return str(out)
                try:
                    with open(errlog) as _f: _tail = _f.read()[-600:]
                    print("  [remux HEVC ÉCHEC] (%s)\n%s" % (os.path.basename(ff), _tail), flush=True)
                except Exception: pass
    scale = "scale=-2:'min(%d,ih)'" % int(target_h)   # s66 : jamais d'agrandissement (720p reste 720p)
    vf_tonemap = (scale + ",zscale=t=linear:npl=100,format=gbrpf32le,zscale=p=bt709,"
                  "tonemap=tonemap=hable:desat=0,zscale=t=bt709:m=bt709:r=tv,format=yuv420p")
    vf_simple  = scale + ",format=yuv420p"
    bt709 = ["-color_primaries", "bt709", "-color_trc", "bt709", "-colorspace", "bt709"]
    tail  = ["-c:a", "aac", "-b:a", "160k", "-movflags", "+faststart", "-progress", "pipe:1", "-nostats", "-f", "mp4"]
    VT    = ["-c:v", "h264_videotoolbox", "-b:v", "8M"]
    X264  = ["-c:v", "libx264", "-preset", "ultrafast", "-crf", "23"]
    # Essais du PLUS RAPIDE au plus lent. Décoder du 4K HEVC en logiciel est TRÈS lent -> on privilégie
    # l'accélération matérielle Apple (VideoToolbox) pour DÉCODER (-hwaccel) ET ENCODER (h264_videotoolbox).
    # Chaque essai : (args_hwaccel, filtre vidéo, encodeur, forcer_tags_SDR_BT709).
    attempts = [
        (["-hwaccel", "videotoolbox"], vf_simple, VT, True),   # le plus rapide (couleurs un poil plates si HDR)
        ([],                           vf_simple, VT, True),
    ]
    if hdr:   # couleurs HDR->SDR propres (zscale) : plus joli mais plus lent
        attempts += [(["-hwaccel", "videotoolbox"], vf_tonemap, VT, False),
                     ([],                           vf_tonemap, VT, False)]
    attempts += [(["-hwaccel", "videotoolbox"], vf_simple, X264, True),   # repli logiciel (lent)
                 ([],                           vf_simple, X264, True)]
    for ff in _ffmpeg_bins():
        for (hw, vf, enc, fsdr) in attempts:
            fs = bt709 if fsdr else []
            try:
                if os.path.exists(part): os.remove(part)
            except Exception: pass
            cmd = [ff, "-y"] + hw + ["-i", vpath, "-vf", vf] + enc + fs + tail + [part]
            if pid and pid in _CONV_CANCEL:   # arrêt demandé avant même de lancer l'essai suivant
                break
            try:
                p = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True)
            except Exception:
                continue
            if pid: _CONV_PROC[pid] = p
            try:
                for line in p.stdout:
                    if pid and pid in _CONV_CANCEL:
                        try: p.kill()
                        except Exception: pass
                        break
                    if pid and dur > 0 and line.startswith("out_time_us="):
                        try:
                            us = int(line.strip().split("=")[1]); pct = min(99, int(100 * (us / 1e6) / dur))
                            _cp(pid, pct, "conversion de la vidéo… %d%%" % pct)
                        except Exception: pass
                p.wait()
            except Exception:
                try: p.kill()
                except Exception: pass
            finally:
                if pid: _CONV_PROC.pop(pid, None)
            if pid and pid in _CONV_CANCEL:   # annulé -> on nettoie et on sort proprement
                try:
                    if os.path.exists(part): os.remove(part)
                except Exception: pass
                _CONV_CANCEL.discard(pid); _cp(pid, 100, "conversion arrêtée")
                return ""
            if os.path.exists(part) and os.path.getsize(part) > 0 and _mp4_ok(part):
                try: os.replace(part, out)
                except Exception: pass
                if out.exists():
                    print("  -> conversion H.264 prête :", os.path.basename(ff), enc[1], ("hwaccel" if hw else "sw-decode"), flush=True)
                    _cp(pid, 100, "conversion terminée")
                    try: _prune_video_cache()
                    except Exception: pass
                    return str(out)
    try:
        if os.path.exists(part): os.remove(part)
    except Exception: pass
    if pid and pid in _CONV_CANCEL:
        _CONV_CANCEL.discard(pid); _cp(pid, 100, "conversion arrêtée"); return ""
    _cp(pid, 100, "conversion impossible")
    return ""

# ============ CONVERSION INSTANTANÉE HDR->SDR (patch moov, 0 recopie — vitesse LiveTag) ============
# Idée clé : une vidéo iPhone 4K HDR n'affiche rien dans Chromium À CAUSE de l'étiquette HDR, pas du HEVC
# lui-même (le 10 bits SDR s'affiche bien). Or cette étiquette tient dans ~20 octets du 'moov' (quelques Ko
# en fin de fichier), PAS dans les 14 Go d'image. On ne recopie donc RIEN : le moteur sert le fichier
# d'origine tel quel en HTTP, en SUPERPOSANT à la volée ces quelques octets réécrits en BT.709 (SDR).
# -> instantané quel que soit le poids, aucun fichier dupliqué, l'original n'est jamais modifié.
_SDR_MAP = {}   # token -> {"src","size","mtime","patches":[(offset,bytes)...]}

def _sdr_token_for(path):
    import hashlib
    try:
        st = os.stat(path); key = "%s|%d|%d" % (os.path.abspath(path), st.st_size, int(st.st_mtime))
    except Exception:
        key = os.path.abspath(path or "")
    return hashlib.sha1(key.encode("utf-8", "ignore")).hexdigest()[:16]

def _sdr_unescape(b):
    out = bytearray(); z = 0; i = 0
    while i < len(b):
        if z >= 2 and b[i] == 3 and i + 1 < len(b) and b[i + 1] <= 3:
            z = 0; i += 1; continue
        out.append(b[i]); z = z + 1 if b[i] == 0 else 0; i += 1
    return bytes(out)

def _sdr_escape(b):
    out = bytearray(); z = 0
    for x in b:
        if z >= 2 and x <= 3:
            out.append(3); z = 0
        out.append(x); z = z + 1 if x == 0 else 0
    return bytes(out)

class _SdrBR:
    __slots__ = ("b", "p")
    def __init__(s, b): s.b = b; s.p = 0
    def u(s, n):
        v = 0
        for _ in range(n):
            v = (v << 1) | ((s.b[s.p >> 3] >> (7 - (s.p & 7))) & 1); s.p += 1
        return v
    def ue(s):
        z = 0
        while s.u(1) == 0: z += 1
        return (1 << z) - 1 + (s.u(z) if z else 0)

def _sdr_find_color_bit(rbsp):
    """Renvoie la position (en bits) de colour_primaries dans le RBSP du SPS HEVC, ou None."""
    try:
        r = _SdrBR(rbsp)
        r.u(4); maxsub = r.u(3); r.u(1)
        def ptl(maxsub):
            r.u(2); r.u(1); r.u(5)
            for _ in range(32): r.u(1)
            for _ in range(4): r.u(1)
            r.u(43); r.u(1); r.u(8)
            spf = []; slf = []
            for i in range(maxsub): spf.append(r.u(1)); slf.append(r.u(1))
            if maxsub > 0:
                for i in range(maxsub, 8): r.u(2)
            for i in range(maxsub):
                if spf[i]:
                    r.u(2); r.u(1); r.u(5)
                    for _ in range(32): r.u(1)
                    for _ in range(4): r.u(1)
                    r.u(43); r.u(1)
                if slf[i]: r.u(8)
        ptl(maxsub)
        r.ue(); cf = r.ue()
        if cf == 3: r.u(1)
        r.ue(); r.ue()
        if r.u(1):
            r.ue(); r.ue(); r.ue(); r.ue()
        r.ue(); r.ue(); r.ue()
        sub = r.u(1)
        for i in range(0 if sub else maxsub, maxsub + 1): r.ue(); r.ue(); r.ue()
        r.ue(); r.ue(); r.ue(); r.ue(); r.ue(); r.ue()
        if r.u(1):
            if r.u(1): return None   # scaling_list présent -> on s'abstient (repli remux)
        r.u(1); r.u(1)
        if r.u(1): r.u(4); r.u(4); r.ue(); r.ue(); r.u(1)
        num = r.ue(); sets = []
        for idx in range(num):
            inter = r.u(1) if idx != 0 else 0
            if inter:
                r.u(1); r.ue()
                prev = sets[idx - 1] if idx - 1 < len(sets) else 0
                for j in range(prev + 1):
                    if not r.u(1): r.u(1)
                sets.append(prev)
            else:
                neg = r.ue(); pos = r.ue()
                for _ in range(neg): r.ue(); r.u(1)
                for _ in range(pos): r.ue(); r.u(1)
                sets.append(neg + pos)
        if r.u(1): return None   # long_term_ref présent -> on s'abstient
        r.u(1); r.u(1)
        if not r.u(1): return None   # pas de VUI
        if r.u(1):
            idc = r.u(8)
            if idc == 255: r.u(16); r.u(16)
        if r.u(1): r.u(1)
        if r.u(1):
            r.u(3); r.u(1)
            if r.u(1):
                return r.p
        return None
    except Exception:
        return None

def _sdr_read_moov(path):
    """Lit UNIQUEMENT la box 'moov' (quelques Ko) sans charger les Go d'image. Renvoie (moov_abs, moov_bytes, filesize)."""
    import struct
    fs = os.path.getsize(path)
    with open(path, "rb") as f:
        i = 0
        while i + 8 <= fs:
            f.seek(i); hb = f.read(16)
            if len(hb) < 8: break
            sz = struct.unpack(">I", hb[:4])[0]; typ = hb[4:8]; hdr = 8
            if sz == 1:
                sz = struct.unpack(">Q", hb[8:16])[0]; hdr = 16
            if sz == 0: sz = fs - i
            if typ == b"moov":
                f.seek(i); return i, f.read(sz), fs
            if sz <= 0: break
            i += sz
    return None, None, fs

def _sdr_patch_plan(path):
    """Construit la liste [(offset_absolu, octets)] qui transforme l'étiquette HDR en SDR (BT.709),
    neutralise Dolby Vision (dvvC/dvcC) et les métadonnées HDR (amve/clli/mdcv). Ne lit que le 'moov'.
    Renvoie (patches, filesize) ou (None, filesize) si le fichier ne s'y prête pas."""
    import struct
    moov_abs, moov, fs = _sdr_read_moov(path)
    if not moov:
        return None, fs
    def iter_boxes(buf, start, end):
        i = start
        while i + 8 <= end:
            sz = struct.unpack(">I", buf[i:i + 4])[0]; typ = bytes(buf[i + 4:i + 8]); hdr = 8
            if sz == 1: sz = struct.unpack(">Q", buf[i + 8:i + 16])[0]; hdr = 16
            if sz == 0: sz = end - i
            yield i, sz, hdr, typ
            if sz <= 0: break
            i += sz
    def find(pathlist):
        res = [None]
        def rec(s, e, p):
            for off, sz, hdr, typ in iter_boxes(moov, s, e):
                if typ == p[0]:
                    if len(p) == 1: res[0] = (off, sz, hdr); return True
                    cs = off + hdr
                    if typ == b"stsd": cs = off + hdr + 8
                    if typ in (b"hvc1", b"hev1"): cs = off + hdr + 78
                    if rec(cs, off + sz, p[1:]): return True
            return False
        rec(0, len(moov), pathlist)
        return res[0]
    patches = []
    base = [b"moov", b"trak", b"mdia", b"minf", b"stbl", b"stsd"]
    # 1) colr (nclc/nclx) -> 1/1/1 (BT.709)
    for entry in (b"hvc1", b"hev1"):
        r = find(base + [entry, b"colr"])
        if r:
            off, sz, hdr = r; p = off + hdr
            if bytes(moov[p:p + 4]) in (b"nclc", b"nclx"):
                patches.append((moov_abs + p + 4, b"\x00\x01\x00\x01\x00\x01"))
            break
    # 2) Dolby Vision + métadonnées HDR -> 'free' (ignorées par Chromium)
    for entry in (b"hvc1", b"hev1"):
        for name in (b"dvvC", b"dvcC", b"amve", b"clli", b"mdcv"):
            r = find(base + [entry, name])
            if r:
                off, sz, hdr = r; patches.append((moov_abs + off + 4, b"free"))
    # 3) SPS VUI (bitstream) -> BT.709, en gardant la longueur identique (sinon on s'abstient)
    sps_done = False
    for entry in (b"hvc1", b"hev1"):
        r = find(base + [entry, b"hvcC"])
        if not r: continue
        off, sz, hdr = r; hv = moov[off + hdr:off + sz]
        try:
            idx = 22; na = hv[idx]; idx += 1; spspos = None; spslen = None
            j = idx
            for _ in range(na):
                nt = hv[j] & 0x3f; j += 1; cnt = struct.unpack(">H", hv[j:j + 2])[0]; j += 2
                for _c in range(cnt):
                    ln = struct.unpack(">H", hv[j:j + 2])[0]; j += 2
                    if nt == 33: spspos = j; spslen = ln
                    j += ln
            if spspos is not None:
                sps = bytes(hv[spspos:spspos + spslen])
                rbsp = bytearray(_sdr_unescape(sps[2:]))
                cb = _sdr_find_color_bit(rbsp)
                if cb is not None:
                    def setb(ba, bp, val, n):
                        for k in range(n):
                            bit = (val >> (n - 1 - k)) & 1
                            bp2 = bp + k; by = bp2 >> 3; o = 7 - (bp2 & 7)
                            if bit: ba[by] |= (1 << o)
                            else:   ba[by] &= ~(1 << o)
                    setb(rbsp, cb, 1, 8); setb(rbsp, cb + 8, 1, 8); setb(rbsp, cb + 16, 1, 8)
                    new = sps[:2] + _sdr_escape(bytes(rbsp))
                    if len(new) == spslen:   # même longueur -> patch propre en place
                        patches.append((moov_abs + (off + hdr) + spspos, new))
                        sps_done = True
        except Exception:
            pass
        break
    if not patches:
        return None, fs
    return patches, fs

def _sdr_register(path):
    """Prépare (ou réutilise) la conversion instantanée. Renvoie un token, ou None si non applicable."""
    tok = _sdr_token_for(path)
    m = _SDR_MAP.get(tok)
    try:
        st = os.stat(path)
    except Exception:
        return None
    if m and m.get("size") == st.st_size and m.get("mtime") == int(st.st_mtime):
        return tok
    patches, fs = _sdr_patch_plan(path)
    if not patches:
        return None
    _SDR_MAP[tok] = {"src": os.path.abspath(path), "size": st.st_size,
                     "mtime": int(st.st_mtime), "patches": patches}
    # Mémo disque (survie au redémarrage du moteur) : quelques octets.
    try:
        import json as _json
        meta = {"src": os.path.abspath(path), "size": st.st_size, "mtime": int(st.st_mtime),
                "patches": [[o, b.hex()] for (o, b) in patches]}
        (CONV / ("sdr_" + tok + ".json")).write_text(_json.dumps(meta))
    except Exception:
        pass
    return tok

def _sdr_entry(tok):
    """Récupère le plan d'un token (mémoire, sinon mémo disque), en vérifiant que le fichier n'a pas changé."""
    m = _SDR_MAP.get(tok)
    if m:
        return m
    try:
        import json as _json
        meta = _json.loads((CONV / ("sdr_" + tok + ".json")).read_text())
        src = meta["src"]; st = os.stat(src)
        if st.st_size != meta["size"] or int(st.st_mtime) != meta["mtime"]:
            return None
        m = {"src": src, "size": meta["size"], "mtime": meta["mtime"],
             "patches": [(o, bytes.fromhex(h)) for (o, h) in meta["patches"]]}
        _SDR_MAP[tok] = m
        return m
    except Exception:
        return None

from fastapi import Request as _FRequest

@app.get("/sdr/{token}")
def sdr_get(token: str, request: _FRequest):
    """Sert la vidéo iPhone d'origine (HEVC) en réécrivant à la volée son étiquette couleur en SDR.
    Gère les requêtes Range (seek fluide). Zéro recopie, l'original n'est jamais modifié."""
    tok = re.sub(r"[^a-f0-9]", "", (token or ""))
    m = _sdr_entry(tok)
    if not m or not os.path.exists(m["src"]):
        return JSONResponse({"error": "introuvable"}, status_code=404)
    return _sdr_stream(m, request.headers.get("range", "") or request.headers.get("Range", ""))

def _sdr_apply(buf, start, patches):
    """Superpose les octets patchés sur 'buf' qui représente le fichier à partir de l'offset 'start'."""
    end = start + len(buf)
    ba = None
    for (off, data) in patches:
        a = off; b = off + len(data)
        if b <= start or a >= end:
            continue
        if ba is None: ba = bytearray(buf)
        lo = max(a, start); hi = min(b, end)
        ba[lo - start:hi - start] = data[lo - a:hi - a]
    return bytes(ba) if ba is not None else buf

def _sdr_stream(m, range_hdr):
    from starlette.responses import StreamingResponse, Response
    size = m["size"]; src = m["src"]; patches = m["patches"]
    start = 0; end = size - 1; status = 200
    if range_hdr:
        mt = re.match(r"bytes=(\d*)-(\d*)", range_hdr.strip())
        if mt:
            g1, g2 = mt.group(1), mt.group(2)
            if g1 == "":   # suffixe
                n = int(g2); start = max(0, size - n); end = size - 1
            else:
                start = int(g1); end = int(g2) if g2 else size - 1
            end = min(end, size - 1); status = 206
    if start > end or start >= size:
        return Response(status_code=416, headers={"Content-Range": "bytes */%d" % size})
    length = end - start + 1
    CHUNK = 1024 * 1024
    def gen():
        with open(src, "rb") as f:
            f.seek(start); pos = start; remaining = length
            while remaining > 0:
                n = min(CHUNK, remaining); data = f.read(n)
                if not data: break
                yield _sdr_apply(data, pos, patches)
                pos += len(data); remaining -= len(data)
    headers = {"Accept-Ranges": "bytes", "Content-Length": str(length),
               "Cache-Control": "no-store", "Content-Type": "video/quicktime"}
    if status == 206:
        headers["Content-Range"] = "bytes %d-%d/%d" % (start, end, size)
    return StreamingResponse(gen(), status_code=status, headers=headers, media_type="video/quicktime")

@app.post("/import_check")
async def import_check(path: str = Form(...)):
    """Dit à l'app si la vidéo doit être convertie pour être AFFICHABLE (image), sans rien ré-encoder."""
    if not path or not os.path.exists(path):
        return {"ok": False, "error": "introuvable"}
    info = await asyncio.to_thread(_probe_vinfo, path)
    try:
        print("import_check : %s -> codec=%s pix=%s trc=%s %sx%s needs=%s" % (os.path.basename(path), info.get("codec_name", ""),
              info.get("pix_fmt", ""), info.get("color_transfer", ""), info.get("width", ""), info.get("height", ""),
              _vinfo_needs_h264(info)), flush=True)
    except Exception:
        pass
    return {"ok": True, "needs": _vinfo_needs_h264(info),
            "codec": info.get("codec_name", ""), "pix": info.get("pix_fmt", ""),
            "trc": info.get("color_transfer", ""), "w": info.get("width", ""), "h": info.get("height", "")}

def _codec_of(path):
    try:
        return ((_probe_vinfo(path) or {}).get("codec_name") or "").lower()
    except Exception:
        return ""

@app.post("/import_convert")
async def import_convert(path: str = Form(...), pid: str = Form(""), force: str = Form("")):
    """Rend la vidéo AFFICHABLE. 1) Voie INSTANTANÉE (iPhone HEVC/HDR) : patch couleur à la volée, 0 recopie.
    2) Repli : transcodage H.264 en cache. Progression via /calib_progress?pid=…"""
    if not path or not os.path.exists(path):
        return JSONResponse({"ok": False, "error": "introuvable"}, status_code=404)
    # s66 : « Réparer l'image » (bouton de l'app) ou image toujours noire après la voie rapide -> VRAI proxy H.264
    # (1080p, GPU Apple), lisible partout. Plus lent que le patch instantané, mais fiable à 100 %.
    if (force or "").strip().lower() in ("1", "true", "h264", "oui"):
        print("import_convert : proxy H.264 FORCÉ pour %s" % os.path.basename(path), flush=True)
        out = await asyncio.to_thread(_convert_to_h264, path, pid, 1080, True)
        if not out:
            return JSONResponse({"ok": False, "error": "conversion impossible"}, status_code=500)
        return {"ok": True, "url": "/conv/" + os.path.basename(out), "path": out, "kind": "h264"}
    # HDR (HLG/HDR10) : l'écran noir vient de l'ÉTIQUETTE couleur -> voie INSTANTANÉE (patch moov, 0 recopie).
    # SDR : si c'est noir, c'est le bug d'overlay HEVC de Chromium -> le patch couleur n'y change rien,
    # il FAUT un vrai proxy H.264. On ne tente donc /sdr QUE pour l'HDR.
    try:
        _info = await asyncio.to_thread(_probe_vinfo, path)
        _hdr = (_info.get("color_transfer") or "").lower() in _HDR_TRC
    except Exception:
        _hdr = False
    if _hdr:
        try:
            tok = await asyncio.to_thread(_sdr_register, path)
        except Exception:
            tok = None
        if tok:
            _cp(pid, 100, "prête")
            print("import_convert : voie instantanée /sdr (patch HDR) pour %s" % os.path.basename(path), flush=True)
            return {"ok": True, "url": "/sdr/" + tok, "instant": True, "kind": "sdr"}
    # --- SDR HEVC / codecs exotiques : proxy H.264 (1080p, GPU, mis en cache et réutilisé) ---
    out = await asyncio.to_thread(_convert_to_h264, path, pid)
    if not out:
        return JSONResponse({"ok": False, "error": "conversion impossible"}, status_code=500)
    _k = await asyncio.to_thread(_codec_of, out)
    print("import_convert : %s pour %s (codec sortie %s)" % ("proxy H.264" if _k == "h264" else "remux HEVC",
          os.path.basename(path), _k or "?"), flush=True)
    return {"ok": True, "url": "/conv/" + os.path.basename(out), "path": out, "kind": ("h264" if _k == "h264" else "remux")}

@app.post("/import_convert_cancel")
async def import_convert_cancel(pid: str = Form(...)):
    """Arrête une conversion en cours (quand l'utilisateur quitte la page ou clique « Arrêter »)."""
    if pid:
        _CONV_CANCEL.add(pid)
        p = _CONV_PROC.get(pid)
        if p:
            try: p.kill()
            except Exception: pass
    return {"ok": True}

@app.get("/conv_diag")
def conv_diag():
    """Diagnostic : quels outils d'accélération le moteur a-t-il sous la main ?"""
    import sys as _sys, subprocess
    d = {"platform": _sys.platform, "avconvert": os.path.exists("/usr/bin/avconvert"),
         "ffmpeg": (_ffmpeg_bins() or [""])[0], "videotoolbox": False}
    try:
        out = subprocess.run([d["ffmpeg"], "-hide_banner", "-encoders"], capture_output=True, text=True, timeout=30).stdout
        d["videotoolbox"] = "h264_videotoolbox" in out
    except Exception as e:
        d["err"] = str(e)
    return d

@app.get("/conv/{name}")
def conv_get(name: str):
    """Sert la vidéo convertie (FileResponse gère le Range -> seek fluide)."""
    safe = re.sub(r"[^a-zA-Z0-9_.-]", "_", name or "")
    p = CONV / safe
    if not safe or not p.exists():
        return JSONResponse({"error": "introuvable"}, status_code=404)
    return FileResponse(str(p), media_type="video/mp4")

# ===================== SAUVEGARDE DURABLE (principe LiveTag) =====================
# La base de l'app (IndexedDB) peut être purgée par le navigateur si le disque sature. Pour éviter toute perte,
# l'app envoie régulièrement une copie de ses données ; on l'écrit dans un VRAI FICHIER sur le disque
# (jamais purgé), + des copies datées (comme les workspace_backup_<date>.db de LiveTag). Dossier _backups
# à la RACINE (hors cache 'jobs' -> non effacé par « Nettoyer le stockage »).
def _bk_dir():
    d = BASE / "_backups"
    try: d.mkdir(exist_ok=True)
    except Exception: pass
    return d

# s94 : les images des sauvegardes, une seule copie chacune : _backups/images/<id en hexa>.<type>
def _bk_im_nom(i): return str(i).encode("utf-8").hex()[:200]
def _bk_im_dir():
    d = _bk_dir() / "images"; d.mkdir(exist_ok=True); return d

@app.get("/backup_images")
def backup_images():
    out = {}
    for p in _bk_im_dir().iterdir():
        try:
            if not p.name.endswith(".tmp"): out[bytes.fromhex(p.name.split(".")[0]).decode("utf-8")] = p.stat().st_size
        except Exception: pass
    return {"ok": True, "images": out}

@app.post("/backup_image")
async def backup_image_save(id: str = Form(...), file: UploadFile = File(...)):
    data = await file.read(); n = _bk_im_nom(id); d = _bk_im_dir()
    ty = re.sub(r"[^a-z0-9+-]", "_", (file.content_type or "image/png").lower().split(";")[0].replace("/", "_", 1))
    try:
        t = d / (n + ".tmp"); t.write_bytes(data)
        for o in d.glob(n + ".*"):
            if o != t: o.unlink()
        os.replace(str(t), str(d / (n + "." + ty)))
    except Exception as e: return JSONResponse({"ok": False, "error": str(e)}, status_code=500)
    return {"ok": True}

@app.get("/backup_image")
def backup_image_get(id: str):
    for p in _bk_im_dir().glob(_bk_im_nom(id) + ".*"):
        if not p.name.endswith(".tmp"): return FileResponse(str(p), media_type=p.name.split(".", 1)[1].replace("_", "/", 1))
    return JSONResponse({"ok": False}, status_code=404)

def _bk_images_menage(BK):
    """Retire les images qu'aucune sauvegarde ne cite plus (et vieilles de 30 jours). Au moindre doute, on ne retire rien."""
    try:
        cite = set()
        for p in BK.glob("workspace_*.json"):
            with open(p, "rb") as f: neuf = f.read(6) == b'{"v":3'
            if neuf: cite.update(_bk_im_nom(i) for i in json.loads(p.read_text(encoding="utf-8")).get("images", []))
        for p in _bk_im_dir().iterdir():
            if p.name.split(".")[0] not in cite and time.time() - p.stat().st_mtime > 30 * 86400: p.unlink()
    except Exception: pass

@app.post("/backup_save")
async def backup_save(file: UploadFile = File(...), garder: int = 0):
    try:
        import time as _t
        BK = _bk_dir()
        data = await file.read()
        if not data or len(data) < 2:
            return JSONResponse({"ok": False, "error": "vide"}, status_code=400)
        # copie « vivante » toujours à jour
        lat = BK / "workspace_latest.json"
        if garder and lat.exists():   # s94 : forte baisse du nombre de dossiers -> l'ancienne sauvegarde est mise de côté
            os.replace(str(lat), str(BK / ("workspace_backup_" + _t.strftime("%Y-%m-%d_%H%M%S", _t.localtime(lat.stat().st_mtime)) + "_avant-baisse.json")))
        tmp = BK / "workspace_latest.tmp"; tmp.write_bytes(data); os.replace(str(tmp), str(lat))   # jamais de fichier à moitié écrit
        # copie datée : au plus UNE PAR JOUR (la copie 'latest' ci-dessus, elle, reste toujours à jour).
        snaps = sorted(p for p in BK.glob("workspace_backup_*.json") if "avant-baisse" not in p.name)
        make = (not snaps) or ((_t.time() - snaps[-1].stat().st_mtime) > 86400)
        if make:
            ts = _t.strftime("%Y-%m-%d_%H%M%S")
            (BK / ("workspace_backup_" + ts + ".json")).write_bytes(data)
            # RÉTENTION PAR PALIERS (bornée à vie, ~27 copies max) :
            #   • les 7 plus récentes (≈ la dernière semaine, jour par jour)
            #   • 1 par SEMAINE sur ~8 semaines
            #   • 1 par MOIS sur ~12 mois
            # Tout le reste est supprimé -> l'espace ne grossit plus avec le temps.
            snaps = sorted(BK.glob("workspace_backup_*.json"))
            keep = set(snaps[-7:])
            now = _t.time()
            seen_week = {}; seen_month = {}
            for p in reversed(snaps[:-7]):
                try:
                    mt = p.stat().st_mtime; lt = _t.localtime(mt)
                    age_days = (now - mt) / 86400.0
                    if age_days <= 60:
                        key = _t.strftime("%Y-W%W", lt)
                        if key not in seen_week and len(seen_week) < 8:
                            seen_week[key] = 1; keep.add(p)
                    else:
                        key = _t.strftime("%Y-%m", lt)
                        if key not in seen_month and len(seen_month) < 12:
                            seen_month[key] = 1; keep.add(p)
                except Exception:
                    keep.add(p)
            for old in snaps:
                if old not in keep:
                    try: old.unlink()
                    except Exception: pass
            _bk_images_menage(BK)
        return {"ok": True, "bytes": len(data), "dated": bool(make)}
    except Exception as e:
        return JSONResponse({"ok": False, "error": str(e)}, status_code=500)

@app.get("/backup_latest")
def backup_latest():
    p = _bk_dir() / "workspace_latest.json"
    if not p.exists():
        return JSONResponse({"ok": False, "error": "aucune sauvegarde"}, status_code=404)
    return FileResponse(str(p), media_type="application/json", headers={"Cache-Control": "no-store"})

@app.get("/backup_list")
def backup_list():
    try:
        BK = _bk_dir(); out = []
        for p in sorted(BK.glob("workspace_backup_*.json"), reverse=True):
            st = p.stat(); out.append({"name": p.name, "size": st.st_size, "mtime": st.st_mtime})
        lat = BK / "workspace_latest.json"
        return {"ok": True, "latest_size": (lat.stat().st_size if lat.exists() else 0), "backups": out}
    except Exception as e:
        return JSONResponse({"ok": False, "error": str(e)}, status_code=500)

@app.get("/backup_get")
def backup_get(name: str):
    safe = re.sub(r"[^a-zA-Z0-9_.\-]", "_", name or "")
    p = _bk_dir() / safe
    if not safe or not p.exists():
        return JSONResponse({"ok": False, "error": "introuvable"}, status_code=404)
    return FileResponse(str(p), media_type="application/json", headers={"Cache-Control": "no-store"})

def _encode_montage_mp4(src, out):
    """Ré-encode le rendu du montage en MP4 propre : timestamps régénérés + faststart
    -> durée TOUJOURS correcte, quelle que soit la longueur (corrige le fichier d'1 s)."""
    ff = _ffexe()
    cmd = [ff, "-y", "-fflags", "+genpts", "-i", str(src),
           "-c:v", "libx264", "-preset", "veryfast", "-crf", "23",
           "-pix_fmt", "yuv420p", "-movflags", "+faststart",
           "-c:a", "aac", "-b:a", "192k", str(out)]
    try:
        subprocess.run(cmd, capture_output=True, timeout=14400)
    except Exception:
        pass
    return os.path.exists(out) and os.path.getsize(out) > 0

@app.post("/montage_encode")
async def montage_encode(file: UploadFile = File(...), fmt: str = Form("mp4")):
    """Reçoit le rendu WebM du montage (navigateur) et renvoie un fichier à durée correcte."""
    uid_ = uuid.uuid4().hex
    os.makedirs(REC, exist_ok=True)
    src = REC / (uid_ + ".src.webm")
    try:
        with open(src, "wb") as f:
            while True:
                chunk = await file.read(1 << 20)
                if not chunk:
                    break
                f.write(chunk)
    except Exception as e:
        return JSONResponse({"ok": False, "error": "upload: " + str(e)}, status_code=500)
    fmt = (fmt or "mp4").lower()
    ok = False; out = None
    if fmt == "webm":
        out = REC / (uid_ + ".webm"); ok = await asyncio.to_thread(_remux_copy, src, out)
    else:
        ext = "mov" if fmt == "mov" else "mp4"   # même codec H.264/AAC, conteneur selon l'extension
        out = REC / (uid_ + "." + ext); ok = await asyncio.to_thread(_encode_montage_mp4, src, out)
        if not ok:
            out = REC / (uid_ + ".mp4"); ok = await asyncio.to_thread(_reencode_mp4, src, out)
    try:
        os.remove(src)
    except Exception:
        pass
    if not ok or not out:
        return JSONResponse({"ok": False, "error": "encodage echoue (ffmpeg indisponible ?)"}, status_code=500)
    return {"ok": True, "url": "/rec/" + out.name}

# ===== RENDU CÔTÉ SERVEUR (méthode LiveTag) : images JPEG + audio -> ffmpeg =====
RENDER = WORK / "_render"; RENDER.mkdir(exist_ok=True)

# ===== ARRÊT RÉEL DE LA GÉNÉRATION (bouton Stop) =====
# Problème corrigé : quand l'utilisateur cliquait « Stop », le navigateur arrêtait ses boucles mais le
# ffmpeg LANCÉ PAR LE MOTEUR continuait (d'où l'obligation de fermer l'app). On tient un drapeau d'arrêt
# global + la liste des processus ffmpeg en cours -> Stop les TUE immédiatement.
_STOP_ALL = False
_ALL_PROCS = []
def _run_cancelable(cmd, timeout=36000, watch=None, stall=150):
    """Lance ffmpeg de façon INTERRUPTIBLE : le processus est enregistré pour pouvoir être tué par Stop.
    s60 — CHIEN DE GARDE : si 'watch' (le fichier de sortie) ne bouge plus pendant 'stall' secondes
    alors que ffmpeg tourne encore, c'est un BLOCAGE (vu le 13/11 : encodeur figé en fin de rendu,
    0 % CPU pendant 30 min). On demande alors un arrêt propre (SIGINT -> ffmpeg referme le fichier),
    puis on force si besoin. L'appelant VALIDE ensuite la sortie et passe à l'encodeur suivant.
    stderr va dans un fichier temporaire (un tube plein peut lui-même figer ffmpeg)."""
    import subprocess as _sp, tempfile as _tf, time as _tm, signal as _sig
    if _STOP_ALL:
        class _R: returncode = 255; stderr = b"stop"; stdout = b""; stalled = False
        return _R()
    ef = _tf.TemporaryFile()
    p = _sp.Popen(cmd, stdout=_sp.DEVNULL, stderr=ef, stdin=_sp.DEVNULL)
    try: _ALL_PROCS.append(p)
    except Exception: pass
    t0 = _tm.time(); last = None; last_chg = t0; stalled = False; timed_out = False
    try:
        while True:
            try:
                p.wait(timeout=2); break
            except _sp.TimeoutExpired:
                pass
            now = _tm.time()
            if now - t0 > timeout:
                timed_out = True
            elif watch is not None:
                try:
                    st = os.stat(str(watch)); cur = (st.st_size, int(st.st_mtime))
                except Exception:
                    cur = None
                if cur != last:
                    last = cur; last_chg = now
                elif now - last_chg > stall:
                    stalled = True
            if timed_out or stalled:
                try: p.send_signal(_sig.SIGINT)
                except Exception: pass
                try: p.wait(timeout=20)
                except Exception:
                    try: p.kill()
                    except Exception: pass
                    try: p.wait(timeout=10)
                    except Exception: pass
                try:
                    print("ffmpeg %s apres %ds -> arrete (%s)" % ("FIGE" if stalled else "TROP LONG", int(now - t0),
                          os.path.basename(str(watch)) if watch else "?"), flush=True)
                except Exception:
                    pass
                break
    finally:
        try: _ALL_PROCS.remove(p)
        except Exception: pass
    err = b""
    try:
        ef.seek(0, 2); sz = ef.tell(); ef.seek(max(0, sz - 8000)); err = ef.read()
        ef.close()
    except Exception:
        pass
    if stalled: err = (err or b"") + b" [bloque: sortie figee]"
    if timed_out: err = (err or b"") + b" [delai depasse]"
    class _R: pass
    r = _R(); r.returncode = p.returncode; r.stdout = b""; r.stderr = err; r.stalled = stalled or timed_out
    return r

def _out_ok(path, expected=0.0):
    """s60 : une sortie n'est VALIDE que si elle se lit (moov présent -> durée lisible) et, si on connaît
    la durée attendue, qu'elle est COMPLÈTE (>= 97 %). Avant, « taille > 0 » suffisait : un fichier figé
    à moitié écrit passait pour un succès (vidéo illisible téléchargée)."""
    try:
        if not (path and os.path.exists(str(path)) and os.path.getsize(str(path)) > 1024):
            return False
        dur = _src_dur(str(path))
        if dur <= 0:
            return False
        if expected and expected > 0 and dur < expected * 0.97 - 0.5:
            return False
        return True
    except Exception:
        return False

def _render_stop_all():
    """Tue tous les ffmpeg de rendu en cours et bloque les suivants (jusqu'au prochain /render_start)."""
    global _STOP_ALL
    _STOP_ALL = True
    for p in list(_ALL_PROCS):
        try: p.kill()
        except Exception: pass
    try: _ALL_PROCS.clear()
    except Exception: pass
    try:   # s75 : on relâche le blocage quelques secondes après (le temps que le rendu en cours s'arrête)
        _t = threading.Timer(8.0, _render_reset_stop); _t.daemon = True; _t.start()
    except Exception: pass
def _render_reset_stop():
    global _STOP_ALL
    _STOP_ALL = False

# À la FERMETURE du moteur (quand on quitte l'app), on tue les ffmpeg en cours au lieu de les laisser
# tourner en « orphelins » (c'était le bug : Cmd+Q ne coupait pas la génération). Marche si l'app envoie
# un arrêt propre (SIGTERM/SIGINT) au moteur ; en complément du bouton Stop et du script ARRETER-GENERATION.
def _kill_all_ffmpeg_on_exit():
    try:
        for p in list(_ALL_PROCS):
            try: p.kill()
            except Exception: pass
    except Exception: pass
try:
    import atexit as _atexit, signal as _signal
    _atexit.register(_kill_all_ffmpeg_on_exit)
    def _sig_cleanup(_signum, _frame):
        try: _kill_all_ffmpeg_on_exit()
        except Exception: pass
        os._exit(0)
    for _s in ("SIGTERM", "SIGINT", "SIGHUP"):
        try: _signal.signal(getattr(_signal, _s), _sig_cleanup)
        except Exception: pass
except Exception:
    pass

def _sid_dir(sid):
    safe = re.sub(r"[^a-f0-9]", "", sid or "")
    if not safe:
        return None, None
    return safe, RENDER / safe

@app.post("/render_start")
async def render_start():
    _render_reset_stop()            # nouveau rendu -> on lève un éventuel « Stop » précédent
    try: _prune_video_cache(20.0)   # plafond du cache (façon LiveTag) : nettoie les vieilles copies avant de rendre
    except Exception: pass
    try: _prune_rec_cache(3.0)      # plafond de _rec : retire les vieilles vidéos de montage (jamais la récente)
    except Exception: pass
    sid = uuid.uuid4().hex
    (RENDER / sid).mkdir(parents=True, exist_ok=True)
    return {"ok": True, "sid": sid}

@app.post("/render_cancel")
async def render_cancel(sid: str = Form("")):
    """STOP réel : tue immédiatement le ffmpeg du moteur en cours, et efface les images temporaires
    de ce rendu (sinon elles s'accumulent et remplissent le disque)."""
    _render_stop_all()
    try:
        safe, d = _sid_dir(sid)
        if d and d.exists():
            shutil.rmtree(d, ignore_errors=True)
    except Exception:
        pass
    return {"ok": True}

@app.post("/drop_proxies")
def drop_proxies(keep: str = Form("")):
    """OPTION 2 (façon LiveTag) : quand on FERME le montage d'un match, on supprime les proxys « image par
    image » (_seekI3 / _seekc / _seek) du cache. Ils ne servent qu'à parcourir/générer le montage en cours ;
    une fois le match fermé ils ne servent plus -> AUCUNE accumulation d'un match à l'autre. Ils se
    reconstruisent tout seuls si on rouvre ce montage. On peut en GARDER un (keep = vkey du match courant)."""
    freed = 0; n = 0; keep_path = None
    try:
        if keep:
            kp = FAST_INTRA.get(keep)
            if isinstance(kp, str): keep_path = os.path.abspath(kp)
    except Exception: pass
    try:
        for pat in ("*_seekI3.mp4", "*_seekc*.mp4", "*_seek.mp4", "*_tl.mp4"):
            for f in VID.glob(pat):
                try:
                    if not f.is_file(): continue
                    if keep_path and os.path.abspath(str(f)) == keep_path: continue
                    sz = f.stat().st_size; f.unlink(); freed += sz; n += 1
                except Exception: pass
        for k, v in list(FAST_INTRA.items()):
            try:
                if isinstance(v, str) and not os.path.exists(v): FAST_INTRA.pop(k, None)
            except Exception: pass
    except Exception as e:
        return JSONResponse({"ok": False, "error": str(e)}, status_code=500)
    try: print("drop_proxies : %d proxy(s) supprimé(s), %.0f Mo libérés." % (n, freed/1048576.0), flush=True)
    except Exception: pass
    return {"ok": True, "freed": freed, "count": n}

@app.post("/render_frame")
async def render_frame(sid: str = Form(...), idx: int = Form(...), file: UploadFile = File(...)):
    safe, d = _sid_dir(sid)
    if not d or not d.exists():
        return JSONResponse({"ok": False, "error": "session inconnue"}, status_code=400)
    try:
        with open(d / ("f%06d.jpg" % int(idx)), "wb") as f:
            while True:
                ch = await file.read(1 << 20)
                if not ch:
                    break
                f.write(ch)
    except Exception as e:
        return JSONResponse({"ok": False, "error": str(e)}, status_code=500)
    return {"ok": True}

@app.post("/render_audio")
async def render_audio(sid: str = Form(...), file: UploadFile = File(...)):
    safe, d = _sid_dir(sid)
    if not d or not d.exists():
        return JSONResponse({"ok": False, "error": "session inconnue"}, status_code=400)
    try:
        with open(d / "audio.wav", "wb") as f:
            while True:
                ch = await file.read(1 << 20)
                if not ch:
                    break
                f.write(ch)
    except Exception as e:
        return JSONResponse({"ok": False, "error": str(e)}, status_code=500)
    return {"ok": True}

def _assemble_render(d, fps, ext):
    ff = _ffexe()
    frames = str(d / "f%06d.jpg"); audio = d / "audio.wav"; out = d / ("out." + ext)
    have_audio = audio.exists()
    try:
        _nimg = len(list(d.glob("f[0-9]*.jpg")))
    except Exception:
        _nimg = 0
    _exp = (float(_nimg) / float(fps)) if (_nimg and fps) else 0.0
    # Encodeur du PLUS RAPIDE (GPU Apple = videotoolbox) au plus compatible (CPU). Repli AUTOMATIQUE
    # si l'encodeur matériel n'existe pas dans ce ffmpeg -> on ne perd jamais le rendu.
    vcodecs = [
        ["-c:v", "h264_videotoolbox", "-b:v", "12M", "-pix_fmt", "yuv420p"],
        ["-c:v", "libx264", "-preset", "ultrafast", "-crf", "20", "-pix_fmt", "yuv420p"],
        ["-c:v", "libx264", "-preset", "veryfast", "-crf", "18", "-pix_fmt", "yuv420p"],
    ]
    err = ""
    for vc in vcodecs:
        try:
            if out.exists():
                out.unlink()
        except Exception:
            pass
        cmd = [ff, "-nostdin", "-y", "-framerate", str(fps), "-i", frames]
        if have_audio:
            cmd += ["-i", str(audio)]
        cmd += vc + ["-movflags", "+faststart", "-r", str(fps)]
        if have_audio:
            # apad : rallonge l'audio au silence ; la fin est fixée par -t (durée EXACTE des images).
            # s60 : plus de -shortest (avec apad, il pouvait FIGER ffmpeg en fin de long rendu).
            cmd += ["-af", "apad", "-c:a", "aac", "-b:a", "192k"]
        if _exp > 0:
            cmd += ["-t", "%.3f" % _exp]
        cmd += [str(out)]
        try:
            p = _run_cancelable(cmd, timeout=3600, watch=out)
            err = (p.stderr.decode("utf-8", "ignore")[-700:] if p.stderr else "")
        except Exception as e:
            err = str(e)
        if _out_ok(out, _exp):
            globals()["_LAST_ENC"] = vc[1]
            return out, err
        print("assemblage : sortie invalide avec %s -> encodeur suivant" % vc[1], flush=True)
    return None, err

def _overlay_seq_prepare(d, nframes):
    """Rend la sequence de surcouches CONTINUE (o000000.png..o{n-1}.png) : les images sans dessin
    recoivent un PNG transparent AUX MEMES DIMENSIONS que les surcouches reelles (sinon image2 refuse
    une sequence de tailles differentes). Lien dur = instantane. Renvoie (nb_dessins_reels, ok)."""
    import cv2, numpy as np
    # dimensions d'une surcouche reelle (elles sont en demi-resolution ; ffmpeg les agrandira via scale2ref)
    oh = ow = None
    for i in range(int(nframes)):
        p = d / ("o%06d.png" % i)
        if p.exists():
            im = cv2.imread(str(p), cv2.IMREAD_UNCHANGED)
            if im is not None:
                oh, ow = im.shape[0], im.shape[1]
                break
    if oh is None:
        return 0, False
    blank = d / "_blank_ov.png"
    try:
        cv2.imwrite(str(blank), np.zeros((oh, ow, 4), np.uint8))
    except Exception:
        return 0, False
    real = 0
    for i in range(int(nframes)):
        p = d / ("o%06d.png" % i)
        if p.exists():
            real += 1
        else:
            try:
                os.link(str(blank), str(p))
            except Exception:
                try:
                    shutil.copy(str(blank), str(p))
                except Exception:
                    return real, False
    return real, True

def _assemble_render_overlay(d, fps, ext, nframes):
    """Assemblage AVEC composition des surcouches PAR FFMPEG en une seule passe (filtre overlay).
    Bien plus rapide que composer chaque image au CPU."""
    real, ok = _overlay_seq_prepare(d, nframes)
    if not ok or real <= 0:
        return None, "pas de surcouches"
    ff = _ffexe()
    frames = str(d / "f%06d.jpg"); ovseq = str(d / "o%06d.png"); audio = d / "audio.wav"; out = d / ("out." + ext)
    have_audio = audio.exists()
    try:
        _nimg = int(nframes) if (nframes and int(nframes) > 0) else len(list(d.glob("f[0-9]*.jpg")))
    except Exception:
        _nimg = 0
    _exp = (float(_nimg) / float(fps)) if (_nimg and fps) else 0.0
    _bw = _bh = 0
    try:
        import cv2 as _cv2
        _im0 = _cv2.imread(str(d / "f000000.jpg"))
        if _im0 is not None:
            _bh, _bw = int(_im0.shape[0]), int(_im0.shape[1])
    except Exception:
        pass
    vcodecs = [
        ["-c:v", "h264_videotoolbox", "-b:v", "12M", "-pix_fmt", "yuv420p"],
        ["-c:v", "libx264", "-preset", "ultrafast", "-crf", "20", "-pix_fmt", "yuv420p"],
        ["-c:v", "libx264", "-preset", "veryfast", "-crf", "18", "-pix_fmt", "yuv420p"],
    ]
    err = ""
    for vc in vcodecs:
        try:
            if out.exists():
                out.unlink()
        except Exception:
            pass
        _nc = str(os.cpu_count() or 8)
        cmd = [ff, "-nostdin", "-y", "-filter_complex_threads", _nc, "-filter_threads", _nc,
               "-framerate", str(fps), "-i", frames,
               "-framerate", str(fps), "-i", ovseq]
        if have_audio:
            cmd += ["-i", str(audio)]
        # s60 : agrandit la surcouche (demi-res) à la taille EXACTE de l'image de fond, connue d'avance.
        # (scale2ref, déprécié dans ffmpeg 7, PERDAIT les dernières images du montage -> fin tronquée.)
        if _bw > 0 and _bh > 0:
            _fc = "[1:v]scale=%d:%d:flags=bilinear[ovr];[0:v][ovr]overlay=format=auto[v]" % (_bw, _bh)
        else:
            _fc = "[1:v][0:v]scale2ref=flags=bilinear[ovr][bg];[bg][ovr]overlay=format=auto[v]"
        if have_audio:
            # On RALLONGE l'audio avec du silence (apad) : ainsi -shortest coupe sur la VIDÉO (longueur voulue)
            # et non sur un audio plus court -> plus de fin de montage tronquée (ex. flèche en différé coupée).
            _fc += ";[2:a]apad[aout]"
        cmd += ["-filter_complex", _fc, "-map", "[v]"]
        if have_audio:
            cmd += ["-map", "[aout]"]
        cmd += vc + ["-threads", _nc, "-movflags", "+faststart", "-r", str(fps)]
        if have_audio:
            # s60 : plus de -shortest (figeait ffmpeg en fin de long rendu) -> durée EXACTE par -t.
            cmd += ["-c:a", "aac", "-b:a", "192k"]
        if _exp > 0:
            cmd += ["-t", "%.3f" % _exp]
        cmd += [str(out)]
        try:
            p = _run_cancelable(cmd, timeout=3600, watch=out)
            err = (p.stderr.decode("utf-8", "ignore")[-700:] if p.stderr else "")
        except Exception as e:
            err = str(e)
        if _out_ok(out, _exp):
            globals()["_LAST_ENC"] = vc[1]
            return out, err
        print("assemblage (surcouches) : sortie invalide avec %s -> encodeur suivant" % vc[1], flush=True)
    return None, err

def _composite_overlays_cv2(d, nframes):
    """REPLI SÛR : compose les surcouches sur les images au CPU (comme avant) si le chemin ffmpeg échoue.
    Ignore les PNG entierement transparents (images sans dessin) -> aucun surcout inutile."""
    import cv2, numpy as np
    for i in range(int(nframes)):
        p = d / ("o%06d.png" % i)
        if not p.exists():
            continue
        ov = cv2.imread(str(p), cv2.IMREAD_UNCHANGED)
        if ov is None or ov.ndim != 3 or ov.shape[2] != 4:
            continue
        try:
            if int(ov[:, :, 3].max()) == 0:
                continue
        except Exception:
            pass
        base_p = d / ("f%06d.jpg" % i)
        base = cv2.imread(str(base_p))
        if base is None:
            continue
        if ov.shape[0] != base.shape[0] or ov.shape[1] != base.shape[1]:
            ov = cv2.resize(ov, (base.shape[1], base.shape[0]))
        a = ov[:, :, 3:4].astype(np.float32) / 255.0
        fg = ov[:, :, :3].astype(np.float32)
        outimg = (fg * a + base.astype(np.float32) * (1.0 - a)).astype(np.uint8)
        cv2.imwrite(str(base_p), outimg, [int(cv2.IMWRITE_JPEG_QUALITY), 90])

# ===================== FILIGRANE MATCHLYZ (marque sur chaque vidéo générée) =====================
# Le navigateur génère UNE image PNG transparente (le logo « MatchLyz » placé en bas à gauche, à la
# résolution de la vidéo) et la dépose dans la session via /render_watermark. À l'assemblage FINAL
# (standard ET turbo), on l'incruste par-dessus la vidéo : la marque est donc présente sur 100 % des
# images, quel que soit le chemin de rendu (segments décodés par le serveur compris).
@app.post("/render_watermark")
async def render_watermark(sid: str = Form(...), file: UploadFile = File(...)):
    safe, d = _sid_dir(sid)
    if not d or not d.exists():
        return JSONResponse({"ok": False, "error": "session inconnue"}, status_code=400)
    try:
        data = await file.read()
        (d / "wm.png").write_bytes(data)
        return {"ok": True}
    except Exception as e:
        return JSONResponse({"ok": False, "error": str(e)}, status_code=500)

def _probe_ok(p):
    """Vérifie qu'un fichier vidéo est lisible (au moins un flux vidéo) via ffprobe. Si ffprobe est
    indisponible, on ne bloque pas (le contrôle de taille suffit)."""
    try:
        ff = _ffexe()
        pb = ff.replace("ffmpeg", "ffprobe") if ("ffmpeg" in ff) else "ffprobe"
        r = subprocess.run([pb, "-v", "error", "-select_streams", "v:0",
                            "-show_entries", "stream=codec_name", "-of", "default=nw=1", str(p)],
                           capture_output=True, timeout=30)
        return (r.returncode == 0) and (b"codec_name" in (r.stdout or b""))
    except FileNotFoundError:
        return True
    except Exception:
        return True

def _probe_wh(p):
    """Largeur,hauteur de la 1re piste vidéo via ffprobe (0,0 si indisponible)."""
    try:
        ff = _ffexe()
        pb = ff.replace("ffmpeg", "ffprobe") if ("ffmpeg" in ff) else "ffprobe"
        r = subprocess.run([pb, "-v", "error", "-select_streams", "v:0",
                            "-show_entries", "stream=width,height", "-of", "csv=s=x:p=0", str(p)],
                           capture_output=True, timeout=30)
        s = (r.stdout or b"").decode("utf-8", "ignore").strip()
        w, h = s.split("x")[:2]
        return int(w), int(h)
    except Exception:
        return 0, 0

def _apply_watermark(d, src, ext):
    """Incruste d/wm.png (si présent) par-dessus la vidéo 'src'. On réutilise EXACTEMENT les encodeurs
    éprouvés du moteur (videotoolbox puis libx264, yuv420p, audio AAC, faststart) et on VALIDE la sortie :
    si l'incrustation échoue d'une quelconque façon, on renvoie la vidéo d'origine INTACTE (jamais de
    fichier cassé — une génération réussie ne doit pas être perdue à cause du logo)."""
    try:
        import os as _os
        # 1) image envoyée par l'app pour cette session ; sinon 2) le bandeau fourni avec le moteur
        #    (watermark.png à côté de server.py) -> le VRAI bandeau MatchLyz de Micka.
        wm = str(d / "wm.png")
        if not _os.path.exists(wm):
            wm = _os.path.join(_os.path.dirname(_os.path.abspath(__file__)), "watermark.png")
        if not _os.path.exists(wm):
            globals()["_LAST_WM"] = "none"
            return src
        outp = d / ("wm_out." + (ext or "mp4"))
        _sd = _src_dur(str(src))      # s60 : durée de référence -> la version avec logo doit être COMPLÈTE
        # Le bandeau (851×315 transparent) est mis à l'échelle à ~22 % de la largeur vidéo, posé en bas à
        # gauche, avec une légère transparence (discret). On déduit la largeur cible via ffprobe (pas de
        # scale2ref, qui manque sur certains ffmpeg). Repli : 420 px si la sonde échoue.
        W, H = _probe_wh(src)
        # Taille EN % DE LA HAUTEUR (cohérent quelle que soit la résolution de sortie — montage ou clip) et
        # réduit pour rester discret. Repli : 70 px si la sonde échoue.
        th = max(48, int(H * 0.080)) if H > 0 else 90   # s57 : bandeau un peu plus grand (6 % -> 8 % de la hauteur)
        fc = ("[1:v]scale=-1:%d,format=rgba,colorchannelmixer=aa=0.78[wm];"
              "[0:v][wm]overlay=x=(W*0.022):y=(H-h-H*0.045)[v]") % th
        vcodecs = [
            ["-c:v", "h264_videotoolbox", "-b:v", "12M", "-pix_fmt", "yuv420p"],
            ["-c:v", "libx264", "-preset", "veryfast", "-crf", "20", "-pix_fmt", "yuv420p"],
            ["-c:v", "mpeg4", "-q:v", "3", "-pix_fmt", "yuv420p"],
        ]
        last_err = ""
        for ff in _ffmpeg_bins():                     # Homebrew (complet) -> PATH -> embarqué
            for vc in vcodecs:
                try:
                    if outp.exists():
                        outp.unlink()
                except Exception:
                    pass
                cmd = [ff, "-nostdin", "-y", "-i", str(src), "-i", str(wm),
                       "-filter_complex", fc, "-map", "[v]", "-map", "0:a?"] + vc + \
                      ["-c:a", "aac", "-b:a", "192k", "-movflags", "+faststart", str(outp)]
                try:
                    p = _run_cancelable(cmd, timeout=3600, watch=outp)
                    last_err = (p.stderr.decode("utf-8", "ignore")[-400:] if (p and p.stderr) else last_err)
                except Exception as e:
                    last_err = str(e)
                    continue
                if outp.exists() and outp.stat().st_size > 1000 and _probe_ok(outp) and _out_ok(outp, _sd):
                    globals()["_LAST_ENC"] = vc[1] + "+wm"
                    globals()["_LAST_WM"] = "on"
                    globals()["_LAST_WMERR"] = ""
                    return outp
        globals()["_LAST_WM"] = "fail"
        globals()["_LAST_WMERR"] = (last_err or "inconnu").replace("\n", " ")[-300:]
        try:
            print("FILIGRANE échec : " + globals().get("_LAST_WMERR", ""), flush=True)
        except Exception:
            pass
        return src   # échec -> on garde la vidéo d'origine, lisible
    except Exception as e:
        globals()["_LAST_WM"] = "fail"
        globals()["_LAST_WMERR"] = str(e)[-300:]
        return src

# ===================== s62 — RENDU PAR SEGMENTS PARALLÈLES (dessins compris) =====================
# Avant (moteur standard) : chaque image du match était décodée en JPEG (21 000 fichiers / 5 Go pour 14 min),
# puis relue + surcouches + encodage en UNE file, puis le logo dans une 2e passe complète -> 16 min d'assemblage.
# Maintenant : le montage est découpé en PIÈCES (bout de match + ses dessins, arrêt sur image tenu, suite
# d'images animées). Chaque pièce est encodée DIRECTEMENT depuis la vidéo source (décodage GPU), dessins ET logo
# incrustés dans la même passe, plusieurs pièces EN PARALLÈLE ; puis collage instantané (copie) + son.
_SEG_ENCODERS = [
    ["-c:v", "h264_videotoolbox", "-b:v", "12M", "-realtime", "1", "-pix_fmt", "yuv420p"],
    ["-c:v", "h264_videotoolbox", "-b:v", "12M", "-pix_fmt", "yuv420p"],
    ["-c:v", "libx264", "-preset", "veryfast", "-crf", "20", "-pix_fmt", "yuv420p"],
]

def _seg_wm(d):
    wm = str(d / "wm.png")
    if not os.path.exists(wm):
        wm = os.path.join(os.path.dirname(os.path.abspath(__file__)), "watermark.png")
    return wm if os.path.exists(wm) else None

def _seg_plan(d, segs, nframes):
    """Découpe 0..nframes-1 en pièces ordonnées. segs = bouts de match natifs (i0,count,ts0,dts,vk).
    Le reste = images composées par l'app (f%06d.jpg) : suites de liens durs identiques = gel tenu."""
    n = int(nframes)
    cover = [None] * n
    for s in segs:
        i0 = int(s["i0"]); c = int(s["count"])
        for i in range(max(0, i0), min(n, i0 + c)):
            cover[i] = s
    real_ov = set()
    for i in range(n):
        p = d / ("o%06d.png" % i)
        if p.exists():
            real_ov.add(i)
    pieces = []; i = 0
    while i < n:
        s = cover[i]
        if s is not None:
            i0 = int(s["i0"]); j = i
            while j < n and cover[j] is s:
                j += 1
            off = i - i0
            dts = float(s.get("dts") or (1.0 / 24.0))
            pieces.append({"t": "match", "i0": i, "n": j - i, "ts0": float(s["ts0"]) + off * dts, "dts": dts,
                           "vk": str(s.get("vk") or ""), "ov": any((k in real_ov) for k in range(i, j)),
                           "z": float(s.get("z") or 1.0), "px": float(s.get("px") or 0.0), "py": float(s.get("py") or 0.0)})
            i = j
        else:
            j = i
            while j < n and cover[j] is None:
                j += 1
            # continuité : une image manquante reprend la précédente (comme l'assembleur standard)
            for k in range(i, j):
                fp = d / ("f%06d.jpg" % k)
                if not fp.exists():
                    prev = d / ("f%06d.jpg" % (k - 1))
                    if prev.exists():
                        try: os.link(str(prev), str(fp))
                        except Exception:
                            try: shutil.copy(str(prev), str(fp))
                            except Exception: pass
            k = i
            while k < j:
                fk = d / ("f%06d.jpg" % k)
                try: ino = os.stat(str(fk)).st_ino
                except Exception: ino = None
                m = k + 1
                while m < j and ino is not None:
                    try:
                        if os.stat(str(d / ("f%06d.jpg" % m))).st_ino != ino: break
                    except Exception: break
                    m += 1
                if m - k >= 3 and ino is not None:
                    pieces.append({"t": "still", "i0": k, "n": m - k, "file": str(fk)}); k = m
                else:
                    # suite d'images différentes (gel animé) : on avance jusqu'au prochain gel tenu
                    m2 = k + 1; run_ino = ino
                    while m2 < j:
                        try: ino2 = os.stat(str(d / ("f%06d.jpg" % m2))).st_ino
                        except Exception: ino2 = None
                        same = 1; q = m2 + 1
                        while q < j and same < 3:
                            try:
                                if os.stat(str(d / ("f%06d.jpg" % q))).st_ino != ino2: break
                            except Exception: break
                            same += 1; q += 1
                        if same >= 3: break
                        m2 += 1
                    pieces.append({"t": "seq", "i0": k, "n": m2 - k}); k = m2
            i = j
    return pieces, len(real_ov)

_SEG_STATE = {"gpu_bad": False, "hw_bad": False}
_SEG_STALL = [90]   # s70d : délai « bloqué » d'une pièce (allongé pour la reprise des pièces ratées)
_SEG_PROG = {}   # s64 : progression du rendu par segments (par dossier de session) -> barre 0-100 % dans l'app

def _seg_ov_list(d, i0, n, fps, k):
    """s64 : liste ffconcat des surcouches d'un bout de match, où les images IDENTIQUES consécutives (même
    dessin figé, ou aucun dessin) ne forment qu'UNE entrée avec sa durée -> chaque dessin distinct n'est
    décodé et agrandi qu'une fois (avant : 1 PNG décodé + agrandi pour CHAQUE image)."""
    ents = []; i = i0; end = i0 + n
    while i < end:
        try: ino = os.stat(str(d / ("o%06d.png" % i))).st_ino
        except Exception: ino = None
        j = i + 1
        while j < end and ino is not None:
            try:
                if os.stat(str(d / ("o%06d.png" % j))).st_ino != ino: break
            except Exception: break
            j += 1
        ents.append(("o%06d.png" % i, (j - i) / float(fps))); i = j
    lst = d / ("ov_%05d.txt" % k)
    with open(lst, "w", encoding="utf-8") as f:
        f.write("ffconcat version 1.0\n")
        for nm, du in ents:
            f.write("file '%s'\nduration %.6f\n" % (nm, du))
        f.write("file '%s'\n" % ents[-1][0])   # (ffconcat : la dernière durée n'est prise en compte qu'ainsi)
    return lst, len(ents)
_SEG_SRCINFO = {}
_SEG_SCALEVT = {}

def _zoom_vf(w, h, z, px, py):
    """s65 : reproduit EXACTEMENT le zoom/position d'un clip du montage (drawClip) sur une image déjà mise au
    format w×h : agrandissement ×z autour du centre, décalé de (px·w/2, py·h/2), bords noirs si on sort de
    l'image. Avant, un clip zoomé n'était PAS rendu par le moteur : chaque image était redessinée par l'app
    (très lent, surtout avec une vidéo iPhone)."""
    try:
        z = float(z or 1.0); px = float(px or 0.0); py = float(py or 0.0)
    except Exception:
        return ""
    if abs(z - 1.0) < 1e-4 and abs(px) < 1e-4 and abs(py) < 1e-4:
        return ""
    zw = max(2, int(round(w * z / 2.0)) * 2); zh = max(2, int(round(h * z / 2.0)) * 2)
    x0 = zw / 2.0 - w / 2.0 - px * w / 2.0; y0 = zh / 2.0 - h / 2.0 - py * h / 2.0
    pl = int(max(0.0, -x0) + 0.999); pt = int(max(0.0, -y0) + 0.999)
    pr = int(max(0.0, x0 + w - zw) + 0.999); pb = int(max(0.0, y0 + h - zh) + 0.999)
    vf = ",scale=%d:%d:flags=bicubic" % (zw, zh)
    if pl or pt or pr or pb:
        pl += pl % 2; pt += pt % 2; pr += pr % 2; pb += pb % 2
        vf += ",pad=%d:%d:%d:%d:black" % (zw + pl + pr, zh + pt + pb, pl, pt)
    vf += ",crop=%d:%d:%d:%d" % (w, h, int(round(x0 + pl)), int(round(y0 + pt)))
    return vf

def _seg_has_scale_vt(ff):
    """scale_vt = redimensionnement PAR LA PUCE GRAPHIQUE (ffmpeg 7+ sur Mac). Testé une fois par ffmpeg."""
    if ff in _SEG_SCALEVT:
        return _SEG_SCALEVT[ff]
    ok = False
    try:
        r = subprocess.run([ff, "-hide_banner", "-h", "filter=scale_vt"], capture_output=True, timeout=20)
        txt = (r.stdout or b"") + (r.stderr or b"")
        ok = (b"Filter scale_vt" in txt) and (b"Unknown filter" not in txt)
    except Exception:
        ok = False
    _SEG_SCALEVT[ff] = ok
    return ok

def _seg_srcinfo(src):
    """(largeur, hauteur, 10 bits ?, texte) de la vidéo source — mis en cache."""
    if src in _SEG_SRCINFO:
        return _SEG_SRCINFO[src]
    sw = sh = 0; ten = False; txt = "?"
    try:
        info = _probe_vinfo(src) or {}
        sw = int(info.get("width") or 0); sh = int(info.get("height") or 0)
        pf = (info.get("pix_fmt") or "")
        ten = ("10" in pf) or ("12" in pf)
        txt = "%s %dx%d %s %s fps" % (info.get("codec_name") or "?", sw, sh, pf or "?", info.get("r_frame_rate") or "?")
    except Exception:
        pass
    _SEG_SRCINFO[src] = (sw, sh, ten, txt)
    return _SEG_SRCINFO[src]

def _seg_cmd(ff, pc, d, w, h, fps, vc, wm, hw, vkey):
    out = str(d / ("q_%05d.mp4" % pc["k"]))
    n = int(pc["n"])
    fit = ("scale=%d:%d:force_original_aspect_ratio=decrease,pad=%d:%d:(ow-iw)/2:(oh-ih)/2:black,setsar=1"
           % (w, h, w, h))
    inputs = []; fc = []
    if pc["t"] == "match":
        src = _export_src((pc.get("vk") or "").strip() or vkey)
        if not (src and os.path.exists(src)):
            return None, out, "source absente"
        ts0 = max(0.0, float(pc["ts0"])); dts = float(pc["dts"]) or (1.0 / fps)
        pre = max(0.0, ts0 - 1.0); fine = ts0 - pre
        span = n * dts + fine + 0.5
        sp = (1.0 / fps) / dts
        mode = hw if isinstance(hw, str) else ("hw" if hw else "sw")
        if mode == "gpu":
            # s63 : décodage + RÉDUCTION à la taille de sortie sur la PUCE GRAPHIQUE ; seules les images gardées
            # (24/s) et déjà réduites repassent en mémoire -> le processeur ne manipule plus d'images 4K.
            sw_, sh_, ten, _t = _seg_srcinfo(src)
            f_ = min(w / float(sw_), h / float(sh_))
            tw = max(2, int(sw_ * f_) // 2 * 2); th_ = max(2, int(sh_ * f_) // 2 * 2)
            inputs += ["-hwaccel", "videotoolbox", "-hwaccel_output_format", "videotoolbox_vld",
                       "-ss", "%.4f" % pre, "-t", "%.4f" % span, "-i", src]
            fc.append(("[0:v]trim=start=%.4f,setpts=(PTS-STARTPTS)*%.6f,fps=%d,scale_vt=w=%d:h=%d,hwdownload,format=%s,"
                       "pad=%d:%d:(ow-iw)/2:(oh-ih)/2:black,setsar=1%s,tpad=stop_mode=clone:stop_duration=3[b0]")
                      % (fine, sp, fps, tw, th_, ("p010le" if ten else "nv12"), w, h,
                         _zoom_vf(w, h, pc.get("z", 1), pc.get("px", 0), pc.get("py", 0))))
        else:
            inputs += (["-hwaccel", "videotoolbox"] if mode == "hw" else []) + ["-ss", "%.4f" % pre, "-t", "%.4f" % span, "-i", src]
            fc.append("[0:v]trim=start=%.4f,setpts=(PTS-STARTPTS)*%.6f,fps=%d,%s%s,tpad=stop_mode=clone:stop_duration=3[b0]"
                      % (fine, sp, fps, fit, _zoom_vf(w, h, pc.get("z", 1), pc.get("px", 0), pc.get("py", 0))))
        cur = "b0"; nin = 1
        if pc.get("ov"):
            lst, _ne = _seg_ov_list(d, int(pc["i0"]), n, fps, pc["k"])
            inputs += ["-f", "concat", "-safe", "0", "-i", str(lst)]
            # Horodatage EXACT : ffconcat arrondit au 1/25 s -> on recale chaque surcouche sur son image k/fps
            # (erreur < 1/2 image, donc l'arrondi retombe pile), puis -1 ms pour qu'elle soit prise dès l'image k.
            fc.append(("[%d:v]settb=AVTB,setpts=(round(T*%d)/%d-0.001)/TB,scale=%d:%d:flags=bilinear[o1];"
                       "[%s][o1]overlay=format=auto:eof_action=repeat[b1]") % (nin, fps, fps, w, h, cur))
            cur = "b1"; nin += 1
    elif pc["t"] == "still":
        # s64 : l'image du gel n'est traitée QU'UNE fois puis dupliquée (tpad) ; avant, elle était relue,
        # redimensionnée et recomposée pour chaque image (gels = 229 s cumulés sur le montage de 14 min).
        inputs += ["-framerate", str(fps), "-i", pc["file"]]
        fc.append("[0:v]%s%s[b0]" % (_SEG_COL, fit)); cur = "b0"; nin = 1
    else:
        inputs += ["-framerate", str(fps), "-start_number", str(int(pc["i0"])), "-i", str(d / "f%06d.jpg")]
        fc.append("[0:v]%s%s,tpad=stop_mode=clone:stop_duration=3[b0]" % (_SEG_COL, fit)); cur = "b0"; nin = 1
    if wm:
        th = max(48, int(h * 0.080))
        inputs += ["-loop", "1", "-i", wm]
        if os.path.basename(wm) == "_wm_ready.png":   # logo déjà mis à la bonne taille + transparence (une fois)
            fc.append("[%d:v]format=rgba[wm];[%s][wm]overlay=x=(W*0.022):y=(H-h-H*0.045)[bw]" % (nin, cur))
        else:
            fc.append("[%d:v]scale=-1:%d,format=rgba,colorchannelmixer=aa=0.78[wm];[%s][wm]overlay=x=(W*0.022):y=(H-h-H*0.045)[bw]"
                      % (nin, th, cur))
        cur = "bw"
    if pc["t"] == "still":
        fc.append("[%s]format=yuv420p,tpad=stop_mode=clone:stop=%d[v]" % (cur, n + int(fps)))
    else:
        fc.append("[%s]format=yuv420p[v]" % cur)
    cmd = [ff, "-nostdin", "-y"] + inputs + ["-filter_complex", ";".join(fc), "-map", "[v]"] + vc + \
          ["-r", str(fps), "-frames:v", str(n), "-an", "-progress", str(d / ("prog_%05d.txt" % pc["k"])),
           "-movflags", "+faststart", out]
    return cmd, out, ""

# s97 : images composées (JPEG = pleine échelle, matrice 601) converties comme la vidéo du match (bt709, échelle TV) :
# tous les morceaux collés ont les mêmes réglages -> pas de saut de couleur d'un lecteur à l'autre.
_SEG_COL = "scale=in_color_matrix=bt601:in_range=pc:out_color_matrix=bt709:out_range=tv,format=yuv420p,setparams=range=tv:colorspace=bt709:color_primaries=bt709:color_trc=bt709,"

def _seg_piece_run(ff, pc, d, w, h, fps, vc, wm, vkey):
    P = _SEG_PROG.get(str(d))
    if P is not None:
        P["running"][pc["k"]] = int(pc["n"])
    ok, e = _seg_piece_run1(ff, pc, d, w, h, fps, vc, wm, vkey)
    if P is not None:
        P["running"].pop(pc["k"], None)
        if ok:
            P["done"] += int(pc["n"]); P["ok"] += 1
    return ok, e

def _seg_piece_run1(ff, pc, d, w, h, fps, vc, wm, vkey):
    n = int(pc["n"]); exp = n / float(fps)
    last = ""
    modes = ["sw"]
    if pc["t"] == "match":
        modes = []
        if pc.get("gpu") and not _SEG_STATE["gpu_bad"]:
            modes.append("gpu")
        if not _SEG_STATE["hw_bad"]:
            modes.append("hw")
        modes.append("sw")
    for mode in modes:
        cmd, out, err = _seg_cmd(ff, pc, d, w, h, fps, vc, wm, mode, vkey)
        if not cmd:
            return False, err
        try:
            if os.path.exists(out): os.remove(out)
        except Exception: pass
        r = _run_cancelable(cmd, timeout=1800, watch=out, stall=_SEG_STALL[0])
        if _STOP_ALL:
            return False, "stop"
        if os.path.exists(out) and os.path.getsize(out) > 500 and _out_ok(out, exp):
            return True, ""
        last = (r.stderr.decode("utf-8", "ignore")[-400:] if getattr(r, "stderr", None) else "?")
        if mode == "gpu" and not _SEG_STATE["gpu_bad"]:
            _SEG_STATE["gpu_bad"] = True   # on n'insiste pas : les autres pièces passent direct au mode suivant
            print("rendu segments : réduction GPU refusée -> mode classique (%s)" % last[-160:].replace("\n", " "), flush=True)
        elif mode == "hw" and not _SEG_STATE["hw_bad"]:
            _SEG_STATE["hw_bad"] = True
    return False, last

def _seg_proxy_pause(stop):
    """Met en PAUSE le proxy d'aperçu (_seekI3, encodé en CPU) pendant le rendu, pour qu'il ne vole pas le
    processeur ; il reprend juste après (rien n'est perdu)."""
    try:
        subprocess.run(["pkill", "-STOP" if stop else "-CONT", "-f", "_seekI3.mp4.part"], capture_output=True, timeout=10)
    except Exception:
        pass

def _render_segments(d, vkey, w, h, fps, ext, nframes, segs):
    import time as _tm
    from concurrent.futures import ThreadPoolExecutor
    t0 = _tm.time()
    ff = _ffexe()
    pieces, nov = _seg_plan(d, segs, nframes)
    if not pieces:
        return None, "rien à rendre"
    for k, pc in enumerate(pieces):
        pc["k"] = k
    _SEG_PROG[str(d)] = {"total": int(nframes), "done": 0, "ok": 0, "n": len(pieces), "running": {}, "phase": "pieces"}
    if nov:
        _overlay_seq_prepare(d, nframes)   # les images sans dessin d'un bout de match = PNG transparent (lien dur)
    wm = _seg_wm(d)
    # s63 : logo mis à la bonne taille + transparence UNE fois (au lieu de le recalculer sur chaque image)
    if wm:
        try:
            import cv2 as _cv, numpy as _np
            _im = _cv.imread(wm, _cv.IMREAD_UNCHANGED)
            if _im is not None and _im.ndim == 3:
                if _im.shape[2] == 3:
                    _im = _np.dstack([_im, _np.full(_im.shape[:2], 255, _np.uint8)])
                _th = max(48, int(h * 0.080)); _tw = max(2, int(round(_im.shape[1] * _th / float(_im.shape[0]))))
                _im = _cv.resize(_im, (_tw, _th), interpolation=_cv.INTER_AREA)
                _im[:, :, 3] = (_im[:, :, 3].astype(_np.float32) * 0.78).astype(_np.uint8)
                _wr = str(d / "_wm_ready.png")
                if _cv.imwrite(_wr, _im):
                    wm = _wr
        except Exception:
            pass
    # s63 : son encodé EN PARALLÈLE des pièces (avant : pendant le collage, ~15-20 s de plus à la fin)
    audio = d / "audio.wav"; apre = d / "audio_pre.m4a"; _ath = None
    if audio.exists():
        import threading as _thr
        def _aenc():
            try:
                subprocess.run([ff, "-nostdin", "-y", "-i", str(audio), "-c:a", "aac", "-b:a", "192k", str(apre)],
                               capture_output=True, timeout=1800)
            except Exception:
                pass
        _ath = _thr.Thread(target=_aenc, daemon=True); _ath.start()
    # s63 : réduction GPU si la source est plus grande que la sortie (ex. 4K -> 1080p)
    _SEG_STATE["gpu_bad"] = False; _SEG_STATE["hw_bad"] = False
    _gpu_ok = _seg_has_scale_vt(ff)
    _srcs_txt = set()
    for pc in pieces:
        if pc["t"] != "match":
            continue
        try:
            _src = _export_src((pc.get("vk") or "").strip() or vkey)
            sw_, sh_, _ten, _txt = _seg_srcinfo(_src) if _src else (0, 0, False, "?")
            _srcs_txt.add(_txt)
            pc["gpu"] = bool(_gpu_ok and sw_ > 0 and sh_ > 0 and (sh_ > h * 1.1 or sw_ > w * 1.1))
        except Exception:
            pc["gpu"] = False
    nm = sum(1 for p in pieces if p["t"] == "match"); ns = sum(1 for p in pieces if p["t"] == "still")
    nq = len(pieces) - nm - ns
    print("rendu segments : %d pièces (match %d dont %d avec dessins, gels %d, suites %d), logo=%s" %
          (len(pieces), nm, sum(1 for p in pieces if p.get("ov")), ns, nq, "oui" if wm else "non"), flush=True)
    print("rendu segments : source %s · réduction GPU %s" % (" | ".join(sorted(_srcs_txt)) or "-",
          "oui" if any(p.get("gpu") for p in pieces) else ("non (filtre absent)" if not _gpu_ok else "non (inutile)")), flush=True)
    # encodeur : on le choisit sur la 1re pièce puis on le GARDE (pièces homogènes -> collage par copie)
    # test de l'encodeur sur une PETITE pièce (rapide), puis tout le reste en parallèle (les plus longues d'abord)
    _cands = [k for k in range(len(pieces)) if pieces[k]["n"] >= 12] or list(range(len(pieces)))
    k1 = min(_cands, key=lambda k: pieces[k]["n"])
    first = pieces[k1]
    order = [k1] + sorted([k for k in range(len(pieces)) if k != k1], key=lambda k: -pieces[k]["n"])
    vc = None; err = ""
    for cand in _SEG_ENCODERS:
        ok, err = _seg_piece_run(ff, first, d, w, h, fps, cand, wm, vkey)
        if ok:
            vc = cand; break
        if _STOP_ALL:
            return None, "stop"
    if vc is None:
        return None, "pièce 1 : " + (err or "?")
    globals()["_LAST_ENC"] = vc[1] + ("+wm" if wm else "")
    rest = [pieces[k] for k in order[1:]]
    fails = []; failed_pcs = []; _tt = {"match": 0.0, "still": 0.0, "seq": 0.0}
    _SEG_STALL[0] = 90
    def _job(pc):
        if _STOP_ALL:
            return
        _t0 = _tm.time()
        ok, e = _seg_piece_run(ff, pc, d, w, h, fps, vc, wm, vkey)
        _tt[pc["t"]] = _tt.get(pc["t"], 0.0) + (_tm.time() - _t0)
        if not ok:
            fails.append("pièce %d (%s) : %s" % (pc["k"], pc["t"], e)); failed_pcs.append(pc)
    nw = 4 if vc[1] == "h264_videotoolbox" else max(2, min(4, (os.cpu_count() or 4) // 2))
    with ThreadPoolExecutor(max_workers=nw) as ex:
        list(ex.map(_job, rest))
    if _STOP_ALL:
        return None, "stop"
    # s70d : quelques pièces ratées (ordinateur saturé, 4 en parallèle) ne font plus tout recommencer en mode lent :
    # on les REFAIT une par une, en mode classique, avec plus de patience. Échec seulement si elles ratent encore.
    if failed_pcs:
        print("rendu segments : %d pièce(s) ratée(s) -> reprise une par une" % len(failed_pcs), flush=True)
        _SEG_STATE["gpu_bad"] = True; _SEG_STATE["hw_bad"] = True; _SEG_STALL[0] = 240
        still = []
        for pc in failed_pcs:
            if _STOP_ALL:
                return None, "stop"
            ok, e = _seg_piece_run(ff, pc, d, w, h, fps, vc, wm, vkey)
            if not ok:
                still.append("pièce %d (%s) : %s" % (pc["k"], pc["t"], e))
        _SEG_STALL[0] = 90
        if still:
            return None, still[0][-400:]
        print("rendu segments : reprise OK (%d pièce(s) refaite(s))" % len(failed_pcs), flush=True)
    t1 = _tm.time()
    print("rendu segments : temps cumulés match %.0f s · gels %.0f s · suites %.0f s (%d en parallèle)%s" %
          (_tt.get("match", 0), _tt.get("still", 0), _tt.get("seq", 0), nw,
           " · GPU refusé" if _SEG_STATE["gpu_bad"] else ""), flush=True)
    lst = d / "segs.txt"
    with open(lst, "w", encoding="utf-8") as f:
        for pc in pieces:
            f.write("file '%s'\n" % os.path.abspath(str(d / ("q_%05d.mp4" % pc["k"]))).replace("'", "'\\''"))
    out = d / ("seg_out." + ext)
    dur = int(nframes) / float(fps)
    try: _SEG_PROG[str(d)]["phase"] = "collage"
    except Exception: pass
    if _ath is not None:
        _ath.join(timeout=600)
    cmd = [ff, "-nostdin", "-y", "-f", "concat", "-safe", "0", "-i", str(lst)]
    if apre.exists() and apre.stat().st_size > 1000 and _src_dur(str(apre)) > 0:
        cmd += ["-i", str(apre), "-map", "0:v", "-map", "1:a", "-c:v", "copy", "-c:a", "copy"]
    elif audio.exists():
        cmd += ["-i", str(audio), "-map", "0:v", "-map", "1:a", "-c:v", "copy", "-af", "apad", "-c:a", "aac", "-b:a", "192k"]
    else:
        cmd += ["-map", "0:v", "-c:v", "copy"]
    cmd += ["-t", "%.3f" % dur, "-movflags", "+faststart", str(out)]
    r = _run_cancelable(cmd, timeout=3600, watch=out, stall=90)
    if not _out_ok(out, dur):
        return None, "collage : " + ((r.stderr.decode("utf-8", "ignore")[-300:]) if getattr(r, "stderr", None) else "?")
    globals()["_LAST_WM"] = "on" if wm else "none"; globals()["_LAST_WMERR"] = ""
    try: _SEG_PROG[str(d)]["phase"] = "fini"
    except Exception: pass
    print("rendu segments : ✅ pièces %.1f s + collage %.1f s = %.1f s (%d images)" %
          (t1 - t0, _tm.time() - t1, _tm.time() - t0, int(nframes)), flush=True)
    return out, ""

@app.post("/render_seg_finish")
async def render_seg_finish(sid: str = Form(...), vkey: str = Form(""), w: int = Form(...), h: int = Form(...),
                            fps: int = Form(24), fmt: str = Form("mov"), nframes: int = Form(0), segs: str = Form("[]")):
    """s62 — assemblage RAPIDE par segments parallèles (voir _render_segments). En cas d'échec, la session
    est laissée intacte : l'app repart automatiquement sur l'ancien assemblage image par image."""
    safe, d = _sid_dir(sid)
    if not d or not d.exists():
        return JSONResponse({"ok": False, "error": "session inconnue"}, status_code=400)
    try:
        segments = json.loads(segs or "[]")
    except Exception as e:
        return JSONResponse({"ok": False, "error": "segments: " + str(e)}, status_code=400)
    ext = "mov" if (fmt or "mov") == "mov" else "mp4"
    _seg_proxy_pause(True)
    try:
        out, err = await asyncio.to_thread(_render_segments, d, vkey, int(w), int(h), int(fps), ext, int(nframes), segments)
    except Exception as e:
        out, err = None, "exception : " + str(e)
    finally:
        _seg_proxy_pause(False)
    if not out:
        print("rendu segments : ÉCHEC -> repli assemblage classique (%s)" % err, flush=True)
        return JSONResponse({"ok": False, "error": err or "échec"}, status_code=500)
    dest = REC / (safe + "." + ext)
    try:
        shutil.move(str(out), str(dest))
        shutil.rmtree(d, ignore_errors=True)
    except Exception:
        dest = out
    return {"ok": True, "url": "/rec/" + dest.name, "sv": SERVER_VERSION, "mode": "segments",
            "enc": globals().get("_LAST_ENC", "?"), "wm": globals().get("_LAST_WM", "?"),
            "wmerr": globals().get("_LAST_WMERR", "")}

@app.post("/render_progress")
def render_progress(sid: str = Form(...)):
    """s64 : avancement du rendu par segments (0..1) -> barre de progression de l'app."""
    try:
        safe, d = _sid_dir(sid)
        P = _SEG_PROG.get(str(d)) if d else None
        if not P:
            return {"ok": True, "phase": "attente", "frac": 0.0}
        done = P["done"]
        for k, n in list(P["running"].items()):
            try:
                with open(str(d / ("prog_%05d.txt" % k)), "rb") as f:
                    f.seek(0, 2); sz = f.tell(); f.seek(max(0, sz - 600)); txt = f.read().decode("utf-8", "ignore")
                m = re.findall(r"frame=(\d+)", txt)
                if m:
                    done += min(int(n), int(m[-1]))
            except Exception:
                pass
        return {"ok": True, "phase": P["phase"], "frac": min(1.0, done / float(max(1, P["total"]))),
                "pieces": P["ok"], "n": P["n"]}
    except Exception as e:
        return {"ok": False, "error": str(e)}

@app.post("/render_frame_multi")
async def render_frame_multi(sid: str = Form(...), idxs: str = Form(...), file: UploadFile = File(...)):
    """s62 — une image composée IDENTIQUE pour plusieurs positions (arrêt sur image, fond, texte figé) :
    envoyée UNE fois, puis liée en dur -> plus de milliers d'envois identiques, et le rendu par segments
    la reconnaît comme un gel tenu (encodé quasi gratuitement)."""
    safe, d = _sid_dir(sid)
    if not d or not d.exists():
        return JSONResponse({"ok": False, "error": "session inconnue"}, status_code=400)
    try:
        ids = [int(x) for x in json.loads(idxs or "[]")]
        data = await file.read()
        first = None
        for i in ids:
            p = d / ("f%06d.jpg" % i)
            try:
                if p.exists(): p.unlink()
            except Exception:
                pass
            if first is None:
                with open(p, "wb") as f:
                    f.write(data)
                first = p
            else:
                try:
                    os.link(str(first), str(p))
                except Exception:
                    with open(p, "wb") as f:
                        f.write(data)
    except Exception as e:
        return JSONResponse({"ok": False, "error": str(e)}, status_code=500)
    return {"ok": True, "n": len(ids)}

# si le moteur a été relancé pendant un rendu, le proxy d'aperçu ne doit pas rester en pause
try:
    _seg_proxy_pause(False)
except Exception:
    pass


@app.post("/render_finish")
async def render_finish(sid: str = Form(...), fps: int = Form(24), fmt: str = Form("mov"), nframes: int = Form(0)):
    safe, d = _sid_dir(sid)
    if not d or not d.exists():
        return JSONResponse({"ok": False, "error": "session inconnue"}, status_code=400)
    # CONTINUITÉ : combler tout trou 0..nframes-1 (sinon l'assembleur image2 s'arrête à la 1re manquante).
    if nframes and int(nframes) > 0:
        last = None
        holes = 0
        for i in range(int(nframes)):
            fp = d / ("f%06d.jpg" % i)
            if fp.exists():
                last = fp
            elif last is not None:
                try:
                    shutil.copy(str(last), str(fp)); holes += 1
                except Exception:
                    pass
        if holes:
            print("render_finish : %d image(s) comblée(s) sur %d." % (holes, int(nframes)), flush=True)
    ext = "mov" if (fmt or "mov") == "mov" else ("webm" if fmt == "webm" else "mp4")
    if ext == "webm":
        ext = "mp4"  # H.264 -> conteneur mp4 (webm exigerait vp9)
    # Y a-t-il des surcouches STOCKÉES (o*.png) -> mode ffmpeg-overlay (rapide). Sinon assemblage normal.
    ov_files = list(d.glob("o[0-9]*.png"))
    if ov_files:
        out, err = await asyncio.to_thread(_assemble_render_overlay, d, int(fps), ext, int(nframes))
        if not out:
            # REPLI SÛR : on compose les dessins au CPU (aucune perte de qualité), puis assemblage normal.
            try:
                await asyncio.to_thread(_composite_overlays_cv2, d, int(nframes))
            except Exception:
                pass
            out2, err2 = await asyncio.to_thread(_assemble_render, d, int(fps), ext)
            out = out2; err = "overlay KO (" + (err or "") + ") -> repli CPU: " + (err2 or "")
    else:
        out, err = await asyncio.to_thread(_assemble_render, d, int(fps), ext)
    if not out:
        return JSONResponse({"ok": False, "error": "ffmpeg: " + (err or "assemblage echoue")}, status_code=500)
    out = await asyncio.to_thread(_apply_watermark, d, out, ext)   # marque MatchLyz (si wm.png présent)
    # DIAG durée : audio.wav et sortie (pour vérifier une éventuelle troncature en fin de montage).
    _auddur = 0.0; _outdur = 0.0
    try:
        import wave as _wave
        _ap = d / "audio.wav"
        if _ap.exists():
            with _wave.open(str(_ap), "rb") as _w:
                _auddur = _w.getnframes() / float(_w.getframerate() or 1)
    except Exception:
        pass
    try:
        _outdur = (int(nframes) / float(fps)) if (nframes and fps) else 0.0
    except Exception:
        pass
    try:
        print("render_finish diag : nframes=%s fps=%s -> video=%.2fs · audio.wav=%.2fs" % (nframes, fps, _outdur, _auddur), flush=True)
    except Exception:
        pass
    dest = REC / (safe + "." + ext); ok_dest = False
    try:
        shutil.move(str(out), str(dest)); ok_dest = True
    except Exception:
        try:
            shutil.copy(str(out), str(dest)); ok_dest = True
        except Exception:
            dest = out; ok_dest = False
    if ok_dest:   # on ne nettoie le dossier de travail QUE si la sortie est bien copiée dans REC (servi par /rec)
        try:
            shutil.rmtree(d, ignore_errors=True)
        except Exception:
            pass
    return {"ok": True, "url": "/rec/" + dest.name, "sv": SERVER_VERSION, "enc": globals().get("_LAST_ENC", "?"), "wm": globals().get("_LAST_WM", "?"), "wmerr": globals().get("_LAST_WMERR", "")}

# ===================== MOTEUR TURBO : montage par SEGMENTS (pas image par image) =====================
# Idée : au lieu de matérialiser TOUTES les images en JPEG puis de tout ré-encoder (lent), on encode
# chaque « run » en UNE pièce -> un gel = 1 image TENUE (quasi gratuit), un bout de match = coupe DIRECTE
# depuis la source (un seul décodage), puis on COLLE les pièces (concat). Repli auto sur le moteur image
# par image si le moindre souci. Les images des gels viennent du navigateur (identiques à l'ancien rendu).
_TURBO_ENCODERS = [
    # Mode « temps réel » de l'encodeur Apple : le plus rapide. 8 Mb/s = identique à l'œil en 1080p sur
    # téléphone (réels Insta/TikTok), un peu plus rapide à encoder qu'à 12.
    ["-c:v", "h264_videotoolbox", "-b:v", "8M", "-realtime", "1", "-pix_fmt", "yuv420p"],
    # Repli si -realtime n'est pas reconnu par ce ffmpeg -> videotoolbox normal.
    ["-c:v", "h264_videotoolbox", "-b:v", "8M", "-pix_fmt", "yuv420p"],
    ["-c:v", "libx264", "-preset", "ultrafast", "-crf", "22", "-pix_fmt", "yuv420p"],
    ["-c:v", "libx264", "-preset", "veryfast", "-crf", "20", "-pix_fmt", "yuv420p"],
]

def _turbo_scale_vf(w, h):
    return ("scale=%d:%d:force_original_aspect_ratio=decrease,"
            "pad=%d:%d:(ow-iw)/2:(oh-ih)/2:black,setsar=1") % (w, h, w, h)

def _turbo_piece(ff, run, d, k, vc, vf, fps, vkey):
    """Encode UNE pièce (.mp4 H.264) pour un run. Renvoie (chemin, nframes) ou (None, err)."""
    n = int(round(float(run.get("dur", 0.0)) * fps))
    if n <= 0:
        return None, "run vide"
    out = str(d / ("p_%05d.mp4" % k))
    try:
        if os.path.exists(out):
            os.remove(out)
    except Exception:
        pass
    typ = run.get("type")
    if typ == "still":
        img = d / ("s_%s.jpg" % str(run.get("img", "")))
        if not img.exists():
            return None, "image de gel absente (%s)" % run.get("img")
        cmd = [ff, "-y", "-loop", "1", "-t", ("%.4f" % (n / float(fps) + 0.05)),
               "-i", str(img), "-vf", vf] + vc + \
              ["-r", str(fps), "-frames:v", str(n), "-an", out]
    else:  # match : coupe directe depuis la source
        _vk = (str(run.get("vk") or "")).strip() or vkey
        src = _export_src(_vk)
        if not (src and os.path.exists(src)):
            return None, "source match absente (%s)" % _vk
        ts0 = float(run.get("ts0", 0.0))
        _tail = ["-ss", ("%.4f" % max(0.0, ts0)), "-i", src,
                 "-t", ("%.4f" % (n / float(fps) + 0.20)),
                 "-vf", (vf + (",fps=%d" % fps))] + vc + \
                ["-r", str(fps), "-frames:v", str(n), "-vsync", "cfr", "-an", out]
        # DÉCODAGE GPU (VideoToolbox) de la source HEVC 4K : c'est l'étape la plus lente du turbo.
        # Repli automatique sur décodage CPU plus bas si le GPU échoue.
        cmd = [ff, "-y", "-hwaccel", "videotoolbox"] + _tail
        try:
            p = subprocess.run(cmd, capture_output=True, timeout=240)
        except Exception:
            p = None
        if not (os.path.exists(out) and os.path.getsize(out) > 0):
            cmd = [ff, "-y"] + _tail   # repli : décodage logiciel
            try:
                p = subprocess.run(cmd, capture_output=True, timeout=240)
            except Exception as e:
                return None, str(e)
        if os.path.exists(out) and os.path.getsize(out) > 0:
            return out, n
        return None, (p.stderr.decode("utf-8", "ignore")[-300:] if (p and p.stderr) else "pièce vide")
    try:
        p = subprocess.run(cmd, capture_output=True, timeout=240)
    except Exception as e:
        return None, str(e)
    if os.path.exists(out) and os.path.getsize(out) > 0:
        return out, n
    return None, (p.stderr.decode("utf-8", "ignore")[-300:] if p.stderr else "pièce vide")

def _turbo_piece_any(run, d, k, vf, fps, vkey):
    """Encode UNE pièce. On VERROUILLE l'encodeur choisi (1re pièce réussie) pour TOUTE la session -> toutes
    les pièces sont homogènes -> le collage final se fait en COPIE directe (instantané). Repli GPU Apple -> CPU."""
    ff = _ffexe()
    encfile = d / "enc.idx"
    forced = None
    try:
        if encfile.exists():
            forced = int(encfile.read_text().strip())
    except Exception:
        forced = None
    order = list(range(len(_TURBO_ENCODERS)))
    idxs = [forced] if (forced is not None and 0 <= forced < len(_TURBO_ENCODERS)) else order
    err = ""
    for i in idxs:
        vc = _TURBO_ENCODERS[i]
        pth, info = _turbo_piece(ff, run, d, k, vc, vf, fps, vkey)
        if pth:
            globals()["_LAST_ENC"] = vc[1]
            if forced is None:
                try:
                    encfile.write_text(str(i))
                except Exception:
                    pass
            return pth, info
        err = info or err
    # l'encodeur verrouillé a échoué sur cette pièce -> dernier recours : essayer les autres
    if forced is not None:
        for i in order:
            if i == forced:
                continue
            vc = _TURBO_ENCODERS[i]
            pth, info = _turbo_piece(ff, run, d, k, vc, vf, fps, vkey)
            if pth:
                globals()["_LAST_ENC"] = vc[1]
                return pth, info
            err = info or err
    return None, err

def _turbo_concat(d, fps, ext, total_n=0):
    """Colle les pièces p_*.mp4 (dans l'ordre) + audio. concat -c copy puis repli ré-encodé."""
    ff = _ffexe()
    _dur = (float(total_n) / float(fps)) if (total_n and fps) else 0.0
    import glob as _glob
    pieces = sorted(_glob.glob(str(d / "p_*.mp4")))
    if not pieces:
        return None, "aucune pièce"
    audio = d / "audio.wav"
    have_audio = audio.exists()
    lst = d / "concat.txt"
    try:
        with open(lst, "w", encoding="utf-8") as f:
            for p in pieces:
                f.write("file '%s'\n" % os.path.abspath(p).replace("\\", "/"))
    except Exception as e:
        return None, "liste concat: " + str(e)
    out = d / ("turbo_out." + ext)
    for mode in ("copy", "reencode"):
        try:
            if out.exists():
                out.unlink()
        except Exception:
            pass
        cmd = [ff, "-y", "-f", "concat", "-safe", "0", "-i", str(lst)]
        if have_audio:
            cmd += ["-i", str(audio)]
        if mode == "copy":
            cmd += ["-c:v", "copy"]
        else:
            cmd += ["-c:v", "libx264", "-preset", "veryfast", "-crf", "20", "-pix_fmt", "yuv420p", "-r", str(fps)]
        if have_audio:
            cmd += ["-af", "apad", "-c:a", "aac", "-b:a", "192k"] + ([] if _dur > 0 else ["-shortest"])
        if _dur > 0:
            cmd += ["-t", ("%.3f" % _dur)]
        cmd += ["-movflags", "+faststart", str(out)]
        try:
            _run_cancelable(cmd, timeout=36000, watch=out)
        except Exception as e:
            return None, str(e)
        if _out_ok(out, _dur):
            return out, ""
    return None, "concat échoué"

@app.post("/render_turbo_piece")
async def render_turbo_piece(sid: str = Form(...), k: int = Form(...), run: str = Form(...),
                             vkey: str = Form(""), w: int = Form(...), h: int = Form(...),
                             fps: int = Form(24)):
    """Construit UNE pièce (un run). Appelé en boucle par le navigateur (progression + Stop possibles)."""
    safe, d = _sid_dir(sid)
    if not d or not d.exists():
        return JSONResponse({"ok": False, "error": "session inconnue"}, status_code=400)
    try:
        import json as _json
        r = _json.loads(run or "{}")
    except Exception as e:
        return JSONResponse({"ok": False, "error": "run: " + str(e)}, status_code=400)
    vf = _turbo_scale_vf(int(w), int(h))
    pth, info = await asyncio.to_thread(_turbo_piece_any, r, d, int(k), vf, int(fps), vkey)
    if not pth:
        return JSONResponse({"ok": False, "error": info or "pièce échouée"}, status_code=500)
    return {"ok": True, "enc": globals().get("_LAST_ENC", "?")}

@app.post("/render_turbo_finish")
async def render_turbo_finish(sid: str = Form(...), fps: int = Form(24), fmt: str = Form("mov"), nframes: int = Form(0)):
    """Colle toutes les pièces déjà construites + audio -> vidéo finale."""
    safe, d = _sid_dir(sid)
    if not d or not d.exists():
        return JSONResponse({"ok": False, "error": "session inconnue"}, status_code=400)
    ext = "mov" if (fmt or "mov") == "mov" else "mp4"
    out, err = await asyncio.to_thread(_turbo_concat, d, int(fps), ext, int(nframes))
    if not out:
        return JSONResponse({"ok": False, "error": err or "assemblage échoué"}, status_code=500)
    out = await asyncio.to_thread(_apply_watermark, d, out, ext)   # marque MatchLyz (si wm.png présent)
    dest = REC / (safe + "." + ext)
    ok_dest = False
    try:
        shutil.move(str(out), str(dest)); ok_dest = True
    except Exception:
        try:
            shutil.copy(str(out), str(dest)); ok_dest = True
        except Exception:
            dest = out; ok_dest = False
    if ok_dest:
        try:
            shutil.rmtree(d, ignore_errors=True)
        except Exception:
            pass
    return {"ok": True, "url": "/rec/" + dest.name, "sv": SERVER_VERSION,
            "enc": globals().get("_LAST_ENC", "?"), "wm": globals().get("_LAST_WM", "?"),
            "wmerr": globals().get("_LAST_WMERR", ""), "nframes": int(nframes)}

def _render_turbo_build(d, vkey, w, h, fps, ext, runs):
    """Construit la vidéo par pièces + concat. Renvoie (chemin_sortie, err, nframes_total)."""
    ff = _ffexe()
    vf = _turbo_scale_vf(w, h)
    audio = d / "audio.wav"
    have_audio = audio.exists()
    # Choix de l'encodeur : on tente la 1re pièce avec chaque encodeur jusqu'à ce qu'un marche,
    # puis on garde CE MÊME encodeur pour toutes les pièces (concat -c copy exige des pièces homogènes).
    chosen = None
    err = ""
    for vc in _TURBO_ENCODERS:
        p0, info0 = _turbo_piece(ff, runs[0], d, 0, vc, vf, fps, vkey)
        if p0:
            chosen = vc
            break
        err = info0 or err
    if chosen is None:
        return None, ("aucun encodeur: " + (err or "?")), 0
    globals()["_LAST_ENC"] = chosen[1]
    pieces = [str(d / "p_00000.mp4")]
    total_n = int(round(float(runs[0].get("dur", 0.0)) * fps))
    for k in range(1, len(runs)):
        pth, info = _turbo_piece(ff, runs[k], d, k, chosen, vf, fps, vkey)
        if not pth:
            return None, ("pièce %d: %s" % (k, info)), 0
        pieces.append(pth)
        total_n += int(round(float(runs[k].get("dur", 0.0)) * fps))
    # liste de concat
    lst = d / "concat.txt"
    try:
        with open(lst, "w", encoding="utf-8") as f:
            for p in pieces:
                f.write("file '%s'\n" % os.path.abspath(p).replace("\\", "/"))
    except Exception as e:
        return None, "liste concat: " + str(e), 0
    out = d / ("turbo_out." + ext)
    # 1) concat SANS ré-encodage (rapide) + mux audio
    cmd = [ff, "-y", "-f", "concat", "-safe", "0", "-i", str(lst)]
    if have_audio:
        cmd += ["-i", str(audio)]
    cmd += ["-c:v", "copy"]
    _tdur = (float(total_n) / float(fps)) if (total_n > 0 and fps) else 0.0
    if have_audio:
        # s60 : -shortest seulement si la durée n'est pas connue (avec apad il pouvait figer ffmpeg).
        cmd += ["-af", "apad", "-c:a", "aac", "-b:a", "192k"] + ([] if _tdur > 0 else ["-shortest"])
    if total_n > 0:
        cmd += ["-t", ("%.3f" % (float(total_n) / float(fps)))]
    cmd += ["-movflags", "+faststart", str(out)]
    ok = False
    try:
        p = _run_cancelable(cmd, timeout=36000, watch=out)
        ok = _out_ok(out, _tdur)
        if not ok:
            err = (p.stderr.decode("utf-8", "ignore")[-300:] if p.stderr else "")
    except Exception as e:
        err = str(e)
    # 2) repli : concat AVEC ré-encodage (au cas où -c copy refuse selon l'encodeur)
    if not ok:
        try:
            if out.exists():
                out.unlink()
        except Exception:
            pass
        cmd = [ff, "-y", "-f", "concat", "-safe", "0", "-i", str(lst)]
        if have_audio:
            cmd += ["-i", str(audio)]
        cmd += chosen + ["-r", str(fps)]
        if have_audio:
            cmd += ["-af", "apad", "-c:a", "aac", "-b:a", "192k"] + ([] if _tdur > 0 else ["-shortest"])
        if total_n > 0:
            cmd += ["-t", ("%.3f" % (float(total_n) / float(fps)))]
        cmd += ["-movflags", "+faststart", str(out)]
        try:
            p = _run_cancelable(cmd, timeout=36000, watch=out)
            ok = _out_ok(out, _tdur)
            if not ok:
                err = (p.stderr.decode("utf-8", "ignore")[-300:] if p.stderr else err)
        except Exception as e:
            err = str(e)
    if not ok:
        return None, ("assemblage turbo: " + (err or "?")), 0
    # nettoyage des pièces (on garde la sortie)
    for p in pieces:
        try:
            os.remove(p)
        except Exception:
            pass
    return out, "", total_n

@app.post("/render_still")
async def render_still(sid: str = Form(...), img: str = Form(...), file: UploadFile = File(...)):
    """Stocke UNE image de gel (réutilisée par plusieurs runs). id = hachage contenu côté navigateur."""
    safe, d = _sid_dir(sid)
    if not d or not d.exists():
        return JSONResponse({"ok": False, "error": "session inconnue"}, status_code=400)
    dst = d / ("s_%s.jpg" % str(img))
    try:
        data = await file.read()
        with open(dst, "wb") as f:
            f.write(data)
    except Exception as e:
        return JSONResponse({"ok": False, "error": str(e)}, status_code=500)
    return {"ok": True}

@app.post("/register_local")
def register_local(vkey: str = Form(...), path: str = Form(...)):
    """MÉTHODE LIVETAG : au lieu de COPIER la vidéo dans le cache, on enregistre le CHEMIN du fichier
    d'origine (sur le Mac ou un disque externe). Le moteur lit alors directement l'original -> AUCUNE copie,
    aucun espace disque pris en double. Si le fichier a été déplacé/supprimé, on répond need_file."""
    try:
        p = (path or "").strip()
        if not p or not os.path.exists(p):
            return JSONResponse({"ok": False, "error": "fichier introuvable", "need_file": True}, status_code=404)
        if not _is_real_video(p):
            return JSONResponse({"ok": False, "error": "fichier vidéo illisible"}, status_code=400)
        VKEYS[vkey] = p   # lecture directe de l'original (référence, pas de copie)
        try:
            print("Référence directe (LiveTag) :", vkey, "->", p, flush=True)
        except Exception:
            pass
        return {"ok": True, "path": p}
    except Exception as e:
        return JSONResponse({"ok": False, "error": str(e)}, status_code=500)

@app.post("/render_turbo")
async def render_turbo(sid: str = Form(...), vkey: str = Form(""),
                       w: int = Form(...), h: int = Form(...),
                       fps: int = Form(24), fmt: str = Form("mov"),
                       runs: str = Form(...)):
    """Assemblage TURBO par pièces (gel = image tenue, match = coupe directe) puis concat."""
    safe, d = _sid_dir(sid)
    if not d or not d.exists():
        return JSONResponse({"ok": False, "error": "session inconnue"}, status_code=400)
    try:
        import json as _json
        runlist = _json.loads(runs or "[]")
    except Exception as e:
        return JSONResponse({"ok": False, "error": "runs: " + str(e)}, status_code=400)
    if not runlist:
        return JSONResponse({"ok": False, "error": "aucun run"}, status_code=400)
    ext = "mov" if (fmt or "mov") == "mov" else ("mp4" if fmt in ("webm", "mp4") else "mp4")
    out, err, total_n = await asyncio.to_thread(_render_turbo_build, d, vkey, int(w), int(h), int(fps), ext, runlist)
    if not out:
        return JSONResponse({"ok": False, "error": err or "turbo échoué"}, status_code=500)
    dest = REC / (safe + "." + ext)
    ok_dest = False
    try:
        shutil.move(str(out), str(dest)); ok_dest = True
    except Exception:
        try:
            shutil.copy(str(out), str(dest)); ok_dest = True
        except Exception:
            dest = out; ok_dest = False
    if ok_dest:
        try:
            shutil.rmtree(d, ignore_errors=True)
        except Exception:
            pass
    return {"ok": True, "url": "/rec/" + dest.name, "sv": SERVER_VERSION,
            "enc": globals().get("_LAST_ENC", "?"), "nframes": total_n}

# ===================== MOTEUR RAPIDE (façon LiveTag) : décodage NATIF côté serveur =====================
def _ensure_timeline_mp4(vpath):
    """MP4 H.264 PROPRE qui PRÉSERVE la timeline d'origine (les pauses du direct deviennent des images
    tenues) -> à la fois seekable de façon fiable ET aligné en temps avec le montage. Construit UNE fois.
    On N'UTILISE PAS +genpts (qui SUPPRIME les pauses et raccourcit la vidéo, ex. 2843s -> 1790s) ; le
    filtre fps tient la dernière image pendant les trous, ce qui conserve la durée réelle."""
    try:
        low = (vpath or "").lower()
        if not (low.endswith(".webm") or low.endswith(".mkv")):
            return vpath  # déjà un MP4/MOV lisible
        out = os.path.splitext(vpath)[0] + "_tl.mp4"
        if os.path.exists(out) and os.path.getsize(out) > 0 and _mp4_ok(out):
            return out
        try:
            import imageio_ffmpeg
            ff = imageio_ffmpeg.get_ffmpeg_exe()
        except Exception:
            ff = "ffmpeg"
        import subprocess
        part = out + ".part"
        cmd = [ff, "-y", "-err_detect", "ignore_err", "-i", vpath,
               "-vf", "fps=30", "-c:v", "libx264", "-preset", "veryfast", "-crf", "20",
               "-pix_fmt", "yuv420p", "-g", "30", "-keyint_min", "30",
               "-an", "-movflags", "+faststart", part]
        print("Export : création MP4 timeline-préservée (seekable) :", os.path.basename(vpath), flush=True)
        r = subprocess.run(cmd, capture_output=True)
        if r.returncode == 0 and _mp4_ok(part):
            try:
                os.replace(part, out)
            except Exception:
                pass
            if os.path.exists(out):
                print("  -> OK timeline :", os.path.basename(out), flush=True)
                return out
        try:
            if os.path.exists(part):
                os.remove(part)
        except Exception:
            pass
        print("  -> échec timeline (on garde l'original) :", (r.stderr[-300:] if r.stderr else b""), flush=True)
    except Exception as e:
        print("ensure_timeline err:", e, flush=True)
    return vpath

def _original_vid(vkey):
    """Fichier vidéo D'ORIGINE (webm/mkv/mp4/mov), PAS un dérivé (_seekc / _seekI). C'est lui qui a la
    MÊME timeline que le montage (le ré-encodage CFR supprime les pauses du direct -> durée différente)."""
    p = _resolve_vid(vkey)
    if not p:
        return None
    b = os.path.basename(p)
    if "_seekc" in b or "_seekI" in b:
        base = os.path.splitext(p)[0]
        for suf in ("_seekc_seekI", "_seekI", "_seekc"):
            if base.endswith(suf):
                base = base[:-len(suf)]
                break
        for ext in (".webm", ".mkv", ".mp4", ".mov"):
            cand = base + ext
            if os.path.exists(cand):
                return cand
    return p

def _export_src(vkey):
    """Source pour l'extraction native. On prend EXACTEMENT le fichier que le navigateur joue via /vid
    (all-intra _seekI.mp4 > _seekc.mp4 > source) : même timeline que le montage ET seekable rapidement
    partout (H.264, images-clés régulières, faststart). Rien à ré-encoder au moment de l'export."""
    p = _resolve_vid(vkey)
    if not (p and os.path.exists(p)):
        return None
    fast = FAST_INTRA.get(vkey)
    if isinstance(fast, str) and os.path.exists(fast):
        return fast
    cand = _intra_existing(p)
    if cand:
        return cand
    s = _fast_source_for(p)
    if s and os.path.exists(s):
        return s
    return p

@app.post("/cut_clip")
def cut_clip(vkey: str = Form(...), t0: float = Form(...), t1: float = Form(...),
             name: str = Form("clip"), fmt: str = Form("mp4"), voice: UploadFile = File(None)):
    """Découpe le segment [t0,t1] de la vidéo source -> MP4 téléchargeable.
    - SANS voix jointe : on garde le SON ORIGINAL de la vidéo.
    - AVEC voix jointe (clip commenté) : on COUPE le son original et on ne garde QUE la voix,
      calée au début du clip (comme à la lecture). Ré-encodage H.264/AAC, découpage précis à l'image."""
    import tempfile, time as _time
    src = _resolve_vid(vkey)
    if not (src and os.path.exists(src)):
        src = _export_src(vkey)
    if not (src and os.path.exists(src)):
        return JSONResponse({"ok": False, "error": "source video absente (importe-la d'abord)"}, status_code=400)
    ff = _ffexe()
    dur = max(0.1, float(t1) - float(t0))
    safe = (re.sub(r'[^A-Za-z0-9_.-]+', '_', (name or 'clip')).strip('_') or 'clip')[:60]
    _ext = "mov" if str(fmt).lower() == "mov" else "mp4"
    out = os.path.join(tempfile.gettempdir(), "matchlyz_cut_%d.%s" % (int(_time.time() * 1000), _ext))
    # Voix éventuelle -> fichier temporaire
    vpath = None
    if voice is not None:
        try:
            data = voice.file.read()
            if data:
                vpath = os.path.join(tempfile.gettempdir(), "matchlyz_voice_%d.webm" % int(_time.time() * 1000))
                with open(vpath, "wb") as _vf:
                    _vf.write(data)
        except Exception:
            vpath = None
    # SEEK « grossier puis précis » pour ÉVITER le début noir : on saute vite à ~1 s AVANT t0 (-ss avant -i,
    # sur une image-clé), puis on avance précisément jusqu'à t0 (-ss après -i). Le décodeur est alors « chaud »
    # dès la 1re image -> plus d'image noire au départ, et la coupe reste calée à l'image près.
    _t0 = max(0.0, float(t0))
    _pre = max(0.0, _t0 - 1.0)        # point d'entrée rapide (image-clé la plus proche avant)
    _fine = _t0 - _pre                # ajustement précis restant
    bt709 = ["-color_primaries", "bt709", "-color_trc", "bt709", "-colorspace", "bt709"]
    if vpath:
        # Vidéo (sans son original) + voix (à partir de 0 = début du clip), bornée à la durée du clip.
        cmd = [ff, "-y", "-ss", ("%.4f" % _pre), "-i", src, "-i", vpath,
               "-ss", ("%.4f" % _fine), "-t", ("%.4f" % dur), "-map", "0:v:0", "-map", "1:a:0",
               "-c:v", "libx264", "-preset", "veryfast", "-crf", "20", "-pix_fmt", "yuv420p"] + bt709 + [
               "-c:a", "aac", "-b:a", "160k", "-movflags", "+faststart", out]
    else:
        cmd = [ff, "-y", "-ss", ("%.4f" % _pre), "-i", src,
               "-ss", ("%.4f" % _fine), "-t", ("%.4f" % dur),
               "-c:v", "libx264", "-preset", "veryfast", "-crf", "20", "-pix_fmt", "yuv420p"] + bt709 + [
               "-c:a", "aac", "-b:a", "160k", "-movflags", "+faststart", out]
    try:
        pr = _run_cancelable(cmd, timeout=36000)
    except Exception as e:
        return JSONResponse({"ok": False, "error": str(e)}, status_code=500)
    finally:
        if vpath:
            try: os.remove(vpath)
            except Exception: pass
    if not (os.path.exists(out) and os.path.getsize(out) > 0):
        err = pr.stderr.decode("utf-8", "ignore")[-400:] if (pr and pr.stderr) else "echec ffmpeg"
        return JSONResponse({"ok": False, "error": err}, status_code=500)
    return FileResponse(out, media_type=("video/quicktime" if _ext == "mov" else "video/mp4"),
                        filename=safe + "." + _ext, headers={"Cache-Control": "no-store"})

@app.post("/render_match")
def render_match(sid: str = Form(...), vkey: str = Form(...),
                 w: int = Form(...), h: int = Form(...), segs: str = Form(...)):
    """Extrait NATIVEMENT (ffmpeg) les images du match pour des SEGMENTS contigus, mises à l'échelle
    'contain' (letterbox) en w×h -> images de base f%06d.jpg. Aucune image seekée côté navigateur."""
    safe, d = _sid_dir(sid)
    if not d or not d.exists():
        return JSONResponse({"ok": False, "error": "session inconnue"}, status_code=400)
    try:
        import json as _json
        segments = _json.loads(segs or "[]")
    except Exception as e:
        return JSONResponse({"ok": False, "error": "segments: " + str(e)}, status_code=400)
    ff = _ffexe()
    vf_scale = ("scale=%d:%d:force_original_aspect_ratio=decrease,"
                "pad=%d:%d:(ow-iw)/2:(oh-ih)/2:black") % (w, h, w, h)
    made = 0
    want = 0
    shorts = []
    last_err = ""
    for seg in segments:
        if _STOP_ALL:   # Stop pressé -> on arrête net l'extraction
            return JSONResponse({"ok": False, "cancelled": True, "made": made}, status_code=200)
        try:
            i0 = int(seg["i0"]); count = int(seg["count"])
            want += count
            # Source PAR SEGMENT : "vk" fourni (vidéo importée) sinon la vidéo du match (vkey global).
            _vk = (str(seg.get("vk") or "")).strip() or vkey
            src = _export_src(_vk)
            if not (src and os.path.exists(src)):
                last_err = "source video absente (" + str(_vk) + ")"; continue
            ts0 = float(seg["ts0"]); dts = float(seg["dts"]) or (1.0 / 24.0)
            rate = 1.0 / dts if dts > 0 else 24.0
            tmp = str(d / ("m_%d_%%06d.jpg" % i0))
            vf = ("fps=%.6f," % rate) + vf_scale + _zoom_vf(w, h, seg.get("z", 1), seg.get("px", 0), seg.get("py", 0))
            # Fenêtre bornée par le TEMPS (pas par un nombre d'images) : plus robuste sur les zones à
            # timing irrégulier des WebM du direct. -ss AVANT -i (ffmpeg 6) = rapide ET précis.
            seg_dur = (count / rate) + 0.20 if rate > 0 else 1.0
            # DÉCODAGE GPU (VideoToolbox) : accélère fortement le HEVC 4K iPhone. Repli AUTOMATIQUE sans
            # hwaccel si l'accélération matérielle échoue (certains conteneurs) -> on ne perd jamais le rendu.
            # SEEK « grossier puis précis » (comme cut_clip) pour ÉVITER L'IMAGE NOIRE sur l'original non
            # ré-encodé : on saute vite à une image-clé ~1 s AVANT (-ss avant -i), puis on avance précisément
            # jusqu'à ts0 (-ss après -i) -> décodeur chaud dès la 1re image, frame exacte. Plus besoin du
            # proxy all-intra : le montage lit l'original directement (logique LiveTag).
            _pre = max(0.0, ts0 - 1.0); _fine = ts0 - _pre
            base_out = ["-ss", ("%.4f" % _fine), "-t", ("%.4f" % seg_dur), "-vf", vf, "-q:v", "2", tmp]
            cmd_hw = [ff, "-y", "-hwaccel", "videotoolbox", "-fflags", "+genpts",
                      "-ss", ("%.4f" % _pre), "-i", src] + base_out
            cmd_sw = [ff, "-y", "-fflags", "+genpts",
                      "-ss", ("%.4f" % _pre), "-i", src] + base_out
            pr = _run_cancelable(cmd_hw)
            # si le GPU n'a rien produit (et qu'on n'a pas été stoppé), on retente en CPU
            if (pr.returncode != 0) and (not _STOP_ALL):
                _probe = d / ("m_%d_000001.jpg" % i0)
                if not _probe.exists():
                    pr = _run_cancelable(cmd_sw)
            if pr.returncode != 0 and pr.stderr:
                last_err = pr.stderr.decode("utf-8", "ignore")[-500:]
            got = 0
            for k in range(count):
                srcf = d / ("m_%d_%06d.jpg" % (i0, k + 1))
                if srcf.exists():
                    try:
                        os.replace(str(srcf), str(d / ("f%06d.jpg" % (i0 + k))))
                        made += 1; got += 1
                    except Exception:
                        pass
            # REPLI (zones à références cassées du WebM du direct : ffmpeg cale au seek direct) :
            # on RÉ-ENCODE juste ce petit bout en MP4 propre (décodage LINÉAIRE tolérant, quelques s),
            # puis on en extrait les images AVEC le mouvement. Bien plus rapide que refaire au navigateur.
            if got == 0:
                PAD = 2.0
                clip = str(d / ("clip_%d.mp4" % i0))
                cs = max(0.0, ts0 - PAD); off = ts0 - cs
                cc = [ff, "-y", "-fflags", "+genpts", "-err_detect", "ignore_err",
                      "-ss", ("%.4f" % cs), "-i", src, "-t", ("%.4f" % (off + seg_dur + 0.4)),
                      "-an", "-c:v", "libx264", "-preset", "veryfast", "-crf", "20",
                      "-pix_fmt", "yuv420p", "-vsync", "cfr", "-r", "30", clip]
                try:
                    subprocess.run(cc, capture_output=True, timeout=36000)
                except Exception:
                    pass
                if os.path.exists(clip) and os.path.getsize(clip) > 0:
                    c2 = [ff, "-y", "-ss", ("%.4f" % off), "-i", clip, "-t", ("%.4f" % seg_dur),
                          "-vf", vf, "-q:v", "2", tmp]
                    try:
                        subprocess.run(c2, capture_output=True, timeout=36000)
                    except Exception:
                        pass
                    for k in range(count):
                        srcf = d / ("m_%d_%06d.jpg" % (i0, k + 1))
                        if srcf.exists():
                            try:
                                os.replace(str(srcf), str(d / ("f%06d.jpg" % (i0 + k)))); made += 1; got += 1
                            except Exception:
                                pass
                    try:
                        os.remove(clip)
                    except Exception:
                        pass
                # dernier recours : une image maintenue (au moins la bonne, pas une d'avant)
                if got == 0:
                    one = str(d / ("one_%d.jpg" % i0))
                    try:
                        subprocess.run([ff, "-y", "-fflags", "+genpts", "-err_detect", "ignore_err",
                                        "-ss", ("%.4f" % max(0.0, ts0)), "-i", src, "-frames:v", "1",
                                        "-vf", vf_scale, "-q:v", "2", one], capture_output=True, timeout=36000)
                    except Exception:
                        pass
                    if os.path.exists(one):
                        for k in range(count):
                            try:
                                shutil.copy(one, str(d / ("f%06d.jpg" % (i0 + k)))); made += 1; got += 1
                            except Exception:
                                pass
                        try:
                            os.remove(one)
                        except Exception:
                            pass
            # CONTINUITÉ : combler tout trou en dupliquant l'image PRÉCÉDENTE (globale, y compris i0-1)
            for k in range(count):
                fp = d / ("f%06d.jpg" % (i0 + k))
                if not fp.exists():
                    prev = d / ("f%06d.jpg" % (i0 + k - 1))
                    if prev.exists():
                        try:
                            shutil.copy(str(prev), str(fp))
                        except Exception:
                            pass
            if got < count and len(shorts) < 12:
                shorts.append({"i0": i0, "count": count, "got": got, "ts0": round(ts0, 2)})
        except Exception as e:
            last_err = str(e)
            continue
    if made == 0:
        return JSONResponse({"ok": False, "made": 0, "want": want,
                             "error": "extraction native vide — source=" + os.path.basename(src or "?") +
                             " · " + (last_err or "(pas de détail ffmpeg)")}, status_code=500)
    return {"ok": True, "made": made, "want": want, "shorts": shorts,
            "src": os.path.basename(src or ""), "dur": round(_src_dur(src), 1),
            "err": (last_err[-200:] if last_err else "")}

@app.post("/render_overlay")
def render_overlay(sid: str = Form(...), idx: int = Form(...), file: UploadFile = File(...)):
    """Compose une surcouche transparente (dessins/télestration, déjà en coordonnées de sortie)
    par-dessus l'image de base f{idx}.jpg produite par /render_match ou /render_frame.
    SYNCHRONE volontairement : FastAPI l'exécute dans son pool de threads -> plusieurs surcouches
    s'appliquent EN PARALLÈLE (OpenCV libère le GIL), au lieu de se bloquer sur la boucle asyncio."""
    safe, d = _sid_dir(sid)
    if not d or not d.exists():
        return JSONResponse({"ok": False, "error": "session inconnue"}, status_code=400)
    try:
        import numpy as np, cv2
        data = file.file.read()
        ov = cv2.imdecode(np.frombuffer(data, np.uint8), cv2.IMREAD_UNCHANGED)
        if ov is None:
            return {"ok": False, "error": "overlay illisible"}
        base_p = d / ("f%06d.jpg" % int(idx))
        base = cv2.imread(str(base_p)) if base_p.exists() else None
        if base is None:
            H2 = ov.shape[0]; W2 = ov.shape[1]
            base = np.zeros((H2, W2, 3), np.uint8)
        if ov.shape[0] != base.shape[0] or ov.shape[1] != base.shape[1]:
            ov = cv2.resize(ov, (base.shape[1], base.shape[0]))
        if ov.ndim == 3 and ov.shape[2] == 4:
            a = ov[:, :, 3:4].astype(np.float32) / 255.0
            fg = ov[:, :, :3].astype(np.float32)
            out = fg * a + base.astype(np.float32) * (1.0 - a)
            out = out.astype(np.uint8)
        else:
            out = base
        cv2.imwrite(str(base_p), out, [int(cv2.IMWRITE_JPEG_QUALITY), 90])
    except Exception as e:
        return JSONResponse({"ok": False, "error": str(e)}, status_code=500)
    return {"ok": True}

@app.post("/render_overlay_multi")
def render_overlay_multi(sid: str = Form(...), idxs: str = Form(...), file: UploadFile = File(...)):
    """Applique UNE surcouche (dessin) transparente à PLUSIEURS images de base d'un coup.
    Sert à la déduplication : un dessin statique (flèche/zone/texte fixe) est identique sur
    des dizaines/centaines d'images -> on ne l'encode/envoie qu'UNE fois puis on le composite
    sur toute la plage côté serveur. Bien plus rapide que un POST par image."""
    safe, d = _sid_dir(sid)
    if not d or not d.exists():
        return JSONResponse({"ok": False, "error": "session inconnue"}, status_code=400)
    try:
        import numpy as np, cv2, json as _json
        data = file.file.read()
        ov = cv2.imdecode(np.frombuffer(data, np.uint8), cv2.IMREAD_UNCHANGED)
        if ov is None:
            return {"ok": False, "error": "overlay illisible"}
        try:
            ids = _json.loads(idxs or "[]")
        except Exception:
            ids = []
        n = 0
        for _idx in ids:
            try:
                base_p = d / ("f%06d.jpg" % int(_idx))
                if not base_p.exists():
                    continue
                base = cv2.imread(str(base_p))
                if base is None:
                    continue
                o = ov
                if o.shape[0] != base.shape[0] or o.shape[1] != base.shape[1]:
                    o = cv2.resize(o, (base.shape[1], base.shape[0]))
                if o.ndim == 3 and o.shape[2] == 4:
                    a = o[:, :, 3:4].astype(np.float32) / 255.0
                    fg = o[:, :, :3].astype(np.float32)
                    out = (fg * a + base.astype(np.float32) * (1.0 - a)).astype(np.uint8)
                else:
                    out = base
                cv2.imwrite(str(base_p), out, [int(cv2.IMWRITE_JPEG_QUALITY), 90])
                n += 1
            except Exception:
                continue
        return {"ok": True, "n": n}
    except Exception as e:
        return JSONResponse({"ok": False, "error": str(e)}, status_code=500)

@app.post("/render_overlay_store")
def render_overlay_store(sid: str = Form(...), idxs: str = Form(...), file: UploadFile = File(...)):
    """OPTIMISATION LOURDE : au lieu de composer chaque dessin sur l'image (OpenCV, une par une),
    on STOCKE simplement la surcouche PNG sous o{idx}.png. La composition sera faite EN UNE SEULE
    PASSE par ffmpeg à l'assemblage final (filtre overlay), bien plus rapide. Un même dessin partagé
    par plusieurs images (dessin statique) est écrit une fois puis lié en dur (instantané)."""
    safe, d = _sid_dir(sid)
    if not d or not d.exists():
        return JSONResponse({"ok": False, "error": "session inconnue"}, status_code=400)
    try:
        import json as _json
        data = file.file.read()
        ids = _json.loads(idxs or "[]")
        first = None
        for _idx in ids:
            p = d / ("o%06d.png" % int(_idx))
            try:
                if p.exists():
                    p.unlink()
            except Exception:
                pass
            if first is None:
                with open(p, "wb") as f:
                    f.write(data)
                first = p
            else:
                try:
                    os.link(str(first), str(p))   # lien dur = instantané, aucun espace disque
                except Exception:
                    with open(p, "wb") as f:
                        f.write(data)
        return {"ok": True}
    except Exception as e:
        return JSONResponse({"ok": False, "error": str(e)}, status_code=500)

@app.post("/autocal")
@_ai_exclusive
def autocal(vkey: str = Form(...), t: float = Form(0.0), minp: int = Form(15)):
    """Calibration AUTOMATIQUE best-effort : détecte la pelouse (masque vert), en extrait
    le quadrilatère du terrain et le met en correspondance avec le rectangle 105x68.
    Marche bien en vue large / caméra tactique ; renvoie ok:false en plan serré
    (l'app bascule alors sur la calibration manuelle guidée)."""
    vp = VKEYS.get(vkey)
    if not vp or not os.path.exists(vp):
        return JSONResponse({"error": "video_absente", "need_file": True}, status_code=409)
    try:
        import cv2, numpy as np
        cap = cv2.VideoCapture(vp); fps = cap.get(cv2.CAP_PROP_FPS) or 25.0
        W = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH) or 0); H = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT) or 0)
        cap.set(cv2.CAP_PROP_POS_MSEC, t * 1000.0); ok, im = cap.read(); cap.release()
        if not ok or im is None:
            return {"ok": False, "reason": "frame"}
        H0, W0 = im.shape[:2]
        # PnLCalib (fort) en priorité, sinon repli YOLO-pose. Pas de repli "pelouse".
        ai = field_pts(im, minp)
        if ai and len(ai) >= 4:
            return {"ok": True, "method": "ai",
                    "pts": [{"f": p["f"], "i": p["i"]} for p in ai], "n": len(ai), "w": W0, "h": H0}
        return {"ok": False, "reason": "ai_insufficient"}
    except Exception as e:
        return JSONResponse({"error": str(e)}, status_code=500)

@app.post("/autocal_img")
@_ai_exclusive
async def autocal_img(file: UploadFile = File(...), minp: int = Form(15)):
    """Calibration AUTOMATIQUE sur une IMAGE fournie (ARRÊT SUR IMAGE) : PnLCalib (fort) + suppression
    du bleu, exactement comme /autocal mais sur l'image envoyée directement (pas besoin de la vidéo sur
    le serveur). Renvoie les points {f,i} normalisés (repère 105x68 -> image), ou ok:false si insuffisant."""
    try:
        import cv2, numpy as np
        data = await file.read()
        im = cv2.imdecode(np.frombuffer(data, np.uint8), cv2.IMREAD_COLOR)
        if im is None:
            return {"ok": False, "reason": "image"}
        H0, W0 = im.shape[:2]
        ai = field_pts(im, minp)
        if ai and len(ai) >= 4:
            return {"ok": True, "method": "ai",
                    "pts": [{"f": p["f"], "i": p["i"]} for p in ai], "n": len(ai), "w": W0, "h": H0}
        return {"ok": False, "reason": "ai_insufficient"}
    except Exception as e:
        return JSONResponse({"error": str(e)}, status_code=500)

@app.post("/snap_manual")
def snap_manual(vkey: str = Form(...), t: float = Form(0.0), corners: str = Form(...)):
    """RECALAGE LIGNES d'un mappage MANUEL : prend les 4 coins du terrain (normalisés 0..1,
    ordre (0,0)(105,0)(105,68)(0,68)) posés à la main et les colle aux lignes blanches réelles
    de l'image a l'instant t. Rend au manuel la précision du calibrage auto (terrain 105x68 exact,
    lignes alignées). Renvoie les coins affines (normalisés) + residu px, ou ok:false si pas de lignes."""
    vp = VKEYS.get(vkey)
    if not vp or not os.path.exists(vp):
        return JSONResponse({"error": "video_absente", "need_file": True}, status_code=409)
    try:
        import cv2, numpy as np, json as _json
        cs = _json.loads(corners)
        if not isinstance(cs, list) or len(cs) < 4:
            return {"ok": False, "reason": "corners"}
        cap = cv2.VideoCapture(vp)
        cap.set(cv2.CAP_PROP_POS_MSEC, max(0.0, t) * 1000.0)
        ok, im = cap.read(); cap.release()
        if not ok or im is None:
            return {"ok": False, "reason": "frame"}
        H0, W0 = im.shape[:2]
        Ws = 1280 if W0 > 1280 else W0   # 1280 (au lieu de 960) : capte les lignes fines lointaines (Veo grand-angle)
        Hs = int(round(H0 * Ws / float(W0)))
        small = cv2.resize(im, (Ws, Hs)) if Ws != W0 else im
        dt = _white_dt(small)
        if dt is None:
            return {"ok": False, "reason": "no_lines"}   # aucune ligne blanche détectée -> on garde le manuel
        cpx = [[float(cs[k][0]) * Ws, float(cs[k][1]) * Hs] for k in range(4)]
        # 1) recalage rigide (glisse/pivote/zoome sur les lignes) puis 2) affinage ICP (perspective).
        snapped, res = line_snap(dt, cpx)
        if snapped is None:
            snapped = cpx
        refined, r2 = line_refine(dt, snapped, iters=6)
        fin = refined if (refined is not None and r2 is not None) else snapped
        rr = r2 if (refined is not None and r2 is not None) else res
        if not _quad_ok(fin, Ws, Hs):
            return {"ok": False, "reason": "degenere"}
        ni = [[round(fin[k][0] / Ws, 4), round(fin[k][1] / Hs, 4)] for k in range(4)]
        return {"ok": True, "corners": ni, "res": (round(float(rr), 2) if rr is not None else None)}
    except Exception as e:
        return JSONResponse({"error": str(e)}, status_code=500)

@app.post("/snap_manual_img")
async def snap_manual_img(file: UploadFile = File(...), corners: str = Form(...)):
    """RECALAGE LIGNES sur une IMAGE fournie (arrêt sur image) : mêmes calcul et précision que
    /snap_manual, mais sur une image envoyée directement (pas besoin de la vidéo sur le serveur).
    Reçoit l'image figée + 4 coins terrain normalisés -> renvoie les coins collés aux lignes blanches."""
    try:
        import cv2, numpy as np, json as _json
        cs = _json.loads(corners)
        if not isinstance(cs, list) or len(cs) < 4:
            return {"ok": False, "reason": "corners"}
        data = await file.read()
        arr = np.frombuffer(data, np.uint8)
        im = cv2.imdecode(arr, cv2.IMREAD_COLOR)
        if im is None:
            return {"ok": False, "reason": "image"}
        H0, W0 = im.shape[:2]
        Ws = 1280 if W0 > 1280 else W0   # 1280 (au lieu de 960) : capte les lignes fines lointaines (Veo grand-angle)
        Hs = int(round(H0 * Ws / float(W0)))
        small = cv2.resize(im, (Ws, Hs)) if Ws != W0 else im
        dt = _white_dt(small)
        if dt is None:
            return {"ok": False, "reason": "no_lines"}
        cpx = [[float(cs[k][0]) * Ws, float(cs[k][1]) * Hs] for k in range(4)]
        snapped, res = line_snap(dt, cpx)
        if snapped is None:
            snapped = cpx
        refined, r2 = line_refine(dt, snapped, iters=6)
        fin = refined if (refined is not None and r2 is not None) else snapped
        rr = r2 if (refined is not None and r2 is not None) else res
        if not _quad_ok(fin, Ws, Hs):
            return {"ok": False, "reason": "degenere"}
        ni = [[round(fin[k][0] / Ws, 4), round(fin[k][1] / Hs, 4)] for k in range(4)]
        return {"ok": True, "corners": ni, "res": (round(float(rr), 2) if rr is not None else None)}
    except Exception as e:
        return JSONResponse({"error": str(e)}, status_code=500)

@app.get("/preview_frame")
def preview_frame(vkey: str, t: float = 0.0, w: int = 0, h: int = 0):
    """APERÇU MONTAGE : extrait UNE SEULE image à l'instant t (ffmpeg, décodage GPU) et la renvoie en JPEG.
    Un canvas ne sait pas dessiner une vidéo HEVC -> on lui fournit une image déjà décodée. Instantané,
    aucun proxy à construire. Utilisé seulement pour l'aperçu ; ne touche NI la calibration NI la source."""
    import tempfile
    vp = _resolve_vid(vkey) or VKEYS.get(vkey)
    if not (vp and os.path.exists(vp)):
        return JSONResponse({"error": "video_absente", "need_file": True}, status_code=409)
    ff = _ffexe()
    out = os.path.join(tempfile.gettempdir(), "mlzpv_%s.jpg" % uuid.uuid4().hex)
    vf = ("scale=%d:%d:force_original_aspect_ratio=decrease" % (int(w), int(h))) if (w and h) else "scale=1280:-2"
    pre = [ff, "-y", "-hwaccel", "videotoolbox", "-ss", ("%.3f" % max(0.0, float(t))), "-i", vp,
           "-frames:v", "1", "-vf", vf, "-q:v", "3", out]
    try:
        _run_cancelable(pre, timeout=60)
    except Exception:
        pass
    if not (os.path.exists(out) and os.path.getsize(out) > 0):
        sw = [ff, "-y", "-ss", ("%.3f" % max(0.0, float(t))), "-i", vp,
              "-frames:v", "1", "-vf", vf, "-q:v", "3", out]
        try:
            _run_cancelable(sw, timeout=60)
        except Exception:
            pass
    if not (os.path.exists(out) and os.path.getsize(out) > 0):
        return JSONResponse({"error": "frame"}, status_code=500)
    return FileResponse(out, media_type="image/jpeg", headers={"Cache-Control": "no-store"})

@app.get("/clip_audio")
def clip_audio(vkey: str, t0: float = 0.0, dur: float = 0.0):
    """Extrait SEULEMENT le segment audio [t0, t0+dur] de la source (WAV). Évite de décoder toute la piste
    son du match (45 min) pour un clip de 10 s -> génération du montage bien plus rapide. Si la source n'a
    pas d'audio, renvoie 204 (l'app ignore)."""
    import tempfile
    vp = _resolve_vid(vkey) or VKEYS.get(vkey)
    if not (vp and os.path.exists(vp)):
        return JSONResponse({"error": "video_absente"}, status_code=409)
    ff = _ffexe()
    out = os.path.join(tempfile.gettempdir(), "mlzaud_%s.wav" % uuid.uuid4().hex)
    d = max(0.05, float(dur)) if dur else 600.0
    cmd = [ff, "-y", "-ss", ("%.3f" % max(0.0, float(t0))), "-i", vp, "-t", ("%.3f" % d),
           "-vn", "-ac", "2", "-ar", "44100", "-f", "wav", out]
    try:
        _run_cancelable(cmd, timeout=120)
    except Exception:
        pass
    if not (os.path.exists(out) and os.path.getsize(out) > 1024):
        return PlainTextResponse("", status_code=204)
    return FileResponse(out, media_type="audio/wav", headers={"Cache-Control": "no-store"})

@app.post("/calibrate_clip")
@_ai_exclusive
def calibrate_clip(vkey: str = Form(...), t0: float = Form(0.0), t1: float = Form(0.0),
                   step: float = Form(0.6), minp: int = Form(15)):
    """Calibration IA sur TOUT le clip : échantillonne des images régulièrement et
    détecte les points-clés du terrain à chaque fois -> liste de points-clés (t, pts).
    La calibration suit ainsi les mouvements de caméra du début à la fin."""
    vp = VKEYS.get(vkey)
    if not vp or not os.path.exists(vp):
        return JSONResponse({"error": "video_absente", "need_file": True}, status_code=409)
    if get_field_model() is None:
        return {"keyframes": [], "n": 0, "reason": "model"}
    try:
        import cv2
        cap = cv2.VideoCapture(vp); fps = cap.get(cv2.CAP_PROP_FPS) or 25.0
        total = int(cap.get(cv2.CAP_PROP_FRAME_COUNT) or 0); dur = (total / fps) if fps else 0
        a = max(0.0, t0); b = t1 if (t1 and t1 > 0) else dur
        if b <= a: b = dur
        st = max(step, (b - a) / 80.0)  # borne ~80 échantillons max
        out = []; tt = a
        while tt <= b + 1e-3:
            cap.set(cv2.CAP_PROP_POS_MSEC, tt * 1000.0)
            ok, im = cap.read()
            if ok and im is not None:
                pts = field_pts(im, minp)
                if pts and len(pts) >= 4:
                    out.append({"t": round(tt, 2),
                                "pts": [{"f": p["f"], "i": p["i"]} for p in pts], "n": len(pts)})
            tt += st
        cap.release()
        return {"keyframes": out, "n": len(out), "dur": round(dur, 2)}
    except Exception as e:
        return JSONResponse({"error": str(e)}, status_code=500)

@app.post("/ai_debug")
@_ai_exclusive
def ai_debug(vkey: str = Form(...), t: float = Form(0.0)):
    """Diagnostic : renvoie les points-clés BRUTS détectés par le modèle (idx, conf, position)."""
    vp = VKEYS.get(vkey)
    if not vp or not os.path.exists(vp):
        return JSONResponse({"error": "video_absente"}, status_code=409)
    m = get_field_model()
    if m is None:
        return {"error": "model_absent"}
    try:
        import cv2, numpy as np
        cap = cv2.VideoCapture(vp); cap.set(cv2.CAP_PROP_POS_MSEC, t * 1000.0)
        ok, im = cap.read(); cap.release()
        if not ok:
            return {"error": "frame"}
        H, W = im.shape[:2]
        _kw = dict(conf=0.15, imgsz=getattr(m, "_imgsz", 1280), verbose=False)
        if not getattr(m, "_coreml", False):
            _kw["device"] = pick_device()
        with _INFER_LOCK:
            r = m.predict(im, **_kw)[0]; _gpu_sync()
        kp = getattr(r, "keypoints", None)
        if kp is None or kp.xy is None or len(kp.xy) == 0:
            return {"instances": 0}
        xy = kp.xy.cpu().numpy(); cf = kp.conf.cpu().numpy() if getattr(kp, "conf", None) is not None else None
        inst = []
        for i in range(xy.shape[0]):
            pts = []
            for k in range(xy.shape[1]):
                c = float(cf[i][k]) if cf is not None else 1.0
                pts.append({"i": k, "c": round(c, 2),
                            "x": round(float(xy[i][k][0]) / W, 3), "y": round(float(xy[i][k][1]) / H, 3)})
            inst.append({"n_conf04": sum(1 for p in pts if p["c"] >= 0.4),
                         "n_conf02": sum(1 for p in pts if p["c"] >= 0.2),
                         "pts": pts})
        return {"instances": xy.shape[0], "kpt": xy.shape[1], "data": inst}
    except Exception as e:
        return {"error": str(e)}

def _aph(H, x, y):
    d = (H[2][0] * x + H[2][1] * y + H[2][2]) or 1e-9
    return ((H[0][0] * x + H[0][1] * y + H[0][2]) / d,
            (H[1][0] * x + H[1][1] * y + H[1][2]) / d)

@app.post("/propagate_calib")
def propagate_calib(vkey: str = Form(...), t0: float = Form(0.0), t1: float = Form(0.0),
                    seed_t: float = Form(0.0), hf2i: str = Form(""), step: float = Form(0.3),
                    seeds: str = Form(""), snap: int = Form(1), from_t: float = Form(0.0)):
    """Propage UN calibrage manuel (homographie Hf2i au temps seed_t) sur tout le clip,
    en suivant le mouvement de caméra par flux optique. -> calibrage quasi parfait par frame
    sans dépendre du modèle de points-clés."""
    vp = VKEYS.get(vkey)
    if not vp or not os.path.exists(vp):
        return JSONResponse({"error": "video_absente", "need_file": True}, status_code=409)
    try:
        import cv2, numpy as np, json as _j
        H0 = None
        if hf2i:
            try: H0 = np.array(_j.loads(hf2i), dtype="float64").reshape(3, 3)
            except Exception: H0 = None
        cap = cv2.VideoCapture(vp); fps = cap.get(cv2.CAP_PROP_FPS) or 25.0
        total = int(cap.get(cv2.CAP_PROP_FRAME_COUNT) or 0); dur = (total / fps) if fps else 0
        a = max(0.0, t0); b = t1 if (t1 and t1 > 0) else dur
        if b <= a: b = dur
        # PROPAGATION PARTIELLE : si from_t est fourni, on ne suit la caméra et ne recalcule QUE
        # [from_t -> fin]. Le début (déjà calibré) n'est pas retouché -> beaucoup plus rapide.
        if from_t and from_t > a + 0.02:
            a = float(from_t)
            print("  propagation PARTIELLE depuis %.1fs" % a, flush=True)
        cap.set(cv2.CAP_PROP_POS_MSEC, a * 1000.0)
        ok, frame = cap.read()
        if not ok: return {"keyframes": [], "n": 0}
        Hh, Ww = frame.shape[:2]
        sc = 1920.0 / Ww if Ww > 1920 else 1.0   # suivi caméra à plus haute résolution = plus précis
        Ws, Hs = int(Ww * sc), int(Hh * sc)
        def small_gray(f):
            g = cv2.cvtColor(f, cv2.COLOR_BGR2GRAY)
            return cv2.resize(g, (Ws, Hs)) if sc != 1.0 else g
        lk = dict(winSize=(21, 21), maxLevel=4,
                  criteria=(cv2.TERM_CRITERIA_EPS | cv2.TERM_CRITERIA_COUNT, 30, 0.01))
        _sub = (cv2.TERM_CRITERIA_EPS | cv2.TERM_CRITERIA_COUNT, 20, 0.03)
        def feats(g):
            # plus de points + qualité plus permissive = couverture dense (herbe, ombres, structures),
            # même quand on ne voit pas les lignes -> suivi caméra plus robuste.
            f = cv2.goodFeaturesToTrack(g, maxCorners=3000, qualityLevel=0.006, minDistance=6, blockSize=7)
            if f is not None:
                try: cv2.cornerSubPix(g, f, (5, 5), (-1, -1), _sub)
                except Exception: pass
            return f
        prev = small_gray(frame)
        p0 = feats(prev)
        Hcum = np.eye(3); times = [a]; cums = [Hcum.copy()]; mot = [0.0]
        cn = np.array([[[0, 0], [Ws, 0], [Ws, Hs], [0, Hs]]], dtype="float32")
        fi = 0
        while True:
            ok, frame = cap.read()
            if not ok: break
            fi += 1; t = a + fi / fps
            if t > b + 1e-3: break
            cur = small_gray(frame)
            Hstep = np.eye(3); mstep = 0.0
            if p0 is not None and len(p0) >= 8:
                p1, st1, _ = cv2.calcOpticalFlowPyrLK(prev, cur, p0, None, **lk)
                # COHÉRENCE AVANT/ARRIÈRE : on retrace p1 vers l'image précédente ; on ne garde que les
                # points qui reviennent à leur position d'origine (<1 px) -> élimine joueurs en mouvement,
                # reflets, points instables. C'est ce qui rend le suivi caméra précis et sans dérive.
                if p1 is not None:
                    p0r, st0, _ = cv2.calcOpticalFlowPyrLK(cur, prev, p1, None, **lk)
                    fb = np.abs(p0 - p0r).reshape(-1, 2).max(axis=1)
                    good = (st1.flatten() == 1) & (st0.flatten() == 1) & (fb < 1.0)
                    gp = p0[good]; gc = p1[good]
                    if len(gp) >= 12:
                        mstep = float(np.median(np.linalg.norm(gc - gp, axis=1)))
                        # VERROU CAMÉRA IMMOBILE : si le déplacement médian est minuscule (< 0,45 px), on
                        # FORCE l'identité -> AUCUN cumul de bruit, le terrain ne bouge pas du tout quand
                        # la caméra ne bouge pas. (Un vrai pan/zoom est bien plus grand, donc préservé.)
                        if mstep >= 0.45:
                            Hs2, inl = cv2.findHomography(gp, gc, cv2.RANSAC, 2.0, maxIters=4000, confidence=0.999)
                            if Hs2 is not None:
                                pr = cv2.perspectiveTransform(cn, Hs2.astype("float32"))[0]
                                # Un PAS image->image doit être PETIT (une caméra ne saute pas). On rejette
                                # tout pas > 4% de l'image -> plus de dérive/sauts qui envoient le terrain
                                # n'importe où. (Un vrai pan reste bien en dessous, image par image.)
                                if float(np.linalg.norm(pr - cn[0], axis=1).max()) < 0.04 * max(Ws, Hs):
                                    Hstep = Hs2
            Hcum = Hstep @ Hcum
            times.append(t); cums.append(Hcum.copy()); mot.append(mstep)
            # RE-DÉTECTION À CHAQUE IMAGE : des points neufs et denses à chaque pas -> l'estimation
            # image→image est la plus précise possible, donc la dérive cumulée reste minimale.
            p0 = feats(cur)
            prev = cur
        cap.release()
        corners_f = [(0, 0), (105, 0), (105, 68), (0, 68)]
        # GRAINES = tes calibrages manuels (1 ou plusieurs). Chaque graine devient une ANCRE locale :
        # pour chaque image, on propage depuis la graine la PLUS PROCHE -> tes corrections sont prises
        # en compte localement, pas écrasées.
        seed_list = []
        try:
            if seeds:
                for s in _j.loads(seeds):
                    Hm = np.array(s["hf2i"], dtype="float64").reshape(3, 3); st = float(s["t"])
                    seed_list.append((st, Hm))
        except Exception:
            seed_list = []
        if not seed_list and H0 is not None:
            seed_list = [(seed_t, H0)]
        # PROPAGATION PARTIELLE : on ne garde que les graines DANS la plage recalculée [a-0.6, b+0.6]
        # (l'ancre à from_t sert de départ ; les graines d'avant ne concernent pas cette portion).
        seed_list = [(st, Hm) for (st, Hm) in seed_list if (a - 0.6) <= st <= (b + 0.6)]
        if not seed_list:
            return JSONResponse({"error": "aucune graine de calibrage"}, status_code=400)
        seeds_px = []  # (t, idx, corners_px(1,4,2), inv_cum)
        for (st, Hm) in seed_list:
            spx = np.array([[[_aph(Hm, fx, fy)[0] * Ws, _aph(Hm, fx, fy)[1] * Hs] for (fx, fy) in corners_f]], dtype="float32")
            sidx = min(range(len(times)), key=lambda i: abs(times[i] - st))
            seeds_px.append((st, sidx, spx, np.linalg.inv(cums[sidx])))
        # ÉMISSION ADAPTATIVE : dense quand la caméra bouge, RARE quand elle est statique.
        MOT_STEP = 9.0; MIN_DT = 0.12; MAX_DT = 1.6   # + dense en mouvement -> terrain qui suit + vite la caméra
        emit_idx = [0]; acc = 0.0; last_t = times[0]
        for i in range(1, len(times)):
            acc += mot[i]; dtt = times[i] - last_t
            if dtt < MIN_DT: continue
            if acc >= MOT_STEP or dtt >= MAX_DT:
                emit_idx.append(i); last_t = times[i]; acc = 0.0
        if emit_idx[-1] != len(times) - 1: emit_idx.append(len(times) - 1)
        for (_st, _sidx, _spx, _sinv) in seeds_px:
            if _sidx not in emit_idx: emit_idx.append(_sidx)
        emit_idx = sorted(set(emit_idx))
        seeds_sorted = sorted(seeds_px, key=lambda s: s[0])
        def prop_corners(seed, i):
            st_, sidx_, spx_, sinv_ = seed
            cc = cv2.perspectiveTransform(spx_, (cums[i] @ sinv_).astype("float32"))[0]
            return np.array([[float(cc[k][0]), float(cc[k][1])] for k in range(4)], dtype="float64")
        # RECALAGE LIGNES pendant la propagation : on recolle le terrain sur les VRAIES lignes blanches
        # à chaque image émise (comme le mappage manuel) -> corrige la dérive du flux optique, le terrain
        # RESTE EN PLACE. Accepté SEULEMENT si fiable (petit résidu) pour ne jamais introduire de saut.
        _snapcap = cv2.VideoCapture(vp) if snap else None
        _snap_ok = 0
        out = []; prev_cp = None
        for i in emit_idx:
            t = times[i]
            # ancres encadrantes : la dernière avant t (lo) et la première après t (hi)
            lo = None; hi = None
            for s in seeds_sorted:
                if s[0] <= t + 1e-6 and (lo is None or s[0] > lo[0]): lo = s
                if s[0] >= t - 1e-6 and (hi is None or s[0] < hi[0]): hi = s
            if lo and hi and lo is not hi and hi[0] > lo[0]:
                gap = hi[0] - lo[0]
                r = (t - lo[0]) / gap
                if gap <= 2.0:
                    # ANCRES RAPPROCHÉES (méthode LiveTag) : entre deux calages manuels proches, on
                    # INTERPOLE EN LIGNE DROITE tes positions de coins -> transition PARFAITEMENT LISSE,
                    # sans le moindre saut du flux optique. Passe exactement par chaque ancre.
                    A = lo[2][0]; B = hi[2][0]
                    cp = A * (1 - r) + B * r
                else:
                    # ancres éloignées : on suit la caméra (flux optique) et on répartit la dérive.
                    A = prop_corners(lo, i); B = prop_corners(hi, i)
                    cp = A * (1 - r) + B * r
            else:
                cp = prop_corners(lo or hi, i)
            corners_px = [[float(cp[k][0]), float(cp[k][1])] for k in range(4)]
            dnear = min(abs(t - s[0]) for s in seeds_sorted)
            near_seed = dnear < 0.18
            # recalage lignes (hors des images-ancres manuelles, qui sont déjà la vérité)
            if _snapcap is not None and not near_seed:
                try:
                    _snapcap.set(cv2.CAP_PROP_POS_MSEC, t * 1000.0)
                    _okf, _fr = _snapcap.read()
                    if _okf and _fr is not None:
                        _sm = cv2.resize(_fr, (Ws, Hs)) if _fr.shape[1] != Ws else _fr
                        _dt = _white_dt(_sm)
                        if _dt is not None:
                            _snp, _res = line_snap(_dt, corners_px)
                            # On n'accepte le recalage QUE si c'est un PETIT ajustement (raffinement),
                            # jamais une relocalisation : sinon le terrain « saute » sur une mauvaise ligne.
                            if _snp is not None and _res is not None and _res <= 3.0 and _quad_ok(_snp, Ws, Hs):
                                try:   # AFFINAGE PERSPECTIF (ICP) : colle toutes les lignes du modèle au pixel près
                                    _rc, _rr = line_refine(_dt, _snp, iters=12)
                                    if _rc is not None and _rr is not None and _rr <= _res + 0.3 and _quad_ok(_rc, Ws, Hs): _snp = _rc; _res = _rr
                                except Exception: pass
                                _mv = max(((_snp[k][0] - corners_px[k][0]) ** 2 + (_snp[k][1] - corners_px[k][1]) ** 2) ** 0.5 for k in range(4))
                                if _mv < 0.05 * max(Ws, Hs):
                                    corners_px = [[float(_snp[k][0]), float(_snp[k][1])] for k in range(4)]
                                    _snap_ok += 1
                except Exception:
                    pass
            # ANTI-GLISSEMENT EN STATIQUE : si le terrain n'a quasiment pas bougé depuis l'image-clé
            # précédente (≤ 8 px), on le FIGE à l'identique -> plus de tremblement/glissement quand la
            # caméra est immobile. (N'affecte pas les vrais déplacements, bien plus grands.)
            if prev_cp is not None and not near_seed:
                md = max(((corners_px[k][0] - prev_cp[k][0]) ** 2 + (corners_px[k][1] - prev_cp[k][1]) ** 2) ** 0.5 for k in range(4))
                if md < 8.0: corners_px = [list(c) for c in prev_cp]
            prev_cp = [list(c) for c in corners_px]
            # CONFIANCE HONNÊTE : proximité d'une ancre manuelle (proche d'un calage à la main = fiable).
            conf = round(max(0.3, 1.0 - 0.30 * dnear), 2)
            ni = [[corners_px[k][0] / Ws, corners_px[k][1] / Hs] for k in range(4)]
            pts = [{"f": list(corners_f[k]), "i": [round(ni[k][0], 4), round(ni[k][1], 4)]} for k in range(4)]
            # ok=True partout : on NE flague PLUS automatiquement des images « à corriger ». Seules tes
            # ancres manuelles s'affichent comme repères ; tu corriges visuellement où TU vois un écart.
            out.append({"t": round(t, 2), "pts": pts, "conf": conf,
                        "ok": True, "kind": ("anchor" if near_seed else "prop")})
        if _snapcap is not None:
            _snapcap.release()
            print("  propagation : recalage lignes appliqué sur %d/%d images émises" % (_snap_ok, len(emit_idx)), flush=True)
        return {"keyframes": out, "n": len(out)}
    except Exception as e:
        return JSONResponse({"error": str(e)}, status_code=500)

@app.get("/pnl_test")
@_ai_exclusive
def pnl_test(t: float = 2.0):
    """Test inférence PnLCalib sur une vidéo en cache (1re trouvée)."""
    import glob
    vids = sorted(glob.glob(str(VID / "*.mp4")) + glob.glob(str(VID / "*.mov")))
    if not vids: return {"error": "aucune vidéo en cache"}
    try:
        import cv2
        cap = cv2.VideoCapture(vids[0]); cap.set(cv2.CAP_PROP_POS_MSEC, t * 1000.0)
        ok, im = cap.read(); cap.release()
        if not ok: return {"error": "frame"}
        pts = pnl_field_pts(im)
        return {"video": os.path.basename(vids[0]), "ok": bool(pts),
                "pts": pts if pts else None}
    except Exception as e:
        import traceback; traceback.print_exc(); return {"error": str(e)}

@app.get("/pnl_warm")
def pnl_warm():
    """Force le téléchargement + chargement de PnLCalib (1re fois, peut être long)."""
    ok = bool(get_pnl())
    return {"loaded": ok,
            "pnl_kp_mb": round(os.path.getsize(PNL_KP_W) / 1e6, 1) if PNL_KP_W.exists() else 0,
            "pnl_lines_mb": round(os.path.getsize(PNL_LINES_W) / 1e6, 1) if PNL_LINES_W.exists() else 0}

_CALIB_CACHE = {}   # VITESSE : on mémorise le résultat de l'auto-calibrage par (clip, instants, params)
_CALIB_PROG = {}    # pid -> {"p":pourcentage, "msg":texte} : progression live de l'auto-calibrage
# s67 : ANNULATION RÉELLE d'un calibrage. Avant, quand l'app abandonnait (délai dépassé, fenêtre fermée), le
# moteur continuait à calculer pour rien en gardant le modèle IA -> le calibrage SUIVANT attendait derrière,
# dépassait le délai à son tour et l'app retombait sur 1 seule ancre (terrain affiché à 0 s seulement).
_CAL_CANCEL = set()   # pid à arrêter (demandé par l'app)
_CAL_ARMED = set()    # pid de calibrages en cours (dans leur bloc protégé) -> annulables sans risque
_CAL_QUEUED = set()   # s75 : pid de calibrages EN FILE (attendent leur tour) -> annulables aussi
class _CalCancelled(Exception):
    pass
def _cp(pid, p, msg=""):
    if pid:
        _CALIB_PROG[pid] = {"p": int(max(0, min(100, p))), "msg": msg}
        if pid in _CAL_CANCEL and pid in _CAL_ARMED:
            raise _CalCancelled()

@app.post("/calib_cancel")
def calib_cancel(pid: str = Form("")):
    """L'app abandonne ce calibrage -> le moteur s'arrête à la prochaine étape et libère le modèle IA."""
    if pid and (pid in _CAL_ARMED or pid in _CAL_QUEUED):
        _CAL_CANCEL.add(pid)
        print("calibrage %s : ANNULATION demandée par l'app" % pid, flush=True)
    return {"ok": True}

@app.get("/calib_progress")
def calib_progress(pid: str = ""):
    return _CALIB_PROG.get(pid, {"p": 0, "msg": ""})

def _quad_ok(q, Ws, Hs):
    """Un quadrilatère de terrain (4 coins px, ordre TL,TR,BR,BL) est-il SAIN ?
    Rejette les homographies dégénérées (terrain replié/croisé/minuscule) qui font
    "converger toutes les lignes" -> empêche l'overlay de sauter/s'effondrer."""
    import numpy as np
    P = np.array(q, dtype="float64")
    if P.shape != (4, 2) or not np.isfinite(P).all():
        return False
    # aire significative (anti-effondrement "toutes les lignes se rejoignent")
    area = 0.0
    for k in range(4):
        x1, y1 = P[k]; x2, y2 = P[(k + 1) % 4]; area += x1 * y2 - x2 * y1
    if abs(area) / 2.0 < 0.02 * Ws * Hs:
        return False
    # convexité stricte : tous les produits vectoriels de même signe (sinon quad croisé)
    sgn = 0
    for k in range(4):
        a = P[(k + 1) % 4] - P[k]; b = P[(k + 2) % 4] - P[(k + 1) % 4]
        cr = a[0] * b[1] - a[1] * b[0]
        s = 1 if cr > 0 else -1
        if sgn == 0: sgn = s
        elif s != sgn: return False
    # aucun côté quasi nul
    for k in range(4):
        if float(np.linalg.norm(P[(k + 1) % 4] - P[k])) < 0.05 * max(Ws, Hs):
            return False
    return True


def _quad_proportions_ok(q):
    """Rejette une ANCRE géométriquement invraisemblable : typiquement PnL n'a vu qu'une moitié de
    terrain -> la touche lointaine est extrapolée de travers (proportions fausses, 'touche fantôme').
    Seuils LARGES : ne bloque que les cas gros, jamais une vraie perspective broadcast.
    q = [TL, TR, BR, BL] pour le terrain 105x68."""
    import numpy as np
    P = np.array(q, dtype="float64")
    e_len = [float(np.linalg.norm(P[0] - P[1])), float(np.linalg.norm(P[2] - P[3]))]  # 2 côtés 105 m
    e_wid = [float(np.linalg.norm(P[1] - P[2])), float(np.linalg.norm(P[3] - P[0]))]  # 2 côtés 68 m
    if min(e_len + e_wid) < 3.0:
        return False
    # un côté parallèle ne doit pas être écrasé > 8x par rapport à son opposé (perspective réaliste)
    if max(e_len) / max(1e-6, min(e_len)) > 8.0:
        return False
    if max(e_wid) / max(1e-6, min(e_wid)) > 8.0:
        return False
    # rapport longueur/largeur cohérent avec 105/68 ≈ 1.54, avec grande marge de perspective
    L = 0.5 * (e_len[0] + e_len[1]); W = 0.5 * (e_wid[0] + e_wid[1])
    r = L / max(1e-6, W)
    if not (0.45 <= r <= 6.0):
        return False
    return True

def _terrain_plausible(q, Ws, Hs):
    """Rejette un TERRAIN projeté géométriquement aberrant (vue basse/large type Veo : l'extrapolation
    du terrain lointain explose ou s'inverse). q = [TL,TR,BR,BL] en pixels. Complète _quad_ok :
    - perspective inversée (touche lointaine plus large que la proche) = homographie retournée ;
    - terrain démesurément large (touche proche > 9x l'image) = échelle partie en vrille ;
    - hauteur aberrante. Ces cas produisent le 'terrain qui grandit/rétrécit / lignes en biais'."""
    import numpy as np
    P = np.array(q, dtype="float64")
    if P.shape != (4, 2) or not np.isfinite(P).all():
        return False
    wtop = abs(P[1][0] - P[0][0]) / max(1.0, Ws)   # largeur touche lointaine (haut)
    wbot = abs(P[2][0] - P[3][0]) / max(1.0, Ws)   # largeur touche proche (bas)
    hgt = abs(((P[3][1] + P[2][1]) / 2) - ((P[0][1] + P[1][1]) / 2)) / max(1.0, Hs)
    if wtop > wbot * 1.02:   # la touche lointaine ne peut pas être plus large que la proche
        return False
    if wbot > 9.0:           # terrain démesurément large -> homographie dégénérée
        return False
    if hgt > 1.8 or hgt < 0.05:
        return False
    return True

@app.post("/calibrate_smart")
def calibrate_smart(vkey: str = Form(...), t0: float = Form(0.0), t1: float = Form(0.0),
                    anchor_dt: float = Form(4.0), minp: int = Form(15), pid: str = Form("")):
    """Calibration façon LiveTag : 1) suivi du mouvement de caméra (flux optique) sur tout le
    clip, 2) PnLCalib sur quelques ANCRES précises, 3) propagation de la calibration le long
    du mouvement réel + points-clés ADAPTATIFS (serrés quand la caméra bouge)."""
    print("RECALAGE demandé — vkey=%s  t0=%.1f t1=%.1f" % (vkey, t0, t1), flush=True)
    # s67 : même clip, mêmes réglages -> résultat MÉMORISÉ, renvoyé instantanément (relance / réouverture).
    _ckey = "%s|%.2f|%.2f|%.2f|%d" % (vkey, float(t0 or 0), float(t1 or 0), float(anchor_dt or 0), int(minp or 0))
    _cached = _CALIB_CACHE.get(_ckey)
    if _cached and _cached.get("keyframes"):
        print("  -> calibrage déjà calculé pour ce clip : renvoyé instantanément (%d images)" % len(_cached["keyframes"]), flush=True)
        try:
            if pid: _CALIB_PROG[pid] = {"p": 100, "msg": "terminé"}
        except Exception:
            pass
        return _cached
    # s75 : EN FILE derrière un autre job IA -> l'app voit « en file d'attente » (pas de faux « bloqué »),
    # et un abandon par l'app pendant l'attente est bien pris en compte (avant : le calcul partait quand même plus tard).
    if pid:
        _CAL_QUEUED.add(pid); _CALIB_PROG[pid] = {"p": 0, "msg": "en file d'attente…"}
    _qn = [0]
    def _qtick():
        _qn[0] += 2
        if pid: _CALIB_PROG[pid] = {"p": 0, "msg": "en file d'attente… %ds" % _qn[0]}
    _got = _suivi_enter(tick=_qtick, cancelled=(lambda: bool(pid) and pid in _CAL_CANCEL))
    try: _CAL_QUEUED.discard(pid)
    except Exception: pass
    if not _got:
        try: _CAL_CANCEL.discard(pid)
        except Exception: pass
        print("  -> calibrage abandonné par l'app pendant l'attente", flush=True)
        return {"keyframes": [], "n": 0, "cancelled": True}
    _cached = _CALIB_CACHE.get(_ckey)
    if _cached and _cached.get("keyframes"):   # calculé par une autre demande pendant l'attente
        _suivi_exit()
        try:
            if pid: _CALIB_PROG[pid] = {"p": 100, "msg": "terminé"}
        except Exception:
            pass
        return _cached
    vp = _resolve_vid(vkey)   # ignore .part / _win_ ; retrouve le vrai match même après redémarrage
    if not vp or not os.path.exists(vp):
        print("  -> vidéo introuvable côté serveur", flush=True)
        _suivi_exit()
        return JSONResponse({"error": "video_absente", "need_file": True}, status_code=409)
    print("  -> source :", os.path.basename(vp), flush=True)
    # RAPIDE : on ne prépare (image-par-image) QUE la fenêtre du clip, pas les 47 min. Pour un MP4
    # téléchargé -> renvoyé tel quel (T_OFF=0). Pour un WebM direct -> petite fenêtre en ~quelques s.
    _cp(pid, 1, "préparation du clip…")
    _calib_heavy = False
    try:
        # Source lourde (iPhone 4K HEVC / HDR) -> proxy 720p SDR + décodage CPU (voir _calib_src) :
        # le GPU n'est plus occupé à décoder du 4K HEVC pendant que le modèle terrain tourne dessus.
        vp, T_OFF, _calib_heavy = _calib_src(vp, t0, t1, margin=3.0)   # temps locaux = origine - T_OFF
    except Exception as _pe:
        print("prep window err:", _pe, flush=True); T_OFF = 0.0
    print("  -> prêt : %s  (t_off=%.1fs, lourde=%s)" % (os.path.basename(vp), T_OFF, _calib_heavy), flush=True)
    try:
        if pid: _CAL_ARMED.add(pid)   # s67 : à partir d'ici, une annulation demandée par l'app arrête proprement le calcul
        _CAL_KEEP[0] += 1; _keep_on = True   # s68 : mémoire GPU gardée pendant tout le calibrage
        import cv2, numpy as np, time as _time
        # DÉCODAGE CPU (CAP_FFMPEG) TOUJOURS : c'est la clé anti-crash Metal. Si OpenCV décode la vidéo sur
        # le GPU (VideoToolbox) PENDANT que le modèle de calibrage tourne aussi sur le GPU (Metal/MPS), les
        # deux clients Metal se télescopent -> « IOGPUMetalCommandBuffer setCurrentCommandEncoder » -> moteur
        # tué. En décodant en CPU (libavcodec), le GPU ne sert QU'au modèle (déjà sérialisé) -> plus de
        # collision, quel que soit le type de source (Véo, direct 1080p, iPhone 4K). libavcodec tolère aussi
        # mieux un flux légèrement malformé (direct MediaRecorder) que VideoToolbox. Repli backend par défaut
        # si, pour une raison quelconque, CAP_FFMPEG n'ouvre pas le fichier.
        def _VC(_p):
            try:
                c = cv2.VideoCapture(_p, cv2.CAP_FFMPEG)
                if c and c.isOpened():
                    return c
                try: c.release()
                except Exception: pass
            except Exception:
                pass
            return cv2.VideoCapture(_p)
        _tA = _time.perf_counter(); _anc_errs = []; _snap_res = []
        _cdiag("\n===== NOUVEAU CALIBRAGE  vkey=%s  t0=%.1f t1=%.1f =====" % (os.path.basename(vp), t0, t1))
        try:
            _pp = get_pnl()
            _cdiag("  plate-forme=%s  appareil IA=%s  PnLCalib=%s  carte graphique=%s" % (_sys0.platform, pick_device(), ("OK" if _pp else "INDISPONIBLE (repli YOLO)"), ("DirectML" if _pnl_ort_load() else "non")))
        except Exception:
            pass
        _cp(pid, 2, "préparation…")
        cap = _VC(vp); fps = cap.get(cv2.CAP_PROP_FPS) or 25.0
        total = int(cap.get(cv2.CAP_PROP_FRAME_COUNT) or 0); dur = (total / fps) if fps else 0
        a = max(0.0, t0 - T_OFF); b = (t1 - T_OFF) if (t1 and t1 > 0) else dur   # temps LOCAUX (fenêtre)
        if b <= a: b = dur
        _nfr = max(1, int((b - a) * fps))
        print("  cap ouvert : fps=%.2f total=%d dur=%.0fs  clip local[%.1f, %.1f]" % (fps, total, dur, a, b), flush=True)
        cap.set(cv2.CAP_PROP_POS_MSEC, a * 1000.0); ok, frame = cap.read()
        if not ok:
            print("  -> lecture 1re image ÉCHOUÉE à %.1fs" % a, flush=True)
            return {"keyframes": [], "n": 0}
        print("  1re image lue OK -> suivi caméra…", flush=True)
        Hh, Ww = frame.shape[:2]; sc = 1440.0 / Ww if Ww > 1440 else 1.0   # 1440 (au lieu de 960) : recalage lignes + précis
        Ws, Hs = int(Ww * sc), int(Hh * sc)
        def sg(f):
            g = cv2.cvtColor(f, cv2.COLOR_BGR2GRAY); return cv2.resize(g, (Ws, Hs)) if sc != 1.0 else g
        lk = dict(winSize=(21, 21), maxLevel=3,
                  criteria=(cv2.TERM_CRITERIA_EPS | cv2.TERM_CRITERIA_COUNT, 20, 0.03))
        def feats(g): return cv2.goodFeaturesToTrack(g, maxCorners=1200, qualityLevel=0.006, minDistance=6)
        prev = sg(frame); p0 = feats(prev)
        # Taux de PELOUSE (vert) par image -> sert à savoir si le TERRAIN est visible (sinon = public/gros plan).
        def _grn(f):
            gw = 128; gh = max(1, int(gw * f.shape[0] / max(1, f.shape[1])))
            gs = cv2.resize(f, (gw, gh)); hv = cv2.cvtColor(gs, cv2.COLOR_BGR2HSV)
            gm = cv2.inRange(hv, (30, 25, 25), (95, 255, 255))
            return float(int(gm.sum()) // 255) / float(gw * gh)
        Hcum = np.eye(3); times = [a]; cums = [Hcum.copy()]; mot = [0.0]; grn = [_grn(frame)]; fi = 0
        while True:
            ok, frame = cap.read()
            if not ok: break
            fi += 1; t = a + fi / fps
            if t > b + 1e-3: break
            if pid and fi % 4 == 0: _cp(pid, 4 + int(34 * min(1.0, fi / _nfr)), "suivi caméra…")
            cur = sg(frame); Hstep = np.eye(3); m = 0.0
            if p0 is not None and len(p0) >= 8:
                p1, stt, _ = cv2.calcOpticalFlowPyrLK(prev, cur, p0, None, **lk)
                if p1 is not None:
                    gp = p0[stt == 1]; gc = p1[stt == 1]
                    if len(gp) >= 6:
                        # MODÈLE CAMÉRA = SIMILITUDE (translation + rotation + zoom UNIFORME, 4 ddl).
                        # PAS de perspective ni de cisaillement -> une ligne droite reste droite, le
                        # terrain ne "gonfle" pas et la ligne médiane ne part pas en biais sous un
                        # zoom / pan latéral (une homographie complète, elle, ajoutait ces déformations).
                        _M2, inl = cv2.estimateAffinePartial2D(gp, gc, method=cv2.RANSAC, ransacReprojThreshold=3.0)
                        Hs2 = np.vstack([_M2, [0.0, 0.0, 1.0]]) if _M2 is not None else None
                        if Hs2 is not None:
                            # GARDE-FOU : on rejette une homographie aberrante (saut/perspective
                            # impossible entre 2 images consécutives) pour ne jamais réexploser.
                            corners = np.array([[[0, 0], [Ws, 0], [Ws, Hs], [0, Hs]]], dtype="float32")
                            proj = cv2.perspectiveTransform(corners, Hs2.astype("float32"))[0]
                            moved = float(np.linalg.norm(proj - corners[0], axis=1).max())
                            if moved < 0.18 * max(Ws, Hs):
                                Hstep = Hs2.astype("float64")
                        m = float(np.median(np.linalg.norm(gc - gp, axis=1))) if len(gc) else 0.0
                        p0 = gc.reshape(-1, 1, 2)
            Hcum = Hstep @ Hcum; times.append(t); cums.append(Hcum.copy()); mot.append(m); grn.append(_grn(frame))
            if p0 is None or len(p0) < 120:
                p0 = feats(cur)
            prev = cur
        cap.release(); _tMot = _time.perf_counter()
        n = len(times)
        print("  suivi caméra OK : %d images en %.1fs -> détection ancres terrain…" % (n, _tMot - _tA), flush=True)
        # PLAGES « TERRAIN VISIBLE » : intervalles de temps où la pelouse couvre assez l'image.
        # Hors de ces plages (public, gros plan sans terrain) le client n'affichera PAS le terrain.
        GTH = 0.14
        try:
            _vis = [((grn[i] if i < len(grn) else 0.0) >= GTH) for i in range(n)]
            _rg = []; _s = None
            for i in range(n):
                if _vis[i] and _s is None: _s = times[i]
                elif (not _vis[i]) and _s is not None: _rg.append([_s, times[i]]); _s = None
            if _s is not None: _rg.append([_s, times[-1]])
            _mg = []
            for r in _rg:
                if _mg and r[0] - _mg[-1][1] < 0.6: _mg[-1][1] = r[1]
                else: _mg.append([r[0], r[1]])
            field_ranges = [[round(x + T_OFF, 2), round(y + T_OFF, 2)] for x, y in _mg if (y - x) >= 0.4]
        except Exception:
            field_ranges = []
        corners_f = [(0, 0), (105, 0), (105, 68), (0, 68)]
        # ANCRAGE PILOTÉ PAR LE MOUVEMENT CAMÉRA (logique LiveTag) : on pose une ancre dès que la
        # caméra a bougé de MOT_STEP depuis la dernière. Donc PEU d'ancres si la caméra est stable,
        # BEAUCOUP (très rapprochées) si elle panote/tourne vite. Sécurités : au moins MIN_DT entre
        # deux ancres, et au moins une toutes les MAX_DT s même caméra immobile.
        # MODE RAPIDE : ancres un peu plus espacées (moins d'appels réseau coûteux) sans perdre les pans.
        # PAS DE PLAFOND FIXE : le nombre d'ancres suit le MOUVEMENT (une ancre tous les MOT_STEP px de
        # mouvement caméra cumulé) -> dense en pan/zoom, rare en caméra calme. Un clip long en aura donc plus,
        # proportionnellement au mouvement. Bornes : au moins MIN_DT entre 2 ancres, au moins une toutes les MAX_DT s.
        MOT_STEP = 26.0; MIN_DT = 0.3; MAX_DT = 3.0
        idxs = [0]; acc = 0.0; last_t = times[0]
        for i in range(1, n):
            acc += mot[i]; dt = times[i] - last_t
            if dt < MIN_DT: continue
            if acc >= MOT_STEP or dt >= MAX_DT:
                idxs.append(i); last_t = times[i]; acc = 0.0
        if idxs and idxs[-1] != n - 1: idxs.append(n - 1)
        # (plus de plafond : l'émission ci-dessus est déjà pilotée par le mouvement caméra -> le nombre
        #  d'ancres est proportionnel au mouvement, donc un clip long/mouvementé en a naturellement plus.)
        # s68 : LECTURE EN UN SEUL PASSAGE des images utiles (ancres en pleine taille + images de recalage
        # réduites), dans l'ORDRE, exactement comme le suivi caméra -> plus de saut dans la vidéo pour chaque
        # image (chaque saut redécodait depuis l'image clé précédente). Même image n°i que le suivi caméra.
        _pre_full = {}; _pre_small = {}; _t_read = 0.0
        try:
            _tr0 = _time.perf_counter()
            _e_pre = [0]; _acc = 0.0; _le = times[0]
            for _i in range(1, n):
                _acc += mot[_i]; _dtt = times[_i] - _le
                if _dtt < 0.18: continue
                if _acc >= 14.0 or _dtt >= 1.2:
                    _e_pre.append(_i); _le = times[_i]; _acc = 0.0
            if _e_pre[-1] != n - 1: _e_pre.append(n - 1)
            _need_full = set(idxs); _need_small = set(_e_pre) | set(idxs)
            _mb = len(_need_full) * (Ww * Hh * 3) / 1e6 + len(_need_small) * (Ws * Hs * 3) / 1e6
            if _mb <= 900:   # mémoire bornée (clip très long -> on garde l'ancienne lecture image par image)
                _capR = _VC(vp); _capR.set(cv2.CAP_PROP_POS_MSEC, a * 1000.0)
                _last = max(_need_small | _need_full)
                for _i in range(0, _last + 1):
                    if not _capR.grab(): break
                    if _i in _need_full or _i in _need_small:
                        _okr, _fr = _capR.retrieve()
                        if not _okr: continue
                        if _i in _need_full: _pre_full[_i] = _fr
                        if _i in _need_small: _pre_small[_i] = cv2.resize(_fr, (Ws, Hs)) if _fr.shape[1] != Ws else _fr
                    if pid and _i % 8 == 0: _cp(pid, 39, "lecture des images…")
                _capR.release()
            _t_read = _time.perf_counter() - _tr0
            print("  lecture en un passage : %d ancres + %d images de recalage en %.1fs (%.0f Mo)" % (len(_pre_full), len(_pre_small), _t_read, _mb), flush=True)
        except _CalCancelled:
            raise
        except Exception as _re:
            print("  lecture en un passage indisponible (%s) -> lecture image par image" % _re, flush=True)
            _pre_full = {}; _pre_small = {}
        _tsum = {"prep": 0.0, "ia_points": 0.0, "ia_lignes": 0.0, "post": 0.0, "calcul_terrain": 0.0}
        cap2 = _VC(vp); anchors = []; anc_idx = set(); _prop_rej = 0; _ai = 0
        print("  %d ancres à analyser (modèle terrain)…" % len(idxs), flush=True)
        for idx in idxs:
            _ai += 1
            if pid: _cp(pid, 40 + int(48 * _ai / max(1, len(idxs))), "ancres IA %d/%d…" % (_ai, len(idxs)))
            if idx in _pre_full:
                ok, fr = True, _pre_full[idx]
            else:
                cap2.set(cv2.CAP_PROP_POS_MSEC, times[idx] * 1000.0); ok, fr = cap2.read()
            if not ok: continue
            globals()["_PNL_ERR"] = None
            # ANCRES : pas de raffinement lignes ici — la passe de recalage lignes dédiée (ci-dessous)
            # recale déjà chaque image sur les lignes blanches. On évite ainsi de doubler le travail
            # (gain ~plusieurs secondes par ancre).
            _ta0 = _time.perf_counter()
            pts = field_pts(fr, minp, refine=False)
            _pt = dict(globals().get("_PNL_T") or {})
            for _k in _tsum: _tsum[_k] += float(_pt.get(_k, 0.0))
            print("    ancre %d/%d @%.1fs -> %d pts (%.1fs)  [préparation %.2f | IA points %.2f | IA lignes %.2f | post %.2f | calcul terrain %.2f]"
                  % (_ai, len(idxs), times[idx] + T_OFF, len(pts or []), _time.perf_counter() - _ta0,
                     _pt.get("prep", 0), _pt.get("ia_points", 0), _pt.get("ia_lignes", 0), _pt.get("post", 0), _pt.get("calcul_terrain", 0)), flush=True)
            if pts and len(pts) >= 4:
                err = globals().get("_PNL_ERR")
                if err is not None: _anc_errs.append(float(err))
                aconf = max(0.05, min(1.0, 1.0 - (err if err is not None else 8.0) / 30.0))
                Hf = _pts_field_H(pts, corners_f)  # terrain(m) -> image normalisée (s73 : 4 coins OU points quelconques)
                if Hf is None:
                    continue
                cs = np.array([[[float(_aph(Hf, c[0], c[1])[0]) * Ws,
                                 float(_aph(Hf, c[0], c[1])[1]) * Hs] for c in corners_f]], dtype="float32")
                if _quad_ok(cs[0], Ws, Hs) and _terrain_plausible(cs[0], Ws, Hs):
                    anchors.append((idx, cs, aconf)); anc_idx.add(idx)
                elif _quad_ok(cs[0], Ws, Hs):
                    _cdiag("    ancre @%.1fs REJETÉE (terrain aberrant : inversé/démesuré)" % (times[idx] + T_OFF))
        cap2.release(); _tAnc = _time.perf_counter()
        try: _pre_full.clear()   # s73 : images pleine taille des ancres plus utiles -> mémoire rendue avant le recalage
        except Exception: pass
        try:
            _na = max(1, _ai)
            print("  DÉTAIL moyen par ancre : préparation %.2fs | IA points %.2fs | IA lignes %.2fs | post %.2fs | calcul terrain %.2fs  (lecture images %.1fs au total)"
                  % (_tsum["prep"] / _na, _tsum["ia_points"] / _na, _tsum["ia_lignes"] / _na, _tsum["post"] / _na, _tsum["calcul_terrain"] / _na, _t_read), flush=True)
        except Exception:
            pass
        _cdiag("  ancres terrain VALIDES : %d / %d  (si 0 -> terrain non reconnu)" % (len(anchors), len(idxs)))
        if not anchors:
            print("  -> AUCUNE ancre valide : le terrain n'est pas reconnu sur ce clip -> recalage lignes NON lancé (calibrage auto impossible, passe en manuel).", flush=True)
            return {"keyframes": [], "n": 0, "reason": "pnl_fail"}
        def near_anchor(i):
            best = anchors[0]; bd = abs(anchors[0][0] - i)
            for an in anchors:
                d = abs(an[0] - i)
                if d < bd: bd = d; best = an
            return best
        # CHEMIN CAMÉRA (dense) : positions normalisées de 4 points de référence suivis par la caméra,
        # échantillonnées toutes ~0.15 s. Le client place le terrain image par image en appliquant ce
        # chemin depuis l'ancre PnL la plus proche -> le terrain suit les pans (horizontaux/verticaux).
        R0 = np.array([[[0.2 * Ws, 0.2 * Hs], [0.8 * Ws, 0.2 * Hs],
                        [0.8 * Ws, 0.8 * Hs], [0.2 * Ws, 0.8 * Hs]]], dtype="float32")
        cam = []; last_c = -1e9
        for i in range(n):
            if not (i == 0 or i == n - 1 or (times[i] - last_c) >= 0.15): continue
            last_c = times[i]
            rr = cv2.perspectiveTransform(R0, cums[i].astype("float32"))[0]
            cam.append({"t": round(times[i] + T_OFF, 3),
                        "r": [[round(float(rr[k][0]) / Ws, 5), round(float(rr[k][1]) / Hs, 5)] for k in range(4)]})
        # ÉMISSION DENSE + RECALAGE LIGNES : un point-clé toutes les ~0,3 s (et à chaque ancre). Chaque
        # point-clé = position propagée par le suivi caméra depuis l'ancre la plus proche, PUIS recalée
        # sur les lignes blanches réelles de CETTE image -> le terrain colle aux lignes tout du long,
        # plus seulement aux ancres.
        # images à recaler : DENSES pendant le mouvement, RARES quand c'est stable (le terrain n'y
        # bouge pas), plafonnées pour borner le temps (chaque image 4K coûte ~0,3 s à lire).
        # PAS DE PLAFOND : nombre d'états piloté par le MOUVEMENT (un état tous les SNAP_STEP px de mouvement
        # caméra) -> dense en pan/zoom, rare en caméra calme, proportionnel à la durée/au mouvement du clip.
        SNAP_STEP = 14.0; SNAP_MIN_DT = 0.18; SNAP_MAX_DT = 1.2   # densité motion-pilotée (bornée par MIN_DT)
        eidx = [0]; acc = 0.0; last_e = times[0]
        for i in range(1, n):
            acc += mot[i]; dtt = times[i] - last_e
            if dtt < SNAP_MIN_DT: continue
            if acc >= SNAP_STEP or dtt >= SNAP_MAX_DT:
                eidx.append(i); last_e = times[i]; acc = 0.0
        if eidx[-1] != n - 1: eidx.append(n - 1)
        emit_idx = sorted(set(eidx) | set(anc_idx))
        print("  recalage lignes : %d images à traiter…" % len(emit_idx), flush=True)
        cap4 = _VC(vp); out = []; _degen = 0; _ei = 0
        _snap_err = 0
        for i in emit_idx:
            _ei += 1
            if pid: _cp(pid, 90 + int(9 * _ei / max(1, len(emit_idx))), "recalage lignes…")
            try:   # s73 : une image qui échoue ne fait plus échouer TOUT le calibrage (on la saute)
              dt = None
              if i in _pre_small:
                  small = _pre_small[i]; dt = _white_dt(small)
              else:
                  cap4.set(cv2.CAP_PROP_POS_MSEC, times[i] * 1000.0); okf, fr = cap4.read()
                  if okf:
                      small = cv2.resize(fr, (Ws, Hs)) if fr.shape[1] != Ws else fr
                      dt = _white_dt(small)
              # CANDIDATS : les 2 ancres qui encadrent le mieux l'image. On propage depuis chacune, on
              # recale sur les lignes, et on GARDE la meilleure (résidu le plus faible) -> corrige la dérive
              # héritée d'un seul côté (médiane en biais / touche qui déborde sur les images faibles).
              corners_px = None; conf = 0.0; _bres = None; _best_cpx0 = None
              for (aidx, cs, aconf) in sorted(anchors, key=lambda an: abs(an[0] - i))[:2]:
                  Hrel = (cums[i] @ np.linalg.inv(cums[aidx])).astype("float32")
                  cc = cv2.perspectiveTransform(cs, Hrel)[0]
                  cpx0 = [[float(cc[k][0]), float(cc[k][1])] for k in range(4)]   # propagation depuis l'ancre PnL (déjà fiable)
                  cpx = cpx0; cf = round(aconf, 2); rr = None
                  if dt is not None:
                      snapped, res = line_snap(dt, cpx0)
                      # RECALAGE LIGNES accepté SEULEMENT s'il est fiable (petit résidu). Sinon on GARDE la
                      # propagation PnL. Sur un direct (lignes moins nettes / bruit), un mauvais snap ne casse
                      # donc plus le calibrage : on émet quand même le terrain issu des ancres.
                      if snapped is not None and res is not None and res <= 5.0 and _quad_ok(snapped, Ws, Hs):
                          # AFFINAGE PERSPECTIF (ICP) après le recalage rigide : ajuste l'homographie COMPLÈTE
                          # pour coller TOUTES les lignes du modèle au pixel près (médiane, rond central, surfaces)
                          # -> corrige la petite erreur de perspective que le recalage rigide ne peut pas rattraper.
                          try:
                              _rc, _rr = line_refine(dt, snapped, iters=12)
                              if _rc is not None and _rr is not None and _rr <= res + 0.3 and _quad_ok(_rc, Ws, Hs):
                                  snapped = _rc; res = _rr
                          except Exception:
                              pass
                          cpx = snapped; rr = float(res); cf = round(max(0.6, min(1.0, 1.0 - res / 12.0)), 2)
                  if corners_px is None or cf > conf:
                      corners_px = cpx; conf = cf; _bres = rr; _best_cpx0 = cpx0
              if _bres is not None: _snap_res.append(_bres)
              if corners_px is None or not _quad_ok(corners_px, Ws, Hs) or not _terrain_plausible(corners_px, Ws, Hs):
                  _degen += 1; continue   # terrain écrasé/dégénéré/aberrant : on n'émet PAS (le client interpole entre les bonnes frames)
              ni = [[corners_px[k][0] / Ws, corners_px[k][1] / Hs] for k in range(4)]
              pts = [{"f": list(corners_f[k]), "i": [round(ni[k][0], 4), round(ni[k][1], 4)]} for k in range(4)]
              _pre = None
              try:
                  if _best_cpx0 is not None:
                      _p0=[[_best_cpx0[k][0]/Ws,_best_cpx0[k][1]/Hs] for k in range(4)]
                      _pre=[round(abs(_p0[1][0]-_p0[0][0]),2), round(abs(_p0[2][0]-_p0[3][0]),2), round(abs(((_p0[3][1]+_p0[2][1])/2)-((_p0[0][1]+_p0[1][1])/2)),2)]
              except Exception: _pre=None
              out.append({"t": round(times[i] + T_OFF, 2), "pts": pts, "conf": conf,
                          "ok": bool(conf >= 0.7), "kind": ("anchor" if i in anc_idx else "snap"), "_pre": _pre})
            except _CalCancelled:
                raise
            except Exception as _se:
                _snap_err += 1
                if _snap_err <= 3:
                    _cdiag("    recalage image %d ignorée (erreur : %s)" % (i, _se))
        cap4.release(); _tSnap = _time.perf_counter()
        out.sort(key=lambda k: k["t"])
        # DIAG terrain : largeur haute (touche lointaine), largeur basse (touche proche) et hauteur du
        # terrain projeté, par frame -> si ça varie beaucoup d'une frame à l'autre = terrain qui "saute".
        try:
            _cdiag("  --- terrain par frame : APRES recalage (haut/bas/hauteur) | AVANT recalage (propagation pure) ---")
            for k in out:
                _p = k["pts"]  # ordre TL,TR,BR,BL en coord terrain ; i = [x,y] normalisés image
                _xTL,_yTL=_p[0]["i"]; _xTR,_yTR=_p[1]["i"]; _xBR,_yBR=_p[2]["i"]; _xBL,_yBL=_p[3]["i"]
                _wtop=abs(_xTR-_xTL); _wbot=abs(_xBR-_xBL); _hgt=abs(((_yBL+_yBR)/2)-((_yTL+_yTR)/2))
                _pr = k.get("_pre")
                _cdiag("    t=%5.1fs conf=%.2f  APRES haut=%.2f bas=%.2f h=%.2f | AVANT %s  (%s)" % (k["t"], k["conf"], _wtop, _wbot, _hgt, (str(_pr) if _pr else "-"), k["kind"]))
            for k in out: k.pop("_pre", None)   # ne pas renvoyer ce champ de debug au client
        except Exception as _de:
            _cdiag("  diag terrain err: %s" % _de)
            for k in out: k.pop("_pre", None)
        _metrics = {}
        try:
            _oks = sum(1 for k in out if k.get("ok"))
            _ae = np.array(_anc_errs, dtype="float64") if _anc_errs else np.array([0.0])
            _sr = np.array(_snap_res, dtype="float64") if _snap_res else np.array([0.0])
            _px2cm = 10500.0 / max(1.0, Ws)  # 105 m de large ~ image 960px -> cm/px (approx)
            _metrics = {
                "t_total": round(_tSnap - _tA, 2), "t_motion": round(_tMot - _tA, 2),
                "t_anchors": round(_tAnc - _tMot, 2), "t_snap": round(_tSnap - _tAnc, 2),
                "n_anchors": len(anchors), "n_frames": len(out),
                "anc_err_moy": round(float(_ae.mean()), 2), "anc_err_max": round(float(_ae.max()), 2),
                "ligne_px_moy": round(float(_sr.mean()), 2), "ligne_px_max": round(float(_sr.max()), 2),
                "ligne_cm_moy": round(float(_sr.mean()) * _px2cm, 1),
                "bonnes": _oks, "pct_bonnes": round(100.0 * _oks / max(1, len(out))),
                "degen_rejetees": _degen, "ancres_rejetees_proportions": _prop_rej,
            }
            print("\n===== CALIBRAGE — TEMPS & QUALITÉ =====")
            print("  Clip analysé %.1fs (%d images suivies)" % (max(0.0, b - a), n))
            print("  TEMPS total %.1fs  =  caméra %.1fs  +  ancres PnL %.1fs (%d ancres, %.2fs/ancre)  +  recalage lignes %.1fs (%d images)"
                  % (_metrics["t_total"], _metrics["t_motion"], _metrics["t_anchors"], _metrics["n_anchors"],
                     _metrics["t_anchors"] / max(1, _metrics["n_anchors"]), _metrics["t_snap"], _metrics["n_frames"]))
            print("  QUALITÉ ancres (err. reprojection PnL) : moy %.2f px | max %.2f px" % (_metrics["anc_err_moy"], _metrics["anc_err_max"]))
            print("  QUALITÉ lignes (écart vert↔blanc)      : moy %.2f px (~%.1f cm) | max %.2f px  [échelle 960px]"
                  % (_metrics["ligne_px_moy"], _metrics["ligne_cm_moy"], _metrics["ligne_px_max"]))
            print("  Images ‘bonnes’ (conf≥0.7) : %d / %d (%d%%)" % (_metrics["bonnes"], _metrics["n_frames"], _metrics["pct_bonnes"]))
            print("  Images dégénérées rejetées (anti-écrasement) : %d" % _degen)
            print("  Ancres rejetées (proportions invraisemblables) : %d" % _prop_rej)
            print("========================================\n", flush=True)
        except Exception as _e:
            print("metrics err:", _e)
        _cp(pid, 100, "terminé")
        _result = {"keyframes": out, "n": len(out), "anchors": len(anchors), "cam": cam, "field_ranges": field_ranges, "metrics": _metrics}
        _result = _json_safe(_result)   # types natifs -> plus de 500 silencieuse à la sérialisation
        try:   # s67 : mémorisé pour une relance instantanée (40 clips max)
            if out:
                _CALIB_CACHE[_ckey] = _result
                while len(_CALIB_CACHE) > 40:
                    _CALIB_CACHE.pop(next(iter(_CALIB_CACHE)))
        except Exception:
            pass
        try:
            import json as _json
            _sz = len(_json.dumps(_result))
            _cdiag("==> RETOUR calibrate_smart : OK — %d keyframes envoyées au client (anchors=%d, cam=%d) — payload %d octets, JSON OK" % (len(out), len(anchors), len(cam), _sz))
        except Exception as _je:
            _cdiag("==> RETOUR calibrate_smart : PAYLOAD NON-JSON malgré nettoyage -> " + str(_je))
        return _result
    except _CalCancelled:
        print("  -> calibrage ARRÊTÉ (abandonné par l'app) : modèle IA libéré pour le suivant", flush=True)
        return {"keyframes": [], "n": 0, "cancelled": True}
    except Exception as e:
        import traceback
        _cdiag("==> RETOUR calibrate_smart : ERREUR -> " + str(e))
        _cdiag(traceback.format_exc())
        traceback.print_exc(); return JSONResponse({"error": str(e)}, status_code=500)
    finally:
        try:
            _CAL_ARMED.discard(pid); _CAL_CANCEL.discard(pid)
        except Exception:
            pass
        try:
            if locals().get("_keep_on"):
                _CAL_KEEP[0] = max(0, _CAL_KEEP[0] - 1)
                if _CAL_KEEP[0] == 0: _gpu_free()   # s68 : vidage UNE fois, à la fin du calibrage
        except Exception:
            pass
        _suivi_exit()

@app.get("/engine_diag")
def engine_diag():
    """s73 : état du moteur en un coup d'œil (plate-forme, carte graphique, accélération, calibrage)."""
    d = {"version": SERVER_VERSION, "platform": _sys0.platform, "python": _sys0.version.split()[0],
         "stdout_encoding": getattr(_sys0.stdout, "encoding", None)}
    try:
        import torch
        d["torch"] = torch.__version__; d["cuda"] = bool(torch.cuda.is_available())
        d["cuda_name"] = torch.cuda.get_device_name(0) if d["cuda"] else None
        d["threads"] = torch.get_num_threads()
    except Exception as e:
        d["torch_err"] = str(e)
    d["device"] = pick_device()
    d["pnl"] = ("chargé" if _PNL else ("ÉCHEC" if _PNL is False else "pas encore chargé"))
    d["openvino_installe"] = _ov_available(); d["openvino_pret"] = _ov_ready(); d["openvino_etat"] = _OV_STATE.get("msg", "")
    try:
        d["calibrage_carte_graphique"] = {"directml": _ort_dml_ok(), "pret": _PNL_ORT.get("kp") is not None or _pnl_onnx_paths()[2].exists(),
                                          "etat": _PNL_ORT.get("state", ""), "fournisseur": _PNL_ORT.get("prov", ""),
                                          "ms_processeur_vs_carte": _PNL_ORT.get("ms")}
    except Exception as _e:
        d["calibrage_carte_graphique"] = str(_e)
    _pm = _PLAYER_MODEL.get("m")
    d["detecteur_joueurs"] = (None if _pm is None else ("OpenVINO" if getattr(_pm, "_ov", False) else ("CoreML" if getattr(_pm, "_coreml", False) else "PyTorch")) + " @%s" % getattr(_pm, "_imgsz", "?"))
    if _DET_SPEED[0]:
        d["detection_ms"] = round(1000.0 * _DET_SPEED[1] / _DET_SPEED[0]); d["detections"] = _DET_SPEED[0]
    try: d["cpu"] = os.cpu_count()
    except Exception: pass
    return d

@app.get("/ai_status")
def ai_status():
    info = {"file_exists": FIELD_KP_PATH.exists(), "path": str(FIELD_KP_PATH)}
    try:
        info["file_mb"] = round(os.path.getsize(FIELD_KP_PATH) / 1e6, 1) if FIELD_KP_PATH.exists() else 0
    except Exception:
        pass
    try:
        import gdown  # noqa
        info["gdown"] = True
    except Exception:
        info["gdown"] = False
    info["pnl_kp_mb"] = round(os.path.getsize(PNL_KP_W) / 1e6, 1) if PNL_KP_W.exists() else 0
    info["pnl_lines_mb"] = round(os.path.getsize(PNL_LINES_W) / 1e6, 1) if PNL_LINES_W.exists() else 0
    info["pnl_loaded"] = bool(_PNL)
    try:
        import cv2
        info["csrt"] = hasattr(cv2, "TrackerCSRT_create") or (hasattr(cv2, "legacy") and hasattr(cv2.legacy, "TrackerCSRT_create"))
        info["nano"] = hasattr(cv2, "TrackerNano_create")
        info["cv2"] = cv2.__version__
    except Exception as e:
        info["csrt"] = False; info["cv2_err"] = str(e)
    try:
        m = get_field_model()
        info["loaded"] = m is not None
        if m is not None:
            ks = None
            for obj in (getattr(m, "model", None),):
                ks = getattr(obj, "kpt_shape", None) or ks
            try:
                ks = ks or m.model.model[-1].kpt_shape
            except Exception:
                pass
            info["kpt_shape"] = list(ks) if ks is not None else None
            info["task"] = getattr(m, "task", None)
    except Exception as e:
        info["loaded"] = False
        info["error"] = str(e)
    return info

@app.get("/vid/{vkey}")
def vid_get(vkey: str):
    """Sert la vidéo en cache (par vkey) — pour le moteur d'export rapide WebCodecs côté navigateur."""
    p = _resolve_vid(vkey)
    if not (p and os.path.exists(p)):
        return JSONResponse({"error": "absent"}, status_code=404)
    # NE BLOQUE JAMAIS : on sert le meilleur fichier DÉJÀ prêt (all-intra > _seekc.mp4 > source).
    # La construction du MP4 rapide se fait en arrière-plan via /vid_status?build=1.
    fast = FAST_INTRA.get(vkey)
    if isinstance(fast, str) and os.path.exists(fast):
        p = fast
    else:
        cand = _intra_existing(p)
        if cand:
            FAST_INTRA[vkey] = cand
            p = cand
        else:
            s = _fast_source_for(p)
            if s:
                p = s
    low = p.lower()
    mt = "video/mp4" if low.endswith(".mp4") else ("video/webm" if low.endswith(".webm") else "video/quicktime")
    return FileResponse(p, media_type=mt, headers={"Cache-Control": "no-store"})

@app.get("/vid_status/{vkey}")
def vid_status(vkey: str, build: int = 0):
    """État de la version MP4 rapide (all-intra). ?build=1 lance la construction en arrière-plan
    (ne bloque jamais l'export : la génération part tout de suite, ce sera rapide au prochain export)."""
    p = _resolve_vid(vkey)
    st = FAST_INTRA.get(vkey)
    if st == "building":
        return {"ready": False, "building": True}
    ready_path = st if (isinstance(st, str) and os.path.exists(st)) else None
    if not ready_path and p:
        cand = _intra_existing(p)
        if cand:
            FAST_INTRA[vkey] = cand
            ready_path = cand
    if ready_path:
        return {"ready": True, "building": False}
    if build and p and os.path.exists(p):
        FAST_INTRA[vkey] = "building"
        threading.Thread(target=_build_intra_bg, args=(vkey, p), daemon=True).start()
        return {"ready": False, "building": True}
    return {"ready": False, "building": False}

def _expected_size(vkey):
    """Taille attendue du fichier, encodée en suffixe du vkey ('..._2670259730')."""
    m = re.search(r"_(\d{4,})$", vkey or "")
    try:
        return int(m.group(1)) if m else 0
    except Exception:
        return 0

def _on_disk_original_size(vkey):
    """Taille du fichier D'ORIGINE (pas un dérivé _seek*) présent sur le disque, 0 si absent."""
    try:
        import glob
        safe = re.sub(r"[^a-zA-Z0-9_.-]", "_", vkey or "")
        if not safe:
            return 0
        best = 0
        for c in glob.glob(os.path.join(str(VID), glob.escape(safe) + "*")):
            if not os.path.isfile(c):
                continue
            b = os.path.basename(c)
            if "_seekc" in b or "_seekI" in b or "_seek." in b or b.endswith(".part"):
                continue  # dérivés / uploads partiels : on ne les compte pas comme l'original
            best = max(best, os.path.getsize(c))
        return best
    except Exception:
        return 0

@app.get("/alive")
def alive():
    return {"ok": True}

@app.get("/have/{vkey}")
def have(vkey: str):
    p = VKEYS.get(vkey)
    if not (p and os.path.exists(p) and _is_real_video(p)):
        # Après un REDÉMARRAGE du serveur, VKEYS (en mémoire) est vide : on retrouve la vidéo déjà
        # en cache sur le disque (on IGNORE les temporaires .part / _win_ pour ne jamais pointer dessus).
        try:
            import glob
            safe = re.sub(r"[^a-zA-Z0-9_.-]", "_", vkey or "")
            if safe:
                cands = [c for c in glob.glob(os.path.join(str(VID), glob.escape(safe) + "*"))
                         if os.path.isfile(c) and _is_real_video(c)]
                seekc = [c for c in cands if c.endswith("_seekc.mp4") and _mp4_ok(c)]
                orig = [c for c in cands if not any(s in os.path.basename(c) for s in ("_seekc", "_seekI", "_seek."))]
                pick = seekc or orig or cands
                if pick:
                    VKEYS[vkey] = pick[0]; p = pick[0]
        except Exception:
            pass
    present = bool(p and os.path.exists(p))
    # « complete » = le fichier d'origine sur le disque a bien la taille attendue (upload non tronqué).
    exp = _expected_size(vkey)
    on_disk = _on_disk_original_size(vkey)
    if exp > 0:
        complete = present and on_disk >= int(exp * 0.995)
    else:
        complete = present  # pas de taille attendue connue -> on ne bloque pas
    return {"present": present, "complete": bool(complete), "size": on_disk, "expected": exp}

@app.get("/part_size/{vkey}")
def part_size(vkey: str):
    """Taille déjà reçue du gros fichier en cours d'envoi (fichier .part).
    Sert à REPRENDRE l'upload exactement où il s'est arrêté au lieu de tout renvoyer."""
    try:
        safe = re.sub(r"[^a-zA-Z0-9_.-]", "_", vkey or "")
        if safe:
            part = VID / (safe + ".part")
            if part.exists():
                return {"size": int(part.stat().st_size)}
    except Exception:
        pass
    return {"size": 0}

@app.post("/put_chunk")
async def put_chunk(vkey: str = Form(...),
                    offset: int = Form(...),
                    total: int = Form(...),
                    name: str = Form(""),
                    last: int = Form(0),
                    file: UploadFile = File(...)):
    """Upload FIABLE par morceaux : écrit chaque bloc à son offset dans un .part, puis finalise
    en vérifiant la taille (anti-troncature du gros fichier du match)."""
    os.makedirs(VID, exist_ok=True)
    safe = re.sub(r"[^a-zA-Z0-9_.-]", "_", vkey or uuid.uuid4().hex)
    part = VID / (safe + ".part")
    mode = "r+b" if (int(offset) > 0 and part.exists()) else "wb"
    with open(part, mode) as f:
        f.seek(int(offset))
        while True:
            chunk = await file.read(1 << 20)
            if not chunk:
                break
            f.write(chunk)
    cur = part.stat().st_size
    if not int(last):
        return {"ok": True, "size": cur}
    # dernier morceau : on vérifie la taille avant de valider
    if int(total) > 0 and cur < int(total) * 0.995:
        return JSONResponse({"ok": False, "error": "incomplete", "size": cur, "expected": int(total)}, status_code=400)
    ext = os.path.splitext(name or "video.mp4")[1] or ".mp4"
    final = VID / (safe + ext)
    try:
        if final.exists():
            os.remove(final)
    except Exception:
        pass
    # on écarte aussi les anciens dérivés (seek/tl) devenus obsolètes
    for suf in ("_seekc.mp4", "_seek.mp4", "_seekI.mp4", "_seekc_seekI.mp4", "_tl.mp4"):
        try:
            d = VID / (safe + suf)
            if d.exists():
                os.remove(d)
        except Exception:
            pass
    os.replace(str(part), str(final))
    if vkey:
        VKEYS[vkey] = str(final)   # dispo tout de suite (le WebM complet est seekable en natif)
    # Ré-encodage seekable + all-intra EN ARRIÈRE-PLAN : ne bloque pas la fin de l'upload.
    def _bg_prepare(vk, fpath):
        try:
            sp = _ensure_seekable(fpath)
            if vk and sp and os.path.exists(sp):
                VKEYS[vk] = sp
            _build_intra_bg(vk, sp or fpath)
        except Exception as e:
            print("bg_prepare err:", e, flush=True)
    threading.Thread(target=_bg_prepare, args=(vkey, str(final)), daemon=True).start()
    return {"ok": True, "size": cur, "expected": int(total), "final": os.path.basename(str(final))}

@app.post("/upload")
async def upload(file: UploadFile = File(None),
                 vkey: str = Form(""),
                 model: str = Form("yolo11m.pt"),
                 conf: float = Form(0.3),
                 min_len: int = Form(8),
                 stride: int = Form(1),
                 imgsz: int = Form(640),
                 t0: float = Form(0.0),
                 t1: float = Form(0.0),
                 poly: str = Form(""),
                 maxp: int = Form(26),
                 cals: str = Form(""),
                 ball: int = Form(0)):
    # 1) Résoudre la vidéo : déjà en cache (vkey) ou bien envoyée maintenant.
    vpath = None
    if vkey and VKEYS.get(vkey) and os.path.exists(VKEYS[vkey]):
        vpath = VKEYS[vkey]
    if file is not None:
        ext = os.path.splitext(file.filename or "video.mp4")[1] or ".mp4"
        safe = re.sub(r"[^a-zA-Z0-9_.-]", "_", vkey or uuid.uuid4().hex)
        vp = VID / (safe + ext)
        with open(vp, "wb") as f:
            while True:
                chunk = await file.read(1 << 20)
                if not chunk:
                    break
                f.write(chunk)
        import asyncio as _aio
        vpath = await _aio.to_thread(_ensure_seekable, str(vp))
        if vkey:
            VKEYS[vkey] = vpath
    if not vpath:
        return JSONResponse({"error": "video_absente", "need_file": True}, status_code=409)

    job_id = uuid.uuid4().hex[:10]
    d = WORK / job_id
    d.mkdir(parents=True, exist_ok=True)
    JOBS[job_id] = {"state": "queued", "progress": 0, "msg": "En file d'attente…",
                    "dir": d, "video": vpath, "name": (vkey or os.path.basename(vpath)),
                    "fps": 0, "w": 0, "h": 0, "frames": 0, "dur": 0, "cancel": False}
    pg = _parse_poly(poly); cl = _parse_cals(cals)
    def _run_tracking_guarded(*_a):
        if not _suivi_enter(cancelled=lambda: JOBS.get(_a[0], {}).get("cancel")):   # s75 : Stop pendant l'attente
            try: JOBS[_a[0]].update(state="error", msg="Arrêté.")
            except Exception: pass
            return
        try: run_tracking(*_a)
        finally: _suivi_exit()
    threading.Thread(target=_run_tracking_guarded,
                     args=(job_id, vpath, model, float(conf), int(min_len),
                           max(1, int(stride)), float(t0), float(t1), int(imgsz), pg, int(maxp), cl, bool(ball)),
                     daemon=True).start()
    return {"job": job_id}

# ===================== s83 : BALLON RAPIDE (suivi zoom local) =====================
import math, time as _bttime
import numpy as np
import cv2
# s84 : BALLON PRÉCIS (repasse arrière + contraste)
class _BtCam:
    """Mouvement de caméra image -> image (homographie, gère pano + zoom). Coordonnées pleine résolution."""
    def __init__(self, W, H, sw=640):
        self.s = sw / float(W); self.size = (sw, int(H * self.s))
        self.orb = cv2.ORB_create(700, fastThreshold=12); self.bf = cv2.BFMatcher(cv2.NORM_HAMMING, crossCheck=True)
        self.prev = None; self.Hcum = np.eye(3)   # cur -> repère de la 1re image
        S = np.diag([self.s, self.s, 1.0]); self.S = S; self.Si = np.linalg.inv(S)
    def update(self, im):
        g = cv2.cvtColor(cv2.resize(im, self.size), cv2.COLOR_BGR2GRAY)
        kp, de = self.orb.detectAndCompute(g, None); Hs = np.eye(3)
        if self.prev is not None and de is not None and self.prev[1] is not None and len(kp) > 20:
            ms = self.bf.match(self.prev[1], de)
            if len(ms) > 20:
                a = np.float32([self.prev[0][m.queryIdx].pt for m in ms]); b = np.float32([kp[m.trainIdx].pt for m in ms])
                Hm, inl = cv2.findHomography(b, a, cv2.RANSAC, 3.0)   # cur -> prev
                if Hm is not None and inl is not None and inl.sum() > 15: Hs = Hm
        self.prev = (kp, de)
        Hf = self.Si @ Hs @ self.S       # pleine résolution, cur -> prev
        self.Hcum = self.Hcum @ Hf; self.Hstep = Hf
        return Hf
    def to_ref(self, x, y):
        p = self.Hcum @ np.array([x, y, 1.0]); return p[0] / p[2], p[1] / p[2]
    def from_ref(self, x, y):
        p = np.linalg.inv(self.Hcum) @ np.array([x, y, 1.0]); return p[0] / p[2], p[1] / p[2]
    def prev_to_cur(self, x, y):
        p = np.linalg.inv(self.Hstep) @ np.array([x, y, 1.0]); return p[0] / p[2], p[1] / p[2]

# Suivi rapide du ballon v7 : zoom local + caméra (homographie) + porteur + objets fixes + recherche globale.

def _bt_in_poly(x, y, poly):
    inside = False; n = len(poly); j = n - 1
    for i in range(n):
        xi, yi = poly[i]; xj, yj = poly[j]
        if ((yi > y) != (yj > y)) and (x < (xj - xi) * (y - yi) / ((yj - yi) or 1e-9) + xi): inside = not inside
        j = i
    return inside
def _bt_inflate(poly, m):
    cx = sum(p[0] for p in poly) / len(poly); cy = sum(p[1] for p in poly) / len(poly)
    return [[cx + (p[0] - cx) * m, cy + (p[1] - cy) * m] for p in poly]

def _bt_bg_shift(g0, g1, x, y, W):
    """Déplacement du décor autour de (x,y) entre g0 et g1 (flux optique sur un anneau de points)."""
    r1, r2 = 0.018 * W, 0.045 * W; pts = []
    for a in range(16):
        ang = a * math.pi / 8
        for r in (r1, r2):
            px, py = x + r * math.cos(ang), y + r * math.sin(ang)
            if 2 < px < g0.shape[1] - 3 and 2 < py < g0.shape[0] - 3: pts.append((px, py))
    if len(pts) < 6: return None
    p0 = np.float32(pts).reshape(-1, 1, 2)
    p1, st, err = cv2.calcOpticalFlowPyrLK(g0, g1, p0, None, winSize=(21, 21), maxLevel=3)
    ok = st.reshape(-1) == 1
    if ok.sum() < 6: return None
    d = (p1 - p0).reshape(-1, 2)[ok]
    return np.median(d, axis=0)

class _BallTracker:
    def __init__(self, model, device='mps', W=1280, H=720, fps=30.0, stride=1, poly_fn=None, P=None):
        self.m = model; self.dev = device; self.W = W; self.H = H; self.fps = fps; self.stride = stride
        self.P = dict(crop_frac=0.20, crop_sz=320, full_sz=(1280 if W >= 1600 else 960), verify_s=1.0,
                      body_pen=0.35, far_pen=0.25, static_s=0.6, static_tol=0.010, black_tol=0.03,
                      lost_full=4, max_lost=12, conf_crop=0.08, conf_full=0.06)
        if P: self.P.update(P)
        self.poly_fn = poly_fn
        self.C = int(max(self.P['crop_sz'], min(900, self.P['crop_frac'] * W)))
        self.cm = _BtCam(W, H, 480)
        self.pos = None; self.vel = np.zeros(2); self.lost = 99; self.carrier = None
        self.out = []; self.n_crop = 0; self.n_full = 0; self.since_full = 99
        self.black = []; self.hist = []; self.verify_every = max(8, int(round(self.P['verify_s'] * fps / stride)))
        self._t = 0; self._dk = 1; self.pending = None; self.dbg = False; self.predict_fn = None; self.cm_model = None; self.g = None; self.gprev = None; self.rel = []
    # ---------- détection ----------
    def _pred(self, im, sz, conf, crop=False):
        m = self.cm_model if (crop and getattr(self, 'cm_model', None) is not None) else self.m
        coco = getattr(m, '_coco', False)
        if getattr(self, 'predict_fn', None) is not None: r = self.predict_fn(m, im, sz, conf, False)
        else: r = m.predict(im, imgsz=sz, conf=conf, device=self.dev, verbose=False, half=bool(self.P.get('half')), **(dict(classes=[0, 32]) if coco else {}))[0]
        if r.boxes is None or not len(r.boxes): return [], []
        xy = r.boxes.xywh.cpu().numpy(); cf = r.boxes.conf.cpu().numpy(); cl = r.boxes.cls.cpu().numpy().astype(int)
        bc = 32 if coco else 0
        balls = [(xy[i, 0], xy[i, 1], xy[i, 2], xy[i, 3], float(cf[i])) for i in range(len(cf)) if cl[i] == bc]
        pls = [(xy[i, 0], xy[i, 1] + xy[i, 3] / 2, xy[i, 2], xy[i, 3], float(cf[i])) for i in range(len(cf)) if cl[i] != bc and cf[i] > 0.25]
        return balls, pls
    def _crop_detect(self, im, c):
        C = self.C; x0 = int(min(max(0, c[0] - C / 2), self.W - C)); y0 = int(min(max(0, c[1] - C / 2), self.H - C))
        x0 = max(0, x0); y0 = max(0, y0)
        sub = im[y0:y0 + C, x0:x0 + C]; thr = self.P.get('casc_thr')
        if thr and self.cm_model is not None:   # cascade : petit modèle d'abord, gros seulement s'il hésite
            b, p = self._pred(sub, self.P['crop_sz'], self.P['conf_crop'], crop=True); self.n_small = getattr(self, 'n_small', 0) + 1
            cx, cy = c[0] - x0, c[1] - y0
            if not any(q[4] >= thr and math.hypot(q[0] - cx, q[1] - cy) < 0.05 * self.W for q in b):
                b, p = self._pred(sub, self.P['crop_sz'], self.P['conf_crop'], crop=False); self.n_crop += 1
        else:
            b, p = self._pred(sub, self.P['crop_sz'], self.P['conf_crop'], crop=True); self.n_crop += 1
        return [(x + x0, y + y0, w, h, cf) for x, y, w, h, cf in b], [(x + x0, y + y0, w, h, cf) for x, y, w, h, cf in p]
    def _roi(self, im):
        r = self._roi0(im)
        pg = self.poly_fn(self._t) if self.poly_fn else None
        if pg:   # terrain calibré : on ne cherche que sur le terrain (+ marge, + ciel au-dessus pour les ballons hauts)
            xs = [p[0] * self.W for p in pg]; ys = [p[1] * self.H for p in pg]
            mx = 0.06 * self.W; x0 = max(r[0], int(min(xs) - mx)); x1 = min(r[2], int(max(xs) + mx))
            y0 = max(r[1], int(min(ys) - 0.12 * self.H)); y1 = min(r[3], int(max(ys) + 0.04 * self.H))
            if x1 - x0 > 0.25 * self.W and y1 - y0 > 0.2 * self.H: return (x0, y0, x1, y1)
        return r
    def _roi0(self, im):
        if getattr(self, 'roi', None) is None:
            g = cv2.cvtColor(cv2.resize(im, (self.W // 8, self.H // 8)), cv2.COLOR_BGR2GRAY)
            cols = np.where(g.max(axis=0) > 24)[0]; rows = np.where(g.max(axis=1) > 24)[0]
            if len(cols) and len(rows):
                self.roi = (int(cols[0] * 8), int(rows[0] * 8), int((cols[-1] + 1) * 8), int((rows[-1] + 1) * 8))
            else: self.roi = (0, 0, self.W, self.H)
        return self.roi
    def _full_tiles(self, im):
        """Recherche image entière avec le PETIT modèle : l'image est découpée en carrés (lot unique)."""
        x0, y0, x1, y1 = self._roi(im); C = self.C; st = int(C * 0.8)
        xs = list(range(x0, max(x0 + 1, x1 - C + 1), st)); ys = list(range(y0, max(y0 + 1, y1 - C + 1), st))
        if xs[-1] + C < x1: xs.append(max(x0, x1 - C))
        if ys[-1] + C < y1: ys.append(max(y0, y1 - C))
        offs = [(x, y) for y in ys for x in xs]; tiles = [im[y:y + C, x:x + C] for x, y in offs]
        m = self.cm_model
        if getattr(self, 'predict_fn', None) is not None: rs = self.predict_fn(m, tiles, self.P['crop_sz'], self.P['conf_crop'], True)
        else: rs = m.predict(tiles, imgsz=self.P['crop_sz'], conf=self.P['conf_crop'], device=self.dev, verbose=False)
        balls = []; pls = []
        for (ox, oy), r in zip(offs, rs):
            if r.boxes is None or not len(r.boxes): continue
            xy = r.boxes.xywh.cpu().numpy(); cf = r.boxes.conf.cpu().numpy(); cl = r.boxes.cls.cpu().numpy().astype(int)
            for i in range(len(cf)):
                if cl[i] == 0: balls.append((xy[i, 0] + ox, xy[i, 1] + oy, xy[i, 2], xy[i, 3], float(cf[i])))
                elif cf[i] > 0.25: pls.append((xy[i, 0] + ox, xy[i, 1] + oy + xy[i, 3] / 2, xy[i, 2], xy[i, 3], float(cf[i])))
        def dedup(L, r):
            L = sorted(L, key=lambda q: -q[4]); out = []
            for q in L:
                if all(math.hypot(q[0] - o[0], q[1] - o[1]) > r for o in out): out.append(q)
            return out
        return dedup(balls, 0.01 * self.W), dedup(pls, 0.012 * self.W)
    def _full_detect(self, im):
        self.n_full += 1; self.since_full = 0
        if self.P.get('full_small') and self.cm_model is not None: return self._full_tiles(im)
        x0, y0, x1, y1 = self._roi(im)
        b, p = self._pred(im[y0:y1, x0:x1], self.P['full_sz'], self.P['conf_full'])
        return [(x + x0, y + y0, w, h, c) for x, y, w, h, c in b], [(x + x0, y + y0, w, h, c) for x, y, w, h, c in p]
    # ---------- filtres ----------
    def _round(self, b):
        return not (b[3] < 0.72 * b[2] and b[2] < 15 * self.W / 1280.0)      # trait au sol
    def _body(self, b, pls):
        for p in pls:
            w, h = p[2], p[3]
            if abs(b[0] - p[0]) < 0.42 * w and (p[1] - h) - 0.05 * h < b[1] < p[1] - 0.30 * h: return True
        return False
    def _pnear(self, b, pls, r):
        return any(math.hypot(p[0] - b[0], p[1] - b[1]) < r * self.W for p in pls)
    def _black(self, b):
        rx, ry = self.cm.to_ref(b[0], b[1]); tol = self.P['black_tol'] * self.W
        return any(math.hypot(rx - q[0], ry - q[1]) < tol for q in self.black)
    def _ok_pos(self, x, y, t):
        pg = self.poly_fn(t) if self.poly_fn else None
        if not pg: return True
        return _bt_in_poly(x / self.W, y / self.H, _bt_inflate(pg, 1.12))
    def _orange(self, b):
        """Plot / pointillé orange-jaune du terrain synthétique (le ballon est clair, peu saturé)."""
        im = getattr(self, '_im', None)
        if im is None: return False
        r = max(2, int(0.3 * b[2])); x, y = int(b[0]), int(b[1])
        p = im[max(0, y - r):y + r + 1, max(0, x - r):x + r + 1]
        if p.size == 0: return False
        h = cv2.cvtColor(p, cv2.COLOR_BGR2HSV).reshape(-1, 3)
        top = h[np.argsort(-h[:, 2].astype(int))[:max(1, len(h) // 3)]]
        H = float(np.median(top[:, 0])); S = float(np.median(top[:, 1]))
        return 6 <= H <= 27 and S >= 105
    def _contrast(self, b):
        """Le ballon est nettement plus clair que la pelouse autour (pointillés, chaussures, ombres : non)."""
        im = getattr(self, '_im', None)
        if im is None: return 255.0
        r = max(2, int(0.0045 * self.W)); x, y = int(b[0]), int(b[1])
        p = im[max(0, y - r):y + r + 1, max(0, x - r):x + r + 1]; R = 4 * r
        q = im[max(0, y - R):y + R + 1, max(0, x - R):x + R + 1]
        if p.size == 0 or q.size == 0: return 255.0
        v = p.max(axis=2).reshape(-1); top = np.sort(v)[-max(1, len(v) // 4):]
        gv = np.median(q.max(axis=2))
        return float(np.median(top) - gv)
    def _feet(self, b, pls):
        return any(abs(b[0] - p[0]) < 0.6 * p[2] and p[1] - 0.25 * p[3] < b[1] < p[1] + 0.08 * p[3] for p in pls)
    def _filt(self, balls, t, pls=None, track=False, near=None):
        out = []
        for b in balls:
            if not (b[2] < 0.03 * self.W and self._round(b) and not self._black(b) and self._ok_pos(b[0], b[1], t)): continue
            if self._orange(b):
                b = (b[0], b[1], b[2], b[3], b[4] - self.P.get('orange_pen', 0.35))
                if b[4] < 0.03: continue
            tk = track or (near is not None and math.hypot(b[0] - near[0], b[1] - near[1]) < 0.05 * self.W)
            lp = self.P.get('low_pen_trk', 0.2) if tk else self.P.get('low_pen', 0.6)
            if lp:
                ct = self._contrast(b); lo, hi = self.P.get('ct_lo', 15), self.P.get('ct_hi', 40)
                if ct < hi:
                    b = (b[0], b[1], b[2], b[3], b[4] - lp * min(1.0, (hi - ct) / (hi - lo)))
                    if b[4] < 0.03: continue
            if pls and b[4] < 0.5 and self._feet(b, pls):     # chaussure blanche ? (le vrai ballon y est plus sûr)
                fp = self.P.get('feet_pen', 0.2) * (1.0 if b[4] < 0.35 else 0.5)
                b = (b[0], b[1], b[2], b[3], b[4] - fp)
                if b[4] < self.P.get('feet_min', 0.1): continue
            out.append(b)
        return out
    # ---------- sortie ----------
    def _add(self, x, y, w, h, c, k):
        rx, ry = self.cm.to_ref(x, y)
        self.out.append({"si": getattr(self, 'si', 0), "t": self._t, "x": float(x), "y": float(y), "w": float(w), "h": float(h), "c": float(c), "k": k,
                         "rx": float(rx), "ry": float(ry), "Hi": np.linalg.inv(self.cm.Hcum)})
        self.hist.append((rx, ry, k))
    def _accept(self, b, pls, reset_vel=False):
        newp = np.array(b[:2], dtype=float)
        if self.pos is not None and self.lost == 0 and not reset_vel and self.gprev is not None:
            d = _bt_bg_shift(self.gprev, self.g, self.pos[0], self.pos[1], self.W)
            self.rel.append(None if d is None else (newp - self.pos - d))
        else: self.rel.append(None)
        if self.pos is not None and not reset_vel:
            prevc = np.array(self.cm.prev_to_cur(*self.pos)) if self.lost == 0 else None
            if prevc is not None:
                v = (newp - prevc) / max(1, self._dk); self.vel = 0.5 * self.vel + 0.5 * v
            else: self.vel = np.zeros(2)
        else: self.vel = np.zeros(2)
        vm = 0.022 * self.W * self.stride; nv = np.linalg.norm(self.vel)
        if nv > vm: self.vel *= vm / nv
        self.pos = newp; self.lost = 0
        self._add(newp[0], newp[1], b[2], b[3], b[4], 'd')
        self._remember_carrier(pls)
        self._static_check(pls)
    def _static_check(self, pls):
        """Le « ballon » ne bouge pas par rapport à la pelouse autour de lui (~0,5 s), sans joueur proche = objet fixe."""
        n = max(6, int(self.P['static_s'] * self.fps / self.stride)); r = self.rel[-n:]
        if len(r) < n: return
        v = [q for q in r if q is not None]
        if len(v) < 0.6 * n: return
        net = float(np.linalg.norm(np.sum(v, axis=0))); med = float(np.median([np.linalg.norm(q) for q in v]))
        if net > 0.004 * self.W or med > 0.0025 * self.W: return
        if any(math.hypot(p[0] - self.pos[0], p[1] - self.pos[1]) < self.P.get('still_near', 0.8) * p[3] for p in pls): return
        rx, ry = self.cm.to_ref(*self.pos)
        recent = [e for e in self.out[-n:] if e['k'] == 'd']
        if len(recent) < 0.6 * n or max(math.hypot(e['rx'] - rx, e['ry'] - ry) for e in recent) > self.P.get('static_rad', 0.025) * self.W: return; self.black.append((rx, ry)); self.rel = []
        if self.dbg: print('NOIRE', round(self._t, 2), round(self.pos[0] / self.W, 3), round(self.pos[1] / self.H, 3), flush=True)
        k = 0; tol = 0.4 * self.P['black_tol'] * self.W
        while self.out and (k < n and self.out[-1]['k'] == 'd' or math.hypot(self.out[-1]['rx'] - rx, self.out[-1]['ry'] - ry) < tol):
            self.out.pop(); k += 1
        self.lost = 99; self.since_full = 99; self.carrier = None; self.pos = None
    def _remember_carrier(self, pls):
        self.carrier = None
        if not pls: return
        p = min(pls, key=lambda q: math.hypot(q[0] - self.pos[0], (q[1] - self.pos[1]) * 1.5))
        if math.hypot(p[0] - self.pos[0], p[1] - self.pos[1]) < max(1.6 * p[3], 0.03 * self.W): self.carrier = (p[0], p[1])
    def _follow_carrier(self, pls):
        if self.carrier is None or not pls: return None
        cx, cy = self.cm.prev_to_cur(*self.carrier)
        p = min(pls, key=lambda q: math.hypot(q[0] - cx, q[1] - cy))
        if math.hypot(p[0] - cx, p[1] - cy) > 0.05 * self.W: return None
        self.carrier = (p[0], p[1]); return p
    def _check_pending(self, im, t):
        """Candidats en attente (5 images) : on garde celui qui bouge par rapport à la pelouse ; immobile = objet fixe."""
        pd = self.pending; pd['age'] += 1
        if pd['age'] < 5: return False
        self.pending = None; good = []
        for c in pd['cands']:
            d = _bt_bg_shift(pd['g'], self.g, c['x'], c['y'], self.W)
            if d is None: x, y = self.cm.from_ref(c['rx'], c['ry'])
            else: x, y = c['x'] + d[0], c['y'] + d[1]
            balls, pls = self._crop_detect(im, (x, y)); balls = self._filt(balls, t, pls, near=(x, y))
            near = [b for b in balls if math.hypot(b[0] - x, b[1] - y) < 0.06 * self.W]
            if not near: continue
            b = max(near, key=lambda q: q[4] - 2 * math.hypot(q[0] - x, q[1] - y) / self.W)
            mv = math.hypot(b[0] - x, b[1] - y)
            if mv < 0.004 * self.W and not self._pnear(b, pls, 0.04):
                self.black.append((c['rx'], c['ry']))
                if self.dbg: print('NOIRE-confirm', round(self._t, 2), round(x / self.W, 3), round(y / self.H, 3), flush=True)
                continue
            good.append((b[4] + 0.5 * c['c'] - (self.P['body_pen'] if self._body(b, pls) else 0), b, pls))
        if not good: return False
        s, b, pls = max(good, key=lambda q: q[0])
        self.pos = None; self.lost = 0; self._accept(b, pls, reset_vel=True); return True
    def _propose(self, bs):
        if not isinstance(bs, list): bs = [bs]
        cs = []
        for b in bs[:3]:
            rx, ry = self.cm.to_ref(b[0], b[1]); cs.append({'rx': rx, 'ry': ry, 'x': b[0], 'y': b[1], 'c': b[4]})
        self.pending = {'cands': cs, 'age': 0, 'g': self.g}
    def _boot_step(self, im, t):
        """Départ : 3 recherches image entière espacées (~0,15 s) ; on garde le candidat présent sur plusieurs
        images, qui bouge par rapport à la pelouse, près du jeu (pas une chaussure, un plot ou un pointillé)."""
        bs = getattr(self, 'boot', None)
        if bs is None: bs = self.boot = []; self.boot_k = 0
        self.boot_k += 1
        gapf = max(2, int(round(0.15 * self.fps / self.stride)))
        if bs and self.boot_k - bs[-1]['k'] < gapf: return False
        balls, pls = self._full_detect(im); balls = self._filt(balls, t, pls)
        bs.append({'k': self.boot_k, 't': t, 'pls': pls, 'g': self.g,
                   'c': [(b, self.cm.to_ref(b[0], b[1])) for b in balls]})
        if len(bs) < 3: return False
        last = bs[-1]; best = None; bsc = -9
        for b, (rx, ry) in last['c']:
            sup = 0; still = 0
            for e in bs[:-1]:
                dt = last['t'] - e['t']; lim = 0.012 * self.W + 0.9 * self.W * dt
                near = [q for q in e['c'] if math.hypot(q[1][0] - rx, q[1][1] - ry) < lim]
                if near:
                    sup += 1
                    if min(math.hypot(q[1][0] - rx, q[1][1] - ry) for q in near) < 0.003 * self.W: still += 1
            pls_ = last['pls']
            s = b[4] + 0.22 * sup
            s += 0.04 * min(sum(1 for p in pls_ if math.hypot(p[0] - b[0], p[1] - b[1]) < 0.12 * self.W), 5)
            s -= self.P['body_pen'] if self._body(b, pls_) else 0
            s -= 0 if self._pnear(b, pls_, 0.08) else self.P['far_pen']
            if still >= 2 and not self._pnear(b, pls_, 0.03): s -= 0.5          # immobile sur la pelouse = objet fixe
            if s > bsc: bsc = s; best = b
        self.boot = None
        if best is None or bsc < 0.25:
            self.boot = []; self.boot_k = 0; return False                       # rien de sûr : on recommence plus loin
        self._accept(best, last['pls'], reset_vel=True); return True
    # ---------- une image ----------
    def skip_next(self):
        """Ballon bien vu, net et lent : on peut sauter l'image suivante (elle sera interpolée)."""
        if not self.P.get('adaptive') or self.lost != 0 or self.pos is None or self.pending is not None: return False
        if self._dk > 1 or self.since_full >= self.verify_every - 2: return False
        r = [p for p in self.out[-3:] if p['k'] == 'd']
        if len(r) < 3 or min(p['c'] for p in r) < self.P.get('skip_conf', 0.55): return False
        return float(np.linalg.norm(self.vel)) < self.P.get('skip_v', 0.006) * self.W
    def step(self, im, t, dk=1):
        self.si = getattr(self, 'si', -1) + 1
        n0 = len(self.out)
        self._step(im, t, dk)
        if self.P.get('back', True):
            if getattr(self, 'buf', None) is None:
                import collections
                fb = im.nbytes; self.buf = collections.deque(maxlen=max(4, min(int(self.P.get('back_s', 1.5) * self.fps / self.stride), int(self.P.get('back_mb', 450) * 1e6 / fb))))
            self.buf.append((self.si, im, self.cm.Hcum.copy(), t, self._dk))
            if len(self.out) > n0 and self.out[-1]['k'] == 'd' and self.out[-1]['si'] == self.si: self._backfill()
    def _backfill(self):
        """Le ballon vient d'être (re)trouvé : on remonte le temps image par image (zoom) pour combler le trou derrière."""
        cur = self.out[-1]; prevd = -1
        for e in reversed(self.out[:-1]):
            if e['k'] == 'd': prevd = e['si']; break
        if prevd == cur['si'] - 1: return
        have = {e['si']: e for e in self.out if e['si'] > prevd and e['si'] < cur['si']}
        frames = [f for f in self.buf if prevd < f[0] < cur['si']]
        if not frames: return
        saveH = self.cm.Hcum; save_t = self._t; save_im = self._im
        r = np.array([cur['rx'], cur['ry']]); vr = np.zeros(2); miss = 0; new = []
        for si, im, Hc, t, dk in reversed(frames):
            Hi = np.linalg.inv(Hc); q = Hi @ np.array([r[0] + vr[0], r[1] + vr[1], 1.0]); pred = (q[0] / q[2], q[1] / q[2])
            self.cm.Hcum = Hc; self._t = t; self._im = im
            balls, pls = self._crop_detect(im, pred); balls = self._filt(balls, t, pls, track=True)
            gate = 0.05 * self.W + 0.02 * self.W * miss; best = None; bs = -1e9
            for b in balls:
                d = math.hypot(b[0] - pred[0], b[1] - pred[1])
                if d > gate: continue
                sc = b[4] - 0.8 * d / gate - (self.P['body_pen'] if self._body(b, pls) else 0)
                if sc > bs: bs = sc; best = b
            if best is None or bs < self.P.get('back_min', 0.05):
                miss += 1
                if miss >= self.P.get('back_miss', 3): break
                r = r + vr; vr *= 0.7; continue
            p = Hc @ np.array([best[0], best[1], 1.0]); rn = np.array([p[0] / p[2], p[1] / p[2]])
            vstep = (rn - r) / max(1, miss + 1)
            vr = vstep if not new else 0.5 * vr + 0.5 * vstep
            r = rn; miss = 0
            new.append({"si": si, "t": t, "x": float(best[0]), "y": float(best[1]), "w": float(best[2]), "h": float(best[3]), "c": float(best[4]),
                        "k": "d", "rx": float(rn[0]), "ry": float(rn[1]), "Hi": Hi, "bk": 1})
        self.cm.Hcum = saveH; self._t = save_t; self._im = save_im
        if not new: return
        self.n_back = getattr(self, 'n_back', 0) + len(new)
        repl = {e['si']: e for e in new}
        keep = [e for e in self.out if e['si'] not in repl]
        self.out = sorted(keep + new, key=lambda e: e['t'])
    def _step(self, im, t, dk=1):
        self._dk = dk; self._t = t; self._im = im; self.cm.update(im); self.since_full += 1
        self.gprev = self.g; self.g = cv2.cvtColor(im, cv2.COLOR_BGR2GRAY)
        if self.pending is not None and self._check_pending(im, t): return
        if self.carrier is not None and self.lost == 0: pass
        if self.pos is not None and self.lost < 99:
            pred = np.array(self.cm.prev_to_cur(*self.pos)) + self.vel * self._dk
        else: pred = None
        # 1) contrôle global périodique (évite de rester accroché à un faux)
        if pred is not None and self.lost == 0 and self.since_full >= self.verify_every:
            balls, pls = self._full_detect(im); balls = self._filt(balls, t, pls, near=pred)
            balls = [(b[0], b[1], b[2], b[3], b[4] - (self.P['body_pen'] if self._body(b, pls) else 0)) for b in balls]
            if balls:
                near = [b for b in balls if math.hypot(b[0] - pred[0], b[1] - pred[1]) < 0.04 * self.W]
                top = max(balls, key=lambda b: b[4]); cur = max(near, key=lambda b: b[4]) if near else None
                pick = None
                if cur is not None and cur[4] >= top[4] - 0.25: pick = cur
                elif (top[4] >= 0.45 and (cur is None or top[4] > cur[4] + 0.25) and (top[4] >= 0.7 or self._pnear(top, pls, 0.06))
                      and not (self.carrier is not None and top[4] < 0.7)):
                    pick = top
                if pick is not None:
                    if pick is cur: self._accept(pick, pls); return
                    self._propose(pick)
        # 2) suivi local (zoom)
        if pred is not None and self.lost < self.P['max_lost']:
            balls, pls = self._crop_detect(im, pred); balls = self._filt(balls, t, pls, track=self.lost <= 2)
            gate = 0.06 * self.W + 0.02 * self.W * min(self.lost, 6)
            best = None; bs = -1e9
            for b in balls:
                d = math.hypot(b[0] - pred[0], b[1] - pred[1])
                if d > gate: continue
                s = b[4] - 0.8 * d / gate - (self.P['body_pen'] if self._body(b, pls) else 0)
                if s > bs: bs = s; best = b
            if best is not None: self._accept(best, pls); return
            self.lost += 1; self.rel.append(None)
            car = self._follow_carrier(pls)
            if car is not None and self.lost >= 2:
                self.pos = np.array([car[0], car[1] - car[3] * 0.08]); self.vel = np.zeros(2)
                self._add(self.pos[0], self.pos[1], 0, 0, 0, 'p')
            else:
                self.pos = pred; self.vel *= 0.6
                self._add(pred[0], pred[1], 0, 0, 0, 'i')
            if self.lost < self.P['lost_full'] or self.since_full < 4: return
        # 3) recherche globale
        if self.pos is not None and self.since_full < 3: return
        if self.P.get('boot', True) and not self.out and self.pos is None and self.pending is None:
            if self._boot_step(im, t): return
            return
        balls, pls = self._full_detect(im); balls = self._filt(balls, t, pls)
        if not balls:
            if self.pos is not None: self.lost += 1
            return
        ref = pred if pred is not None else None
        def score(b):
            s = b[4] + 0.04 * min(sum(1 for p in pls if math.hypot(p[0] - b[0], p[1] - b[1]) < 0.12 * self.W), 5)
            s -= self.P['body_pen'] if self._body(b, pls) else 0
            s -= 0 if self._pnear(b, pls, 0.08) else self.P['far_pen']
            if ref is not None and self.lost < 99: s -= 0.4 * math.hypot(b[0] - ref[0], b[1] - ref[1]) / self.W
            return s
        ranked = sorted(balls, key=score, reverse=True); best = ranked[0]
        if best[4] < 0.15 and self.pos is None: return
        if self.pending is None and (self.pos is None or not self._pnear(best, pls, 0.06)):
            top = [b for b in ranked if score(b) >= score(best) - 0.35 and b[4] >= 0.15][:3]
            self._propose(top); return
        self.carrier = None; self.lost = 0 if self.pos is None else self.lost
        self.pos = None; self._accept(best, pls, reset_vel=True)

def _bt_finalize(out, W, H, fps, stride=1):
    best = {}
    for p in out:   # une seule position par image (détection prioritaire)
        k = round(p["t"] * fps); q = best.get(k)
        if q is None or (q["k"] != "d" and p["k"] == "d") or (q["k"] == p["k"] == "d" and p.get("bk") and not q.get("bk") and False): best[k] = p
    pts = [best[k] for k in sorted(best)]; res = []; run = []; last = None
    for p in pts:
        if p["k"] == "i": run.append(dict(p)); continue
        if run and last is not None and run[-1]["t"] - run[0]["t"] <= 1.6:
            for q in run:
                u = (q["t"] - last["t"]) / max(1e-6, p["t"] - last["t"])
                rx = last["rx"] + (p["rx"] - last["rx"]) * u; ry = last["ry"] + (p["ry"] - last["ry"]) * u
                v = q["Hi"] @ np.array([rx, ry, 1.0]); q["x"] = v[0] / v[2]; q["y"] = v[1] / v[2]
            res += run
        run = []; res.append(p); last = p
    if res:   # images sautées (pas 2 ou saut adaptatif) : interpolation
        full = [res[0]]
        for a, b in zip(res, res[1:]):
            gap = b["t"] - a["t"]
            if 1.5 / fps < gap <= 3.1 * stride / fps:
                n = int(round(gap * fps))
                for s_ in range(1, n):
                    u = s_ / n; q = dict(b); q["t"] = a["t"] + gap * u
                    q["x"] = a["x"] + (b["x"] - a["x"]) * u; q["y"] = a["y"] + (b["y"] - a["y"]) * u
                    q["k"] = b["k"] if b["k"] == a["k"] else "i"; full.append(q)
            full.append(b)
        res = full
    o = []
    for p in res:
        o.append({"t": round(float(p["t"]), 3), "x": round(float(p["x"]) / W, 4), "y": round(float(p["y"]) / H, 4),
                  "w": round(float(max(p["w"], 0.008 * W)) / W, 4), "h": round(float(max(p["h"], 0.008 * W)) / H, 4),
                  "c": round(float(p["c"]), 2), "k": p["k"]})
    return o


# s85 : RATTRAPAGE BALLON (ballon haut dans le ciel / les arbres, marquages au sol qui trompent) — seulement si le suivi normal n'a presque rien vu.
def _bt_cands(im, g0, H0, g2, H2, model, pred, W, H, conf=.12, top=4):
    """petites zones qui bougent par rapport au décor (caméra compensée), puis l'IA regarde seulement ces zones (300 px)"""
    sc = .5; S = np.diag([sc, sc, 1.]); Si = np.linalg.inv(S); g1 = cv2.cvtColor(cv2.resize(im, None, fx=sc, fy=sc, interpolation=cv2.INTER_AREA), cv2.COLOR_BGR2GRAY); D = None
    for g, M in ((g0, H0), (g2, H2)):
        if g is None: continue
        w = cv2.warpPerspective(g, S @ M @ Si, (g1.shape[1], g1.shape[0]), borderMode=cv2.BORDER_CONSTANT, borderValue=0); ok = cv2.warpPerspective(np.full_like(g, 255), S @ M @ Si, (g1.shape[1], g1.shape[0]))
        d = cv2.subtract(cv2.erode(cv2.absdiff(g1, w), None, iterations=0), cv2.absdiff(cv2.dilate(g1, np.ones((3, 3))), cv2.erode(g1, np.ones((3, 3)))) // 4); d[ok < 255] = 0; D = d if D is None else cv2.min(D, d)
    if D is None: return []
    n, lb, st, ce = cv2.connectedComponentsWithStats((D > 14).astype(np.uint8)); lim = .016 * W * sc; B = []
    for i in range(1, n):
        x, y, w, h, ar = st[i]
        if ar < 3 or max(w, h) > lim or max(w, h) > 3.2 * min(w, h): continue
        B.append((float(D[y:y + h, x:x + w].max()) * min(1, ar / 8), ce[i][0] / sc, ce[i][1] / sc))
    B.sort(reverse=True); B = B[:40]; C = 300; off = []
    while B and len(off) < top:
        best = max(B, key=lambda q: q[0] + .3 * sum(o[0] for o in B if abs(o[1] - q[1]) < 130 and abs(o[2] - q[2]) < 130)); x0 = int(min(max(0, best[1] - C / 2), W - C)); y0 = int(min(max(0, best[2] - C / 2), H - C)); off.append((x0, y0)); B = [q for q in B if not (x0 + 15 < q[1] < x0 + C - 15 and y0 + 15 < q[2] < y0 + C - 15)]
        B = [q for q in B if q is not best]
    L = []
    for (x0, y0), r in zip(off, pred(model, [im[y:y + C, x:x + C] for x, y in off], 320, conf) if off else []):
        for b in r.boxes:
            if int(b.cls) == 0: x, y, w, h = [float(v) for v in b.xywh[0]]; L.append((x + x0, y + y0, w, h, float(b.conf)))
    L.sort(key=lambda q: -q[4]); out = []
    for q in L:
        if all(math.hypot(q[0] - o[0], q[1] - o[1]) > .006 * W for o in out): out.append(q)
    return out[:10]
def _bt_rescue(path, model, pred, t0=0., t1=1e9, hz=10., dbg=False):
    cap = cv2.VideoCapture(str(path)); fps = cap.get(5) or 25.; W, H = int(cap.get(3)), int(cap.get(4)); st = max(1, int(round(fps / hz))); cam = _BtCam(W, H, 640); F = []; k = 0; Q = []; J = []
    def one(c, p, n):
        I = np.linalg.inv(c[3]); R = lambda x, y: (lambda v: (v[0] / v[2], v[1] / v[2]))(c[3] @ np.array([x, y, 1.]))
        L = _bt_cands(c[1], p[2] if p else None, I @ p[3] if p else None, n[2] if n else None, I @ n[3] if n else None, model, pred, W, H); F.append((c[0], [(*q, *R(q[0], q[1])) for q in L]))
    if t0 > .02: cap.set(cv2.CAP_PROP_POS_MSEC, t0 * 1000)
    while True:
        ok, im = cap.read()
        if not ok: break
        t = t0 + k / fps; k += 1
        if t > t1: break
        if (k - 1) % st: continue
        cam.update(im); J.append((t, cv2.imencode('.jpg', im, [1, 92])[1], cam.Hcum.copy())); Q.append((t, im, cv2.cvtColor(cv2.resize(im, None, fx=.5, fy=.5, interpolation=cv2.INTER_AREA), cv2.COLOR_BGR2GRAY), cam.Hcum.copy()))
        if len(Q) > 1: one(Q[-2], Q[-3] if len(Q) > 2 else None, Q[-1])
        Q = Q[-2:]
    if len(Q) > 1: one(Q[-1], Q[-2], None)
    cap.release(); N = []
    for i, (t, L) in enumerate(F):
        for q in L:
            same = sum(1 for j, (u, M) in enumerate(F) if abs(j - i) > 1 and abs(u - t) < 2.5 and any(math.hypot(q[5] - o[5], q[6] - o[6]) < .007 * W for o in M)); tot = sum(1 for j, (u, M) in enumerate(F) if abs(j - i) > 1 and abs(u - t) < 2.5)
            N.append(dict(i=i, t=t, q=q, fix=same / max(1, tot)))
    N.sort(key=lambda n: n['i'])
    for a, n in enumerate(N):
        s0 = n['q'][4] - .15 - 1.2 * max(0, n['fix'] - .12); n['s'] = s0; n['p'] = None; n['v'] = None
        for m in N[:a]:
            dt = n['t'] - m['t']
            if not 0 < dt <= .75: continue
            v = ((n['q'][5] - m['q'][5]) / dt / W, (n['q'][6] - m['q'][6]) / dt / W); sp = math.hypot(*v)
            if sp > 1.1: continue
            c = .10 * (dt * hz - 1) + .12 * sp
            if m['v'] is not None: c += .35 * min(1.5, math.hypot(v[0] - m['v'][0], v[1] - m['v'][1]))
            if m['s'] + s0 - c > n['s']: n['s'] = m['s'] + s0 - c; n['p'] = m; n['v'] = v
    if not N: return []
    b = max(N, key=lambda n: n['s']); tr = []
    while b: tr.append(b); b = b['p']
    tr = tr[::-1]
    if dbg: print('score', round(max(n['s'] for n in N), 2), [(round(n['t'], 1), int(n['q'][0]), int(n['q'][1]), round(n['q'][4], 2), round(n['fix'], 2)) for n in tr])
    if len(tr) < 4 or tr[-1]['s'] < .8: return []
    pt = {}                                               # image -> (x, y, w, h, conf, xref, yref)
    for n in tr: pt[n['i']] = n['q']
    TT = [f[0] for f in F]; C = 300
    def look(i, px, py, tol):
        im = cv2.imdecode(J[i][1], 1); x0 = int(min(max(0, px - C / 2), W - C)); y0 = int(min(max(0, py - C / 2), H - C)); R = J[i][2]; best = None
        for b in pred(model, [im[y0:y0 + C, x0:x0 + C]], 320, .08)[0].boxes:
            if int(b.cls): continue
            x, y, w, h = [float(v) for v in b.xywh[0]]; x += x0; y += y0; d = math.hypot(x - px, y - py); v = R @ np.array([x, y, 1.]); r = (v[0] / v[2], v[1] / v[2])
            fx = sum(1 for j, q in pt.items() if abs(j - i) > 1 and math.hypot(q[5] - r[0], q[6] - r[1]) < .003 * W)
            sc = float(b.conf) - .5 * d / tol
            if d < tol and sc > 0 and (best is None or sc > best[0]): best = (sc, (x, y, w, h, float(b.conf), *r))
        return best and best[1]
    def ext(step):
        ks = sorted(pt); i = ks[-1] if step > 0 else ks[0]; miss = 0; j = i + step
        while 0 <= j < len(F) and miss < 6:
            ks = sorted(pt, reverse=step > 0); a0 = ks[0]; a1 = next((q for q in ks[1:] if abs(TT[q] - TT[a0]) >= .15), ks[min(1, len(ks) - 1)]); dt = TT[a0] - TT[a1]; g = TT[j] - TT[a0]
            v = [(pt[a0][5 + c] - pt[a1][5 + c]) / dt if dt else 0 for c in (0, 1)]; f = 1 / (1 + .8 * miss)
            z = np.linalg.inv(J[j][2]) @ np.array([pt[a0][5] + v[0] * g * f, pt[a0][6] + v[1] * g * f, 1.]); px, py = z[0] / z[2], z[1] / z[2]
            q = look(j, px, py, (.028 + .012 * miss) * W) if -20 < px < W + 20 and -20 < py < H + 20 else None
            if q: pt[j] = q; miss = 0
            else: miss += 1
            j += step
    def fill():
        ks = sorted(pt)
        for a0, a1 in zip(ks, ks[1:]):
            for j in range(a0 + 1, a1):
                u = (TT[j] - TT[a0]) / (TT[a1] - TT[a0]); z = np.linalg.inv(J[j][2]) @ np.array([pt[a0][5] * (1 - u) + pt[a1][5] * u, pt[a0][6] * (1 - u) + pt[a1][6] * u, 1.]); q = look(j, z[0] / z[2], z[1] / z[2], .03 * W)
                if q: pt[j] = q
    fill(); ext(1); ext(-1)
    if dbg: print('prolongé', len(tr), '->', len(pt), '/', len(F), [(round(TT[i], 1), int(pt[i][0]), int(pt[i][1]), round(pt[i][4], 2)) for i in sorted(pt)])
    return [dict(t=TT[i], x=pt[i][0] / W, y=pt[i][1] / H, w=pt[i][2] / W, h=pt[i][3] / H, c=pt[i][4]) for i in sorted(pt)]

def _bt_dense(R, fps):
    """points du rattrapage (10/s) -> un point par image ; trous <= 0,8 s estimés"""
    if not R: return []
    f = lambda q, t, k: {"t": round(float(t), 3), "x": round(q["x"], 4), "y": round(q["y"], 4), "w": round(max(q["w"], .008), 4), "h": round(max(q["h"], .008), 4), "c": round(q["c"], 2), "k": k}
    o = [f(R[0], R[0]["t"], "d")]
    for a, b in zip(R, R[1:]):
        g = b["t"] - a["t"]; n = int(round(g * fps))
        if 1 < n and g <= .8:
            for z in range(1, n):
                u = z / n; q = dict(b); q["x"] = a["x"] + (b["x"] - a["x"]) * u; q["y"] = a["y"] + (b["y"] - a["y"]) * u; o.append(f(q, a["t"] + g * u, "d" if g < .15 else "i"))
        o.append(f(b, b["t"], "d"))
    return o

def _bt_suspect(raw, W):
    """instants où le « ballon » suivi est douteux : collé au décor (caméra compensée) ou détections faibles"""
    d = sorted([p for p in raw if p["k"] == "d" and "rx" in p], key=lambda p: p["t"]); out = []
    for p in d:
        n = [q for q in d if abs(q["t"] - p["t"]) <= .5]; m = np.mean([q["c"] for q in n])
        if m < .42 or (len(n) >= 4 and n[-1]["t"] - n[0]["t"] >= .45 and (max(np.ptp([q["rx"] for q in n]), np.ptp([q["ry"] for q in n])) < .009 * W)): out.append(p["t"])
    return np.array(out)

def _bt_merge(pts, fx, R, fps):
    """le suivi normal garde la main partout où il est sûr ; le rattrapage comble les trous, les moments douteux, et gagne en cas de désaccord s'il est plus sûr"""
    D = _bt_dense(R, fps); dt = np.array([p["t"] for p in D]); dc = np.array([p["c"] for p in D]); nd = [p for p in pts if p["k"] == "d"]; at = np.array([p["t"] for p in nd]); ac = np.array([p["c"] for p in nd])
    def lost(p):
        if len(fx) and np.abs(fx - p["t"]).min() < .12: return True
        j = int(np.abs(dt - p["t"]).argmin()); q = D[j]
        if abs(q["t"] - p["t"]) > .05 or math.hypot(q["x"] - p["x"], q["y"] - p["y"]) < .03: return False
        return dc[np.abs(dt - p["t"]) <= .5].mean() > ac[np.abs(at - p["t"]) <= .5].mean() + .03
    good = [p for p in nd if not lost(p)]; gt = np.array([p["t"] for p in good]); gi = set(id(p) for p in good)
    N = [p for p in D if not len(gt) or np.abs(gt - p["t"]).min() > .12]; nt = np.array([p["t"] for p in N])
    if not len(nt): return pts, 0
    keep = [p for p in pts if id(p) in gi or (np.abs(nt - p["t"]).min() > .12 and not (p["k"] == "d" and np.abs(nt - p["t"]).min() < .7))]
    return sorted(keep + N, key=lambda p: p["t"]), len(N)

def _bt_repair(pts, raw, src, big, pfn, t0, t1, W, fps, job, label):
    fx = _bt_suspect(raw, W); span = max(.1, t1 - t0)
    d = [p for p in raw if p["k"] == "d"]; at = np.array([p["t"] for p in d]); ac = np.array([p["c"] for p in d]); n = len(set(round(p["t"], 2) for p in raw))
    sure = sum(1 for x in at if ac[np.abs(at - x) <= .5].mean() >= .42) / max(1, n, int(span * fps / max(1, int(round(fps / 15.)))) )   # part d'images où le ballon est sûr (vidéos réussies : 0,46 à 0,79 ; ratées : < 0,21)
    if sure >= .35: return pts
    tw = _bttime.time(); nb = [0]; est = max(1., span * 10. * 1.6)   # s86 : la recherche approfondie avance aussi dans la barre
    def _p(m, T, sz, cf):
        nb[0] += 1; _s86_ball(job, .85 + .14 * min(1., nb[0] / est), label)
        return pfn(m, T, sz, cf, True)
    R = _bt_rescue(src, big, _p, t0, t1)
    if '_BT_LOG' in globals(): globals()['_BT_LOG'](R)
    if len(R) < 6 or np.mean([r["c"] for r in R]) < .33: print("BALLON s85 : rattrapage sans résultat (%.1f s)" % (_bttime.time() - tw), flush=True); return pts
    o, n = _bt_merge(pts, fx, R, fps)
    print("BALLON s85 : %d images rattrapées (%d suspectes) en %.1f s" % (n, len(fx), _bttime.time() - tw), flush=True)
    return o


_BALL_MODELS = {}
def _ball_models():
    """Détecteur foot (classe 0 = ballon) en PyTorch, chargé une fois (zooms 320 + image entière)."""
    from ultralytics import YOLO
    if "big" not in _BALL_MODELS:
        m = YOLO(str(BASE / "football-player-detection.pt")); m._coco = False; _BALL_MODELS["big"] = m
    return _BALL_MODELS["big"], None

def _bt_orange_field(src, t0, t1):
    """le terrain porte-t-il des lignes orange (foot américain…) ? part de pixels orange dans la pelouse > 0,4 %"""
    c = cv2.VideoCapture(str(src)); best = 0.
    for u in (.1, .5, .9):
        c.set(cv2.CAP_PROP_POS_MSEC, (t0 + (t1 - t0) * u) * 1000.); ok, im = c.read()
        if not ok: continue
        im = cv2.resize(im, (1280, 720)); h = cv2.cvtColor(im, cv2.COLOR_BGR2HSV); g = ((h[..., 0] > 33) & (h[..., 0] < 90) & (h[..., 1] > 40)).astype(np.uint8)
        p = cv2.erode(cv2.morphologyEx(g, cv2.MORPH_CLOSE, np.ones((25, 25), np.uint8)), np.ones((9, 9), np.uint8))
        if p.sum() < 50000: continue
        l = cv2.cvtColor(im, cv2.COLOR_BGR2LAB).astype(int); m = np.median(l[p > 0], 0)
        best = max(best, float(((p > 0) & (l[..., 1] > m[1] + 8) & (l[..., 2] > m[2] + 4) & (h[..., 0] < 30) & (h[..., 1] > 70)).sum()) / float(p.sum()))
    c.release(); return best > .004

def _bt_not_orange(r):
    """retire d'un résultat les « ballons » de la couleur des tirets orange (indice de couleur : ballon <= 0,1 ; tiret 0,15 à 0,4)"""
    if r.boxes is None or not len(r.boxes): return r
    im = r.orig_img; keep = []
    for (x, y, w, h), c in zip(r.boxes.xywh.cpu().numpy(), r.boxes.cls.cpu().numpy()):
        k = True
        if c == 0:
            a = im[int(max(0, y - h * .45)):int(y + h * .45) + 1, int(max(0, x - w * .45)):int(x + w * .45) + 1]; g = im[int(max(0, y - 30)):int(y + 30):3, int(max(0, x - 60)):int(x + 60):3]
            if a.size >= 12 and g.size >= 60:
                l = cv2.cvtColor(np.ascontiguousarray(a), cv2.COLOR_BGR2LAB).reshape(-1, 3).astype(float); q = l[l[:, 0] >= np.percentile(l[:, 0], 65)].mean(0); m = np.median(cv2.cvtColor(np.ascontiguousarray(g), cv2.COLOR_BGR2LAB).reshape(-1, 3).astype(float), 0)
                k = ((q[1] - m[1]) + .5 * (q[2] - m[2])) / max(4., q[0] - m[0]) < .085
        keep.append(bool(k))
    return r if all(keep) else r[np.where(keep)[0].tolist()]

_S86_J = .65   # part de la barre pour les joueurs quand le ballon est calculé dans la même analyse
def _s86_bar(job, part, txt):
    """avance la barre commune (0 -> 1), sans jamais reculer"""
    p = max(int(job.get("progress") or 0), min(99, int(part * 100))); job["progress"] = p
    job["msg"] = "Analyse… %d%%  —  %s" % (p, txt)

def _s86_ball(job, part, label):
    part = min(1., max(0., part)); b = job.get("_bar")
    if b: _s86_bar(job, b[0] + (1 - b[0]) * part, b[1])          # ballon dans la même analyse que les joueurs
    else:
        p = max(int(job.get("progress") or 0), min(99, int(part * 100))); job["progress"] = p; job["msg"] = "%s… %d%%" % (label, p)   # ballon seul

def _ball_track_video(job, src, t_from, t_to, offset=0.0, cals=None, poly=None, label="Ballon"):
    """Suit le ballon dans src entre t_from et t_to (secondes DU FICHIER src). Points datés offset + t.
    Renvoie [{t,x,y,w,h,c,k}] (x,y centre normalisé ; k = d détecté / p porteur / i estimé)."""
    big, small = _ball_models()
    dev = pick_device()
    cap = cv2.VideoCapture(str(src))
    fps = cap.get(cv2.CAP_PROP_FPS) or 25.0
    W = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH) or 0); H = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT) or 0)
    if not W or not H: cap.release(); return []
    stride = max(1, int(round(fps / 15.0)))   # s84 : ~15 images/s analysées, le reste reconstitué
    P = {}
    if dev == "cpu": P.update(full_sz=960, verify_s=2.0)
    if dev == "mps": P.update(half=True)
    P.update(back_mb=300)
    pf = (lambda t: _poly_at(cals, offset + t)) if cals else ((lambda t: poly) if poly else None)
    tr = _BallTracker(big, dev, W, H, fps, stride, pf, P)
    tr.cm_model = small
    try: orange = _bt_orange_field(src, t_from, t_to)
    except Exception: orange = False
    def _pfn(m, im, sz, conf, many=False):
        with _INFER_LOCK:
            kw = {} if getattr(m, "_nodev", False) else {"device": dev}
            if dev == "mps": kw["half"] = True
            r = m.predict(im, imgsz=sz, conf=conf, verbose=False, **kw)
            _gpu_sync()
        if orange: r = [_bt_not_orange(q) for q in r]
        return r if many else r[0]
    tr.predict_fn = _pfn
    if t_from > 0.02: cap.set(cv2.CAP_PROP_POS_MSEC, t_from * 1000.0)
    k = 0; span = max(0.1, t_to - t_from); t0w = _bttime.time()
    _CAL_KEEP[0] += 1
    try:
        while True:
            if job.get("cancel"): break
            ok, im = cap.read()
            if not ok: break
            pm = cap.get(cv2.CAP_PROP_POS_MSEC)
            t = (pm / 1000.0) if (pm and pm > 1e-6) else (t_from + k / fps)
            k += 1
            if t < t_from - 0.02: continue
            if t > t_to + 1e-3: break
            if (k - 1) % stride: continue
            tr.step(im, t)
            _s86_ball(job, .85 * (t - t_from) / span, label)
    finally:
        _CAL_KEEP[0] = max(0, _CAL_KEEP[0] - 1); cap.release()
        try:
            import torch
            if hasattr(torch, "mps") and torch.backends.mps.is_available(): torch.mps.empty_cache()
        except Exception: pass
    pts = _bt_finalize(tr.out, W, H, fps, stride)
    if not job.get("cancel") and dev != "cpu":                 # s85 : rien vu, ou « ballon » collé au décor -> rattrapage
        try: pts = _bt_repair(pts, tr.out, src, big, _pfn, t_from, t_to, W, fps, job, label)
        except Exception as _re: print("BALLON s85 : échec", _re, flush=True)
    for p in pts: p["t"] = round(p["t"] + offset, 3)
    print("BALLON s83 : %.1f s de vidéo en %.1f s (%d zooms, %d images entières, %s)" % (
        span, _bttime.time() - t0w, tr.n_crop, tr.n_full, dev), flush=True)
    return pts

def run_ball(job_id, video_path, t0s, t1s, cals, poly):
    job = JOBS[job_id]
    try:
        cap = cv2.VideoCapture(str(video_path))
        fps = cap.get(cv2.CAP_PROP_FPS) or 25.0
        W = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH) or 0); H = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT) or 0)
        total = int(cap.get(cv2.CAP_PROP_FRAME_COUNT) or 0); cap.release()
        dur = total / fps if fps else 0
        t1e = t1s if (t1s and t1s > t0s) else dur
        job.update(fps=fps, w=W, h=H, frames=total, dur=dur, state="running", msg="Ballon : chargement du modèle…")
        pts = _ball_track_video(job, video_path, max(0.0, t0s), t1e, 0.0, cals, poly, "Recherche du ballon")
        seen = sum(1 for p in pts if p.get("k") == "d")
        out = {"fps": fps, "width": W, "height": H, "found": seen,
               "tracks": [{"id": 0, "ball": True, "n": len(pts), "color": "#ffffff", "points": pts}]}
        (job["dir"] / "tracks.json").write_text(json.dumps(out), encoding="utf-8")
        job["progress"] = 100; job["state"] = "done"
        job["msg"] = "Ballon suivi ✅" if pts else "Ballon introuvable sur cette action"
    except Exception as e:
        job["state"] = "error"; job["msg"] = "Erreur : " + str(e); job["trace"] = traceback.format_exc(); print(job["trace"])

@app.post("/ball")
async def ball_track(vkey: str = Form(...), t0: float = Form(0.0), t1: float = Form(0.0),
                     poly: str = Form(""), cals: str = Form("")):
    vp = VKEYS.get(vkey)
    if not vp or not os.path.exists(vp):
        return JSONResponse({"error": "video_absente", "need_file": True}, status_code=409)
    import asyncio as _aio
    vp = await _aio.to_thread(_ensure_seekable, vp); VKEYS[vkey] = vp
    pg = _parse_poly(poly); cl = _parse_cals(cals)
    job_id = uuid.uuid4().hex[:10]; d = WORK / job_id; d.mkdir(parents=True, exist_ok=True)
    JOBS[job_id] = {"state": "queued", "progress": 0, "msg": "En file…", "dir": d, "video": vp,
                    "name": vkey, "fps": 0, "w": 0, "h": 0, "frames": 0, "dur": 0, "cancel": False}
    def _guarded(*_a):
        if not _suivi_enter(cancelled=lambda: JOBS.get(_a[0], {}).get("cancel")):
            try: JOBS[_a[0]].update(state="cancelled", msg="Arrêté.")
            except Exception: pass
            return
        try: run_ball(*_a)
        finally: _suivi_exit()
    threading.Thread(target=_guarded, args=(job_id, vp, float(t0), float(t1), cl, pg), daemon=True).start()
    return {"job": job_id}

@app.get("/status/{job_id}")
def status(job_id: str):
    j = JOBS.get(job_id)
    if not j:   # s75 : moteur redémarré -> job perdu : on le dit (les écrans gèrent « error »)
        return {"state": "error", "progress": 0, "msg": "Le moteur a redémarré — relance le suivi."}
    return {k: j.get(k) for k in ("state", "progress", "msg", "fps", "w", "h", "frames", "dur", "name")}

@app.post("/cancel/{job_id}")
def cancel(job_id: str):
    if job_id in JOBS:
        JOBS[job_id]["cancel"] = True
    return {"ok": True}

@app.get("/tracks/{job_id}")
def tracks(job_id: str):
    j = JOBS.get(job_id)
    if not j:
        return JSONResponse({"error": "inconnu"}, status_code=404)
    f = j["dir"] / "tracks.json"
    if not f.exists():
        return JSONResponse({"error": "pas encore prêt"}, status_code=409)
    return FileResponse(str(f), media_type="application/json", filename="tracks.json")

@app.get("/video/{job_id}")
def video(job_id: str):
    j = JOBS.get(job_id)
    if not j:
        return PlainTextResponse("inconnu", status_code=404)
    return FileResponse(j["video"])

# ===== RELAIS DIRECT (LiveTag-like) : RTSP/RTMP/SRT/TCP/UDP -> HLS lisible par le navigateur =====
LIVE_RELAYS = {}

def _ffmpeg_exe():
    try:
        import imageio_ffmpeg
        return imageio_ffmpeg.get_ffmpeg_exe()
    except Exception:
        return "ffmpeg"

@app.post("/live_relay")
def live_relay(url: str = Form(...)):
    """Convertit un flux réseau (rtsp/rtmp/srt/tcp/udp) en HLS local que le navigateur sait lire."""
    if not re.match(r"^(rtsp|rtmp|rtmps|srt|tcp|udp)://", url.strip(), re.I):
        return JSONResponse({"error": "URL non supportée (rtsp/rtmp/rtmps/srt/tcp/udp attendus)"}, status_code=400)
    rid = uuid.uuid4().hex[:8]
    d = WORK / ("relay_" + rid); d.mkdir(parents=True, exist_ok=True)
    out = d / "index.m3u8"
    ff = _ffmpeg_exe()
    base = [ff, "-loglevel", "warning", "-fflags", "nobuffer", "-flags", "low_delay"]
    if url.strip().lower().startswith("rtsp"):
        base += ["-rtsp_transport", "tcp"]
    hls = ["-f", "hls", "-hls_time", "1", "-hls_list_size", "6",
           "-hls_flags", "delete_segments+append_list", str(out)]
    # 1er essai : copie directe (caméras h264 = zéro latence CPU) ; repli : ré-encodage léger
    cmd_copy = base + ["-i", url, "-c:v", "copy", "-an"] + hls
    cmd_enc = base + ["-i", url, "-c:v", "libx264", "-preset", "ultrafast", "-tune", "zerolatency",
                      "-pix_fmt", "yuv420p", "-an"] + hls
    try:
        p = subprocess.Popen(cmd_copy, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        LIVE_RELAYS[rid] = {"p": p, "dir": d, "url": url, "cmd_enc": cmd_enc, "fallback": False}

        def _watch():
            import time
            time.sleep(6)
            info = LIVE_RELAYS.get(rid)
            if not info or info.get("fallback"):
                return
            if not out.exists() and info["p"].poll() is not None:
                # la copie directe a échoué (codec non h264) -> ré-encodage
                try:
                    info["p"].kill()
                except Exception:
                    pass
                try:
                    info["p"] = subprocess.Popen(cmd_enc, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
                    info["fallback"] = True
                except Exception:
                    pass
        threading.Thread(target=_watch, daemon=True).start()
    except Exception as e:
        return JSONResponse({"error": str(e)}, status_code=500)
    return {"id": rid, "playlist": f"/relay/{rid}/index.m3u8"}

@app.get("/relay/{rid}/{fname}")
def relay_file(rid: str, fname: str):
    if not re.match(r"^[A-Za-z0-9_.-]+$", fname) or ".." in fname:
        return PlainTextResponse("nope", status_code=400)
    f = WORK / ("relay_" + rid) / fname
    if not f.exists():
        return PlainTextResponse("pas encore", status_code=404)
    mt = "application/vnd.apple.mpegurl" if fname.endswith(".m3u8") else "video/mp2t"
    return FileResponse(str(f), media_type=mt, headers={"Cache-Control": "no-store"})

@app.post("/live_relay_stop")
def live_relay_stop(id: str = Form(...)):
    info = LIVE_RELAYS.pop(id, None)
    if info:
        try:
            info["p"].kill()
        except Exception:
            pass
        try:
            import shutil
            shutil.rmtree(info["dir"], ignore_errors=True)
        except Exception:
            pass
    return {"ok": True}

@app.get("/", response_class=HTMLResponse)
def index():
    # App d'analyse complète (même origine que le moteur => suivi IA intégré sans blocage)
    f = BASE / "app.html"
    html = f.read_text(encoding="utf-8") if f.exists() else (BASE / "ui.html").read_text(encoding="utf-8")
    # anti-cache : le navigateur recharge toujours la dernière version de l'app
    return HTMLResponse(html, headers={"Cache-Control": "no-store, no-cache, must-revalidate, max-age=0",
                                       "Pragma": "no-cache", "Expires": "0"})

@app.get("/studio", response_class=HTMLResponse)
def studio():
    # Outil de tracking autonome (glisser une vidéo, voir tous les joueurs)
    return (BASE / "ui.html").read_text(encoding="utf-8")

@app.on_event("startup")
def _warmup_models():
    """VITESSE : on charge (et on 'échauffe') les modèles au démarrage, en tâche de fond.
    Ainsi la 1re calibration et le 1er suivi ne subissent plus l'attente de chargement.
    En service auto (arrière-plan permanent), on saute ce préchauffage pour rester léger :
    les modèles se chargeront à la 1re utilisation du suivi/calibrage."""
    import os as _os
    # AU DÉMARRAGE : on plafonne les caches (façon LiveTag) -> _videos et _rec (vieilles vidéos de montage)
    # ne s'accumulent jamais, même entre deux rendus. Ne touche JAMAIS les vidéos référencées (à leur emplacement).
    try: _prune_video_cache(20.0)
    except Exception: pass
    try:   # s75 : vieux dossiers de suivi IA (clip découpé, pistes) -> jamais nettoyés avant
        import time as _tm, shutil as _sh
        for _d in WORK.iterdir():
            if _d.is_dir() and re.fullmatch(r"[0-9a-f]{10}", _d.name) and (_tm.time() - _d.stat().st_mtime) > 3 * 86400:
                _sh.rmtree(_d, ignore_errors=True)
    except Exception: pass
    try: _prune_rec_cache(3.0)
    except Exception: pass
    if _IS_WIN:   # s73 : PC -> accélération du suivi joueurs préparée en fond (rien à faire pour l'utilisateur)
        try: threading.Thread(target=_win_accel_bg, daemon=True).start()
        except Exception: pass
    # Par DÉFAUT on NE PRÉCHARGE PAS les modèles : ils occupent ~4 Go de RAM et, sur un Mac 8 Go,
    # saturent la mémoire -> swap -> TOUT le rendu du montage devient 2× plus lent. Les modèles se
    # chargent tout seuls à la 1re utilisation du Suivi IA / calibrage (léger délai la 1re fois, une seule fois).
    # Pour forcer le préchauffage (machines avec beaucoup de RAM) : lancer avec MATCHLYZ_WARMUP=1.
    # s68 : Mac avec 16 Go de mémoire ou plus -> on précharge UNIQUEMENT le modèle de calibrage terrain, en
    # arrière-plan (le 1er Suivi IA ne paie plus le chargement). Sur 8 Go on ne touche à rien (mémoire limitée).
    try:
        _mem = _os.sysconf("SC_PAGE_SIZE") * _os.sysconf("SC_PHYS_PAGES")
    except Exception:
        _mem = 0
    if _mem >= 15.5e9 and _os.environ.get("MATCHLYZ_NO_WARMUP") != "1" and _os.environ.get("MATCHLYZ_WARMUP") != "1":
        def _wp():
            _suivi_enter()
            try:
                import numpy as _np
                get_pnl(); pnl_field_pts(_np.zeros((720, 1280, 3), dtype="uint8"))
                print("Calibrage terrain préchargé (Mac %.0f Go) — 1er Suivi IA sans attente." % (_mem / 1e9), flush=True)
            except Exception as _e:
                print("préchargement calibrage:", _e, flush=True)
            finally:
                _suivi_exit()
        threading.Thread(target=_wp, daemon=True).start()
    if _os.environ.get("MATCHLYZ_WARMUP") != "1":
        return
    if _os.environ.get("MATCHLYZ_NO_WARMUP") == "1":
        return
    def _w():
        try:
            import numpy as _np
            dummy = _np.zeros((320, 320, 3), dtype="uint8")
            try:
                pm = get_player_model()
                if pm is not None:
                    pm.predict(dummy, verbose=False, **_pred_kw(pm, 640, pick_device()))
            except Exception as e:
                print("warmup joueur:", e)
            try:
                if get_reid() is not None:
                    reid_embed(dummy, [(160, 160, 40, 80)])
            except Exception as e:
                print("warmup reid:", e)
            try:
                fm = get_field_model()
                if fm is not None:
                    # INFÉRENCE de préchauffe : force la COMPILATION CoreML MAINTENANT (au démarrage,
                    # en tâche de fond) au lieu de la subir à la 1re calibration (= le blocage
                    # "Loading …mlpackage for CoreML inference…").
                    try:
                        fm.predict(dummy, conf=0.2, imgsz=getattr(fm, "_imgsz", 1280), verbose=False)
                    except Exception as _fe:
                        print("warmup terrain (inférence):", _fe)
                    print("Modèle terrain préchauffé (CoreML compilé).", flush=True)
            except Exception as e:
                print("warmup terrain:", e)
            try:
                get_pnl()
                # échauffe la 1re inférence PnL sur une VRAIE image (2 passes) : sinon le 1er clip calibré
                # après démarrage est "à froid" et de moins bonne qualité que les suivants.
                import glob as _g, cv2 as _cv2
                _wf = None
                try:
                    _vids = _g.glob(str(VID / "*.mp4")) + _g.glob(str(VID / "*.mov"))
                    if _vids:
                        _c = _cv2.VideoCapture(_vids[0]); _c.set(_cv2.CAP_PROP_POS_MSEC, 5000)
                        _okw, _wf = _c.read(); _c.release()
                except Exception:
                    _wf = None
                if _wf is None:
                    _wf = _np.zeros((720, 1280, 3), dtype="uint8")
                for _ in range(2):
                    try: pnl_field_pts(_wf)
                    except Exception: pass
            except Exception as e:
                print("warmup pnl:", e)
            print("Modèles préchargés — démarrage à chaud prêt.")
        except Exception as e:
            print("warmup global:", e)
    threading.Thread(target=_w, daemon=True).start()

def _free_port_8000():
    """Tue tout ANCIEN moteur resté sur le port 8000 (sauf soi-même) : sinon on se rebranche sur
    un moteur au code périmé et les correctifs ne s'appliquent jamais. Robuste (lsof macOS/Linux)."""
    import subprocess, os as _os, time as _t, signal as _sig
    me = _os.getpid()
    for lsof in ("lsof", "/usr/sbin/lsof", "/usr/bin/lsof"):
        try:
            pids = subprocess.run([lsof, "-ti", "tcp:8000"], capture_output=True, text=True, timeout=8).stdout.split()
        except Exception:
            continue
        killed = False
        for x in pids:
            try:
                xp = int(x)
                if xp and xp != me:
                    _os.kill(xp, _sig.SIGKILL); killed = True
                    print("  (ancien moteur %d arrêté pour libérer le port 8000)" % xp, flush=True)
            except Exception:
                pass
        if killed:
            _t.sleep(1.2)
        break
    # Repli SANS lsof : tue tout autre python qui exécute server.py (hors soi).
    try:
        out = subprocess.run(["ps", "-axo", "pid=,command="], capture_output=True, text=True, timeout=8).stdout
        hit = False
        for ln in out.splitlines():
            if "server.py" in ln and "grep" not in ln and "/ps " not in ln:
                try:
                    xp = int(ln.split()[0])
                    if xp and xp != me and xp != _os.getppid():
                        _os.kill(xp, _sig.SIGKILL); hit = True
                        print("  (moteur résiduel %d arrêté)" % xp, flush=True)
                except Exception:
                    pass
        if hit:
            _t.sleep(1.0)
    except Exception:
        pass

if __name__ == "__main__":
    import uvicorn, sys
    sys.path.insert(0, str(BASE))
    try: _free_port_8000()
    except Exception: pass
    print("\n  Foot Session  —  ouvre  http://localhost:8000  dans ton navigateur")
    print("  (app complète avec suivi IA intégré ; outil tracking seul sur /studio)")
    print("  Rechargement auto du code actif : les mises à jour s'appliquent sans relancer.\n")
    # PAS d'auto-reload : modele IA charge une fois par session.
    uvicorn.run(app, host="127.0.0.1", port=8000, log_level="warning")
