"""Ce qui sort, ce qui ne sort pas, et qui peut agir."""
import http.client
import json
import threading

import pytest

import chemins
import serveur


class Sup:
    def __init__(self):
        self.memo, self.en_cours, self.verrou, self.reveil, self.recu = {"etat": "ok"}, None, threading.RLock(), threading.Event(), []

    def relier(self, ident, garder):
        self.recu.append((ident, garder))

    def effacer(self):
        self.recu.append("effacer")

    def cle_alertes(self):
        return "Q"

    def changer_alertes(self, f, x):
        self.recu.append((f.__name__, x))

    def notifier(self, titre, texte, seulement=None):
        self.recu.append(seulement)
        return seulement == "a1"


@pytest.fixture
def web(monkeypatch):
    chemins.preparer()
    ouverts = []

    def ouvrir(passe="", hotes="", secret=""):
        monkeypatch.setenv("DASHWATT_PROXY_SECRET", secret)
        monkeypatch.setenv("DASHWATT_MOT_DE_PASSE", passe)
        monkeypatch.setenv("DASHWATT_HOTES", hotes)
        s = Sup()
        w = serveur.creer(s, port=0, ecoute="127.0.0.1")
        threading.Thread(target=w.serve_forever, daemon=True).start()
        ouverts.append(w)

        def demander(methode, chemin, corps=None, **e):
            c = http.client.HTTPConnection("127.0.0.1", w.server_port, timeout=5)
            e = {k.replace("_", "-"): v for k, v in e.items()}
            c.request(methode, chemin, corps, e)
            r = c.getresponse()
            return r.status, r.read(), r.headers
        return s, demander
    yield ouvrir
    for w in ouverts:
        w.shutdown()
        w.server_close()


def test_rien_que_la_liste(web):
    _, d = web()
    (chemins.COLLECTE / "config.json").write_text("{}")
    for c in ("/../donnees/collecte/config.json", "/collecte/config.json", "/prive/compte.json", "/reglages.json", "/.env", "/moteur/serveur.py"):
        assert d("GET", c)[0] == 404, c
    assert d("GET", "/reglages")[0] == 200 and d("GET", "/healthz")[1] == b"ok\n"
    (chemins.COLLECTE / "config.json").unlink()


def test_un_autre_site_ne_peut_rien(web):
    s, d = web()
    corps = json.dumps({"marque": "peugeot", "pays": "fr", "email": "a@b.fr", "mot_de_passe": "x", "garder": True})
    assert d("GET", "/api/etat", Host="mechant.example")[0] == 403                      # DNS détourné vers 127.0.0.1
    assert d("POST", "/api/connexion", corps)[0] == 403                                 # formulaire d'un autre site
    assert d("POST", "/api/connexion", corps, X_DashWatt="1", Origin="https://mechant.example")[0] == 403
    assert not s.recu
    assert d("POST", "/api/connexion", corps, X_DashWatt="1", Origin="http://localhost:8208")[0] == 200


def test_identifiants_verifies_et_jamais_rendus(web):
    s, d = web()
    for x in ({"marque": "renault"}, {"marque": "peugeot", "pays": "France"}, {"marque": "peugeot", "pays": "FR", "email": "rien"}, []):
        assert d("POST", "/api/connexion", json.dumps(x), X_DashWatt="1")[0] == 400
    ident = {"marque": "peugeot", "pays": "fr", "email": "a@b.fr", "mot_de_passe": "tres-secret"}
    r = d("POST", "/api/connexion", json.dumps(ident), X_DashWatt="1")
    assert r[0] == 200 and b"tres-secret" not in r[1] and b"a@b.fr" not in r[1]


def test_tout_effacer_doit_etre_demande_clairement(web):
    s, d = web()
    assert d("POST", "/api/effacer", "{}", X_DashWatt="1")[0] == 400 and d("POST", "/api/effacer", '{"tout": true}')[0] == 403 and not s.recu
    assert d("POST", "/api/effacer", '{"tout": true}', X_DashWatt="1")[0] == 200 and s.recu == ["effacer"]


def test_ouvert_ailleurs_seulement_avec_mot_de_passe(web):
    with pytest.raises(SystemExit):
        web(hotes="voiture.exemple.fr")
    _, d = web("un-long-mot-de-passe", "voiture.exemple.fr")
    H = {"Host": "voiture.exemple.fr"}
    assert d("GET", "/donnees.json", **H)[0] == 401 and d("GET", "/api/etat", **H)[1] == b'{"entrer": true}'
    assert d("POST", "/api/delier", "{}", X_DashWatt="1", **H)[0] == 401
    assert d("POST", "/api/entrer", '{"mot": "faux"}', X_DashWatt="1", **H)[0] == 401
    r = d("POST", "/api/entrer", '{"mot": "un-long-mot-de-passe"}', X_DashWatt="1", X_Forwarded_Proto="https", **H)
    c = r[2]["Set-Cookie"]
    assert r[0] == 200 and all(x in c for x in ("HttpOnly", "Secure", "SameSite=Strict"))
    assert b"jeton" in d("GET", "/api/etat", Cookie=c.split(";")[0], **H)[1]
    assert d("GET", "/api/etat", Cookie=c.split(";")[0][:-1] + "x", **H)[1] == b'{"entrer": true}'


