"""Les réglages que chacun fait pour sa voiture, depuis la page. Bibliothèque standard seulement."""
import json

import chemins

# capacité utile en kWh, [bas, haut]. Haut : batterie neuve. Bas : la même avec 13 % d'usure.
BATTERIES = {"50": (40.0, 46.0), "51": (41.8, 48.1)}
USURE = .87
# Rien n'est obligatoire : "auto" prend la batterie que le compte annonce, et un prix vide se déduit des recharges (tarifs.py).
DEFAUT = {"batterie": "auto", "kwh": None, "prix_borne": None}


def valider(x):
    """Un réglage douteux est remplacé par sa valeur d'origine, jamais gardé tel quel."""
    x = x if isinstance(x, dict) else {}
    d = dict(DEFAUT)
    if str(x.get("batterie")) in (*BATTERIES, "autre"):
        d["batterie"] = str(x["batterie"])
    try:
        k = float(x.get("kwh"))
        d["kwh"] = round(k, 1) if 10 <= k <= 150 else None
    except (TypeError, ValueError):
        pass
    if d["batterie"] == "autre" and d["kwh"] is None:
        d["batterie"] = "auto"
    try:
        p = float(x.get("prix_borne"))
        d["prix_borne"] = round(p, 3) if .05 <= p <= 2 else None
    except (TypeError, ValueError):
        pass
    return d


def lire():
    try:
        return valider(json.loads(chemins.REGLAGES.read_text(encoding="utf-8")))
    except (OSError, ValueError):
        return dict(DEFAUT)


def capacites(r, annoncee=None):
    """[bas, haut] en kWh utiles, selon le réglage, sinon selon ce que le compte annonce, sinon la batterie de 50 kWh."""
    if r["batterie"] in BATTERIES:
        return BATTERIES[r["batterie"]]
    k = r["kwh"] if r["batterie"] == "autre" else annoncee
    return (round(k * USURE, 1), round(float(k), 1)) if k else BATTERIES["50"]


def garder(x):
    d = valider(x)
    chemins.ecrire(chemins.REGLAGES, json.dumps(d, ensure_ascii=False, indent=1))
    return d
