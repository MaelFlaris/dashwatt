"""Croisements : chaque test fixe une règle de lecture, pas une valeur du jour."""
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

RACINE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RACINE / "analyse"))
import croisements as cr      # noqa: E402


def trajets(lignes):
    """lignes : (heure de départ, durée h, compteur, km, n0, n1)"""
    t = pd.DataFrame(lignes, columns=["depart", "h", "compteur", "km", "n0", "n1"])
    t["debut"] = pd.Timestamp("2025-11-01", tz="UTC") + pd.to_timedelta(t["depart"], unit="h")
    t["fin"] = t["debut"] + pd.to_timedelta(t["h"], unit="h")
    t["points"], t["v"] = t["n0"] - t["n1"], t["km"] / t["h"]
    return t


def test_recharge_deduite_entre_deux_trajets():
    t = trajets([(0, 1, 100, 40, 50, 30), (5, 1, 140, 40, 85, 65), (9, 1, 180, 10, 66, 60)])
    r = cr.recharges(t, [])
    assert [(x["de"], x["a"], x["minutes"]) for x in r] == [(30, 85, None)]     # +1 n'en est pas une


def test_recharge_suivie_garde_les_niveaux_des_trajets_et_la_duree_relevee():
    t = trajets([(0, 1, 100, 40, 50, 30), (5, 1, 140, 40, 85, 65)])
    suivie = {"debut": t.fin[0] + pd.Timedelta(minutes=12), "de": 40, "a": 85, "minutes": 20.0, "suivie": True}
    (x,) = cr.recharges(t, [suivie])
    assert (x["de"], x["a"], x["minutes"], x["releve"]) == (30, 85, 20.0, [40, 85])


def test_pas_de_distance_entre_recharges_a_travers_un_trou():
    t = trajets([(0, 1, 100, 40, 50, 30), (5, 1, 140, 40, 85, 65), (30, 1, 900, 40, 60, 40), (40, 1, 940, 9, 80, 78)])
    a, b = cr.recharges(t, [])
    assert b["km"] is None


def test_perte_garee_nette_de_l_arrondi():
    """+1 puis -1 : oscillation du capteur, pas une perte."""
    lignes, n = [], 60
    for i in range(60):
        lignes.append((24 * i, 1, 10 * i, 10, n, n))
        n += 1 if i % 2 else -1
    assert cr.perte_garee(trajets(lignes))["par_jour"] == pytest.approx(0, abs=.03)


def test_voyage_facture_encadre_la_verite():
    """1 000 km à 17 kWh aux 100 km aux bornes : la fourchette doit la contenir."""
    h = lambda j, x=12: pd.Timestamp("2025-08-20") + pd.Timedelta(days=j, hours=x - 12)
    f = pd.DataFrame({"debut": [h(j) for j in range(6)], "fin": [h(j, 12.5) for j in range(6)],
                      "energie_kwh": [30.0] + [34.0] * 5, "cout_eur": [15.0] + [17.0] * 5, "minutes": 30.0})
    ex = pd.DataFrame({"debut": [h(j, 9) for j in range(6)], "duree_h": 2.0, "compteur": [1000 + 200 * j for j in range(6)]})
    pos = pd.DataFrame({"t": [h(5, 13).tz_localize("Europe/Paris").tz_convert("UTC")], "km": [2000.0], "niveau": [80]})
    v = cr.voyage_facture(f, ex, pos)
    assert v["km"] == 1000 and v["n"] == 5 and v["kwh"] == 170
    assert v["kwh_100"][0] < 17 < v["kwh_100"][1]


def test_meteo_absente_sans_erreur(tmp_path):
    t = cr.avec_meteo(trajets([(0, 1, 100, 40, 50, 30)]), tmp_path / "rien.csv")
    assert np.isnan(t.air[0]) and cr.journal(t)[0][-1] is None


def test_journal_sans_heure_ni_consommation_sur_un_petit_trajet():
    t = trajets([(0, .1, 100, 3, 50, 48), (5, 1, 103, 40, 48, 28)])
    t["air"] = 9.6
    long, court = cr.journal(t)
    assert court[5] is None and long[5] == 50 and long[6] == 10
    assert ":" not in json.dumps([long, court])


