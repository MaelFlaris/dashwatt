"""
Ce que l'on apprend en croisant les sources entre elles.

  trajets × météo        consommation selon la température extérieure
  factures × compteur    consommation AUX BORNES du plus long voyage, sans rien
                         supposer de la capacité de la batterie
  trajet × trajet suivant   recharges non suivies, batterie perdue garée
  export + trajets       calendrier des kilomètres, journal
"""
import collections
import json

import numpy as np
import pandas as pd
from scipy.optimize import nnls

import trajets as tj
from chemins import FUSEAU
from releve import complet, leger, lignes as lignes_sures, reste_annonce  # noqa: F401
from vehicule import CAPACITES_KWH, PERTE_CHARGE_RAPIDE

TRANCHES_TEMP = [(-10, 5), (5, 8), (8, 11), (11, 14), (14, 18), (18, 24), (24, 40)]
LOCAL_KM = 20          # au-delà, la voiture a pu quitter la zone des stations
HORS_ZONE = -3         # °C, capteur moins stations : la voiture n'est pas dans ce département
HAUSSE = 2             # points : sous ce seuil, une hausse à l'arrêt est du bruit


# --- météo -----------------------------------------------------------------

def avec_meteo(t, chemin, positions=None):
    """Température de l'air de chaque trajet, dans la colonne `air`.

    Le capteur de la voiture d'abord, s'il a été relevé pendant le trajet ; sinon les
    stations du département choisi, pour les trajets de moins de LOCAL_KM seulement.
    Un capteur garé au soleil lit trop chaud, jamais nettement trop froid :
    un écart de -3 °C veut dire « hors zone », pour tous les petits trajets faits
    sans qu'un long trajet les sépare de ce relevé.
    """
    t = t.copy()
    t["air"] = np.nan
    stations = None
    if chemin.exists():
        m = pd.read_csv(chemin, sep=";")
        stations = pd.Series(m["temp"].to_numpy(float), index=pd.to_datetime(m["t"], utc=True))
        milieu = (t["debut"] + (t["fin"] - t["debut"]) / 2).dt.round("h")
        t["air"] = np.where(t["km"] < LOCAL_KM, milieu.map(stations), np.nan)
    if positions is not None and len(positions):
        p = positions.dropna(subset=["temp"])
        if stations is not None:
            ecart = p["temp"] - p["t"].dt.round("h").map(stations)
            # un séjour : les petits trajets qu'aucun long trajet ne sépare. On juge sur
            # sa médiane : un relevé isolé (pluie, soirée fraîche) ne prouve rien.
            sejour = (t["km"] >= LOCAL_KM).cumsum()
            rang = np.searchsorted(t["debut"].to_numpy(), p["t"].to_numpy(), side="right") - 1
            du_releve = sejour.to_numpy()[np.maximum(rang, 0)]
            medianes = ecart.groupby(du_releve).median()
            t.loc[sejour.isin(medianes.index[medianes < HORS_ZONE]), "air"] = np.nan
        for i, x in t.iterrows():
            q = p[(p["t"] >= x["debut"]) & (p["t"] <= x["fin"] + pd.Timedelta(minutes=2))]
            if len(q):
                t.loc[i, "air"] = q["temp"].mean()
    return t


def par_temperature(t):
    """Consommation par tranche de température, pour deux longueurs de trajet.

    Les longs trajets sont écartés : ils sortent de la zone des stations, et la
    vitesse y compte plus que le froid.
    """
    out = []
    for lo, hi in TRANCHES_TEMP:
        s = t[(t["air"] >= lo) & (t["air"] < hi)]
        ligne = {"lo": lo, "hi": hi}
        for cle, a, b in (("courts", 0, 5), ("moyens", 5, LOCAL_KM)):
            g = s[(s["km"] >= a) & (s["km"] < b)]
            ligne[cle] = tj.consommation(g.reset_index(drop=True)) if len(g) else None
            ligne["n_" + cle] = len(g)
        ligne["temp"] = float(s.loc[s["km"] < LOCAL_KM, "air"].mean()) if len(s) else None
        out.append(ligne)
    return out


def cout_depart(t, tirages=1000):
    """Batterie prise par un DÉPART à froid, quelle que soit la distance ensuite.

    points = a·km + b·heures + d·(18 °C - air), un seul d par trajet : réchauffer la
    batterie et l'habitacle. Essayé aussi avec un terme proportionnel à la durée : il
    n'explique rien de plus, le froid se paie surtout au départ.
    Donné pour 5 °C, avec son équivalent en kilomètres roulés.
    """
    u = t[t["air"].notna() & t["h"].notna() & (t["h"] < 3)].reset_index(drop=True)
    X = np.c_[u["km"], u["h"], np.clip(18 - u["air"], 0, None)].astype(float)
    y, jours = u["points"].to_numpy(float), tj.par_jour(u)
    if len(u) < 100 or len(jours) < 30:
        return None
    rng = np.random.default_rng(208)
    f = np.array([nnls(X[i], y[i])[0] for i in (
        np.concatenate([jours[k] for k in rng.integers(0, len(jours), len(jours))]) for _ in range(tirages))])
    a, _, d = nnls(X, y)[0]
    bas, haut = np.percentile(13 * f[:, 2], [2.5, 97.5])
    if bas <= 0:
        return None                        # pas établi : ne rien dire
    return {"n": len(u), "points": float(13 * d), "bas": float(bas), "haut": float(haut), "km": float(13 * d / a)}


