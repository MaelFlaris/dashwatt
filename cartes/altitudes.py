#!/usr/bin/env python3
"""Montées et descentes de chaque arête du réseau, ajoutées à site/routes.json. À lancer après routes.py.

    python3 cartes/altitudes.py

Source : Copernicus DEM GLO-90 (ESA, accès libre), tuiles de 1° téléchargées dans DONNEES/cartes/dem/.
Modèle de surface : un viaduc y suit le fond de la vallée, un tunnel la montagne. Sur autoroute, creux et bosses
de moins de 2,4 km sont donc effacés ; ailleurs, ceux de moins de 450 m.
"""
import json
import os
import sys
import urllib.error
import urllib.request
from pathlib import Path

import numpy as np
import tifffile
from pyproj import Transformer
from scipy.ndimage import grey_closing, grey_opening, map_coordinates, uniform_filter1d

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "analyse"))
from chemins import CARTES as BRUT, FONDS, SITE  # noqa: E402

DEM = "https://copernicus-dem-90m.s3.amazonaws.com/{0}/{0}.tif"


def tuile(lat, lon):
    nom = f"Copernicus_DSM_COG_30_{'N' if lat >= 0 else 'S'}{abs(lat):02d}_00_{'E' if lon >= 0 else 'W'}{abs(lon):03d}_00_DEM"
    f = BRUT / "dem" / f"{nom}.tif"
    if not f.exists():
        f.parent.mkdir(exist_ok=True)
        tmp = f.with_suffix(".tmp")
        try:
            with urllib.request.urlopen(DEM.format(nom), timeout=120) as r:
                tmp.write_bytes(r.read(60_000_000))
        except urllib.error.HTTPError as e:
            if e.code in (403, 404):                    # pleine mer
                return None
            raise
        tmp.replace(f)
    return tifffile.imread(f)


def altitudes(lat, lon):
    z = np.zeros(len(lat), "f4")
    la, lo = np.floor(lat).astype(int), np.floor(lon).astype(int)
    for a, o in sorted(set(zip(la.tolist(), lo.tolist()))):
        ici = (la == a) & (lo == o)
        t = tuile(a, o)
        if t is not None:
            h, w = t.shape
            z[ici] = map_coordinates(t, [(a + 1 - lat[ici]) * h - .5, (lon[ici] - o) * w - .5], order=1, mode="nearest")
    return z


def denivele(z, seuil=6.0):
    """Montée, descente : les ondulations sous `seuil` m sont du bruit."""
    monte = descend = 0.0
    ref = z[0]
    for a in z[1:]:
        if abs(a - ref) >= seuil:
            monte, descend, ref = monte + max(a - ref, 0), descend + max(ref - a, 0), a
    d = float(z[-1] - ref)                              # le reste, pour que montée - descente = écart d'altitude
    return monte + max(d, 0), descend + max(-d, 0)


def lisser(z, autoroute):
    n = 17 if autoroute else 3                          # points tous les 150 m
    if len(z) >= 5:
        bords = z[0], z[-1]
        z = np.pad(z, n, mode="edge")
        z = grey_opening(grey_closing(z, n), n)
        z = uniform_filter1d(z, 5)[n:-n]
        z[0], z[-1] = bords
    return z


def main():
    with np.load(FONDS / "routes-points.npz") as r:
        xy, arete, km, auto, version = r["xy"], r["arete"], r["km"], r["autoroute"], str(r["version"])
    corps = json.loads((SITE / "routes.json").read_text())
    if corps["version"] != version:
        raise SystemExit("routes.json et routes-points.npz ne vont pas ensemble : relancer routes.py")
    lon, lat = Transformer.from_crs(2154, 4326, always_xy=True).transform(xy[:, 0], xy[:, 1])
    z = altitudes(lat, lon)
    # une seule altitude par carrefour, la même pour toutes ses routes
    debut = np.r_[0, np.flatnonzero(np.diff(arete)) + 1, len(arete)]
    monte, descend = [], []
    for a, b in zip(debut[:-1], debut[1:]):
        m, d = denivele(lisser(z[a:b].astype(float), auto[a:b].mean() > .5))
        monte.append(round(m))
        descend.append(round(d))
    assert len(monte) == len(corps["hm"])
    u = np.cumsum(corps["u"])
    v = u + np.array(corps["w"])
    alt = np.zeros(len(corps["lat"]))
    alt[u], alt[v] = z[debut[:-1]], z[debut[1:] - 1]
    corps |= {"mo": monte, "de": descend, "alt": np.diff(np.r_[0, np.round(alt).astype(int)]).tolist()}
    tmp = SITE / "routes.json.tmp"
    tmp.write_text(json.dumps(corps, separators=(",", ":")), encoding="utf-8")
    os.replace(tmp, SITE / "routes.json")
    print(f"altitudes : {len(z)} points, de {z.min():.0f} à {z.max():.0f} m, montée moyenne {1000 * sum(monte) / sum(corps['hm']) * 10 / 1000:.1f} m/km")


if __name__ == "__main__":
    main()
