"""L'alerte avant 80 % : au bon moment, une seule fois, et vers les seuls services de notification."""
import base64
import json
import re
import shutil
import subprocess
from datetime import datetime, timedelta, timezone

import pytest

import alerte
import chemins
import superviseur

T0 = datetime(2027, 1, 1, 12, 0, tzinfo=timezone.utc)
CLE = base64.urlsafe_b64encode(b"\x04" + b"a" * 64).decode().rstrip("=")
AUTH = base64.urlsafe_b64encode(b"b" * 16).decode().rstrip("=")


def r(minute, niveau, charge="InProgress", mode="Quick", km=1000.0):
    return {"t": f"{T0 + timedelta(minutes=minute):%Y-%m-%dT%H:%M:%SZ}", "niveau": float(niveau), "km": km, "charge": charge, "mode": mode}


def derouler(L, memo=None, retard=0.2):
    """Rejoue la recharge relevé par relevé ; renvoie [(minute, drapeau, texte)]."""
    memo, dit = memo or {}, []
    for i in range(1, len(L) + 1):
        t = alerte.quand(L[i - 1])
        memo, a = alerte.decider(L[:i], memo, t + timedelta(minutes=retard))
        if a:
            memo[a[0]] = True
            dit.append((round((t - T0).total_seconds() / 60), a[0], a[2]))
    return dit, memo


def test_borne_rapide():
    dit, _ = derouler([r(-30, 40, "Disconnected")] + [r(m, int(50 + 1.5 * m)) for m in range(30)])       # 80 % à la 20e minute
    assert [d[1] for d in dit] == ["bientot", "atteint"]
    assert 14 <= dit[0][0] <= 16 and re.search("80 % dans [56] min environ", dit[0][2]) and dit[1][0] == 20


def test_prise_lente():
    dit, _ = derouler([r(m, int(70 + m / 4), mode="Slow") for m in range(60)])                            # 80 % à la 40e minute
    assert [d[1] for d in dit] == ["bientot", "atteint"] and 34 <= dit[0][0] <= 38 and dit[1][0] == 40


def test_rien_si_elle_part_de_haut():
    assert derouler([r(m, 80 + m) for m in range(10)])[0] == []
    assert [d[1] for d in derouler([r(m, 79 + m) for m in range(10)])[0]] == ["atteint"]


def test_une_coupure_breve_ne_relance_pas():
    L = [r(m, 70 + m) for m in range(8)] + [r(8, 78, "Stopped"), r(9, 78, "Stopped")] + [r(m, 68 + m) for m in range(10, 16)]
    assert [d[1] for d in derouler(L)[0]] == ["bientot", "atteint"]


def test_une_recharge_suivante_previent_de_nouveau():
    A = [r(m, 70 + m) for m in range(12)]
    B = [r(200, 60, "Disconnected", km=1100), *(r(300 + m, 70 + m, km=1100) for m in range(12))]
    assert [d[1] for d in derouler(A + B)[0]] == ["bientot", "atteint"] * 2
    sans_releve_entre = A + B[1:]
    assert [d[1] for d in derouler(sans_releve_entre)[0]] == ["bientot", "atteint"] * 2


def test_debranchee_ou_muette():
    L = [r(m, 70 + m) for m in range(4)]
    assert alerte.decider(L + [r(4, 74, "Disconnected")], {}, T0 + timedelta(minutes=5))[1] is None
    assert alerte.decider(L, {}, T0 + timedelta(minutes=30))[1] is None                                      # plus de nouvelles : on ne devine pas
    assert alerte.decider([], {}, T0) == ({}, None)


def test_memoire_apres_redemarrage():
    """La fin du fichier ne remonte pas au branchement : le départ reste celui d'origine."""
    L = [r(m, int(70 + m / 4), mode="Slow") for m in range(60)]
    _, memo = derouler(L[:39])
    assert memo["depart"] == 70 and memo["bientot"]
    assert [d[1] for d in derouler(L[35:], memo)[0]] == ["atteint"]


def test_fichier_abime(tmp_path):
    f = tmp_path / "r.jsonl"
    f.write_text(json.dumps(r(0, 50)) + '\n{"t":"2027\n[]\n{"t":null,"niveau":1,"km":2}\n' + json.dumps(r(1, 51)) + '\n{"t":"20')
    assert [x["niveau"] for x in alerte.derniers(f)] == [50, 51]


