"""La première connexion : ce qui vient du constructeur peut manquer, et le journal dit où sans rien dévoiler."""
import io
import json
import sys
from types import ModuleType, SimpleNamespace

import pytest

import connexion

IDENT = {"marque": "peugeot", "pays": "FR", "email": "Essai@Exemple.fr", "mot_de_passe": "tres-secret"}


@pytest.fixture
def amont(monkeypatch, tmp_path):
    """La bibliothèque réduite à ce que la préparation utilise : ni InitialSetup, ni service de compte."""
    monkeypatch.chdir(tmp_path)
    noms = ["psa_car_controller", "psa_car_controller.psa", "psa_car_controller.psa.constants", "psa_car_controller.psa.setup", "psa_car_controller.psa.setup.app_decoder"]
    for n in noms:
        monkeypatch.setitem(sys.modules, n, ModuleType(n))
    sys.modules[noms[2]].BRAND = {"com.psa.mym.mypeugeot": {"realm": "clientsB2CPeugeot", "brand_code": "AP"}}
    sys.modules[noms[4]].get_content_from_apk = lambda fichier, pays: SimpleNamespace(client_id="client", client_secret="secret")
    return sys.modules[noms[4]]


def lancer(monkeypatch, capsys):
    monkeypatch.setattr(sys, "argv", ["connexion.py", "premiere"])
    monkeypatch.setattr(sys, "stdin", io.StringIO(json.dumps(IDENT)))
    monkeypatch.setattr(connexion.logging, "disable", lambda *_: None)
    code = connexion.main()
    return code, json.loads(capsys.readouterr().out)


def test_le_numero_de_client_n_est_plus_demande(amont):
    cfg = connexion.nouvelle(IDENT)
    assert cfg["client_id"] == "client" and cfg["realm"] == "clientsB2CPeugeot" and cfg["customer_id"].startswith("AP-")
    assert "exemple" not in json.dumps(cfg).lower()
    assert cfg["customer_id"] == connexion.nouvelle({**IDENT, "email": " essai@exemple.fr "})["customer_id"]
    assert cfg["customer_id"] != connexion.nouvelle({**IDENT, "email": "autre@exemple.fr"})["customer_id"]


def test_une_cle_manquante_est_nommee_au_journal_pas_a_l_ecran(amont, monkeypatch, capsys):
    amont.get_content_from_apk = lambda *_: {}["cvsClientId"]
    code, dit = lancer(monkeypatch, capsys)
    assert code == 3 and "KeyError" not in dit["message"]
    assert "KeyError" in dit["detail"] and "cvsClientId" in dit["detail"]


def test_le_detail_ne_contient_aucune_donnee(amont, monkeypatch, capsys):
    def echec(*_):
        try:
            raise KeyError(IDENT["email"])
        except KeyError as e:
            x = ConnectionError(f"https://exemple/?u={IDENT['email']}&p={IDENT['mot_de_passe']}")
            x.url = f"https://id.exemple.fr/page?jeton={IDENT['mot_de_passe']}"
            raise x from e
    monkeypatch.setattr(connexion, "connecter", echec)
    code, dit = lancer(monkeypatch, capsys)
    assert code == 3 and "ConnectionError" in dit["detail"] and "KeyError" in dit["detail"] and "id.exemple.fr/page" in dit["detail"]
    assert IDENT["mot_de_passe"] not in json.dumps(dit) and IDENT["email"] not in json.dumps(dit)


@pytest.mark.parametrize("texte, refus", [
    ("Headless OAuth failed: Authentication failed: ['Invalid login or password']", True),
    ("Authentication failed: ['Identifiant ou mot de passe incorrect']", True),
    ("Authentication failed: ['403042']", True),
    ("Authentication failed: ['Account temporarily locked, try again later']", False),
    ("Authentication failed: ['Une erreur est survenue, réessayez plus tard']", False),
    ("Headless OAuth failed: could not capture authorization code.", False)])
def test_seul_un_vrai_refus_condamne_le_mot_de_passe(texte, refus):
    assert connexion.refuse(Exception(texte)) is refus
