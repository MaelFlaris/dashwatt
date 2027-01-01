"""Le renouvellement automatique : les décisions, puis le superviseur entier avec un faux collecteur et une fausse connexion."""
import json
import os
import stat
import sys
import time
import threading
from datetime import datetime, timedelta, timezone

import pytest

import chemins
import jeton
import superviseur

T = datetime(2030, 1, 1, 12, tzinfo=timezone.utc)
AVANT = lambda **k: (T - timedelta(**k)).isoformat()          # noqa: E731


@pytest.mark.parametrize("ligne,etat", [
    ("2030-01-01 :: INFO :: access token refreshed", "ok"),
    ("ERROR :: Can't refresh token: 400 : invalid_grant: grant is invalid", "mort"),
    ("ERROR :: Can't refresh token: HTTPSConnectionPool(...)", "reseau"),
    ("WARNING :: Can't refresh token: x - retrying in 2s (attempt 1/3)", None),
    ("Can't refresh token: serveur de connexion indisponible, jeton gardé", "reseau"),
    ("aucune voiture compatible", "vide"),
    ("INFO :: save config change", None)])
def test_lire_le_journal(ligne, etat):
    assert jeton.lire_ligne(ligne) == etat


def test_sans_releve_le_collecteur_est_fige():
    vieux = T - timedelta(hours=9)
    assert jeton.confirmer("ok", vieux, T - timedelta(minutes=3), T) == "ok"           # garée : réponses identiques, mais il vit
    assert jeton.confirmer("ok", vieux, T - timedelta(minutes=11), T) == "fige"
    assert jeton.confirmer("ok", vieux, None, T) == "fige"                             # jeton accepté, aucune voiture trouvée
    assert jeton.confirmer("ok", T - timedelta(minutes=5), vieux, T) == "ok"           # il vient de démarrer
    assert jeton.confirmer("reseau", vieux, None, T) == "reseau"


def test_reconnexion_de_moins_en_moins_souvent():
    assert [jeton.delai_reconnexion(n) / timedelta(hours=1) for n in (1, 2, 3, 5, 6, 99)] == [1, 2, 4, 16, 24, 24]
    assert jeton.delai_reconnexion(0) == timedelta(minutes=10)
    m = {"echecs": 2, "reconnexion": AVANT(minutes=119)}
    assert jeton.decider("mort", m, T, 1.0) == "rien"
    assert jeton.decider("mort", {**m, "reconnexion": AVANT(minutes=121)}, T, 1.0) == "reconnecter"


def test_un_mot_de_passe_refuse_n_est_jamais_reessaye():
    assert jeton.decider("mort", {"refuse": 5.0}, T, 5.0, force=True) == "alerter"
    assert jeton.decider("mort", {"refuse": 5.0}, T, 6.0) == "reconnecter"      # il a été changé
    assert jeton.decider("mort", {}, T, None) == "alerter"


def test_relances_espacees():
    assert jeton.decider("reseau", {}, T, None) == "relancer"
    assert jeton.decider("reseau", {"relance": AVANT(minutes=4), "relances": 2}, T, None) == "rien"
    assert jeton.decider("arrete", {"relance": AVANT(minutes=6), "relances": 2}, T, None) == "relancer"
    assert jeton.decider("fige", {"relance": AVANT(minutes=29), "relances": 40}, T, None) == "rien"


FAUX_COLLECTEUR = """#!{py}
import datetime, json, pathlib, sys, time
j = json.load(open("config.json"))["refresh_token"]
open("lances", "a").write(j + "\\n")
if pathlib.Path("panne").exists(): print("ERROR :: Can't refresh token: Name or service not known", flush=True); sys.exit(1)
if j == "mort": print("ERROR :: Can't refresh token: 400 : invalid_grant", flush=True); sys.exit(1)
print("INFO :: access token refreshed", flush=True)
if not pathlib.Path("muet").exists(): open("battement", "w").write(datetime.datetime.now(datetime.timezone.utc).isoformat())
time.sleep(60)
"""
FAUSSE_CONNEXION = """#!{py}
import json, pathlib, sys
x = json.load(sys.stdin); a = sys.argv[2]
open("essais", "a").write(a + "\\n")
if x.get("mot_de_passe") == "faux": print(json.dumps({{"message": "E-mail ou mot de passe refusé."}})); sys.exit(2)
if x.get("mot_de_passe") == "panne": print(json.dumps({{"message": "Service de connexion en panne."}})); sys.exit(5)
if x.get("mot_de_passe") == "a la main":
    json.dump({{"url": "https://exemple"}}, open("connexion-en-attente.json", "w")); print(json.dumps({{"message": "à finir"}})); sys.exit(4)
json.dump({{"refresh_token": "neuf"}}, open("config.json", "w")); print(json.dumps({{"message": "Compte relié."}}))
"""


