"""Garde-fous sur les calculs. Chaque test vise une erreur réellement commise."""
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

RACINE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RACINE / "analyse"))
import trajets as tj          # noqa: E402
import voyage                 # noqa: E402
from vehicule import kwh          # noqa: E402
from modele import Modele, surcout_hiver     # noqa: E402


def positions(lignes):
    """lignes : (minute, km, niveau)"""
    p = pd.DataFrame(lignes, columns=["min", "km", "niveau"])
    p["t"] = pd.Timestamp("2025-09-01", tz="UTC") + pd.to_timedelta(p["min"], unit="min")
    p["temp"] = 20.0
    p["dh"], p["dkm"], p["dn"] = p["t"].diff().dt.total_seconds() / 3600, p["km"].diff(), p["niveau"].diff()
    p["en_charge"] = tj._en_charge(p)
    return p


def test_feu_rouge_ne_coupe_pas_le_trajet():
    p = positions([(0, 0, 80), (2, 2, 80), (4, 2, 79), (6, 4, 79), (8, 6, 78)])
    t = tj.decouper(p)
    assert len(t) == 1 and t.km[0] == 6 and t.points[0] == 2


def test_stationnement_exclu_de_la_duree():
    p = positions([(0, 0, 80), (2, 2, 80), (92, 2, 80), (94, 4, 79)])
    t = tj.decouper(p)
    assert len(t) == 2 and t.h.sum() == pytest.approx(4 / 60)


def test_trajet_sans_baisse_de_niveau_garde():
    p = positions([(0, 0, 80), (2, 2, 80)])
    assert len(tj.decouper(p)) == 1


def test_recharge_ni_consommation_ni_trajet():
    p = positions([(0, 0, 50), (2, 2, 48), (4, 2, 52), (6, 2, 56), (8, 2, 60), (10, 4, 59)])
    b = tj.bilan(tj.decouper(p))
    assert b["points"] == 3 and b["km"] == 4


def test_arrivee_a_la_borne_dans_le_meme_releve():
    """200 m puis +2 % entre deux relevés ; la recharge était
    déduite de la consommation du trajet (39 points au lieu de 41)."""
    p = positions([(0, 0, 50), (2, 2, 48), (4, 2.2, 50), (6, 2.2, 56), (8, 2.2, 60)])
    t = tj.decouper(p)
    assert t.points.tolist() == [2]
    assert [(r["de"], r["a"]) for r in tj.recharges_relevees(p)] == [(48, 60)]


def test_collecte_interrompue_ne_gonfle_pas_l_autonomie():
    # 2 000 km roulés sans relevé, entre 40 et 47 %
    p = positions([(0, 0, 50), (2, 2, 49), (4, 4, 48), (90000, 2004, 55), (90002, 2006, 54)])
    t = tj.decouper(p)
    b = tj.bilan(t)
    assert (b["km"], b["points"]) == (6, 3)
    assert [x["km"] for x in tj.trous(t)] == [2000]


def test_perte_a_l_arret_comptee():
    p = positions([(0, 0, 50), (2, 2, 49), (602, 2, 47), (604, 4, 46)])
    b = tj.bilan(tj.decouper(p))
    assert b["points"] == 4 and b["arret"] == 2


def test_reunion_sans_doublon():
    p = positions([(0, 0, 50), (2, 2, 49), (602, 2, 49), (604, 4, 48), (1202, 4, 48), (1204, 6, 47)])
    r = tj.decouper(p)
    h = r.iloc[[1]].drop(columns="kv2")
    u = tj.reunir(r, h)
    assert list(u.source) == ["relevé", "Peugeot", "relevé"] and u.km.sum() == 6


