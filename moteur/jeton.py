"""
Ce qu'il faut faire du jeton d'accès au compte. Des décisions seulement : aucune action ici, donc tout est testé.

Le collecteur (psa_car_controller) renouvelle son jeton toutes les huit heures environ tant qu'il tourne, mais il
n'essaie qu'une fois à son démarrage. Une coupure de réseau à ce moment-là, et il reste muet jusqu'à ce que
le jeton expire pour de bon. D'où ce guide, consulté chaque minute par superviseur.py :

  ok       une réponse récente de Peugeot               → rien
  reseau   le serveur n'a pas pu être joint             → relancer le collecteur, de moins en moins souvent
  arrete   le collecteur s'est arrêté                   → le relancer
  fige     jeton accepté, mais plus aucun relevé
           depuis SILENCE                               → le relancer
  vide     aucune voiture lisible sur ce compte         → redemander toutes les 6 heures
  mort     le serveur refuse le jeton (invalid_grant)   → se reconnecter avec les identifiants gardés,
                                                          ou demander à l'utilisateur de le faire
"""
from datetime import datetime, timedelta

SILENCE = timedelta(minutes=10)                 # le collecteur interroge Peugeot chaque minute : dix relevés manqués
RELANCES = [timedelta(minutes=m) for m in (1, 2, 5, 10, 30)]
DELAI_MAX = timedelta(hours=24)

LIBELLES = {"vierge": "aucun compte connecté", "ok": "connecté", "mort": "accès refusé par le constructeur",
            "reseau": "serveur du constructeur injoignable", "fige": "synchronisation bloquée",
            "arrete": "synchronisation arrêtée", "vide": "aucune voiture compatible sur ce compte", "inconnu": "démarrage en cours"}


def lire_ligne(ligne):
    """L'état que dit une ligne du journal du collecteur, ou None si elle n'en dit rien."""
    if "access token refreshed" in ligne:
        return "ok"
    if ligne.startswith("aucune voiture compatible"):
        return "vide"
    if "Can't refresh token" in ligne and "retrying in" not in ligne:
        return "mort" if "invalid_grant" in ligne else "reseau"
    return None


def confirmer(etat, debut, battement, maintenant):
    """« ok » sans relevé depuis SILENCE devient « fige ». `debut` : démarrage du collecteur ; `battement` : dernière réponse, même identique.

    Un jeton accepté ne suffit pas : si la liste des voitures échoue au démarrage, le collecteur tourne à vide sans rien dire.
    """
    vus = [t for t in (debut, battement) if t and t <= maintenant + timedelta(minutes=5)]
    return "fige" if etat == "ok" and vus and maintenant - max(vus) > SILENCE else etat


def delai_relance(relances):
    """1, 2, 5, 10 puis 30 minutes : une box qui redémarre est vite rattrapée, un serveur en panne n'est pas harcelé."""
    return RELANCES[min(relances, len(RELANCES) - 1)]


def delai_reconnexion(echecs):
    """1 h, 2 h, 4 h… 24 h au plus : insister ferait bloquer le compte. Sans échec, 10 min : le service de connexion était en panne."""
    return min(timedelta(hours=2 ** min(echecs - 1, 10)), DELAI_MAX) if echecs > 0 else timedelta(minutes=10)


def decider(etat, memo, maintenant, identifiants, force=False):
    """rien | relancer | reconnecter | alerter. `identifiants` : date du fichier du compte, None s'il n'est pas gardé."""
    def ecoule(cle, delai):
        return force or not memo.get(cle) or maintenant - datetime.fromisoformat(memo[cle]) >= delai
    if etat in ("ok", "vierge", "inconnu"):
        return "rien"
    if etat == "vide":
        return "relancer" if ecoule("relance", timedelta(hours=6)) else "rien"
    if etat != "mort":
        return "relancer" if ecoule("relance", delai_relance(memo.get("relances", 0))) else "rien"
    if identifiants is None or memo.get("refuse") == identifiants:      # déjà refusés : le même mot de passe le serait encore
        return "alerter"
    return "reconnecter" if ecoule("reconnexion", delai_reconnexion(memo.get("echecs", 0))) else "rien"
