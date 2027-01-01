#!/usr/bin/env python3
"""Bornes rapides de France et leur état, pour la recherche de la page.

    python3 cartes/bornes_direct.py [--si-utile]

Source : base nationale IRVE consolidée, transport.data.gouv.fr (licence ouverte), statique et
dynamique. Rien sur la voiture n'est envoyé : deux fichiers nationaux sont téléchargés en entier,
et la recherche se fait dans le navigateur.

--si-utile : état repris toutes les 15 min si la voiture charge, roule ou passe sous 40 %, toutes
les heures sinon (10 Mo par fois) ; liste des stations une fois par semaine (130 Mo).
"""
import hashlib
import math
import json
import os
import re
import sys
import time
import unicodedata
import urllib.request
from pathlib import Path

import numpy as np
import pandas as pd

from horaires import semaine

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "analyse"))
from chemins import CARTES as BRUT, FONDS, PAGE, SITE  # noqa: E402

URL = "https://transport.data.gouv.fr/resources/{}/download"
FIXE, ETAT = BRUT / "irve-statique.csv", BRUT / "irve-dynamique.csv"
POINTS = FONDS / "routes-points.npz"      # écrit par routes.py, avec le routes.json de la page
RAPIDES, ACCROCHES = BRUT / "irve-rapides.csv", BRUT / "accroches.json"      # reconstruits s'ils manquent
COLONNES = ["id_pdc_itinerance", "id_station_itinerance", "puissance_nominale", "prise_type_combo_ccs", "nom_enseigne", "nom_operateur",
            "nom_station", "adresse_station", "condition_acces", "horaires", "paiement_cb", "consolidated_latitude", "consolidated_longitude"]
KW_MIN = 50
FRAIS_H = 24          # au-delà, « libre » ou « occupé » ne veut plus rien dire : état inconnu


def telecharger(numero, cible, mini, maxi):
    tmp = cible.with_suffix(".tmp")
    with urllib.request.urlopen(URL.format(numero), timeout=120) as r, open(tmp, "wb") as f:
        while bloc := r.read(1 << 20):
            f.write(bloc)
            if f.tell() > maxi:                         # le disque est partagé avec les autres sites
                break
    if not mini <= tmp.stat().st_size <= maxi:          # page d'erreur, fichier tronqué ou démesuré
        tmp.unlink()
        raise ValueError(f"{cible.name} : taille anormale, l'ancien reste en place")
    tmp.replace(cible)


def ecrire(nom, contenu, dossier=PAGE):
    tmp = dossier / (nom + ".tmp")
    tmp.write_text(json.dumps(contenu, ensure_ascii=False, separators=(",", ":"), allow_nan=False), encoding="utf-8")
    os.replace(tmp, dossier / nom)


def rapides(fixe):
    """Les seuls points utiles : 130 Mo deviennent 10 Mo, relus à chaque passage."""
    s = fixe.drop_duplicates("id_pdc_itinerance")
    p = pd.to_numeric(s["puissance_nominale"], errors="coerce")
    s = s.assign(kw=p.where(p < 1000, p / 1000))        # certains déclarent des watts
    vrai = s["prise_type_combo_ccs"].astype(str).str.lower().isin(["true", "1"])
    return s[vrai & s["kw"].between(KW_MIN, 1000) & s["consolidated_latitude"].between(41, 51.5)
             & s["consolidated_longitude"].between(-5.5, 10)]


def noms(s):
    """Un nom que l'on peut lire sur place : l'enseigne, sinon l'opérateur, sinon la station.
    La base contient aussi des codes à la place des noms (« 404 », « GF61 », « FR*Y55 »)."""
    n = pd.Series(pd.NA, index=s.index, dtype=object)
    for c in ("nom_enseigne", "nom_operateur", "nom_station"):
        x = s[c].astype("string").str.replace(r"\s*\(?\bFR\*\w+\)?", "", regex=True).str.strip()
        n = n.where(n.notna(), x.where(x.str.contains(r"[^\W\d_]{3}", regex=True, na=False)).astype(object))
    return n.fillna("Borne").astype(str)


