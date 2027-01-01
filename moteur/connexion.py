#!/usr/bin/env python3
"""
Connexion au compte MyPeugeot, MyCitroën, MyDS, MyOpel ou MyVauxhall. Lancé par superviseur.py avec le Python de psa_car_controller, dans DONNEES/collecte,
le collecteur étant arrêté (deux programmes qui renouvellent le même jeton s'invalident l'un l'autre).

    connexion.py premiere      entrée : {"marque", "pays", "email", "mot_de_passe"}
    connexion.py reconnecter   entrée : idem ; ne remplace que le jeton
    connexion.py preparer      prépare une connexion à la main pour un compte déjà relié
    connexion.py code          entrée : {"code", "titulaire"} ; finit une connexion à la main, si le compte contient toujours la voiture suivie

Les identifiants arrivent par l'entrée standard : ni la ligne de commande, ni les journaux ne les voient.
Dernière ligne de sortie, en JSON : {"message", "detail"} ; "detail" (où l'échec a eu lieu, sans aucune donnée) va au journal. Codes : 0 réussi, 2 refusé, 3 autre échec, 4 à finir à la main, 5 service en panne.
"""
import glob
import hashlib
import json
import logging
import os
import re
import sys
import tempfile
import time
import traceback
from urllib.parse import parse_qs, urljoin, urlparse

CONFIG, ATTENTE = "config.json", "connexion-en-attente.json"
MOTS = r"(password|mot de passe|login|identifiant|passwort|kennwort|contraseña|senha|wachtwoord)"
FAUX = r"(invalid|incorrect|wrong|erroné|falsch|ungültig|errat|onjuist)"
REFUS = re.compile(rf"403042|{FAUX}[^.]*{MOTS}|{MOTS}[^.]*{FAUX}", re.I)
MARQUES = {"peugeot": "com.psa.mym.mypeugeot", "citroen": "com.psa.mym.mycitroen", "ds": "com.psa.mym.myds",
           "opel": "com.psa.mym.myopel", "vauxhall": "com.psa.mym.myvauxhall"}
A_LA_MAIN = "Échec de la connexion automatique. Terminez-la manuellement ci-dessous."


def dire(code, message, e=None):
    print(json.dumps({"message": message, "detail": ou(e) if e else None}, ensure_ascii=False))
    return code


def ou(e):
    """Où l'échec a eu lieu : types, fichiers, lignes, clé manquante, page atteinte. Jamais le texte de l'erreur, qui peut contenir l'e-mail."""
    dits = []
    while e and len(dits) < 4:
        pas = traceback.extract_tb(e.__traceback__)
        pas = [x for x in pas if "psa_car_controller" in x.filename or x.filename.endswith("connexion.py")] or pas
        dit = type(e).__name__ + (f" {os.path.basename(pas[-1].filename)}:{pas[-1].lineno}" if pas else "")
        if isinstance(e, KeyError) and re.fullmatch(r"[A-Za-z_]{1,40}", str(e.args[0] if e.args else "")):
            dit += f" clé « {e.args[0]} »"
        if isinstance(getattr(e, "url", None), str):
            u = urlparse(e.url)
            dit += f" page {u.hostname}{u.path}"
        if (i := str(e).find("Authentication failed")) >= 0:      # le message affiché par le formulaire
            dit += " « " + re.sub(r"\S*@\S*", "…", " ".join(str(e)[i:i + 200].split())) + " »"
        dits.append(dit)
        e = e.__cause__ or e.__context__
    return " < ".join(dits)


def refuse(e):
    """Un mot de passe vraiment refusé n'est plus jamais réessayé : ne pas y ranger un blocage passager, lui aussi annoncé « Authentication failed »."""
    return "Authentication failed" in str(e) and bool(REFUS.search(str(e)))


def ranger(chemin, objet):
    """Atomique, et lisible par son seul propriétaire (mkstemp crée en 0600)."""
    fd, tmp = tempfile.mkstemp(dir=".", prefix=".config-")
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        json.dump(objet, f, sort_keys=True, indent=4)
        f.flush()
        os.fsync(f.fileno())
    os.replace(tmp, chemin)
    d = os.open(".", os.O_RDONLY)          # le remplacement lui-même doit survivre à une coupure de courant
    os.fsync(d)
    os.close(d)


def lire(chemin):
    with open(chemin, encoding="utf-8") as f:
        return json.load(f)


def gestionnaire(cfg):
    from oauth2_client.credentials_manager import ServiceInformation
    from psa_car_controller.psa.constants import AUTHORIZE_SERVICE, realm_info
    from psa_car_controller.psa.oauth import OpenIdCredentialManager
    r = cfg["realm"]
    s = ServiceInformation(AUTHORIZE_SERVICE[r], realm_info[r]["oauth_url"], cfg["client_id"], cfg["client_secret"],
                           ["openid profile"], True)
    return OpenIdCredentialManager.create(s, realm_info[r]["scheme"], cfg["country_code"]), realm_info[r]["scheme"]


