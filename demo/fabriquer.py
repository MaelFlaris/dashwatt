#!/usr/bin/env python3
"""
Une voiture inventée, pour essayer sans compte ou faire tourner les tests. Aucun de ces trajets n'a eu lieu.

    DASHWATT_DONNEES=/tmp/essai python3 demo/fabriquer.py [--jours 300] [--neuve] [--profil route]

--neuve : ce qu'on a juste après avoir relié son compte (ni export, ni factures, ni relevés anciens).
--profil route : un tout autre conducteur (longs trajets, recharge à la maison, aucune facture). Comparer ce que la page dit
aux deux montre les phrases qui ne dépendent pas des données (tests/commentaires.js).
Écrit les mêmes fichiers qu'une vraie voiture : info.db, releves.jsonl, historique Peugeot, export, factures.
"""
import argparse
import json
import sqlite3
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "analyse"))
import chemins             # noqa: E402
import types_depart as depart  # noqa: E402

PARIS = ZoneInfo("Europe/Paris")
VIN = "DEMONSTRATION0208"
SUIVI = 60                 # jours relevés minute par minute ; avant, il n'y a que l'export
HISTORIQUE = 60            # jours de trajets que le constructeur garde
CAPACITE = 44.0


class Voiture:
    def __init__(self, rng, debut):
        self.rng, self.km, self.bat, self.points, self.trajets, self.factures = rng, 12000.0, 88.0, [], [], []
        self.libre = debut

    def temp(self, t):
        saison = -np.cos(2 * np.pi * (t.timetuple().tm_yday - 20) / 365)
        return 13 + 9 * saison + 4 * np.cos(2 * np.pi * (t.hour - 15) / 24)

    def noter(self, t, etat, temp):
        self.points.append((t, round(self.km, 1), int(round(self.bat)), etat, round(temp + float(self.rng.normal(0, .4)), 1)))

    def rouler(self, t, km, v):
        """Un point toutes les 2 min, l'allure variant autour de `v`."""
        t = max(t, self.libre + timedelta(minutes=12))
        temp, jour = self.temp(t), float(self.rng.normal(1.04, .06))
        depart_, n0, km0, reste = t, self.bat, self.km, km
        self.noter(t, "Start", temp)
        while reste > 0:
            u = max(8.0, v * float(self.rng.normal(1, .10 if v > 80 else .35)))
            h = min(2 / 60, reste / u)
            d = u * h
            self.bat -= jour * (depart.A * d + depart.B * h + depart.C * d * u * u + depart.FROID * max(0, 18 - temp) * h)
            self.km, reste, t = self.km + d, reste - d, t + timedelta(hours=h)
            if reste < .05:
                reste = 0
            self.noter(t, "Start", temp)
        self.noter(t + timedelta(minutes=1), "Stop", temp)
        self.libre = t + timedelta(minutes=1)
        self.trajets.append({"debut": depart_, "fin": t, "km": round(self.km - km0, 1), "compteur": round(km0, 1), "n0": int(round(n0)), "n1": int(round(self.bat))})

    def charger(self, t, a, rapide):
        t = max(t, self.libre + timedelta(minutes=3))
        r, de, debut = depart.recharge(), self.bat, t
        lent = float(self.rng.uniform(1.0, 1.7))
        self.noter(t, "charge", self.temp(t))
        while self.bat < a:
            i = min(94, max(0, int(self.bat) - 5))
            vitesse = 1 / ((r["t_min"][i + 1] - r["t_min"][i]) * lent) if rapide else .22
            self.bat = min(a, self.bat + vitesse * 2)
            t += timedelta(minutes=2)
            self.noter(t, "charge", self.temp(t))
        self.libre = t
        if rapide:
            kwh = (a - de) / 100 * CAPACITE / .93
            nom, prix = [("Ionity", .39), ("Electra", .44), ("TotalEnergies", .53)][int(self.rng.integers(3))]
            self.factures.append((debut, t, nom, round(kwh, 2), round(kwh * prix, 2)))


def semaine_ville(rng, jour):
    """(heure, minute, km, allure) : travail à 11 km, courses, sorties le samedi."""
    if jour < 5:
        plan = [(8, int(rng.integers(0, 20)), 11.5, 34), (17, int(rng.integers(20, 50)), 11.9, 30)]
        if rng.random() < .35:
            plan.append((19, 15, float(rng.uniform(2, 4.5)), 28))
        return plan
    if jour == 5 and rng.random() < .55:
        loin, allure = float(rng.uniform(70, 190)), float(rng.choice([75, 95, 108]))
        return [(9, 30, loin, allure), (17, 0, loin, allure)]
    if rng.random() < .6:
        return [(11, 0, float(rng.uniform(3, 18)), 38), (15, 0, float(rng.uniform(3, 18)), 38)]
    return []


def semaine_route(rng, jour):
    """Cinquante kilomètres de voie rapide matin et soir, rien le week-end ou presque."""
    if jour in (0, 1, 3, 4):
        return [(6, int(rng.integers(30, 50)), 51.0, 92), (18, int(rng.integers(0, 40)), 51.6, 84)]
    return [(10, 0, float(rng.uniform(22, 60)), 72)] if rng.random() < .25 else []


PROFILS = {"ville": (semaine_ville, 45, 85), "route": (semaine_route, 62, 80)}      # trajets, seuil et fin de la charge du soir


