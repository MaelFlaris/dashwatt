import sys
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "analyse"))
import autonomie  # noqa: E402


def trajet(km, niveaux, minutes):
    return pd.DataFrame({"km": [1000 + k for k in km], "niveau": niveaux,
                         "t": pd.Timestamp("2025-12-27T10:00Z") + pd.to_timedelta(minutes, unit="min")})


def test_les_portions_redonnent_la_batterie_du_trajet():
    x = autonomie.tranches(trajet([0, 20, 33, 47, 66], [80, 69, 64, 60, 51], [0, 12, 25, 40, 50]))
    assert [(p["de"], p["a"]) for p in x] == [(0, 20), (20, 40), (40, 66)]      # 6 km de reste rejoignent la dernière
    assert sum(p["pts"] for p in x) == 80 - 51
    assert x[0]["pts"] == 11 and x[0]["v"] == 100


def test_trop_court_pour_etre_decoupe():
    assert autonomie.tranches(trajet([0, 20, 39], [80, 70, 60], [0, 20, 40])) is None
