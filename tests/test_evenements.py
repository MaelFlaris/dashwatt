import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "cartes"))
import evenements as ev                                # noqa: E402

M = datetime(2025, 12, 27, 18, 0, tzinfo=timezone.utc)


def xml(contenu, ident="261227-1"):
    return (f'<r xmlns="http://datex2.eu/schema/2/2_0" xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance"><feedType>42</feedType>'
            f'<situation id="{ident}">{contenu}</situation></r>').encode()


def fait(genre="Accident", plus="", la=43.6, sens="southBound"):
    return (f'<situationRecord xsi:type="{genre}"><overallStartTime>2025-12-27T17:00:00+01:00</overallStartTime>{plus}<tpegDirection>{sens}</tpegDirection>'
            f'<pointCoordinates><latitude>{la}</latitude><longitude>3.9</longitude></pointCoordinates><roadNumber>A0075</roadNumber></situationRecord>')


def test_un_accident():
    n, s = ev.analyser(xml(fait()))
    x, = s["261227-1"]
    assert n == 42 and (x["quoi"], x["route"], x["cap"]) == ("accident", "A75", 180)


def test_fin_annoncee_retire_la_situation():
    assert ev.analyser(xml(fait(plus="<lifeCycleManagement><end>true</end></lifeCycleManagement>")))[1] == {"261227-1": []}


@pytest.mark.parametrize("b", [b'<!DOCTYPE x [<!ENTITY a "b">]><r/>', b'<?xml version="1.0"?><!DOCTYPE r><r/>'])
def test_dtd_refusee(b):
    with pytest.raises(ValueError):
        ev.analyser(b)


def test_texte_douteux_et_hors_de_france():
    nom = "<name><descriptor><value>&lt;img src=x&gt;</value></descriptor><tpegOtherPointDescriptorType>townName</tpegOtherPointDescriptorType></name>"
    assert "<" not in ev.analyser(xml(fait(plus=nom)))[1]["261227-1"][0]["ville"]
    assert ev.analyser(xml(fait(la=10)))[1]["261227-1"] == []


def test_accident_ancien_oublie_travaux_gardes():
    vieux = {"de": (M - timedelta(hours=13)).isoformat(), "a": None}
    assert not ev.en_cours({"quoi": "accident", **vieux}, M) and ev.en_cours({"quoi": "travaux", **vieux}, M)
    assert not ev.en_cours({"quoi": "travaux", "de": None, "a": M.isoformat()}, M)


@pytest.mark.parametrize("cap,sens", [(0, 1), (180, 2), (90, 0), (None, 0)])
def test_sens_sur_une_route_vers_le_nord(cap, sens):
    from pyproj import Transformer
    x, y = Transformer.from_crs(4326, 2154, always_xy=True).transform(3.9, 43.6)
    r = {"xy": np.array([[x, y - 100], [x, y], [x, y + 100]]), "arete": np.array([7, 7, 7]), "km": np.array([0, .1, .2]), "auto": np.arange(3), "tout": np.arange(3)}
    assert ev.accrocher({"ou": [[43.6, 3.9]], "route": "A75", "cap": cap}, r) == [[7, 1, sens]]
