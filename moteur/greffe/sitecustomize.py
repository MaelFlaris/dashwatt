"""
Greffe chargée au démarrage de Python dans le collecteur (PYTHONPATH=moteur/greffe, dossier courant : DONNEES/collecte).

psa_car_controller jette l'essentiel de ce que Peugeot envoie. On garde tout :

  releves.jsonl          les champs utiles aux calculs, un relevé par ligne
  brut/AAAA-MM-JJ.jsonl  chaque réponse en entier : {"recu", "source", "code", "corps"}
  import.json            l'historique des trajets gardé par Peugeot (60 jours environ), redemandé chaque jour ;
                         superviseur.py l'ajoute à l'archive, qui, elle, ne s'efface pas

Et surtout, le jeton est rangé dans config.json À L'INSTANT où Peugeot le renouvelle. Le collecteur seul attend
jusqu'à 30 secondes : une coupure dans l'intervalle perdait le nouveau, alors que l'ancien vient de mourir.

Le brut sert à répondre plus tard à des questions qu'on ne se pose pas encore :
n'y rien trier. Une réponse identique à la précédente n'est pas réécrite. Le VIN et
le numéro de client sont masqués ; aucun jeton n'y figure.

Rubriques supplémentaires (alertes, entretien…) : demandées avec le jeton du
collecteur, JAMAIS renouvelé ici, car deux renouvellements s'annulent.
Une erreur ne doit jamais empêcher le collecteur de tourner : tout est sous try.
"""
import json
import os
import re
import signal
import sys
import threading
import time
from datetime import datetime, timezone
from urllib.parse import urljoin

ICI = os.environ.get("DASHWATT_COLLECTE") or os.getcwd()
SORTIE = os.path.join(ICI, "releves.jsonl")
BRUT = os.path.join(ICI, "brut")
BATTEMENT = os.path.join(ICI, "battement")   # date de la dernière réponse, même identique : lu par superviseur.py
RECUS = os.path.join(ICI, "import.json")
API = "https://api.groupe-psa.com/connectedcar/v4"
IDENTITE = re.compile(r"\bV[FR][0-9A-HJ-NPR-Z]{15}\b|\bAP-ACNT\d+\b")

# rubrique → secondes entre deux demandes. La voiture publie un relevé par minute.
# « alerts », « alarms » et « collisions » répondent 404 quand il n'y a rien à dire :
# redemander quand même. Pour les autres, un refus veut dire un essai par jour.
RUBRIQUES = {
    "status": 55, "lastPosition": 110, "telemetry": 110, "trips": 300,
    "alerts": 600, "alarms": 600, "collisions": 21600, "maintenance": 21600, "": 86400,
}
VIDES = ("alerts", "alarms", "collisions")
GEO = ("lastPosition",)
PAR_TRAJET = ("", "/alerts", "/collisions", "/ecoaching", "/telemetry", "/wayPoints")
JOUR, PAUSE_429 = 86400, 21600
IMPORT = 20 * 3600      # l'historique complet, une fois par jour

verrou, verrou_config, verrou_jeton = threading.Lock(), threading.Lock(), threading.Lock()
JEUNE = 1800            # secondes : un accès dure huit heures (mesuré en décembre 2026), inutile d'en redemander un aussitôt
DELAI_JETON = (10, 45)  # secondes pour joindre le serveur, puis pour sa réponse : la bibliothèque attendrait sans fin
dernier = {}        # source → dernier corps écrit
memoire = {}        # dernier relevé utile écrit


def extraire(d):
    def lire(*chemin):
        x = d
        for c in chemin:
            x = x.get(c) if isinstance(x, dict) else None
        return x
    e = next((x for x in d.get("energies") or [] if x.get("type") == "Electric"), {})
    el = (e.get("extension") or {}).get("electric") or {}
    charge = (el.get("battery") or {}).get("load") or {}
    prise = el.get("charging") or {}
    return {
        "t": e.get("createdAt"), "niveau": e.get("level"), "autonomie": e.get("autonomy"),
        "wh": charge.get("residual"), "wh_max": charge.get("capacity"), "t_wh": charge.get("createdAt"),
        "resistance": ((el.get("battery") or {}).get("health") or {}).get("resistance"),
        "branchee": prise.get("plugged"), "charge": prise.get("status"),
        "mode": prise.get("chargingMode"), "vitesse_charge": prise.get("chargingRate"),
        "reste": prise.get("remainingTime"),
        "km": lire("odometer", "mileage"), "temp": lire("environment", "air", "temp"),
        "contact": lire("ignition", "type"), "tension": lire("battery", "voltage"),
        "clim": lire("preconditioning", "airConditioning", "status"),
    }


