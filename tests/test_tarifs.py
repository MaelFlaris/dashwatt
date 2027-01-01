"""Ce qui n'est plus demandé : le département, le réseau des bornes, le prix. Lieux et voiture inventés."""
import sqlite3

import chemins
import lieux
import pandas as pd
import pytest
import tarifs

BORNES = [[45.0000, 3.0000, "IONITY GMBH"], [45.0100, 3.0000, "Lidl France"], [46.0, 4.0, "Station du village"]]
COMMUNES = [["Ici", "98", 45.0, 3.0, 1, "98001"], ["Ailleurs", "97", 46.0, 4.0, 1, "97001"]]


@pytest.fixture
def base(tmp_path, monkeypatch):
    monkeypatch.setattr(chemins, "BASE", tmp_path / "info.db")

    def remplir(points):
        with sqlite3.connect(chemins.BASE) as c:
            c.execute("CREATE TABLE position (Timestamp DATETIME PRIMARY KEY, latitude REAL, longitude REAL)")
            c.executemany("INSERT INTO position VALUES (?,?,?)", [(f"{pd.Timestamp(t, tz='UTC'):%Y-%m-%d %H:%M:%S}+00:00", la, lo) for t, la, lo in points])
        c.close()
    return remplir


def charge(debut, de, a, lente=False, minutes=30):
    return {"debut": pd.Timestamp(debut, tz="UTC"), "de": de, "a": a, "minutes": minutes, "lente": lente}


def test_le_reseau_se_lit_la_ou_la_voiture_a_charge(base):
    base([("2030-01-01 10:10", 45.0005, 3.0005), ("2030-01-02 10:10", 46.0, 4.0)])
    R = [charge("2030-01-01 10:00", 20, 80), charge("2030-01-02 10:00", 40, 60), charge("2030-01-03 10:00", 50, 60)]
    assert lieux.reseaux(R, tarifs.RESEAUX, BORNES) == {"ionity": 60, None: 30}          # un nom inconnu, puis une recharge sans position
    p = tarifs.estimer(R, bornes=BORNES)
    assert p["source"] == "bornes" and p["reseaux"] == ["Ionity"] and p["v"] == pytest.approx((60 * .52 + 30 * .55) / 90, abs=.001)
    assert p["usage"] == {"v": p["v"], "lent": 0}


def test_le_prix_suit_la_facon_de_recharger(base):
    maison = [charge(f"2030-01-0{n} 20:00", 40, 80, True, 400) for n in range(1, 5)]
    p = tarifs.estimer(maison, bornes=BORNES)
    assert p["source"] == "suppose" and p["usage"] == {"v": tarifs.MAISON, "lent": 100}
    p = tarifs.estimer([*maison, charge("2030-01-06 10:00", 20, 60)], bornes=BORNES)
    assert p["usage"] == {"v": pytest.approx(.8 * .20 + .2 * .55), "lent": 80}


def test_rien_n_est_deduit_de_presque_rien(base):
    assert tarifs.estimer([charge("2030-01-01 20:00", 40, 80, True)], bornes=BORNES)["usage"] is None
    assert tarifs.estimer([], bornes=BORNES) == {"v": tarifs.COURANT, "source": "suppose", "date": tarifs.DATE, "reseaux": [], "usage": None}


def test_le_departement_est_celui_des_journees_pas_des_releves(base):
    base([(f"2030-01-0{n} 08:00", 45.02, 3.01) for n in range(1, 4)] + [(f"2030-01-05 {h:02d}:00", 46 + h / 100, 4.0) for h in range(20)])
    assert lieux.departement(COMMUNES) == "98"


def test_hors_de_france_ou_sans_position(base):
    base([("2030-01-01 08:00", 10.0, 10.0)])
    assert lieux.departement(COMMUNES) is None and lieux.ailleurs()
    p = tarifs.estimer([charge(f"2030-01-0{n} 20:00", 40, 80, True) for n in range(1, 5)], hors_france=True, bornes=BORNES)
    assert p["usage"] is None and p["source"] == "suppose"


def test_position_non_partagee(base, tmp_path, monkeypatch):
    """Le cas de bien des voitures : le constructeur répond 404. Les papiers, s'il y en a, disent le département."""
    monkeypatch.setattr(chemins, "EXPORT", tmp_path / "export.csv")
    monkeypatch.setattr(chemins, "FACTURES", tmp_path / "factures.csv")
    base([("2030-01-01 08:00", None, None)])
    assert lieux.departement(COMMUNES) is None and not lieux.ailleurs()
    chemins.FACTURES.write_text("date;reseau;lieu;code_postal;cout_eur\n01/01/2030;Ionity;Aire;38000;8.00\n02/01/2030;Ionity;Aire;CH-1000;8.00\n")
    assert lieux.departement(COMMUNES) == "38"
    chemins.EXPORT.write_text('01/01/2030;"1 rue Inventée 69001 Ville France";"2 rue Inventée 69002 Ville France"\n02/01/2030;"3 rue Inventée 01000 Ville France"\n')
    assert lieux.departement(COMMUNES) == "69"