def stations(s, etat, maintenant):
    """[lat, lon, nom, adresse, kW, points, libres, occupés, hors service, âge en min, accès réservé]"""
    e = etat.drop_duplicates("id_pdc_itinerance", keep="last")
    s = s.merge(e[["id_pdc_itinerance", "etat_pdc", "occupation_pdc", "horodatage"]], on="id_pdc_itinerance", how="left")
    h = pd.to_datetime(s["horodatage"], utc=True, errors="coerce", format="ISO8601")
    s["age"] = ((maintenant - h).dt.total_seconds() / 60).clip(lower=0)
    s["hs"] = s["etat_pdc"].eq("hors_service")
    frais = ~s["hs"] & (s["age"] <= 60 * FRAIS_H)
    s["libre"] = frais & s["occupation_pdc"].eq("libre")
    s["pris"] = frais & s["occupation_pdc"].isin(["occupe", "reserve"])
    s["vu"] = s["age"].where(s["libre"] | s["pris"])
    s["reserve"] = s["condition_acces"].astype(str).str.contains("réserv", case=False)
    s["nom"] = noms(s).str.slice(0, 40)
    # Ionity et Electra cochent « accès réservé » presque partout alors que leurs bornes sont ouvertes à tous
    s["reserve"] &= ~s["nom"].str.contains(r"\b(?:ionity|electra)\b", case=False, regex=True)
    s = s[~s["nom"].str.contains(r"\bmilence\b", case=False, regex=True)]         # réservées aux poids lourds
    g = s.groupby("id_station_itinerance")
    # première ligne pour l'identité (first() sauterait les vides) ; min(vu) : le point le plus récemment entendu
    t = s.drop_duplicates("id_station_itinerance").set_index("id_station_itinerance").join(pd.DataFrame({
        "max": g["kw"].max(), "n": g.size(), "nl": g["libre"].sum(), "np": g["pris"].sum(), "nh": g["hs"].sum(),
        "ag": g["vu"].min(), "res": g["reserve"].all()})).sort_index()
    return [[round(float(x.consolidated_latitude), 4), round(float(x.consolidated_longitude), 4), x.nom,
             "" if pd.isna(x.adresse_station) else " ".join(str(x.adresse_station).split())[:70], int(round(x.max)), int(x.n), int(x.nl), int(x.np), int(x.nh),
             None if np.isnan(x.ag) else int(x.ag), int(x.res)] for x in t.dropna(subset=["n"]).itertuples()]


def fusionner(L):
    """Une station déclarée plusieurs fois au même point n'en fait plus qu'une.
    Fiches d'une seule borne au même nom et à la même puissance : on additionne. Fiches de taille voisine : la
    même station déclarée deux fois, on garde celle dont l'état est le plus récent. Dans le doute, on ne touche à rien."""
    mot = lambda s: re.split(r"\W+", s[2].lower().strip())[0]
    frais = lambda s: (s[9] is None, s[9] or 0, -s[5])
    # l'état vient de la fiche la plus fraîche, l'identité d'une fiche qui ne change pas d'un quart d'heure à l'autre
    stable = lambda s: (s[9] is None, -s[5], s[2], s[3], s[4])
    unir = lambda a, b: (lambda q, e: [*q[:5], max(q[5], e[5]), *e[6:10], q[10]])(min(a, b, key=stable), min(a, b, key=frais))
    pareil = lambda a, b, seuil: min(a, b) >= seuil * max(a, b)
    ou = {}
    for s in L:
        gardees = ou.setdefault((s[0], s[1]), [])
        for i, g in enumerate(gardees):
            nom = mot(g) == mot(s)
            if nom and s[5] == 1 and g[4] == s[4] and g[-1]:
                ages = [x for x in (g[9], s[9]) if x is not None]
                gardees[i] = [*g[:5], g[5] + 1, g[6] + s[6], g[7] + s[7], g[8] + s[8], max(ages, default=None), max(g[10], s[10]), True]
                break
            if min(g[5], s[5]) > 1 and not g[-1] and (nom and pareil(g[4], s[4], .8) and pareil(g[5], s[5], .7) or g[4:6] == s[4:6]):
                gardees[i] = [*unir(g[:-1], s), False]
                break
        else:
            gardees.append([*s, s[5] == 1])
    return [g[:-1] for l in ou.values() for g in l]


