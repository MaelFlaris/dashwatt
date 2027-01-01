"""Recherche de bornes : tri des stations et fraîcheur de l'état."""
import json
import sys
from pathlib import Path

import pandas as pd
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "cartes"))
import bornes_direct as bd  # noqa: E402

def prets(*x):
    return bd.rapides(fixe(*x))


MAINTENANT = pd.Timestamp("2025-12-27T12:00:00Z")


def fixe(*lignes):
    base = dict(id_station_itinerance="S1", puissance_nominale=150, prise_type_combo_ccs="true", nom_enseigne="Test", nom_operateur=None,
                nom_station=None, adresse_station="1 rue", condition_acces="Accès libre", consolidated_latitude=43.6, consolidated_longitude=3.9)
    return pd.DataFrame([{**base, "id_pdc_itinerance": f"P{i}", **x} for i, x in enumerate(lignes)])


def etat(*lignes):
    return pd.DataFrame(lignes, columns=["id_pdc_itinerance", "etat_pdc", "occupation_pdc", "horodatage"])


VIDE = etat(["X", "en_service", "libre", "2025-12-27T11:00:00Z"])


def test_places_et_age():
    e = etat(["P0", "en_service", "libre", "2025-12-27T11:50:00+00:00"], ["P1", "en_service", "occupe", "2025-12-27T12:00:00.123+01:00"],
             ["P2", "hors_service", "inconnu", "2025-12-27T11:00:00Z"])
    s, = bd.stations(prets({}, {}, {}), e, MAINTENANT)
    assert s[5:10] == [3, 1, 1, 1, 10]


def test_etat_trop_vieux_inconnu():
    s, = bd.stations(prets({}), etat(["P0", "en_service", "libre", "2025-12-26T11:00:00Z"]), MAINTENANT)
    assert s[6:10] == [0, 0, 0, None]


def test_lentes_et_autres_prises_ecartees():
    assert bd.stations(bd.rapides(fixe({"puissance_nominale": 22}, {"prise_type_combo_ccs": "false"})), VIDE, MAINTENANT) == []


def test_watts_convertis_et_doublons():
    f = fixe({"puissance_nominale": 150000}, {"id_pdc_itinerance": "P0"})
    s, = bd.stations(bd.rapides(f), VIDE, MAINTENANT)
    assert (s[4], s[5]) == (150, 1)


def test_reserve():
    s, = bd.stations(prets({"condition_acces": "Accès réservé"}), VIDE, MAINTENANT)
    assert s[10] == 1


@pytest.mark.parametrize("contenu,h", [('{"etat":{"etat":"charge","niveau":80}}', .25), ('{"etat":{"etat":"garee","niveau":30}}', .25),
                                       ('{"etat":{"etat":"garee","niveau":80}}', 1), ("cassé", 1)])
def test_cadence(tmp_path, monkeypatch, contenu, h):
    (tmp_path / "donnees.json").write_text(contenu)
    monkeypatch.setattr(bd, "PAGE", tmp_path)
    assert bd.attente() == h


def reseau(autoroute):
    import numpy as np
    from pyproj import Transformer
    x, y = Transformer.from_crs(4326, 2154, always_xy=True).transform(3.9, 43.6)
    return {"xy": np.array([[x + 100, y], [x + 2000, y]]), "arete": np.array([7, 8]), "km": np.array([1.5, 0.2]), "autoroute": np.array(autoroute)}


def test_borne_de_ville_jamais_sur_l_autoroute():
    s, = bd.accrocher([[43.6, 3.9, "Hôtel", "rue"]], reseau([True, False]))
    assert (s[4], s[7]) == (8, 0)


def test_aire_sur_l_autoroute():
    s, = bd.accrocher([[43.6, 3.9, "Aire de Test", "A9"]], reseau([True, False]))
    assert s[4:7] == [7, 15, 1]