def trajet_repete(t, largeur=0.4, tirages=2000):
    """La longueur la plus répétée, par temps froid et par temps doux.

    Même longueur à 400 m près, donc le plus souvent la même route : distance et relief ne
    brouillent plus la comparaison. La longueur est choisie au nombre de trajets, sans
    regarder leur consommation. On ne SAIT pas que c'est la même route (aucun lieu ici).
    En points de batterie par trajet : sous 1 point, un % aux 100 km ne parle à personne.
    """
    u = t[t["air"].notna() & t["km"].between(1.5, 20)]
    if len(u) < 30:
        return None
    bas = max(np.arange(1.5, 19.7, 0.05), key=lambda x: int(u["km"].between(x, x + largeur).sum()))
    u = u[u["km"].between(bas, bas + largeur)]
    rng, out = np.random.default_rng(208), []
    for nom, lo, hi in (("Moins de 10 °C", -40, 10), ("10 à 16 °C", 10, 16), ("16 °C et plus", 16, 60)):
        s = u[(u["air"] >= lo) & (u["air"] < hi)].reset_index(drop=True)
        jours = tj.par_jour(s) if len(s) else []
        if len(s) < 10 or len(jours) < 8:
            continue
        y = s["points"].to_numpy(float)
        T = np.array([y[np.concatenate([jours[k] for k in rng.integers(0, len(jours), len(jours))])].mean()
                      for _ in range(tirages)])
        out.append({"nom": nom, "n": len(s), "c": float(y.mean()), "tirages": T,
                    "bas": float(np.percentile(T, 2.5)), "haut": float(np.percentile(T, 97.5)),
                    "minutes": float(60 * s["h"].median())})
    if len(out) < 2 or not out[0]["nom"].startswith("Moins") or not out[-1]["nom"].startswith("16"):
        return None
    r = np.percentile(out[0]["tirages"] / np.maximum(out[-1]["tirages"], .05), [2.5, 97.5])
    return {"km": float(u["km"].median()), "n": len(u), "rapport": out[0]["c"] / out[-1]["c"], "r_bas": float(r[0]),
            "r_haut": float(r[1]), "groupes": [{k: v for k, v in g.items() if k != "tirages"} for g in out]}


# --- la prévision tient-elle ? ---------------------------------------------

def retro_test(t, km_min=20):
    """Chaque long trajet, prévu avec les SEULS trajets des 30 jours d'avant.

    La marge de `consommation` est celle d'une MOYENNE. Un trajet s'en écarte bien
    davantage : 72 % seulement des longs trajets y tombaient. Les
    rapports réel / prévu donnent la marge honnête d'une prévision.
    """
    out = []
    for x in t[t["km"] >= km_min].itertuples():
        avant = t[(t["debut"] < x.debut) & (t["debut"] >= x.debut - pd.Timedelta(days=30))]
        c = tj.consommation(avant.reset_index(drop=True), tirages=1) if len(avant) else None
        if c:
            out.append((x.km, float(x.points), c["c"] * x.km / 100))
    if len(out) < 15:
        return None
    km, reel, prevu = np.array(out).T
    q = np.percentile(reel / prevu, [2.5, 97.5])
    ecart = np.abs(reel - prevu)
    return {"n": len(out), "bas": float(q[0]), "haut": float(q[1]), "mediane": float(np.median(ecart)),
            "pire": float(ecart.max()), "trajets": [[round(k), round(r), round(p, 1)] for k, r, p in out]}


# --- entre deux trajets ----------------------------------------------------

def _intervalles(t):
    """Arrêts entre deux trajets que le compteur montre consécutifs."""
    s = t.shift(-1)
    vu = (s["compteur"] - t["compteur"] - t["km"]).abs() < 2
    return pd.DataFrame({"debut": t["fin"], "fin": s["debut"], "n0": t["n1"], "n1": s["n0"],
                         "compteur": t["compteur"] + t["km"],
                         "h": (s["debut"] - t["fin"]).dt.total_seconds() / 3600})[vu]


def perte_garee(t, heures=8):
    """Batterie perdue sur les arrêts longs, sans recharge : points par jour.

    Bilan NET (hausses d'un point comprises) : ne compter que les baisses ferait
    passer l'arrondi du capteur pour une perte.
    """
    i = _intervalles(t)
    i = i[(i["h"] >= heures) & ((i["n1"] - i["n0"]).abs() <= HAUSSE)]
    if len(i) < 20:
        return None
    p, j = (i["n0"] - i["n1"]).to_numpy(float), i["h"].to_numpy() / 24
    k = np.random.default_rng(208).integers(0, len(i), (2000, len(i)))
    bas, haut = np.percentile(p[k].sum(1) / j[k].sum(1), [2.5, 97.5])
    return {"n": len(i), "jours": float(j.sum()), "points": float(p.sum()),
            "par_jour": float(p.sum() / j.sum()), "bas": float(bas), "haut": float(haut)}


