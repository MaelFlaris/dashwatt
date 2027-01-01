"""
Le serveur de la page. Bibliothèque standard seulement, et rien d'autre que ce qui est listé ici ne sort.

Par défaut il ne répond qu'aux adresses de cet ordinateur (localhost). Pour l'ouvrir ailleurs : DASHWATT_HOTES (les noms
autorisés) ET DASHWATT_MOT_DE_PASSE, derrière un proxy HTTPS. Sans mot de passe, il refuse de démarrer.

Si ce proxy demande déjà de se connecter : DASHWATT_PROXY_SECRET à la place du mot de passe. Le proxy le joint à chaque demande dans
l'en-tête X-DashWatt-Proxy ; sans lui, rien ne sort, même pour un voisin qui joindrait le programme sans passer par le proxy.
Il faut alors DASHWATT_UTILISATEURS, les seuls comptes du proxy (en-tête Remote-User) qui passent, pour lire comme pour agir, ou un mot de
passe. Avec les deux, une session du proxy ne suffit pas : la page demande aussi son mot de passe, et la session ouverte n'est valable que pour ce compte.

Une session ouverte ne suffit pas pour relier, supprimer, remplacer un fichier ou abonner un appareil : ces actions redemandent un
mot de passe (DASHWATT_CONFIRMATION, à défaut DASHWATT_MOT_DE_PASSE), échangé contre une autorisation qui sert une fois, sous deux minutes.
L'en-tête X-DashWatt n'est pas un secret : il empêche un autre site d'agir à travers le navigateur.
"""
import gzip
import hashlib
import hmac
import ipaddress
import json
import os
import re
import secrets
import threading
import time
from datetime import datetime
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
DUREE = 30 * 86400
PAYS = re.compile(r"[A-Z]{2}")
CODE = re.compile(r"[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}", re.I)
# /api/code demande une autre preuve, la liaison ; /api/alerte aussi pour son propre appareil : voir permis().
SENSIBLES = {"/api/connexion", "/api/manuel", "/api/delier", "/api/effacer", "/api/restaurer", "/api/reglages", "/api/export", "/api/factures"}
CONFIRMEE, LIAISON, JOURNAL_MAX = 120, 900, 500_000


def lire_code(texte):
    """(code, state) de l'adresse complète (mymap://oauth2redirect/fr?code=…&state=…), ou None. Le code seul ne dit pas à quelle demande il répond."""
    try:
        q = parse_qs(urlparse(str(texte).strip()).query)
    except ValueError:
        return None
    code, state = q.get("code", [""])[0], q.get("state", [""])[0]
    return (code, state) if CODE.fullmatch(code) and state else None


def egal(a, b):
    return hmac.compare_digest(str(a or "").encode(), str(b or "").encode())


def noter(quoi, qui, suite):
    """Le journal des actions : date, compte du proxy, action, suite. Jamais le contenu de la demande."""
    qui = re.sub(r"[^\w.@-]", "?", qui or "-")[:60]
    ligne = f"{datetime.now():%Y-%m-%d %H:%M:%S} {qui} {quoi} : {suite}"
    print(ligne, flush=True)
    try:
        if chemins.JOURNAL.exists() and chemins.JOURNAL.stat().st_size > JOURNAL_MAX:
            chemins.JOURNAL.replace(chemins.JOURNAL.with_suffix(".log.1"))
        with os.fdopen(os.open(chemins.JOURNAL, os.O_WRONLY | os.O_CREAT | os.O_APPEND, 0o600), "a", encoding="utf-8") as f:
            f.write(ligne + "\n")
    except OSError:
        pass


class Refus(Exception):
    def __init__(self, code, message):
        super().__init__(message)
        self.code = code