def nouvelle(ident):
    """La configuration du compte, sans jeton. Les identifiants du client se lisent dans l'application officielle.

    InitialSetup, en amont, demande ensuite le numéro de client à un service de la marque, qui ne le donne plus toujours (KeyError « id »).
    Il ne sert qu'aux commandes à distance, coupées ici : une empreinte de l'e-mail suffit à distinguer deux comptes.
    """
    from psa_car_controller.psa.constants import BRAND
    from psa_car_controller.psa.setup.app_decoder import get_content_from_apk
    paquet = MARQUES[ident["marque"]]
    try:
        p = get_content_from_apk(paquet.split(".")[-1] + ".apk", ident["pays"])
    finally:
        for f in glob.glob("*.apk*"):       # 120 Mo devenus inutiles
            os.unlink(f)
    empreinte = hashlib.sha256(ident["email"].strip().lower().encode()).hexdigest()[:24]
    return {"proxies": {"http": "", "https": ""}, "refresh_token": None, "client_id": p.client_id, "client_secret": p.client_secret,
            "abrp": None, "remote_refresh_token": None, "customer_id": f"{BRAND[paquet]['brand_code']}-{empreinte}",
            "realm": BRAND[paquet]["realm"], "country_code": ident["pays"], "weather_api": None, "co2_signal_api": None}


def en_attente(cfg, g, url, scheme):
    """`state` et la date : serveur.py n'accepte que la réponse à cette demande-ci, pendant dix minutes."""
    ranger(ATTENTE, {"cfg": cfg, "verificateur": g.code_verifier, "url": url, "scheme": scheme,
                     "state": parse_qs(urlparse(url).query)["state"][0], "quand": time.time()})


def oublier_attente():
    if os.path.exists(ATTENTE):
        os.unlink(ATTENTE)


def finir(cfg, g, code, titulaire=None):
    g.connect_with_code(code)
    if not g.refresh_token:
        return dire(3, "Connexion non confirmée par le constructeur. Réessayez plus tard.")
    if titulaire and (refus := autre_voiture(cfg, g, titulaire)):
        return dire(3, refus)
    ranger(CONFIG, {**cfg, "refresh_token": g.refresh_token})
    oublier_attente()
    return dire(0, "Compte relié.")


def voitures(cfg, g):
    """Les numéros de série du compte qui vient de répondre, demandés comme le fait le collecteur. None si le service ne répond pas."""
    import requests
    from psa_car_controller.psa.connected_car_api.configuration import Configuration
    for n in range(3):
        time.sleep(2 * n)
        try:
            r = requests.get(Configuration().host + "/user/vehicles", params={"client_id": cfg["client_id"]}, timeout=30,
                             headers={"Accept": "application/hal+json", "Authorization": f"Bearer {g.access_token}", "x-introspect-realm": cfg["realm"]})
            if r.status_code == 200:
                return {v["vin"] for v in r.json()["_embedded"]["vehicles"]}
        except (requests.RequestException, ValueError, LookupError, TypeError):
            continue
    return None


def autre_voiture(cfg, g, titulaire):
    """À la main, on peut se connecter avec un autre compte que celui annoncé : ses trajets se mélangeraient aux anciens. Le message de refus, ou None."""
    if hashlib.sha256(str(cfg["customer_id"]).encode()).hexdigest()[:16] != titulaire or not os.path.exists("cars.json"):
        return None                            # rien à mélanger : superviseur.py met de côté les données d'un autre titulaire
    suivies = {v.get("vin") for v in lire("cars.json")} - {None}
    vues = voitures(cfg, g) if suivies else set()
    if vues is None:
        return "Vérification de la voiture impossible. Réessayez plus tard."
    return "Ce compte ne contient pas la voiture suivie. Accès actuel conservé." if suivies and not suivies & vues else None


def debout(g):
    import requests
    try:
        return requests.get(urljoin(g.service_information.token_service, ".well-known/openid-configuration"), timeout=20).status_code < 500
    except requests.RequestException:
        return False


def connecter(cfg, ident):
    from psa_car_controller.psa.setup import headless_oauth as ho
    g, scheme = gestionnaire(cfg)
    if not debout(g):
        return dire(5, "Service de connexion du constructeur en panne. Réessayez plus tard.")
    url = g.generate_redirect_url()
    try:
        code = ho.get_oauth_code_headless(url, ident["email"], ident["mot_de_passe"], scheme)
    except Exception as e:                                    # noqa: BLE001 : on classe l'échec, sans rien recopier de la page
        if refuse(e):
            return dire(2, "E-mail ou mot de passe incorrect.", e)
        en_attente(cfg, g, url, scheme)
        return dire(4, A_LA_MAIN, e)
    return finir(cfg, g, code)


def main():
    logging.disable(logging.CRITICAL)      # en amont, une erreur est écrite avec l'adresse appelée, mot de passe compris
    action = sys.argv[1]
    entree = json.load(sys.stdin) if action != "preparer" else {}
    try:
        if action == "premiere":
            try:
                cfg = nouvelle(entree)
            except Exception as e:                            # noqa: BLE001
                return dire(3, "Préparation de la connexion impossible. Réessayez dans quelques minutes.", e)
            return connecter(cfg, entree)
        if action == "reconnecter":
            return connecter(lire(CONFIG), entree)
        if action == "preparer":
            cfg = lire(CONFIG)
            g, scheme = gestionnaire(cfg)
            en_attente(cfg, g, g.generate_redirect_url(), scheme)
            return dire(4, "Connexion manuelle prête.")
        if action == "code":
            a = lire(ATTENTE)
            oublier_attente()                  # un seul essai par demande, réussi ou non
            g, _ = gestionnaire(a["cfg"])
            g.code_verifier = a["verificateur"]
            return finir(a["cfg"], g, entree["code"], entree.get("titulaire"))
    except Exception as e:                                    # noqa: BLE001
        if action == "code":
            return dire(3, "Code invalide ou expiré. Recommencez.", e)
        return dire(3, "Réponse inattendue du constructeur. Réessayez plus tard.", e)
    raise SystemExit("action inconnue")


if __name__ == "__main__":
    sys.exit(main())
