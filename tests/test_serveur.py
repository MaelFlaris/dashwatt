"""Ce qui sort, ce qui ne sort pas, et qui peut agir."""
import http.client
import json
import threading

import pytest

import alerte
import chemins
import serveur


class Sup:
    def __init__(self):
        self.memo, self.en_cours, self.verrou, self.reveil, self.recu = {"etat": "ok"}, None, threading.RLock(), threading.Event(), []

    def relier(self, ident, garder):
        self.recu.append((ident, garder))

    def effacer(self):
        self.recu.append("effacer")

    def delier(self):
        self.recu.append("delier")

    def preparer_a_la_main(self):
        self.recu.append("preparer")
        self.en_attente = {"url": "https://exemple/?state=ETAT", "state": "ETAT"}

    en_attente = None

    def attente(self):
        return self.en_attente

    def finir_a_la_main(self, code):
        self.recu.append(code)

    def restaurable(self):
        return None

    def restaurer(self):
        self.recu.append("restaurer")
        return True

    def remplacer(self, chemin, texte):
        self.recu.append(chemin.name)

    def ajouter_appareil(self, x, qui):
        self.recu.append(("ajouter", x))

    def cle_alertes(self):
        return "Q"

    def changer_alertes(self, f, x):
        self.recu.append((f.__name__, x))

    def notifier(self, titre, texte, seulement=None):
        self.recu.append(seulement)
        return seulement == {alerte.empreinte(ADRESSE)}


ADRESSE = "https://fcm.googleapis.com/fcm/send/secret"
CODE = "12345678-1234-1234-1234-123456789abc"


@pytest.fixture
def web(monkeypatch):
    chemins.preparer()
    ouverts = []

    def ouvrir(passe="", hotes="", secret="", utilisateurs="", confirmation=""):
        monkeypatch.setenv("DASHWATT_UTILISATEURS", utilisateurs)
        monkeypatch.setenv("DASHWATT_CONFIRMATION", confirmation)
        monkeypatch.setenv("DASHWATT_PROXY_SECRET", secret)
        monkeypatch.setenv("DASHWATT_MOT_DE_PASSE", passe)
        monkeypatch.setenv("DASHWATT_HOTES", hotes)
        s = Sup()
        w = serveur.creer(s, port=0, ecoute="127.0.0.1")
        threading.Thread(target=w.serve_forever, daemon=True).start()
        ouverts.append(w)

        def demander(methode, chemin, corps=None, **e):
            c = http.client.HTTPConnection("127.0.0.1", w.server_port, timeout=5)
            e = {k.replace("_", "-"): v for k, v in ({"Origin": "http://localhost"} | e if methode == "POST" else e).items() if v is not None}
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
    for origine in ("https://mechant.example", "null", "", None, "http://[", "http://localhost.mechant.example"):
        assert d("POST", "/api/connexion", corps, X_DashWatt="1", Origin=origine)[0] == 403, origine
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
    assert d("POST", "/api/delier", "{}", X_DashWatt="1", **H)[0] == 401 == d("POST", "/api/confirmer", '{"mot": "un-long-mot-de-passe"}', X_DashWatt="1", **H)[0]
    assert d("POST", "/api/entrer", '{"mot": "faux"}', X_DashWatt="1", **H)[0] == 401
    r = d("POST", "/api/entrer", '{"mot": "un-long-mot-de-passe"}', X_DashWatt="1", X_Forwarded_Proto="https", **H)
    c = r[2]["Set-Cookie"]
    assert r[0] == 200 and all(x in c for x in ("HttpOnly", "Secure", "SameSite=Strict"))
    assert b"jeton" in d("GET", "/api/etat", Cookie=c.split(";")[0], **H)[1]
    assert d("GET", "/api/etat", Cookie=c.split(";")[0][:-1] + "x", **H)[1] == b'{"entrer": true}'