@pytest.mark.parametrize("adresse", ["http://fcm.googleapis.com/x", "https://127.0.0.1/x", "https://fcm.googleapis.com.pirate.fr/x", "https://fcm.googleapis.com:8443/x",
                                     "https://a@fcm.googleapis.com/x", "https://push.apple.com.x/", "https://pirate.fr/?fcm.googleapis.com", "https://fcm.googleapis.com/" + "x" * 1000, None, 3])
def test_adresses_refusees(adresse):
    with pytest.raises(ValueError):
        alerte.controler({"endpoint": adresse, "keys": {"p256dh": CLE, "auth": AUTH}})


def test_abonnements():
    def ab(n, hote="fcm.googleapis.com"):
        return alerte.controler({"endpoint": f"https://{hote}/{n}", "expirationTime": None, "keys": {"p256dh": CLE, "auth": AUTH}})
    for h in ("updates.push.services.mozilla.com", "web.push.apple.com", "db5p.notify.windows.com"):
        ab(1, h)
    for mauvais in ({}, None, [], {"endpoint": "https://fcm.googleapis.com/1", "keys": {"p256dh": AUTH, "auth": AUTH}}):
        with pytest.raises(ValueError):
            alerte.controler(mauvais)
    x = {"cle": "k"}
    for n in [*range(10), 9]:
        x = alerte.ajouter(x, ab(n))
    with pytest.raises(alerte.Complet):                                       # jamais à la place d'un appareil déjà abonné
        alerte.ajouter(x, ab(10))
    assert len(x["abonnements"]) == 10 and x["cle"] == "k" and x["abonnements"][-1]["endpoint"].endswith("/9")
    neuf = {alerte.empreinte("https://fcm.googleapis.com/9")}
    assert len(alerte.retirer(x, neuf)["abonnements"]) == 9 and alerte.ajouter({}, ab(1), "moi")["abonnements"][0]["qui"] == "moi"


@pytest.fixture
def sup(monkeypatch):
    chemins.preparer()
    for f in (chemins.ALERTES, chemins.RELEVES):
        f.unlink(missing_ok=True)
    s, envois = superviseur.Superviseur(), []
    s.codes = [201]
    monkeypatch.setattr(s, "pousser", lambda action, entree=None: {"cle": "P", "publique": "Q"} if action == "cle" else envois.append(entree["message"]["titre"]) or {"codes": s.codes})
    yield s, envois
    for f in (chemins.ALERTES, chemins.RELEVES):
        f.unlink(missing_ok=True)


def test_superviseur(sup):
    s, envois = sup
    L = [r(m, 70 + m) for m in range(12)]
    def jouer(n):
        chemins.RELEVES.write_text("\n".join(map(json.dumps, L[:n])) + "\n")
        s.surveiller_recharge(alerte.quand(L[n - 1]) + timedelta(seconds=10))
    jouer(7)
    assert envois == [] and not chemins.ALERTES.exists()                     # personne à prévenir
    assert s.cle_alertes() == "Q" == s.cle_alertes() and chemins.ALERTES.stat().st_mode & 0o777 == 0o600
    s.changer_alertes(alerte.ajouter, {"endpoint": "https://fcm.googleapis.com/1", "p256dh": CLE, "auth": AUTH})
    s.codes = [503]
    jouer(7)
    s.codes = [201]
    jouer(7)
    jouer(8)
    assert envois == ["Bientôt 80 %"] * 2                                     # le premier envoi a échoué, le deuxième est passé, pas de troisième
    jouer(11)
    jouer(12)
    assert envois[2:] == ["Batterie à 80 %"]
    s.codes = [410]
    assert s.notifier("x", "y") == 0 and alerte.lire()["abonnements"] == []    # l'appareil n'existe plus
    s.effacer()
    assert not chemins.ALERTES.exists()