@pytest.fixture
def s(tmp_path, monkeypatch):
    for nom in ("DONNEES", "COLLECTE", "PAGE", "CARTES"):
        monkeypatch.setattr(chemins, nom, tmp_path / nom.lower())
    monkeypatch.setattr(chemins, "COMPTE", tmp_path / "prive" / "compte.json")
    monkeypatch.setattr(chemins, "JETON", tmp_path / "etat.json")
    chemins.preparer()
    for nom, chemin in (("CONFIG", "config.json"), ("ATTENTE", "connexion-en-attente.json"), ("BATTEMENT", "battement")):
        monkeypatch.setattr(superviseur, nom, chemins.COLLECTE / chemin)
    for nom, texte in (("PSACC", FAUX_COLLECTEUR), ("PYTHON_PSA", FAUSSE_CONNEXION)):
        f = tmp_path / nom
        f.write_text(texte.format(py=sys.executable))
        f.chmod(0o755)
        monkeypatch.setattr(superviseur, nom, str(f))
    x = superviseur.Superviseur()
    yield x
    x.collecteur.arreter()


def config(j):
    (chemins.COLLECTE / "config.json").write_text(json.dumps({"refresh_token": j}))


def lignes(nom):
    f = chemins.COLLECTE / nom
    return f.read_text().split("\n")[:-1] if f.exists() else []


AVANT_MAINTENANT = lambda **k: (datetime.now(timezone.utc) - timedelta(**k)).isoformat()    # noqa: E731
IDENT = {"marque": "peugeot", "pays": "FR", "email": "a@b.fr", "mot_de_passe": "bon"}


def test_sans_compte_rien_ne_tourne(s):
    s.veiller()
    assert s.memo["etat"] == "vierge" and s.collecteur.p is None


def test_premiere_connexion_puis_tout_roule(s):
    s.relier(IDENT, True)
    assert s.memo["etat"] == "ok" and s.en_cours is None and s.collecteur.vivant()
    assert stat.S_IMODE(os.stat(chemins.COMPTE).st_mode) == 0o600
    s.veiller()
    assert lignes("lances") == ["neuf"]                       # pas de relance inutile


def test_jeton_mort_reconnecte_tout_seul(s):
    config("mort")
    chemins.ecrire(chemins.COMPTE, json.dumps(IDENT))
    s.veiller()
    assert s.memo["etat"] == "ok" and "automatique" in s.memo["message"] and lignes("essais") == ["reconnecter"]
    assert lignes("lances") == ["mort", "neuf"]


def test_service_de_connexion_en_panne(s):
    config("mort")
    chemins.ecrire(chemins.COMPTE, json.dumps({**IDENT, "mot_de_passe": "panne"}))
    s.veiller()
    s.veiller()                                               # pas avant 10 minutes
    assert lignes("essais") == ["reconnecter"] and not s.memo.get("echecs") and not s.memo.get("refuse") and "panne" in s.memo["message"]
    s.noter(reconnexion=AVANT_MAINTENANT(minutes=11))
    chemins.ecrire(chemins.COMPTE, json.dumps(IDENT))
    s.veiller()
    assert s.memo["etat"] == "ok"


def test_aucune_voiture_on_n_insiste_pas():
    assert jeton.decider("vide", {"relance": AVANT(hours=5)}, T, None) == "rien"
    assert jeton.decider("vide", {"relance": AVANT(hours=7)}, T, None) == "relancer"


def test_mot_de_passe_refuse_un_seul_essai(s):
    config("mort")
    chemins.ecrire(chemins.COMPTE, json.dumps({**IDENT, "mot_de_passe": "faux"}))
    for _ in range(3):
        s.veiller(force=True)
    assert lignes("essais") == ["reconnecter"] and s.memo["etat"] == "mort" and "Réglages" in s.memo["message"]


def test_sans_identifiants_gardes_on_demande(s):
    config("mort")
    s.veiller()
    assert lignes("essais") == [] and "Réglages" in s.memo["message"]


