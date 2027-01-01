"""
Le serveur de la page. Bibliothèque standard seulement, et rien d'autre que ce qui est listé ici ne sort.

Par défaut il ne répond qu'aux adresses de cet ordinateur (localhost). Pour l'ouvrir ailleurs : DASHWATT_HOTES (les noms
autorisés) ET DASHWATT_MOT_DE_PASSE, derrière un proxy HTTPS. Sans mot de passe, il refuse de démarrer.

Si ce proxy demande déjà de se connecter : DASHWATT_PROXY_SECRET à la place du mot de passe. Le proxy le joint à chaque demande dans
l'en-tête X-DashWatt-Proxy ; sans lui, rien ne sort, même pour un voisin qui joindrait le programme sans passer par le proxy.
"""
import gzip
import hashlib
import hmac
import json
import os
import re
import threading
import time
from email.utils import formatdate, parsedate_to_datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

import alerte
import chemins
import reglages
import voiture

TYPES = {"html": "text/html", "css": "text/css", "js": "application/javascript", "json": "application/json",
         "webmanifest": "application/manifest+json", "svg": "image/svg+xml", "png": "image/png"}
FIXES = {"index.html", "style.css", "app.js", "sw.js", "reglages.html", "reglages.js", "icone.svg", "icone-180.png",
         "manifest.webmanifest", "routes.json", "communes.json", "villes.json", "codes.json"}
CALCULES = {"donnees.json", "etat.json", "bornes.json", "evenements.json", "places.json", "previsions.json"}
LIBRES = {"style.css", "reglages.js", "icone.svg", "icone-180.png"}          # lisibles avant la connexion : rien de personnel
RUES = re.compile(r"rues/\d[\dAB]\d{3}\.json")
ENTETES = {
    "Cache-Control": "private, no-cache", "X-Robots-Tag": "noindex, nofollow", "X-Content-Type-Options": "nosniff",
    "Referrer-Policy": "no-referrer", "Cross-Origin-Opener-Policy": "same-origin", "Cross-Origin-Resource-Policy": "same-origin",
    "Content-Security-Policy": "default-src 'none'; script-src 'self'; style-src 'self'; img-src 'self'; connect-src 'self'; "
                               "manifest-src 'self'; base-uri 'none'; form-action 'none'; frame-ancestors 'none'",
    "Permissions-Policy": "geolocation=(self), screen-wake-lock=(self), camera=(), microphone=(), payment=(), usb=()"}
LOCAUX = {"localhost", "127.0.0.1", "::1"}
CORPS_MAX = 5_000_000
DUREE = 90 * 86400
PAYS = re.compile(r"[A-Z]{2}")
CODE = re.compile(r"[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}", re.I)


def lire_code(texte):
    """Le code, que l'on colle l'adresse complète (mymap://oauth2redirect/fr?code=…) ou le code seul."""
    texte = str(texte).strip()
    m = CODE.fullmatch(texte) or CODE.fullmatch(parse_qs(urlparse(texte).query).get("code", [""])[0])
    return m and m[0]


class Refus(Exception):
    def __init__(self, code, message):
        super().__init__(message)
        self.code = code


class Acces:
    """Mot de passe facultatif en local. Le jeton de session est signé : rien à garder côté serveur."""

    def __init__(self, passe, hotes, secret=None):
        self.secret = secret or ""
        if self.secret and len(self.secret) < 32:
            raise SystemExit("DASHWATT_PROXY_SECRET est trop court : 32 caractères au moins.")
        self.passe, self.hotes = passe or "", {h.strip().lower() for h in hotes.split(",") if h.strip()}
        if self.hotes and len(self.passe) < 10 and not (self.secret and not self.passe):
            raise SystemExit("DASHWATT_HOTES ouvre la page à d'autres appareils : il faut aussi DASHWATT_MOT_DE_PASSE, 10 caractères au moins.")
        self.cle = hashlib.scrypt(self.passe.encode(), salt=b"dashwatt-session", n=2**14, r=8, p=1) if self.passe else b""
        self.essais, self.verrou = [], threading.Lock()

    def hote_permis(self, entete):
        nom = (entete or "").strip().lower()
        nom = nom[1:nom.index("]")] if nom.startswith("[") and "]" in nom else nom.rsplit(":", 1)[0] if ":" in nom else nom
        return nom in LOCAUX or nom in self.hotes

    def par_le_proxy(self, entete):
        return not self.secret or hmac.compare_digest((entete or "").encode(), self.secret.encode())

    def jeton(self, t=None):
        t = str(int(t or time.time()))
        return f"{t}.{hmac.new(self.cle, t.encode(), 'sha256').hexdigest()}"

    def entre(self, cookies):
        if not self.passe:
            return True
        m = re.search(r"(?:^|;\s*)dashwatt=(\d{1,12})\.([0-9a-f]{64})", cookies or "")
        return bool(m) and 0 <= time.time() - int(m[1]) < DUREE and hmac.compare_digest(self.jeton(int(m[1])), f"{m[1]}.{m[2]}")

    def essayer(self, mot):
        """Dix essais ratés par quart d'heure, tous visiteurs confondus."""
        with self.verrou:
            self.essais = [x for x in self.essais if time.time() - x < 900]
            if len(self.essais) >= 10:
                raise Refus(429, "Trop de tentatives. Réessayez dans 15 minutes.")
            bon = hmac.compare_digest(hashlib.sha256(str(mot).encode()).digest(), hashlib.sha256(self.passe.encode()).digest())
            if not bon:
                self.essais.append(time.time())
        if not bon:
            raise Refus(401, "Mot de passe incorrect.")
        return self.jeton()