def test_contraction_du_reseau():
    import routes
    G = routes.contracter([(0, 1, 1, .1, "a"), (2, 1, 2, .2, "b"), (2, 3, 1, .1, "c"), (2, 4, 1, .1, "d")])
    long, = [g for g in G if g[2] == 3]
    assert {long[0], long[1]} == {0, 2} and len(G) == 3


@pytest.mark.parametrize("taille", [10, 5_000_000])
def test_telechargement_de_taille_anormale(tmp_path, monkeypatch, taille):
    import io
    f = tmp_path / "x.csv"
    f.write_text("ancien")
    monkeypatch.setattr(bd.urllib.request, "urlopen", lambda *a, **k: io.BytesIO(b"x" * taille))
    with pytest.raises(ValueError):
        bd.telecharger(1, f, 1000, 2_000_000)
    assert f.read_text() == "ancien" and len(list(tmp_path.iterdir())) == 1


def axe_est_ouest():
    """Une autoroute qui va vers l'est, trois points."""
    import numpy as np
    from pyproj import Transformer
    x, y = Transformer.from_crs(4326, 2154, always_xy=True).transform(3.9, 43.6)
    return {"xy": np.array([[x - 150, y], [x, y], [x + 150, y], [x, y + 5000]]), "arete": np.array([7, 7, 7, 8]), "km": np.array([0, .15, .3, 0]), "autoroute": np.array([True] * 3 + [False])}


@pytest.mark.parametrize("dlat,nom,attendu", [(-.001, "Aire de Test", 1), (.001, "Aire de Test", 2), (.0001, "Aire de Test", 3),
                                              (-.001, "Aire de Test Sud", 1), (-.001, "Aire de Test Nord", 3)])
def test_cote_de_l_autoroute(dlat, nom, attendu):
    s, = bd.accrocher([[43.6 + dlat, 3.9, nom, "A9"]], axe_est_ouest())
    assert s[7] == attendu


def test_nom_lisible():
    d = pd.DataFrame({"nom_enseigne": ["404", "Lidl France", None, "SYDEV (FR*S85)", "FR*Y55"], "nom_operateur": ["Reveo", "x", "GF61", "y", None],
                      "nom_station": ["a", "b", "Aire du Larzac", "c", "12"]})
    assert bd.noms(d).tolist() == ["Reveo", "Lidl France", "Aire du Larzac", "SYDEV", "Borne"]


def fiche(nom="Zunder", kw=400, n=8, libres=0, pris=0, hs=0, age=None, lat=44.0):
    return [lat, 3.0, nom, "rue", kw, n, libres, pris, hs, age, 0]


def test_station_declaree_deux_fois():
    s, = bd.fusionner([fiche(libres=1, pris=1, age=280), fiche(libres=6, pris=1, age=29)])
    assert s[5:10] == [8, 6, 1, 0, 29]
    s, = bd.fusionner([fiche("SYDELA", 100, 2), fiche("Ouest Charge", 100, 2, 2, age=5)])      # deux exploitants, même matériel
    assert s[2] == "Ouest Charge" and s[6] == 2


def test_station_eclatee_en_fiches_d_une_borne():
    s, = bd.fusionner([fiche(n=1, libres=1, age=5), fiche(n=1, pris=1, age=9), fiche(n=1, hs=1)])
    assert s[5:10] == [3, 1, 1, 1, 9] and len(s) == 11


def test_stations_differentes_gardees():
    assert len(bd.fusionner([fiche(), fiche(lat=44.1), fiche(kw=60), fiche("Tesla", 250, 12), fiche("Lidl", 50, 1), fiche("Tesla", 50, 1)])) == 6


def test_identite_stable_quand_l_etat_change():
    """La page ne retélécharge la liste que si une station change, pas quand l'autre fiche donne des nouvelles."""
    a, = bd.fusionner([fiche("Zunder Nord", 400, 8, 2, age=5), fiche("Zunder", 400, 7, 3, age=9)])
    b, = bd.fusionner([fiche("Zunder Nord", 400, 8, 2, age=9), fiche("Zunder", 400, 7, 3, age=5)])
    assert a[:6] == b[:6] and (a[6], b[6]) == (2, 3)


