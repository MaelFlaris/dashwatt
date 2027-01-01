#!/usr/bin/env python3
"""
Avant tout envoi : aucun secret, aucune donnée de voiture dans le dépôt. Code 1 au moindre doute.

    python3 outils/verifier.py [mots.txt]

mots.txt, facultatif et gardé HORS du dépôt : un mot à vous par ligne (nom, commune, adresse…), refusé partout
sauf dans les listes publiques de communes.
"""
import re
import subprocess
import sys
from pathlib import Path

RACINE = Path(__file__).resolve().parent.parent
PUBLICS = {"site/communes.json", "site/villes.json", "site/codes.json", "site/routes.json"}
INTERDITS = re.compile(r"(^|/)(donnees|collecte|brut|prive|certs)/|(^|/)(config|compte|cars|otp|etat-jeton|import)\.json$|\.(db|jsonl|csv|pem|key|apk|log|bin)(\.gz)?$|(^|/)\.env")
PERMIS = {"cartes/fonds/communes.csv.gz"}
MOTIFS = {
    "numéro de série de voiture": re.compile(r"\bV[FR][0-9A-HJ-NPR-Z]{15}\b"),
    "numéro de client": re.compile(r"\bAP-ACNT\d+\b"),
    "clé privée": re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY"),
    "jeton": re.compile(r"\b(gh[pousr]_\w{30,}|github_pat_\w{30,}|sk-[\w-]{30,}|AKIA[0-9A-Z]{16})\b"),
    "e-mail": re.compile(r"\b[\w.+-]+@[\w-]+\.[a-z]{2,}\b", re.I),
    "dossier personnel": re.compile(r"/home/(?!dashwatt\b)\w+|/Users/\w+"),
}
FICTIFS = re.compile(r"VR3(TEST|ABCDEF)|AP-ACNT200000000000|@(exemple|example)\.|a@b\.fr|noreply@|git@github|//a@fcm\.", re.I)


def fichiers():
    r = subprocess.run(["git", "ls-files", "-co", "--exclude-standard"], cwd=RACINE, capture_output=True, text=True)
    if r.returncode == 0:
        return [f for f in r.stdout.splitlines() if (RACINE / f).is_file()]
    return [str(f.relative_to(RACINE)) for f in RACINE.rglob("*") if f.is_file() and "__pycache__" not in f.parts and ".pytest_cache" not in f.parts]


def main():
    mots = [m.strip() for m in Path(sys.argv[1]).read_text(encoding="utf-8").splitlines() if m.strip()] if len(sys.argv) > 1 else []
    motifs = {**MOTIFS, **({"mot privé": re.compile("|".join(map(re.escape, mots)), re.I)} if mots else {})}
    mal, liste = [], fichiers()
    for f in liste:
        if INTERDITS.search(f) and f not in PERMIS:
            mal.append(f"{f} : ce genre de fichier ne se publie pas")
        if (RACINE / f).stat().st_size > 50_000_000:
            mal.append(f"{f} : plus de 50 Mo")
        if f in PUBLICS:
            continue
        for n, ligne in enumerate((RACINE / f).read_bytes().decode("utf-8", "ignore").splitlines() if not f.endswith((".npz", ".gz", ".png")) else [], 1):
            for nom, r in motifs.items():
                if any(not FICTIFS.search(ligne[max(0, m.start() - 10):m.end() + 5]) for m in r.finditer(ligne)):
                    mal.append(f"{f}:{n} : {nom}")
    print("\n".join(mal) or f"{len(liste)} fichiers, rien de privé")
    return 1 if mal else 0


if __name__ == "__main__":
    sys.exit(main())