def ajouter(chemin, ligne, mode=0o600):
    with open(os.open(chemin, os.O_WRONLY | os.O_CREAT | os.O_APPEND, mode), "a", encoding="utf-8") as f:
        f.write(ligne + "\n")


def archiver(source, corps, code=200):
    """Tout, sans tri. `corps` : texte ou octets."""
    try:
        if isinstance(corps, bytes):
            corps = corps.decode("utf-8", "replace")
        corps = IDENTITE.sub("MASQUE", corps)
        source = IDENTITE.sub("MASQUE", source)
        try:
            objet = json.loads(corps)
        except ValueError:
            objet = corps[:2000]
        if code >= 400 and isinstance(objet, dict):
            objet.pop("uuid", None)          # changent à chaque refus, sans intérêt
            objet.pop("timestamp", None)
        maintenant = datetime.now(timezone.utc)
        with verrou:
            if dernier.get(source) == (code, objet):
                return False
            if not os.path.isdir(BRUT):
                os.mkdir(BRUT, 0o700)
            ajouter(f"{BRUT}/{maintenant:%Y-%m-%d}.jsonl", json.dumps(
                {"recu": maintenant.isoformat(timespec="seconds"), "source": source,
                 "code": code, "corps": objet}, ensure_ascii=False, separators=(",", ":")))
            dernier[source] = (code, objet)
        return True
    except Exception as ex:
        print("archive brute :", type(ex).__name__, file=sys.stderr)
        return False


def battre():
    """À l'arrêt, les réponses identiques ne laissent aucune trace : celle-ci dit qu'on vit."""
    with open(BATTEMENT, "w", encoding="utf-8") as f:
        f.write(datetime.now(timezone.utc).isoformat(timespec="seconds"))


def freiner(attente):
    """Peugeot trouve qu'on demande trop : se taire le temps qu'il indique, un quart d'heure au moins, six heures au plus."""
    duree = min(max(int(attente) if str(attente).isdigit() else 0, 900), PAUSE_429)
    memoire["pause"] = time.monotonic() + duree
    print(f"trop de demandes : pause de {duree // 60} min", flush=True)


def relever(corps):
    """Ajoute le relevé utile s'il apporte du nouveau ; renvoie le relevé."""
    r = extraire(json.loads(corps))
    with verrou:
        avant = (memoire.get("r") or {}).get("t") or ""
        if avant and r["t"] and r["t"] < avant <= datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"):
            return memoire["r"]                  # Peugeot ressert parfois une vieille réponse entre deux récentes
        if r["t"] and r != memoire.get("r"):
            ajouter(SORTIE, json.dumps(r, separators=(",", ":")))
            memoire["r"] = r
    return r


def active(r):
    """Voiture en marche ou en charge : les seuls moments où tout bouge vite."""
    return bool(r) and (r.get("contact") not in (None, "Stop") or r.get("charge") == "InProgress")


def electrique(liste):
    return next((x for x in liste or [] if x.get("type") == "Electric"), {})


def trajet_utile(t):
    e0, e1 = electrique(t.get("startEnergies")), electrique(t.get("endEnergies"))
    return {"id": t["id"], "debut": t["startedAt"], "fin": t["stoppedAt"], "km": t["distance"], "compteur": t.get("startMileage"),
            "n0": e0.get("level"), "n1": e1.get("level"), "a0": e0.get("autonomy"), "a1": e1.get("autonomy"), "termine": t.get("done")}


def ranger(chemin, texte):
    """Atomique et privé : jamais de fichier tronqué, même si le courant saute."""
    tmp = f"{chemin}.{os.getpid()}.{threading.get_ident()}.tmp"
    with os.fdopen(os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), "w", encoding="utf-8") as f:
        f.write(texte)
        f.flush()
        os.fsync(f.fileno())
    os.replace(tmp, chemin)
    d = os.open(os.path.dirname(chemin) or ".", os.O_RDONLY)    # le remplacement lui-même doit survivre à une coupure de courant
    try:
        os.fsync(d)
    finally:
        os.close(d)


