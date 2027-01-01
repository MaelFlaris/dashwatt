"""
La corbeille : ce qui est supprimé ou remplacé depuis la page reste sept jours dans DONNEES/corbeille, puis disparaît.

Elle ne reçoit jamais d'accès au compte (identifiants, jeton) : ceux-là sont effacés aussitôt. Bibliothèque standard seulement.
"""
import shutil
from datetime import datetime, timedelta, timezone

import chemins

DELAI = timedelta(days=7)
FICHIERS = 10                              # anciens fichiers importés gardés au plus : un import répété ne remplit pas le disque
FORMAT = "%Y-%m-%d-%H%M%S-%f"


def dossiers(genre):
    """[(date, dossier)], du plus ancien au plus récent."""
    L = []
    for d in chemins.CORBEILLE.glob(f"*.{genre}") if chemins.CORBEILLE.is_dir() else []:
        try:
            L.append((datetime.strptime(d.stem, FORMAT).replace(tzinfo=timezone.utc), d))
        except ValueError:
            continue
    return sorted(L)


def mettre(fichiers, genre, t=None):
    """Déplace ces fichiers, chacun sous le même chemin que dans DONNEES. genre : « tout » ou « fichier »."""
    fichiers = [f for f in fichiers if f.exists()]
    if not fichiers:
        return None
    ou = chemins.CORBEILLE / f"{(t or datetime.now(timezone.utc)).strftime(FORMAT)}.{genre}"
    for f in fichiers:
        vers = ou / f.relative_to(chemins.DONNEES)
        vers.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        f.replace(vers)
    for _, d in dossiers("fichier")[:-FICHIERS]:
        shutil.rmtree(d, ignore_errors=True)
    return ou


def derniere(t=None):
    """(date limite, dossier) de la dernière suppression complète encore récupérable, ou None."""
    L = [(date + DELAI, d) for date, d in dossiers("tout") if date + DELAI > (t or datetime.now(timezone.utc))]
    return L[-1] if L else None


def remettre(ou):
    """Tout revient à sa place, sans jamais écraser ce qui s'y trouve."""
    for f in sorted(x for x in ou.rglob("*") if x.is_file()):
        vers = chemins.DONNEES / f.relative_to(ou)
        vers.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        if not vers.exists():
            f.replace(vers)
    if not any(x.is_file() for x in ou.rglob("*")):
        shutil.rmtree(ou)


def vider(t=None):
    for genre in ("tout", "fichier"):
        for date, d in dossiers(genre):
            if date + DELAI <= (t or datetime.now(timezone.utc)):
                shutil.rmtree(d, ignore_errors=True)
