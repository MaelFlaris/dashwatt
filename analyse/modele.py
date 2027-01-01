"""
Consommation selon la vitesse, ajustée sur CETTE voiture.

Pour chaque trajet mesuré, la batterie perd :

    points = a·distance + b·durée + c·Σ(v²·distance)
             roulement    auxiliaires  traînée de l'air

Trois différences avec l'ancien calcul :
  - on ajuste les points de batterie, pas les Wh/km : diviser par la distance
    amplifiait l'arrondi du capteur sur les trajets courts ;
  - v est la vitesse sur 2 minutes, pas la moyenne du trajet : un trajet à
    60 de moyenne peut contenir du 130, et la traînée dépend du carré ;
  - a, b, c ≥ 0 : un terme négatif n'aurait pas de sens physique.
"""
import numpy as np
from scipy.optimize import nnls

from trajets import par_jour

TRAJETS_MIN = 30


class Modele:
    def __init__(self, trajets, tirages=1000):
        X = trajets[["km", "h", "kv2"]].to_numpy(float)
        y = trajets["points"].to_numpy(float)
        self.n = len(y)
        self.coef = nnls(X, y)[0]
        self.residu = float(np.std(y - X @ self.coef))
        rng = np.random.default_rng(208)
        jours = par_jour(trajets)
        self._tirages = np.array([nnls(X[i], y[i])[0] for i in (
            np.concatenate([jours[k] for k in rng.integers(0, len(jours), len(jours))])
            for _ in range(tirages))])

    @staticmethod
    def _points_km(coef, v):
        a, b, c = np.moveaxis(np.asarray(coef), -1, 0)
        return a + b / v + c * v**2

    def points_km(self, v):
        """Points de batterie par km à vitesse constante v (km/h)."""
        return float(self._points_km(self.coef, v))

    def intervalle(self, v):
        """Intervalle à 95 % (rééchantillonnage des journées)."""
        return tuple(np.percentile(self.tirages(v), [2.5, 97.5]))

    def tirages(self, v):
        """Les valeurs rééchantillonnées, pour propager la marge plus loin."""
        return self._points_km(self._tirages, v)


def surcout_hiver(modele, ete, hiver, tirages=2000):
    """Rapport de consommation hiver / temps chaud, trajets de 5 km et plus.

    L'historique Peugeot ne donne que la vitesse moyenne, avec laquelle le
    modèle sous-estime toujours. On compare donc mesuré/prédit des DEUX côtés
    avec cette même vitesse moyenne : le biais s'annule en grande partie.
    """
    def groupes(t):
        t = t[(t["km"] >= 5) & t["v"].notna()].reset_index(drop=True)      # durée connue
        pred = np.array([k * modele.points_km(max(v, 10)) for k, v in zip(t["km"], t["v"])])
        pts = t["points"].to_numpy(float)
        g = [(pts[j].sum(), pred[j].sum()) for j in par_jour(t)] if len(t) else []
        return np.array(g), len(t)
    (e, _), (h, n) = groupes(ete), groupes(hiver)
    if n < 10:
        return None
    rapport = lambda g: g[..., 0].sum(-1) / g[..., 1].sum(-1)
    rng = np.random.default_rng(208)
    tire = lambda g: rapport(g[rng.integers(0, len(g), (tirages, len(g)))])
    tirages_f = tire(h) / tire(e)
    bas, haut = np.percentile(tirages_f, [2.5, 97.5])
    return {"n": n, "jours": len(h), "facteur": float(rapport(h) / rapport(e)),
            "bas": float(bas), "haut": float(haut), "tirages": tirages_f}


def controle_toutes_saisons(trajets, v=110):
    """La valeur à `v` km/h tient-elle quand on ajoute les trajets froids ?

    Même formule, plus d·(18 °C - air)·heures : le chauffage se paie au temps passé.
    Contrôle seulement, la courbe publiée reste calée sur le temps chaud. Sans marge,
    exprès : le haut de cette marge change beaucoup selon la formule et le regroupement des relevés.
    """
    t = trajets[trajets["temp"].notna()].reset_index(drop=True)
    X = np.c_[t[["km", "h", "kv2"]], np.clip(18 - t["temp"], 0, None) * t["h"]].astype(float)
    a, b, c, _ = nnls(X, t["points"].to_numpy(float))[0]
    return {"v": v, "c": 100 * float(a + b / v + c * v**2)}


def modele_route(trajets, km_min=20, tirages=400):
    """Points de batterie = a·km + b·h + c·km·v² + d·(18 °C - air)·h, calé sur les trajets relevés de 5 km et plus.

    Pour le calculateur de trajet, qui connaît la vitesse de chaque route et la température prévue.
    `pire` : rapport mesuré/prévu au 95e centile, chaque long trajet étant prévu SANS lui dans le calage.
    `froid_haut` : le froid est mal connu (peu de longs trajets par moins de 12 °C), d'où sa propre marge.
    """
    t = trajets[trajets["temp"].notna() & trajets["kv2"].notna() & (trajets["km"] >= 5)].reset_index(drop=True)
    X = np.c_[t[["km", "h", "kv2"]], np.clip(18 - t["temp"], 0, None) * t["h"]].astype(float)
    y = t["points"].to_numpy(float)
    longs = np.flatnonzero(t["km"].to_numpy() >= km_min)
    if len(longs) < 10:
        return None
    rap = []
    for i in longs:
        k = np.arange(len(y)) != i
        rap.append(y[i] / (X[i] @ nnls(X[k], y[k])[0]))
    rng = np.random.default_rng(208)
    d = [nnls(X[i], y[i])[0][3] for i in rng.integers(0, len(y), (tirages, len(y)))]
    c = nnls(X, y)[0]
    return {"a": float(c[0]), "b": float(c[1]), "c": float(c[2]), "froid": float(c[3]), "froid_haut": float(max(c[3], np.percentile(d, 90))),
            "pire": float(max(1.1, np.percentile(rap, 95))), "median": float(np.median(np.abs(np.array(rap) - 1))), "n": len(longs), "n_tous": len(y)}


def erreur_hors_echantillon(trajets, km_min=20):
    """Erreur médiane (%) sur chaque long trajet prédit SANS lui dans le calage.

    Courte distance exclue : l'arrondi du capteur y dépasse l'erreur du modèle.
    """
    X = trajets[["km", "h", "kv2"]].to_numpy(float)
    y = trajets["points"].to_numpy(float)
    err = []
    for i in np.flatnonzero(trajets["km"].to_numpy() >= km_min):
        autres = np.arange(len(y)) != i
        err.append(100 * (X[i] @ nnls(X[autres], y[autres])[0] - y[i]) / y[i])
    return {"n": len(err), "rapports": [1 / (1 + e / 100) for e in err], "mediane": float(np.median(np.abs(err))),
            "pire": float(np.max(np.abs(err))), "biais": float(np.mean(err))} if err else None
