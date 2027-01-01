"""Trente conducteurs inventés : pour chacun, la page s'écrit, et ses totaux sont ceux de la voiture inventée (`verite.json`)."""
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

import histoires

R = Path(__file__).resolve().parent.parent
SANS_TRAJET = {"jamaisroule", "sansroulerhiver"}                  # rien depuis 60 jours : la page attend, et le dit


@pytest.fixture(scope="session")
def calculee(tmp_path_factory):
    faites = {}

    def faire(nom):
        if nom not in faites:
            d = tmp_path_factory.mktemp(nom)
            env = {**os.environ, "DASHWATT_DONNEES": str(d), "PYTHONPATH": os.pathsep.join(str(R / x) for x in ("analyse", "calcul", "cartes"))}
            subprocess.run([sys.executable, R / "tests/histoires.py", nom], env=env, check=True, capture_output=True)
            p = subprocess.run([sys.executable, R / "calcul/generer.py"], env=env, capture_output=True, text=True)
            assert p.returncode == 0, p.stderr[-900:]
            assert "indisponible" not in p.stderr, p.stderr[-900:]
            f = d / "page" / "donnees.json"
            faites[nom] = json.loads((d / "verite.json").read_text()), json.loads(f.read_text()) if f.exists() else None
        return faites[nom]
    return faire


@pytest.mark.parametrize("nom", histoires.HISTOIRES)
def test_histoire(calculee, nom):
    vrai, d = calculee(nom)
    if nom in SANS_TRAJET:
        assert d is None and vrai["trajets"] == 0
        return
    b = d["bilan"]
    tolere = {"enroute": 1, "livreur": 25}.get(nom, 1)            # le trajet en cours ; les sauts de puce de moins de 500 m, écartés ; celui pendant lequel le suivi commence
    assert abs(b["trajets"] - vrai["trajets"]) <= tolere
    assert b["km"] == pytest.approx(vrai["km"], rel=.02, abs=1.5)
    assert abs(d["etat"]["niveau"] - vrai["niveau"]) <= 1 and d["etat"]["compteur"] == pytest.approx(vrai["compteur"], abs=1)
    if d["calcul"]["mixte"] and vrai["km"] > 50:
        assert d["calcul"]["mixte"][0] == pytest.approx(100 * vrai["points"] / vrai["km"], rel=.06)
    for c, bas, haut in [x for x in (d["calcul"]["mixte"], d["calcul"]["recent"]) if x]:
        assert 0 < bas <= c <= haut < 150
    for x in d["journal"]:
        assert 0 <= x[3] <= x[2] <= 100 or nom == "bizarre", x


def test_aucune_annotation_trompeuse(calculee):
    """Chaque ligne : une phrase fausse réellement lue sur la page d'un de ces conducteurs."""
    d = lambda nom: calculee(nom)[1]
    assert d("pics")["aout"] is None                                                   # « 2 983 km en un jour » : arrivée jamais relevée
    assert d("etranger")["prix"]["source"] == "factures" and d("gratuit")["prix"]["v"] == 0       # « vous avez payé 0,50 € »
    assert d("rare")["prix"]["source"] == "suppose"
    assert d("autoroute")["tenir"] is None                                             # « 7 jours sans recharger »
    assert all((d(n)["semaine"] or {}).get("part") is None for n in ("autoroute", "campagne"))        # « le lundi, 100 % » : le vendredi aussi
    assert d("vieille")["soin"]["temps"][2] > 5                                        # « 0 % au-dessus de 80 », garée pleine chaque nuit
    assert d("arrete6mois")["etat"]["repos"] > 30                                      # « vos 30 derniers jours »
    for nom in ("gourmande", "sobre", "grossebatterie", "petitebatterie"):
        x = d(nom)
        h, moyenne = x["voyage"]["hiver"], 100 * x["bilan"]["points"] / x["bilan"]["km"]
        assert h is None or h["publie"] and 1 < h["facteur"] < 1.5, nom                  # « −32 % de consommation en hiver »
        c = {q["v"]: q["c"] for q in x["vitesse"]["courbe"]}
        assert c[50] * .7 < moyenne < c[120] * 1.3, nom                                # courbe d'une autre voiture
