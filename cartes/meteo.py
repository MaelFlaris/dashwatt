#!/usr/bin/env python3
"""
Température heure par heure dans un département, pour les trajets que le capteur de la voiture n'a pas mesurés.

    python3 cartes/meteo.py [département] [--si-utile]

Sans département : celui où la voiture passe le plus de journées. Écrit DONNEES/meteo.csv (t;temp) : médiane des stations Météo-France de plaine (Licence Ouverte). Seul le numéro du
département est demandé, jamais un lieu ni un trajet. Météo-France publie avec un à quatre jours de retard.
"""
import json
import re
import sys
import time
import urllib.request
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "analyse"))
import lieux  # noqa: E402
from chemins import CARTES, METEO  # noqa: E402

JEU = "https://www.data.gouv.fr/api/1/datasets/donnees-climatologiques-de-base-horaires/"
JOURS = 400
ALTITUDE_MAX = 150     # m : au-delà, une station ne dit plus la température de la plaine


def heures(chemin):
    m = pd.read_csv(chemin, sep=";", usecols=["ALTI", "AAAAMMJJHH", "T"])
    plaine = m["ALTI"] <= max(ALTITUDE_MAX, m["ALTI"].quantile(.25))       # en montagne, le quart le plus bas des stations
    m = m[plaine & m["T"].notna()]
    t = pd.to_datetime(m["AAAAMMJJHH"].astype(str), format="%Y%m%d%H", utc=True)
    h = m["T"].groupby(t).median().round(1)
    return h[h.index >= h.index[-1] - pd.Timedelta(days=JOURS)].rename_axis("t").rename("temp")


def main():
    dep = next((a for a in sys.argv[1:] if re.fullmatch(r"\d\d|2[AB]", a)), None) or lieux.departement()
    if not dep:                     # position non partagée, ou voiture hors de France
        return
    marque = CARTES / f"meteo-{dep}.csv.gz"
    if "--si-utile" in sys.argv and METEO.exists() and marque.exists() and time.time() - METEO.stat().st_mtime < 20 * 3600:
        return
    zone = "20" if dep in ("2A", "2B") else dep
    with urllib.request.urlopen(JEU, timeout=60) as r:
        url = next(x["url"] for x in json.load(r)["resources"] if re.search(rf"/H_{zone}_latest[^/]*$", x["url"]))
    tmp = marque.with_suffix(".part")
    with urllib.request.urlopen(url, timeout=300) as r:
        tmp.write_bytes(r.read(100_000_000))
    for ancien in CARTES.glob("meteo-*.csv.gz"):
        ancien.unlink()
    tmp.replace(marque)
    h = heures(marque)
    tmp = METEO.with_suffix(".tmp")
    h.to_csv(tmp, sep=";")
    tmp.replace(METEO)
    print(f"météo du {dep} : {len(h)} heures, jusqu'au {h.index[-1]:%d/%m/%Y %H h}")


if __name__ == "__main__":
    main()