def test_calendrier_ne_donne_pas_zero_dans_un_trou():
    d = pd.DataFrame({"debut": pd.to_datetime(["2025-09-01 08:00", "2025-09-05 08:00"]), "km": [10.0, 20.0]})
    trou = [{"du": pd.Timestamp("2025-09-02 10:00"), "au": pd.Timestamp("2025-09-03 09:00")}]
    c = cr.calendrier(d, pd.Timestamp("2025-09-06"), trou)
    assert c["km"] == [10, 0, 0, 0, 20, 0] and c["inconnu"] == [1, 2]


def test_voiture_hors_zone_sans_meteo_locale(tmp_path):
    """4,5 °C au capteur, 12 °C dans le département. La voiture était ailleurs."""
    f = tmp_path / "m.csv"
    heures = pd.date_range("2025-11-01", periods=24 * 12, freq="h", tz="UTC")
    pd.DataFrame({"t": heures, "temp": 12.0}).to_csv(f, sep=";", index=False)
    t = trajets([(0, .2, 100, 4, 90, 88), (2, 2, 104, 150, 88, 20), (9, .2, 254, 4, 48, 46), (90, .2, 258, 4, 46, 44)])
    pos = pd.DataFrame({"t": [t.debut[2] + pd.Timedelta(minutes=5)], "temp": [4.5]})
    r = cr.avec_meteo(t, f, pos)
    assert r.air[0] == 12 and np.isnan(r.air[1]) and r.air[2] == 4.5 and np.isnan(r.air[3])


def test_cout_du_depart_a_froid_retrouve():
    rng = np.random.default_rng(3)
    n, km, air = 300, None, rng.uniform(2, 28, 300)
    km = rng.uniform(1, 15, n)
    t = trajets([(8 * i, k / 30, 100 + 20 * i, k, 0, 0) for i, k in enumerate(km)])
    t["air"], t["points"] = air, np.floor(rng.uniform(0, 1, n) + .4 * km + .06 * np.clip(18 - air, 0, None))
    d = cr.cout_depart(t)
    assert d["bas"] < 13 * .06 < d["haut"] and d["points"] == pytest.approx(.78, abs=.25)


def test_retro_test_n_utilise_que_le_passe():
    """Un trajet futur très gourmand ne doit rien changer aux prévisions d'avant."""
    base = [(12 * i, .5, 100 + 30 * i, 25, 60, 50) for i in range(60)]
    a = cr.retro_test(trajets(base))
    b = cr.retro_test(trajets(base + [(12 * 60, .5, 5000, 25, 90, 10)]))
    assert b["trajets"][:a["n"]] == a["trajets"] and a["haut"] == pytest.approx(1)


def _recharge(debut, de, a):
    return {"debut": pd.Timestamp(debut, tz="Europe/Paris").tz_convert("UTC"), "de": de, "a": a, "suivie": True}


def test_capacite_encadre_la_verite_et_ignore_les_autres_factures():
    """43 kWh utiles, 7 % de pertes, 70 points ajoutés ; et une facture sans relevé."""
    kwh = 43 * .70 / .93
    f = pd.DataFrame({"debut": pd.to_datetime(["2025-09-10 12:00", "2025-08-20 12:00"]), "energie_kwh": [kwh, 30.0], "rapide": True})
    c = cr.capacite(f, [_recharge("2025-09-10 12:02", 10, 80)])
    assert c["n"] == 1 and c["bas"] < 43 < c["haut"] and c["haut"] - c["bas"] < 5


def test_capacite_ecarte_une_recharge_suivie_en_retard(monkeypatch):
    debut = pd.Timestamp("2025-10-10 10:00", tz="UTC")
    tard, bonne = {"debut": debut, "de": 35, "a": 75}, {"debut": debut + pd.Timedelta(hours=5), "de": 22, "a": 82}
    monkeypatch.setattr(cr, "recharges", lambda t, r: [
        {"debut": debut, "de": 22, "a": 75, "releve": [35, 75]}, {"debut": debut, "de": 21, "a": 82, "releve": [22, 82]},
        {"debut": debut, "de": 10, "a": 90}])
    assert cr.entieres(None, [tard, bonne]) == [bonne]


