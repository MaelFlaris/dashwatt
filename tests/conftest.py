import os
import sys
import tempfile
from pathlib import Path

os.environ["E208_DONNEES"] = tempfile.mkdtemp(prefix="e208-tests-")
os.environ.pop("E208_DEMO", None)
RACINE = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(RACINE / d) for d in ("analyse", "calcul", "cartes", "moteur", "demo")]