def soin(t, rech, long_h=12, maintenant=None, niveau=None):
    """Les conseils mesurables de la notice Peugeot (208/e-208, éd. 01-23, « Practical information ») :
    recharger sous 80 % « as often as possible », ne pas laisser la voiture plus de 12 h très
    chargée ou presque vide.

    Heures passées à chaque niveau : trajets, arrêts entre deux trajets consécutifs, et l'arrêt en cours. Un arrêt avec
    recharge suivie compte deux fois : avant, à l'ancien niveau ; après, au nouveau. Si la recharge n'a pas été suivie,
    l'heure du branchement est inconnue : cet arrêt est écarté.
    """
    i = _intervalles(t)[["debut", "fin", "n0", "n1"]]
    if maintenant is not None and niveau is not None and maintenant > t["fin"].iloc[-1]:
        i = pd.concat([i, pd.DataFrame([{"debut": t["fin"].iloc[-1], "fin": maintenant, "n0": t["n1"].iloc[-1], "n1": niveau}])], ignore_index=True)
    sur = i["n1"] - i["n0"] <= HAUSSE
    lignes = i[sur].to_dict("records")
    for x in i[~sur].itertuples():
        r = next((r for r in rech if r.get("suivie") and r.get("minutes") and x.debut - pd.Timedelta(minutes=5) <= r["debut"] <= x.fin), None)
        if r:
            lignes += [{"debut": x.debut, "fin": r["debut"], "n0": x.n0, "n1": r["de"]},
                       {"debut": r["debut"] + pd.Timedelta(minutes=r["minutes"]), "fin": x.fin, "n0": r["a"], "n1": x.n1}]
    i = pd.DataFrame(lignes, columns=["debut", "fin", "n0", "n1"])
    i["h"] = (i["fin"] - i["debut"]).dt.total_seconds() / 3600
    i = i[i["h"] > 0]
    h = np.zeros(101)
    for a, b, d in [*zip(i["n0"], i["n1"], i["h"]),
                    *zip(t["n0"], t["n1"], (t["fin"] - t["debut"]).dt.total_seconds() / 3600)]:
        np.add.at(h, np.linspace(a, b, 21).round().astype(int), d / 21)
    longs = i[i["h"] > long_h]
    if len(longs) < 20 or not rech:
        return None
    n = (longs["n0"] + longs["n1"]) / 2
    return {"heures": round(float(h.sum())), "long_h": long_h,
            "temps": [round(100 * float(x.sum() / h.sum()), 1) for x in (h[:20], h[20:81], h[81:])],
            "arrets": {"n": len(longs), "bas": int((n < 20).sum()), "haut": int((n > 80).sum())},
            "recharges": {"n": len(rech), "haut": sum(x["a"] > 80 for x in rech)}}


def recharges(t, relevees):
    """Toutes les recharges : suivies par nos relevés, ou déduites de deux niveaux.

    Une hausse entre deux trajets consécutifs est une recharge, même si Peugeot
    ne l'a pas transmise. Sa durée n'est connue que si nos relevés l'ont suivie.
    `km` : distance depuis la recharge précédente, si aucun trou ne les sépare.
    `arret` : minutes entre les deux trajets, le plus que la recharge ait pu durer.
    """
    i = _intervalles(t)
    i = i[i["n1"] - i["n0"] > HAUSSE]
    out = [{"debut": x.debut, "de": int(x.n0), "a": int(x.n1), "compteur": float(x.compteur),
            "minutes": None, "suivie": False, "arret": 60 * x.h} for x in i.itertuples()]
    for r in relevees:
        marge = pd.Timedelta(minutes=5)
        x = next((o for o, f in zip(out, i["fin"]) if o["debut"] - marge <= r["debut"] <= f + marge), None)
        if x is None:                      # en cours, ou dans un trou entre deux trajets
            x = {"debut": r["debut"], "de": r["de"], "a": r["a"], "compteur": None}
            out.append(x)
        x["suivie"], x["minutes"] = r["suivie"], r["minutes"] if r["suivie"] else None
        x["releve"] = [r["de"], r["a"]]
    out.sort(key=lambda x: x["debut"])
    coupures = [x["au"] for x in tj.trous(t)]
    for a, b in zip([None] + out, out):
        libre = a and a["compteur"] is not None and b["compteur"] is not None and \
            not any(a["debut"] < c <= b["debut"] for c in coupures)
        b["km"] = round(b["compteur"] - a["compteur"], 1) if libre else None
    return out


