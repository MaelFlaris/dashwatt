#!/usr/bin/env python3
"""Kilomètres à péage de chaque arête du réseau, ajoutés à site/routes.json. À lancer après routes.py et altitudes.py.

    ROUTE500=<dossier de TRONCON_ROUTE.shp et .dbf> python3 cartes/peages.py

Champ ACCES de ROUTE 500 (« A péage »), édition 2021. `pe` : rangs des arêtes payantes, en écarts ; `ph` : hectomètres
payants. `pv` : arêtes du viaduc de Millau, dont le tarif est un forfait et non un prix au kilomètre.
Les arêtes ne changent pas : la version reste la même, bornes.json et evenements.json restent valables.
"""
import json
import os

import numpy as np
from routes import SITE, graphe


def main():
    t, _, L, G, _, util, _ = graphe()
    corps = json.loads((SITE / "routes.json").read_text(encoding="utf-8"))
    hm = [max(1, round(g[2] * 10)) for g in G]
    if corps["version"] != f"{len(util)}-{len(G)}-a" or corps["hm"] != hm:
        raise SystemExit("routes.json ne vient pas de ces routes : relancer routes.py")
    lire = lambda c: np.char.strip(np.char.decode(np.asarray(t[c]), "latin-1"))
    paye, nom = lire("ACCES") == "A péage", lire("NUM_ROUTE")
    long = lambda i: float(np.hypot(*np.diff(L[i], axis=0).T).sum())
    P = [round(sum(long(i) for i, _ in g[4] if paye[i]) / 100) for g in G]
    rangs = [k for k, p in enumerate(P) if p]
    corps["pe"] = np.diff([0, *rangs]).tolist()
    corps["ph"] = [P[k] for k in rangs]
    corps["pv"] = [k for k in rangs if any(paye[i] and nom[i] == "A75" for i, _ in G[k][4])]
    tmp = SITE / "routes.json.tmp"
    tmp.write_text(json.dumps(corps, separators=(",", ":")), encoding="utf-8")
    os.replace(tmp, SITE / "routes.json")
    print(f"péages : {len(rangs)} arêtes, {sum(P) / 10:.0f} km, viaduc de Millau : {corps['pv']}")


if __name__ == "__main__":
    main()
