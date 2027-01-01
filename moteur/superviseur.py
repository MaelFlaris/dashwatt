#!/usr/bin/env python3
"""
Le chef d'orchestre : un seul programme à lancer. Bibliothèque standard seulement.

  - le collecteur (psa_car_controller), qu'il surveille chaque minute et relance ou reconnecte au besoin (jeton.py) ;
  - la première connexion au compte, demandée depuis la page ;
  - l'archive des trajets, que le constructeur efface au bout de 60 jours environ ;
  - les calculs et les cartes, à leur rythme ;
  - le serveur de la page (serveur.py).

Variables : DASHWATT_DONNEES, DASHWATT_PORT, DASHWATT_MOT_DE_PASSE, DASHWATT_CONFIRMATION, DASHWATT_HOTES, DASHWATT_CARTES (voir README), DASHWATT_DEMO=1 pour un essai sans compte.
"""
import gzip
import hashlib
import json
import os
import shutil
import signal
import subprocess
import sys
import tempfile
import threading
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

RACINE = Path(__file__).resolve().parent.parent
DEMO = os.environ.get("DASHWATT_DEMO") == "1"
if DEMO:                                   # jamais dans les vraies données
    os.environ["DASHWATT_DONNEES"] = tempfile.mkdtemp(prefix="dashwatt-demo-")
for d in ("analyse", "moteur"):
    sys.path.insert(0, str(RACINE / d))
import alerte                               # noqa: E402
import chemins                              # noqa: E402
import corbeille                            # noqa: E402
import jeton                                # noqa: E402
import serveur                              # noqa: E402

PSACC = os.environ.get("DASHWATT_PSACC", "psa-car-controller")
PYTHON_PSA = os.environ.get("DASHWATT_PYTHON_PSA", "python3")
CONFIG, ATTENTE = chemins.COLLECTE / "config.json", chemins.COLLECTE / "connexion-en-attente.json"
BATTEMENT = chemins.COLLECTE / "battement"
A_GARDER = "compte-en-attente.json"         # à côté du compte : les identifiants d'une connexion à finir à la main
ATTENTE_MAX = 600                           # secondes pour finir une connexion à la main


def maintenant():
    return datetime.now(timezone.utc)


def dire(*mots):
    print(f"{datetime.now():%Y-%m-%d %H:%M:%S}", *mots, flush=True)


def sans_secrets(*aussi):
    """L'environnement des programmes lancés ici : ils n'ont pas à connaître les mots de passe de la page."""
    return {k: v for k, v in os.environ.items() if k not in ("DASHWATT_MOT_DE_PASSE", "DASHWATT_PROXY_SECRET", "DASHWATT_CONFIRMATION", *aussi)}