def comptes(t, liste, trous):
    """Les chiffres de la page se recoupent-ils ? Kilomètres contre compteur, batterie contre recharges.

    km       : compteur = trajets + trous connus + écart
    batterie : départ + recharges listées + trous = trajets + pertes à l'arrêt + niveau final + écart
    Une recharge oubliée, un trajet compté deux fois ou perdu font sortir l'écart de zéro.
    """
    fin = t["compteur"].iloc[-1] + t["km"].iloc[-1]
    total = float(fin - t["compteur"].iloc[0])
    dans_trou = pd.Series(False, index=t.index)              # le trajet k suit-il un trou du compteur ?
    for x in trous:
        dans_trou |= (t["debut"].dt.tz_convert(FUSEAU).dt.tz_localize(None) - x["au"]).abs() < pd.Timedelta(minutes=2)
    entre = (t["n0"] - t["n1"].shift()).fillna(0)
    arret = -float(entre[(entre < 0) & ~dans_trou].sum())
    # une recharge d'après le dernier trajet n'a encore rien à équilibrer
    recharge = float(sum(r["a"] - r["de"] for r in liste if r["debut"] < t["debut"].iloc[-1]))
    trou_bat = float(entre[dans_trou].sum())
    return {"km": total, "km_trajets": float(t["km"].sum()), "km_trous": float(sum(x["km"] for x in trous)),
            "ecart_km": total - float(t["km"].sum()) - float(sum(x["km"] for x in trous)),
            "recharge": recharge, "utilise": float(t["points"].sum()), "arret": arret,
            "ecart_bat": float(t["n0"].iloc[0]) + recharge + trou_bat - float(t["points"].sum()) - arret - float(t["n1"].iloc[-1])}


def habitudes(rech):
    km = [x["km"] for x in rech if x["km"]]
    de, a = np.array([x["de"] for x in rech]), np.array([x["a"] for x in rech])
    if len(rech) < 5:
        return None
    return {"n": len(rech), "de": float(np.median(de)), "a": float(np.median(a)),
            "km": float(np.median(km)) if len(km) >= 5 else None, "n_km": len(km),
            "sous_15": int((de < 15).sum()), "au_dela_90": int((a > 90).sum()),
            "points": int((a - de).sum())}


def entieres(t, relevees, ecart=1):
    """Les recharges relevées du branchement au départ, à `ecart` point près.

    Le premier relevé peut arriver en retard : à 37 %, pour une recharge commencée à 24 % :
    la facture couvre les 54 points, le relevé 41. La capacité en sortirait 30 % trop grande.
    """
    vues = {(x["debut"], *x["releve"]) for x in recharges(t, relevees)
            if x.get("releve") and abs(x["releve"][0] - x["de"]) <= ecart and abs(x["releve"][1] - x["a"]) <= ecart}
    return [r for r in relevees if any(v[1:] == (r["de"], r["a"]) and abs(v[0] - r["debut"]) <= pd.Timedelta(hours=24) for v in vues)]


def capacite(factures, relevees, pertes=(0.05, 0.10)):
    """Capacité utile, dès qu'une recharge FACTURÉE a aussi ses niveaux relevés.

    capacité = énergie facturée × (1 - pertes) / part de batterie ajoutée. Deux
    inconnues seulement : les pertes en charge rapide (5 à 10 %, ADAC) et l'arrondi des
    deux niveaux, un demi-point chacun. Au moins 30 points ajoutés, sinon l'arrondi
    domine. Appariées par l'heure de début, à 15 min près. None tant qu'il n'y en a pas.
    """
    out = []
    for f in factures[factures["rapide"]].itertuples():
        debut = f.debut.tz_localize(FUSEAU, ambiguous=True, nonexistent="shift_forward")
        for r in relevees:
            pts = r["a"] - r["de"]
            if r["suivie"] and pts >= 30 and abs(r["debut"] - debut) <= pd.Timedelta(minutes=15):
                out.append({"jour": debut, "kwh": f.energie_kwh, "de": r["de"], "a": r["a"],
                            "bas": 100 * f.energie_kwh * (1 - pertes[1]) / (pts + 1),
                            "haut": 100 * f.energie_kwh * (1 - pertes[0]) / (pts - 1)})
    if not out:
        return None
    # chaque recharge doit contenir la vraie valeur : on garde ce qu'elles ont en commun
    bas, haut = max(x["bas"] for x in out), min(x["haut"] for x in out)
    return {"n": len(out), "bas": bas, "haut": haut, "coherent": bas <= haut, "recharges": out}


# --- voyage facturé ---------------------------------------------------------

