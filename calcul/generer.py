#!/usr/bin/env python3
"""
Génère DONNEES/page/donnees.json. Règle : la page n'affiche que du mesuré, ou du
calculé à partir de mesures de cette voiture, avec sa marge d'erreur. Tant qu'elle a trop peu
roulé, des valeurs de départ publiées complètent, et la page le dit (analyse/types_depart.py).

Aucun lieu ne doit sortir d'ici : la page est sur Internet, même protégée.
"""
import json
import re
import sys
from datetime import datetime, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

import numpy as np
import pandas as pd

RACINE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RACINE / "analyse"))

import autonomie                                              # noqa: E402
import chemins                                                # noqa: E402
from chemins import FUSEAU                                    # noqa: E402
import lieux                                                  # noqa: E402
import croisements                                           # noqa: E402
import controles                                              # noqa: E402
import tarifs                                                 # noqa: E402
import types_depart                                           # noqa: E402
import recharges                                              # noqa: E402
import reglages                                               # noqa: E402
import releve                                                 # noqa: E402
import voiture                                                # noqa: E402
import trajets as tj                                          # noqa: E402
import voyage                                                 # noqa: E402
from modele import (TRAJETS_MIN, Modele, controle_toutes_saisons, erreur_hors_echantillon, modele_route,  # noqa: E402
                    surcout_hiver)
from vehicule import CAPACITES_KWH, PERTE_CHARGE_RAPIDE, kwh, mesuree  # noqa: E402

RELIEF = chemins.DONNEES / "relief.json"      # facultatif

VITESSES = (90, 100, 110, 120)      # au-delà, trop peu de km roulés pour calculer
DISTANCES = (200, 300, 400, 600, 800)
TEMP_CHAUD = 15                     # °C : sous ce seuil, un trajet ne cale pas la courbe
MOIS_HIVER = (12, 1, 2)
TIRAGES = 1000
RAPIDE = 100                        # km/h : seuil annoncé pour juger la courbe
ROUTE, KM_ROUTE = 80, 50            # sous 50 km roulés à plus de 80 km/h, la courbe ne sait rien d'une voie rapide


def fourchette(points, d=1):
    return [round(x, d) for x in kwh(points)]


def cellule(x):
    """Consommation d'un groupe : % de batterie aux 100 km, marge à 95 %."""
    if x is None:
        return None
    return {"c": round(x["c"], 1), "bas": round(x["bas"], 1), "haut": round(x["haut"], 1), "n": x["n"]}


def par_longueur(t):
    out = []
    for lo, hi, nom in [(0, 5, "moins de 5 km"), (5, 20, "5 à 20 km"), (20, 1e9, "plus de 20 km")]:
        s = t[(t["km"] >= lo) & (t["km"] < hi)]
        if s.empty:
            continue
        out.append({"nom": nom, "n": len(s), "km": round(s["km"].sum()), "points": round(float(s["points"].sum())),
                    "v": round(s["km"][s["h"].notna()].sum() / s["h"].sum()), "conso": cellule(tj.consommation(s))})
    return out


def par_mois(t):
    """Mois par mois, à longueur de trajet comparable."""
    c = lambda s: cellule(tj.consommation(s))
    local = t["debut"].dt.tz_convert(FUSEAU).dt.strftime("%Y-%m")
    return [{"mois": f"{m[5:]}/{m[:4]}", "n": len(s), "km": round(s["km"].sum()),
             "tous": c(s), "courts": c(s[s["km"] < 5]),
             "moyens": c(s[(s["km"] >= 5) & (s["km"] < 20)]),
             "longs": c(s[s["km"] >= 20])} for m, s in t.groupby(local)]