def test_proxy_qui_authentifie_deja(web):
    """Sans le secret du proxy, rien ne sort : ni la page, ni l'état, ni une action. Avec lui, pas de deuxième mot de passe."""
    with pytest.raises(SystemExit):
        web("", "voiture.exemple.fr", "court", "moi")
    with pytest.raises(SystemExit):
        web("", "voiture.exemple.fr", "s" * 40)                                          # le secret ne dit pas qui demande
    s, d = web("", "voiture.exemple.fr", "s" * 40, "moi")
    ici = {"Host": "voiture.exemple.fr"}
    for faux in ({}, {"X-DashWatt-Proxy": "s" * 39}, {"X-DashWatt-Proxy": "é"}):
        for c in ("/", "/reglages", "/api/etat", "/donnees.json", "/style.css"):
            assert d("GET", c, **ici, **faux)[:2] == (403, b"{}")
        assert d("POST", "/api/effacer", '{"tout": true}', X_DashWatt="1", **ici, **faux)[0] == 403
    assert not s.recu and d("GET", "/healthz")[0] == 200
    bon = {**ici, "X-DashWatt-Proxy": "s" * 40, "Remote-User": "moi"}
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
    (" mymap://oauth2redirect/fr?state=z&code=12345678-1234-1234-1234-123456789ABC ", True), ("12345678-1234-1234-1234-123456789abc", False),
    ("mymap://oauth2redirect/fr?code=12345678-1234-1234-1234-123456789abc", False), ("https://exemple/?code=court&state=z", False), ("http://[", False), ("", False)])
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
    ab = {"endpoint": ADRESSE, "keys": {"p256dh": "BA" + "A" * 85, "auth": "A" * 22}}
    assert agir(action="preparer") == 200 and agir(action="activer", abonnement=ab) == 200
    assert agir(action="essayer", adresse=ADRESSE) == 404 == agir(action="retirer", adresse=ADRESSE)
    chemins.ALERTES.write_text(json.dumps({"abonnements": [{"endpoint": ADRESSE}]}))
    assert s.recu == [("ajouter", {"endpoint": ab["endpoint"], "p256dh": ab["keys"]["p256dh"], "auth": ab["keys"]["auth"]})]
    assert agir(action="activer", abonnement={**ab, "endpoint": "https://127.0.0.1/"}) == 400 and agir(action="activer") == 400 and agir() == 400
    assert agir(action="essayer", adresse=ADRESSE) == 200 and agir(action="essayer", adresse=ADRESSE) == 429
    assert agir(action="retirer", adresse=ADRESSE) == 200 and s.recu[-1] == ("retirer", {alerte.empreinte(ADRESSE)})
    n = len(s.recu)
    assert agir(action="retirer", appareil=alerte.empreinte(ADRESSE)) == 404 == agir(action="retirer", adresse=alerte.empreinte(ADRESSE)) and len(s.recu) == n      # l'empreinte affichée ne suffit pas
    assert d("POST", "/api/alerte", "{}")[0] == 403
    chemins.ALERTES.write_text(json.dumps({"cle": "PRIVEE", "publique": "Q", "abonnements": [{"endpoint": ab["endpoint"], "p256dh": "", "auth": ""}]}))
    dit = d("GET", "/api/etat")[1].decode()
    chemins.ALERTES.unlink()
    assert "PRIVEE" not in dit and "secret" not in dit and json.loads(dit)["alertes"] == {"nombre": 1, "ici": False} and alerte.empreinte(ADRESSE) not in dit


def test_seuls_les_comptes_autorises_du_proxy(web):
    """Une session valide sur le proxy ne suffit pas : ni pour lire, ni pour agir."""
    with pytest.raises(SystemExit):
        web(utilisateurs="moi")                                                          # sans secret du proxy, l'en-tête ne prouve rien
    s, d = web("", "voiture.exemple.fr", "s" * 40, "moi, elle")
    H = {"Host": "voiture.exemple.fr", "X-DashWatt-Proxy": "s" * 40}
    for qui in (None, "", "autre", "Moi", "moi,elle", "moi "[::-1] + "x"):
        for c in ("/", "/reglages", "/api/etat", "/donnees.json", "/etat.json"):
            assert d("GET", c, **H, Remote_User=qui)[0] == 403, (qui, c)
        assert d("POST", "/api/effacer", '{"tout": true}', X_DashWatt="1", **H, Remote_User=qui)[0] == 403
    assert not s.recu and d("GET", "/api/etat", **H, Remote_User="elle")[0] == 200
    assert d("GET", "/api/etat", Host="voiture.exemple.fr", Remote_User="moi")[0] == 403   # le nom sans le secret