def test_les_autres_appareils_sont_prevenus_d_un_ajout(sup, monkeypatch):
    s, _ = sup
    dits = []
    monkeypatch.setattr(superviseur.threading, "Thread", lambda target, args, daemon: type("T", (), {"start": lambda _: dits.append((target.__name__, *args[1:]))})())
    L = [{"endpoint": f"https://fcm.googleapis.com/{n}", "p256dh": CLE, "auth": AUTH} for n in (1, 2)]
    s.ajouter_appareil(L[0], "")
    s.changer_alertes(alerte.ajouter, {**L[0], "endpoint": "https://fcm.googleapis.com/9"}, "un autre compte")
    assert dits == []
    s.ajouter_appareil(L[1], "")
    s.ajouter_appareil(L[1], "")
    assert dits == [("notifier", "Nouvel appareil ajouté.", {alerte.empreinte(L[0]["endpoint"])})] * 2


def test_un_compte_retire_ne_recoit_plus_rien(sup, monkeypatch):
    s, envois = sup
    monkeypatch.setenv("DASHWATT_UTILISATEURS", "moi")
    s.cle_alertes()
    L = [{"endpoint": f"https://fcm.googleapis.com/{n}", "p256dh": CLE, "auth": AUTH} for n in (1, 2)]
    chemins.ALERTES.write_text(json.dumps({**alerte.lire(), "abonnements": [L[0]]}))
    assert s.notifier("x", "y") == 0 and not envois                            # abonné avant qu'on note le compte, pas encore attribué
    s.changer_alertes(alerte.attribuer)
    s.changer_alertes(alerte.ajouter, L[1], "parti")
    vus = []
    monkeypatch.setattr(s, "pousser", lambda action, entree: vus.append([a["endpoint"][-1] for a in entree["abonnements"]]) or {"codes": [201]})
    assert s.notifier("x", "y") == 1 and vus == [["1"]]
    monkeypatch.setenv("DASHWATT_UTILISATEURS", "moi,elle")
    assert alerte.attribuer({"abonnements": [L[0]]}) == {"abonnements": [L[0]]}        # deux comptes : on ne devine pas


PYTHON = shutil.which("python3", path="/usr/bin")
CHIFFREMENT = PYTHON and subprocess.run([PYTHON, "-c", "import cryptography"], capture_output=True).returncode == 0


@pytest.mark.skipif(not CHIFFREMENT, reason="cryptography absent de ce Python (présent dans l'image)")
def test_chiffrement_conforme_a_la_norme():
    """L'exemple de la RFC 8291, annexe A, et une signature relue avec la clé publique."""
    code = '''
import sys; sys.path.insert(0, sys.argv[1])
import pousser as p
c = p.chiffrer(b"When I grow up, I want to be a watermelon", "BCVxsr7N_eNgVRqvHtD0zTZsEc6-VV-JvLexhqUzORcxaOzi6-AYWXvTBHm4bjyPjs7Vd8pZGH6SRpkNtoIAiw4",
               "BTBZMqHH6r4Tts7J_aSIgg", p.privee("yfWPiYE-n46HLnH0KqZOF1fJJU3MYrct3AELtAQ-oRw"), p.debase("DGv6ra1nlYgDCS1FRnbzlw"))
assert p.b64(c) == ("DGv6ra1nlYgDCS1FRnbzlwAAEABBBP4z9KsN6nGRTbVYI_c7VJSPQTBtkgcy27mlmlMoZIIgDll6e3vCYLocInmYWAmS6TlzAC8wEqKK6PBru3jl7A_"
                    "yl95bQpu6cVPTpK4Mqgkf1CXztLVBSt2Ks3oZwbuwXPXLWyouBWLVWGNWQexSgSxsj_Qulcy4a-fN"), p.b64(c)
n = p.nouvelle(); e = p.signer(p.privee(n["cle"]), "https://fcm.googleapis.com/fcm/send/abc")
j, k = e[len("vapid t="):].split(", k="); assert k == n["publique"]
t, _, s = j.rpartition("."); s = p.debase(s)
from cryptography.hazmat.primitives.asymmetric.utils import encode_dss_signature as enc
p.ec.EllipticCurvePublicKey.from_encoded_point(p.ec.SECP256R1(), p.debase(k)).verify(enc(int.from_bytes(s[:32], "big"), int.from_bytes(s[32:], "big")), t.encode(), p.ec.ECDSA(p.hashes.SHA256()))
assert p.json.loads(p.debase(t.split(".")[1]))["aud"] == "https://fcm.googleapis.com"
'''
    x = subprocess.run([PYTHON, "-I", "-c", code, str(superviseur.RACINE / "moteur")], capture_output=True, text=True)
    assert x.returncode == 0, x.stderr