def longs_trajets(m, courbe, lenteur, prix, hiver):
    """Durée et coût, avec une recharge habituelle.

    La marge tire ensemble consommation, surcoût d'hiver et capacité ; cette
    dernière fixe aussi la lenteur (voir voyage.lenteur_habituelle), qui croît
    avec elle. Le MÊME tirage sert à toutes les vitesses : elles partagent le
    modèle, donc ses erreurs. `gain` compare chaque vitesse à la plus lente, ce
    que le recouvrement de deux marges ne permet pas de juger.
    """
    rng = np.random.default_rng(208)
    commun = rng.integers(0, len(m.tirages(VITESSES[0])), TIRAGES)
    u = rng.uniform(0, 1, TIRAGES)
    capacite = CAPACITES_KWH[0] + u * (CAPACITES_KWH[1] - CAPACITES_KWH[0])
    lent = lenteur[0] + u * (lenteur[2] - lenteur[0])
    euros = lambda points, cap: points * cap / 100 / (1 - PERTE_CHARGE_RAPIDE) * prix
    cas = [("chaud", 1.0, np.ones(TIRAGES))]
    if hiver:
        cas.append(("hiver", hiver["facteur"], rng.choice(hiver["tirages"], TIRAGES)))
    out = []
    for d in DISTANCES:
        saisons = {}
        for cle, facteur, facteurs in cas:
            lignes, lent_ref = [], None
            for v in VITESSES:
                r = voyage.trajet(d, v, m.points_km(v) * facteur, courbe, lenteur[1])
                x = m.tirages(v)[commun] * facteurs
                sim = [voyage.trajet(d, v, a, courbe, b) for a, b in zip(x, lent)]
                minutes = np.array([s["min_total"] for s in sim])
                duree = np.percentile(minutes, [2.5, 97.5])
                if lent_ref is None:
                    lent_ref, gain = (r["min_total"], minutes), None
                else:
                    gain = [round(lent_ref[0] - r["min_total"]),
                            *(round(z) for z in np.percentile(lent_ref[1] - minutes, [2.5, 97.5]))]
                cout = np.percentile([euros(s["recharge"], c) for s, c in zip(sim, capacite)],
                                     [2.5, 97.5])
                lignes.append({"v": v, "arrets": r["arrets"],
                               "jusqua": None if r["jusqua"] is None else round(r["jusqua"]),
                               "min_arrets": round(r["min_arrets"]),
                               "min_total": round(r["min_total"]),
                               "duree": [round(z) for z in duree], "gain": gain,
                               "eur_c": round(euros(r["recharge"], np.mean(CAPACITES_KWH))),
                               "eur": [round(z) for z in cout]})
            saisons[cle] = lignes
        out.append({"distance": d, "saisons": saisons})
    return out


def calculateur(m, hiver, total, etat, retro, rapports):
    """« J'arrive avec combien ? » : % de batterie aux 100 km selon l'allure et la saison.

    [milieu, bas, haut]. En hiver, chaque tirage de vitesse est multiplié par un
    tirage du surcoût : multiplier les bornes entre elles élargirait trop.

    C'est la marge d'UN trajet, pas d'une moyenne : s'y ajoute la dispersion des
    trajets déjà prévus (`retro`), ou celle du modèle de vitesse (`rapports`).
    """
    trois = lambda c, x: [round(float(z), 1) for z in (c, *np.percentile(x, [2.5, 97.5]))]
    rng = np.random.default_rng(208)
    bas, haut = (retro["bas"], retro["haut"]) if retro else np.percentile(rapports, [2.5, 97.5])
    moyen = lambda c: c and [round(float(c * k), 1) for k in (1, min(1, bas), max(1, haut))]
    out = {"mixte": moyen(total["c"]),
           "recent": moyen(etat and etat["conso"] and etat["conso"][0]), "chaud": {}, "hiver": {}}
    for v in (50, 70, 80, 90, 100, 110, 120):
        c, x = 100 * m.points_km(v), 100 * m.tirages(v)
        x = x * rng.choice(rapports, len(x))
        out["chaud"][v] = trois(c, x)
        if hiver:
            out["hiver"][v] = trois(c * hiver["facteur"], x * rng.choice(hiver["tirages"], len(x)))
    return out


def annee(export, pos):
    """Kilomètres par an, au COMPTEUR seul : les trajets manquants n'y changent rien."""
    fin = pos["t"].iloc[-1].tz_convert(FUSEAU).tz_localize(None)
    jours = (fin - export["debut"].iloc[0]).days
    km = float(pos["km"].iloc[-1] - export["compteur"].iloc[0])
    return {"jours": jours, "km": round(km), "an": round(km / jours * 365.25, -2)} if jours >= 180 else None


PANNES = []                    # sections tombées pendant ce calcul, dites sur la page


def bornes(r):
    """[la plus rapide, la plus lente, combien] des recharges suivies ; rien sous 5."""
    return [round(min(r), 2), round(max(r), 2), len(r)] if len(r) >= 5 else None


