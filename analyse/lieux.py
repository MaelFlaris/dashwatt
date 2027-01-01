"""
Ce que les positions de la voiture évitent de demander : son département (pour la météo passée) et les réseaux de ses recharges rapides.
Rien n'en sort : ni lieu, ni date, seulement un numéro de département et des noms de réseaux. Bibliothèque standard seulement.
"""
import json
import math
import re
import sqlite3
from collections import Counter

import chemins

LOIN_KM = 15           # au-delà de toute commune : hors de France, ou en mer
STATION_KM = .25       # une borne déclarée à l'entrée du parking, la voiture garée au fond
JOURS = 60


def km(a, b):
    """Distance à plat : suffisante pour quelques dizaines de kilomètres."""
    return 111.2 * math.hypot(a[0] - b[0], (a[1] - b[1]) * math.cos(math.radians((a[0] + b[0]) / 2)))


def _lire(requete, *args):
    if not chemins.BASE.exists():
        return []
    try:
        with sqlite3.connect(f"file:{chemins.BASE}?mode=ro", uri=True) as c:
            return c.execute(requete, args).fetchall()
    except sqlite3.Error:
        return []


def departement(communes=None):
    """Celui où la voiture passe le plus de journées, ou None (position non partagée, voiture hors de France)."""
    L = _lire("SELECT DISTINCT round(latitude, 2), round(longitude, 2), date(Timestamp) FROM position WHERE latitude IS NOT NULL AND longitude IS NOT NULL "
              "AND date(Timestamp) >= (SELECT date(max(Timestamp), ?) FROM position)", f"-{JOURS} days")
    if not L:
        return par_papiers()
    communes = communes or json.loads((chemins.SITE / "communes.json").read_text(encoding="utf-8"))
    vus, jours, cases = {}, {}, {}
    for c in communes:
        cases.setdefault((round(5 * c[2]), round(5 * c[3])), []).append(c)
    for la, lo, j in L:
        if (la, lo) not in vus:
            d, dep = min(((km((la, lo), c[2:4]), c[1]) for i in (-1, 0, 1) for j2 in (-1, 0, 1) for c in cases.get((round(5 * la) + i, round(5 * lo) + j2), ())), default=(LOIN_KM, None))
            vus[la, lo] = dep if d < LOIN_KM else None
        jours.setdefault(vus[la, lo], set()).add(j)
    return max(sorted(jours, key=str), key=lambda d: len(jours[d]))


def par_papiers():
    """Bien des voitures ne partagent pas leur position : restent les adresses de l'export, puis les codes postaux des factures, si on les a donnés."""
    for f, motif in ((chemins.EXPORT, r"\b(\d{5})\s+[^\";]+?\s+France"), (chemins.FACTURES, r";(\d{5})(?=;)")):
        if f.exists():
            D = Counter(c[:2] for c in re.findall(motif, f.read_text(encoding="utf-8-sig", errors="replace")) if "01" <= c[:2] <= "95")
            if D:
                return max(sorted(D), key=D.get)
    return None


def ailleurs():
    """La voiture partage sa position, et vit hors de France : les tarifs français ne sont pas les siens."""
    return bool(_lire("SELECT 1 FROM position WHERE latitude IS NOT NULL AND longitude IS NOT NULL LIMIT 1")) and departement() is None


def stations():
    try:
        return json.loads((chemins.PAGE / "bornes.json").read_text(encoding="utf-8"))["stations"]
    except (OSError, ValueError, LookupError, TypeError):
        return []


def reseaux(recharges, connus, bornes=None):
    """{mot du réseau, ou None : points de batterie pris} pour ces recharges. `connus` : les mots cherchés dans le nom des bornes."""
    bornes, out = stations() if bornes is None else bornes, Counter()
    for r in recharges:
        fin = r["debut"].timestamp() + 60 * r["minutes"]
        P = _lire("SELECT latitude, longitude FROM position WHERE latitude IS NOT NULL AND longitude IS NOT NULL "
                  "AND CAST(strftime('%s', Timestamp) AS INTEGER) BETWEEN ? AND ?", int(r["debut"].timestamp()) + 1, int(fin) + 60)
        mot = None
        if P:
            ici = sorted(P)[len(P) // 2]
            pres = [(km(ici, s[:2]), s[2]) for s in bornes if abs(s[0] - ici[0]) < .01 and abs(s[1] - ici[1]) < .01]
            noms = ["".join(n.lower().replace("é", "e").split()) for d, n in sorted(pres) if d <= STATION_KM]
            mot = next((m for m in connus if noms and m in noms[0]), None)
        out[mot] += r["a"] - r["de"]
    return out
