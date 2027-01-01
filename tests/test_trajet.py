"""Relief, prévisions et modèle du calculateur de trajet."""
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

R = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(R / "cartes"), str(R / "analyse")]
import altitudes as al  # noqa: E402
import previsions as pv  # noqa: E402
from modele import modele_route  # noqa: E402


def test_denivele_exact_malgre_le_bruit():
    z = np.linspace(100, 400, 60) + np.tile([0, 2], 30)
    m, d = al.denivele(z)
    assert m - d == pytest.approx(z[-1] - z[0]) and m == pytest.approx(300, abs=8)


def test_viaduc_et_tunnel_effaces_sur_autoroute():
    z = np.full(80, 700.0)
    z[30:38] = 450                                       # vallée sous un viaduc
    z[55:62] = 1000                                      # montagne au-dessus d'un tunnel
    assert al.denivele(al.lisser(z, True)) == (0, 0)
    assert al.denivele(al.lisser(z, False))[0] > 300     # sur une petite route, c'est un vrai relief


def test_vent_vient_de_la_direction_donnee():
    h = {"time": ["2025-12-27T00:00"], "temperature_2m": [5.0], "precipitation": [0.4], "wind_speed_10m": [30], "wind_direction_10m": [0]}
    out = pv.compacter([(44.0, 3.0)], [{"elevation": 500, "hourly": h}])
    assert out["nord"] == [[-30]] and out["est"] == [[0]] and out["temp"] == [[50]] and out["pluie"] == [[4]]      # vent du nord : il souffle vers le sud


def test_prevision_incomplete_refusee():
    h = {"time": ["2025-12-27T00:00"], "temperature_2m": [None], "precipitation": [0], "wind_speed_10m": [1], "wind_direction_10m": [0]}
    with pytest.raises(ValueError):
        pv.compacter([(44.0, 3.0)], [{"elevation": 0, "hourly": h}])


def test_modele_de_trajet_retrouve_ses_coefficients():
    g = np.random.default_rng(1)
    km, v, temp = g.uniform(10, 150, 60), g.uniform(40, 115, 60), g.uniform(0, 30, 60)
    t = pd.DataFrame({"km": km, "h": km / v, "kv2": km * v**2, "temp": temp})
    t["points"] = .1 * t.km + 6 * t.h + 3e-5 * t.kv2 + .25 * np.clip(18 - temp, 0, None) * t.h
    m = modele_route(t, tirages=20)
    assert m["a"] == pytest.approx(.1, rel=.01) and m["froid"] == pytest.approx(.25, rel=.01) and m["pire"] == 1.1
    assert modele_route(t.head(8)) is None