def fantomes(L, C):
    """Les fiches à écarter : muettes, et qui soit doublent une vraie station du même exploitant et de même puissance à moins de
    300 m (une seule borne déclarée), soit portent une adresse d'un autre département que leur position. C : les communes [nom, dép, lat, lon…]."""
    from scipy.spatial import cKDTree
    plan = lambda la, lo: (111.2 * la, 111.2 * lo * math.cos(math.radians(46.5)))
    mot = lambda s: re.split(r"\W+", s[2].lower().strip())[0]
    lisse = lambda t: re.sub(r"[^a-z]+", " ", unicodedata.normalize("NFD", t.lower()).encode("ascii", "ignore").decode())
    ici, bourgs, deps = cKDTree([plan(*s[:2]) for s in L]), cKDTree([plan(c[2], c[3]) for c in C]), {}
    for c in C:
        deps.setdefault(c[1], []).append(plan(c[2], c[3]))
    deps = {d: cKDTree(P) for d, P in deps.items()}
    non = set()
    for i, s in enumerate(L):
        if s[9] is not None or s[8]:                    # elle donne de ses nouvelles
            continue
        p = plan(*s[:2])
        if s[5] == 1 and any(L[j][5] > 1 and mot(L[j]) == mot(s) and L[j][4] == s[4] for j in ici.query_ball_point(p, .3) if j != i):
            non.add(i)
            continue
        code = re.findall(r"(?<!\d)(\d{5})(?!\d)", s[3])
        D = [deps[d] for d in ({"20": ["2A", "2B"]}.get(code[-1][:2], [code[-1][:2]]) if code else []) if d in deps]
        if D and min(d.query(p)[0] for d in D) > 30:
            dit = f" {lisse(s[3])} "                    # un code postal mal tapé ne suffit pas : la commune voisine est-elle nommée ?
            if not any(f" {lisse(C[j][0]).strip()} " in dit for j in bourgs.query_ball_point(p, 12)):
                non.add(i)
    return non


AIRE = re.compile(r"\baire\b|\bautoroute\b|\bA ?\d{1,3}\b", re.I)
# l'adresse cite l'autoroute, mais on s'y rend par une sortie
EN_VILLE = re.compile(r"covoiturage|co-voiturage|\bsortie\b|\bzac\b|\bzae\b|leclerc|carrefour|intermarch|mcdonald|\bh[oô]tel\b", re.I)
SENS = re.compile(r"\b(nord|sud|est|ouest|sens|direction|dir)\b", re.I)
# desservies des deux chaussées, vérifié : communiqués de la DIR Massif Central du 31/05/2023 et du 03/09/2024
DEUX_SENS = re.compile(r"aire du larzac", re.I)


def echangeurs():
    """Là où l'autoroute rejoint une route ordinaire, en Lambert 93."""
    from pyproj import Transformer
    r = json.loads((SITE / "routes.json").read_text(encoding="utf-8"))
    la, lo, u = np.cumsum(r["lat"]) / 1e3, np.cumsum(r["lon"]) / 1e3, np.cumsum(r["u"])
    v, auto = u + np.array(r["w"]), np.array(r["am"]) >= .5 * np.maximum(r["hm"], 1)
    n = np.intersect1d(np.r_[u[auto], v[auto]], np.r_[u[~auto], v[~auto]])
    return np.c_[Transformer.from_crs(4326, 2154, always_xy=True).transform(lo[n], la[n])]