def optionnel(nom, calcul):
    """Un croisement en panne ne doit pas faire disparaître le reste de la page."""
    try:
        return calcul()
    except Exception as e:                                    # noqa: BLE001
        print(f"{nom} indisponible : {type(e).__name__} {e}", file=sys.stderr)
        PANNES.append(nom)
        return None


def facultatif(nom, chemin, lire):
    """Un fichier donné par l'utilisateur : absent, on s'en passe ; illisible, on le dit et on s'en passe."""
    if not chemin.exists():
        return None
    try:
        x = lire(chemin)
        return x if len(x) else None
    except Exception as e:                                    # noqa: BLE001
        print(f"{nom} illisible : {type(e).__name__} {e}", file=sys.stderr)
        PANNES.append(nom)
        return None


def lieux_connus():
    """Communes de l'export et des factures : aucune ne doit être publiée."""
    noms = set()
    if chemins.EXPORT.exists():
        noms |= {m.strip() for m in re.findall(r'\b\d{5}\s+([^";]+?)\s+France', chemins.EXPORT.read_text(encoding="utf-8-sig"))}
    if chemins.FACTURES.exists():
        d = pd.read_csv(chemins.FACTURES, sep=";", comment="#", dtype=str)
        noms |= set(d["lieu"].dropna().str.strip()) if "lieu" in d else set()
    return {n for n in noms if len(n) > 3}


def autonomie_annoncee():
    """Section à part : si elle échoue, le reste de la page doit continuer."""
    try:
        x = autonomie.pour_la_page()
        json.dumps(x, allow_nan=False)                        # une marge impossible à calculer vide cette section, pas la page
        return x
    except Exception as e:                                    # noqa: BLE001
        print(f"autonomie annoncée indisponible : {type(e).__name__} {e}", file=sys.stderr)
        PANNES.append("autonomie affichée")
        return None


