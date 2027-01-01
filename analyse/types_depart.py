"""
Valeurs de départ : de quoi calculer un trajet dès le premier jour, avant que la voiture ait assez roulé.

Elles ne viennent d'AUCUNE voiture particulière. Des trajets fictifs sont tirés d'une formule calée sur les
consommations publiées par EV Database pour l'e-208 de 50 kWh (https://ev-database.org/car/1168/Peugeot-e-208) :
114 Wh/km en ville et 189 à 110 km/h par 23 °C, 244 à 110 km/h par -10 °C, 46,3 kWh utiles, 28 min de 10 à 80 %.

Ils s'ajoutent aux vrais trajets tant que ceux-ci sont trop peu nombreux, puis disparaissent d'un coup.
La page dit toujours lesquels de ses chiffres en dépendent encore (`utilisees`).
"""
import numpy as np
import pandas as pd

A, B, C, FROID = .175, 1.0, 1.85e-5, .20         # points par km, par heure, par km·(km/h)², par °C sous 18 et par heure
LENTEUR = (1.05, 1.25, 1.6)                      # recharge habituelle / recharge idéale : hypothèse
KM_CHAUDS, RECHARGE_MIN = 300, 1                 # il faut aussi des kilomètres, pas seulement des trajets


def ajustement(t, kwh):
    """(facteur, calé) : ce qui ramène les % publiés pour une batterie de 46 kWh à CETTE voiture et à CETTE conduite.

    Dès 10 trajets et 100 km, le rapport de ce qu'elle a pris à ce que la formule publiée prévoit pour les mêmes trajets, froid
    compris. Avant, le seul rapport des batteries.
    """
    t = t[(t["km"] >= 5) & t["kv2"].notna() & t["temp"].notna() & (t["points"] > 0)]
    if len(t) >= 10 and t["km"].sum() >= 100:
        prevu = A * t["km"] + B * t["h"] + C * t["kv2"] + FROID * (18 - t["temp"]).clip(lower=0) * t["h"]
        return float(np.clip(t["points"].sum() / prevu.sum(), .3, 4)), True
    return 46 / kwh, False


def trajets(facteur=1.0):
    """72 trajets sur 36 journées, de 3 à 160 km, de -2 à 28 °C. Toujours les mêmes."""
    rng, lignes, km0 = np.random.default_rng(208), [], 0.0
    for i in range(72):
        long = i % 3 == 0
        km = float(rng.uniform(25, 160) if long else rng.uniform(5, 24))
        v = float(rng.choice([55, 70, 85, 100, 115]) if long else rng.uniform(25, 60))
        h, temp = km / v, float((-2, 6, 12, 18, 23, 28)[i // 2 % 6])
        kv2 = km * v * v * (1.05 if long else 1.5)                 # l'allure varie davantage en ville
        pts = (A * km + B * h + C * kv2 + FROID * max(0, 18 - temp) * h) * float(rng.normal(1, .07)) * facteur
        debut = pd.Timestamp("2020-01-01 08:00", tz="UTC") + pd.Timedelta(days=i // 2, hours=5 * (i % 2))
        n0 = 95.0
        lignes.append({"debut": debut, "fin": debut + pd.Timedelta(hours=h), "compteur": km0, "n0": n0, "n1": n0 - round(pts),
                       "km": km, "h": h, "kv2": kv2, "points": float(max(1, round(pts))), "temp": temp, "v": v})
        km0 += km
    return pd.DataFrame(lignes)


def recharge():
    """Une recharge type, 28 min de 10 à 80 % : 100 kW au début, puis de moins en moins."""
    niveaux = list(range(5, 101))
    kw = np.interp(niveaux, [5, 15, 40, 60, 75, 80, 90, 100], [95, 100, 82, 68, 52, 38, 22, 8])
    pas = 46.3 * .01 / kw * 60
    t = np.r_[0, np.cumsum(pas[:-1])]
    ref = np.interp(80, niveaux, t) - np.interp(10, niveaux, t)
    return {"debut": pd.Timestamp("2020-01-01", tz="UTC"), "de": 5, "a": 100, "minutes": float(t[-1] * 28 / ref), "suivie": True,
            "lente": False, "t_min": (t * 28 / ref).tolist(), "niveaux": niveaux}
