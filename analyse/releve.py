"""Ce qu'un relevé de la voiture dit à lui seul. Bibliothèque standard seulement : `mvp/etat.py` passe chaque minute."""
import json
import re
from datetime import datetime, timedelta

DUREE = re.compile(r"P(?:(\d+)D)?(?:T(?:(\d+)H)?(?:(\d+)M)?(?:([\d.]+)S)?)?")


def lignes(fichier):
    """Les lignes entières du fichier des relevés. Une ligne coupée (arrêt brutal de la machine) ne fait perdre qu'elle-même."""
    with open(fichier, encoding="utf-8", errors="replace") as f:
        for ligne in f:
            try:
                if isinstance(json.loads(ligne), dict):
                    yield ligne
            except ValueError:
                continue


def reste_annonce(r):
    """Minutes jusqu'à 100 % annoncées par la voiture sur prise lente, sinon None.

    Sur borne rapide on s'en passe : nos propres recharges disent mieux. PT0S veut dire
    « inconnu », pas « fini ». Pas encore de vitesse = la voiture n'a pas fini d'estimer.
    """
    if r.get("charge") != "InProgress" or r.get("mode") != "Slow" or not r.get("vitesse_charge"):
        return None
    m = DUREE.fullmatch(r.get("reste") or "")
    if not m:
        return None
    j, h, mn, s = (float(x or 0) for x in m.groups())
    return round(j * 1440 + h * 60 + mn + s / 60) or None


def complet(r):
    """Un relevé sans niveau ou sans compteur ne remplace pas le dernier complet."""
    return r.get("niveau") is not None and r.get("km") is not None


def roule(avant, r):
    """Contact mis, et compteur qui a avancé depuis moins de 5 minutes. Peugeot dit « contact mis », jamais « en route »."""
    if r.get("contact") in (None, "Stop") or r.get("charge") == "InProgress":
        return False
    t = datetime.fromisoformat(r["t"].replace("Z", "+00:00"))
    return any(a["km"] < r["km"] and t - datetime.fromisoformat(a["t"].replace("Z", "+00:00")) <= timedelta(minutes=5) for a in avant if complet(a))


def leger(r, avant=()):
    en_charge = r.get("charge") == "InProgress"
    return {"t": r["t"], "niveau": round(r["niveau"]), "affichee": r.get("autonomie"),
            "etat": "charge" if en_charge else "route" if r.get("contact") not in (None, "Stop") else "garee",
            "roule": roule(avant, r), "branchee": bool(r.get("branchee")), "rapide": en_charge and r.get("mode") == "Quick",
            "reste": reste_annonce(r), "temp": r.get("temp"), "compteur": round(r["km"])}