def ranger_jeton(jeton, chemin=None):
    """Le jeton neuf remplace l'ancien dans config.json, le reste ne bouge pas."""
    chemin = chemin or os.path.join(ICI, "config.json")
    with verrou_config:
        with open(chemin, encoding="utf-8") as f:
            cfg = json.load(f)
        if jeton and cfg.get("refresh_token") != jeton:
            cfg["refresh_token"] = jeton
            ranger(chemin, json.dumps(cfg, sort_keys=True, indent=4))


def debout(client):
    """Le serveur de connexion répond-il ? Demandé sans jeton : envoyé pendant une panne, il peut être consommé sans que le nouveau revienne."""
    import requests
    try:
        r = requests.get(urljoin(client.service_information.token_service, ".well-known/openid-configuration"), timeout=20)
        return r.status_code < 500
    except requests.RequestException:
        return False


def prudent(client, renouveler):
    """Faut-il vraiment renouveler ? En panne, Peugeot refuse (401) des accès encore bons : y répondre par un renouvellement fait tout perdre."""
    if time.monotonic() - memoire.get("jeton_recu", -JEUNE) < JEUNE:
        if not memoire.get("patience"):
            print("jeton : accès récent refusé, sans doute une panne ; on garde le jeton", flush=True)
        memoire["patience"] = True
        return False
    if not debout(client):
        print("Can't refresh token: serveur de connexion indisponible, jeton gardé", flush=True)        # lu par jeton.py
        return False
    return renouveler(client)


def renouveler_seul(client, renouveler):
    """Un renouvellement à la fois : le même jeton présenté deux fois serait refusé, et l'accès perdu."""
    avant = client.refresh_token
    with verrou_jeton:
        if client.refresh_token != avant:
            return None                          # un autre fil vient de le faire
        try:
            r = renouveler(client)
            memoire.update(jeton_recu=time.monotonic(), patience=False)
            return r
        finally:
            if client.refresh_token is None:     # effacé par la bibliothèque, ou absent de la réponse : l'ancien peut encore servir
                client.refresh_token = avant
            try:
                ranger_jeton(client.refresh_token)
            except Exception as ex:
                print("jeton non rangé :", type(ex).__name__, file=sys.stderr)


def partir(*_):
    """Arrêt demandé : finir d'abord le renouvellement en cours, sinon le nouveau jeton est perdu et l'ancien déjà mort."""
    def sortir():
        verrou_jeton.acquire(timeout=50)
        os._exit(0)
    threading.Thread(target=sortir, daemon=True).start()