def voyage_facture(factures, export, positions):
    """Consommation AUX BORNES : énergie facturée entre deux recharges / km au compteur.

    On part de la fin d'une recharge et on s'arrête à la fin d'une autre : l'énergie
    facturée entre-temps a servi à rouler, à l'écart de niveau près. Le niveau final
    est relevé ; le niveau initial est inconnu, d'où la fourchette : au moins ce que
    cette première recharge venait de remettre, au plus 100 %.
    """
    f = factures.sort_values("debut").reset_index(drop=True)
    local = lambda x: x.dt.tz_convert(FUSEAU).dt.tz_localize(None)
    arrivee = export["debut"] + pd.to_timedelta(export["duree_h"], unit="h")
    # le voyage : la plus longue suite de recharges espacées de moins de 48 h
    suite = (f["debut"].diff() > pd.Timedelta(hours=48)).cumsum()
    g = f[suite == suite.value_counts().idxmax()]
    if len(g) < 5:
        return None
    premiere, reste = g.iloc[0], g.iloc[1:]
    avant = export[arrivee <= premiere["debut"] + pd.Timedelta(minutes=10)]["compteur"].max()
    apres = positions[local(positions["t"]) >= reste["fin"].iloc[-1]]
    if apres.empty or local(apres["t"]).iloc[0] - reste["fin"].iloc[-1] > pd.Timedelta(hours=12):
        return None                                                  # arrivée jamais relevée : ce compteur serait celui d'un autre jour
    p = apres.iloc[0]
    km = float(p["km"] - avant)
    energie, cout = float(reste["energie_kwh"].sum()), float(reste["cout_eur"].sum())
    net = 1 - PERTE_CHARGE_RAPIDE
    bornes = []
    for c in CAPACITES_KWH:
        for depart in (min(100, 100 * premiere["energie_kwh"] * net / c), 100):
            bornes.append(energie + (depart - p["niveau"]) / 100 * c / net)
    return {"du": premiere["fin"], "au": reste["fin"].iloc[-1], "km": km, "n": len(reste),
            "kwh": energie, "eur": cout, "minutes": float(reste["minutes"].sum()),
            "kwh_100": [100 * min(bornes) / km, 100 * max(bornes) / km],
            "eur_100": [cout / energie * 100 * x / km for x in (min(bornes), max(bornes))]}


# --- calendrier et journal -------------------------------------------------

def tous_les_km(export, t):
    """Export, puis trajets mesurés après lui : (heure française, km)."""
    suite = t[["debut", "km"]].assign(debut=t["debut"].dt.tz_convert(FUSEAU).dt.tz_localize(None))
    return pd.concat([export.loc[export["km"] > 0, ["debut", "km"]],
                      suite[suite["debut"] > export["debut"].max()]], ignore_index=True)


def vrais_voyages(export, t, prevoir, km_min=250, pause_max=90, etape_min=100):
    """Les longs voyages vraiment faits, contre la durée que le simulateur leur donne.

    Un voyage : des trajets séparés de moins de `pause_max` minutes. Sous 250 km, ces pauses sont
    surtout des courses ou des visites : rien à comparer. `prevoir(km, moyenne, hiver)` donne des
    minutes. Une moyenne sous 40 km/h trahit une date fausse chez Peugeot : écartée.
    `etapes` : la moyenne tenue sur les trajets d'au moins `etape_min` km, sans arrêt.
    """
    suite = pd.DataFrame({"debut": t["debut"].dt.tz_convert(FUSEAU).dt.tz_localize(None),
                          "duree_h": (t["fin"] - t["debut"]).dt.total_seconds() / 3600, "km": t["km"]})
    d = pd.concat([export.loc[export["km"] > 0, ["debut", "duree_h", "km"]],
                   suite[suite["debut"] > export["debut"].max()]], ignore_index=True)
    fin = d["debut"] + pd.to_timedelta(d["duree_h"], unit="h")
    pause = (d["debut"] - fin.shift(1)).dt.total_seconds() / 60
    out = []
    for _, q in d.groupby((pause.isna() | (pause > pause_max)).cumsum()):
        km, h = float(q["km"].sum()), float(q["duree_h"].sum())
        if km < km_min or km / h < 40:
            continue
        p = pause[q.index[1:]]
        reel = (fin[q.index[-1]] - q["debut"].iloc[0]).total_seconds() / 60
        out.append({"debut": q["debut"].iloc[0], "km": km, "v": km / h, "minutes": reel, "arrets": int((p >= 10).sum()),
                    "min_arrets": float(p[p >= 10].sum()),
                    "prevu": prevoir(km, km / h, q["debut"].iloc[0].month in (12, 1, 2))})
    e = d[(d["km"] >= etape_min) & (d["duree_h"] > 0)]
    v = (e["km"] / e["duree_h"])
    v = v[v >= 40]
    return {"voyages": out, "etapes": {"n": len(v), "km": etape_min, "v": float(v.median()),
                                       "bas": float(v.quantile(.1)), "haut": float(v.quantile(.9))} if len(v) >= 5 else None}


def calendrier(d, fin, trouves):
    """Kilomètres de chaque journée, du premier jour connu à `fin`.

    `inconnu` : journées à zéro prises dans un trou du compteur. La voiture a
    peut-être roulé ; un zéro y serait faux.
    """
    s = d.groupby(d["debut"].dt.normalize())["km"].sum()
    s = s.reindex(pd.date_range(s.index[0], fin), fill_value=0)
    inconnu = [i for i, (j, km) in enumerate(s.items()) if km == 0 and
               any(x["du"].normalize() <= j <= x["au"].normalize() for x in trouves)]
    # bords d'un trou : on y a roulé, mais plus que ce qui est connu
    bords = {x[k].normalize() for x in trouves for k in ("du", "au")}
    partiel = [i for i, (j, km) in enumerate(s.items()) if km > 0 and j in bords]
    return {"debut": s.index[0].strftime("%Y-%m-%d"), "km": [round(float(x), 1) for x in s], "inconnu": inconnu,
            "partiel": partiel}


