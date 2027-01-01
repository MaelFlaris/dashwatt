import json
import os
import sys
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "calcul"))
import utile as u  # noqa: E402

T = 1_800_000_000


def _cas(tmp_path, age_page, age_releve):
    p, r = tmp_path / "p.json", tmp_path / "r.jsonl"
    p.write_text("{}")
    os.utime(p, (T - age_page * 60,) * 2)
    t = datetime.fromtimestamp(T - age_releve * 60, timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    r.write_text(json.dumps({"t": "2025-01-01T00:00:00Z"}) + "\n" + json.dumps({"t": t}) + "\n")
    return u.utile(r, p, T)


def test_cinq_minutes_en_route_quinze_a_l_arret(tmp_path):
    assert _cas(tmp_path, 5, 1)             # roule ou charge
    assert not _cas(tmp_path, 5, 60)        # garée depuis une heure
    assert not _cas(tmp_path, 3, 7)         # arrêt déjà pris en compte
    assert _cas(tmp_path, 15, 600)          # le quart d'heure, toujours
    assert u.utile(tmp_path / "absent", tmp_path / "r.jsonl", T)
