"""
Lecture des trois sources de trajets.

  export MyPeugeot   distance, durée, compteur ; aucune donnée d'énergie
  collecte (info.db) compteur au dixième de km, niveau de batterie entier,
                     un point par minute quand la voiture est éveillée
                     (toutes les 2 min avant janvier 2027)
  historique Peugeot distance et niveaux de batterie de chaque trajet ; 60 jours
                     en ligne, archivés chaque nuit (jeton/importer_trajets.py)
"""
import json
import sqlite3

import numpy as np
import pandas as pd

from chemins import FUSEAU

def chemin_existe(db):
    """Vrai si la base a déjà sa table : le collecteur la crée à son premier relevé."""
    try:
        with sqlite3.connect(f"file:{db}?mode=ro", uri=True) as c:
            return c.execute("SELECT count(*) FROM sqlite_master WHERE name = 'position'").fetchone()[0] == 1
    except sqlite3.Error:
        return False


PAUSE_MIN = 10        # sans relevé pendant 10 min, la voiture est garée. Un feu
                      # rouge laisse passer un ou deux relevés, pas cinq.


def sans_export(t):
    """Sans export MyPeugeot, l'historique commence au premier trajet connu : une ligne vide, au bon compteur."""
    debut = t["debut"].iloc[0].tz_convert(FUSEAU).tz_localize(None) - pd.Timedelta(minutes=1)
    return pd.DataFrame({"debut": [debut], "duree_h": [0.0], "km": [0.0], "compteur": [float(t["compteur"].iloc[0])]})


def lire_export(chemin):
    df = pd.read_csv(chemin, sep=";", encoding="utf-8-sig")
    df.columns = [c.strip() for c in df.columns]
    if df.empty:                                     # un export sans aucun trajet n'est pas une erreur
        return pd.DataFrame(columns=["debut", "duree_h", "km", "compteur"])
    propre = lambda c: df[c].astype(str).str.strip('"')
    hm = propre("durée").str.split(":", expand=True).astype(float)
    d = pd.DataFrame({
        "debut": pd.to_datetime(propre("date") + " " + propre("heure de départ"),
                                format="%d/%m/%y %H:%M"),
        "duree_h": hm[0] + hm[1] / 60,
        "km": pd.to_numeric(propre("distance"), errors="coerce"),
        # relevé à l'ARRIVÉE : son écart avec la ligne précédente redonne la distance
        "compteur": pd.to_numeric(df["Kilométrage au compteur (km)"], errors="coerce"),
    })
    return d.sort_values(["compteur", "debut"]).reset_index(drop=True)


def lire_positions(db):
    if not chemin_existe(db):
        return pd.DataFrame(columns=["t", "km", "niveau", "temp", "dh", "dkm", "dn", "en_charge"])
    with sqlite3.connect(f"file:{db}?mode=ro", uri=True) as c:
        p = pd.read_sql_query(
            "SELECT Timestamp AS t, mileage AS km, level AS niveau, temperature AS temp "
            "FROM position WHERE mileage IS NOT NULL AND level IS NOT NULL ORDER BY Timestamp", c)
    p["t"] = pd.to_datetime(p["t"], utc=True)
    p = _compteur_sur(p)
    p["dh"] = p["t"].diff().dt.total_seconds() / 3600
    p["dkm"] = p["km"].diff()
    p["dn"] = p["niveau"].diff()
    p["en_charge"] = _en_charge(p)
    return p


KMH_MAX = 200


def _compteur_sur(p):
    """Sans les relevés dont le compteur est absurde : nul, ou plus loin des relevés voisins qu'on ne peut rouler entre-temps."""
    p = p[p["km"] > 0].reset_index(drop=True)
    if len(p) < 3:
        return p
    f = p["km"].rolling(7, center=True, min_periods=3)
    t = p["t"].astype("int64").to_numpy() / (3.6e12 if p["t"].dt.unit == "ns" else 3.6e9 if p["t"].dt.unit == "us" else 3.6e3)
    rang = np.arange(len(p))
    duree = t[np.minimum(rang + 3, len(p) - 1)] - t[np.maximum(rang - 3, 0)]
    loin = (p["km"] - f.median()).abs() > KMH_MAX * duree + 5
    avant, apres = p["km"].shift(), p["km"].shift(-1)
    saut = (apres >= avant) & ((p["km"] < avant - 1) | (p["km"] > apres + 1))
    return p[~(loin | saut)].reset_index(drop=True)