def test_capacite_absente_sans_facture_appariee():
    f = pd.DataFrame({"debut": pd.to_datetime(["2025-08-20 12:00"]), "energie_kwh": [30.0], "rapide": True})
    assert cr.capacite(f, [_recharge("2025-09-10 12:02", 10, 80)]) is None


def test_factures_contradictoires_signalees():
    f = pd.DataFrame({"debut": pd.to_datetime(["2025-09-10 12:00", "2025-09-11 12:00"]), "energie_kwh": [32.4, 24.0], "rapide": True})
    c = cr.capacite(f, [_recharge("2025-09-10 12:02", 10, 80), _recharge("2025-09-11 12:02", 10, 80)])
    assert not c["coherent"]


def _journees(points, km=10):
    d = pd.date_range("2025-09-01 08:00", periods=len(points), freq="D", tz="UTC")
    return pd.DataFrame({"debut": d, "km": km, "points": np.asarray(points, float)})


def test_tenir_compte_les_jours_sans_rouler_mais_ni_les_longs_ni_les_trous():
    t = _journees([5] * 60)
    t.loc[30, ["km", "points"]] = [300, 90]
    t = t.drop(index=[40, 50]).reset_index(drop=True)          # 40 : compteur muet ; 50 : garée
    trou = [{"du": pd.Timestamp("2025-10-11"), "au": pd.Timestamp("2025-10-11"), "km": 100}]
    b = cr.jours_ordinaires(t, trou)
    assert len(b) == 60 - 2 - 1 - 1 and b.max() == 5 and (b == 0).sum() == 1
    r = cr.tenir(t, trou)
    assert r["points"] == [5, 10, 15, 20, 25, 30, 35] and r["tenu"] == 100


def test_tenir_se_tait_sans_recul_ou_si_l_usage_derive():
    assert cr.tenir(_journees([5] * 30)) is None
    assert cr.tenir(_journees(np.arange(80))) is None


def test_etat_ignore_un_dernier_releve_incomplet(tmp_path):
    import json
    bon = {"t": "2025-12-27T10:00:00Z", "niveau": 40, "km": 100.0, "autonomie": 80, "contact": "Stop"}
    f = tmp_path / "r.jsonl"
    f.write_text("\n".join(json.dumps(x, separators=(",", ":")) for x in (
        bon, {**bon, "niveau": None}, {**bon, "km": None})) + "\n")
    e = cr.etat(f, _journees([5] * 20))
    assert e["niveau"] == 40 and e["compteur"] == 100 and e["etat"] == "garee"


def _repetes(froid, doux, n=30):
    d = pd.date_range("2025-09-01 08:00", periods=2 * n, freq="D", tz="UTC")
    return pd.DataFrame({"debut": d, "km": np.linspace(2.2, 2.5, 2 * n), "h": .1,
                         "air": [22.0] * n + [5.0] * n, "points": [doux] * n + [froid] * n}).astype({"points": float})


def test_trajet_repete_retrouve_l_ecart_et_ignore_les_autres_longueurs():
    t = _repetes(2, 1)
    autres = t.iloc[::3].assign(km=12.0, points=30.0)
    r = cr.trajet_repete(pd.concat([t, autres]).sort_values("debut").reset_index(drop=True))
    assert r["n"] == 60 and 2.2 <= r["km"] <= 2.5 and abs(r["rapport"] - 2) < 1e-9
    assert [g["n"] for g in r["groupes"]] == [30, 30]


def test_trajet_repete_se_tait_sans_temps_froid():
    t = _repetes(2, 1)
    assert cr.trajet_repete(t.assign(air=22.0)) is None


def test_les_comptes_voient_une_recharge_oubliee():
    import controles
    d = pd.date_range("2025-09-01 08:00", periods=4, freq="D", tz="UTC")
    t = pd.DataFrame({"debut": d, "km": 100.0, "compteur": [0.0, 100, 200, 300], "points": 10.0,
                      "n0": [90.0, 80, 69, 95], "n1": [80.0, 70, 59, 85]})
    liste = [{"debut": d[2] + pd.Timedelta(hours=5), "de": 59, "a": 95}]
    en_cours = {"debut": d[3] + pd.Timedelta(hours=5), "de": 85, "a": 99}      # pas encore repartie
    assert cr.comptes(t, [*liste, en_cours], [])["ecart_bat"] == 0
    c = cr.comptes(t, liste, [])
    assert c["ecart_bat"] == 0 and c["ecart_km"] == 0 and c["arret"] == 1 and controles.comptes(c) == []
    assert controles.comptes(cr.comptes(t, [], []))[0]["gravite"] == "action"
    assert controles.comptes(cr.comptes(t.drop(index=1).reset_index(drop=True), liste, []))      # trajet perdu