def main():
    maintenant = datetime.now(timezone.utc)
    export = facultatif("export de l'application", chemins.EXPORT, tj.lire_export)
    pos = tj.lire_positions(chemins.BASE)
    fact = facultatif("factures", chemins.FACTURES, recharges.lire)
    jeton = json.loads(chemins.JETON.read_text(encoding="utf-8")) if chemins.JETON.exists() else {}

    releves = tj.decouper(pos)
    historique = tj.lire_historique(chemins.HISTORIQUE) if chemins.HISTORIQUE.exists() and len(json.loads(chemins.HISTORIQUE.read_text())) else None
    t = tj.reunir(releves, historique)
    if t.empty or pos.empty:
        print("pas encore de trajet : la page attend")
        return
    t = croisements.avec_meteo(t, chemins.METEO, pos)
    avec_export = export is not None
    export = export if avec_export else tj.sans_export(t)
    b = tj.bilan(t)
    relevees = tj.recharges_relevees(pos)
    supposee = list(CAPACITES_KWH)
    cap = optionnel("capacité", lambda: fact is not None and croisements.capacite(fact, croisements.entieres(t, relevees))) or None
    if cap and cap["coherent"]:
        mesuree(cap["bas"], cap["haut"])
    # La vitesse à la minute n'existe que dans nos relevés : le modèle s'y
    # limite, et aux trajets par temps chaud pour ne pas mélanger deux saisons.
    chauds = releves[releves["temp"] >= TEMP_CHAUD].reset_index(drop=True)
    # Trop peu de trajets : les valeurs de départ s'y ajoutent, et `provisoire` le dit à la page.
    facteur, cale = types_depart.ajustement(releves, float(np.mean(CAPACITES_KWH)))
    types, avec = types_depart.trajets(facteur), lambda a, b: pd.concat([a, b], ignore_index=True) if len(b) else a
    longs = releves[releves["temp"].notna() & (releves["km"] >= 20)]
    dans = lambda x, tr: x[np.array([bool(((tr["debut"] < z) & (z <= tr["fin"])).any()) for z in x["t"]], bool)]
    pos["v"] = tj.vitesses(pos)
    allure = lambda v: pos[pos["v"] >= v]
    sur_route = float(dans(allure(ROUTE), chauds)["dkm"].sum())
    peu = bool(len(chauds) < TRAJETS_MIN or chauds["km"].sum() < types_depart.KM_CHAUDS)        # bool : numpy ne s'écrit pas en JSON
    provisoire = {"vitesse": peu or sur_route < KM_ROUTE, "lent": not peu and sur_route < KM_ROUTE, "cale": cale,
                  "route": len(releves) < TRAJETS_MIN or len(longs) < 10, "trajets": len(releves), "chauds": len(chauds), "faut": TRAJETS_MIN}
    cales = avec(types[types["temp"] >= TEMP_CHAUD], chauds) if provisoire["vitesse"] else chauds
    m = Modele(cales)
    froids = t[t["debut"].dt.month.isin(MOIS_HIVER) & ~(t["temp"] >= TEMP_CHAUD)]
    relief = json.loads(RELIEF.read_text(encoding="utf-8")) if RELIEF.exists() else []
    hiver = surcout_hiver(m, cales, tj.sans_relief(froids, relief))
    hiver = hiver if hiver and hiver["bas"] > 1 else None        # la marge contient « aucun surcoût » : rien d'établi
    rapides = tj.rapides(relevees)             # une nuit sur une prise ne dit rien d'une borne rapide
    try:
        courbe, provisoire["charge"] = voyage.CourbeCharge(rapides), False
    except ValueError:                         # aucune recharge rapide suivie de 20 à 80 %
        courbe, provisoire["charge"] = voyage.CourbeCharge([types_depart.recharge()]), True
    rapports = courbe.rapports(rapides)
    if fact is not None and fact["rapide"].sum() >= 3:
        lenteur, provisoire["lenteur"] = voyage.lenteur_habituelle(fact, courbe, CAPACITES_KWH, PERTE_CHARGE_RAPIDE), False
    elif len(rapports) >= 5 and not provisoire["charge"]:
        lenteur, provisoire["lenteur"] = tuple(float(x) for x in np.percentile(rapports, [25, 50, 75])), False
    else:
        lenteur, provisoire["lenteur"] = types_depart.LENTEUR, True
    r = recharges.resume(fact) if fact is not None else None
    # Un prix : la France d'abord, puis toutes les factures, puis le réglage ; sinon il se déduit des recharges vues, et la page le dit.
    choisi = reglages.lire()["prix_borne"]
    estime = tarifs.estimer(relevees, hors_france=lieux.ailleurs())
    prix = {"v": r["pays"]["France"]["prix"], "source": "france"} if r and "France" in r["pays"] else {"v": r["total"]["prix"], "source": "factures"} if r else \
        {"v": choisi, "source": "reglage"} if choisi else estime
    prix_borne = prix["v"]
    total = tj.consommation(t, supplement=b["arret"])
    provisoire["moyenne"] = total is None
    total = total or tj.consommation(avec(types, t))
    jour = lambda x: x.strftime("%d/%m/%Y")

    roules = export[export["km"] > 0] if avec_export else croisements.tous_les_km(export, t)
    # après la fin de l'export, les trajets mesurés prennent le relais
    suite = t[["debut", "km"]].assign(debut=t["debut"].dt.tz_convert(FUSEAU).dt.tz_localize(None))
    suite = suite[suite["debut"] > export["debut"].max()] if avec_export else suite.iloc[:0]
    mois = tj.km_par_mois(pd.concat([roules[["debut", "km"]], suite]), tj.manques(export, t))
    # km roulés vite, sur les seuls trajets qui calent la courbe (temps chaud)
    vite = dans(allure(RAPIDE), chauds)
    vite = vite.groupby(vite["t"].dt.date)["dkm"].sum().sort_values(ascending=False)

    autonomie = lambda x: round((100 - voyage.RESERVE) / x)
    minutes = lambda x: None if x is None else round(x)
    iso = lambda x: x.strftime("%Y-%m-%d")

    def temperature():
        return [{"lo": x["lo"], "hi": x["hi"], "temp": round(x["temp"], 1),
                 **{k: x[k] and cellule(x[k]) for k in ("courts", "moyens")}}
                for x in croisements.par_temperature(t) if x["courts"] or x["moyens"]]

    def comptes():
        c = croisements.comptes(t, croisements.recharges(t, relevees),
                                [x for x in tj.manques(export, t) if x["ou"] == "mesures"])
        return {k: round(x, 1) for k, x in c.items()}

    def sessions():
        rech = croisements.recharges(t, relevees)
        return {"habitudes": croisements.habitudes(rech),
                "liste": [{"jour": iso(x["debut"].tz_convert(FUSEAU)), "de": x["de"], "a": x["a"], "km": x["km"],
                           "minutes": None if x["minutes"] is None else round(x["minutes"]),
                           "arret": round(x["arret"]) if x.get("arret") else None, "releve": x.get("releve")} for x in rech]}

    def aout():
        v = croisements.voyage_facture(fact, export, pos) if fact is not None and avec_export else None
        return v and {**{k: round(v[k], 2) for k in ("km", "n", "kwh", "eur", "minutes")},
                      "du": jour(v["du"]), "au": jour(v["au"]),
                      "kwh_100": [round(x, 1) for x in v["kwh_100"]],
                      "eur_100": [round(x, 1) for x in v["eur_100"]]}

    def vrais():
        k = hiver["facteur"] if hiver else 1.0
        x = croisements.vrais_voyages(export, t, lambda km, v, froid: voyage.trajet(
            km, v, m.points_km(v) * (k if froid else 1.0), courbe, lenteur[1])["min_total"])
        return {"etapes": x["etapes"] and {c: round(z) for c, z in x["etapes"].items()},
                "voyages": [{"jour": iso(y["debut"]), "km": round(y["km"]), "v": round(y["v"]), "arrets": y["arrets"],
                             **{c: round(y[c]) for c in ("minutes", "min_arrets", "prevu")}} for y in x["voyages"]]}

    def repete():
        c = croisements.trajet_repete(t)
        return c and {"km": round(c["km"], 1), "n": c["n"], "rapport": [round(c[k], 1) for k in ("rapport", "r_bas", "r_haut")],
                      "groupes": [{"nom": x["nom"], "n": x["n"], "minutes": round(x["minutes"]),
                                   "points": [round(x[k], 1) for k in ("c", "bas", "haut")]} for x in c["groupes"]]}

    def capacite():
        return cap and {"n": cap["n"], "coherent": bool(cap["coherent"]), "bas": round(cap["bas"], 1), "haut": round(cap["haut"], 1)}

    def garee():
        g = croisements.perte_garee(t)
        return g and {k: round(x, 2) for k, x in g.items()}

    fin_locale = maintenant.astimezone(ZoneInfo(FUSEAU)).replace(tzinfo=None)
    def depart():
        d = croisements.cout_depart(t)
        return d and {k: round(x, 2) for k, x in d.items()}

    etat = optionnel("état", lambda: croisements.etat(chemins.RELEVES, t))
    vu = pd.Timestamp(etat["t"]) if etat else pos["t"].iloc[-1]                  # jusqu'où l'on sait qu'elle n'a pas bougé
    retro = optionnel("rétro-test", lambda: croisements.retro_test(t))
    # Jamais plus de 20 km d'un coup : pas de précision à annoncer, et la dispersion vient des trajets publiés.
    hors = erreur_hors_echantillon(cales)
    sans_longs, hors = hors is None, hors or erreur_hors_echantillon(types[types["temp"] >= TEMP_CHAUD])
    def temperature_recharge(x):
        fin = x["debut"] + pd.Timedelta(minutes=x["minutes"])
        z = pos[(pos["t"] >= x["debut"]) & (pos["t"] <= fin)]["temp"].mean()
        return None if np.isnan(z) else round(float(z))

    def profil(x):
        """[niveau, % par minute] d'une recharge suivie, au milieu de chaque palier."""
        if not x["suivie"] or x["a"] - x["de"] < 20:
            return None
        v, out, i = voyage.CourbeCharge._vitesses(x), [], 0
        while i < 100:
            j = i
            while j < 100 and (v[j] == v[i] or (np.isnan(v[j]) and np.isnan(v[i]))):
                j += 1
            if not np.isnan(v[i]):
                out.append([round((i + j) / 2, 1), round(float(v[i]), 2)])
            i = j
        return out

    def hiver_confirme():
        tous = tj.sans_relief(releves, relief)
        froid = tous[tous["temp"] < TEMP_CHAUD]
        if len(froid) < tj.N_MIN or provisoire["vitesse"] or dans(allure(RAPIDE), tous)["dkm"].sum() < 100:
            return None
        x = controle_toutes_saisons(tous)
        return {**{k: round(z, 1) for k, z in x.items()}, "n": len(froid), "km": round(froid["km"].sum())}

    data = {
        "route": optionnel("modèle de trajet", lambda: (lambda x: x and {k: float(f"{v:.5g}") for k, v in x.items()})(modele_route(avec(types, releves) if provisoire["route"] else tj.sans_relief(releves, relief)))),
        "vitesse_hiver": optionnel("contrôle d'hiver de la vitesse", hiver_confirme),
        "etat": etat,
        "retro": retro and {k: round(x, 2) if isinstance(x, float) else x for k, x in retro.items()},
        "depart": optionnel("départ à froid", depart),
        "attente": optionnel("attente contact mis", lambda: croisements.attente(croisements.lignes_sures(chemins.RELEVES))),
        "temperature": optionnel("température", temperature),
        "sessions": optionnel("recharges déduites", sessions),
        "aout": optionnel("voyage facturé", aout),
        "capacite": optionnel("capacité", capacite),
        "garee": optionnel("perte à l'arrêt", garee),
        "repete": optionnel("trajet répété", repete),
        "tenir": optionnel("jours sans recharge", lambda: croisements.tenir(
            t, [x for x in tj.manques(export, t) if x["ou"] != "export"],
            jusqua=vu.tz_convert(FUSEAU).tz_localize(None).normalize())),
        "calendrier": optionnel("calendrier", lambda: croisements.calendrier(
            croisements.tous_les_km(export, t), pd.Timestamp(fin_locale).normalize(), tj.manques(export, t))),
        "annee": optionnel("bilan annuel", lambda: croisements.bilan_annuel(export, t, croisements.calendrier(
            croisements.tous_les_km(export, t), pd.Timestamp(fin_locale).normalize(), tj.manques(export, t)),
            pd.Timestamp(fin_locale))),
        "soin": optionnel("soin", lambda: croisements.soin(
            t, croisements.recharges(t, relevees), maintenant=vu, niveau=None if pos["en_charge"].iloc[-1] else float(pos["niveau"].iloc[-1]))),
        "vrais": optionnel("vrais", vrais),
        "semaine": optionnel("semaine", lambda: croisements.semaine(croisements.calendrier(
            croisements.tous_les_km(export, t), pd.Timestamp(fin_locale).normalize(), tj.manques(export, t)))),
        "heures": optionnel("heures", lambda: croisements.heures(export, t)),
        "journal": optionnel("journal", lambda: croisements.journal(t)),
        "calcul": calculateur(m, hiver, total, etat, retro, hors["rapports"]),
        "voiture": voiture.lire(),
        "genere_le": maintenant.isoformat(timespec="seconds"),
        "dernier_releve": max(pos["t"].iloc[-1], t["fin"].iloc[-1]).isoformat(),
        "capacites_kwh": CAPACITES_KWH, "capacites_supposees": supposee,
        "jeton": {k: jeton.get(k) for k in ("etat", "message", "automatique")},
        "controles": controles.tous(export, pos, t, jeton, maintenant, vu),
        "provisoire": provisoire, "prix": prix,
        "bilan": {"km": round(b["km"]), "points": round(b["points"]),
                  "km_par_plein": round(1e4 / total["c"]),
                  "plein_marge": [round(1e4 / total["haut"]), round(1e4 / total["bas"])],
                  "autonomie": autonomie(total["c"] / 100),
                  "autonomie_marge": [autonomie(total[k] / 100) for k in ("haut", "bas")],
                  "kwh_100": fourchette(total["c"]),
                  "trajets": len(t), "debut": jour(b["debut"]), "fin": jour(b["fin"])},
        "mois": par_mois(t),
        "longueurs": par_longueur(t),
        "vitesse": {
            "courbe": [{"v": v, "c": round(100 * m.points_km(v), 1),
                        "bas": round(100 * m.intervalle(v)[0], 1),
                        "haut": round(100 * m.intervalle(v)[1], 1),
                        "kwh": fourchette(100 * m.points_km(v), 0),
                        "autonomie": autonomie(m.points_km(v)),
                        "autonomie_marge": [autonomie(x) for x in m.intervalle(v)[::-1]]}
                       for v in range(30, 121, 10)],
            "trajets": [{"v": round(x.v), "c": round(100 * x.points / x.km, 1),
                         "km": round(x.km, 1)} for x in chauds[chauds["km"] >= 5].itertuples()],
            "n": len(chauds), "km": round(chauds["km"].sum()), "seuil": TEMP_CHAUD,
            "temp": [round(cales["temp"].min()), round(cales["temp"].max())],
            "rapides": {"seuil": RAPIDE, "km": round(float(vite.sum())), "jours": len(vite),
                        "deux_jours": round(float(vite.iloc[:2].sum()))},
            # avec les valeurs de départ, ce contrôle jugerait des trajets fictifs : rien à en dire
            "controle": None if provisoire["vitesse"] or sans_longs else {k: round(x, 1) for k, x in hors.items() if k != "rapports"}},
        "charge": {
            "perte": PERTE_CHARGE_RAPIDE,
            "courbe": [{"soc": s, "pm": round(float(courbe.points_min[s]), 2)}
                       for s in range(*courbe.mesure)],
            # la recharge de référence peut n'avoir commencé qu'à 14 % : elle bat quand même une recharge entière plus lente
            "min_10_80": None if provisoire["charge"] else minutes(min(courbe.minutes(10, 80), tj.duree_relevee(rapides, 10, 80) or np.inf)),
            "min_80_100": minutes(tj.duree_relevee(rapides, 80, 100)),
            "relevees": [{"jour": jour(x["debut"]), "de": x["de"], "a": x["a"],
                          "minutes": round(x["minutes"]) if x["suivie"] else None,
                          "temp": temperature_recharge(x), "profil": profil(x)}
                         for x in rapides]},
        "voyage": {"reserve": voyage.RESERVE, "fixe": voyage.T_FIXE_MIN,
                   "lenteur": [round(x, 2) for x in lenteur],
                   "bornes": bornes(rapports),
                   "hiver": hiver and {"publie": provisoire["vitesse"], **{k: round(hiver[k], 2) for k in ("n", "jours", "facteur", "bas", "haut")}},
                   "distances": longs_trajets(m, courbe, lenteur, prix_borne, hiver)},
        "annonce": autonomie_annoncee(),
        "factures": r and {
            "debut": jour(r["debut"]), "fin": jour(r["fin"]),
            "total": {k: round(x, 2) for k, x in r["total"].items()},
            "reseaux": [{**x, **{k: round(x[k], 3) for k in ("prix", "bas", "haut")}, "kwh": round(x["kwh"]), "kw": round(x["kw"])} for x in recharges.par_reseau(fact)],
            "kw_median": round(r["kw_median"]), "kw_max": round(r["kw_max"]),
            "n_rapides": r["n_rapides"],
            "pays": [{"pays": p, "n": x["n"], "kwh": round(x["kwh"]), "eur": round(x["eur"], 2),
                      "prix": round(x["prix"], 3),
                      "eur_100": [round(k / (1 - PERTE_CHARGE_RAPIDE) * x["prix"], 1)
                                  for k in kwh(100 * m.points_km(110))]}
                     for p, x in r["pays"].items()]},
        "usage": {"n": len(roules), "km": round(float(roules["km"].sum())),
                  "debut": jour(roules["debut"].min()), "fin": jour(roules["debut"].max()),
                  "suite_km": round(float(suite["km"].sum())),
                  "compteur": annee(export, pos),
                  "courts": round(100 * float((roules["km"] < 5).mean())),
                  "mois": mois},
    }

    if data["sessions"]:
        data["comptes"] = optionnel("vérification des comptes", comptes)
        data["controles"] += controles.comptes(data["comptes"])
    # en dernier : toutes les sections sont passées. Au début, une section vide faute de trajets n'est pas une panne.
    if chemins.RELEVES.exists():
        data["controles"] += optionnel("niveau", lambda: controles.niveau_fige([json.loads(x) for x in releve.lignes(chemins.RELEVES)][-3000:])) or []
    data["controles"] += controles.sections(PANNES if len(t) >= TRAJETS_MIN else [p for p in PANNES if p in ("export de l'application", "factures")])
    brut = json.dumps(data, ensure_ascii=False, separators=(",", ":"), allow_nan=False)
    fuites = [n for n in lieux_connus() if re.search(rf"\b{re.escape(n)}\b", brut, re.I)]
    if fuites:
        sys.exit(f"Publication refusée : {len(fuites)} nom(s) de lieu dans les données.")
    chemins.PAGE.mkdir(parents=True, exist_ok=True)
    chemins.ecrire(chemins.PAGE / "donnees.json", brut)
    print(f"✓ {len(t)} trajets mesurés jusqu'au {jour(b['fin'])}, {len(relevees)} recharges relevées, "
          f"jeton : {jeton.get('etat', 'inconnu')}")


if __name__ == "__main__":
    main()