class Curieux(threading.Thread):
    """Demande, une à une et sans se presser, les rubriques que le collecteur ignore."""

    def __init__(self, client):
        super().__init__(daemon=True, name="rubriques")
        self.client, self.prochain, self.trajet, self.total = client, {}, None, 0

    def demander(self, chemin):
        import requests
        geo = chemin.endswith(GEO)
        entetes, params = {"Accept": f"application/{'vnd.geo' if geo else 'hal'}+json"}, []
        self.client.update_params_for_auth(entetes, params, ["Vehicle_auth", "client_id", "realm"])
        r = requests.get(API + chemin, params=params, headers=entetes, timeout=30)
        return r.status_code, r.text

    def rubrique(self, nom, chemin, periode, maintenant):
        """Renvoie le corps si la rubrique a répondu."""
        if self.prochain.get(nom, 0) > maintenant:
            return None
        code, corps = self.demander(chemin)
        if code == 401:                      # au collecteur de renouveler, pas à nous
            raise PermissionError
        archiver(nom, corps, code)
        if code == 429:
            self.prochain = {n: maintenant + PAUSE_429 for n in (*self.prochain, *RUBRIQUES)}
            raise PermissionError
        self.prochain[nom] = maintenant + (periode if code == 200 or nom in VIDES else JOUR)
        time.sleep(1)
        return corps if code == 200 else None

    def tour(self, vehicule, maintenant):
        base = f"/user/vehicles/{vehicule}"
        en_route = active(memoire.get("r"))
        for nom, periode in RUBRIQUES.items():
            if nom == "status" and not en_route:
                continue                     # à l'arrêt, le collecteur suffit
            lent = periode if en_route else max(periode, 3600)
            chemin = base + (f"/{nom}" if nom else "")
            if nom == "trips":               # les plus récents sont en dernière page
                debut = max(0, self.total - 4)
                chemin += f"?pageSize=5&indexRange={debut}-"
            corps = self.rubrique(nom or "vehicule", chemin, lent, maintenant)
            if corps and nom == "status":
                relever(corps)
            if corps and nom == "trips":
                page = json.loads(corps)
                total = debut + page.get("total", 0)     # compté à partir de `debut`
                if self.total != total:
                    self.total, self.prochain[nom] = total, 0
                trajets = page.get("_embedded", {}).get("trips", [])
                fini = [t for t in trajets if t.get("done")]
                if fini:
                    self.trajet = max(fini, key=lambda t: t["startedAt"])["id"]
        if self.trajet and self.trajet != memoire.get("trajet"):
            for suite in PAR_TRAJET:
                self.rubrique(f"trajet{suite}", f"{base}/trips/{self.trajet}{suite}", 0, maintenant)
            memoire["trajet"] = self.trajet

    def importer(self, vehicule, maintenant):
        """Tous les trajets que Peugeot garde encore, avec le jeton du collecteur : rien à arrêter, rien à renouveler."""
        fait = os.path.getmtime(RECUS) if os.path.exists(RECUS) else 0
        if maintenant - fait < IMPORT or self.prochain.get("import", 0) > maintenant:
            return
        self.prochain["import"] = maintenant + 1800             # un échec se retente dans une demi-heure
        recus, total = {}, 0
        for _ in range(50):
            code, corps = self.demander(f"/user/vehicles/{vehicule}/trips?pageSize=60&indexRange={len(recus)}-")
            if code == 404 and not recus:
                break                                           # voiture neuve : aucun trajet encore
            if code == 401:
                self.prochain["import"] = 0
                raise PermissionError
            if code != 200:
                raise ConnectionError(code)
            page = json.loads(corps)
            lot = page.get("_embedded", {}).get("trips", [])
            total = max(total, len(recus) + page.get("total", 0)) if not recus else total
            neufs = [t for t in lot if t["id"] not in recus]
            recus.update({t["id"]: {k: v for k, v in t.items() if k != "_links"} for t in neufs})
            if not neufs or len(recus) >= total:
                break
            time.sleep(1)
        utiles = [trajet_utile(t) for t in recus.values() if t.get("stoppedAt") and t.get("distance") is not None]
        ranger(RECUS, json.dumps({"trajets": utiles, "bruts": list(recus.values()), "attendus": total}, ensure_ascii=False))
        print(f"historique : {len(recus)} trajets reçus sur {total}", file=sys.stderr, flush=True)

    def run(self):
        time.sleep(20)
        while True:
            try:
                with open(os.path.join(ICI, "cars.json"), encoding="utf-8") as f:
                    vehicule = json.load(f)[0]["vehicle_id"]
                self.importer(vehicule, time.time())
                self.tour(vehicule, time.time())
            except PermissionError:
                pass
            except Exception as ex:
                print("rubriques :", type(ex).__name__, file=sys.stderr)
            time.sleep(30)


def moteurs(corps):
    """{numéro de série: motorisation} annoncées par le compte. Plus sûr que la table du collecteur, qui croit électrique tout modèle inconnu."""
    try:
        return {v["vin"]: str(v.get("motorization") or "").lower() for v in json.loads(corps)["_embedded"]["vehicles"]}
    except (ValueError, LookupError, TypeError, AttributeError):
        return {}


def une_seule(voitures, vin=None, annonces=None):
    """La voiture suivie : celle qu'on a choisie, sinon la première électrique (pas l'essence du foyer), sinon celle qui a une prise."""
    if not voitures:
        return
    dit = lambda v: (annonces or {}).get(v.vin)
    ordre = (lambda v: vin and v.vin == vin, lambda v: "electric" in dit(v) if dit(v) else v.is_electric(),
             lambda v: "hybrid" in dit(v) if dit(v) else v.has_battery())
    choix = next((v for voulue in ordre for v in voitures if voulue(v)), voitures[0])
    voitures[:] = [choix]


