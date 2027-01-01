"""Se connecter, se déconnecter, changer de compte : rien ne se mélange, et « tout effacer » efface tout."""
import json

import pytest

import chemins
import superviseur


@pytest.fixture
def sup(tmp_path, monkeypatch):
    """Un superviseur dans un dossier à lui, avec un collecteur de théâtre."""
    racine = chemins.DONNEES
    for nom, x in list(vars(chemins).items()):
        if nom.isupper() and hasattr(x, "is_relative_to") and x.is_relative_to(racine):
            monkeypatch.setattr(chemins, nom, tmp_path / x.relative_to(racine))
    monkeypatch.setattr(superviseur, "CONFIG", chemins.COLLECTE / "config.json")
    monkeypatch.setattr(superviseur, "ATTENTE", chemins.COLLECTE / "connexion-en-attente.json")
    chemins.preparer()
    s = superviseur.Superviseur()
    monkeypatch.setattr(s.collecteur, "demarrer", lambda: None)
    monkeypatch.setattr(s.collecteur, "attendre", lambda: "ok")
    return s


def connecter(s, client, monkeypatch, garder=True):
    def faux(action, entree=None, delai=300):
        superviseur.CONFIG.write_text(json.dumps({"customer_id": client, "refresh_token": "j"}))
        return 0, "ok"
    monkeypatch.setattr(s, "lancer_connexion", faux)
    s.relier({"email": "a@b.fr", "mot_de_passe": "secret"}, garder)


def rouler(s):
    for f in (chemins.HISTORIQUE, chemins.EXPORT, chemins.FACTURES, chemins.RELEVES, chemins.BASE, chemins.PAGE / "donnees.json", chemins.REGLAGES, chemins.METEO):
        f.write_text("[]")
    (chemins.COLLECTE / "brut").mkdir()
    (chemins.COLLECTE / "brut" / "jour.jsonl").write_text("{}")
    (chemins.PAGE / "bornes.json").write_text("{}")
    s.noter(archives=12)


def test_se_deconnecter_garde_les_trajets(sup, monkeypatch):
    connecter(sup, "AP-1", monkeypatch)
    rouler(sup)
    assert chemins.COMPTE.exists() and sup.memo["etat"] == "ok"
    sup.delier()
    assert not chemins.COMPTE.exists() and not superviseur.CONFIG.exists() and sup.memo["etat"] == "vierge"
    assert chemins.HISTORIQUE.exists() and sup.memo["archives"] == 12
    connecter(sup, "AP-1", monkeypatch)                          # le même compte revient : la suite s'ajoute
    assert chemins.HISTORIQUE.exists() and not chemins.ANCIENS.exists()


def test_tout_effacer_ne_laisse_rien(sup, monkeypatch):
    connecter(sup, "AP-1", monkeypatch)
    rouler(sup)
    sup.effacer()
    restes = {str(f.relative_to(chemins.DONNEES)) for f in chemins.DONNEES.rglob("*") if f.is_file()}
    assert restes == {"etat-jeton.json", "page/bornes.json"}     # « vierge », et une carte publique
    assert "secret" not in chemins.JETON.read_text() and sup.memo.get("archives") is None


def test_un_autre_compte_ne_se_melange_pas(sup, monkeypatch):
    connecter(sup, "AP-1", monkeypatch)
    rouler(sup)
    connecter(sup, "AP-2", monkeypatch)
    assert not chemins.HISTORIQUE.exists() and not (chemins.PAGE / "donnees.json").exists() and sup.memo["archives"] == 0
    assert superviseur.CONFIG.exists() and len(list(chemins.ANCIENS.glob("*/trajets_peugeot.json"))) == 1
    assert "AP-" not in chemins.TITULAIRE.read_text()


def test_sans_rester_connecte_rien_n_est_garde(sup, monkeypatch):
    connecter(sup, "AP-1", monkeypatch, garder=False)
    assert not chemins.COMPTE.exists() and superviseur.CONFIG.exists()


def test_la_voiture_suivie_est_l_electrique():
    import importlib.util
    spec = importlib.util.spec_from_file_location("greffe", superviseur.RACINE / "moteur" / "greffe" / "sitecustomize.py")
    greffe = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(greffe)

    class V:
        def __init__(self, vin, label, kwh, litres):
            self.vin, self.label, self.kwh, self.litres = vin, label, kwh, litres

        def is_electric(self):
            return self.kwh > 0 and not self.litres

        def has_battery(self):
            return self.kwh > 0

    essence, hybride, electrique = V("1", "208", 0, 50), V("2", "3008 Hybrid", 13, 43), V("3", "e-2008", 46, 0)
    for foyer, vin, attendue in (([essence, hybride, electrique], None, "3"), ([essence, hybride], None, "2"), ([essence, electrique], "1", "1"), ([essence], None, "1")):
        L = list(foyer)
        greffe.une_seule(L, vin)
        assert [v.vin for v in L] == [attendue]
