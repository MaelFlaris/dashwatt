"""
Contrôles utiles : uniquement ce qui appelle une action ou limite une lecture.
"""
import pandas as pd

from trajets import manques


def _km(x):
    return f"{x:,.0f}".replace(",", "\u202f")                 # « 1 148 », comme partout sur la page


def _c(gravite, titre, detail):
    return {"gravite": gravite, "titre": titre, "detail": detail}


def comptes(c):
    """Écart toléré : 3 points de batterie, 2 % des kilomètres et au moins 30 (bouts de moins de 5 km)."""
    if not c or (abs(c["ecart_bat"]) <= 3 and abs(c["ecart_km"]) <= max(30, .02 * c["km"])):
        return []
    return [_c("action", "Données incohérentes",
               f"Écart de {c['ecart_bat']:.0f} points de batterie et de {c['ecart_km']:.0f} km entre les trajets, "
               "les recharges et le compteur : un trajet ou une recharge manque, ou compte deux fois.")]


def sections(pannes):
    """Une section en erreur disparaît de la page : dire laquelle, sans détail technique."""
    if not pannes:
        return []
    return [_c("action", "Calcul indisponible" if len(pannes) == 1 else "Calculs indisponibles",
               f"Concerné : {', '.join(pannes)}. Détail dans le journal : docker compose logs.")]


def niveau_fige(releves):
    """Certaines e-208 reçoivent une énergie à jour mais un niveau figé (abonnement expiré). D'ordinaire, 3 points d'écart au plus à niveau constant."""
    suite = []
    for r in reversed(releves):
        if not (r.get("wh") and r.get("wh_max") and r.get("niveau") is not None):
            continue
        if suite and r["niveau"] != suite[0]["niveau"]:
            break
        suite.append(r)
    parts = [100 * r["wh"] / r["wh_max"] for r in suite]
    if not parts or max(parts) - min(parts) < 8:
        return []
    return [_c("action", "Niveau de batterie figé", "Le constructeur n'actualise plus le niveau de batterie. Vérifiez vos services connectés dans l'application.")]


def tous(export, positions, trajets, jeton, maintenant, releve=None):
    out = []
    if jeton.get("etat") != "ok":
        dit = jeton.get("message") or "état inconnu"
        out.append(_c("action", "Voiture déconnectée",
                      f"{dit[:1].upper()}{dit[1:]}. Aucun trajet n'est enregistré "
                      "tant que la connexion n'est pas rétablie."))
    dernier = max(positions["t"].iloc[-1], trajets["fin"].iloc[-1])
    vu = max(dernier, pd.Timestamp(releve)) if releve else dernier
    if (maintenant - vu).days >= 7:
        out.append(_c("action", "Mesures anciennes", f"Dernier relevé le {vu:%d/%m/%Y}, il y a {(maintenant - vu).days} jours."))
    elif (maintenant - dernier).days >= 30:
        out.append(_c("info", "Aucun trajet récent", f"Aucun trajet depuis le {trajets['fin'].iloc[-1]:%d/%m/%Y}. Les moyennes sont celles d'avant cet arrêt."))

    trouves = manques(export, trajets)
    for x in trouves:
        if x["ou"] == "export":
            continue
        meme = x["du"].date() == x["au"].date()
        quand = f"le {x['du']:%d/%m/%Y} entre {x['du']:%H h %M} et {x['au']:%H h %M}" if meme else \
            f"entre le {x['du']:%d/%m} et le {x['au']:%d/%m/%Y}"
        out.append(_c("info", "Kilomètres sans trajet connu",
                      f"{_km(x['km'])} km roulés {quand}, d'après le compteur, ne figurent dans aucune source."))
    absents = [x for x in trouves if x["ou"] == "export"]
    if absents:
        grand = max(absents, key=lambda x: x["km"])
        out.append(_c("info", "Trajets absents de l'export",
                      f"{_km(sum(x['km'] for x in absents))} km d'après le compteur, "
                      f"{'dont ' + _km(grand['km']) + ' ' if len(absents) > 1 else ''}entre le {grand['du']:%d/%m} et le {grand['au']:%d/%m/%Y}."))
    return out
