"""Faut-il recalculer la page maintenant ? Code 0 : oui. Appelé chaque minute par superviseur.py.

Oui si la page a 14 min ou plus, ou si la voiture roule, charge, ou vient de s'arrêter
(relevé de moins de 10 min plus récent que la page). Dans le doute, oui.
"""
import json
import os
import sys
import time
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "analyse"))
from chemins import PAGE as DOSSIER, RELEVES          # noqa: E402
PAGE = DOSSIER / "donnees.json"


def utile(releves=RELEVES, page=PAGE, maintenant=None):
    maintenant = maintenant or time.time()
    try:
        faite = page.stat().st_mtime
        if maintenant - faite >= 14 * 60:
            return True
        with open(releves, "rb") as f:                 # seule la dernière ligne compte
            f.seek(max(0, os.path.getsize(releves) - 4096))
            r = json.loads(f.read().strip().splitlines()[-1])
        t = datetime.fromisoformat(r["t"].replace("Z", "+00:00")).timestamp()
        return maintenant - t < 10 * 60 and t > faite - 60
    except (OSError, ValueError, KeyError, IndexError):
        return True


if __name__ == "__main__":
    sys.exit(0 if utile() else 1)
