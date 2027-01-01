#!/usr/bin/env python3
"""Prévisions sur une grille de France, pour le calculateur de trajet : température, vent, pluie, 48 h.

    python3 cartes/previsions.py [--si-utile]

Source : Open-Meteo (CC BY 4.0). La même grille fixe est demandée à chaque fois : la requête ne dit rien
du trajet, ni de la voiture. Le choix des points utiles se fait dans le navigateur.
"""
import json
import os
import sys
import time
import urllib.request
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "analyse"))
from chemins import PAGE, SITE  # noqa: E402

CIBLE = PAGE / "previsions.json"
PAS = 0.75
CHAMPS = "temperature_2m,precipitation,wind_speed_10m,wind_direction_10m"


def grille(communes, pas=PAS):
    """Les nœuds de grille à moins d'une demi-maille d'une commune de métropole."""
    p = np.array([c[2:4] for c in communes if 41 < c[2] < 51.5 and -5.5 < c[3] < 10])
    return sorted({(round(float(a), 2), round(float(b), 2)) for a, b in np.round(p / pas) * pas})


def compacter(points, reponses):
    """Entiers : dixièmes de °C et de mm, km/h pour les composantes du vent (vers l'est, vers le nord)."""
    out = {"t0": reponses[0]["hourly"]["time"][0] + "Z", "pts": [], "temp": [], "pluie": [], "est": [], "nord": []}
    for p, r in zip(points, reponses):
        h = r["hourly"]
        v, d = np.array(h["wind_speed_10m"], float), np.radians(np.array(h["wind_direction_10m"], float))
        if h["time"][0] + "Z" != out["t0"]:
            raise ValueError("heures décalées d'un point à l'autre")
        out["pts"].append([*p, round(r["elevation"])])
        for cle, x in (("temp", np.array(h["temperature_2m"], float) * 10), ("pluie", np.array(h["precipitation"], float) * 10),
                       ("est", -v * np.sin(d)), ("nord", -v * np.cos(d))):       # la direction donnée est celle d'où vient le vent
            if np.isnan(x).any():
                raise ValueError("prévision incomplète")
            out[cle].append(np.round(x).astype(int).tolist())
    return out


def main():
    if "--si-utile" in sys.argv and CIBLE.exists() and time.time() - CIBLE.stat().st_mtime < 3 * 3600 - 120:
        return
    points, rep = grille(json.loads((SITE / "communes.json").read_text(encoding="utf-8"))), []
    for i in range(0, len(points), 50):
        q = points[i:i + 50]
        url = (f"https://api.open-meteo.com/v1/forecast?latitude={','.join(str(a) for a, _ in q)}&longitude={','.join(str(b) for _, b in q)}"
               f"&hourly={CHAMPS}&forecast_days=3&timezone=UTC")
        with urllib.request.urlopen(url, timeout=60) as r:
            rep += json.loads(r.read(20_000_000))
    if len(rep) != len(points):
        raise ValueError("réponse incomplète")
    tmp = CIBLE.with_suffix(".tmp")
    tmp.write_text(json.dumps({"lu": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), **compacter(points, rep)}, separators=(",", ":")), encoding="utf-8")
    os.replace(tmp, CIBLE)
    print(f"prévisions : {len(points)} points")


if __name__ == "__main__":
    main()