def accrocher(L, reseau, sorties=None):
    """Ajoute à chaque station : arête du réseau, hm depuis son début, hm d'accès, autoroute (ou None × 4).
    Autoroute : 0 non ; 1 aire servie en allant du début vers la fin de l'arête ; 2 dans l'autre sens ; 3 côté inconnu ;
    4 dans les deux sens. Une aire à moins de 600 m d'un échangeur se prend souvent des deux côtés (tout l'A75) : sans sens écrit, 3.
    Une borne proche d'une autoroute n'y est accrochée que si son nom ou son adresse parle d'une aire :
    les autres se rejoignent par la route voisine, donc par une sortie."""
    from pyproj import Transformer
    from scipy.spatial import cKDTree
    xy = np.c_[Transformer.from_crs(4326, 2154, always_xy=True).transform([s[1] for s in L], [s[0] for s in L])]
    auto = np.asarray(reseau["autoroute"])
    choix = {}
    for cle, masque in ((0, ~auto), (1, auto)):
        ou = np.flatnonzero(masque)
        if len(ou):
            d, i = cKDTree(np.asarray(reseau["xy"])[ou]).query(xy)
            choix[cle] = d, ou[i]
    arete, km, axe = np.asarray(reseau["arete"]), np.asarray(reseau["km"]), np.asarray(reseau["xy"], float)

    pres = cKDTree(sorties).query(xy)[0] if sorties is not None and len(sorties) else np.full(len(L), np.inf)

    def cote(i, p, nom):
        """On roule à droite : une aire à droite de la chaussée sert ce sens-là."""
        a, b = max(0, i - 1), min(len(arete) - 1, i + 1)
        a, b = a if arete[a] == arete[i] else i, b if arete[b] == arete[i] else i
        t, e = axe[b] - axe[a], p - axe[a]
        if not np.hypot(*t):
            return 3
        gauche = (t[0] * e[1] - t[1] * e[0]) / np.hypot(*t)          # distance signée à l'axe, en m
        # « Aire X Nord » placée au sud de la chaussée : l'un des deux est faux, on ne sait pas
        mots, d = set(re.findall(r"\b(nord|sud|est|ouest)\b", nom.lower())), p - axe[i]
        vers = {"nord": d[1], "sud": -d[1], "est": d[0], "ouest": -d[0]}
        if len(mots) == 1 and vers[mots.pop()] < -.4 * np.hypot(*d):
            return 3
        return 3 if abs(gauche) < 30 else 2 if gauche > 0 else 1
    for n, s in enumerate(L):
        cle = 1 if 1 in choix and choix[1][0][n] < 600 and AIRE.search(f"{s[2]} {s[3]}") and not EN_VILLE.search(f"{s[2]} {s[3]}") else 0
        d, i = choix[cle][0][n], choix[cle][1][n]
        s += [int(arete[i]), round(float(km[i]) * 10), round(d * 1.3 / 100), (4 if DEUX_SENS.search(f"{s[2]} {s[3]}") else 3 if pres[n] < 600 and not SENS.search(f"{s[2]} {s[3]}") else cote(i, xy[n], f"{s[2]} {s[3]}")) if cle else 0] if d < 10_000 else [None] * 4
    return L


def hauteurs(L, reseau):
    """L : stations sorties d'accrocher. Ajoute l'altitude de chacune, en m. L'accès compté à vol d'oiseau est rallongé quand il
    grimperait à plus de 7 % : une station de ski à 7 km « tout droit » est à 17 km de lacets."""
    from altitudes import altitudes
    from pyproj import Transformer
    from scipy.spatial import cKDTree
    z = altitudes(np.array([s[0] for s in L], float), np.array([s[1] for s in L], float))
    xy, auto = np.asarray(reseau["xy"], float), np.asarray(reseau["autoroute"])
    ou = np.flatnonzero(~auto)
    if len(ou):
        ici = np.c_[Transformer.from_crs(4326, 2154, always_xy=True).transform([s[1] for s in L], [s[0] for s in L])]
        lon, lat = Transformer.from_crs(2154, 4326, always_xy=True).transform(*xy[ou[cKDTree(xy[ou]).query(ici)[1]]].T)
        route = altitudes(np.asarray(lat), np.asarray(lon))
    for n, s in enumerate(L):
        if len(ou) and s[-1] == 0:                      # hors autoroute : une aire est au niveau de la chaussée
            s[-2] = max(s[-2], round(abs(float(z[n] - route[n])) / 7))
        s.append(round(float(z[n])))
    return L