SENSIBLES = [("connexion", {"marque": "peugeot", "pays": "fr", "email": "a@b.fr", "mot_de_passe": "x"}), ("manuel", {}), ("delier", {}), ("restaurer", {}), ("reglages", {}), ("effacer", {"tout": True}),
             ("export", "date;heure de départ;durée;distance;kilométrage"), ("factures", "date;debut;fin;energie_kwh;cout_eur;reseau;code_postal"),
             ("alerte", {"action": "activer", "abonnement": {"endpoint": ADRESSE, "keys": {"p256dh": "BA" + "A" * 85, "auth": "A" * 22}}}), ("alerte", {"action": "seul"}), ("alerte", {"action": "retirer"}), ("alerte", {"action": "essayer"}), ("alerte", {"action": "preparer"}), ("alerte", {"action": "autre"})]


@pytest.mark.parametrize("action,corps", SENSIBLES[:-4])
def test_une_session_ne_suffit_pas_pour_une_action_sensible(web, action, corps):
    s, d = web(confirmation="un-autre-mot")
    corps = corps if isinstance(corps, str) else json.dumps(corps)
    def agir(accord=None):
        return d("POST", f"/api/{action}", corps.encode(), X_DashWatt="1", X_DashWatt_Accord=accord)[0]
    assert agir() == 403 == agir("") == agir("x" * 43) and not s.recu
    assert d("POST", "/api/confirmer", '{"mot": "faux"}', X_DashWatt="1")[0] == 401
    accord = json.loads(d("POST", "/api/confirmer", '{"mot": "un-autre-mot"}', X_DashWatt="1")[1])["accord"]
    assert agir(accord) == 200 and agir(accord) == 403                                  # une seule fois
    assert json.loads(d("GET", "/api/etat")[1])["confirmer"] is True


def test_autorisation_liee_au_compte_courte_et_rendue_si_rien_n_est_fait(web, monkeypatch):
    s, d = web("", "voiture.exemple.fr", "s" * 40, "moi,elle", "un-autre-mot")
    H = {"Host": "voiture.exemple.fr", "X-DashWatt-Proxy": "s" * 40, "X-DashWatt": "1"}
    def accord(qui):
        return json.loads(d("POST", "/api/confirmer", '{"mot": "un-autre-mot"}', **H, Remote_User=qui)[1])["accord"]
    def effacer(a, qui, corps='{"tout": true}'):
        return d("POST", "/api/effacer", corps, **H, Remote_User=qui, X_DashWatt_Accord=a)[0]
    assert effacer(accord("moi"), "elle") == 403 and not s.recu
    a = accord("moi")
    assert effacer(a, "moi", "{}") == 400 and effacer(a, "moi") == 200
    a, t = accord("moi"), serveur.time.monotonic()
    monkeypatch.setattr(serveur.time, "monotonic", lambda: t + 121)
    assert effacer(a, "moi") == 403
    with pytest.raises(SystemExit):
        web(confirmation="court")


def test_sans_confirmation_aucune_action_ne_reussit(web):
    """Toutes les routes, avec une session valide et rien d'autre : aucune ne répond 200, sauf quitter."""
    s, d = web(confirmation="un-autre-mot")
    for c in ("connexion", "code", "manuel", "delier", "effacer", "restaurer", "alerte", "reglages", "export", "factures", "confirmer", "entrer"):
        for corps in ("{}", '{"tout": true}', '{"action": "preparer"}', '{"action": "retirer"}', '{"action": "essayer"}', "a;b"):
            assert d("POST", f"/api/{c}", corps, X_DashWatt="1")[0] != 200, (c, corps)
    assert not s.recu