def _en_charge(p):
    """Vrai du premier au dernier point gagné à l'arrêt, paliers compris.

    Sur une prise, +1 % prend 4 à 12 minutes : la plupart des relevés n'y montrent aucune hausse. On juge donc l'arrêt
    entier, pas chaque relevé : deux points gagnés sans bouger, c'est une recharge. +1 isolé = récupération ou
    oscillation du capteur, comme une hausse en roulant.

    +2 en moins de 500 m est une recharge même si la voiture a bougé : le relevé
    de 2 min contient alors l'arrivée à la borne. Une récupération pareille
    demanderait environ 200 m de descente sur ces 500 m.
    """
    out = pd.Series(False, index=p.index)
    immobile = (p["dkm"] < 0.1) | ((p["dn"] >= 2) & (p["dkm"] < 0.5))
    for _, g in p[immobile].groupby((~immobile).cumsum()[immobile]):
        monte = np.flatnonzero(g["dn"] > 0)
        t = g["t"].to_numpy()
        # +1 tout seul bien après la fin : la batterie se stabilise. « Bien après » se juge au rythme de cette recharge-là :
        # sur une prise et une grosse batterie, 1 % peut prendre 25 minutes.
        ecarts = np.diff(t[monte]) / np.timedelta64(1, "m")
        if len(monte) > 3 and g["dn"].iloc[monte[-1]] == 1 and ecarts[-1] > max(30, 3 * np.median(ecarts[:-1])):
            monte = monte[:-1]
        if len(monte) and g["dn"].iloc[monte[0]:monte[-1] + 1].sum() >= 2:
            out.loc[g.index[monte[0]:monte[-1] + 1]] = True
    return out


def _arrets(p, pause_min):
    """Le premier relevé de chaque arrêt d'au moins `pause_min` minutes : la voiture, branchée ou contact mis, continue d'en envoyer."""
    fixe = p["dkm"] < .05
    duree = (p["dh"].where(fixe, 0) * 60).groupby((~fixe).cumsum()).transform("sum")
    return fixe & ~fixe.shift(fill_value=False) & (duree >= pause_min)


def _sans_attente(g, minutes=5):
    """Un trajet va du départ à l'arrivée : sans les relevés faits garée, avant ou après."""
    roule = np.flatnonzero(g["dkm"].to_numpy()[1:] >= .05)
    if not len(roule):
        return g
    a, b, dh = roule[0], roule[-1] + 2, g["dh"]
    return g.iloc[a if dh.iloc[1:a + 1].sum() * 60 > minutes else 0:b if dh.iloc[b:].sum() * 60 > minutes else None]


FENETRE_MIN = 1.5     # durée minimale pour en tirer une vitesse


def vitesses(p):
    """La vitesse de chaque intervalle entre deux relevés, en km/h ; un intervalle trop court est lu avec son voisin. NaN si rien n'est sûr."""
    h, km, v = p["dh"], p["dkm"], pd.Series(np.nan, index=p.index)
    for dh, dkm in ((h, km), (h + h.shift(), km + km.shift()), (h + h.shift(-1), km + km.shift(-1))):
        bon = v.isna() & (h < .1) & (dh < .1) & (dh * 60 >= FENETRE_MIN)
        v[bon] = (dkm / dh)[bon]
    return v


def _kv2(q):
    """Σ v²·km d'un trajet, sur des fenêtres d'au moins FENETRE_MIN.

    La voiture peut publier chaque minute, avec un horodatage
    irrégulier : 1,4 km « en 18 secondes » faisait 280 km/h, et son carré faussait
    la part de l'air. Une fenêtre trop courte rejoint la suivante.
    """
    total = h = km = 0.0
    for dh, dkm in zip(q["dh"], q["dkm"]):
        h, km = h + dh, km + dkm
        if h * 60 >= FENETRE_MIN:
            total, h, km = total + km**3 / h**2, 0.0, 0.0
    if km > 0:                             # reste de fin de trajet : à la vitesse moyenne
        total += km * (q["dkm"].sum() / q["dh"].sum()) ** 2
    return float(total)


