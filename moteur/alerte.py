"""
L'alerte de recharge : une notification cinq minutes avant 80 %, puis une autre à 80 % si la recharge continue.

Rien n'est commandé à la voiture. Ici, seulement ce qui se décide (testé sans réseau) et la liste des appareils à prévenir ;
pousser.py chiffre et envoie, superviseur.py fait passer le temps.
"""
import base64
import hashlib
import json
import os
from datetime import datetime, timedelta
from urllib.parse import urlparse

import chemins
import releve

SEUIL, AVANCE = 80, timedelta(minutes=5, seconds=40)      # un relevé par minute : annoncé à 5 min, à peu près
FRAIS = timedelta(minutes=10)               # au-delà, la voiture ne dit plus rien : on ne devine pas
COUPURE = timedelta(minutes=10)             # une charge interrompue moins longtemps est la même recharge
FENETRE = {True: timedelta(minutes=10), False: timedelta(hours=1)}      # pour mesurer le rythme : borne rapide, prise lente
APPAREILS, ESSAIS = 10, 6
# Les services de notification des navigateurs, et eux seuls : l'adresse vient du navigateur, le serveur ne doit pas appeler n'importe quoi.
SERVICES = ("fcm.googleapis.com", ".push.services.mozilla.com", ".push.apple.com", ".notify.windows.com")


# --- décider ---------------------------------------------------------------

def quand(r):
    return datetime.fromisoformat(r["t"].replace("Z", "+00:00"))


def derniers(fichier, octets=131072):
    """Les relevés complets de la fin du fichier, du plus ancien au plus récent."""
    with open(fichier, "rb") as f:
        taille = os.fstat(f.fileno()).st_size
        f.seek(max(0, taille - octets))
        lignes = f.read().splitlines()[1 if taille > octets else 0:]        # la première est coupée
    L = []
    for ligne in lignes:
        try:
            r = json.loads(ligne)
            if releve.complet(r):
                quand(r)
                L.append(r)
        except (ValueError, KeyError, TypeError, AttributeError):          # ligne en cours d'écriture
            continue
    return L


def recharge(L):
    """Les relevés de la recharge en cours, [] s'il n'y en a pas. Une brève coupure ne la termine pas, un déplacement si."""
    S = []                                   # à l'envers, du plus récent au plus ancien
    for r in reversed(L):
        if r.get("charge") == "InProgress":
            if S and abs(r["km"] - S[-1]["km"]) >= 1:
                break
            S.append(r)
        elif not S or quand(S[-1]) - quand(r) >= COUPURE:
            break
    return S[::-1]


def rythme(S):
    """Points de batterie par minute, mesurés sur les derniers relevés. None s'il n'y a pas encore de quoi mesurer."""
    fin = quand(S[-1])
    F = [r for r in S if fin - quand(r) <= FENETRE[S[-1].get("mode") == "Quick"]]
    minutes, gagne = (fin - quand(F[0])).total_seconds() / 60, F[-1]["niveau"] - F[0]["niveau"]
    return gagne / minutes if minutes >= 2 and gagne >= 2 else None


def decider(L, memo, maintenant):
    """(memo, annonce). annonce : None, ou (drapeau, titre, texte). Le drapeau n'est posé qu'une fois l'envoi réussi : voir superviseur.py."""
    S = recharge(L)
    if not S:
        return memo, None
    r, neuve = S[-1], not memo.get("vu") or memo["vu"] < S[0]["t"]
    memo = {"depart": S[0]["niveau"]} if neuve else dict(memo)
    memo["vu"] = r["t"]
    age, n = maintenant - quand(r), r["niveau"]
    if memo["depart"] >= SEUIL or age > FRAIS:
        return memo, None
    if n >= SEUIL:
        return memo, None if memo.get("atteint") else ("atteint", f"Batterie à {round(n)} %", "La recharge continue.")
    if memo.get("bientot") or memo["depart"] >= SEUIL - 2:          # branchée à 78 % : la prévenir aussitôt n'apprendrait rien
        return memo, None
    v = rythme(S)
    reste = timedelta(minutes=(SEUIL - n) / v) - age if v else None
    if reste is None:
        return memo, ("bientot", f"Bientôt {SEUIL} %", f"Batterie à {round(n)} %.") if n >= SEUIL - 2 else None
    if reste > AVANCE:
        return memo, None
    m = round(reste.total_seconds() / 60)
    return memo, ("bientot", f"Bientôt {SEUIL} %", f"Batterie à {round(n)} %. {SEUIL} % dans {m} min environ." if m >= 1 else f"Batterie à {round(n)} %.")