def raccrocher(L):
    """Accrochage gardé d'une fois sur l'autre : seules les stations nouvelles demandent le réseau entier."""
    if not POINTS.exists():                             # sans réseau, la recherche par ville marche quand même
        return None
    date, cle = POINTS.stat().st_mtime, lambda s: f"{s[0]}|{s[1]}|{s[2]}|{s[3]}"
    try:
        garde = json.loads(ACCROCHES.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        garde = {}
    if garde.get("date") != date or garde.get("regles") != 3 or any(cle(s) not in garde["ou"] for s in L):
        with np.load(POINTS) as reseau:
            garde = {"date": date, "version": str(reseau["version"]),
                     "regles": 3, "ou": {cle(s): s[-5:] for s in hauteurs(accrocher([list(s) for s in L], reseau, echangeurs()), reseau)}}
        tmp = ACCROCHES.with_suffix(".tmp")
        tmp.write_text(json.dumps(garde), encoding="utf-8")
        tmp.replace(ACCROCHES)
    for s in L:
        s += garde["ou"][cle(s)]                        # l'altitude, en dernier, passe après les horaires : voir main
    return garde["version"]


def pratique(L, s):
    """Ajoute à chaque station ses horaires (0 : permanent ; -1 : inconnus ; n : ligne n-1 du tableau renvoyé) et le
    paiement par carte (1 oui, 0 non, None non dit). Plusieurs fiches au même point : la plus ouverte, comme la carte."""
    s = s.drop_duplicates("id_station_itinerance")
    lus = {t: semaine(t) for t in s["horaires"].dropna().unique()}
    ici = {}
    for la, lo, nom, h, cb in zip(s["consolidated_latitude"], s["consolidated_longitude"], noms(s).str.slice(0, 40), s["horaires"], s["paiement_cb"]):
        h, cb = lus.get(h), {"true": 1, "1": 1, "false": 0, "0": 0}.get(str(cb).lower().removesuffix(".0"))
        for cle in ((round(float(la), 4), round(float(lo), 4), nom), (round(float(la), 4), round(float(lo), 4))):
            ici.setdefault(cle, []).append((h, cb))
    duree = lambda h: sum(b - a for l in h for a, b in l)
    choix = []
    for x in L:
        V = ici.get(tuple(x[:3])) or ici.get(tuple(x[:2])) or [(None, None)]
        H, C = [h for h, _ in V if h is not None], [c for _, c in V if c is not None]
        choix.append((0 if 0 in H else max(H, key=duree) if H else None, max(C, default=None)))
    table = sorted({json.dumps(h) for h, _ in choix if h})
    rang = {t: i + 1 for i, t in enumerate(table)}
    for x, (h, cb) in zip(L, choix):
        x += [-1 if h is None else rang[json.dumps(h)] if h else 0, cb]
    return [json.loads(t) for t in table]


# Fusions récentes : la source donne au code officiel le nom de la commune absorbée. « Saint-Denis » n'existait plus qu'à La Réunion.
NOMS = {"93066": "Saint-Denis", "85076": "Cugand", "16393": "Vars", "22237": "Pluduno"}


def communes():
    c = pd.read_csv(FONDS / "communes.csv.gz", dtype={"dep_code": str, "code_insee": str}, low_memory=False,
                    usecols=["code_insee", "nom_standard", "dep_code", "population", "latitude_mairie", "longitude_mairie"])
    c = c.dropna(subset=["latitude_mairie", "longitude_mairie"]).sort_values("population", ascending=False)
    from altitudes import altitudes
    z = altitudes(c["latitude_mairie"].to_numpy(), c["longitude_mairie"].to_numpy())       # tuiles laissées par altitudes.py
    return [[NOMS.get(x.code_insee, x.nom_standard), x.dep_code, round(x.latitude_mairie, 3), round(x.longitude_mairie, 3), max(0, round(float(a))), x.code_insee] for x, a in zip(c.itertuples(), z)]


def villes(L):
    """Les communes en colonnes, par code INSEE : 440 Ko à télécharger au lieu de 780. `p` : rang de population, en gros
    (les propositions commencent par les grandes villes)."""
    rang = {c[5]: i for i, c in enumerate(L)}
    L = sorted(L, key=lambda c: c[5])
    ecarts = lambda v: [b - a for a, b in zip([0, *v], v)]
    return {"nom": "\n".join(c[0] for c in L), "insee": "\n".join(c[5] for c in L), "lat": ecarts([round(c[2] * 1000) for c in L]),
            "lon": ecarts([round(c[3] * 1000) for c in L]), "alt": [c[4] for c in L], "p": [int(4 * math.log2(1 + rang[c[5]])) for c in L]}


# absents de la source, qui n'a que 75000, 69000 et 13000
ARRONDISSEMENTS = {"75056": [*range(75001, 75021), 75116], "69123": range(69001, 69010), "13055": range(13001, 13017)}


def codes_postaux(insee, brut):
    """Une ligne par commune, dans l'ordre de villes.json ; les suites de codes (CEDEX) sont repliées : « 34000-34010,34070 ».
    Chargé seulement quand on tape un code postal."""
    lignes = []
    for i in insee:
        S = sorted({int(x) for x in re.findall(r"\d{5}", str(brut.get(i, "")))} | set(ARRONDISSEMENTS.get(i, ())))
        L = []
        for x in S:
            if L and L[-1][1] == x - 1:
                L[-1][1] = x
            else:
                L.append([x, x])
        lignes.append(",".join(f"{a:05d}" if a == b else f"{a:05d}-{b:05d}" for a, b in L))
    return "\n".join(lignes)


def places(L, lu):
    """L'état des places seul, une vingtaine de Ko : relu en route. `liste` dit à quelles stations il se rapporte."""
    fixe = hashlib.sha256(json.dumps([[*s[:6], *s[10:]] for s in L]).encode()).hexdigest()[:12]
    return fixe, {"lu": lu, "liste": fixe, "libres": [s[6] for s in L], "pris": [s[7] for s in L], "hs": [s[8] for s in L], "age": [s[9] for s in L]}


def attente():
    """Heures entre deux reprises de l'état, selon ce que fait la voiture."""
    try:
        e = json.loads((PAGE / "donnees.json").read_text(encoding="utf-8"))["etat"]
        return 0.25 if e["etat"] != "garee" or e["niveau"] < 40 else 1
    except (OSError, ValueError, KeyError, TypeError):
        return 1


def deja(fixe):
    try:
        b = json.loads((PAGE / "bornes.json").read_text(encoding="utf-8"))
        return all(b[k] == v for k, v in fixe.items())
    except (OSError, ValueError, KeyError):
        return False


def main():
    age_h = lambda f: (time.time() - f.stat().st_mtime) / 3600 if f.exists() else 1e9
    if "--si-utile" in sys.argv and age_h(PAGE / "places.json") < attente() - .03:
        return
    if age_h(FIXE) > 7 * 24:
        telecharger(84013, FIXE, 50_000_000, 500_000_000)
    if age_h(ETAT) > .2:
        telecharger(84098, ETAT, 1_000_000, 100_000_000)
    if not RAPIDES.exists() or RAPIDES.stat().st_mtime < FIXE.stat().st_mtime or "horaires" not in pd.read_csv(RAPIDES, nrows=0):
        tmp = RAPIDES.with_suffix(".tmp")
        rapides(pd.read_csv(FIXE, usecols=COLONNES, low_memory=False)).to_csv(tmp, index=False)
        tmp.replace(RAPIDES)
    lu = pd.Timestamp(ETAT.stat().st_mtime, unit="s", tz="UTC")
    etat = pd.read_csv(ETAT, usecols=["id_pdc_itinerance", "etat_pdc", "occupation_pdc", "horodatage"], dtype=str)
    fixe = pd.read_csv(RAPIDES, low_memory=False)
    L = stations(fixe, etat, lu)
    if len(L) < 5000:
        raise ValueError(f"{len(L)} stations seulement : l'ancienne liste reste en place")
    L = fusionner(L)
    if (SITE / "communes.json").exists():
        non = fantomes(L, json.loads((SITE / "communes.json").read_text(encoding="utf-8")))
        L = [s for i, s in enumerate(L) if i not in non]
        print(f"{len(non)} fiches écartées : doublons muets ou adresse sans rapport avec la position")
    version = raccrocher(L)
    if version is None:                                 # sans réseau : mêmes colonnes, vides
        L = [[*x, None, None, None, None, None] for x in L]
    haut = [x.pop() for x in L]
    table = pratique(L, fixe)
    L = [[*x, z] for x, z in zip(L, haut)]
    liste, etats = places(L, lu.isoformat(timespec="seconds"))
    # 400 Ko à télécharger : réécrit seulement si une station, un horaire ou le réseau a changé, sinon le navigateur garde le sien
    fixe = {"routes": version, "liste": liste, "horaires": table}
    if not deja(fixe):
        ecrire("bornes.json", {"lu": etats["lu"], **fixe, "stations": L})
    ecrire("places.json", etats)
    if not (SITE / "communes.json").exists():
        ecrire("communes.json", communes(), SITE)
    if not (SITE / "villes.json").exists():
        ecrire("villes.json", villes(json.loads((SITE / "communes.json").read_text(encoding="utf-8"))), SITE)
    if not (SITE / "codes.json").exists():
        c = pd.read_csv(FONDS / "communes.csv.gz", dtype=str, usecols=["code_insee", "codes_postaux"])
        ecrire("codes.json", {"codes": codes_postaux(json.loads((SITE / "villes.json").read_text(encoding="utf-8"))["insee"].split("\n"),
                                                     dict(zip(c["code_insee"], c["codes_postaux"])))}, SITE)
    print(f"bornes : {len(L)} stations rapides, {sum(x[9] is not None for x in L)} avec un état de moins de {FRAIS_H} h")


if __name__ == "__main__":
    main()
