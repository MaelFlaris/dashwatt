"""Où sont les fichiers. Le code ne contient aucune donnée : tout ce qui vient d'une voiture est sous DONNEES."""
import os
from pathlib import Path

RACINE = Path(__file__).resolve().parent.parent
DONNEES = Path(os.environ.get("DASHWATT_DONNEES") or RACINE / "donnees")

COLLECTE = DONNEES / "collecte"            # le collecteur y travaille : config.json, info.db, releves.jsonl, brut/
PAGE = DONNEES / "page"                    # les JSON calculés ou téléchargés que la page lit
CARTES = DONNEES / "cartes"                # téléchargements publics, refaits s'ils manquent
SITE = RACINE / "site"                     # la page elle-même et les cartes fournies avec le code
FONDS = RACINE / "cartes" / "fonds"

COMPTE = DONNEES / "prive" / "compte.json"      # e-mail et mot de passe, seulement si on a demandé de les garder
ALERTES = COMPTE.with_name("alertes.json")      # appareils à prévenir, et la clé qui signe les notifications
JETON = DONNEES / "etat-jeton.json"
REGLAGES = DONNEES / "reglages.json"
EXPORT = DONNEES / "mypeugeot_trips.csv"
FACTURES = DONNEES / "recharges.csv"
HISTORIQUE = DONNEES / "trajets_peugeot.json"
BRUTS = DONNEES / "trajets_bruts.json"
METEO = DONNEES / "meteo.csv"
FUSEAU = os.environ.get("TZ") if "/" in os.environ.get("TZ", "") else "Europe/Paris"      # celui des journées et des heures

TITULAIRE = DONNEES / "titulaire"         # empreinte du compte à qui sont ces trajets, jamais son numéro
ANCIENS = DONNEES / "anciens-comptes"      # les données d'un compte précédent, mises de côté
CORBEILLE = DONNEES / "corbeille"         # supprimé ou remplacé depuis la page, récupérable sept jours (corbeille.py)
JOURNAL = DONNEES / "actions.log"         # qui a demandé quoi depuis la page
BASE = COLLECTE / "info.db"
RELEVES = COLLECTE / "releves.jsonl"
RECUS = COLLECTE / "import.json"           # l'historique que la greffe vient de recevoir du constructeur


def preparer():
    for d in (DONNEES, COLLECTE, PAGE, CARTES, COMPTE.parent):
        d.mkdir(parents=True, exist_ok=True, mode=0o700)


def ecrire(chemin, texte, mode=0o600):
    """Écriture atomique : une coupure ne laisse jamais un fichier tronqué."""
    tmp = chemin.with_name(f".{chemin.name}.{os.getpid()}.tmp")
    with os.fdopen(os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, mode), "w", encoding="utf-8") as f:
        f.write(texte)
        f.flush()
        os.fsync(f.fileno())
    os.replace(tmp, chemin)
