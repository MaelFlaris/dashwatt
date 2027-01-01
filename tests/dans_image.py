"""
Le renouvellement du jeton, éprouvé pour de vrai : le vrai psa_car_controller, sa vraie bibliothèque OAuth et son vrai
navigateur caché, contre un faux serveur Peugeot lancé ici. Aucun compte, aucun accès à Internet.

    docker run --rm --network none -v "$PWD/tests:/app/tests:ro" --entrypoint /calculs/bin/python dashwatt tests/dans_image.py

Comme chez Peugeot : un jeton de renouvellement ne sert qu'une fois, et l'accès expire. Durée : cinq minutes environ.
Seule la lecture de l'application Android (identifiants du client, téléchargés de GitHub) est remplacée.
"""
import base64
import hashlib
import json
import os
import sys
import tempfile
import threading
import time
import urllib.request
import uuid
from datetime import datetime, timedelta, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

RACINE = Path(__file__).resolve().parent.parent
TMP = Path(tempfile.mkdtemp(prefix="dashwatt-image-"))
os.environ.update(DASHWATT_DONNEES=str(TMP / "donnees"), DASHWATT_PSACC=str(TMP / "psa-car-controller"), DASHWATT_PYTHON_PSA=str(TMP / "python-psa"))
os.environ.pop("DASHWATT_DEMO", None)
VIN, MDP = "VR3TESTTESTTEST01", "le-bon-mot"
TRAJETS = 137


class Peugeot:
    """L'état du faux serveur."""
    actifs, acces, codes, panne, demandes, connexions, statuts, lenteur, refus, presentes = set(), None, {}, False, [], 0, 0, 0, False, 0
    vin = VIN
    verrou = threading.Lock()

    @classmethod
    def donner(cls):
        cls.acces, neuf = f"acces-{uuid.uuid4()}", f"jeton-{uuid.uuid4()}"
        cls.actifs = {neuf}
        return {"access_token": cls.acces, "refresh_token": neuf, "expires_in": 3599, "token_type": "Bearer"}


def iso(t):
    return t.strftime("%Y-%m-%dT%H:%M:%SZ")


def trajet(i):
    d = datetime.now(timezone.utc) - timedelta(days=59) + timedelta(hours=10 * i)
    e = lambda n: [{"type": "Electric", "level": n, "autonomy": n * 3}]                     # noqa: E731
    return {"id": f"t{i}", "startedAt": iso(d), "stoppedAt": iso(d + timedelta(minutes=20)), "distance": 12.5, "done": True,
            "startMileage": 1000 + 12.5 * i, "startEnergies": e(80), "endEnergies": e(75), "_links": {}}


def statut():
    t = iso(datetime.now(timezone.utc))
    charge = {"plugged": False, "status": "Disconnected", "chargingMode": "No", "chargingRate": 0}
    commun = {"type": "Electric", "level": 64, "autonomy": 190, "createdAt": t}
    return {"energy": [{**commun, "updatedAt": t, "charging": charge, "battery": {"health": {"resistance": 91}}}],
            "energies": [{**commun, "extension": {"electric": {"battery": {"load": {}}, "charging": charge}}}],
            "odometer": {"mileage": 2712.5, "createdAt": t}, "environment": {"air": {"temp": 11}}, "ignition": {"type": "Stop"},
            "kinetic": {"moving": False}, "lastPosition": {"type": "Feature", "geometry": {"type": "Point", "coordinates": [2.0, 47.0, 100]},
                                                            "properties": {"createdAt": t, "type": "Estimate"}}}


FORMULAIRE = """<!doctype html><div id="gigya-login-form"><input name="username"><input name="password" type="password">
<label for="gigya-checkbox-remember">rester</label><input id="gigya-checkbox-remember" type="checkbox">
<input type="submit" value="ok"><div id="e"></div></div><script>
document.querySelector("[type=submit]").onclick = async () => {
  const v = n => document.querySelector(`[name=${n}]`).value;
  const r = await fetch("/verifier" + location.search, {method: "POST", body: new URLSearchParams({u: v("username"), p: v("password")})});
  if (r.ok) document.body.innerHTML = `<button id="allow" onclick="location='${await r.text()}'">oui</button>`;
  else { const e = document.getElementById("e"); e.className = "gigya-error-msg gigya-form-error-msg gigya-error-msg-active"; e.textContent = "invalid login or password"; }
}</script>"""