def test_confirmation_essais_limites_par_adresse(web):
    """Un visiteur qui se trompe dix fois ne bloque que lui ; il ne se fait pas passer pour un autre."""
    _, d = web("", "voiture.exemple.fr", "s" * 40, "moi", "un-autre-mot")
    def essai(mot, adresse):
        return d("POST", "/api/confirmer", json.dumps({"mot": mot}), X_DashWatt="1", X_DashWatt_Proxy="s" * 40, Host="voiture.exemple.fr", Remote_User="moi", X_Forwarded_For=adresse)[0]
    assert [essai("x", f"198.51.100.{n}, 203.0.113.9") for n in range(11)] == [401] * 10 + [429]
    assert essai("un-autre-mot", "203.0.113.9") == 429 and essai("un-autre-mot", "203.0.113.10") == 200
    assert [essai("x", f"2001:db8::{n}") for n in range(1, 12)] == [401] * 10 + [429] and essai("un-autre-mot", "2001:db8:0:1::1") == 200
    _, d = web(confirmation="un-autre-mot")                                              # sans proxy connu, l'en-tête ne compte pas
    assert [d("POST", "/api/confirmer", '{"mot": "x"}', X_DashWatt="1", X_Forwarded_For=f"203.0.113.{n}")[0] for n in range(11)] == [401] * 10 + [429]


def test_connexion_manuelle_reservee_a_qui_l_a_demandee(web):
    """Ni un autre navigateur, ni la réponse d'une autre demande, ni deux fois."""
    s, d = web()
    def finir(state="ETAT", cookie=None):
        return d("POST", "/api/code", json.dumps({"code": f"mymap://oauth2redirect/fr?code={CODE}&state={state}"}), X_DashWatt="1", Cookie=cookie)[0]
    assert finir() == 403
    r = d("POST", "/api/manuel", "{}", X_DashWatt="1", X_Forwarded_Proto="https")
    c = r[2]["Set-Cookie"]
    assert all(x in c for x in ("dashwatt-liaison=", "HttpOnly", "Secure", "SameSite=Strict")) and json.loads(r[1])["a_la_main"] is None
    c = c.split(";")[0]
    assert json.loads(d("GET", "/api/etat")[1])["a_la_main"] is None and "ETAT" in json.loads(d("GET", "/api/etat", Cookie=c)[1])["a_la_main"]
    assert finir() == 403 == finir(cookie=c[:-1] + ("a" if c[-1] != "a" else "b"))
    assert finir("AUTRE", c) == 400 == finir("", c) and CODE not in s.recu
    assert finir(cookie=c) == 200 and finir(cookie=c) == 403 and s.recu.count(CODE) == 1


def test_journal_sans_contenu(web):
    chemins.JOURNAL.unlink(missing_ok=True)
    _, d = web("", "voiture.exemple.fr", "s" * 40, "moi", "un-autre-mot")
    H = {"Host": "voiture.exemple.fr", "X-DashWatt-Proxy": "s" * 40, "X-DashWatt": "1"}
    a = json.loads(d("POST", "/api/confirmer", '{"mot": "un-autre-mot"}', **H, Remote_User="moi")[1])["accord"]
    d("POST", "/api/connexion", json.dumps(SENSIBLES[0][1]), **H, Remote_User="moi", X_DashWatt_Accord=a)
    d("POST", "/api/effacer", '{"tout": true}', **H, Remote_User="in trus")
    dit = chemins.JOURNAL.read_text()
    assert "moi connexion : fait" in dit and "in?trus /api/effacer : refusé (403)" in dit and "a@b.fr" not in dit
    assert chemins.JOURNAL.stat().st_mode & 0o777 == 0o600
    chemins.JOURNAL.unlink()