# --- les appareils à prévenir ------------------------------------------------

def lire():
    try:
        x = json.loads(chemins.ALERTES.read_text(encoding="utf-8"))
        return x if isinstance(x, dict) else {}
    except (OSError, ValueError):
        return {}


def ecrire(x):
    chemins.ecrire(chemins.ALERTES, json.dumps(x, ensure_ascii=False))


def empreinte(adresse):
    """De quoi reconnaître un appareil sur la page sans jamais en renvoyer l'adresse."""
    return hashlib.sha256(adresse.encode()).hexdigest()[:16]


def octets(texte):
    return base64.urlsafe_b64decode(texte + "=" * (-len(texte) % 4))


def controler(x):
    """L'abonnement donné par le navigateur, réduit à ses trois champs. ValueError s'il est douteux."""
    try:
        adresse, p, a = x["endpoint"], x["keys"]["p256dh"], x["keys"]["auth"]
        u = urlparse(adresse)
        bon = (len(adresse) <= 1000 and adresse.isascii() and adresse.isprintable() and " " not in adresse and u.scheme == "https"
               and u.netloc == u.hostname and any(u.hostname == s or s[0] == "." and u.hostname.endswith(s) for s in SERVICES)
               and len(p) < 200 and len(a) < 100 and len(octets(p)) == 65 and octets(p)[0] == 4 and len(octets(a)) == 16)
    except (KeyError, TypeError, AttributeError, ValueError):
        bon = False
    if not bon:
        raise ValueError("abonnement")
    return {"endpoint": adresse, "p256dh": p, "auth": a}


def permis(qui):
    """Le compte du proxy a-t-il encore accès à la page ? Sans DASHWATT_UTILISATEURS, il n'y a qu'un propriétaire, sans nom."""
    noms = {u.strip() for u in os.environ.get("DASHWATT_UTILISATEURS", "").split(",") if u.strip()}
    return not noms or qui in noms


def a(x, qui):
    """Les abonnements de ce compte."""
    return [b for b in x.get("abonnements", []) if b.get("qui", "") == qui]


def valables(x):
    """Ceux à prévenir : un compte retiré de la liste ne reçoit plus rien, même si son appareil est toujours abonné."""
    return [b for b in x.get("abonnements", []) if permis(b.get("qui", ""))]


def attribuer(x):
    """Les appareils abonnés avant qu'on note leur compte reviennent au propriétaire, s'il n'y en a qu'un."""
    noms = [u.strip() for u in os.environ.get("DASHWATT_UTILISATEURS", "").split(",") if u.strip()]
    return {**x, "abonnements": [{"qui": noms[0], **b} if len(noms) == 1 else b for b in x["abonnements"]]} if x.get("abonnements") else x


class Complet(Exception):
    pass


def ajouter(x, abonnement, qui=""):
    """Au nom du compte qui l'a confirmé. Jamais à la place d'un autre : au-delà de dix appareils, il faut d'abord en retirer."""
    autres = [a for a in x.get("abonnements", []) if a["endpoint"] != abonnement["endpoint"]]
    if len(autres) >= APPAREILS:
        raise Complet
    return {**x, "abonnements": [*autres, {**abonnement, "qui": qui}]}


def retirer(x, empreintes):
    return {**x, "abonnements": [a for a in x.get("abonnements", []) if empreinte(a["endpoint"]) not in empreintes]}