class Serveur(BaseHTTPRequestHandler):
    def log_message(self, *_):
        pass

    def rendre(self, code, objet, genre="application/json"):
        corps = (objet if isinstance(objet, str) else json.dumps(objet)).encode()
        self.send_response(code)
        self.send_header("Content-Type", genre)
        self.send_header("Content-Length", str(len(corps)))
        self.end_headers()
        self.wfile.write(corps)

    def do_POST(self):
        u = urlparse(self.path)
        if u.path == "/push":                            # le service de notification d'un navigateur
            n = len(self.rfile.read(int(self.headers["Content-Length"])))
            return self.rendre(201 if n > 100 and self.headers["Authorization"].startswith("vapid t=") else 400, {})
        f = {k: v[0] for k, v in parse_qs(self.rfile.read(int(self.headers["Content-Length"])).decode()).items()}
        with Peugeot.verrou:
            if u.path == "/verifier":
                Peugeot.connexions += 1
                if f.get("p") != MDP:
                    return self.rendre(403, "non", "text/plain")
                q = {k: v[0] for k, v in parse_qs(u.query).items()}
                code = str(uuid.uuid4())
                Peugeot.codes[code] = q["code_challenge"]
                return self.rendre(200, f"{q['redirect_uri']}?code={code}&state={q['state']}", "text/plain")
            Peugeot.presentes += f["grant_type"] == "refresh_token"
            if Peugeot.panne:
                return self.close_connection_brutalement()
            if f["grant_type"] == "authorization_code":
                attendu = Peugeot.codes.pop(f["code"], None)
                calcule = base64.urlsafe_b64encode(hashlib.sha256(f["code_verifier"].encode()).digest()).decode().rstrip("=")
                if attendu is None or attendu.rstrip("=") != calcule:
                    return self.rendre(400, {"error": "invalid_grant", "error_description": "code"})
                return self.rendre(200, Peugeot.donner())
            j = f["refresh_token"]
            Peugeot.demandes.append(j)
            if j not in Peugeot.actifs:
                return self.rendre(400, {"error": "invalid_grant", "error_description": "grant is invalid"})
            neuf = Peugeot.donner()
        time.sleep(Peugeot.lenteur)                      # l'ancien jeton est déjà mort, le nouveau pas encore arrivé
        return self.rendre(200, neuf)

    def close_connection_brutalement(self):
        self.close_connection = True
        self.connection.close()

    def do_GET(self):
        u = urlparse(self.path)
        if u.path == "/authorize":
            return self.rendre(200, FORMULAIRE, "text/html")
        if u.path == "/.well-known/openid-configuration":
            return self.rendre(503 if Peugeot.panne else 200, {})
        if Peugeot.refus or self.headers.get("Authorization") != f"Bearer {Peugeot.acces}":       # texte en vigueur depuis décembre 2026
            return self.rendre(401, {"httpCode": "401", "httpMessage": "Unauthorized", "moreInformation": "Cannot pass the security checks"})
        fin = u.path.removeprefix("/api/user/vehicles")
        if fin == "":
            return self.rendre(200, {"_embedded": {"vehicles": [
                {"vin": Peugeot.vin, "id": "voiture1", "brand": "PEUGEOT", "label": "e-208"},
                {"vin": "VR3TESTTESTTEST02", "id": "voiture2", "brand": "PEUGEOT", "label": "e-2008"}]}})
        if fin == "/voiture1/status":
            Peugeot.statuts += 1
            return self.rendre(200, statut())
        if fin == "/voiture1/trips":
            q = parse_qs(u.query)
            debut, n = int(q["indexRange"][0].rstrip("-")), min(60, int(q["pageSize"][0]))
            return self.rendre(200, {"total": TRAJETS - debut, "_embedded": {"trips": [trajet(i) for i in range(debut, min(TRAJETS, debut + n))]}})
        return self.rendre(404, {"code": 40400, "message": "rien"})


COMMUN = """#!/usr/bin/python3
import json, runpy, sys
from psa_car_controller.psa import constants as c
c.realm_info["clientsB2CPeugeot"]["oauth_url"] = "{base}/token"
c.AUTHORIZE_SERVICE["clientsB2CPeugeot"] = "{base}/authorize"
from psa_car_controller.psa.connected_car_api import configuration as k
def __init__(self, avant=k.Configuration.__init__):
    avant(self)
    self.host = "{base}/api"
k.Configuration.__init__ = __init__
"""
COLLECTEUR = COMMUN + """
import sitecustomize
sitecustomize.API, sitecustomize.JEUNE = "{base}/api", 15
from psa_car_controller.__main__ import main
main()
"""
PYTHON = COMMUN + """
from psa_car_controller.psa.setup import app_decoder
from types import SimpleNamespace
app_decoder.get_content_from_apk = lambda fichier, pays: SimpleNamespace(client_id="client", client_secret="secret")
sys.argv = sys.argv[1:]
runpy.run_path(sys.argv[0], run_name="__main__")
"""