def controler_export(texte):
    """L'export de l'application du constructeur : on vérifie ses colonnes avant de le garder."""
    entete = texte.lstrip("﻿").split("\n", 1)[0].lower()
    if not all(c in entete for c in ("date", "heure de départ", "durée", "distance", "kilométrage")):
        raise Refus(400, "Ce fichier n'est pas un export de trajets de l'application, en français.")
    return texte


def controler_factures(texte):
    lignes = [x for x in texte.lstrip("﻿").splitlines() if x.strip() and not x.startswith("#")]
    entete = {c.strip() for c in lignes[0].split(";")} if lignes else set()
    manque = {"date", "debut", "fin", "energie_kwh", "cout_eur", "reseau", "code_postal"} - entete
    if manque:
        raise Refus(400, "Colonnes manquantes : " + ", ".join(sorted(manque)) + ".")
    return texte


class Page(BaseHTTPRequestHandler):
    server_version, sys_version, protocol_version = "dashwatt", "", "HTTP/1.1"
    timeout = 60
    sup, acces, demo, memoire = None, None, False, {}

    def log_message(self, *a):
        pass

    # --- réponses ----------------------------------------------------------

    def repondre(self, code, corps=b"", type_="application/json", **entetes):
        self.send_response(code)
        for k, v in {**ENTETES, **{k.replace("_", "-"): v for k, v in entetes.items()}}.items():
            self.send_header(k, v)
        if corps or code != 304:
            self.send_header("Content-Type", f"{type_}; charset=utf-8" if not type_.startswith("image/png") else type_)
            self.send_header("Content-Length", str(len(corps)))
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(corps)

    def json(self, code, objet, **entetes):
        self.repondre(code, json.dumps(objet, ensure_ascii=False).encode(), **entetes)

    def fichier(self, nom):
        for dossier in ((chemins.PAGE, chemins.SITE) if nom in CALCULES or nom.startswith("rues/") else (chemins.SITE,)):
            f = dossier / nom
            if f.is_file():
                break
        else:
            return self.repondre(404, b"{}")
        s = f.stat()
        modifie = formatdate(int(s.st_mtime), usegmt=True)
        depuis = self.headers.get("If-Modified-Since")
        try:
            if depuis and int(s.st_mtime) <= parsedate_to_datetime(depuis).timestamp():
                return self.repondre(304, Last_Modified=modifie)
        except (TypeError, ValueError):
            pass
        cle = str(f), s.st_mtime_ns, s.st_size
        if self.memoire.get(nom, (None,))[0] != cle:
            brut = f.read_bytes()
            self.memoire[nom] = cle, brut, gzip.compress(brut, 6) if not nom.endswith(".png") else None
        _, brut, serre = self.memoire[nom]
        type_ = TYPES[nom.rsplit(".", 1)[1]]
        if serre and "gzip" in self.headers.get("Accept-Encoding", ""):
            return self.repondre(200, serre, type_, Last_Modified=modifie, Content_Encoding="gzip", Vary="Accept-Encoding")
        return self.repondre(200, brut, type_, Last_Modified=modifie, Vary="Accept-Encoding")

    # --- lecture -----------------------------------------------------------

    def do_GET(self):
        nom = urlparse(self.path).path.lstrip("/")
        if nom == "healthz":
            return self.repondre(200, b"ok\n", "text/plain")
        if not self.acces.hote_permis(self.headers.get("Host")):
            return self.repondre(403, "Adresse non autorisée : voir DASHWATT_HOTES dans le README.".encode(), "text/plain")
        if not self.acces.par_le_proxy(self.headers.get("X-DashWatt-Proxy")):
            return self.repondre(403, b"{}")
        entre = self.acces.entre(self.headers.get("Cookie"))
        if nom == "reglages":
            return self.fichier("reglages.html")
        if nom == "api/etat":
            return self.json(200, self.etat() if entre else {"entrer": True})
        if not entre and nom not in LIBRES:
            return self.repondre(302, Location="/reglages") if nom in ("", "index.html") else self.repondre(401, b"{}")
        if nom in ("", "index.html"):
            return self.fichier("index.html") if (chemins.PAGE / "donnees.json").exists() else self.repondre(302, Location="/reglages")
        if nom in FIXES or nom in CALCULES or RUES.fullmatch(nom):
            return self.fichier(nom)
        return self.repondre(404, b"{}")

    do_HEAD = do_GET

    def etat(self):
        s = self.sup
        attente = chemins.COLLECTE / "connexion-en-attente.json"
        try:
            url = json.loads(attente.read_text(encoding="utf-8"))["url"]
        except (OSError, ValueError, KeyError):
            url = None
        # Connecté, trajets reçus, et pourtant aucun : la voiture dort. La page le dit au lieu de faire attendre.
        dort = None
        if chemins.RECUS.exists() and not s.memo.get("archives") and not (chemins.PAGE / "donnees.json").exists():
            try:
                dort = {k: json.loads((chemins.PAGE / "etat.json").read_text(encoding="utf-8")).get(k) for k in ("niveau", "compteur")}
            except (OSError, ValueError):
                dort = {}
        alertes = alerte.lire()
        return {"demo": self.demo, "dort": dort, "alertes": {"cle": alertes.get("publique"), "appareils": [alerte.empreinte(a["endpoint"]) for a in alertes.get("abonnements", [])]}, "verrou": bool(self.acces.passe), "relie": (chemins.COLLECTE / "config.json").exists() or self.demo,
                "jeton": {k: s.memo.get(k) for k in ("etat", "message", "controle", "renouvele")},
                "automatique": chemins.COMPTE.exists(), "en_cours": s.en_cours, "a_la_main": url,
                "page": (chemins.PAGE / "donnees.json").exists(), "trajets": s.memo.get("archives", 0), "voiture": voiture.lire(),
                "export": chemins.EXPORT.exists(), "factures": chemins.FACTURES.exists(), "reglages": reglages.lire()}

    # --- actions -----------------------------------------------------------

    def do_POST(self):
        try:
            self.agir(urlparse(self.path).path)
        except Refus as e:
            self.close_connection = True
            self.json(e.code, {"erreur": str(e)}, Connection="close")

    def agir(self, chemin):
        if not self.acces.par_le_proxy(self.headers.get("X-DashWatt-Proxy")):
            raise Refus(403, "Demande refusée.")
        origine = self.headers.get("Origin")
        if not self.acces.hote_permis(self.headers.get("Host")) or (origine and not self.acces.hote_permis(urlparse(origine).netloc)):
            raise Refus(403, "Adresse non autorisée.")
        if self.headers.get("X-DashWatt") != "1":                    # un autre site ne peut pas envoyer cet en-tête
            raise Refus(403, "Demande refusée.")
        try:
            taille = int(self.headers.get("Content-Length", ""))
            if not 0 <= taille <= CORPS_MAX:
                raise ValueError
            corps = self.rfile.read(taille).decode("utf-8")
        except ValueError:
            raise Refus(400, "Fichier illisible ou supérieur à 5 Mo.") from None
        if chemin == "/api/entrer":
            s = " Secure;" if self.headers.get("X-Forwarded-Proto") == "https" else ""
            jeton = self.acces.essayer(self.objet(corps).get("mot", ""))
            return self.json(200, {}, Set_Cookie=f"dashwatt={jeton}; Path=/; Max-Age={DUREE}; HttpOnly;{s} SameSite=Strict")
        if not self.acces.entre(self.headers.get("Cookie")):
            raise Refus(401, "Session expirée.")
        if chemin == "/api/sortir":
            return self.json(200, {}, Set_Cookie="dashwatt=; Path=/; Max-Age=0; HttpOnly; SameSite=Strict")
        if self.demo and chemin != "/api/reglages":
            raise Refus(400, "Mode démonstration : relancez sans DASHWATT_DEMO pour connecter un compte.")
        actions = {"/api/connexion": self.connexion, "/api/code": self.code, "/api/manuel": self.manuel, "/api/delier": self.delier,
                   "/api/effacer": self.effacer, "/api/alerte": self.alerter,
                   "/api/reglages": self.regler, "/api/export": self.export, "/api/factures": self.factures}
        if chemin not in actions:
            raise Refus(404, "Inconnu.")
        actions[chemin](corps)
        return self.json(200, self.etat())

    @staticmethod
    def objet(corps):
        try:
            x = json.loads(corps)
        except ValueError:
            x = None
        if not isinstance(x, dict):
            raise Refus(400, "Demande illisible.")
        return x

    def en_fond(self, f, *a):
        if not self.sup.verrou.acquire(blocking=False):
            raise Refus(409, "Une connexion est déjà en cours. Attendez une minute.")
        self.sup.verrou.release()
        self.sup.en_cours = {"code": None, "message": "Connexion en cours (1 à 2 minutes)."}
        threading.Thread(target=f, args=a, daemon=True).start()

    def connexion(self, corps):
        x = self.objet(corps)
        ident = {"marque": x.get("marque"), "pays": str(x.get("pays") or "").strip().upper(),
                 "email": str(x.get("email") or "").strip(), "mot_de_passe": x.get("mot_de_passe")}
        if ident["marque"] not in ("peugeot", "citroen", "ds", "opel", "vauxhall") or not PAYS.fullmatch(ident["pays"]):
            raise Refus(400, "Choisissez la marque et le pays (deux lettres, FR pour la France).")
        if not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", ident["email"]) or not isinstance(ident["mot_de_passe"], str) or not ident["mot_de_passe"]:
            raise Refus(400, "E-mail et mot de passe requis.")
        self.en_fond(self.sup.relier, ident, x.get("garder") is True)

    def code(self, corps):
        code = lire_code(self.objet(corps).get("code", ""))
        if not code:
            raise Refus(400, "Adresse invalide : elle doit commencer par mymap:// et contenir « code= ».")
        self.en_fond(self.sup.finir_a_la_main, code)

    def manuel(self, corps):
        self.sup.preparer_a_la_main()

    def delier(self, corps):
        self.sup.delier()

    def effacer(self, corps):
        if self.objet(corps).get("tout") is not True:            # irréversible : la demande doit le dire
            raise Refus(400, "Demande incomplète.")
        self.sup.effacer()

    def alerter(self, corps):
        x = self.objet(corps)
        action, qui = x.get("action"), str(x.get("appareil") or "")
        if action == "preparer":
            if not self.sup.cle_alertes():
                raise Refus(500, "Notifications indisponibles sur ce serveur.")
        elif action == "activer":
            try:
                abonnement = alerte.controler(x.get("abonnement"))
            except ValueError:
                raise Refus(400, "Ce navigateur n'est pas pris en charge.") from None
            self.sup.changer_alertes(alerte.ajouter, abonnement)
        elif action == "retirer":
            self.sup.changer_alertes(alerte.retirer, {qui})
        elif action == "essayer":
            if time.monotonic() - self.memoire.get("essai", -60) < 5:
                raise Refus(429, "Réessayez dans quelques secondes.")
            self.memoire["essai"] = time.monotonic()
            if not self.sup.notifier("Alerte de recharge", "Notification de test.", qui):
                raise Refus(502, "Notification non envoyée. Réessayez, ou désactivez puis réactivez l'alerte.")
        else:
            raise Refus(400, "Demande incomplète.")

    def regler(self, corps):
        reglages.garder({**reglages.lire(), **self.objet(corps)})
        self.sup.reveil.set()

    def export(self, corps):
        chemins.ecrire(chemins.EXPORT, controler_export(corps))
        self.sup.reveil.set()

    def factures(self, corps):
        chemins.ecrire(chemins.FACTURES, controler_factures(corps))
        self.sup.reveil.set()


def creer(superviseur, demo=False, port=None, ecoute=None):
    acces = Acces(os.environ.get("DASHWATT_MOT_DE_PASSE"), os.environ.get("DASHWATT_HOTES", ""), os.environ.get("DASHWATT_PROXY_SECRET"))
    classe = type("PageDashWatt", (Page,), {"sup": superviseur, "acces": acces, "demo": demo, "memoire": {}})
    web = ThreadingHTTPServer((ecoute or os.environ.get("DASHWATT_ECOUTE", "127.0.0.1"),
                               int(os.environ.get("DASHWATT_PORT", "8208")) if port is None else port), classe)
    web.daemon_threads = True
    return web