def vivre(jours, fin, profil="ville"):
    rng = np.random.default_rng(jours)
    semaine, seuil, plein = PROFILS[profil]
    minuit = fin.astimezone(PARIS).replace(hour=0, minute=0, second=0, microsecond=0)
    v = Voiture(rng, (minuit - timedelta(days=jours)).astimezone(timezone.utc))
    for j in range(jours, -1, -1):
        a = lambda h, m=0: (minuit - timedelta(days=j) + timedelta(hours=h, minutes=m)).astimezone(timezone.utc)   # noqa: B023, E731
        plan = [(a(h, m), km, allure) for h, m, km, allure in semaine(rng, (minuit - timedelta(days=j)).weekday())]
        for t, km, allure in plan:
            if max(t, v.libre) > fin - timedelta(hours=3):
                break
            while km > 0:
                portee = (v.bat - 14) / .55 if allure > 60 else (v.bat - 14) / .42
                if portee < min(km, 20):
                    v.charger(v.libre, 80, True)
                    continue
                d = min(km, portee)
                v.rouler(t, d, allure)
                km = km - d if km - d > 1 else 0
        if v.bat < seuil and v.libre < fin - timedelta(hours=10):
            v.charger(max(a(21), v.libre), plein, False)
    return v


def iso(t):
    return t.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def ecrire(v, fin, neuve, papiers=True):
    limite = fin - timedelta(days=2 if neuve else SUIVI)
    suivis = [p for p in v.points if p[0] >= limite] or v.points[-3:]
    chemins.preparer()
    chemins.BASE.unlink(missing_ok=True)
    with sqlite3.connect(chemins.BASE) as c:
        c.execute("CREATE TABLE position (Timestamp DATETIME PRIMARY KEY, VIN TEXT, longitude REAL, latitude REAL, mileage REAL, "
                  "level INTEGER, level_fuel INTEGER, moving BOOLEAN, temperature INTEGER, altitude INTEGER)")
        c.executemany("INSERT OR IGNORE INTO position (Timestamp, VIN, mileage, level, moving, temperature) VALUES (?,?,?,?,?,?)",
                      [(t.strftime("%Y-%m-%d %H:%M:%S+00:00"), VIN, km, n, e == "Start", temp) for t, km, n, e, temp in suivis])
    c.close()
    affiche = lambda n: round(3.4 * n * (.85 + .15 * n / 100))                                                            # noqa: E731
    releves = [{"t": iso(t), "niveau": n, "autonomie": affiche(n), "wh": round(430 * n), "wh_max": 44000, "branchee": e == "charge",
                "charge": "InProgress" if e == "charge" else "Disconnected", "mode": "No", "vitesse_charge": 0, "reste": None, "km": km,
                "temp": temp, "contact": "StartUp" if e == "Start" else "Stop", "tension": 90, "clim": "Disabled"} for t, km, n, e, temp in suivis]
    releves.append({**releves[-1], "t": iso(fin - timedelta(minutes=4)), "branchee": False, "charge": "Disconnected", "contact": "Stop"})
    chemins.ecrire(chemins.RELEVES, "".join(json.dumps(r) + "\n" for r in releves))
    garde = [t for t in v.trajets if t["debut"] >= fin - timedelta(days=HISTORIQUE)]
    chemins.ecrire(chemins.HISTORIQUE, json.dumps([{"id": f"demo-{i}", **t, "debut": iso(t["debut"]), "fin": iso(t["fin"]), "termine": True,
                                                    "a0": affiche(t["n0"]), "a1": affiche(t["n1"])} for i, t in enumerate(garde)]))
    nom, marque, kwh = ("Corsa-e", "Opel", 46) if not papiers else ("e-208", "Peugeot", 46)
    chemins.ecrire(chemins.COLLECTE / "cars.json", json.dumps([{"label": nom, "brand": marque, "battery_power": kwh, "vin": VIN, "vehicle_id": "demo"}]))
    if neuve or not papiers:
        return
    lignes = ["﻿date;heure de départ;heure d'arrivée;durée;adresse de départ;adresse d'arrivée;distance;Kilométrage au compteur (km);"
              "consommation moyenne (l/100km);prix du carburant (EUR/l);coût (EUR);catégorie;"]
    for t in v.trajets:
        if not garde or t["debut"] < garde[0]["debut"]:
            d, f, mn = t["debut"].astimezone(PARIS), t["fin"].astimezone(PARIS), round((t["fin"] - t["debut"]).total_seconds() / 60)
            lignes.append(f"{d:%d/%m/%y};{d:%H:%M};{f:%H:%M};{mn // 60}:{mn % 60:02d};;;{t['km']};{t['compteur'] + t['km']:.1f};;;;;")
    chemins.ecrire(chemins.EXPORT, "\n".join(lignes) + "\n")
    chemins.ecrire(chemins.FACTURES, "date;debut;fin;reseau;lieu;code_postal;energie_kwh;cout_eur\n" + "".join(
        f"{a.astimezone(PARIS):%d/%m/%Y;%H:%M:%S};{b.astimezone(PARIS):%H:%M:%S};{r};;75000;{k};{e}\n" for a, b, r, k, e in v.factures))


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--jours", type=int, default=300)
    p.add_argument("--neuve", action="store_true")
    p.add_argument("--profil", choices=PROFILS, default="ville")
    p.add_argument("--fin", type=lambda x: datetime.strptime(x + " 18", "%Y-%m-%d %H").replace(tzinfo=timezone.utc), help="dernier jour, AAAA-MM-JJ : pour voir une autre saison")
    o = p.parse_args()
    fin = o.fin or datetime.now(timezone.utc).replace(microsecond=0)
    v = vivre(o.jours, fin, o.profil)
    if not v.trajets:
        raise SystemExit("aucun trajet sur cette durée")
    ecrire(v, fin, o.neuve, o.profil == "ville")
    print(f"démonstration : {len(v.trajets)} trajets inventés, {len(v.factures)} recharges rapides")


if __name__ == "__main__":
    main()