def test_coupure_de_reseau_au_demarrage(s):
    config("bon")
    (chemins.COLLECTE / "panne").touch()
    s.veiller()
    assert s.memo["etat"] == "reseau"
    (chemins.COLLECTE / "panne").unlink()
    s.noter(relance=None)
    s.veiller()
    attendre(superviseur.BATTEMENT.exists)
    s.veiller()
    assert s.memo["etat"] == "ok" and s.memo["relances"] == 0
    assert lignes("essais") == []  # jamais de mot de passe envoyé pour une panne de réseau


def attendre(test):
    for _ in range(100):
        if test():
            return
        time.sleep(.05)
    raise AssertionError("trop long")


def test_jeton_accepte_mais_aucun_releve(s):
    config("bon")
    (chemins.COLLECTE / "muet").touch()
    s.veiller()
    s.collecteur.debut -= timedelta(minutes=11)
    s.veiller()
    assert lignes("lances") == ["bon", "bon"] and s.memo["relances"] == 1
    s.veiller()
    assert s.memo["relances"] == 1                            # pas remis à zéro tant qu'aucun relevé n'arrive
    assert lignes("essais") == []


def test_rien_a_calculer_la_boucle_attend(s, monkeypatch):
    tours = []
    monkeypatch.setattr(s, "archiver", lambda: tours.append(1))
    s.reveil.set()
    f = threading.Thread(target=s.boucle_calculs, daemon=True)
    f.start()
    time.sleep(.5)
    s.fin.set()
    s.reveil.set()
    f.join(5)
    assert len(tours) <= 2


def test_collecteur_tombe_en_route(s):
    config("bon")
    s.veiller()
    s.collecteur.p.kill()
    s.collecteur.p.wait()
    s.collecteur.verdict = "ok"
    s.veiller()
    assert s.memo["etat"] == "ok" and s.collecteur.vivant()


def test_a_finir_a_la_main_puis_code(s):
    s.relier({**IDENT, "mot_de_passe": "a la main"}, False)
    assert s.en_cours["code"] == 4 and superviseur.ATTENTE.exists() and not chemins.COMPTE.exists()
    s.finir_a_la_main("12345678-1234-1234-1234-123456789abc")
    assert s.memo["etat"] == "ok" and s.en_cours is None


def test_les_identifiants_suivent_le_compte_relie(s):
    s.relier(IDENT, True)
    autre = {**IDENT, "email": "c@exemple.fr", "mot_de_passe": "a la main"}
    s.relier(autre, True)
    assert json.loads(chemins.COMPTE.read_text())["email"] == "a@b.fr"        # pas encore relié : l'ancien reste
    s.finir_a_la_main("12345678-1234-1234-1234-123456789abc")
    assert json.loads(chemins.COMPTE.read_text())["email"] == "c@exemple.fr" and len(list(chemins.COMPTE.parent.iterdir())) == 1
    s.relier({**autre, "mot_de_passe": "faux"}, False)
    assert chemins.COMPTE.exists()                                            # un échec ne fait rien perdre
    s.relier(autre, False)
    s.finir_a_la_main("12345678-1234-1234-1234-123456789abc")
    assert not chemins.COMPTE.exists()


def test_changement_rate_garde_l_ancien_acces(s):
    config("bon")
    s.veiller()
    s.relier({**IDENT, "mot_de_passe": "faux"}, True)
    assert s.en_cours["code"] == 2 and s.collecteur.vivant() and not chemins.COMPTE.exists()


def test_oublier_le_compte_garde_les_trajets(s):
    s.relier(IDENT, True)
    s.delier()
    assert not chemins.COMPTE.exists() and not superviseur.CONFIG.exists() and s.memo["etat"] == "vierge"


def test_archive_ne_perd_rien(s, monkeypatch, tmp_path):
    for nom in ("HISTORIQUE", "BRUTS", "RECUS"):
        monkeypatch.setattr(chemins, nom, tmp_path / f"{nom}.json")
    t = lambda i, km: {"id": i, "debut": f"2030-01-0{i}", "km": km}                   # noqa: E731
    chemins.HISTORIQUE.write_text(json.dumps([t(1, 5), t(2, 6)]))
    chemins.RECUS.write_text(json.dumps({"trajets": [t(2, 9), t(3, 7)], "bruts": [{"id": 3, "startedAt": "x"}]}))
    assert s.archiver() and not s.archiver()
    assert [x["km"] for x in json.loads(chemins.HISTORIQUE.read_text())] == [5, 9, 7]
