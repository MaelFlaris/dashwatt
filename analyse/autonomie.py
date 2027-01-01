#!/usr/bin/env python3
"""
L'autonomie annoncée par la voiture est-elle fidèle selon le niveau de batterie ?

Trois lectures : ce qu'elle annonce à chaque niveau ; combien de km annoncés
disparaissent par km roulé ; combien de batterie part réellement. Sources :
trajets archivés (départ/arrivée) et relevés de 1 à 2 min, coupés tous les 10 points.
"""
import json

import numpy as np
import pandas as pd

import chemins
import releve
from chemins import FUSEAU
import trajets as tj

BANDES = [(0, 20), (20, 40), (40, 60), (60, 80), (80, 101)]
MAX_POINTS = 25        # un trajet qui vide davantage traverse plusieurs tranches


def _lire_releves(f):
    L = [x for x in map(json.loads, releve.lignes(f)) if x.get("t")]
    r = pd.DataFrame(L, columns=sorted({k for x in L for k in x} | {"t", "km", "niveau", "autonomie", "branchee"}))
    r["t"] = pd.to_datetime(r["t"], utc=True, format="ISO8601", errors="coerce")
    for c in ("km", "niveau", "autonomie"):
        r[c] = pd.to_numeric(r[c], errors="coerce")
    r["branchee"] = r["branchee"].eq(True)
    return r.dropna(subset=["t"])


def _suivis(r):
    """Les trajets suivis relevé par relevé : coupés à la recharge et aux pauses, comme partout ailleurs."""
    r = r[~r["branchee"].astype(bool)].dropna(subset=["km", "autonomie", "niveau"]).sort_values("t")
    coupe = (r["t"].diff() > pd.Timedelta(minutes=tj.PAUSE_MIN)) | (r["niveau"].diff() >= 2)
    return [g for _, g in r.groupby(coupe.cumsum())]


def segments():
    h = pd.DataFrame(json.loads(chemins.HISTORIQUE.read_text(encoding="utf-8")) if chemins.HISTORIQUE.exists() else [], columns=["debut", "fin", "km", "n0", "n1", "a0", "a1"])
    for c in ("debut", "fin"):
        h[c] = pd.to_datetime(h[c], utc=True, format="ISO8601")
    h = h[h["a0"].notna() & h["a1"].notna() & (h["km"] > 0) & (h["n0"] >= h["n1"])]
    r = _lire_releves(chemins.RELEVES)
    lignes = []
    for g in _suivis(r):
        if g["niveau"].iloc[0] - g["niveau"].iloc[-1] < 10:
            continue                       # court : la ligne de Peugeot suffit
        # long et suivi : nos relevés REMPLACENT la ligne de Peugeot (sinon double compte)
        dehors = (h["fin"] < g["t"].iloc[0]) | (h["debut"] > g["t"].iloc[-1])
        h, a = h[dehors], None
        for x in g.itertuples():
            a = a or x
            if a.niveau - x.niveau >= 10 or (x.Index == g.index[-1] and x.km - a.km >= 5):
                lignes.append({"debut": a.t, "km": x.km - a.km, "n0": a.niveau, "n1": x.niveau,
                               "a0": a.autonomie, "a1": x.autonomie})
                a = x
    colonnes = ["debut", "km", "n0", "n1", "a0", "a1"]
    out = [h[colonnes], pd.DataFrame(lignes, columns=colonnes)]
    return pd.concat([o for o in out if len(o)], ignore_index=True)


def taux(s, col, tirages=2000):
    """Σcol/Σkm et marge à 95 %, par rééchantillonnage des journées."""
    jours = tj.par_jour(s)
    c = np.array([s[col].to_numpy(float)[j].sum() for j in jours])
    k = np.array([s["km"].to_numpy(float)[j].sum() for j in jours])
    i = np.random.default_rng(208).integers(0, len(jours), (tirages, len(jours)))
    return c.sum() / k.sum(), *np.percentile(c[i].sum(1) / k[i].sum(1), [2.5, 97.5])


def analyser():
    s = segments()
    s["annonces"], s["points"] = s["a0"] - s["a1"], 100 * (s["n0"] - s["n1"])
    p = pd.concat([s[["n0", "a0"]].set_axis(["n", "a"], axis=1), s[["n1", "a1"]].set_axis(["n", "a"], axis=1)])
    milieu = (s["n0"] + s["n1"]) / 2
    court = s["n0"] - s["n1"] <= MAX_POINTS
    b = []
    for lo, hi in BANDES:
        g = s[court & (milieu >= lo) & (milieu < hi)].reset_index(drop=True)
        b.append({"lo": lo, "hi": min(hi, 100), "n": len(g), "jours": len(tj.par_jour(g)), "km": g["km"].sum(),
                  "annonces": taux(g, "annonces"), "points": taux(g, "points")})
    return s, p, b, {"n": int((~court).sum()), "km": round(s["km"][~court].sum())}