def _annee(rng, dimanche):
    """52 semaines : 15 km par jour, et des dimanches longs une fois sur deux si demandé."""
    km = [float(rng.random() < (.5 if dimanche and j % 7 == 6 else .1)) * 80 or 15.0 for j in range(364)]
    return {"debut": "2025-12-29", "km": km, "inconnu": []}                 # un lundi


def test_semaine_designe_le_jour_qui_se_detache():
    s = cr.semaine(_annee(np.random.default_rng(3), True))
    assert s["part"] == 6 and len(s["jours"]) == 7


def test_semaine_ne_designe_rien_par_hasard():
    faux = [cr.semaine(_annee(np.random.default_rng(i), False), tirages=200)["part"] for i in range(20)]
    assert sum(p is not None for p in faux) <= 2


def test_semaine_ecarte_les_jours_inconnus():
    c = _annee(np.random.default_rng(3), True)
    c["km"][14], c["inconnu"] = 0, [14]                                     # un lundi inconnu
    s = cr.semaine(c)
    assert s["jours"][0]["n"] == 50 and s["jours"][0]["zero"] == 0          # le premier lundi aussi
    assert cr.semaine({"debut": "2025-12-01", "km": [10] * 30, "inconnu": []}) is None


def test_reste_annonce_seulement_sur_prise_lente_et_connu():
    lente = {"charge": "InProgress", "mode": "Slow", "vitesse_charge": 42, "reste": "PT5H10M"}
    assert cr.reste_annonce(lente) == 310
    for faux in ({"mode": "Quick"}, {"reste": "PT0S"}, {"reste": None}, {"reste": "?"}, {"vitesse_charge": None}, {"charge": "Finished"}):
        assert cr.reste_annonce(lente | faux) is None


def test_soin_ecarte_les_arrets_avec_recharge():
    d = pd.date_range("2025-09-01 08:00", periods=30, freq="D", tz="UTC")
    t = pd.DataFrame({"debut": d, "fin": d + pd.Timedelta(hours=1), "km": 10.0, "compteur": 1000 + 10.0 * np.arange(30),
                      "n0": [90, 84] + [50] * 28, "n1": [84, 50] + [50] * 28})
    s = cr.soin(t, [{"a": 85}, {"a": 80}])
    assert s["arrets"] == {"n": 29, "bas": 0, "haut": 1} and s["recharges"] == {"n": 2, "haut": 1}
    assert abs(sum(s["temps"]) - 100) < .2 and s["temps"][2] > 3
    t.loc[10:, ["n0", "n1"]] = 70                     # rechargée pendant l'arrêt du 10e jour
    assert cr.soin(t, [{"a": 70}])["arrets"]["n"] == 28


def test_vrais_voyages_separe_les_pauses_des_voyages():
    d = pd.to_datetime(["2025-05-01 08:00", "2025-05-01 10:00", "2025-05-02 09:00", "2025-05-03 09:00"])
    e = pd.DataFrame({"debut": d, "duree_h": [1.5, 1.5, 2.0, 10.0], "km": [150, 140, 200, 300]})
    vide = pd.DataFrame({"debut": pd.to_datetime([], utc=True), "fin": pd.to_datetime([], utc=True), "km": []})
    x = cr.vrais_voyages(e, vide, lambda km, v, froid: 200)
    # le 2 mai est trop court, le 3 roule à 30 km/h : date fausse
    assert [(round(v["km"]), v["arrets"], round(v["minutes"])) for v in x["voyages"]] == [(290, 1, 210)]