def decouper(p, pause_min=PAUSE_MIN):
    """Un trajet = une suite de relevés sans pause ni recharge.

    Les trajets sans baisse de niveau sont GARDÉS : les écarter, comme avant,
    supprimait les plus sobres et gonflait la moyenne.
    """
    rupture = p["dh"].isna() | (p["dh"] * 60 > pause_min) | p["en_charge"] | _arrets(p, pause_min)
    lignes = []
    for _, g in p.groupby(rupture.cumsum()):
        g = _sans_attente(g)
        q = g.iloc[1:]
        km = q["dkm"].sum()
        if len(q) == 0 or km < 0.5:
            continue
        lignes.append({"debut": g["t"].iloc[0], "fin": g["t"].iloc[-1],
                       "compteur": g["km"].iloc[0],
                       "n0": g["niveau"].iloc[0], "n1": g["niveau"].iloc[-1], "km": km, "h": q["dh"].sum(),
                       "kv2": _kv2(q),
                       "points": float(-q["dn"].sum()),
                       "temp": g["temp"].mean()})
    t = pd.DataFrame(lignes, columns=["debut", "fin", "compteur", "n0", "n1", "km", "h", "kv2", "points", "temp"])
    t["v"] = t["km"] / t["h"]
    return t


def lire_historique(chemin):
    """Trajets archivés depuis le compte Peugeot (niveaux au départ et à l'arrivée).

    `wh_brut`, le compteur d'énergie de Peugeot, n'est PAS utilisé : il vaut 0
    sur des trajets de 20 km, et ailleurs environ 310 Wh par point, soit une
    batterie de 31 kWh. Or une recharge rapide facturée plus de 30 kWh en impose
    au moins 40.
    """
    with open(chemin, encoding="utf-8") as f:
        d = pd.DataFrame(json.load(f))
    for c in ("debut", "fin"):
        d[c] = pd.to_datetime(d[c], utc=True, format="ISO8601")
    d["h"] = (d["fin"] - d["debut"]).dt.total_seconds() / 3600
    d["points"] = d["n0"] - d["n1"]
    d = d[(d["km"] >= 0.5) & (d["h"] > 0) & d["points"].ge(0)]
    d["v"] = d["km"] / d["h"]
    return d.sort_values("debut").reset_index(drop=True)


def reunir(releves, historique):
    """Une seule liste de trajets, sans doublon : l'historique Peugeot fait foi,
    sauf là où il lui manque des kilomètres que nos relevés ont vus.

    Comparaison sur le COMPTEUR, pas sur les dates : Peugeot peut avoir
    un trajet aux niveaux absurdes, ou archivé en cours de route. Se fier aux dates
    perdrait des kilomètres bien relevés.
    """
    if historique is None or historique.empty:
        return releves.assign(source="relevé")
    if releves.empty:
        return historique.assign(source="Peugeot").pipe(remettre_en_ordre)
    a, b = historique["compteur"].to_numpy(float), (historique["compteur"] + historique["km"]).to_numpy(float)
    garder, doubles = [], np.zeros(len(historique), bool)
    for r in releves.itertuples():
        commun = np.clip(np.minimum(b, r.compteur + r.km) - np.maximum(a, r.compteur), 0, None)
        # inconnu de Peugeot, ou nettement plus court chez lui (compteur au dixième)
        complete = commun.sum() < 0.5 * r.km or r.km - commun.sum() > max(1.0, 0.05 * r.km)
        garder.append(complete)
        if complete:                 # nos relevés remplacent les morceaux de Peugeot
            doubles |= commun > 0.5 * (b - a)
    return pd.concat([releves[np.array(garder, bool)].assign(source="relevé"),
                      historique[~doubles].assign(source="Peugeot")], ignore_index=True
                     ).pipe(remettre_en_ordre)


def remettre_en_ordre(t):
    """Trie sur le COMPTEUR, seul ordre sûr, et neutralise les départs mal datés.

    Peugeot date parfois un départ avant la fin du trajet précédent. Trié par date, ce
    trajet créerait un faux trou, et sa durée fausserait les vitesses moyennes. Distance et
    batterie restent bonnes : on garde le trajet, sans durée ni vitesse.
    """
    t = t.sort_values(["compteur", "fin"]).reset_index(drop=True)
    avant = t["fin"].shift(1)
    faux = (t["debut"] < avant - pd.Timedelta(minutes=2)) & (t["fin"] > avant)
    t.loc[faux, "debut"] = avant[faux]
    t.loc[faux, ["h", "v"]] = np.nan
    return t


