#!/usr/bin/env python3
"""Réseau routier allégé, pour chercher les bornes d'un trajet dans le navigateur.

    python3 cartes/routes.py

Source : ROUTE 500 édition 2021 (IGN, licence ouverte), TRONCON_ROUTE.shp et .dbf dans DONNEES/cartes/route500/.
Écrit site/routes.json (nœuds et arêtes) et cartes/fonds/routes-points.npz (points tous les 150 m le long des
arêtes, pour y accrocher les bornes). Les deux vont ensemble : relancer bornes_direct.py ensuite.
"""
import json
import os
import sys
from collections import defaultdict
from pathlib import Path

import numpy as np
from pyproj import Transformer

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "analyse"))
from chemins import CARTES, FONDS, SITE  # noqa: E402

R500 = Path(os.environ.get("ROUTE500") or CARTES / "route500")
POINTS = FONDS / "routes-points.npz"
# Vitesses moyennes supposées, par vocation. Celle de l'autoroute est remplacée dans la page par l'allure choisie.
VITESSE = {"Type autoroutier": 115, "Liaison principale": 72, "Liaison régionale": 60, "Bretelle": 50}
PAS = 150


def table(chemin):
    with open(chemin, "rb") as f:
        h = f.read(32)
        n, debut, large = (int.from_bytes(h[a:b], "little") for a, b in ((4, 8), (8, 10), (10, 12)))
        champs = [("_", "S1")]
        for _ in range((debut - 33) // 32):
            x = f.read(32)
            champs.append((x[:11].split(b"\0")[0].decode(), f"S{x[16]}"))
    a = np.memmap(chemin, dtype=np.dtype(champs), mode="r", offset=debut, shape=(n,))
    assert a.dtype.itemsize == large
    return a


def lignes(chemin, garder):
    """Polylignes des enregistrements gardés (tous à une seule partie dans ROUTE 500)."""
    b = np.memmap(chemin, dtype="u1", mode="r")
    pos, i, out = 100, 0, {}
    while pos < len(b):
        mots = int.from_bytes(b[pos + 4:pos + 8].tobytes(), "big")
        if garder[i]:
            c = b[pos + 8:pos + 8 + 2 * mots].tobytes()
            parties, n = int.from_bytes(c[36:40], "little"), int.from_bytes(c[40:44], "little")
            t = int.from_bytes(c[:4], "little")
            assert parties == 1 and t in (3, 13, 23)
            out[i] = np.frombuffer(c, "<f8", 2 * n, 48).reshape(n, 2)
        pos += 8 + 2 * mots
        i += 1
    return out


def contracter(aretes):
    """aretes : [(u, v, km, h, segment)]. Fusionne les nœuds de passage ; rend [(u, v, km, h, [(segment, inverse)])]."""
    vois = defaultdict(list)
    for k, (u, v, *_) in enumerate(aretes):
        vois[u].append(k)
        vois[v].append(k)
    bout = {n for n, l in vois.items() if len(l) != 2}
    vus, out = set(), []

    def suivre(n, k):
        depart, km, h, segs = n, 0, 0, []
        while True:
            vus.add(k)
            u, v, d, t, s = aretes[k]
            inverse = n != u
            n = u if inverse else v
            km, h = km + d, h + t
            segs.append((s, inverse))
            if n in bout or n == depart:
                return depart, n, km, h, segs
            k = next(x for x in vois[n] if x != k)
    for n in bout:
        for k in vois[n]:
            if k not in vus:
                out.append(suivre(n, k))
    return out                                          # les anneaux isolés, sans carrefour, ne mènent nulle part


def graphe():
    """Les arêtes du réseau, toujours dans le même ordre : peages.py s'y réfère par leur rang."""
    t = table(R500 / "TRONCON_ROUTE.dbf")
    voc = np.char.strip(np.char.decode(np.asarray(t["VOCATION"]), "latin-1"))
    garder = np.isin(voc, list(VITESSE))
    L = lignes(R500 / "TRONCON_ROUTE.shp", garder)
    noeuds, aretes = {}, []
    num = lambda p: noeuds.setdefault((round(p[0]), round(p[1])), len(noeuds))
    for i, xy in L.items():
        km = float(np.hypot(*np.diff(xy, axis=0).T).sum()) / 1000
        aretes.append((num(xy[0]), num(xy[-1]), km, km / VITESSE[str(voc[i])], i))
    G = contracter(aretes)
    # la plus grande partie d'un seul tenant : les îles et les bouts orphelins faussent l'accrochage
    from scipy.sparse import coo_matrix
    from scipy.sparse.csgraph import connected_components
    N = len(noeuds)
    u, v = np.array([g[0] for g in G]), np.array([g[1] for g in G])
    _, comp = connected_components(coo_matrix((np.ones(len(G)), (u, v)), shape=(N, N)), directed=False)
    bon = comp == np.bincount(comp[np.r_[u, v]]).argmax()
    G = [g for g in G if bon[g[0]] and g[0] != g[1]]
    meilleur = {}
    for g in G:
        c = (min(g[:2]), max(g[:2]))
        if c not in meilleur or g[3] < meilleur[c][3]:
            meilleur[c] = g
    G = list(meilleur.values())
    xy = np.array(list(noeuds))
    # numérotés du nord au sud : les écarts d'un nœud à l'autre se compressent mieux
    util = sorted({n for g in G for n in g[:2]}, key=lambda n: (xy[n][1] // 10000, xy[n][0]))
    neuf = {n: i for i, n in enumerate(util)}
    G.sort(key=lambda g: (min(neuf[g[0]], neuf[g[1]]), max(neuf[g[0]], neuf[g[1]])))
    return t, voc, L, G, xy, util, neuf


def main():
    _, voc, L, G, xy, util, neuf = graphe()
    lon, lat = Transformer.from_crs(2154, 4326, always_xy=True).transform(*xy[util].T)
    P, A, D, V = [], [], [], []
    for a, (_, _, km, _, segs) in enumerate(G):
        fait = 0.0
        for s, inverse in segs:
            q = L[s][::-1] if inverse else L[s]
            long = np.r_[0, np.cumsum(np.hypot(*np.diff(q, axis=0).T))]
            au = np.linspace(0, long[-1], max(2, int(long[-1] // PAS) + 1))
            P.append(np.c_[np.interp(au, long, q[:, 0]), np.interp(au, long, q[:, 1])])
            A.append(np.full(len(au), a))
            D.append(fait + au / 1000)
            V.append(np.full(len(au), str(voc[s]) == "Type autoroutier"))
            fait += long[-1] / 1000
    ecart = lambda x: np.diff(np.r_[0, np.round(x).astype(int)]).tolist()
    corps = {"lat": ecart(lat * 1e3), "lon": ecart(lon * 1e3), "u": ecart(np.array([neuf[g[0]] for g in G])),
             "w": [neuf[g[1]] - neuf[g[0]] for g in G], "hm": [max(1, round(g[2] * 10)) for g in G],
             "s": [max(1, round(g[3] * 3600)) for g in G]}
    long = lambda i: float(np.hypot(*np.diff(L[i], axis=0).T).sum())
    corps["am"] = [round(sum(long(i) for i, _ in g[4] if str(voc[i]) == "Type autoroutier") / 100) for g in G]    # hm d'autoroute
    corps["va"] = VITESSE["Type autoroutier"]
    version = f"{len(util)}-{len(G)}-a"
    np.savez(POINTS, xy=np.concatenate(P).astype("f4"), arete=np.concatenate(A), km=np.concatenate(D).astype("f4"),
             autoroute=np.concatenate(V), long=np.array([g[2] for g in G]), version=version)
    tmp = SITE / "routes.json.tmp"
    tmp.write_text(json.dumps({"version": version, **corps}, separators=(",", ":")), encoding="utf-8")
    os.replace(tmp, SITE / "routes.json")
    print(f"routes : {len(L)} tronçons, {len(util)} carrefours, {len(G)} arêtes, {sum(g[2] for g in G):.0f} km")


if __name__ == "__main__":
    main()
