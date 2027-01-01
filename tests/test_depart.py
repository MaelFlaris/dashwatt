"""Du premier jour à la voiture bien connue : la page doit toujours pouvoir s'afficher, et dire ce qui n'est pas mesuré."""
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

import types_depart
from modele import Modele

R = Path(__file__).resolve().parent.parent


def test_valeurs_de_depart_proches_des_chiffres_publies():
    t = types_depart.trajets()
    m = Modele(t[t["temp"] >= 15], tirages=20)
    assert 36 < 100 * m.points_km(110) < 46                 # 189 Wh/km publiés, sur 46,3 kWh : 41 %
    r = types_depart.recharge()
    duree = r["t_min"][r["niveaux"].index(80)] - r["t_min"][r["niveaux"].index(10)]
    assert duree == pytest.approx(28, abs=.1)


@pytest.mark.parametrize("jours,options,attendu", [(4, ["--neuve"], {"vitesse": True, "charge": True}), (45, ["--neuve"], {"charge": True}),
                                                   (330, ["--fin", "2026-12-30"], {"route": False, "charge": False, "lenteur": False})])
def test_calcul_entier(tmp_path, jours, options, attendu):
    env = {**os.environ, "DASHWATT_DONNEES": str(tmp_path), "PYTHONPATH": os.pathsep.join(str(R / d) for d in ("analyse", "calcul", "cartes"))}
    subprocess.run([sys.executable, R / "demo/fabriquer.py", "--jours", str(jours), *options], env=env, check=True)
    p = subprocess.run([sys.executable, R / "calcul/generer.py"], env=env, capture_output=True, text=True)
    assert p.returncode == 0, p.stderr[-800:]
    texte = (tmp_path / "page" / "donnees.json").read_text()
    d = json.loads(texte)
    assert {k: d["provisoire"][k] for k in attendu} == attendu
    assert "DEMONSTRATION" not in texte and not [c for c in d["controles"] if "manque" in c["titre"]]
    assert (d["factures"] is None) == ("--neuve" in options)
    assert d["prix"]["source"] == ("suppose" if "--neuve" in options else "france")        # personne n'a choisi 0,50 € : la page ne doit pas le prétendre


def test_assez_de_trajets_par_temps_chaud(tmp_path):
    """Le jour où les mesures remplacent les valeurs publiées : la page doit encore s'écrire, et la précision paraître."""
    env = {**os.environ, "DASHWATT_DONNEES": str(tmp_path), "PYTHONPATH": os.pathsep.join(str(R / d) for d in ("analyse", "calcul", "cartes"))}
    subprocess.run([sys.executable, R / "demo/fabriquer.py", "--fin", "2026-08-31"], env=env, check=True)
    p = subprocess.run([sys.executable, R / "calcul/generer.py"], env=env, capture_output=True, text=True)
    assert p.returncode == 0, p.stderr[-800:]
    d = json.loads((tmp_path / "page" / "donnees.json").read_text())
    assert d["provisoire"]["vitesse"] is False and d["vitesse"]["controle"]["n"] > 0


@pytest.mark.parametrize("profil,nom,kwh", [("ville", "e-208", 46), ("route", "Corsa-e", 46)])
def test_la_page_parle_de_la_bonne_voiture(tmp_path, profil, nom, kwh):
    env = {**os.environ, "DASHWATT_DONNEES": str(tmp_path), "PYTHONPATH": os.pathsep.join(str(R / d) for d in ("analyse", "calcul", "cartes"))}
    subprocess.run([sys.executable, R / "demo/fabriquer.py", "--jours", "70", "--profil", profil], env=env, check=True)
    assert subprocess.run([sys.executable, R / "calcul/generer.py"], env=env).returncode == 0
    d = json.loads((tmp_path / "page" / "donnees.json").read_text())
    assert d["voiture"]["nom"] == nom and d["capacites_supposees"][1] == kwh
    assert d["vitesse"]["controle"] is None                       # trop tôt pour annoncer une précision


def test_sans_trajet_on_attend(tmp_path):
    env = {**os.environ, "DASHWATT_DONNEES": str(tmp_path)}
    p = subprocess.run([sys.executable, R / "calcul/generer.py"], env=env, capture_output=True, text=True)
    assert p.returncode == 0 and not (tmp_path / "page" / "donnees.json").exists()


def test_les_valeurs_publiees_se_mettent_a_l_echelle_de_la_voiture():
    t = types_depart.trajets()
    assert types_depart.ajustement(t.iloc[:5], 92) == (.5, False)              # batterie double : moitié moins de % par km
    k, cale = types_depart.ajustement(t.assign(points=t["points"] * .6), 46)
    assert cale and k == pytest.approx(.6, abs=.05)


def test_la_fin_de_recharge_jamais_mesuree_ralentit_quand_meme():
    import voyage
    r = types_depart.recharge()
    n = [x for x in r["niveaux"] if 15 <= x <= 81]
    c = voyage.CourbeCharge([{"de": 15, "a": 81, "suivie": True, "niveaux": n, "t_min": [1.3 * r["t_min"][r["niveaux"].index(x)] for x in n]}])
    assert c.mesure[1] <= 81 and c.minutes(80, 100) > .6 * c.minutes(20, 80)
