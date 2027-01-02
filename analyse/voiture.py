"""Quelle voiture ? Lu dans ce que le collecteur reçoit du compte : rien n'est supposé. Bibliothèque standard seulement."""
import json

import chemins

MARQUES = {"peugeot": "Peugeot", "citroen": "Citroën", "ds": "DS", "opel": "Opel", "vauxhall": "Vauxhall"}
APPLIS = {"Peugeot": "MyPeugeot", "Citroën": "MyCitroën", "DS": "MyDS", "Opel": "MyOpel", "Vauxhall": "MyVauxhall"}


def lire():
    """{nom, marque, appli, kwh, connue}. `connue` : les valeurs de départ et la notice, publiées pour la e-208, sont les siennes.

    Un modèle absent de sa table est appelé « unknown » par le collecteur, qui lui attribue 46 kWh d'office : ni ce nom ni cette batterie ne sont repris."""
    try:
        v = json.loads((chemins.COLLECTE / "cars.json").read_text(encoding="utf-8"))[0]
    except (OSError, ValueError, LookupError, TypeError):
        v = {}
    v = v if isinstance(v, dict) else {}
    marque = MARQUES.get(str(v.get("brand") or "").lower().replace("ë", "e"), "")
    nom = str(v.get("label") or "").strip()[:40]
    nom = "" if nom.lower() == "unknown" else nom
    if marque and nom.lower().startswith(marque.lower() + " "):          # « Citroën ë-SpaceTourer » : la marque est déjà dite
        nom = nom[len(marque) + 1:].strip()
    try:
        kwh = float(v.get("battery_power")) if nom else 0
        kwh = kwh if 10 <= kwh <= 150 else None
    except (TypeError, ValueError):
        kwh = None
    return {"nom": nom, "marque": marque, "appli": APPLIS.get(marque, "l'application"), "kwh": kwh, "connue": nom.lower().replace(" ", "") in ("e-208", "e208")}
