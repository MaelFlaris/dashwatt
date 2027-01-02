"""Se connecter, se déconnecter, changer de compte : rien ne se mélange, et « tout supprimer » ne laisse qu'une corbeille, sans accès au compte."""
import json
import os
import time
from datetime import datetime, timedelta, timezone

import pytest

import chemins
import corbeille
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
    restes = {str(f.relative_to(chemins.DONNEES)) for f in chemins.DONNEES.rglob("*") if f.is_file() and not f.is_relative_to(chemins.CORBEILLE)}
    assert restes == {"etat-jeton.json", "page/bornes.json"}     # « vierge », et une carte publique
    assert "secret" not in chemins.JETON.read_text() and sup.memo.get("archives") is None
    jetes = [f for f in chemins.CORBEILLE.rglob("*") if f.is_file()]
    assert jetes and not {f.name for f in jetes} & {"config.json", "compte.json", "alertes.json"} and not any("secret" in f.read_text() or '"j"' in f.read_text() for f in jetes)


def test_suppression_annulable_sept_jours(sup, monkeypatch):
    connecter(sup, "AP-1", monkeypatch)
    rouler(sup)
    chemins.HISTORIQUE.write_text('[{"id": 1}, {"id": 2}]')
    assert sup.restaurable() is None
    sup.effacer()
    assert sup.restaurable() and sup.restaurer() and not sup.restaurer()
    assert sup.memo["archives"] == 2 and (chemins.COLLECTE / "brut" / "jour.jsonl").exists() and chemins.FACTURES.exists()
    assert not superviseur.CONFIG.exists() and not chemins.COMPTE.exists() and not list(chemins.CORBEILLE.iterdir())
    sup.effacer()
    dans = lambda j: datetime.now(timezone.utc) + timedelta(days=j)                       # noqa: E731
    corbeille.vider(dans(6.9))
    assert corbeille.derniere(dans(6.9)) and not corbeille.derniere(dans(7.1))
    corbeille.vider(dans(7.1))
    assert not list(chemins.CORBEILLE.iterdir()) and not sup.restaurer()


def test_un_import_garde_le_fichier_precedent(sup):
    for n in range(14):
        sup.remplacer(chemins.FACTURES, f"version {n}")
    gardes = [f.read_text() for f in sorted(chemins.CORBEILLE.rglob("recharges.csv"))]
    assert chemins.FACTURES.read_text() == "version 13" and gardes == [f"version {n}" for n in range(3, 13)] and sup.restaurable() is None


def test_connexion_abandonnee_oubliee(sup):
    a_garder = chemins.COMPTE.with_name(superviseur.A_GARDER)
    def poser(age):
        superviseur.ATTENTE.write_text(json.dumps({"url": "https://x/?state=e", "state": "e", "quand": time.time() - age, "verificateur": "v"}))
        a_garder.write_text('{"mot_de_passe": "secret"}')
        sup.en_cours = {"code": 4, "message": "à finir"}
    poser(590)
    sup.veiller()
    assert sup.attente() == {"url": "https://x/?state=e", "state": "e"} and a_garder.exists()
    poser(601)
    assert sup.attente() is None
    sup.veiller()
    assert not superviseur.ATTENTE.exists() and not a_garder.exists() and sup.en_cours["code"] == 3


def test_les_programmes_lances_ignorent_les_mots_de_passe(monkeypatch):
    for n in ("MOT_DE_PASSE", "PROXY_SECRET", "CONFIRMATION"):
        monkeypatch.setitem(os.environ, f"DASHWATT_{n}", "x")
    assert not [k for k in superviseur.sans_secrets() if k.startswith("DASHWATT_") and k != "DASHWATT_DONNEES"]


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
    # Un diesel absent de la table passe pour une électrique de 46 kWh : ce que le compte annonce l'emporte.
    diesel, nouvelle = V("4", "unknown", 46, 0), V("5", "unknown", 46, 0)
    corps = json.dumps({"_embedded": {"vehicles": [{"vin": "4", "motorization": "Thermic"}, {"vin": "5", "motorization": "Electric"}, {"vin": "2", "motorization": "Hybrid"}]}})
    for foyer, attendue in (([diesel, nouvelle], "5"), ([diesel, hybride], "2"), ([diesel], "4")):
        L = list(foyer)
        greffe.une_seule(L, None, greffe.moteurs(corps))
        assert [v.vin for v in L] == [attendue]
    assert greffe.moteurs("panne") == greffe.moteurs('{"_embedded": null}') == {}


@pytest.mark.parametrize("label,brand,kwh,nom,lue,connue", [
    ("e-208", "Peugeot", 46, "e-208", 46, True), ("E-5008 73 kWh GT", "PEUGEOT", 73, "E-5008 73 kWh GT", 73, False),
    ("Citroën ë-SpaceTourer 75 kWh", "Citroën", 69, "ë-SpaceTourer 75 kWh", 69, False), ("Mokka-e", "Opel", 46, "Mokka-e", 46, False),
    ("unknown", "Peugeot", 46, "", None, False)])
def test_la_voiture_affichee_est_celle_du_compte(tmp_path, monkeypatch, label, brand, kwh, nom, lue, connue):
    """Aucune batterie de e-208 attribuée d'office à un modèle inconnu."""
    import voiture
    monkeypatch.setattr(chemins, "COLLECTE", tmp_path)
    (tmp_path / "cars.json").write_text(json.dumps([{"label": label, "brand": brand, "battery_power": kwh}]))
    v = voiture.lire()
    assert (v["nom"], v["kwh"], v["connue"]) == (nom, lue, connue) and v["marque"]
