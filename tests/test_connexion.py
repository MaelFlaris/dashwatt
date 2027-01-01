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


def test_connexion_manuelle_datee_et_a_usage_unique(monkeypatch, tmp_path, capsys):
    monkeypatch.chdir(tmp_path)
    g = SimpleNamespace(code_verifier="v", refresh_token=None, connect_with_code=lambda code: (_ for _ in ()).throw(OSError(code)))
    connexion.en_attente({"realm": "r"}, g, "https://idpcvs.peugeot.com/?client_id=c&state=ab%2Dc&x=1", "mymap")
    a = json.loads((tmp_path / connexion.ATTENTE).read_text())
    assert a["state"] == "ab-c" and abs(a["quand"] - connexion.time.time()) < 5
    monkeypatch.setattr(connexion, "gestionnaire", lambda cfg: (g, "mymap"))
    monkeypatch.setattr(connexion.logging, "disable", lambda *_: None)
    monkeypatch.setattr(sys, "argv", ["connexion.py", "code"])
    monkeypatch.setattr(sys, "stdin", io.StringIO('{"code": "x"}'))
    assert connexion.main() == 3 and not (tmp_path / connexion.ATTENTE).exists() and "expiré" in capsys.readouterr().out


@pytest.mark.parametrize("vues,titulaire,code", [({"A", "B"}, True, 0), ({"C"}, True, 3), (set(), True, 3), (None, True, 3), ({"C"}, False, 0)])
def test_un_autre_compte_ne_remplace_pas_l_acces_en_silence(monkeypatch, tmp_path, capsys, vues, titulaire, code):
    """À la main, on peut se connecter avec n'importe quel compte : il doit contenir la voiture suivie."""
    monkeypatch.chdir(tmp_path)
    (tmp_path / "cars.json").write_text('[{"vin": "A"}]')
    (tmp_path / "config.json").write_text('{"refresh_token": "ancien"}')
    monkeypatch.setattr(connexion, "voitures", lambda *_: vues)
    cfg = {"customer_id": "AP-1"}
    qui = connexion.hashlib.sha256(b"AP-1" if titulaire else b"AP-2").hexdigest()[:16]
    g = SimpleNamespace(refresh_token="neuf", connect_with_code=lambda _: None)
    assert connexion.finir(cfg, g, "x", qui) == code
    assert json.loads((tmp_path / "config.json").read_text())["refresh_token"] == ("neuf" if code == 0 else "ancien")