def test_proxy_qui_authentifie_deja(web):
    """Sans le secret du proxy, rien ne sort : ni la page, ni l'état, ni une action. Avec lui, pas de deuxième mot de passe."""
    with pytest.raises(SystemExit):
        web("", "voiture.exemple.fr", "court")
    s, d = web("", "voiture.exemple.fr", "s" * 40)
    ici = {"Host": "voiture.exemple.fr"}
    for faux in ({}, {"X-DashWatt-Proxy": "s" * 39}, {"X-DashWatt-Proxy": "é"}):
        for c in ("/", "/reglages", "/api/etat", "/donnees.json", "/style.css"):
            assert d("GET", c, **ici, **faux)[:2] == (403, b"{}")
        assert d("POST", "/api/effacer", '{"tout": true}', X_DashWatt="1", **ici, **faux)[0] == 403
    assert not s.recu and d("GET", "/healthz")[0] == 200
    bon = {**ici, "X-DashWatt-Proxy": "s" * 40}
    assert d("GET", "/reglages", **bon)[0] == 200 and "demo" in json.loads(d("GET", "/api/etat", **bon)[1])
    assert d("GET", "/", Host="autre.fr", X_DashWatt_Proxy="s" * 40)[0] == 403
    assert d("POST", "/api/effacer", '{"tout": true}', X_DashWatt="1", **bon)[0] == 200 and s.recu == ["effacer"]
    web("dix-caracteres", "voiture.exemple.fr", "s" * 40)          # les deux à la fois : permis


def test_essais_limites(web):
    _, d = web("un-long-mot-de-passe")
    codes = [d("POST", "/api/entrer", '{"mot": "x"}', X_DashWatt="1")[0] for _ in range(12)]
    assert codes[:10] == [401] * 10 and codes[10:] == [429] * 2


@pytest.mark.parametrize("texte,bon", [
    ("mymap://oauth2redirect/fr?code=12345678-1234-1234-1234-123456789abc&state=z", True),
    (" 12345678-1234-1234-1234-123456789ABC ", True), ("https://exemple/?code=court", False), ("", False)])
def test_code_colle(texte, bon):
    assert bool(serveur.lire_code(texte)) == bon


def test_fichiers_controles_avant_d_etre_gardes(web):
    _, d = web()
    assert d("POST", "/api/export", "a;b\n1;2", X_DashWatt="1")[0] == 400 and not chemins.EXPORT.exists()
    assert "Colonnes manquantes" in d("POST", "/api/factures", "date;debut\n", X_DashWatt="1")[1].decode()


def test_alerte(web):
    """Activer, retirer, essayer : jamais vers une autre adresse qu'un service de notification, et sans rien renvoyer de l'abonnement."""
    s, d = web()
    def agir(**x):
        return d("POST", "/api/alerte", json.dumps(x), X_DashWatt="1")[0]
    ab = {"endpoint": "https://fcm.googleapis.com/fcm/send/secret", "keys": {"p256dh": "BA" + "A" * 85, "auth": "A" * 22}}
    assert agir(action="preparer") == 200 and agir(action="activer", abonnement=ab) == 200
    assert s.recu == [("ajouter", {"endpoint": ab["endpoint"], "p256dh": ab["keys"]["p256dh"], "auth": ab["keys"]["auth"]})]
    assert agir(action="activer", abonnement={**ab, "endpoint": "https://127.0.0.1/"}) == 400 and agir(action="activer") == 400 and agir() == 400
    assert agir(action="essayer", appareil="a1") == 200 and agir(action="essayer", appareil="a1") == 429
    assert agir(action="retirer", appareil="a1") == 200 and s.recu[-1] == ("retirer", {"a1"})
    assert d("POST", "/api/alerte", "{}")[0] == 403
    chemins.ALERTES.write_text(json.dumps({"cle": "PRIVEE", "publique": "Q", "abonnements": [{"endpoint": ab["endpoint"], "p256dh": "", "auth": ""}]}))
    dit = d("GET", "/api/etat")[1].decode()
    chemins.ALERTES.unlink()
    assert "PRIVEE" not in dit and "secret" not in dit and json.loads(dit)["alertes"]["cle"] == "Q" and len(json.loads(dit)["alertes"]["appareils"][0]) == 16