def test_l_en_tete_statique_ne_change_rien_sans_autorisation(web):
    """L'en-tête statique ne vaut pas autorisation : même demande avec et sans X-DashWatt, corps vide, faux ou valable. Une seule réponse, et rien n'est lu ni fait."""
    s, d = web("", "voiture.exemple.fr", "s" * 40, "moi", "un-autre-mot")
    H = {"Host": "voiture.exemple.fr", "X-DashWatt-Proxy": "s" * 40, "Remote-User": "moi"}
    valables = {**{a: c for a, c in SENSIBLES if a != "alerte"}, "code": {"code": f"mymap://oauth2redirect/fr?code={CODE}&state=ETAT"}}
    s.en_attente = {"url": "https://exemple/?state=ETAT", "state": "ETAT"}                # même avec une connexion en attente
    for action, bon in valables.items():
        vus = {d("POST", f"/api/{action}", (c if isinstance(c, str) else json.dumps(c)).encode(), **H, **e)[:2]
               for c in ({}, {"code": "pas-un-uuid"}, "pas;un;csv", bon)
               for e in ({}, {"X-DashWatt": "1"}, {"Origin": None}, {"X-DashWatt": "1", "Origin": None}, {"X-DashWatt": "1", "X-DashWatt-Accord": "x" * 43})}
        assert len(vus) == 1 and {v[0] for v in vus} == {403}, (action, vus)
    assert not s.recu
    a = json.loads(d("POST", "/api/confirmer", '{"mot": "un-autre-mot"}', X_DashWatt="1", **H)[1])["accord"]
    assert d("POST", "/api/connexion", json.dumps(valables["connexion"]), **H, X_DashWatt_Accord=a)[0] == 403            # l'inverse : autorisé, mais envoyé par un autre site
    assert d("POST", "/api/connexion", json.dumps(valables["connexion"]), X_DashWatt="1", X_DashWatt_Accord=a, **H)[0] == 200 and len(s.recu) == 1


def test_connexion_en_amont_sans_mot_de_passe_ici(web):
    """Le compte transmis par le proxy suffit, et lui seul : ni un autre compte, ni un autre site, ni un voisin du réseau."""
    for action, corps in SENSIBLES[:-4]:
        corps = (corps if isinstance(corps, str) else json.dumps(corps)).encode()
        s, d = web("", "voiture.exemple.fr", "s" * 40, "moi")
        H = {"Host": "voiture.exemple.fr", "X-DashWatt-Proxy": "s" * 40, "Remote-User": "moi", "X-DashWatt": "1", "Origin": "https://voiture.exemple.fr"}
        for change in ({"Remote-User": "autre"}, {"Remote-User": None}, {"X-DashWatt-Proxy": None}, {"X-DashWatt": None}, {"Origin": None}, {"Origin": "https://mechant.example"}, {"Sec-Fetch-Site": "cross-site"}):
            assert d("POST", f"/api/{action}", corps, **{**H, **change})[0] == 403, (action, change)
        assert not s.recu and json.loads(d("GET", "/api/etat", **{k: v for k, v in H.items() if k != "Origin"})[1])["confirmer"] is False
        assert d("POST", f"/api/{action}", corps, **H)[0] == 200, action
    assert d("POST", "/api/confirmer", '{"mot": ""}', **H)[0] == 404


AUTRE = "https://updates.push.services.mozilla.com/wpush/autre"
BON = {"endpoint": AUTRE, "keys": {"p256dh": "BA" + "A" * 85, "auth": "A" * 22}}


def test_alerte_rien_sans_autorisation(web):
    """L'en-tête statique ne vaut pas autorisation : chaque action, avec et sans X-DashWatt, corps faux ou valable. Une seule réponse, rien de fait, rien de lu."""
    s, d = web("", "voiture.exemple.fr", "s" * 40, "moi, elle", "un-autre-mot")
    chemins.ALERTES.write_text(json.dumps({"cle": "PRIVEE", "publique": "CLE", "abonnements": [{"endpoint": ADRESSE, "qui": "moi"}]}))
    H = {"Host": "voiture.exemple.fr", "X-DashWatt-Proxy": "s" * 40, "Remote-User": "elle"}
    corps = ["", "pas du json", "[]", *(json.dumps(x) for x in ({"action": "preparer"}, {"action": "autre"}, {"action": "activer"}, {"action": "activer", "abonnement": BON}, {"action": "seul"}, {"action": ["x"]},
             {"action": "retirer", "appareil": alerte.empreinte(ADRESSE)}, {"action": "retirer", "adresse": alerte.empreinte(ADRESSE)}, {"action": "essayer"}, {"action": "retirer", "adresse": ADRESSE}, {"action": "essayer", "adresse": ADRESSE}))]
    vus = {d("POST", "/api/alerte", c, **H, **e)[:2] for c in corps for e in ({}, {"X-DashWatt": "1"}, {"X-DashWatt": "1", "Origin": None}, {"X-DashWatt": "1", "X-DashWatt-Accord": "x" * 43})}
    assert len(vus) == 1 and {v[0] for v in vus} == {403} and not s.recu, vus               # même avec l'adresse : cet appareil est celui d'un autre compte
    for qui, appareil, attendu in (("elle", alerte.empreinte(ADRESSE), {"nombre": 0, "ici": False}), ("moi", "", {"nombre": 1, "ici": False}), ("moi", alerte.empreinte(ADRESSE), {"nombre": 1, "ici": True})):
        dit = d("GET", f"/api/etat?appareil={appareil}", **{**H, "Remote-User": qui})[1].decode()
        assert json.loads(dit)["alertes"] == attendu and "CLE" not in dit and alerte.empreinte(ADRESSE) not in dit
    moi = {**H, "Remote-User": "moi", "X-DashWatt": "1"}
    assert d("POST", "/api/alerte", json.dumps({"action": "retirer", "adresse": ADRESSE}), **moi, Sec_Fetch_Site="cross-site")[0] == 403 and not s.recu
    assert d("POST", "/api/alerte", json.dumps({"action": "retirer", "adresse": ADRESSE}), **moi, Sec_Fetch_Site="same-origin")[0] == 200 and s.recu == [("retirer", {alerte.empreinte(ADRESSE)})]
    chemins.ALERTES.unlink()