class Collecteur:
    """psa_car_controller en sous-processus. Son journal est lu ligne à ligne : c'est lui qui dit si le jeton est accepté."""

    def __init__(self):
        self.p, self.verdict, self.quand, self.debut = None, None, None, None

    def vivant(self):
        return self.p is not None and self.p.poll() is None

    def demarrer(self):
        self.arreter()
        self.verdict, self.quand, self.debut = None, None, maintenant()
        env = sans_secrets()
        env.update(PYTHONPATH=str(RACINE / "moteur" / "greffe"), DASHWATT_COLLECTE=str(chemins.COLLECTE), PYTHONUNBUFFERED="1")
        # --remote-disable : lecture seule. Ni commande à distance, ni code SMS, ni verrouillage de la voiture.
        self.p = subprocess.Popen([PSACC, "-r", "-R", "1", "--remote-disable", "-l", "127.0.0.1", "-p", "5000"],
                                  cwd=chemins.COLLECTE, env=env, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                                  stderr=subprocess.STDOUT, text=True, errors="replace")
        threading.Thread(target=self._lire, args=(self.p,), daemon=True).start()

    def _lire(self, p):
        for ligne in p.stdout:
            v = jeton.lire_ligne(ligne)
            if v and p is self.p:
                self.verdict, self.quand = v, maintenant()
            elif ligne.startswith(("historique :", "enregistreur", "jeton non rangé", "jeton :", "trop de demandes", "Can't refresh token: serveur", "aucune voiture", "rubriques :", "archive brute :")):
                dire(ligne.strip())          # nos propres messages ; le reste du journal est dans collecte/activity.log

    def arreter(self):
        if self.vivant():
            self.p.terminate()
            try:
                self.p.wait(55)             # il finit d'abord le renouvellement en cours (greffe) : le couper perdrait le jeton
            except subprocess.TimeoutExpired:
                self.p.kill()
                self.p.wait(5)

    def etat(self):
        if not self.vivant():
            return self.verdict if self.verdict in ("mort", "reseau") else "arrete"
        if self.verdict is None:             # rien au bout de 3 min : il est coincé
            return "inconnu" if maintenant() - self.debut < timedelta(minutes=3) else "fige"
        return self.verdict

    def attendre(self, secondes=90):
        fin = time.monotonic() + secondes
        while time.monotonic() < fin and self.verdict is None and self.vivant():
            time.sleep(.5)
        time.sleep(.2)
        return self.etat()