def trous(t, km_min=20):
    """Kilomètres du compteur qui ne correspondent à aucun trajet connu."""
    manque = t["compteur"].shift(-1) - t["compteur"] - t["km"]
    return [{"du": t["fin"][i], "au": t["debut"][i + 1], "km": float(manque[i])}
            for i in t.index[manque > km_min]]


def manques(export, t, mini=5):
    """Tous les trous du compteur : dans l'export, à la jointure avec nos mesures,
    puis entre nos trajets. Heures françaises, sans fuseau, comme l'export."""
    local = lambda x: x.tz_convert(FUSEAU).tz_localize(None)
    ecart = export["compteur"].diff() - export["km"]
    out = [{"ou": "export", "du": export["debut"][i - 1], "au": export["debut"][i], "km": float(ecart[i])}
           for i in export.index[ecart > mini]]
    joint = float(t["compteur"].iloc[0] - export["compteur"].max())
    if joint > mini:
        out.append({"ou": "jointure", "du": export["debut"].max(), "au": local(t["debut"].iloc[0]), "km": joint})
    return out + [{"ou": "mesures", "du": local(x["du"]), "au": local(x["au"]), "km": x["km"]} for x in trous(t)]


def km_par_mois(d, trouves):
    """Kilomètres par mois, avec ceux que le compteur a vus sans trajet connu.

    Un trou contenu dans un seul mois s'y ajoute (`manque`) ; à cheval sur
    plusieurs, on ne sait pas le répartir : ces mois sont `incomplet`s.
    Le premier l'est aussi quand l'historique commence en cours de mois.
    """
    s = d.set_index("debut")["km"].resample("MS").sum()
    mois = lambda x: x.to_period("M").to_timestamp()
    manque, incomplet = {m: 0.0 for m in s.index}, set()
    if d["debut"].min().day > 3 and not ("compteur" in d and d["compteur"].iloc[0] < 50):      # sortie du garage ce mois-là : rien ne manque
        incomplet.add(s.index[0])
    for x in trouves:
        m0, m1 = mois(x["du"]), mois(x["au"])
        if m0 == m1:
            manque[m0] += x["km"]
        else:
            incomplet |= {m for m in s.index if m0 <= m <= m1}
    return [{"mois": m.strftime("%m/%y"), "km": round(k), "manque": round(manque[m]),
             "incomplet": m in incomplet} for m, k in s.items()]


def bilan(t):
    """Bilan de batterie : trajets, plus ce que la voiture perd garée.

    Entre deux trajets, une baisse de niveau est une perte à l'arrêt ; une
    hausse est une recharge et ne compte pas. Si la voiture a roulé entre les
    deux sans être vue, l'intervalle est ignoré.
    """
    vu = (t["compteur"].shift(-1) - t["compteur"] - t["km"]).abs() < 2
    arret = (t["n1"] - t["n0"].shift(-1)).clip(lower=0)[vu].sum()
    km, points = t["km"].sum(), t["points"].sum() + arret
    return {"km": float(km), "points": float(points), "arret": float(arret),
            "km_par_plein": float(100 * km / points),
            "debut": t["debut"].iloc[0], "fin": t["fin"].iloc[-1]}


LENTE_PAR_MIN = 0.5   # 11 kW en alternatif, le maximum de ces voitures, donnent au plus 0,46 % par minute


def _lente(t_min, niveaux):
    """Prise ou borne en courant alternatif : jamais plus de 0,5 % par minute sur 5 points gagnés.

    Le meilleur passage, pas la moyenne : une borne rapide finit elle aussi à 0,6 % par minute.
    """
    mieux = 0.0
    for i in range(len(niveaux)):
        j = next((x for x in range(i + 1, len(niveaux)) if niveaux[x] - niveaux[i] >= 5), None)
        if j is not None and t_min[j] > t_min[i]:
            mieux = max(mieux, (niveaux[j] - niveaux[i]) / (t_min[j] - t_min[i]))
    return mieux < LENTE_PAR_MIN


