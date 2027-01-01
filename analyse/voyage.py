"""
Long trajet : à quelle vitesse, combien d'arrêts, jusqu'où charger ?

À vitesse donnée, le trajet demande un nombre de points de batterie ; on part
plein et on garde RESERVE. Le reste se recharge en n arrêts égaux : la charge
ralentit quand le niveau monte, donc répartir également est optimal. On garde
le n le plus rapide.
"""
import numpy as np

import types_depart

RESERVE = 15              # % à l'arrivée, à chaque borne comme à destination
T_FIXE_MIN = 7            # sortie, branchement, paiement, retour : hypothèse


class CourbeCharge:
    """Temps de charge selon le niveau, relevé sur la voiture.

    Une seule recharge sert de référence, la plus rapide de 20 à 80 % ; les
    autres ne complètent que les niveaux qu'elle ne couvre pas. Prendre la
    meilleure de chaque niveau fabriquerait une recharge qui n'a jamais existé.
    """

    def __init__(self, recharges):
        def duree(r, a=20, b=80):
            if r["de"] > a or r["a"] < b:
                return np.inf
            return np.interp(b, r["niveaux"], r["t_min"]) - np.interp(a, r["niveaux"], r["t_min"])
        suivies = sorted((r for r in recharges if r["suivie"] and r["a"] - r["de"] >= 20), key=duree)
        if not suivies or duree(suivies[0]) == np.inf:
            raise ValueError("aucune recharge suivie de 20 à 80 %")
        self.points_min = np.full(100, np.nan)
        for r in suivies:
            v = self._vitesses(r)
            vide = np.isnan(self.points_min)
            self.points_min[vide] = v[vide]
        connu = np.flatnonzero(~np.isnan(self.points_min))
        a, b = int(connu[0]), int(connu[-1]) + 1
        self.mesure = (a, b)
        v = np.interp(np.arange(100), connu, self.points_min[connu])
        # Hors de la plage relevée : la forme de la courbe publiée, raccordée à la dernière valeur mesurée. Garder cette valeur
        # jusqu'à 100 % annoncerait une fin de recharge deux à trois fois trop courte.
        p = self._vitesses(types_depart.recharge())
        p = np.interp(np.arange(100), np.flatnonzero(~np.isnan(p)), p[~np.isnan(p)])
        v[:a], v[b:] = p[:a] * v[a] / p[a], p[b:] * v[b - 1] / p[b - 1]
        self.points_min = v
        # une fois pour toutes : la page l'interroge plus de 200 000 fois
        self._cumul = [0.0, *np.cumsum(1 / self.points_min).tolist()]

    @staticmethod
    def _vitesses(r):
        """Points par minute, sur des fenêtres d'au moins 5 points : l'arrondi
        du capteur s'y dilue."""
        v = np.full(100, np.nan)
        t, n = np.array(r["t_min"]), np.array(r["niveaux"], float)
        i = 0
        while i < len(n) - 1:
            j = next((x for x in range(i + 1, len(n)) if n[x] - n[i] >= 5), len(n) - 1)
            if i and n[j] - n[i] < 3:              # reste de 1 ou 2 points : trop peu pour une vitesse
                break
            if n[j] > n[i]:
                v[int(n[i]):int(n[j])] = (n[j] - n[i]) / (t[j] - t[i])
            i = j
        return v

    def rapports(self, relevees, jusqua=80):
        """Durée réelle / durée de la courbe, pour chaque recharge suivie sur 20 points ou plus.

        De 1,0 à 1,9 sur une vraie voiture : c'est la borne qui décide. Se caler sur le rythme observé
        en cours de charge a été essayé : 2,7 min d'erreur au lieu de 3,2, pas la peine.
        """
        out = []
        for r in relevees:
            a = min(jusqua, r["a"])
            if r["suivie"] and a - r["de"] >= 20:
                reel = float(np.interp(a, r["niveaux"], r["t_min"]) - np.interp(r["de"], r["niveaux"], r["t_min"]))
                out.append(reel / self.minutes(r["de"], a))
        return out

    def minutes(self, de, a):
        return self._depuis_zero(a) - self._depuis_zero(de)

    def _depuis_zero(self, niveau):
        n = min(max(niveau, 0.0), 100.0)
        i = min(int(n), 99)
        return self._cumul[i] + (n - i) * (self._cumul[i + 1] - self._cumul[i])


def lenteur_habituelle(factures, courbe, capacites, perte):
    """Durée réelle des recharges facturées / durée de la recharge de référence.

    Le niveau au branchement n'est pas sur la facture : on le suppose égal à
    RESERVE, comme dans le calcul du trajet. La capacité inconnue donne la
    fourchette. Renvoie (bas, milieu, haut).
    """
    r = factures[factures["rapide"]]
    f = []
    for c in capacites:
        rapports = []
        for e, m in zip(r["energie_kwh"], r["minutes"]):
            haut = RESERVE + 100 * e * (1 - perte) / c
            if haut <= 100:
                rapports.append(m / courbe.minutes(RESERVE, haut))
        f.append(float(np.median(rapports)))
    return min(f), float(np.mean(f)), max(f)


def trajet(distance, v, points_km, courbe, lenteur=1.0):
    """`v` est la moyenne réellement tenue entre deux arrêts, pas la limite."""
    route = distance / v * 60
    recharge = max(0.0, distance * points_km - (100 - RESERVE))
    if recharge == 0:
        return {"arrets": 0, "jusqua": None, "recharge": 0.0, "min_arrets": 0.0, "min_total": route}
    n_min = int(np.ceil(recharge / (100 - RESERVE)))
    arrets, n = min((n * (T_FIXE_MIN + lenteur * courbe.minutes(RESERVE, RESERVE + recharge / n)), n)
                    for n in range(n_min, n_min + 6))
    return {"arrets": n, "jusqua": RESERVE + recharge / n, "recharge": recharge,
            "min_arrets": arrets, "min_total": route + arrets}