class Superviseur:
    def __init__(self):
        self.collecteur, self.verrou = Collecteur(), threading.RLock()
        self.travail = threading.RLock()     # tenu pendant un calcul : on n'efface pas ce qu'il est en train de lire. Toujours APRÈS verrou
        self.instant = threading.Lock()      # tenu le temps d'écrire le dernier relevé pour la page. Toujours APRÈS travail
        self.appareils = threading.Lock()    # tenu le temps de lire ou d'écrire alertes.json, jamais pendant un envoi
        self.en_cours = None                 # ce qu'on dit à la page pendant une connexion
        self.reveil, self.fin = threading.Event(), threading.Event()
        try:
            self.memo = json.loads(chemins.JETON.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            self.memo = {}

    # --- compte et jeton ---------------------------------------------------

    def noter(self, **k):
        self.memo.update(k)
        chemins.ecrire(chemins.JETON, json.dumps(self.memo, ensure_ascii=False, indent=1))

    def compte(self):
        """(identifiants, date du fichier), ou (None, None)."""
        try:
            return json.loads(chemins.COMPTE.read_text(encoding="utf-8")), chemins.COMPTE.stat().st_mtime
        except (OSError, ValueError):
            return None, None

    def lancer_connexion(self, action, entree=None, delai=300):
        """Un programme à part, avec le Python de psa_car_controller. Renvoie (code, message)."""
        try:
            r = subprocess.run([PYTHON_PSA, str(RACINE / "moteur" / "connexion.py"), action], cwd=chemins.COLLECTE,
                               input=json.dumps(entree or {}), capture_output=True, text=True, timeout=delai,
                               env=sans_secrets("PYTHONPATH"))
            dit = json.loads(r.stdout.strip().splitlines()[-1])
            dire(f"connexion ({action}) : code {r.returncode}", dit.get("detail") or "")
            return r.returncode, dit["message"]
        except subprocess.TimeoutExpired:
            return 3, "Le constructeur ne répond pas. Réessayez plus tard."
        except (OSError, ValueError, IndexError, KeyError):
            return 3, "Échec inattendu de la connexion."

    def _apres(self, code, message):
        """Suites communes à toutes les connexions : c'est le collecteur qui confirme, pas nous."""
        if code == 0:
            self.reconnaitre()
            self.collecteur.demarrer()
            etat = self.collecteur.attendre()
            self.noter(echecs=0 if etat == "ok" else self.memo.get("echecs", 0) + 1, refuse=None, relances=0)
            self.publier(etat)
        elif CONFIG.exists() and not self.collecteur.vivant() and self.memo.get("etat") != "mort":
            self.collecteur.demarrer()
        self.en_cours = None if code == 0 else {"code": code, "message": message}
        self.reveil.set()

    def relier(self, ident, garder):
        """Première connexion, ou changement de compte. En arrière-plan : le navigateur caché prend une minute ou deux."""
        with self.verrou:
            self.en_cours = {"code": None, "message": "Connexion en cours (1 à 2 minutes)."}
            self.collecteur.arreter()
            code, message = self.lancer_connexion("premiere", ident)
            if code == 0:
                self.retenir(ident if garder else None)
            elif code == 4:                      # l'ancien compte reste en place tant que le nouveau n'est pas relié
                chemins.ecrire(chemins.COMPTE.with_name(A_GARDER), json.dumps(ident if garder else None, ensure_ascii=False))
            self._apres(code, message)

    def retenir(self, ident):
        """Les identifiants du compte qui vient d'être relié, ou aucun si l'on n'a pas coché « Rester connecté »."""
        if ident:
            chemins.ecrire(chemins.COMPTE, json.dumps(ident, ensure_ascii=False))
        else:
            chemins.COMPTE.unlink(missing_ok=True)
        chemins.COMPTE.with_name(A_GARDER).unlink(missing_ok=True)

    def attente(self):
        """{url, state} de la connexion à finir à la main, ou None s'il n'y en a pas ou si son délai est passé."""
        try:
            x = json.loads(ATTENTE.read_text(encoding="utf-8"))
            return {"url": x["url"], "state": x["state"]} if 0 <= time.time() - x["quand"] < ATTENTE_MAX else None
        except (OSError, ValueError, LookupError, TypeError):
            return None

    def ranger_attente(self):
        """Une connexion abandonnée ne reste pas : son fichier contient de quoi la finir, et parfois le mot de passe."""
        if self.attente():
            return
        ATTENTE.unlink(missing_ok=True)
        chemins.COMPTE.with_name(A_GARDER).unlink(missing_ok=True)
        if self.en_cours and self.en_cours["code"] == 4:
            self.en_cours = {"code": 3, "message": "Délai dépassé. Recommencez la connexion."}

    def finir_a_la_main(self, code):
        with self.verrou:
            self.collecteur.arreter()
            code, message = self.lancer_connexion("code", {"code": code, "titulaire": chemins.TITULAIRE.read_text(encoding="utf-8").strip() if chemins.TITULAIRE.exists() else None})
            attente = chemins.COMPTE.with_name(A_GARDER)
            if code == 0 and attente.exists():
                self.retenir(json.loads(attente.read_text(encoding="utf-8")))
            attente.unlink(missing_ok=True)
            self._apres(code, message)

    def preparer_a_la_main(self):
        with self.verrou:
            chemins.COMPTE.with_name(A_GARDER).unlink(missing_ok=True)      # même compte : ses identifiants ne changent pas
            _, message = self.lancer_connexion("preparer")
            self.en_cours = {"code": 4, "message": message}

    def reconnaitre(self):
        """Un autre compte que la dernière fois ? Ses trajets ne se mélangent pas aux anciens, qui sont mis de côté."""
        try:
            qui = hashlib.sha256(str(json.loads(CONFIG.read_text(encoding="utf-8"))["customer_id"]).encode()).hexdigest()[:16]
        except (OSError, ValueError, LookupError, TypeError):
            return
        connu = chemins.TITULAIRE.read_text(encoding="utf-8").strip() if chemins.TITULAIRE.exists() else qui
        if connu != qui:
            with self.travail, self.instant:
                ou = chemins.ANCIENS / f"{maintenant():%Y-%m-%d-%H%M%S}"
                ou.mkdir(parents=True, mode=0o700)
                for f in personnels():
                    if f != CONFIG:
                        f.replace(ou / f.name)
                self.memo.pop("import", None)
                self.noter(archives=0)
            dire("autre compte : les trajets du précédent sont dans", ou.name)
        chemins.ecrire(chemins.TITULAIRE, qui)

    def delier(self):
        """Se déconnecter : oublie le compte et le jeton. Les trajets restent, et reprennent à la prochaine connexion."""
        with self.verrou:
            self.collecteur.arreter()
            for f in (chemins.COMPTE, chemins.COMPTE.with_name(A_GARDER), CONFIG, ATTENTE):
                f.unlink(missing_ok=True)
            self.memo, self.en_cours = {"archives": self.memo.get("archives", 0), "import": self.memo.get("import")}, None
            self.publier("vierge")
        self.reveil.set()                    # la page le dit aussitôt

    def effacer(self):
        """Se déconnecter et tout supprimer. Les accès au compte disparaissent aussitôt ; trajets, relevés, factures et réglages restent sept jours à la corbeille."""
        with self.verrou:
            self.collecteur.arreter()
            with self.travail, self.instant:
                with self.appareils:
                    chemins.ALERTES.unlink(missing_ok=True)
                for f in (chemins.COMPTE, chemins.COMPTE.with_name(A_GARDER), CONFIG, ATTENTE, *chemins.COLLECTE.glob(".config-*")):
                    f.unlink(missing_ok=True)
                corbeille.mettre([*personnels(), chemins.TITULAIRE, chemins.REGLAGES, chemins.METEO, chemins.ANCIENS], "tout")
                self.memo, self.en_cours = {}, None
                self.publier("vierge")
            dire("compte effacé, données à la corbeille")

    def restaurable(self):
        """Jusqu'à quand la dernière suppression peut être annulée, ou None. Seulement sur une page vide : rien ne se mélange."""
        x = None if CONFIG.exists() or chemins.HISTORIQUE.exists() else corbeille.derniere()
        return x and x[0].isoformat(timespec="seconds")

    def restaurer(self):
        """Vrai si les données supprimées sont revenues. Le compte, lui, est à reconnecter."""
        with self.verrou, self.travail, self.instant:
            if not self.restaurable():
                return False
            corbeille.remettre(corbeille.derniere()[1])
            self.noter(archives=len(archive(chemins.HISTORIQUE)))
        dire("données restaurées depuis la corbeille")
        self.reveil.set()
        return True

    def remplacer(self, chemin, texte):
        """Un fichier importé prend la place du précédent, qui va à la corbeille."""
        with self.travail:
            corbeille.mettre([chemin], "fichier")
            chemins.ecrire(chemin, texte)
        self.reveil.set()

    def publier(self, etat, message=None, renouvele=None):
        if etat != self.memo.get("etat"):
            dire("compte :", message or jeton.LIBELLES[etat])
        self.noter(etat=etat, message=message or jeton.LIBELLES[etat], controle=maintenant().isoformat(timespec="seconds"),
                   renouvele=(self.collecteur.quand.isoformat(timespec="seconds") if etat == "ok" and self.collecteur.quand
                              else self.memo.get("renouvele")), automatique=chemins.COMPTE.exists())

    def veiller(self, force=False):
        """Un tour de garde. Le cœur du renouvellement automatique : regarder, décider, agir, vérifier."""
        with self.verrou:
            self.ranger_attente()
            if not CONFIG.exists():
                return self.publier("vierge")
            if self.collecteur.p is None:                          # au démarrage de l'ordinateur
                self.collecteur.demarrer()
                self.collecteur.attendre()
            try:
                battement = datetime.fromisoformat(BATTEMENT.read_text(encoding="utf-8").strip())
            except (OSError, ValueError):
                battement = None
            t = maintenant()
            etat = jeton.confirmer(self.collecteur.etat(), self.collecteur.debut, battement, t)
            ident, date = self.compte()
            action, message = jeton.decider(etat, self.memo, t, date, force), None
            if action == "relancer":
                self.noter(relance=t.isoformat(), relances=self.memo.get("relances", 0) + 1)
                self.collecteur.demarrer()
                etat = self.collecteur.attendre()
                message = jeton.LIBELLES[etat] + ("" if etat == "ok" else " (relance en cours)")
            elif action == "reconnecter":
                self.noter(reconnexion=t.isoformat())
                self.collecteur.arreter()
                code, dit = self.lancer_connexion("reconnecter", ident)
                if code == 0:
                    self.collecteur.demarrer()
                    etat = self.collecteur.attendre()
                    message = jeton.LIBELLES[etat] + " (reconnexion automatique)"
                if code != 5:                                      # 5 : service en panne, ce n'est pas un échec du compte
                    self.noter(echecs=0 if etat == "ok" else self.memo.get("echecs", 0) + 1, refuse=date if code == 2 else self.memo.get("refuse"))
                if code:
                    message = f"reconnexion automatique impossible : {dit[:1].lower()}{dit[1:]}"
            elif action == "alerter":
                message = "à reconnecter depuis la page Réglages" + (" : e-mail ou mot de passe incorrect" if date else "")
            releve = battement and self.collecteur.debut and battement > self.collecteur.debut - timedelta(seconds=2)
            if etat == "ok" and releve and (self.memo.get("relances") or self.memo.get("echecs")):
                self.noter(relances=0, echecs=0)                   # un relevé, pas seulement un jeton accepté : sinon on relancerait sans répit
            if message is None and etat != "ok" and etat == self.memo.get("etat"):
                message = self.memo.get("message")                 # entre deux essais, garder la raison
            self.publier(etat, message)

    # --- archive, calculs, cartes ------------------------------------------

    def archiver(self):
        """Ajoute les trajets reçus à l'archive. Vrai s'il y a du nouveau."""
        try:
            date = chemins.RECUS.stat().st_mtime
            if date == self.memo.get("import"):
                return False
            recu = json.loads(chemins.RECUS.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return False
        avant = archive(chemins.HISTORIQUE)
        tout = fusionner(avant, recu["trajets"])
        chemins.ecrire(chemins.BRUTS, json.dumps(fusionner(archive(chemins.BRUTS), recu["bruts"], "startedAt"), ensure_ascii=False))
        chemins.ecrire(chemins.HISTORIQUE, json.dumps(tout, ensure_ascii=False, indent=0))
        compresser(chemins.COLLECTE / "brut", f"{maintenant():%Y-%m-%d}")
        self.noter(**{"import": date, "archives": len(tout)})
        dire(f"archive : {len(tout) - len(avant)} trajets de plus, {len(tout)} en tout")
        return True

    def calcul(self, programme, *args, delai=600):
        env = sans_secrets()
        env["PYTHONPATH"] = os.pathsep.join(str(RACINE / d) for d in ("analyse", "calcul", "cartes"))
        try:
            r = subprocess.run([sys.executable, str(RACINE / programme), *args], env=env, timeout=delai, text=True,
                               stdout=subprocess.PIPE, stderr=subprocess.STDOUT, preexec_fn=lambda: os.nice(10))
        except subprocess.TimeoutExpired:
            dire(f"{programme} : trop long, abandonné")
            return 1
        if r.stdout.strip() and (r.returncode or programme.startswith("cartes")):
            dire(f"{programme} :", r.stdout.strip().splitlines()[-1][:300])
        return r.returncode

    def boucle_calculs(self):
        while not self.fin.is_set():
            try:
                demande = self.reveil.is_set()
                self.reveil.clear()                                # toujours, même sans rien à calculer : sinon la boucle tourne à vide
                with self.travail:
                    neuf = self.archiver()
                    if chemins.RELEVES.exists() or chemins.HISTORIQUE.exists():
                        if neuf or demande or self.calcul("calcul/utile.py") == 0:
                            self.calcul("calcul/generer.py")
            except Exception as e:                                # noqa: BLE001 : un tour raté n'arrête pas les suivants
                dire("calculs :", type(e).__name__, e)
            self.reveil.wait(60)

    def boucle_etat(self):
        """Le dernier relevé arrive sur la page en quelques secondes, sans attendre la fin d'un long calcul."""
        vu = None
        while not self.fin.wait(3):
            try:
                with self.instant:
                    date = chemins.RELEVES.stat().st_mtime_ns if chemins.RELEVES.exists() else None
                    if date and date != vu:
                        self.calcul("calcul/etat.py")
                    vu = date
            except Exception as e:                                # noqa: BLE001
                dire("état :", type(e).__name__, e)

    # --- alerte de recharge ------------------------------------------------

    def pousser(self, action, entree=None):
        """pousser.py, avec le Python de psa_car_controller. None s'il échoue."""
        try:
            r = subprocess.run([PYTHON_PSA, str(RACINE / "moteur" / "pousser.py"), action], cwd=chemins.COLLECTE, input=json.dumps(entree or {}), capture_output=True,
                               text=True, timeout=150, env=sans_secrets("PYTHONPATH"))
            return json.loads(r.stdout)
        except (OSError, ValueError, subprocess.TimeoutExpired):
            return None

    def cle_alertes(self):
        """La clé publique à donner aux navigateurs, créée dès qu'un compte est relié. None si c'est impossible."""
        with self.appareils:
            x = alerte.lire()
            if not x.get("publique"):
                x.update(self.pousser("cle") or {})
                if not x.get("publique"):
                    return None
                alerte.ecrire(x)
            return x["publique"]

    def changer_alertes(self, f, *a):
        with self.appareils:
            x = f(alerte.lire(), *a)
            alerte.ecrire(x)
            return x

    def notifier(self, titre, texte, seulement=None):
        """Combien d'appareils ont accepté. Ceux qui n'existent plus (404, 410) sont oubliés. seulement : des empreintes, ou None pour tous."""
        with self.appareils:
            x = alerte.lire()
        L = [a for a in alerte.valables(x) if seulement is None or alerte.empreinte(a["endpoint"]) in seulement]
        if not L:
            return 0
        codes = (self.pousser("envoyer", {"cle": x["cle"], "abonnements": L, "message": {"titre": titre, "texte": texte}}) or {}).get("codes", [])
        partis = {alerte.empreinte(a["endpoint"]) for a, c in zip(L, codes) if c in (404, 410)}
        if partis:
            self.changer_alertes(alerte.retirer, partis)
        dire("notification :", ", ".join(str(c) for c in codes) or "échec de l'envoi")
        return sum(200 <= c < 300 for c in codes)

    def ajouter_appareil(self, abonnement, qui):
        """Les appareils déjà abonnés sont prévenus : personne ne s'ajoute en silence. alerte.Complet s'il n'y a plus de place."""
        neuf = alerte.empreinte(abonnement["endpoint"])
        L = {alerte.empreinte(a["endpoint"]) for a in alerte.a(self.changer_alertes(alerte.ajouter, abonnement, qui), qui)}
        if L - {neuf}:
            threading.Thread(target=self.notifier, args=("Alerte de recharge", "Nouvel appareil ajouté.", L - {neuf}), daemon=True).start()

    def surveiller_recharge(self, t=None):
        with self.appareils:
            x = alerte.lire()
        if not alerte.valables(x) or not chemins.RELEVES.exists():
            return
        memo, annonce = alerte.decider(alerte.derniers(chemins.RELEVES), x.get("recharge", {}), t or maintenant())
        if annonce:
            quoi, titre, texte = annonce
            n = memo[f"essais_{quoi}"] = memo.get(f"essais_{quoi}", 0) + 1
            if self.notifier(titre, texte) or n >= alerte.ESSAIS:       # service en panne : on réessaie, mais pas sans fin
                memo[quoi] = True
        if memo != x.get("recharge"):
            self.changer_alertes(lambda y: {**y, "recharge": memo} if y.get("abonnements") else y)

    def boucle_alerte(self):
        essai = -3600
        while not self.fin.wait(20):
            try:
                if CONFIG.exists() and time.monotonic() - essai > 600 and not alerte.lire().get("publique"):
                    essai = time.monotonic()
                    self.cle_alertes()
                self.surveiller_recharge()
            except Exception as e:                                # noqa: BLE001
                dire("alerte :", type(e).__name__, e)

    def boucle_cartes(self):
        while not self.fin.wait(5 if not (chemins.PAGE / "bornes.json").exists() else 300):
            if os.environ.get("DASHWATT_CARTES") == "0" or not (CONFIG.exists() or DEMO):
                self.fin.wait(60)
                continue
            self.calcul("cartes/previsions.py", "--si-utile")
            self.calcul("cartes/evenements.py", "--si-utile")
            self.calcul("cartes/meteo.py", "--si-utile")
            self.calcul("cartes/bornes_direct.py", "--si-utile", delai=1800)

    def boucle_jeton(self):
        while not self.fin.is_set():
            try:
                self.veiller()
                corbeille.vider()
            except Exception as e:                                # noqa: BLE001
                dire("veille :", type(e).__name__, e)
            self.fin.wait(60)


def personnels():
    """Tout ce qui vient d'un compte et de sa voiture. Les cartes, publiques, n'en sont pas."""
    L = [*chemins.COLLECTE.iterdir(), chemins.HISTORIQUE, chemins.BRUTS, chemins.EXPORT, chemins.FACTURES,
         chemins.PAGE / "donnees.json", chemins.PAGE / "etat.json"]
    return [f for f in L if f.exists()]


def archive(chemin):
    return json.loads(chemin.read_text(encoding="utf-8")) if chemin.exists() else []


def fusionner(ancien, nouveau, debut="debut"):
    """Par identifiant ; la version récente l'emporte (un trajet en cours évolue)."""
    par_id = {t["id"]: t for t in ancien}
    par_id.update({t["id"]: t for t in nouveau})
    return sorted(par_id.values(), key=lambda t: t[debut])


def compresser(dossier, aujourdhui):
    """Les jours finis passent en .gz ; l'original n'est effacé qu'après relecture."""
    for f in sorted(dossier.glob("*.jsonl")) if dossier.is_dir() else []:
        gz = f.with_name(f.name + ".gz")
        if f.stem >= aujourdhui or gz.exists():
            continue
        tmp = f.with_name(f.name + ".tmp")
        with open(f, "rb") as e, os.fdopen(os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), "wb") as s:
            with gzip.GzipFile(fileobj=s, mode="wb") as g:
                shutil.copyfileobj(e, g)
        with gzip.open(tmp) as g:
            identique = g.read() == f.read_bytes()
        if identique:
            tmp.replace(gz)
            f.unlink()


def main():
    chemins.preparer()
    s = Superviseur()
    if DEMO:
        s.calcul("demo/fabriquer.py")
        s.publier("ok", "démonstration : voiture et trajets inventés")
        boucles = [s.boucle_calculs, s.boucle_etat, s.boucle_cartes]
    else:
        boucles = [s.boucle_jeton, s.boucle_calculs, s.boucle_etat, s.boucle_alerte, s.boucle_cartes]
    if alerte.lire().get("abonnements"):
        s.changer_alertes(alerte.attribuer)
    web = serveur.creer(s, DEMO)
    for b in boucles:
        threading.Thread(target=b, daemon=True, name=b.__name__).start()

    def arret(*_):
        s.fin.set()
        threading.Thread(target=web.shutdown, daemon=True).start()
    signal.signal(signal.SIGTERM, arret)
    signal.signal(signal.SIGINT, arret)
    dire(f"page prête : http://localhost:{web.server_port}/")
    web.serve_forever()
    s.collecteur.arreter()
    if DEMO:
        shutil.rmtree(chemins.DONNEES, ignore_errors=True)


if __name__ == "__main__":
    main()