def par_mois(s):
    """Ce que l'affichage promet pour un plein, et ce que le mois a donné vraiment.

    Promesse : km affichés au départ / niveau, ramené à 100 %, séparément au-dessus et
    au-dessous de 60 % (l'affichage n'est pas proportionnel au niveau). Réel : mêmes
    trajets, km roulés par point de batterie.
    """
    out = []
    for m, g in s.groupby(s["debut"].dt.tz_convert(FUSEAU).dt.strftime("%Y-%m")):
        g = g.reset_index(drop=True)
        if min(len(g), len(tj.par_jour(g))) < tj.N_MIN:
            continue
        c, bas, haut = taux(g, "points")
        plein = lambda q: round(100 * float((q["a0"] / q["n0"]).median())) if len(q) >= tj.N_MIN else None
        out.append({"mois": f"{m[5:]}/{m[:4]}", "n": len(g), "haut": plein(g[g["n0"] >= 60]),
                    "bas": plein(g[(g["n0"] >= 20) & (g["n0"] < 60)]),
                    "reel": [round(1e4 / x) for x in (c, haut, bas)]})
    return out


def tranches(g, pas=20, mini_km=40):
    """Un trajet suivi, par portions de `pas` km : batterie prise et vitesse moyenne, petits arrêts compris.

    Sous 20 km, l'arrondi de la voiture (1 % près) pèserait trop. Le niveau est arrondi à chaque borne de
    portion, pas dans chaque portion : la somme redonne exactement la batterie du trajet. Un reste de moins de
    la moitié d'une portion rejoint la précédente.
    """
    k = (g["km"] - g["km"].iloc[0]).to_numpy(float)
    if k[-1] < mini_km:
        return None
    h = ((g["t"] - g["t"].iloc[0]).dt.total_seconds() / 3600).to_numpy(float)
    bords = [float(x) for x in range(0, int(k[-1]) + 1, pas)]
    if k[-1] - bords[-1] < pas / 2:
        bords.pop()
    bords.append(float(k[-1]))
    n = [round(float(x)) for x in np.interp(bords, k, g["niveau"].to_numpy(float))]
    t = np.interp(bords, k, h)
    return [{"de": round(a), "a": round(b), "pts": n[i] - n[i + 1], "v": round((b - a) / (t[i + 1] - t[i]))}
            for i, (a, b) in enumerate(zip(bords, bords[1:])) if t[i + 1] > t[i]]


def dernier_trajet(mini_km=5):
    """Le dernier trajet suivi relevé par relevé (1 à 2 min) : (km roulés, annoncé, batterie).

    Un trajet s'arrête à une recharge ou à une pause de plus de 10 min. S'il
    vient de commencer, on garde le précédent le temps qu'il soit lisible.
    """
    f = chemins.RELEVES
    if not f.exists():
        return None
    r = _lire_releves(f)
    lus = [g for g in _suivis(r) if g["km"].iloc[-1] - g["km"].iloc[0] >= mini_km]
    if not lus:
        return None
    g = lus[-1]
    arrivee = g["t"][g["km"].idxmax()]     # cinq minutes de plus, comme le journal : le dernier % tombe souvent à l'arrêt
    g = g[g["t"] <= arrivee + pd.Timedelta(minutes=5)]
    return {"debut": g["t"].iloc[0].isoformat(), "fin": g["t"].iloc[-1].isoformat(),
            "compteur": round(float(g["km"].iloc[0]), 1), "tranches": tranches(g),
            "points": [{"km": round(k - g["km"].iloc[0], 1), "a": round(a), "n": round(n)}
                       for k, a, n in zip(g["km"], g["autonomie"], g["niveau"])]}


def pour_la_page():
    s, p, b, ecartes = analyser()
    m = p.groupby((p["n"] / 5).round() * 5)["a"].agg(["median", "size"])
    m = m[m["size"] >= 4]
    c, bas, haut = taux(s, "points")
    trois = lambda x, d: [round(float(v), d) for v in x]
    return {"n": len(s), "km": round(s["km"].sum()), "ecartes": ecartes,
            "points": sorted({(round(n), round(a)) for n, a in zip(p["n"], p["a"])}),
            "annoncee": [[int(n), round(a)] for n, a in m["median"].items()],
            "reelle": [round(1e4 / x) for x in (c, haut, bas)],        # km à 100 % : milieu, bas, haut
            "bandes": [{"lo": q["lo"], "hi": q["hi"], "n": q["n"], "annonces": trois(q["annonces"], 2),
                        "points": trois(q["points"], 0)} for q in b if min(q["n"], q["jours"]) >= tj.N_MIN],
            "mois": par_mois(s),
            "trajet": dernier_trajet()}


if __name__ == "__main__":
    print(json.dumps({k: v for k, v in pour_la_page().items() if k != "points"}, indent=1))