def test_km_par_point_ne_saute_pas_avec_l_arrondi():
    import json
    r = lambda m, n, a: json.dumps({"t": f"2025-12-27T15:{m:02d}:00Z", "niveau": n, "autonomie": a})
    L = [r(0, 50, 200), r(40, 13, 24), r(43, 13, 26), r(46, 15, 30), r(49, 17, 34), r(50, 17, 36)]   # le premier est trop ancien
    assert abs(cr.km_par_point(L) - 2.0) < .1
    assert cr.km_par_point([r(0, 3, 6)]) is None


def test_attente_contact_mis():
    def r(m, wh, km=10.0, niveau=50, **k):
        return json.dumps({"t": f"2025-01-01T10:{m:02d}:00Z", "niveau": niveau, "wh": wh, "km": km, "contact": "StartUp", "temp": 4.0, **k})
    # échelle : 300 par point ; arrêt de 24 min qui en prend 600, soit 2 points, 5 par heure
    echelle = [r(m, 15000 + 300 * (m - 5), km=m, niveau=45 + m) for m in range(12)]
    arret = [r(20 + m, 15000 - 25 * m) for m in range(25)]
    a = cr.attente(echelle + arret)
    assert a["n"] == 1 and a["minutes"] == 24 and 4 < a["points"] < 6
    assert cr.attente(echelle + arret[:10]) is None                                    # trop court
    assert cr.attente(echelle + [r(20 + m, 15000 + 25 * m, branchee=True) for m in range(25)]) is None
    assert cr.attente([]) is None


def _courses(rng, ralenti):
    """200 jours, un trajet par créneau ; `ralenti` : la vitesse de 16 h à 19 h, par rapport au reste."""
    L = [(pd.Timestamp("2025-01-05") + pd.Timedelta(days=j, hours=h), k, k / (25 * (k / 5) ** .3 * rng.lognormal(0, .25) * (ralenti if h == 17 else 1)))
         for j in range(200) for h in (7, 11, 17, 20) for k in [rng.uniform(2, 15)]]
    e = pd.DataFrame(L, columns=["debut", "km", "duree_h"])
    t = pd.DataFrame({"debut": pd.to_datetime(["2025-01-01"], utc=True), "km": [3.0], "h": [.1]})
    return e, t


def test_heures_lentes():
    h = cr.heures(*_courses(np.random.default_rng(1), .7))
    c = h["creneaux"][h["lent"]]
    assert c["de"] == 16 and 15 < c["min"] < 19.5 and "n" not in c           # 12 min / 0,7 ; pas d'effectif publié
    faux = [cr.heures(*_courses(np.random.default_rng(i), 1), tirages=200)["lent"] for i in range(20)]
    assert sum(x is not None for x in faux) <= 2


def test_bilan_annuel_suit_le_compteur_et_dit_les_trous():
    export = pd.DataFrame({"debut": pd.to_datetime(["2024-12-30 10:00", "2025-01-02 10:00", "2025-02-10 10:00"]),
                           "km": [10.0, 30.0, 20.0], "compteur": [1000.0, 1030.0, 1550.0]})
    t = pd.DataFrame({"fin": pd.to_datetime(["2025-02-11 09:00"], utc=True), "compteur": [1550.0], "km": [10.0]})
    trou = [{"ou": "export", "du": export["debut"][1], "au": export["debut"][2], "km": 500.0}]
    d = pd.concat([export[["debut", "km"]], pd.DataFrame({"debut": [pd.Timestamp("2025-02-11 09:00")], "km": [10.0]})])
    c = cr.calendrier(d, pd.Timestamp("2025-12-28"), trou)
    assert [c["km"][i] for i in c["partiel"]] == [30, 20]
    b = cr.bilan_annuel(export, t, c, pd.Timestamp("2025-12-28"))
    assert b["an"] == 2025 and b["km"] == 560 and not b["fini"]
    assert b["points"] == [[0, 0, 0], [2, 30, 0], [41, 550, 1], [42, 560, 0]]
    assert b["grand"][0] == 10 and b["roules"] == 3
    fini = cr.bilan_annuel(export, t, c, pd.Timestamp("2026-01-20"))
    assert fini["an"] == 2025 and fini["fini"]
    # pas de relevé en 2026 : le bilan 2025 reste, au lieu de disparaître
    assert cr.bilan_annuel(export, t, c, pd.Timestamp("2026-03-20")) == fini
    assert "avant" not in fini