class Acces:
    """Mot de passe facultatif en local. Le jeton de session est signé : rien à garder côté serveur."""

    def __init__(self, passe, hotes, secret=None, utilisateurs="", confirmation=""):
        self.secret = secret or ""
        if self.secret and len(self.secret) < 32:
            raise SystemExit("DASHWATT_PROXY_SECRET est trop court : 32 caractères au moins.")
        self.passe, self.hotes = passe or "", {h.strip().lower() for h in hotes.split(",") if h.strip()}
        if self.hotes and len(self.passe) < 10 and not (self.secret and not self.passe):
            raise SystemExit("DASHWATT_HOTES ouvre la page à d'autres appareils : il faut aussi DASHWATT_MOT_DE_PASSE, 10 caractères au moins.")
        self.cle = hashlib.scrypt(self.passe.encode(), salt=b"dashwatt-session", n=2**14, r=8, p=1) if self.passe else b""
        self.utilisateurs = {u.strip() for u in (utilisateurs or "").split(",") if u.strip()}
        if self.utilisateurs and not self.secret:
            raise SystemExit("DASHWATT_UTILISATEURS demande aussi DASHWATT_PROXY_SECRET : sans lui, n'importe qui peut envoyer un nom.")
        if self.secret and not self.utilisateurs and not self.passe:
            raise SystemExit("DASHWATT_PROXY_SECRET dit d'où vient la demande, pas de qui : il faut aussi DASHWATT_UTILISATEURS ou DASHWATT_MOT_DE_PASSE.")
        self.confirmation = confirmation or self.passe
        if self.confirmation and len(self.confirmation) < 10:
            raise SystemExit("DASHWATT_CONFIRMATION est trop court : 10 caractères au moins.")
        self.exige = bool(self.confirmation or self.hotes or self.secret)        # fermé par défaut dès que la page sort de cet ordinateur
        self.essais, self.verrou = {}, threading.Lock()
        self.accords, self.liaison, self.lectures = {}, None, {}

    def hote_permis(self, entete):
        nom = (entete or "").strip().lower()
        nom = nom[1:nom.index("]")] if nom.startswith("[") and "]" in nom else nom.rsplit(":", 1)[0] if ":" in nom else nom
        return nom in LOCAUX or nom in self.hotes

    def par_le_proxy(self, entete):
        return not self.secret or hmac.compare_digest((entete or "").encode(), self.secret.encode())

    def connu(self, noms):
        """noms : tous les en-têtes Remote-User reçus. Le proxy en envoie un, et un seul."""
        return not self.utilisateurs or bool(noms) and len(noms) == 1 and noms[0] in self.utilisateurs

    def jeton(self, qui, t=None):
        t = str(int(t or time.time()))
        return f"{t}.{hmac.new(self.cle, f'{t}|{qui}'.encode(), 'sha256').hexdigest()}"

    def entre(self, cookies, qui):
        if not self.passe:
            return True
        m = re.search(r"(?:^|;\s*)dashwatt=(\d{1,12})\.([0-9a-f]{64})", cookies or "")
        return bool(m) and 0 <= time.time() - int(m[1]) < DUREE and hmac.compare_digest(self.jeton(qui, int(m[1])), f"{m[1]}.{m[2]}")

    def premiere_lecture(self, qui, adresse):
        """Une ligne de journal par heure, par compte et par adresse : la page se relit toute seule."""
        with self.verrou:
            t = time.monotonic()
            self.lectures = {k: v for k, v in self.lectures.items() if t - v < 3600}
            return (qui, adresse) not in self.lectures and not self.lectures.update({(qui, adresse): t})

    def essayer(self, mot, attendu, adresse):
        """Dix essais ratés par quart d'heure, par mot de passe et par adresse : un visiteur ne bloque pas les autres."""
        with self.verrou:
            self.essais = {k: L for k, v in self.essais.items() if (L := [x for x in v if time.time() - x < 900])}
            rates = self.essais.setdefault((attendu, adresse), [])
            if len(rates) >= 10:
                raise Refus(429, "Trop de tentatives. Réessayez dans 15 minutes.")
            bon = bool(attendu) and hmac.compare_digest(hashlib.sha256(str(mot).encode()).digest(), hashlib.sha256(attendu.encode()).digest())
            if not bon:
                rates.append(time.time())
        if not bon:
            raise Refus(401, "Mot de passe incorrect.")

    # --- autorisations à usage unique ---

    def accorder(self, qui):
        accord = secrets.token_urlsafe(32)
        with self.verrou:
            self.accords = {k: v for k, v in self.accords.items() if v[0] > time.monotonic()}
            self.accords[accord] = time.monotonic() + CONFIRMEE, qui
        return accord

    def verifier(self, accord, qui):
        """Refuse sans consommer : l'autorisation passe avant tout autre contrôle d'une action sensible."""
        with self.verrou:
            fin, a_qui = self.accords.get(accord or "", (0, None))
        if fin <= time.monotonic() or a_qui != qui:
            raise Refus(403, "Confirmation requise." if self.confirmation else "Action désactivée : définissez DASHWATT_CONFIRMATION sur le serveur.")

    def prendre(self, accord, qui):
        """Retire l'autorisation et la renvoie : deux demandes simultanées ne peuvent pas s'en servir."""
        with self.verrou:
            fin, a_qui = self.accords.pop(accord or "", (0, None))
        if fin <= time.monotonic() or a_qui != qui:
            raise Refus(403, "Confirmation requise.")
        return fin, a_qui

    def rendre(self, accord, x):
        with self.verrou:
            self.accords[accord] = x

    def lier(self):
        """La connexion en cours appartient au navigateur qui l'a demandée : lui seul la voit et peut la finir."""
        temoin = secrets.token_urlsafe(32)
        self.liaison = temoin, time.monotonic() + LIAISON
        return temoin

    def lie(self, cookies):
        m, x = re.search(r"(?:^|;\s*)dashwatt-liaison=([\w-]{43})(?:;|$)", cookies or ""), self.liaison
        return bool(m and x) and x[1] > time.monotonic() and hmac.compare_digest(m[1], x[0])

    def delier(self, cookies):
        """Vrai une seule fois par connexion demandée."""
        with self.verrou:
            if not self.lie(cookies):
                return False
            self.liaison = None
            return True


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
        if not self.acces.connu(self.headers.get_all("Remote-User")):
            return self.repondre(403, "Ce compte n'a pas accès à cette page.".encode(), "text/plain")
        entre = self.acces.entre(self.headers.get("Cookie"), self.qui())
        if nom == "reglages":
            return self.fichier("reglages.html")
        if nom == "api/etat":
            return self.json(200, self.etat()) if entre else self.json(401, {"entrer": True})
        if not entre and nom not in LIBRES:
            return self.repondre(302, Location="/reglages?mesures") if nom in ("", "index.html") else self.repondre(401, b"{}")
        if nom == "donnees.json" and self.acces.exige and self.acces.premiere_lecture(self.qui(), self.adresse()):
            noter("lecture", self.qui(), f"depuis {self.adresse()}")
        if nom in ("", "index.html"):
            return self.fichier("index.html") if (chemins.PAGE / "donnees.json").exists() else self.repondre(302, Location="/reglages")
        if nom in FIXES or nom in CALCULES or RUES.fullmatch(nom):
            return self.fichier(nom)
        return self.repondre(404, b"{}")

    do_HEAD = do_GET

    def etat(self):
        s = self.sup
        attente = s.attente() if self.acces.lie(self.headers.get("Cookie")) else None
        # Connecté, trajets reçus, et pourtant aucun : la voiture dort. La page le dit au lieu de faire attendre.
        dort = None
        if chemins.RECUS.exists() and not s.memo.get("archives") and not (chemins.PAGE / "donnees.json").exists():
            try:
                dort = {k: json.loads((chemins.PAGE / "etat.json").read_text(encoding="utf-8")).get(k) for k in ("niveau", "compteur")}
            except (OSError, ValueError):
                dort = {}
        alertes, appareil = alerte.a(alerte.lire(), self.qui()), parse_qs(urlparse(self.path).query).get("appareil", [""])[0]
        return {"demo": self.demo, "dort": dort, "alertes": {"nombre": len(alertes), "ici": appareil in [alerte.empreinte(a["endpoint"]) for a in alertes]}, "verrou": bool(self.acces.passe), "relie": (chemins.COLLECTE / "config.json").exists() or self.demo,
                "jeton": {k: s.memo.get(k) for k in ("etat", "message", "controle", "renouvele")},
                "automatique": chemins.COMPTE.exists(), "en_cours": s.en_cours, "a_la_main": attente and attente["url"],
                "confirmer": self.acces.exige, "restaurable": s.restaurable(),
                "page": (chemins.PAGE / "donnees.json").exists(), "trajets": s.memo.get("archives", 0), "voiture": voiture.lire(),
                "export": chemins.EXPORT.exists(), "factures": chemins.FACTURES.exists(), "reglages": reglages.lire()}

    # --- actions -----------------------------------------------------------

    def adresse(self):
        """Celle du visiteur. X-Forwarded-For ne compte que venu du proxy connu, et seule sa dernière valeur, ajoutée par lui."""
        a = self.client_address[0]
        if self.acces.secret:
            a = self.headers.get("X-Forwarded-For", "").split(",")[-1].strip() or a
        try:
            ip = ipaddress.ip_address(a)
        except ValueError:
            return "?"
        return str(ipaddress.ip_network((ip, 64), strict=False)) if ip.version == 6 else str(ip)

    def qui(self):
        return self.headers.get("Remote-User", "") if self.acces.utilisateurs else ""

    def do_POST(self):
        chemin, self.cookies = urlparse(self.path).path, {}
        try:
            self.agir(chemin)
        except Refus as e:
            if e.code in (401, 403, 429) and self.acces.par_le_proxy(self.headers.get("X-DashWatt-Proxy")):
                noter(re.sub(r"[^a-z/]", "?", chemin)[:30], self.headers.get("Remote-User") if self.acces.secret else "", f"refusé ({e.code})")
            self.close_connection = True
            self.json(e.code, {"erreur": str(e)}, Connection="close")

    def corps(self):
        try:
            taille = int(self.headers.get("Content-Length", ""))
            if not 0 <= taille <= CORPS_MAX:
                raise ValueError
            return self.rfile.read(taille).decode("utf-8")
        except ValueError:
            raise Refus(400, "Fichier illisible ou supérieur à 5 Mo.") from None

    def permis(self, corps):
        """Une action d'alerte : confirmée, ou demandée par l'appareil concerné, abonné par ce compte, qui prouve par son adresse secrète que c'est lui."""
        try:
            x = self.objet(corps)
        except Refus:
            x = {}
        if x.get("action") in ("retirer", "essayer") and self.siens(x):
            return
        if self.acces.exige:
            self.acces.verifier(self.headers.get("X-DashWatt-Accord"), self.qui())

    def siens(self, x):
        adresse = str(x.get("adresse") or "")
        return {alerte.empreinte(a["endpoint"]) for a in alerte.a(alerte.lire(), self.qui()) if egal(a["endpoint"], adresse)}

    def session(self):
        if not self.acces.entre(self.headers.get("Cookie"), self.qui()):
            raise Refus(401, "Session expirée.")

    def agir(self, chemin):
        if not self.acces.par_le_proxy(self.headers.get("X-DashWatt-Proxy")):
            raise Refus(403, "Demande refusée.")
        if not self.acces.hote_permis(self.headers.get("Host")):
            raise Refus(403, "Adresse non autorisée.")
        if not self.acces.connu(self.headers.get_all("Remote-User")):
            raise Refus(403, "Ce compte n'a pas accès à cette page.")
        # D'abord l'autorisation de la personne, avant l'en-tête, le corps ou l'état : sans elle, la réponse est toujours la même.
        if chemin in SENSIBLES or chemin == "/api/code":
            self.session()
            if chemin == "/api/code":                                # la suite d'une connexion déjà confirmée, dans le même navigateur
                if not self.acces.lie(self.headers.get("Cookie")):
                    raise Refus(403, "Confirmation requise. Recommencez la connexion.")
            elif self.acces.exige:
                self.acces.verifier(self.headers.get("X-DashWatt-Accord"), self.qui())
        corps = None
        if chemin == "/api/alerte":
            self.session()
            corps = self.corps()
            self.permis(corps)
        if self.headers.get("Sec-Fetch-Site", "same-origin") != "same-origin":
            raise Refus(403, "Adresse non autorisée.")
        try:
            origine = urlparse(self.headers.get("Origin", "")).netloc         # tous les navigateurs l'envoient avec un POST
        except ValueError:
            origine = ""
        if not self.acces.hote_permis(origine):
            raise Refus(403, "Adresse non autorisée.")
        if self.headers.get("X-DashWatt") != "1":                    # un autre site ne peut pas envoyer cet en-tête
            raise Refus(403, "Demande refusée.")
        corps = self.corps() if corps is None else corps
        if chemin == "/api/entrer":
            self.acces.essayer(self.objet(corps).get("mot", ""), self.acces.passe, self.adresse())
            return self.json(200, {}, Set_Cookie=self.cookie("dashwatt", self.acces.jeton(self.qui()), DUREE))
        self.session()
        if chemin == "/api/sortir":
            return self.json(200, {}, Set_Cookie="dashwatt=; Path=/; Max-Age=0; HttpOnly; SameSite=Strict")
        if chemin == "/api/confirmer":
            if not self.acces.confirmation:
                raise Refus(403, "Action désactivée : définissez DASHWATT_CONFIRMATION sur le serveur.")
            self.acces.essayer(self.objet(corps).get("mot", ""), self.acces.confirmation, self.adresse())
            return self.json(200, {"accord": self.acces.accorder(self.qui())})
        if self.demo and chemin != "/api/reglages":
            raise Refus(400, "Mode démonstration : relancez sans DASHWATT_DEMO pour connecter un compte.")
        actions = {"/api/connexion": self.connexion, "/api/code": self.code, "/api/manuel": self.manuel, "/api/delier": self.delier,
                   "/api/effacer": self.effacer, "/api/restaurer": self.restaurer, "/api/alerte": self.alerter,
                   "/api/reglages": self.regler, "/api/export": self.export, "/api/factures": self.factures}
        if chemin not in actions:
            raise Refus(404, "Inconnu.")
        quoi = chemin.rsplit("/", 1)[1]
        if chemin == "/api/alerte":
            quoi += f" {x}" if (x := self.objet(corps).get("action")) in ("preparer", "activer", "retirer", "seul", "essayer") else ""
        if self.acces.exige and (chemin in SENSIBLES or quoi in ("alerte activer", "alerte seul")):
            accord = self.headers.get("X-DashWatt-Accord", "")
            self.acces.verifier(accord, self.qui())
            pris = self.acces.prendre(accord, self.qui())
            try:
                actions[chemin](corps)
            except Refus:
                self.acces.rendre(accord, pris)                      # rien n'a été fait : pas de nouveau mot de passe pour une faute de frappe
                raise
        elif (x := actions[chemin](corps)) is not None:
            return self.json(200, x)
        noter(quoi, self.qui(), "fait")
        return self.json(200, self.etat(), **self.cookies)

    def cookie(self, nom, valeur, duree):
        s = " Secure;" if self.headers.get("X-Forwarded-Proto") == "https" else ""
        return f"{nom}={valeur}; Path=/; Max-Age={duree}; HttpOnly;{s} SameSite=Strict"

    def lier(self):
        self.cookies = {"Set_Cookie": self.cookie("dashwatt-liaison", self.acces.lier(), LIAISON)}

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
        self.lier()

    def code(self, corps):
        lu, attente = lire_code(self.objet(corps).get("code", "")), self.sup.attente()
        if not attente:
            raise Refus(409, "Délai dépassé. Recommencez la connexion.")
        if not lu:
            raise Refus(400, "Adresse incomplète : elle doit contenir « code= » et « state= ».")
        if not egal(lu[1], attente["state"]):
            raise Refus(400, "Cette adresse vient d'une autre connexion. Rouvrez la page de connexion ci-dessus.")
        if not self.acces.delier(self.headers.get("Cookie")):
            raise Refus(409, "Délai dépassé. Recommencez la connexion.")
        self.en_fond(self.sup.finir_a_la_main, lu[0])

    def manuel(self, corps):
        self.sup.preparer_a_la_main()
        self.lier()

    def delier(self, corps):
        self.sup.delier()

    def effacer(self, corps):
        if self.objet(corps).get("tout") is not True:            # la demande doit le dire
            raise Refus(400, "Demande incomplète.")
        self.sup.effacer()

    def restaurer(self, corps):
        if not self.sup.restaurer():
            raise Refus(409, "Rien à restaurer.")

    def alerter(self, corps):
        x = self.objet(corps)
        # Un appareil se désigne par son adresse, connue de lui seul, et n'agit que sur les abonnements de son compte.
        action, qui = x.get("action"), self.siens(x)
        if action in ("retirer", "essayer") and not qui:
            raise Refus(404, "Appareil inconnu.")
        if action == "preparer":                                     # la clé à donner au navigateur ; la confirmation servira à « activer »
            cle = self.sup.cle_alertes()
            if not cle:
                raise Refus(500, "Notifications indisponibles sur ce serveur.")
            return {"cle": cle}
        if action == "activer":
            try:
                abonnement = alerte.controler(x.get("abonnement"))
            except ValueError:
                raise Refus(400, "Ce navigateur n'est pas pris en charge.") from None
            try:
                self.sup.ajouter_appareil(abonnement, self.qui())
            except alerte.Complet:
                raise Refus(409, f"{alerte.APPAREILS} appareils au maximum. Retirez d'abord les autres.") from None
        elif action == "retirer":
            self.sup.changer_alertes(alerte.retirer, qui)
        elif action == "seul":
            self.sup.changer_alertes(alerte.retirer, {alerte.empreinte(a["endpoint"]) for a in alerte.a(alerte.lire(), self.qui())} - qui)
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
        self.sup.remplacer(chemins.EXPORT, controler_export(corps))

    def factures(self, corps):
        self.sup.remplacer(chemins.FACTURES, controler_factures(corps))


def creer(superviseur, demo=False, port=None, ecoute=None):
    acces = Acces(os.environ.get("DASHWATT_MOT_DE_PASSE"), os.environ.get("DASHWATT_HOTES", ""), os.environ.get("DASHWATT_PROXY_SECRET"),
                  os.environ.get("DASHWATT_UTILISATEURS"), os.environ.get("DASHWATT_CONFIRMATION"))
    if acces.exige and not acces.confirmation:
        print("actions sensibles désactivées : définissez DASHWATT_CONFIRMATION (voir le guide)", flush=True)
    classe = type("PageDashWatt", (Page,), {"sup": superviseur, "acces": acces, "demo": demo, "memoire": {}})
    web = ThreadingHTTPServer((ecoute or os.environ.get("DASHWATT_ECOUTE", "127.0.0.1"),
                               int(os.environ.get("DASHWATT_PORT", "8208")) if port is None else port), classe)
    web.daemon_threads = True
    return web
