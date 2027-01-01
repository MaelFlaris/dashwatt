"""
Le prix de l'électricité, déduit de la façon de recharger : personne n'a à le saisir. De vraies factures le remplacent.

Prix du kWh TTC, sans abonnement, avec l'application gratuite du réseau. Un réseau absent, ou dont les sources se contredisent
(Tesla, Izivia), compte au prix courant. À relire une ou deux fois par an.
"""
import lieux

DATE = "décembre 2026"
# Baromètre Bevolt du 19 décembre 2026, recoupé avec Lodmi (30 octobre 2026)
RESEAUX = {"ionity": ("Ionity", .52), "electra": ("Electra", .54), "fastned": ("Fastned", .55), "allego": ("Allego", .56), "vianeo": ("Engie Vianeo", .54),
           "totalenergies": ("TotalEnergies", .62), "powerdot": ("Powerdot", .62), "atlante": ("Atlante", .54), "zunder": ("Zunder", .59),
           "carrefour": ("Carrefour", .54), "leclerc": ("E.Leclerc", .45), "lidl": ("Lidl", .29)}
COURANT = .55          # borne rapide, sans savoir laquelle : médiane des relevés de 2026, de 0,53 à 0,64 €
MAISON = .20           # tarif réglementé, option Base, 1er août 2026
N_MIN, POINTS_MIN = 3, 60      # en dessous, rien à dire de ses habitudes


def estimer(relevees, hors_france=False, bornes=None):
    """{"v": borne rapide, "source", "reseaux", "usage"} sans facture ni réglage.

    usage : le prix moyen de tout ce qui entre dans la batterie, {"v", "lent"} (lent : part des recharges lentes, en %).
    None si trop peu de recharges ont été vues.
    """
    rapides = [r for r in relevees if not r["lente"]]
    R = lieux.reseaux(rapides, RESEAUX, bornes) if rapides and not hors_france else {}
    sus, tout = {m: n for m, n in R.items() if m}, sum(R.values())
    connu = bool(sus) and sum(sus.values()) >= tout / 2
    v = sum(n * (RESEAUX[m][1] if m else COURANT) for m, n in R.items()) / tout if connu else COURANT
    points = sum(r["a"] - r["de"] for r in relevees)
    lent = sum(r["a"] - r["de"] for r in relevees if r["lente"]) / points if points else 0
    assez = len(relevees) >= N_MIN and points >= POINTS_MIN and not hors_france
    return {"v": round(v, 3), "source": "bornes" if connu else "suppose", "date": DATE,
            "reseaux": [RESEAUX[m][0] for m, _ in sorted(sus.items(), key=lambda x: -x[1])][:3] if connu else [],
            "usage": {"v": round(lent * MAISON + (1 - lent) * v, 3), "lent": round(100 * lent)} if assez else None}
