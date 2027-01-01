#!/usr/bin/env python3
"""
Des conducteurs inventés, très différents, pour éprouver la page. Aucun de ces trajets n'a eu lieu.
Pour les tests seulement : ce fichier n'est pas dans l'image Docker (.dockerignore).

    python3 tests/histoires.py                       la liste
    DASHWATT_DONNEES=/tmp/essai python3 tests/histoires.py voyageur

`verite.json` garde ce que la voiture inventée a vraiment fait : tests/test_histoires.py y compare les calculs.
"""
import json
import sqlite3
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "demo"))
import fabriquer as f                          # noqa: E402
from fabriquer import PARIS, chemins           # noqa: E402

AU_TRAVAIL = (0, 1, 2, 3, 4)


class Voiture(f.Voiture):
    """Celle de la démonstration, dont on choisit le compteur, le climat et la sobriété. Elle peut tomber à 0 %."""

    def __init__(self, rng, debut, km=12000.0, climat=0.0, gourmande=1.0):
        super().__init__(rng, debut)
        self.km, self.climat, self.gourmande, self.recharges = float(km), climat, gourmande, 0

    def temp(self, t):
        return super().temp(t) + self.climat

    def rouler(self, t, km, v):
        avant, deja = self.bat, len(self.points)
        super().rouler(t, km, v)
        vrai = lambda n: max(0.0, avant - (avant - n) * self.gourmande)                                                   # noqa: E731
        self.points[deja:] = [(p[0], p[1], int(round(vrai(p[2]))), *p[3:]) for p in self.points[deja:]]
        self.bat = vrai(self.bat)
        self.trajets[-1]["n1"] = int(round(self.bat))

    def charger(self, t, a, rapide):
        self.recharges += self.bat < a
        super().charger(t, a, rapide)


# Chaque plan : (hasard, jour, numéro du jour depuis la fin) -> [(heure, minute, km, allure)]
def navette(km, allure, jours=AU_TRAVAIL, depart=8, retour=17):
    def plan(r, d, j):
        return [(depart, int(r.integers(0, 25)), km, allure), (retour, int(r.integers(0, 40)), km * 1.02, allure * .93)] if d.weekday() in jours else []
    return plan


def voyageur(r, d, j):
    return [(7, 0, float(r.uniform(180, 420)), 112), (15, 0, float(r.uniform(60, 300)), 105)] if d.weekday() in AU_TRAVAIL and r.random() < .8 else []


def rare(r, d, j):
    return [(10, 0, float(r.uniform(1.5, 5)), 26), (11, 0, float(r.uniform(1.5, 5)), 26)] if d.weekday() == 2 else []


def pics(r, d, j):
    """Presque rien, puis des départs en vacances : 750 km le premier jour, autant au retour."""
    return [(6, 0, 750.0, 112)] if j % 45 in (3, 12) else [(10, 0, 6.0, 30)] if r.random() < .15 else []


