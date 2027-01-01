import os
import sys
import tempfile
from pathlib import Path

os.environ["DASHWATT_DONNEES"] = tempfile.mkdtemp(prefix="dashwatt-tests-")
os.environ.pop("DASHWATT_DEMO", None)
RACINE = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(RACINE / d) for d in ("analyse", "calcul", "cartes", "moteur", "demo")]
