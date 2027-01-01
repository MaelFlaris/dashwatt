import sys
from pathlib import Path

import pandas as pd
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "analyse"))
import recharges  # noqa: E402


def factures(tmp_path, lignes):
    p = tmp_path / "r.csv"
    p.write_text("date;debut;fin;reseau;lieu;code_postal;energie_kwh;cout_eur\n" + "\n".join(lignes), encoding="utf-8")
    return recharges.lire(p)


def test_un_reseau_ecrit_de_deux_facons_reste_un_seul(tmp_path):
    d = factures(tmp_path, ["01/08/2025;10:00:00;10:30:00;IONITY;X;38000;20;10", "02/08/2025;10:00:00;10:30:00;Ionity France;X;74000;30;18",
                            "03/08/2025;10:00:00;10:30:00;Electra FR;X;34000;20;14", "04/08/2025;10:00:00;10:30:00;Ionity CH;X;1200;20;20",
                            "05/08/2025;10:00:00;10:30:00;Inconnu;X;34000;20;2", "06/08/2025;10:00:00;10:00:01;Electra FR;X;34000;0;0"])
    r = recharges.par_reseau(d)
    assert [x["nom"] for x in r] == ["Ionity", "Electra"]                      # le moins cher d'abord ; ni la Suisse, ni l'inconnu
    assert r[0]["n"] == 2 and r[0]["prix"] == pytest.approx(28 / 50)            # pondéré par l'énergie
    assert (r[0]["bas"], r[0]["haut"]) == (pytest.approx(.5), pytest.approx(.6))
    assert r[1]["n"] == 1                                                      # la session avortée ne compte pas


def test_le_pays_vient_du_code_ou_de_la_colonne():
    assert [recharges._pays(x) for x in ("75001", "CH-1000", "b-1000", "1200", "", None)] == ["France", "Suisse", "Belgique", "Hors de France", "Hors de France", "Hors de France"]