def livreur(r, d, j):
    return [(8 + k // 3, 20 * (k % 3), float(r.uniform(.4, 3)), 18) for k in range(24)] if d.weekday() < 6 else []


def nuit(r, d, j):
    return [(21, 30, 26.0, 70), (23, 40, 30.0, 82)] if d.weekday() in (1, 2, 4, 6) else []


def autoroute(r, d, j):
    return [(7, 0, 92.0, 124), (18, 0, 92.0, 122)] if d.weekday() in (0, 4) else []


def jamais(r, d, j):
    return []


def un_seul(r, d, j):
    return [(9, 0, 14.0, 40)] if j == 2 else []


def dormante(r, d, j):
    """Elle roulait tous les jours, puis plus rien depuis six mois."""
    return navette(12.0, 40)(r, d, j) if j > 183 else []


def reveil(r, d, j):
    """Six mois d'arrêt, et elle repart depuis une semaine."""
    return navette(12.0, 40, range(7))(r, d, j) if j > 190 or j < 7 else []


def demenagement(r, d, j):
    """De la ville à la campagne il y a un mois : tout change d'un coup."""
    return navette(4.0, 24)(r, d, j) if j > 30 else navette(48.0, 84)(r, d, j)


# nom : (ce que c'est, plan, options). Options : jours, seuil et plein de la charge du soir (None : jamais chez soi), et celles de Voiture.
HISTOIRES = {
    "voyageur": ("400 km par jour, toujours sur les bornes", voyageur, dict(jours=200, seuil=None, factures=True)),
    "rare": ("quelques kilomètres, une fois par semaine", rare, dict(jours=300)),
    "pics": ("presque rien, puis 750 km d'un coup", pics, dict(jours=300, factures=True, export=True)),
    "livreur": ("24 arrêts par jour, moins de 3 km chacun", livreur, dict(jours=90)),
    "nuit": ("travail de nuit, trajets à cheval sur minuit", nuit, dict(jours=120)),
    "autoroute": ("seulement de l'autoroute, à 125 km/h", autoroute, dict(jours=250)),
    "campagne": ("50 km matin et soir, recharge à la maison", navette(50.0, 82), dict(jours=250, export=True)),
    "arrete6mois": ("roulait tous les jours, arrêtée depuis six mois", dormante, dict(jours=330, export=True, historique=400, suivi=400)),
    "jamaisroule": ("compte connecté, aucun trajet depuis six mois", jamais, dict(jours=60)),
    "reveil": ("repartie depuis une semaine après six mois d'arrêt", reveil, dict(jours=330, export=True)),
    "unseul": ("un seul trajet connu", un_seul, dict(jours=10)),
    "premierjour": ("compte connecté ce matin, 60 jours d'historique", navette(18.0, 55), dict(jours=60, suivi=1)),
    "demenagement": ("ses trajets ont changé il y a un mois", demenagement, dict(jours=200)),
    "grandfroid": ("-20 °C en hiver", navette(20.0, 60), dict(jours=200, climat=-20)),
    "canicule": ("jamais moins de 20 °C", navette(20.0, 60), dict(jours=200, climat=18)),
    "sobre": ("consomme un tiers de moins que prévu", navette(30.0, 60), dict(jours=150, gourmande=.66)),
    "gourmande": ("consomme moitié plus", navette(30.0, 90), dict(jours=150, gourmande=1.5)),
    "fonddepanier": ("recharge toujours au dernier moment, jusqu'à 100 %", navette(22.0, 60), dict(jours=150, seuil=12, plein=100)),
    "toujourspleine": ("rebranchée chaque soir à 100 %", navette(9.0, 35), dict(jours=150, seuil=99, plein=100)),
    "vieille": ("290 000 km au compteur", navette(35.0, 75), dict(jours=150, km=290000)),
    "neuve": ("sortie du garage : 8 km au compteur", navette(15.0, 45), dict(jours=25, km=8)),
    "grossebatterie": ("un autre modèle, 82 kWh", voyageur, dict(jours=150, seuil=50, voiture=("e-3008", "Peugeot", 82), gourmande=.62)),
    "petitebatterie": ("un autre modèle, 23 kWh, plus vite vide", navette(15.0, 45), dict(jours=150, voiture=("Ami utilitaire", "Citroën", 23), gourmande=1.9)),
    "inconnue": ("le compte ne dit ni modèle ni batterie", navette(20.0, 60), dict(jours=100, voiture=None)),
    "enroute": ("la voiture roule en ce moment", navette(25.0, 70), dict(jours=100, maintenant="roule")),
    "encharge": ("la voiture charge en ce moment", navette(25.0, 70), dict(jours=100, maintenant="charge")),
    "trous": ("relevés interrompus trois semaines, températures absentes", navette(20.0, 60), dict(jours=150, abime="trous")),
    "bizarre": ("compteur à zéro, doublons, niveau vide, lignes coupées", navette(20.0, 60), dict(jours=150, abime="bizarre")),
    "gratuit": ("recharge gratuitement au travail", navette(25.0, 70), dict(jours=200, factures="gratuit", seuil=None)),
    "etranger": ("ne recharge qu'à l'étranger", voyageur, dict(jours=150, factures="etranger", seuil=None)),
    "sansroulerhiver": ("ne roule que l'été", lambda r, d, j: navette(25.0, 75, range(7))(r, d, j) if 5 <= d.month <= 9 else [], dict(jours=360, export=True)),
    "changementdheure": ("roule pendant les deux changements d'heure", lambda r, d, j: [(1, 45, 40.0, 60), (3, 20, 40.0, 60)] if d.weekday() == 6 else [], dict(jours=330, suivi=330, historique=330)),
}


def vivre(plan, fin, jours, seuil=45, plein=85, graine=1, **voiture):
    r = np.random.default_rng(graine)
    minuit = fin.astimezone(PARIS).replace(hour=0, minute=0, second=0, microsecond=0)
    v = Voiture(r, (minuit - timedelta(days=jours)).astimezone(timezone.utc), **voiture)
    v.noter(v.libre, "Stop", v.temp(v.libre))
    for j in range(jours, -1, -1):
        d = minuit - timedelta(days=j)
        a = lambda h, m=0: (d + timedelta(hours=h, minutes=m)).astimezone(timezone.utc)   # noqa: B023, E731
        for h, m, km, allure in plan(r, d, j):
            if max(a(h, m), v.libre) + timedelta(hours=km / allure + 2 * (km > 200)) > fin - timedelta(hours=1):
                break
            while km > 0:
                par_km = (.55 if allure > 60 else .42) * v.gourmande
                portee = (v.bat - (8 if seuil == 12 else 14)) / par_km
                if portee < min(km, 20):
                    v.charger(v.libre, 80, True)
                    continue
                pas = min(km, portee)
                v.rouler(a(h, m), pas, allure)
                km = km - pas if km - pas > 1 else 0
        if seuil is not None and v.bat < seuil and v.libre < fin - timedelta(hours=14):
            v.charger(max(a(21), v.libre), plein, False)
    return v


def abimer(quoi, fin):
    """Ce que de vrais relevés contiennent parfois."""
    lignes = chemins.RELEVES.read_text(encoding="utf-8").splitlines()
    with sqlite3.connect(chemins.BASE) as c:
        if quoi == "trous":
            a, b = (f"{fin - timedelta(days=n):%Y-%m-%d}" for n in (40, 19))
            c.execute("DELETE FROM position WHERE Timestamp BETWEEN ? AND ?", (a, b))
            c.execute("UPDATE position SET temperature = NULL WHERE rowid % 3 = 0")
            lignes = [x for x in lignes if not a <= json.loads(x)["t"] <= b]
            lignes = [json.dumps({**json.loads(x), "temp": None}) if i % 3 == 0 else x for i, x in enumerate(lignes)]
        else:
            c.execute("UPDATE position SET mileage = 0 WHERE rowid % 97 = 0")
            c.execute("UPDATE position SET level = NULL WHERE rowid % 89 = 0")
            c.execute("UPDATE position SET mileage = NULL WHERE rowid % 101 = 0")
            lignes = [y for i, x in enumerate(lignes) for y in ([x, x] if i % 50 == 0 else [x[:40]] if i % 71 == 0 else [json.dumps({**json.loads(x), "niveau": None, "km": None})] if i % 83 == 0 else [x])]
    c.close()
    chemins.ecrire(chemins.RELEVES, "\n".join(lignes) + "\n")


def raconter(nom, fin=None):
    _, plan, o = HISTOIRES[nom]
    o, fin = dict(o), fin or datetime.now(timezone.utc).replace(microsecond=0)
    lu = {k: o.pop(k, d) for k, d in (("export", False), ("factures", False), ("suivi", 60), ("historique", 60), ("voiture", ("e-208", "Peugeot", 46)), ("maintenant", None), ("abime", None))}
    v = vivre(plan, fin, graine=sum(map(ord, nom)), **o)
    if lu["maintenant"] == "roule":
        v.libre = fin - timedelta(minutes=30)
        v.rouler(v.libre, 22.0, 70)
        ouvert = v.trajets.pop()
        v.points.pop()                                            # pas encore garée
    elif lu["maintenant"] == "charge":
        quand = fin - timedelta(hours=6)                          # elle arrive à la borne en ayant roulé, pas vidée d'un coup
        while v.bat > 45:
            v.rouler(quand, 25.0, 70)
            quand += timedelta(minutes=45)
        v.libre = fin - timedelta(minutes=30)
        v.charger(v.libre, v.bat + 8, True)
        v.factures = v.factures[:-1]
    if lu["factures"] == "gratuit":
        v.factures = [(a, b, "Travail", k, 0) for a, b, _, k, _ in v.factures]
    f.SUIVI, f.HISTORIQUE = lu["suivi"], lu["historique"]
    f.ecrire(v, fin, neuve=False, papiers=True)
    if not lu["export"]:
        chemins.EXPORT.unlink(missing_ok=True)
    if not lu["factures"]:
        chemins.FACTURES.unlink(missing_ok=True)
    elif lu["factures"] == "etranger":
        chemins.ecrire(chemins.FACTURES, chemins.FACTURES.read_text(encoding="utf-8").replace(";75000;", ";CH-1000;"))
    voiture = lu["voiture"]
    chemins.ecrire(chemins.COLLECTE / "cars.json", json.dumps([{"vin": f.VIN, "label": voiture[0], "brand": voiture[1], "battery_power": voiture[2]}] if voiture else [{"vin": f.VIN}]))
    dernier = json.loads(chemins.RELEVES.read_text(encoding="utf-8").splitlines()[-1])
    if lu["maintenant"]:
        dernier.update({"contact": "StartUp"} if lu["maintenant"] == "roule" else {"branchee": True, "charge": "InProgress", "mode": "Quick", "vitesse_charge": 90, "reste": "PT25M"})
        chemins.ecrire(chemins.RELEVES, chemins.RELEVES.read_text(encoding="utf-8") + json.dumps(dernier) + "\n")
    if lu["abime"]:
        abimer(lu["abime"], fin)
    garde = [t for t in v.trajets if t["debut"] >= fin - timedelta(days=lu["historique"])]
    verite = {"trajets": len(garde), "km": round(sum(t["km"] for t in garde), 1), "points": sum(t["n0"] - t["n1"] for t in garde), "compteur": round(v.km, 1),
              "niveau": int(round(v.bat)), "recharges": v.recharges, "max_km": max((t["km"] for t in garde), default=0)}
    chemins.ecrire(chemins.DONNEES / "verite.json", json.dumps(verite, default=float))
    return verite


if __name__ == "__main__":
    if len(sys.argv) < 2:
        print("\n".join(f"{n:18}{h[0]}" for n, h in HISTOIRES.items()))
    else:
        print(raconter(sys.argv[1]))