def bilan_annuel(export, t, c, fin, trou_km=20, an=None):
    """L'année au compteur : il ne perd aucun kilomètre, même quand les trajets manquent.

    Jusqu'à fin janvier, l'année racontée reste la précédente. `points` : [jour de l'année,
    km depuis le 1er janvier, 1 si l'écart avec le point d'avant n'est pas détaillé en trajets].
    `avant` : le bilan de l'année d'avant, s'il existe. Sans aucun relevé cette année, c'est lui qui est rendu.
    """
    if an is None:
        an = (fin - pd.Timedelta(days=31)).year
        ici, avant = (bilan_annuel(export, t, c, fin, trou_km, a) for a in (an, an - 1))
        return {**ici, **({"avant": avant} if avant else {})} if ici else avant
    local = t["fin"].dt.tz_convert(FUSEAU).dt.tz_localize(None)
    r = pd.concat([pd.DataFrame({"j": export["debut"].dt.normalize(), "km": export["compteur"]}),
                   pd.DataFrame({"j": local.dt.normalize(), "km": t["compteur"] + t["km"]})], ignore_index=True).dropna()
    r = r.groupby("j")["km"].max().sort_index().cummax()
    premier = pd.Timestamp(an, 1, 1)
    avant, ici = r[r.index < premier], r[(r.index >= premier) & (r.index < pd.Timestamp(an + 1, 1, 1))]
    if avant.empty or ici.empty or (premier - avant.index[-1]).days > 7:
        return None                                   # compteur du 1er janvier inconnu
    base, debut = float(avant.iloc[-1]), pd.Timestamp(c["debut"])
    connus = pd.Series(c["km"], index=pd.date_range(debut, periods=len(c["km"])), dtype=float)
    pts, j0, k0 = [[0, 0, 0]], avant.index[-1], base
    for j, k in ici.items():
        vus = float(connus[(connus.index > j0) & (connus.index <= j)].sum())
        pts.append([int((j - premier).days) + 1, round(float(k) - base), int(float(k) - k0 - vus > trou_km)])
        j0, k0 = j, float(k)
    non, partiel = set(c["inconnu"]), set(c["partiel"])
    L = [(km, i) for i, km in enumerate(c["km"]) if (debut + pd.Timedelta(days=i)).year == an and i not in non]
    if not L:
        return None
    grand, i = max((x for x in L if x[1] not in partiel), default=max(L))
    return {"an": an, "km": round(float(ici.iloc[-1]) - base), "jours": 366 if premier.is_leap_year else 365,
            "points": pts, "connus": len(L), "roules": sum(km > 0 for km, _ in L),
            "grand": [grand, (debut + pd.Timedelta(days=i)).strftime("%Y-%m-%d")],
            "fini": bool(fin >= pd.Timestamp(an + 1, 1, 1))}


