#!/usr/bin/env python3
"""Rues et lieux-dits de chaque commune, pour l'adresse d'arrivée du calculateur de trajet.

    python3 cartes/rues.py [département…]

Source : Base Adresse Nationale (licence ouverte). Écrit site/rues/<code INSEE>.json : [[nom, lat, lon], …].
Le navigateur ne demande que le fichier de la commune choisie, à ce serveur : la rue cherchée ne part nulle part.
Relancer une ou deux fois par an ; les fichiers d'un département ne sont remplacés que s'il est complet.
"""
import io
import json
import sys
import urllib.request
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "analyse"))
from chemins import PAGE  # noqa: E402

SORTIE = PAGE / "rues"
URL = "https://adresse.data.gouv.fr/data/ban/adresses/latest/csv/adresses-{}.csv.gz"
DEPARTEMENTS = [f"{n:02d}" for n in range(1, 96) if n != 20]           # métropole sans la Corse, comme le réseau routier


def par_commune(a):
    """{code INSEE: [[rue, lat, lon], …]} : le numéro médian de chaque rue, un vrai point de la rue plutôt qu'une moyenne."""
    a = a.dropna(subset=["nom_voie", "code_insee", "lat", "lon"]).copy()
    a["num"] = pd.to_numeric(a["numero"], errors="coerce").fillna(0)
    a = a.sort_values(["code_insee", "nom_voie", "num"])
    g = a.groupby(["code_insee", "nom_voie"], sort=False)
    m = a[g.cumcount() == g["num"].transform("size") // 2]
    out = {}
    for x in m.itertuples():
        out.setdefault(x.code_insee, []).append([str(x.nom_voie)[:60], round(x.lat, 4), round(x.lon, 4)])
    return out


def main():
    SORTIE.mkdir(exist_ok=True)
    for d in sys.argv[1:] or DEPARTEMENTS:
        with urllib.request.urlopen(URL.format(d), timeout=180) as r:
            brut = r.read(200_000_000)
        a = pd.read_csv(io.BytesIO(brut), compression="gzip", sep=";", dtype={"code_insee": str, "numero": str},
                        usecols=["numero", "nom_voie", "code_insee", "lat", "lon"], low_memory=False)
        C = par_commune(a)
        if len(C) < 1:
            raise ValueError(f"{d} : vide")
        for code, rues in C.items():
            (SORTIE / f"{code}.json").write_text(json.dumps(rues, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
        print(d, len(C), "communes", sum(map(len, C.values())), "rues", flush=True)


if __name__ == "__main__":
    main()
