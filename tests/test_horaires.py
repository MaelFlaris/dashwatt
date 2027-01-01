"""Horaires des bornes : une erreur ici enverrait devant une grille fermée."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "cartes"))
from horaires import semaine  # noqa: E402


def test_permanent():
    for s in ("24/7", " 24/7", "Mo-Su 00:00-23:57", "Mo-Su 00:00-00:00", "Ma-Di 00:00-23:59; Lu 00:00-23:59",
              "Mo 00:00-23:59,Tu 00:00-23:59,We 00:00-23:59,Th 00:00-23:59,Fr 00:00-23:59,Sa 00:00-23:59,Su 00:00-23:59"):
        assert semaine(s) == 0, s


def test_semaine():
    s = semaine("Mo-Fr 08:00-12:00,Mo-Fr 14:00-19:00,Sa 09:00-12:00")
    assert s[0] == s[4] == [[480, 720], [840, 1140]] and s[5] == [[540, 720]] and s[6] == []
    assert semaine("Mo-Fr 08:00-12:00,14:00-18:00")[2] == [[480, 720], [840, 1080]]
    assert semaine("Mo 00:00-23:59,Tu 00:00-23:59")[2] == []                 # fermé les autres jours, donc pas permanent


def test_francais_et_remplacement():
    s = semaine("Ma 08:30-20:00; Lu 08:30-12:15; Me-Di 08:30-20:00")
    assert s[0] == [[510, 735]] and s[1] == s[6] == [[510, 1200]]
    s = semaine("Mo-Su 08:00-20:00; Su off")
    assert s[5] == [[480, 1200]] and s[6] == []


def test_jours_en_trois_lettres():
    assert semaine("Mon-Sat 09:00-20:00, Sun 09:00-12:30")[6] == [[540, 750]]


def test_nuit():
    s = semaine("Fr 22:00-02:00")
    assert s[4] == [[1320, 1440]] and s[5] == [[0, 120]]


def test_illisible():
    for s in ("", None, float("nan"), "horaires du magasin", "Mo-Fr 8h-20h", "Mo-Fr", "Mo-Fr 25:00-26:00"):
        assert semaine(s) is None, s