def semaine(c, long_km=50, mini=8, tirages=1000):
    """Chaque jour de la semaine : journées connues, sans rouler, d'au moins `long_km`, médiane.

    `c` vient de `calendrier`. Écartés : les journées inconnues, la première et la dernière,
    incomplètes. `part` : le jour qui a le plus de longues journées, seulement si l'écart est
    établi (p < 1 %). Le hasard est simulé en mélangeant les jours DANS chaque semaine, pour
    qu'un mois de vacances ne passe pas pour un effet du jour ; le maximum des sept est comparé
    au maximum des sept, puisque le jour n'est pas choisi d'avance. None sous `mini` semaines.
    """
    km = np.array(c["km"], float)
    km[c["inconnu"]] = np.nan
    km[[0, -1]] = np.nan
    debut = pd.Timestamp(c["debut"]).weekday()
    m = np.full((debut + len(km) + 6) // 7 * 7, np.nan)
    m[debut:debut + len(km)] = km
    m = m.reshape(-1, 7)                                     # une semaine par ligne, lundi en tête
    n = (~np.isnan(m)).sum(axis=0)
    if n.min() < mini:
        return None
    part = lambda x: np.nansum(x >= long_km, axis=0) / n
    vu, rng, depasse = part(m), np.random.default_rng(0), 0
    for _ in range(tirages):
        x = m.copy()
        for ligne in x:
            connus = ~np.isnan(ligne)
            ligne[connus] = rng.permutation(ligne[connus])
        depasse += part(x).max() >= vu.max()
    seul = np.sort(vu)[-2] < .8 * vu.max()                           # deux jours à égalité : aucun ne se détache
    return {"long_km": long_km, "mediane": round(float(np.nanmedian(m[:, :5]))), "part": int(vu.argmax()) if seul and (depasse + 1) / (tirages + 1) < .01 else None,
            "jours": [{"n": int(n[j]), "zero": int((m[:, j] == 0).sum()), "long": int((m[:, j] >= long_km).sum()),
                       "mediane": round(float(np.nanmedian(m[:, j])))} for j in range(7)]}


CRENEAUX = [(6, 9), (9, 16), (16, 19), (19, 22)]             # assez larges pour ne rien dire d'un horaire précis


def heures(export, t, km=5, mini=30, tirages=1000):
    """Minutes qu'il faut pour `km` km en semaine, selon l'heure de départ.

    Trajets de 2 à 20 km. Un trajet court est plus lent qu'un long à la même heure : la durée est
    ramenée à `km` km par une droite (log de la vitesse contre log de la longueur) avant de comparer.
    Marge : jours tirés au sort. `lent` : le créneau le plus lent, s'il l'est plus que le reste
    de la journée dans 99,5 % des tirages, sinon None. Aucun effectif par créneau : ce serait dire quand la voiture n'est pas chez elle.
    """
    suite = t[["debut", "km", "h"]].assign(debut=t["debut"].dt.tz_convert(FUSEAU).dt.tz_localize(None))
    d = pd.concat([export[["debut", "km"]].assign(h=export["duree_h"]), suite[suite["debut"] > export["debut"].max()]], ignore_index=True)
    d = d[(d["km"] >= 2) & (d["km"] < 20) & (d["h"] > .02) & (d["debut"].dt.weekday < 5)].reset_index(drop=True)
    d = d[d["km"] / d["h"] < 130].reset_index(drop=True)
    if len(d) < mini * len(CRENEAUX):
        return None
    b = np.polyfit(np.log(d["km"]), np.log(d["km"] / d["h"]), 1)
    d["min"] = 60 * km / np.exp(np.polyval(b, np.log(km)) + np.log(d["km"] / d["h"]) - np.polyval(b, np.log(d["km"])))
    rng, out = np.random.default_rng(0), []
    for de, a in CRENEAUX:
        g = d[(d["debut"].dt.hour >= de) & (d["debut"].dt.hour < a)]
        if len(g) < mini:
            continue
        J = [x.to_numpy() for _, x in g.groupby(g["debut"].dt.date)["min"]]
        m = [np.median(np.concatenate([J[k] for k in rng.integers(0, len(J), len(J))])) for _ in range(tirages)]
        out.append({"de": de, "a": a, "min": round(float(g["min"].median()), 1),
                    "bas": round(float(np.percentile(m, 2.5)), 1), "haut": round(float(np.percentile(m, 97.5)), 1)})
    if len(out) < 3:
        return None
    p = max(range(len(out)), key=lambda i: out[i]["min"])
    dans = d["debut"].dt.hour.between(out[p]["de"], out[p]["a"] - 1)
    J = [(x.loc[dans[x.index], "min"].to_numpy(), x.loc[~dans[x.index], "min"].to_numpy()) for _, x in d.groupby(d["debut"].dt.date)]
    ecarts = []
    for _ in range(tirages):
        k = rng.integers(0, len(J), len(J))
        ecarts.append(np.median(np.concatenate([J[i][0] for i in k])) - np.median(np.concatenate([J[i][1] for i in k])))
    seul = np.percentile(ecarts, .5) > 0
    return {"n": len(d), "km": km, "creneaux": out, "lent": p if seul else None}


def journal(t):
    """Un trajet par ligne, du plus récent au plus ancien. La date, jamais l'heure.

    Sous 5 km, l'arrondi à 1 % vaut la moitié du résultat : pas de consommation.
    """
    out = []
    for x in t.iloc[::-1].itertuples():
        out.append([x.debut.tz_convert(FUSEAU).strftime("%Y-%m-%d"), round(x.km, 1),
                    int(x.n0), int(x.n1), None if np.isnan(x.v) else round(x.v),
                    round(100 * x.points / x.km) if x.km >= 5 and not np.isnan(x.v) else None,
                    None if np.isnan(x.air) else round(x.air)])
    return out


# --- maintenant ------------------------------------------------------------

def jours_ordinaires(t, trous=(), long_km=50, jusqua=None):
    """Points de batterie de chaque journée ordinaire, dans l'ordre, jours sans rouler compris.

    Écartés : les jours d'un trajet d'au moins `long_km` (on les connaît d'avance), ceux où
    le compteur montre des kilomètres sans trajet (ce ne sont pas des jours sans rouler), le
    premier et le dernier jour, incomplets.
    """
    jour = t["debut"].dt.tz_convert(FUSEAU).dt.tz_localize(None).dt.normalize()
    d = t["points"].groupby(jour).sum().asfreq("D", fill_value=0.0)
    if jusqua is not None and jusqua > d.index[-1]:                  # depuis, elle n'a pas roulé
        d = d.reindex(pd.date_range(d.index[0], jusqua), fill_value=0.0)
    garde = ~d.index.isin(jour[t["km"] >= long_km].unique())
    garde[[0, -1]] = False
    for x in trous:
        garde &= ~((d.index >= x["du"].normalize()) & (d.index <= x["au"].normalize()))
    return d.to_numpy(float)[garde]


def tenir(t, trous=(), n_max=7, fenetre=30, jusqua=None, long_km=50):
    """Batterie qui suffit 9 fois sur 10 à n journées ordinaires de suite, n de 1 à 7.

    Lue dans les 30 dernières journées ordinaires, sans loi supposée. `tenu` est le
    rétro-test : part des cas passés où l'annonce, faite avec le seul passé, a suffi. Avec
    les longs trajets elle ne tenait que 75 à 88 % : d'où leur exclusion, dite sur la page.
    None sous 40 journées, ou si le rétro-test descend sous 80 %.
    """
    b = jours_ordinaires(t, trous, long_km, jusqua)
    jour = t["debut"].dt.tz_convert(FUSEAU).dt.date
    if len(b) < 40 or jour[t["km"] >= long_km].nunique() > .5 * jour.nunique():      # ses jours de route sont surtout de longs trajets
        return None
    q = lambda x, n: float(np.quantile(np.convolve(x, np.ones(n), "valid"), .9))
    essais = [b[i:i + n].sum() <= q(b[max(0, i - fenetre):i], n)
              for n in range(1, n_max + 1) for i in range(20, len(b) - n + 1)]
    tenu = 100 * float(np.mean(essais))
    if tenu < 80:
        return None
    points = np.maximum.accumulate([q(b[-fenetre:], n) for n in range(1, n_max + 1)])
    if points[0] <= 0:
        return None
    return {"points": [round(float(p), 1) for p in points], "mediane": float(np.median(b[-fenetre:])),
            "tenu": round(tenu), "jours": len(b)}


def km_par_point(lignes, minutes=20):
    """Km affichés par % de batterie, quartile haut des 20 dernières minutes.

    Le niveau est arrondi à 1 %, l'affichage à 2 km : sur un seul relevé, l'objectif donné au
    conducteur sauterait de 46 à 50 km puis reviendrait. Le quartile haut, et non la
    médiane : ce rapport monte pendant la charge, et se tromper vers le bas ferait partir trop tôt.
    """
    r = [x for x in map(json.loads, lignes) if x.get("niveau") and x.get("autonomie") and x["niveau"] >= 5]
    if not r:
        return None
    t = pd.to_datetime([x["t"] for x in r], utc=True)
    v = [x["autonomie"] / x["niveau"] for x, h in zip(r, t) if t[-1] - h <= pd.Timedelta(minutes=minutes)]
    return round(float(np.quantile(v, .75)), 3)


def attente(lignes, mini=5, total=20):
    """Batterie prise par heure à l'arrêt, contact mis, sans rouler ni charger (chauffage surtout).

    Le niveau est arrondi à 1 %, trop gros pour dix minutes : on lit l'énergie relevée, ramenée en
    points par la pente observée autour du même niveau (l'échelle de cette énergie n'est pas droite).
    None sous `total` minutes observées en tout.
    """
    r = [x for x in map(json.loads, lignes) if x.get("niveau") and x.get("km") is not None and x.get("wh")]
    if not r:
        return None
    t = pd.to_datetime([x["t"] for x in r], utc=True)
    niv, wh = np.array([x["niveau"] for x in r], float), np.array([x["wh"] for x in r], float)
    suites, cours = [], []
    for i, x in enumerate(r):
        ok = x.get("contact") not in (None, "Stop") and not x.get("branchee")
        if ok and cours and x["km"] == r[cours[-1]]["km"] and t[i] - t[cours[-1]] <= pd.Timedelta(minutes=6):
            cours.append(i)
        else:
            suites.append(cours)
            cours = [i] if ok else []
    vus = []
    for s in [*suites, cours]:
        if len(s) < 2 or (min_ := (t[s[-1]] - t[s[0]]).total_seconds() / 60) < mini - .1:
            continue
        pres = np.abs(niv - niv[s[0]]) <= 12
        if np.ptp(niv[pres]) < 8:
            continue
        pente = np.polyfit(niv[pres], wh[pres], 1)[0]
        temp = [r[i]["temp"] for i in s if r[i].get("temp") is not None]
        if pente > 0:
            vus.append((min_, (wh[s[0]] - wh[s[-1]]) / pente, temp))
    minutes = sum(v[0] for v in vus)
    if minutes < total:
        return None
    taux, temps = [60 * p / m for m, p, _ in vus], [c for v in vus for c in v[2]]
    return {"n": len(vus), "minutes": round(minutes), "points": round(60 * sum(v[1] for v in vus) / minutes, 1),
            "bas": round(min(taux), 1), "haut": round(max(taux), 1), "froid": min(temps, default=None), "doux": max(temps, default=None)}


def etat(releves, t):
    """Dernier relevé, et ce qu'il permet de rouler à la consommation récente."""
    derniere, recentes = None, collections.deque(maxlen=60)
    for ligne in lignes_sures(releves):
        if complet(json.loads(ligne)):       # un relevé sans niveau ou sans compteur ne remplace pas le dernier complet
            derniere = ligne
            recentes.append(ligne)
    if derniere is None:
        return None
    r = json.loads(derniere)
    vieux = (pd.Timestamp(r["t"]) - t["debut"].iloc[-1]).days         # elle dort : « vos 30 derniers jours » serait faux
    recents = t[t["debut"] >= t["debut"].iloc[-1] - pd.Timedelta(days=30)].reset_index(drop=True)
    c = tj.consommation(recents)
    km = [round(100 * r["niveau"] / c[k]) for k in ("c", "haut", "bas")] if c else None
    return {**leger(r, [json.loads(x) for x in list(recentes)[:-1]]), "km": km, "conso": c and [round(c[k], 1) for k in ("c", "bas", "haut")], "n": len(recents), "repos": vieux,
            "par_point": km_par_point(recentes)}