def dire(ok, quoi):
    print("réussi" if ok else "RATÉ  ", quoi, flush=True)
    if not ok:
        raise SystemExit(1)


def attendre(quoi, test, secondes=60):
    fin = time.monotonic() + secondes
    while time.monotonic() < fin:
        if test():
            return dire(True, quoi)
        time.sleep(.1)
    dire(False, quoi)


def main():
    web = ThreadingHTTPServer(("127.0.0.1", 0), Serveur)
    threading.Thread(target=web.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{web.server_port}"
    for nom, texte in (("psa-car-controller", COLLECTEUR), ("python-psa", PYTHON)):
        (TMP / nom).write_text(texte.replace("{base}", base))
        (TMP / nom).chmod(0o755)
    sys.path[:0] = [str(RACINE / "moteur"), str(RACINE / "analyse")]
    import chemins
    import superviseur
    chemins.preparer()
    s = superviseur.Superviseur()
    config = chemins.COLLECTE / "config.json"
    garde = lambda: json.loads(config.read_text())["refresh_token"]                          # noqa: E731
    ident = {"marque": "peugeot", "pays": "FR", "email": "essai@exemple.fr", "mot_de_passe": MDP}

    def interroger():
        try:
            urllib.request.urlopen(f"http://127.0.0.1:5000/get_vehicleinfo/{VIN}", timeout=30).read()
        except OSError:
            pass
    try:
        s.relier({**ident, "mot_de_passe": "faux"}, True)
        dire(s.en_cours["code"] == 2 and not config.exists() and not chemins.COMPTE.exists(), "mauvais mot de passe : refus annoncé, rien de gardé")

        s.relier(ident, True)
        dire(s.memo["etat"] == "ok" and garde() in Peugeot.actifs, "première connexion par le navigateur caché, collecteur démarré")
        dire(oct(config.stat().st_mode)[-3:] == "600", "config.json lisible par son seul propriétaire")
        attendre("un relevé enregistré", lambda: chemins.RELEVES.exists())
        voitures = json.loads((chemins.COLLECTE / "cars.json").read_text())
        dire([v["vin"] for v in voitures] == [VIN], "deux voitures sur le compte : l'e-208 seule est suivie")

        attendre(f"historique complet : {TRAJETS} trajets en plusieurs pages", lambda: chemins.RECUS.exists() and len(json.loads(chemins.RECUS.read_text())["trajets"]) == TRAJETS)
        dire(s.archiver() and len(json.loads(chemins.HISTORIQUE.read_text())) == TRAJETS, "trajets archivés")

        n = Peugeot.statuts
        attendre("relevés suivants sans rien demander : un par minute", lambda: Peugeot.statuts > n + 1, 135)

        avant, pid = garde(), s.collecteur.p.pid
        Peugeot.acces = "expiré"
        threading.Thread(target=interroger, daemon=True).start()
        attendre("accès expiré : jeton renouvelé en route et rangé en moins de 5 secondes", lambda: garde() != avant and garde() in Peugeot.actifs, 5)
        dire(s.collecteur.p.pid == pid and Peugeot.connexions == 2, "sans relancer le collecteur ni renvoyer le mot de passe")

        time.sleep(16)                                    # le jeton n'est plus « récent »
        vus, Peugeot.lenteur, Peugeot.acces = len(Peugeot.demandes), 4, "expiré"
        for _ in range(3):                                # trois demandes à la fois : un seul renouvellement
            threading.Thread(target=interroger, daemon=True).start()
        attendre("renouvellement lent commencé", lambda: len(Peugeot.demandes) > vus)
        s.collecteur.arreter()
        dire(garde() in Peugeot.actifs and len(Peugeot.demandes) == vus + 1, "arrêt pendant un renouvellement : le nouveau jeton est rangé avant de partir")
        Peugeot.lenteur = 0
        s.veiller(force=True)
        dire(s.memo["etat"] == "ok" and Peugeot.connexions == 2, "redémarrage : repart avec ce jeton, sans mot de passe")
        n, Peugeot.refus = Peugeot.presentes, True
        interroger()
        Peugeot.refus = False
        dire(Peugeot.presentes == n and garde() in Peugeot.actifs, "accès tout neuf refusé (panne) : le jeton n'est pas risqué")

        s.collecteur.p.kill()                             # coupure de courant juste après un renouvellement
        s.collecteur.p.wait()
        s.veiller(force=True)
        dire(s.memo["etat"] == "ok" and Peugeot.connexions == 2, "coupure brutale : reprise avec le jeton rangé, sans mot de passe")

        s.collecteur.arreter()
        Peugeot.panne, n = True, Peugeot.presentes
        s.veiller(force=True)
        dire(s.memo["etat"] == "reseau" and garde() in Peugeot.actifs and Peugeot.presentes == n, "serveur en panne : reconnu, le jeton n'est même pas envoyé")
        dire(s.lancer_connexion("reconnecter", ident)[0] == 5 and Peugeot.connexions == 2, "pendant la panne, le mot de passe n'est pas envoyé non plus")
        Peugeot.panne = False
        s.veiller(force=True)
        dire(s.memo["etat"] == "ok" and Peugeot.connexions == 2, "serveur revenu : reprise toute seule")

        s.collecteur.arreter()
        Peugeot.actifs = set()                            # Peugeot révoque tout
        s.collecteur.demarrer()
        dire(s.collecteur.attendre() == "mort", "jeton révoqué : reconnu")
        s.veiller()
        dire(s.memo["etat"] == "ok" and garde() in Peugeot.actifs and Peugeot.connexions == 3, "reconnecté tout seul avec le compte gardé")
        dire(len(Peugeot.demandes) == len(set(Peugeot.demandes)), "aucun jeton présenté deux fois")

        s.collecteur.arreter()
        s.preparer_a_la_main()
        attente = json.loads(superviseur.ATTENTE.read_text())
        q = {k: v[0] for k, v in parse_qs(urlparse(attente["url"]).query).items()}
        code = str(uuid.uuid4())
        Peugeot.codes[code] = q["code_challenge"]
        dire(s.attente() == {"url": attente["url"], "state": q["state"]} and len(q["state"]) >= 20, "connexion manuelle : réponse attendue connue (state)")
        s.finir_a_la_main(code)
        dire(s.memo["etat"] == "ok" and not superviseur.ATTENTE.exists() and Peugeot.connexions == 3, "connexion finie à la main avec un code")

        avant, suivie = garde(), Peugeot.vin               # la même chose, mais avec un compte qui contient une autre voiture
        Peugeot.vin = "VR3TESTTESTTEST99"
        s.collecteur.arreter()
        s.preparer_a_la_main()
        q = {k: v[0] for k, v in parse_qs(urlparse(s.attente()["url"]).query).items()}
        code = str(uuid.uuid4())
        Peugeot.codes[code] = q["code_challenge"]
        actifs = set(Peugeot.actifs)
        dit = s.lancer_connexion("code", {"code": code, "titulaire": chemins.TITULAIRE.read_text()})
        Peugeot.vin, Peugeot.actifs = suivie, actifs
        dire(dit[0] == 3 and "voiture suivie" in dit[1] and garde() == avant and not s.attente(), "connexion manuelle avec un autre compte : refusée, accès conservé")
        s.veiller(force=True)
        dire(s.memo["etat"] == "ok", "et le suivi reprend avec l'accès conservé")

        dire(len(s.cle_alertes() or "") == 87 and s.pousser("envoyer", {"cle": json.loads(chemins.ALERTES.read_text())["cle"], "message": {}, "abonnements": [
            {"endpoint": base + "/push", "p256dh": s.cle_alertes(), "auth": "A" * 22}]})["codes"] == [201], "notification chiffrée et envoyée avec le Python du collecteur")

        textes = "".join(f.read_text(errors="replace") for f in TMP.rglob("*") if f.is_file() and f != chemins.COMPTE and f.parent != TMP)
        dire(MDP not in textes, "le mot de passe n'est écrit nulle part ailleurs que dans le fichier du compte")
        dire(VIN not in "".join(f.read_text() for f in (chemins.COLLECTE / "brut").glob("*")), "numéro de série masqué dans l'archive")
    finally:
        s.collecteur.arreter()
    print("tout est bon")


main()