def rapides(recharges):
    """Celles qui disent quelque chose d'une borne rapide : la courbe, sa fourchette, ses records."""
    return [r for r in recharges if not r["lente"]]


def recharges_relevees(p, mini=5):
    """Recharges vues par la voiture elle-même (niveau relevé toutes les 2 min)."""
    bloc = (~p["en_charge"]).cumsum()
    out = []
    for _, g in p[p["en_charge"]].groupby(bloc[p["en_charge"]]):
        i0, i1 = g.index[0] - 1, g.index[-1]
        s = p.loc[i0:i1, ["t", "niveau", "dh"]]
        gagne = s["niveau"].iloc[-1] - s["niveau"].iloc[0]
        if gagne < mini:
            continue
        out.append({"debut": s["t"].iloc[0], "de": int(s["niveau"].iloc[0]),
                    "a": int(s["niveau"].iloc[-1]),
                    "minutes": float((s["t"].iloc[-1] - s["t"].iloc[0]).total_seconds() / 60),
                    # un trou de relevé masque la fin réelle : durée inexploitable
                    "suivie": bool((s["dh"].iloc[1:] * 60 < PAUSE_MIN).all()),
                    "t_min": ((s["t"] - s["t"].iloc[0]).dt.total_seconds() / 60).tolist(),
                    "niveaux": s["niveau"].tolist()})
        out[-1]["lente"] = _lente(out[-1]["t_min"], out[-1]["niveaux"])
    return out


N_MIN = 5             # trajets ET journées : en dessous, ni le chiffre ni sa marge ne valent


def par_jour(t):
    """Indices des trajets, groupés par journée : un aller et son retour du même
    jour (même météo, même route) ne sont pas deux preuves indépendantes."""
    jours = t["debut"].dt.tz_convert(FUSEAU).dt.date.to_numpy()
    return [np.flatnonzero(jours == j) for j in pd.unique(jours)]


def consommation(t, tirages=2000, supplement=0.0):
    """% de batterie aux 100 km d'un groupe de trajets, avec sa marge à 95 %.

    La marge vient de la variation entre journées, par rééchantillonnage. Elle
    contient l'arrondi du capteur ; l'inverse n'est pas vrai, et c'est l'erreur
    de la première version, qui affichait ± 0,1 pour une marge réelle de ± 1.
    `supplement` : points perdus à l'arrêt, répartis au prorata des km.
    """
    jours = par_jour(t)
    if min(len(t), len(jours)) < N_MIN:
        return None
    km, pts = t["km"].to_numpy(), t["points"].to_numpy()
    pts = pts + supplement * km / km.sum()
    K = np.array([km[j].sum() for j in jours])
    P = np.array([pts[j].sum() for j in jours])
    i = np.random.default_rng(208).integers(0, len(jours), (tirages, len(jours)))
    bas, haut = np.percentile(100 * P[i].sum(1) / K[i].sum(1), [2.5, 97.5])
    return {"c": float(100 * pts.sum() / km.sum()), "bas": float(bas), "haut": float(haut),
            "n": len(t), "jours": len(jours)}


def duree_relevee(recharges, de, a):
    """La plus courte durée RÉELLE de `de` à `a` %, sur une seule recharge."""
    d = [float(np.interp(a, r["niveaux"], r["t_min"]) - np.interp(de, r["niveaux"], r["t_min"]))
         for r in recharges if r["suivie"] and r["de"] <= de and r["a"] >= a]
    return min(d) if d else None


def sans_relief(t, relief, minutes=10):
    """Points de batterie sans le dénivelé net, pour les trajets où il est connu.

    Sert à mesurer l'hiver : 700 m de montée ajoutent environ 9 points,
    qui seraient sinon comptés comme du froid. `relief` : cartes/villes.py.
    """
    t = t.copy()
    t["points"] = t["points"].astype(float)
    for x in relief:
        if len(t):
            ecart = (t["debut"] - pd.Timestamp(x["debut"])).abs()
            if ecart.min() <= pd.Timedelta(minutes=minutes):
                t.loc[ecart.idxmin(), "points"] -= x["points"]
    return t