def test_alerte_une_confirmation_pour_preparer_et_activer(web):
    s, d = web(confirmation="un-autre-mot")
    a = json.loads(d("POST", "/api/confirmer", '{"mot": "un-autre-mot"}', X_DashWatt="1")[1])["accord"]
    def agir(**x):
        return d("POST", "/api/alerte", json.dumps(x), X_DashWatt="1", X_DashWatt_Accord=a)[:2]
    assert agir(action="preparer") == (200, b'{"cle": "Q"}') and agir(action="activer", abonnement=BON)[0] == 200 and agir(action="activer", abonnement=BON)[0] == 403


LECTURES = ("/donnees.json", "/etat.json", "/bornes.json", "/evenements.json", "/places.json", "/previsions.json", "/routes.json", "/app.js", "/index.html", "/", "/rues/15014.json")


def test_lecture_refusee_avec_la_seule_session_du_proxy(web):
    """Compte autorisé, secret du proxy, et rien d'autre. Aucune donnée ne sort."""
    s, d = web("le-mot-de-la-page", "voiture.exemple.fr", "s" * 40, "moi, elle")
    chemins.JOURNAL.unlink(missing_ok=True)
    (chemins.PAGE / "donnees.json").write_text('{"journal": ["prive"]}')
    H = {"Host": "voiture.exemple.fr", "X-DashWatt-Proxy": "s" * 40, "Remote-User": "moi", "X-Forwarded-For": "203.0.113.9"}
    for c in LECTURES:
        for methode in ("GET", "HEAD"):
            for plus in ({}, {"X-DashWatt": "1"}, {"Cookie": "dashwatt=1.%s" % ("0" * 64)}, {"Cookie": "session_du_proxy=volee"}):
                code, corps, _ = d(methode, c, **H, **plus)
                assert code in (401, 302) and b"prive" not in corps, (c, plus)
    assert d("GET", "/api/etat", **H)[:2] == (401, b'{"entrer": true}') and "lecture" not in (chemins.JOURNAL.read_text() if chemins.JOURNAL.exists() else "")
    c = d("POST", "/api/entrer", '{"mot": "le-mot-de-la-page"}', X_DashWatt="1", **H)[2]["Set-Cookie"]
    assert f"Max-Age={30 * 86400}" in c
    H["Cookie"] = c.split(";")[0]
    assert d("GET", "/donnees.json", **H)[0] == 200 == d("GET", "/donnees.json", **H)[0] and json.loads(d("GET", "/api/etat", **H)[1])["verrou"] is True
    assert d("GET", "/donnees.json", **{**H, "Remote-User": "elle"})[0] == 401                # la session d'un compte ne sert pas à un autre
    assert d("GET", "/donnees.json", **{**H, "Remote-User": "autre"})[0] == 403
    assert chemins.JOURNAL.read_text().count("moi lecture : depuis 203.0.113.9") == 1
    (chemins.PAGE / "donnees.json").unlink()
    chemins.JOURNAL.unlink()