def test_depart_mal_date_par_peugeot():
    """un trajet « parti » avant la fin du précédent créait un trou."""
    h = lambda x: pd.Timestamp(f"2025-10-10 {x}", tz="UTC")
    d = pd.DataFrame([(h("08:00"), h("08:45"), 100.0, 40.0, .75, 53.3, 80, 65),
                      (h("07:00"), h("17:00"), 140.0, 12.0, 10.0, 1.2, 64, 61)],
                     columns=["debut", "fin", "compteur", "km", "h", "v", "n0", "n1"])
    t = tj.remettre_en_ordre(d)
    assert t.compteur.tolist() == [100.0, 140.0] and tj.trous(t) == []
    assert np.isnan(t.v[1]) and t.km[1] == 12.0 and t.debut[1] == h("08:45")


def test_oscillation_du_capteur_pas_une_recharge():
    p = positions([(0, 0, 50), (2, 1, 49), (4, 2, 50), (6, 3, 49)])
    assert not p["en_charge"].any()


def test_modele_retrouve_des_coefficients_connus_malgre_l_arrondi():
    rng = np.random.default_rng(1)
    vrai = np.array([0.18, 2.0, 1.8e-5])
    v, km = rng.uniform(20, 125, 300), rng.lognormal(2.5, 0.8, 300)
    X = np.c_[km, km / v, v**2 * km]
    depart = rng.uniform(0, 1, 300)
    points = np.floor(depart + X @ vrai)          # différence de deux arrondis
    jours = pd.Timestamp("2025-06-01", tz="UTC") + pd.to_timedelta(np.arange(300) // 4, unit="D")
    m = Modele(pd.DataFrame({"debut": jours, "km": km, "h": km / v, "kv2": v**2 * km, "points": points}), 200)
    for vit in (50, 90, 130):
        assert m.points_km(vit) == pytest.approx(vrai @ [1, 1 / vit, vit**2], rel=0.04)


def test_surcout_hiver_retrouve_un_facteur_connu():
    rng = np.random.default_rng(5)
    def trajets(facteur, n=120):
        v, km = rng.uniform(30, 90, n), rng.uniform(8, 60, n)
        d = pd.Timestamp("2025-06-01", tz="UTC") + pd.to_timedelta(np.arange(n) // 3, unit="D")
        return pd.DataFrame({"debut": d, "km": km, "h": km / v, "kv2": v**2 * km, "v": v,
                             "points": facteur * km * (0.18 + 2 / v + 1.8e-5 * v**2)})
    ete = trajets(1.0)
    h = surcout_hiver(Modele(ete, 50), ete, trajets(1.25))
    assert h["facteur"] == pytest.approx(1.25, rel=0.02)
    assert surcout_hiver(Modele(ete, 50), ete, trajets(1.25, 9)) is None


def courbe():
    n = list(range(10, 101, 2))
    t = np.concatenate([[0], np.cumsum([2 / (3.5 if x < 50 else 2 if x < 80 else 0.6) for x in n[:-1]])])
    return voyage.CourbeCharge([{"suivie": True, "de": 10, "a": 100, "niveaux": n, "t_min": t.tolist()}])


def test_courbe_restitue_la_duree_mesuree():
    c = courbe()
    assert c.minutes(10, 100) == pytest.approx(40 / 3.5 + 30 / 2 + 20 / 0.6, rel=0.08)


def test_courbe_ne_melange_pas_le_meilleur_de_chaque_recharge():
    """Prendre le maximum point par point donnait 21 min là où 23 étaient mesurées."""
    rng = np.random.default_rng(3)
    def session(vitesse):
        n = np.arange(10, 101, 3)
        t = np.concatenate([[0], np.cumsum(3 / (vitesse * rng.uniform(.7, 1.3, len(n) - 1)))])
        return {"suivie": True, "de": 10, "a": int(n[-1]), "niveaux": n.tolist(), "t_min": t.tolist()}
    s = [session(2.0) for _ in range(6)]
    reel = tj.duree_relevee(s, 20, 80)
    assert voyage.CourbeCharge(s).minutes(20, 80) == pytest.approx(reel, rel=0.05)


def test_energie_du_voyage_equilibree():
    c = courbe()
    for D in (150, 400, 900):
        r = voyage.trajet(D, 110, 0.45, c)
        assert 100 + r["recharge"] - D * 0.45 >= voyage.RESERVE - 1e-9
        assert r["jusqua"] is None or voyage.RESERVE < r["jusqua"] <= 100


def test_consommer_plus_ou_charger_plus_lentement_ne_fait_jamais_gagner():
    c = courbe()
    for lenteur in (1.0, 1.4):
        temps = [voyage.trajet(500, 110, x, c, lenteur)["min_total"] for x in np.linspace(.3, .8, 40)]
        assert all(b >= a - 1e-9 for a, b in zip(temps, temps[1:]))
    assert voyage.trajet(500, 110, .45, c, 1.4)["min_total"] > voyage.trajet(500, 110, .45, c)["min_total"]


def groupe(valeurs, par_jour=1):
    """Trajets de 10 km aux consommations données (points)."""
    d = pd.Timestamp("2025-09-01 08:00", tz="UTC")
    return pd.DataFrame({"debut": [d + pd.Timedelta(days=i // par_jour) for i in range(len(valeurs))],
                         "km": 10.0, "points": np.array(valeurs, float), "v": 40.0})


def test_marge_reflete_la_variation_entre_trajets():
    stable, variable = groupe([4] * 20), groupe([2, 6] * 10)
    a, b = tj.consommation(stable), tj.consommation(variable)
    assert a["c"] == b["c"] == 40
    assert b["haut"] - b["bas"] > 10 > a["haut"] - a["bas"]


def test_marge_plus_large_si_les_trajets_sont_du_meme_jour():
    v = [2, 2, 2, 2, 6, 6, 6, 6] * 3
    l = lambda x: x["haut"] - x["bas"]
    assert l(tj.consommation(groupe(v, 4))) > l(tj.consommation(groupe(v, 1)))


def test_pas_de_chiffre_sous_cinq_trajets():
    assert tj.consommation(groupe([4] * 4)) is None
    assert tj.consommation(groupe([4] * 20, par_jour=5)) is None      # 4 journées


def test_kwh_toujours_en_fourchette():
    bas, haut = kwh(50)
    assert (bas, haut) == (20, 23)


def test_la_montee_n_est_pas_comptee_comme_du_froid():
    t = groupe([20, 20])
    r = [{"debut": t.debut[1].isoformat(), "points": 8.7},
         {"debut": "2020-01-01T00:00:00+00:00", "points": 5}]
    assert tj.sans_relief(t, r).points.tolist() == [20, pytest.approx(11.3)]
    assert t.points.tolist() == [20, 20]


def test_dernier_trajet_s_arrete_a_la_recharge(tmp_path, monkeypatch):
    import json
    import autonomie
    import chemins
    def x(m, km, n, a, b=False):
        return json.dumps({"t": f"2025-10-10T04:{m:02}:00Z", "km": km, "niveau": n, "autonomie": a, "branchee": b})
    (tmp_path / "releves.jsonl").write_text("\n".join([
        x(0, 0, 60, 150), x(4, 10, 55, 140), x(8, 10, 70, 170, True), x(12, 10, 80, 200),
        x(14, 16, 77, 190), x(16, 20, 75, 180)]))
    monkeypatch.setattr(chemins, "RELEVES", tmp_path / "releves.jsonl")
    assert [(p["km"], p["a"]) for p in autonomie.dernier_trajet()["points"]] == [(0, 200), (6, 190), (10, 180)]


# --- archive brute ---------------------------------------------------------

def _greffe(tmp_path, monkeypatch):
    import importlib.util
    f = Path(__file__).resolve().parents[1] / "moteur" / "greffe" / "sitecustomize.py"
    spec = importlib.util.spec_from_file_location("greffe", f)
    g = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(g)
    monkeypatch.setattr(g, "BRUT", str(tmp_path / "brut"))
    monkeypatch.setattr(g, "SORTIE", str(tmp_path / "releves.jsonl"))
    return g


def test_archive_brute_garde_tout_sans_identite_ni_doublon(tmp_path, monkeypatch):
    g = _greffe(tmp_path, monkeypatch)
    corps = '{"vin":"VR3ABCDEFGH123456","inconnu":{"x":1}}'
    assert g.archiver("status", corps)
    assert not g.archiver("status", corps.encode())
    assert g.archiver("status", corps.replace("1}}", "2}}"))
    lignes = [json.loads(l) for l in next((tmp_path / "brut").glob("*.jsonl")).read_text().splitlines()]
    assert [l["corps"]["inconnu"]["x"] for l in lignes] == [1, 2]
    assert lignes[0]["corps"]["vin"] == "MASQUE"


def test_une_vieille_reponse_ne_remplace_pas_la_recente(tmp_path, monkeypatch):
    g = _greffe(tmp_path, monkeypatch)
    corps = lambda t, n: json.dumps({"energies": [{"type": "Electric", "createdAt": t, "level": n}]})      # noqa: E731
    for t, n in (("2025-10-10T10:00:00Z", 60), ("2025-10-10T09:00:00Z", 75), ("2025-10-10T10:02:00Z", 59)):
        g.relever(corps(t, n))
    assert [json.loads(x)["niveau"] for x in (tmp_path / "releves.jsonl").read_text().splitlines()] == [60, 59]


def test_un_jeton_recent_ou_un_serveur_en_panne_ne_coute_pas_l_acces(tmp_path, monkeypatch):
    g, faits = _greffe(tmp_path, monkeypatch), []
    client = type("C", (), {"refresh_token": "a"})()
    monkeypatch.setattr(g, "ranger_jeton", lambda j: None)
    tourner = lambda c: g.renouveler_seul(c, lambda c: faits.append(1)) or True                            # noqa: E731
    monkeypatch.setattr(g, "debout", lambda c: False)
    assert g.prudent(client, tourner) is False and not faits
    monkeypatch.setattr(g, "debout", lambda c: True)
    assert g.prudent(client, tourner) and len(faits) == 1
    assert g.prudent(client, tourner) is False and len(faits) == 1       # refusé juste après : une panne, pas une expiration
    g.memoire["jeton_recu"] -= g.JEUNE
    assert g.prudent(client, tourner) and len(faits) == 2


def test_niveau_fige():
    import controles
    r = lambda n, wh: {"niveau": n, "wh": wh, "wh_max": 50000}                                             # noqa: E731
    assert controles.niveau_fige([r(78, 39000), r(78, 35000), r(78, 30000)])
    assert not controles.niveau_fige([r(78, 39000), r(77, 38500), r(60, 30000)])
    assert not controles.niveau_fige([]) and not controles.niveau_fige([{"niveau": 50}])


def test_rubriques_jeton_perime_ou_refus(tmp_path, monkeypatch):
    """401 : on n'insiste pas ; 404 : un essai par jour, sauf alertes ; 429 : tout s'arrête."""
    g = _greffe(tmp_path, monkeypatch)
    monkeypatch.setattr(g.time, "sleep", lambda s: None)
    c = g.Curieux(None)
    for nom, code, attente in (("maintenance", 404, g.JOUR), ("alerts", 404, 60), ("maintenance", 200, 60)):
        c.demander = lambda chemin, code=code: (code, "{}")
        c.prochain = {}
        c.rubrique(nom, "/a", 60, 1000)
        assert c.prochain[nom] == 1000 + attente
    for code in (401, 429):
        c.demander = lambda chemin, code=code: (code, "{}")
        c.prochain = {}
        with pytest.raises(PermissionError):
            c.rubrique("alerts", "/a", 60, 1000)
        assert bool(c.prochain) == (code == 429)


def test_compression_des_jours_finis(tmp_path):
    import gzip
    import superviseur
    (tmp_path / "2025-10-09.jsonl").write_text("hier\n")
    (tmp_path / "2025-10-10.jsonl").write_text("ce jour\n")
    superviseur.compresser(tmp_path, "2025-10-10")
    assert sorted(f.name for f in tmp_path.iterdir()) == ["2025-10-09.jsonl.gz", "2025-10-10.jsonl"]
    assert gzip.open(tmp_path / "2025-10-09.jsonl.gz", "rt").read() == "hier\n"


def test_derniers_trajets_sans_tourner_en_rond(tmp_path, monkeypatch):
    """Peugeot liste du plus ancien au plus récent et compte depuis le début demandé."""
    g = _greffe(tmp_path, monkeypatch)
    monkeypatch.setattr(g.time, "sleep", lambda s: None)
    demandes = []

    def demander(chemin):
        if "trips?" not in chemin:
            return 404, "{}"
        debut = int(chemin.split("indexRange=")[1][:-1])
        demandes.append(debut)
        lot = [{"id": str(i), "startedAt": f"{i:03}", "done": True} for i in range(debut, 267)][:5]
        return 200, json.dumps({"total": 267 - debut, "_embedded": {"trips": lot}})
    c = g.Curieux(None)
    c.demander = demander
    for t in range(1000, 1000 + 3000, 60):
        c.tour("id", t)
    assert demandes == [0, 263] and c.trajet == "266"


# --- trajets faussement perdus, jointure, écarts ---

def _t(lignes):
    d = pd.DataFrame(lignes, columns=["debut", "fin", "compteur", "km", "n0", "n1"])
    for c in ("debut", "fin"):
        d[c] = pd.to_datetime(d[c], utc=True)
    return d.assign(points=d["n0"] - d["n1"])


def test_un_historique_incomplet_ne_cache_pas_nos_releves():
    r = _t([("2025-09-01 08:00", "2025-09-01 08:03", 10.0, 0.6, 60, 60),       # minuscule, avant
            ("2025-10-10 10:05", "2025-10-10 10:55", 100.0, 70.0, 78, 37),     # absent chez Peugeot
            ("2025-10-10 11:20", "2025-10-10 13:10", 170.0, 150.0, 84, 22),    # archivé en route
            ("2025-10-11 08:00", "2025-10-11 08:20", 330.0, 9.9, 60, 55)])     # complet : Peugeot
    h = _t([("2025-10-10 09:00", "2025-10-10 09:35", 60.0, 40.0, 46, 24),
            ("2025-10-10 11:21", "2025-10-10 12:30", 170.0, 90.0, 84, 47),
            ("2025-10-11 08:00", "2025-10-11 08:20", 330.0, 10.0, 60, 55),
            ("2025-10-12 08:00", "2025-10-12 08:20", 340.0, 10.0, 55, 50)])
    u = tj.reunir(r, h)
    assert u["km"].tolist() == [0.6, 40.0, 70.0, 150.0, 10.0, 10.0]
    assert u["source"].tolist() == ["relevé", "Peugeot", "relevé", "relevé", "Peugeot", "Peugeot"]


def test_km_manquants_a_la_jointure_et_mois_incomplets():
    export = pd.DataFrame({"debut": pd.to_datetime(["2025-08-28 10:00", "2025-08-29 10:00"]),
                           "km": [10, 96], "compteur": [1000, 1096]})
    t = _t([("2025-08-30 16:00", "2025-08-30 17:00", 1800.0, 30.0, 90, 80),
            ("2025-09-23 15:00", "2025-09-23 16:00", 1830.0, 10.0, 80, 75),
            ("2025-10-25 19:00", "2025-10-25 20:00", 2340.0, 10.0, 75, 70)])
    m = tj.manques(export, t)
    assert [(x["ou"], round(x["km"])) for x in m] == [("jointure", 704), ("mesures", 500)]
    d = pd.concat([export[["debut", "km"]], t[["debut", "km"]].assign(debut=t["debut"].dt.tz_localize(None))])
    a, s, o = tj.km_par_mois(d, m)
    assert (a["km"], a["manque"], a["incomplet"]) == (136, 704, True)      # historique commencé le 28
    assert s["incomplet"] and o["incomplet"] and s["manque"] == 0


def test_trajet_long_compte_une_seule_fois(tmp_path, monkeypatch):
    import autonomie
    import chemins
    base = {"a0": 200, "a1": 150, "termine": True}
    (tmp_path / "trajets.json").write_text(json.dumps([
        {"debut": "2025-10-09T08:00:00Z", "fin": "2025-10-09T08:10:00Z", "km": 5, "n0": 90, "n1": 88, **base},
        {"debut": "2025-10-10T08:00:00Z", "fin": "2025-10-10T08:20:00Z", "km": 20, "n0": 86, "n1": 76, **base}]))
    (tmp_path / "releves.jsonl").write_text("\n".join(json.dumps(
        {"t": f"2025-10-10T08:{2 * i:02}:00Z", "km": 100 + 2 * i, "niveau": 86 - i, "autonomie": 200 - 3 * i,
         "branchee": False}) for i in range(26)))
    monkeypatch.setattr(chemins, "RELEVES", tmp_path / "releves.jsonl")
    monkeypatch.setattr(chemins, "HISTORIQUE", tmp_path / "trajets.json")
    assert autonomie.segments()["km"].sum() == 5 + 50


def test_controle_d_hiver_separe_le_chauffage_de_la_vitesse():
    """Des trajets froids plus gourmands ne doivent pas gonfler la valeur par temps chaud."""
    from modele import controle_toutes_saisons
    rng = np.random.default_rng(4)
    n = 200
    v, km, temp = rng.uniform(30, 125, n), rng.uniform(10, 80, n), rng.uniform(2, 30, n)
    d = pd.Timestamp("2025-06-01", tz="UTC") + pd.to_timedelta(np.arange(n) // 3, unit="D")
    pts = km * (.17 + 4 / v + 2e-5 * v**2) + .3 * np.clip(18 - temp, 0, None) * km / v
    x = controle_toutes_saisons(pd.DataFrame({"debut": d, "km": km, "h": km / v, "kv2": v**2 * km, "temp": temp, "points": pts}))
    assert x["c"] == pytest.approx(100 * (.17 + 4 / 110 + 2e-5 * 110**2), rel=.02)


def test_horodatage_irregulier_ne_cree_pas_de_vitesse_absurde():
    """1,3 km en 94 s puis 1,4 km en 18 s, à allure constante."""
    regulier = positions([(2 * i, 3.0 * i, 80) for i in range(11)])                 # 90 km/h
    minutes = [0, 1.6, 1.9, 3.6, 3.9, 5.6, 6, 7.6, 7.9, 9.6, 10]
    irregulier = positions([(m, 1.5 * i, 80) for i, m in enumerate(minutes)])
    a, b = tj.decouper(regulier), tj.decouper(irregulier)
    assert a.kv2[0] == pytest.approx(30 * 90**2)
    assert b.kv2[0] == pytest.approx(15 * 90**2, rel=.1)


def test_rapports_de_recharge_mesurent_la_lenteur_de_la_borne():
    import numpy as np
    import voyage
    n = np.arange(10, 91, 2.0)
    def r(minutes_par_point):
        return {"suivie": True, "de": 10, "a": 90, "niveaux": n, "t_min": (n - 10) * minutes_par_point}
    c = voyage.CourbeCharge([r(.5), r(1.0)])
    q = c.rapports([r(.5), r(1.0), {**r(.5), "de": 75}, {**r(.5), "suivie": False}])
    assert len(q) == 2 and abs(q[1] / q[0] - 2) < .05


def test_une_charge_lente_ne_touche_pas_la_courbe_rapide():
    """une prise lente suivie de 11 à 100 % aurait donné un rapport au record de 9,5."""
    n = list(range(12, 101))
    lent, vif = [3.5 * i for i in range(89)], [0.4 * i for i in range(89)]
    assert tj._lente(lent, n) and not tj._lente(vif, n)
    fin = list(range(90, 101))                          # borne rapide presque pleine : 0,6 % par minute
    assert not tj._lente([i / .6 for i in range(11)], fin)
    a, b = {"id": 1, "lente": True}, {"id": 2, "lente": False}
    assert tj.rapides([a, b]) == [b]


def test_prise_lente_et_grosse_batterie_une_seule_recharge():
    """+1 % toutes les 22 min, puis un dernier +1 deux heures après la fin : tout compte sauf ce dernier."""
    p = positions([(0, 0, 51), (4, 3, 50)] + [(4 + 22 * i, 3, 50 + i) for i in range(1, 11)] + [(364, 3, 61), (900, 3, 61), (904, 6, 60)])
    r = tj.recharges_relevees(p)
    assert len(r) == 1 and (r[0]["de"], r[0]["a"]) == (50, 60)
    assert len(tj.decouper(p)) == 2


def test_arret_suivi_minute_par_minute_coupe_le_trajet():
    """Garée contact mis, la voiture continue d'envoyer : ni un seul trajet, ni de la route au ralenti."""
    p = positions([(0, 0, 80), (2, 2, 80), (4, 4, 79)] + [(4 + 2 * i, 4, 79) for i in range(1, 9)] + [(22, 6, 78), (24, 8, 78)])
    t = tj.decouper(p)
    assert len(t) == 2 and t["km"].sum() == 8 and t["h"].sum() == pytest.approx(8 / 60)


@pytest.mark.parametrize("faux", [(0,), (9,), (4,), (4, 5), (8, 9)])
def test_compteur_absurde_ecarte_ou_qu_il_soit(faux):
    p = positions([(2 * i, 999999 if i in faux else 1000 + 2 * i, 80) for i in range(10)])[["t", "km", "niveau", "temp"]]
    assert tj._compteur_sur(p)["km"].tolist() == [1000 + 2 * i for i in range(10) if i not in faux]


def test_compteur_garde_apres_une_longue_absence():
    p = positions([(0, 1000, 80), (2, 1002, 80), (4, 1004, 79), (50000, 3000, 60), (50002, 3002, 60), (50004, 3004, 59)])[["t", "km", "niveau", "temp"]]
    assert len(tj._compteur_sur(p)) == 6


def test_la_vitesse_se_lit_aussi_a_la_minute():
    """Un relevé par minute ou un toutes les deux minutes : mêmes kilomètres roulés vite."""
    def km_vite(pas):
        t = pd.date_range("2025-06-01 10:00", periods=60 // pas + 1, freq=f"{pas}min", tz="UTC")
        p = pd.DataFrame({"t": t, "km": 1000 + np.arange(len(t)) * pas * 2.0})                   # 120 km/h
        p["dh"], p["dkm"] = p["t"].diff().dt.total_seconds() / 3600, p["km"].diff()
        return p[tj.vitesses(p) >= 110]["dkm"].sum()
    assert km_vite(1) == km_vite(2) == 120
    seul = pd.DataFrame({"dh": [np.nan, 18 / 3600, 2.0], "dkm": [np.nan, 1.4, 5]})                # 1,4 km « en 18 secondes »
    assert tj.vitesses(seul).isna().all()


def test_trop_de_demandes_on_se_tait(tmp_path, monkeypatch):
    g = _greffe(tmp_path, monkeypatch)
    for dit, attendu in ((None, 900), ("30", 900), ("3600", 3600), ("999999", g.PAUSE_429)):
        g.freiner(dit)
        assert abs(g.memoire["pause"] - g.time.monotonic() - attendu) < 2
