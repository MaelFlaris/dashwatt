"""Une section qui tombe : la page reste, et le dit."""
import json
import os
import subprocess
import sys
from pathlib import Path

RACINE = Path(__file__).resolve().parent.parent
SABOTAGE = """
import sys
import generer as g
def casse(*_):
    raise KeyError("secret technique")
g.croisements.journal = g.autonomie.pour_la_page = casse
g.main()
"""


def test_une_section_en_erreur_est_annoncee(tmp_path):
    """Dans un programme à part : les chemins sont fixés au chargement. Avec la voiture de démonstration."""
    env = {**os.environ, "DASHWATT_DONNEES": str(tmp_path),
           "PYTHONPATH": os.pathsep.join(str(RACINE / d) for d in ("analyse", "calcul", "cartes"))}
    subprocess.run([sys.executable, str(RACINE / "demo" / "fabriquer.py"), "--jours", "120"], env=env, check=True)
    subprocess.run([sys.executable, "-c", SABOTAGE], env=env, check=True)
    d = json.loads((tmp_path / "page" / "donnees.json").read_text())
    dit = [c for c in d["controles"] if "indisponible" in c["titre"]]
    assert d["journal"] is None and d["annonce"] is None and d["etat"]
    assert len(dit) == 1 and "journal" in dit[0]["detail"] and "autonomie affichée" in dit[0]["detail"]
    assert "secret" not in dit[0]["detail"]
