import importlib.util
import json
from pathlib import Path

import pytest

spec = importlib.util.spec_from_file_location("etat_minute", Path(__file__).resolve().parent.parent / "calcul" / "etat.py")
em = importlib.util.module_from_spec(spec)
spec.loader.exec_module(em)

R = {"t": "2025-12-27T17:00:28Z", "niveau": 10.0, "autonomie": 22, "km": 15000.6, "charge": "InProgress", "mode": "Quick", "contact": "Stop", "branchee": True, "temp": 5.5}


def test_dernier_releve_complet_malgre_une_ligne_coupee(tmp_path):
    f = tmp_path / "r.jsonl"
    f.write_text("\n".join([json.dumps(R), json.dumps(R | {"niveau": None}), '{"t": "2025-1']))
    e = em.dernier(f)
    assert (e["niveau"], e["etat"], e["rapide"], e["compteur"]) == (10, "charge", True, 15001)


def test_ecrit_seulement_si_change(tmp_path):
    f, s = tmp_path / "r.jsonl", tmp_path / "etat.json"
    f.write_text(json.dumps(R))
    assert em.main(f, s) and not em.main(f, s)


@pytest.mark.parametrize("reste,minutes", [("PT5H10M", 310), ("P1DT2H", 1560), ("PT0S", None), (None, None), ("x", None)])
def test_reste(reste, minutes):
    assert em.releve.reste_annonce({"charge": "InProgress", "mode": "Slow", "vitesse_charge": 42, "reste": reste}) == minutes


def test_en_route_se_deduit_du_compteur(tmp_path):
    """Peugeot n'envoie que « StartUp »."""
    f = tmp_path / "r.jsonl"
    r = lambda mn, km, **k: {"t": f"2026-01-01T10:{mn:02}:00Z", "niveau": 60, "km": km, "contact": "StartUp", "charge": "Disconnected"} | k      # noqa: E731
    def lu(*L):
        f.write_text("\n".join(map(json.dumps, L)))
        e = em.dernier(f)
        return e["etat"], e["roule"]
    assert lu(r(0, 100)) == ("route", False)                                  # le contact vient d'être mis
    assert lu(r(0, 100), r(1, 100.3)) == ("route", True)
    assert lu(r(0, 100), r(1, 100.3), r(4, 100.3)) == ("route", True)         # un feu rouge n'est pas un arrêt
    assert lu(r(0, 100), r(1, 100.3), r(9, 100.3)) == ("route", False)        # arrêtée, contact mis
    assert lu(r(0, 100), r(1, 100.3, contact="Stop")) == ("garee", False)
    assert lu(r(0, 100), r(1, 100.3, charge="InProgress")) == ("charge", False)