def test_fiches_fantomes():
    C = [["Millau", "12", 44.0, 3.0], ["Vizille", "38", 45.3, 5.6], ["Combourg", "35", 48.4, -1.7], ["Béziers", "34", 43.3, 3.2]]
    f = lambda adresse, **k: (lambda s: [*s[:3], adresse, *s[4:]])(fiche(**k))
    L = [fiche("IONITY GmbH Causse", 350, 7, 4, age=1), f("Aire, 38220 Vizille", nom="IONITY GMBH", kw=350, n=1),       # doublon muet
         f("Aire, 38220 Vizille", nom="Autre", n=4), f("ZA, 12100 Millau", nom="Autre", n=4),                             # adresse d'ailleurs ; juste
         f("Bd X, 34270 Combourg", nom="Z", n=2, lat=48.4), f("24124 Chem. des Matelots", nom="P", n=2, age=3),           # code mal tapé ; elle répond
         fiche("Lidl", 50, 1), f("4280 Hannut", nom="B", n=2)]                                                            # seule ; étranger
    L[4][1] = -1.7
    assert bd.fantomes(L, C) == {1, 2}


def test_etat_des_places_rattache_a_la_liste():
    a, b = [fiche() + [1, 2, 3, 0]], [fiche(libres=3, age=5) + [1, 2, 3, 0]]
    assert bd.places(a, "x")[0] == bd.places(b, "x")[0] != bd.places([fiche(lat=45.0) + [1, 2, 3, 0]], "x")[0]
    assert bd.places(b, "x")[1]["libres"] == [3]


def test_villes_en_colonnes():
    v = bd.villes([["Paris", "75", 48.857, 2.352, 40, "75056"], ["Ambérieu", "01", 45.96, 5.35, 250, "01004"]])
    assert v["nom"] == "Ambérieu\nParis" and v["lat"] == [45960, 2897] and v["p"] == [4, 0]


def test_codes_postaux_replies():
    assert bd.codes_postaux(["34172", "12063", "x"], {"34172": "34000, 34001, 34002, 34070", "12063": "12230"}) == "34000-34002,34070\n12230\n"


def test_aire_pres_d_un_echangeur_ou_en_ville():
    """Le Bosc (sortie 54) et le Caylar étaient écartés comme « autre chaussée »."""
    r = axe_est_ouest(); ici = r["xy"][1:2]
    c = lambda nom, s=None: bd.accrocher([[43.599, 3.9, nom, "A9"]], r, s)[0][7:8]
    assert c("Aire de Test", ici) == [3] and c("Aire de Test Sud", ici) == [1] and c("Aire de Test") == [1]
    assert c("Aire du Larzac") == [4]
    assert c("Tesla Zae la Méridienne Sortie 54") != [1]


def test_acces_en_montagne(monkeypatch):
    import altitudes
    np, faux = __import__("numpy"), iter([1800., 600.])        # la borne, puis la route
    monkeypatch.setattr(altitudes, "altitudes", lambda la, lo: np.full(len(la), next(faux)))
    s, = bd.hauteurs([[43.6, 3.9, "Station", "rue", 8, 2, 70, 0]], reseau([True, False]))
    assert s[6] == 171 and s[8] == 1800                 # 1 200 m à gravir : 17 km au moins, pas 7


def test_communes_fusionnees_gardent_leur_nom():
    """La source nomme 93066 « Pierrefitte-sur-Seine » : 150 000 habitants introuvables sous leur vrai nom."""
    v = json.loads((bd.SITE / "villes.json").read_text(encoding="utf-8"))
    noms = dict(zip(v["insee"].split("\n"), v["nom"].split("\n")))
    assert {k: noms[k] for k in bd.NOMS} == bd.NOMS