def installer():
    import requests
    from oauth2_client import credentials_manager
    from psa_car_controller.psa.connected_car_api.api.vehicles_api import VehiclesApi
    from psa_car_controller.psa.connected_car_api.api_client import ApiClient
    from psa_car_controller.psa.connected_car_api.rest import ApiException
    from psa_car_controller.psa.oauth import OpenIdCredentialManager
    from psa_car_controller.psacc.application.psa_client import PSAClient, PSAClientEncoder
    lire_reponse, renouveler, voitures = ApiClient.deserialize, OpenIdCredentialManager._refresh_token, PSAClient.get_vehicles

    def deserialize(self, response, response_type):
        try:
            if response_type == "Status":
                archiver("status", response.data)
                relever(response.data)
                battre()
                if "curieux" not in memoire:
                    memoire["curieux"] = Curieux(self)
                    memoire["curieux"].start()
            else:
                archiver(f"collecteur:{response_type}", response.data)
                if (m := moteurs(response.data)):
                    memoire["moteurs"] = m
        except Exception as ex:
            print("enregistreur :", type(ex).__name__, file=sys.stderr)
        return lire_reponse(self, response, response_type)

    def _refresh_token(self):
        return renouveler_seul(self, renouveler)

    def save_config(self, name=None, force=False):
        """Comme l'original, mais atomique (il vidait le fichier avant de le réécrire), et jamais sans jeton."""
        if not self.manager.refresh_token:
            return
        texte = json.dumps(self, cls=PSAClientEncoder, sort_keys=True, indent=4)
        with verrou_config:
            if force or self._config_hash != texte:
                ranger(os.path.join(ICI, name or self.config_file), texte)
                self._config_hash = texte

    def get_vehicles(self):
        r = voitures(self)
        if not self.vehicles_list and memoire.get("liste") == 404:
            print("aucune voiture compatible", flush=True)          # lu par jeton.py
        une_seule(self.vehicles_list, os.environ.get("DASHWATT_VIN"), memoire.get("moteurs"))
        self.vehicles_list.save_cars()
        return r

    def init_erreur(self, status=None, reason=None, http_resp=None):
        erreur(self, status, reason, http_resp)
        if self.status == 401:
            self.reason = "Unauthorized"         # le collecteur ne renouvelle que sur ce mot exact
        if self.status == 429:
            freiner((self.headers or {}).get("Retry-After"))

    def interroger(self, vin, cache=False):
        if time.monotonic() < memoire.get("pause", 0):
            battre()                             # il se tait exprès : ne pas le relancer pour autant
            return self.vehicles_list.get_car_by_vin(vin).status
        return infos(self, vin, cache)

    def lister(self, *a, **k):
        try:
            r = liste(self, *a, **k)
            memoire["liste"] = 200
            return r
        except ApiException as ex:
            memoire["liste"] = ex.status
            raise

    infos, PSAClient.get_vehicle_info = PSAClient.get_vehicle_info, interroger
    erreur, liste, renouveler_maintenant = ApiException.__init__, VehiclesApi.get_vehicles_by_device, OpenIdCredentialManager.refresh_token_now
    ApiException.__init__, VehiclesApi.get_vehicles_by_device = init_erreur, lister
    OpenIdCredentialManager.refresh_token_now = lambda self: prudent(self, renouveler_maintenant)

    class Requests:
        """Le module requests, avec un délai pour les demandes de jeton."""
        post = staticmethod(lambda *a, **k: requests.post(*a, **{"timeout": DELAI_JETON, **k}))

        def __getattr__(self, nom):
            return getattr(requests, nom)

    credentials_manager.requests = Requests()
    signal.signal(signal.SIGTERM, partir)
    ApiClient.deserialize = deserialize
    OpenIdCredentialManager._refresh_token = _refresh_token
    PSAClient.save_config, PSAClient.get_vehicles = save_config, get_vehicles


if any(a.endswith("psa-car-controller") for a in getattr(sys, "orig_argv", [])):
    try:
        installer()
    except Exception as ex:
        print("enregistreur inactif :", type(ex).__name__, ex, file=sys.stderr)
