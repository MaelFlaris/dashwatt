"""Écrit `page/etat.json` : le dernier relevé de la voiture, sans attendre les 5 min du calcul complet.

Appelé chaque minute par superviseur.py. N'écrit que si le relevé a changé. Aucun lieu.
"""
import json
import os
import sys
from pathlib import Path

RACINE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RACINE / "analyse"))
import chemins                                         # noqa: E402
import releve                                          # noqa: E402

RELEVES, SORTIE = chemins.RELEVES, chemins.PAGE / "etat.json"


def dernier(fichier, octets=32768):
    with open(fichier, "rb") as f:
        taille = os.path.getsize(fichier)
        f.seek(max(0, taille - octets))
        lignes = f.read().splitlines()[1 if taille > octets else 0:]        # la première est coupée
    L = []
    for ligne in lignes[-40:]:
        try:
            r = json.loads(ligne)
            if releve.complet(r):
                L.append(r)
        except (ValueError, KeyError, TypeError, AttributeError):          # ligne en cours d'écriture
            continue
    try:
        return releve.leger(L[-1], L[:-1]) if L else None
    except (ValueError, KeyError, TypeError):
        return None


def main(releves=RELEVES, sortie=SORTIE):
    if not releves.exists():
        return False
    e = dernier(releves)
    if e is None:
        return False
    texte = json.dumps(e, ensure_ascii=False)
    if sortie.exists() and sortie.read_text(encoding="utf-8") == texte:
        return False
    tmp = sortie.with_suffix(".tmp")
    tmp.write_text(texte, encoding="utf-8")
    tmp.replace(sortie)
    return True


if __name__ == "__main__":
    main()
