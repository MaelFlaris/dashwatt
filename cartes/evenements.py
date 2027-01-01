#!/usr/bin/env python3
"""Accidents, travaux, fermetures et bouchons signalés sur le réseau national, pour le calculateur de trajet.

    python3 cartes/evenements.py [--si-utile]

Source : Bison Futé, « événements routiers temps réel », Licence Ouverte. Toute la France est lue en bloc : la requête ne dit
rien du trajet. Couvre les routes nationales et les autoroutes sans péage (A75, A20…), pas les autoroutes concédées ni les
départementales. Un fichier complet de temps en temps, puis un petit fichier numéroté par changement : chaque situation
reçue remplace la précédente, une fin la retire.

Reçu sans chiffrement : tout est tenu pour douteux. Taille bornée, pas de DTD, codes traduits par une table, noms filtrés.
"""
import json
import os
import re
import sys
import time
import urllib.error
import urllib.request
import xml.etree.ElementTree as ET
from datetime import datetime, timedelta, timezone
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "analyse"))
from chemins import CARTES as BRUT, FONDS, PAGE, SITE  # noqa: E402

CIBLE, MEMOIRE, POINTS = PAGE / "evenements.json", BRUT / "evenements.json", FONDS / "routes-points.npz"
URL = "http://tipi.bison-fute.gouv.fr/bison-fute-ouvert/publicationsDIR/Evenementiel-DIR/grt/RRN/"
TROUS, MAX_FICHIERS, LOIN_M = 4, 400, 400
CAP = {"northBound": 0, "northEastBound": 45, "eastBound": 90, "southEastBound": 135, "southBound": 180, "southWestBound": 225,
       "westBound": 270, "northWestBound": 315}
# type → ce que la page sait dire. Absent : rien d'utile pour le conducteur (déviation d'une bretelle, consigne aux poids lourds…)
NATURE = {"Accident": "accident", "AbnormalTraffic": "bouchon", "VehicleObstruction": "panne", "GeneralObstruction": "obstacle",
          "EnvironmentalObstruction": "eboulement", "AnimalPresenceObstruction": "animaux", "InfrastructureDamageObstruction": "chaussee",
          "MaintenanceWorks": "travaux", "ConstructionWorks": "travaux", "SpeedManagement": "vitesse"}
GESTION = {"roadClosed": "fermee", "closedPermanentlyForTheWinter": "fermee", "carriagewayClosures": "fermee", "laneClosures": "voie",
           "singleAlternateLineTraffic": "alternat", "narrowLanes": "etroites", "contraflow": "basculement"}
BREFS = {"accident", "bouchon", "panne", "obstacle", "animaux"}       # sans fin annoncée, oubliés au bout de 12 h


def lire(nom, maxi, depuis=None):
    q = urllib.request.Request(URL + nom, headers={"If-Modified-Since": depuis} if depuis else {})
    with urllib.request.urlopen(q, timeout=30) as r:
        b = r.read(maxi + 1)
        if len(b) > maxi:
            raise ValueError(f"{nom} : trop gros")
        return b, r.headers.get("Last-Modified")


def analyser(octets):
    """→ (numéro de publication ou None, {identifiant: [enregistrements]})"""
    if b"<!DOCTYPE" in octets or b"<!ENTITY" in octets:
        raise ValueError("DTD refusée")
    n = "{http://datex2.eu/schema/2/2_0}"
    r = ET.fromstring(octets)
    out = {}
    for s in r.iter(n + "situation"):
        ident = s.get("id") or ""
        if re.fullmatch(r"[\w-]{3,60}", ident):
            out[ident] = [x for x in (enregistrement(e, n) for e in s.iter(n + "situationRecord")) if x]
    numero = r.findtext(f".//{n}feedType") or ""
    return int(numero) if re.fullmatch(r"\d{1,9}", numero) else None, out


def enregistrement(e, n):
    t = (e.get("{http://www.w3.org/2001/XMLSchema-instance}type") or "").split(":")[-1]
    dit = lambda cle: e.findtext(f".//{n}{cle}") or ""
    tous = lambda cle: [x.text or "" for x in e.iter(n + cle)]
    quoi = NATURE.get(t) or GESTION.get(dit("roadOrCarriagewayOrLaneManagementType"))
    if t == "WeatherRelatedRoadConditions":
        quoi = "neige" if re.search("snow|ice|frost", dit("weatherRelatedRoadConditionType"), re.I) else "meteo"
    if t == "RoadsideServiceDisruption" and dit("roadsideServiceDisruptionType") == "serviceAreaClosed":
        quoi = "aire"
    if not quoi or dit("end") == "true":
        return None
    ou = []
    for p in e.iter(n + "pointCoordinates"):
        la, lo = float(p.findtext(n + "latitude")), float(p.findtext(n + "longitude"))
        if 41 < la < 51.5 and -5.5 < lo < 10 and [la, lo] not in ou:
            ou.append([la, lo])
    if not ou:
        return None
    noms = [(p.findtext(f"{n}tpegOtherPointDescriptorType"), p.findtext(f".//{n}value") or "") for p in e.iter(n + "name")]
    propre = lambda s: re.sub(r"[^\w' .-]", "", s).strip()[:50]
    route = next((v for c, v in noms if c == "linkName" and re.fullmatch(r"[AN] ?\d{1,4}[A-Z]?", v)), "")
    if not route and (m := re.fullmatch(r"([AN])0*(\d{1,4})", dit("roadNumber"))):
        route = m[1] + m[2]
    bretelle = "lipRoad" in dit("carriageway")
    vitesse = re.fullmatch(r"(\d{2,3})(\.0+)?", dit("temporarySpeedLimit"))
    if quoi == "vitesse" and not vitesse:
        return None
    periode = " ".join(p.findtext(f".//{n}value") or "" for p in e.iter(n + "validPeriod")).lower()
    return {"quoi": quoi, "ou": ou[:2], "route": route.replace(" ", ""), "ville": next((propre(v) for c, v in noms if c == "townName"), ""),
            "cap": CAP.get(dit("tpegDirection")), "de": dit("overallStartTime") or None, "a": dit("overallEndTime") or None,
            "bretelle": bretelle, "accotement": bool(tous("lane")) and set(tous("lane")) <= {"hardShoulder", "verge", "centralReservation"},
            "vitesse": int(vitesse[1]) if vitesse else None, "periode": "nuit" if "nuit" in periode else "jour" if "jour" in periode else None}


def en_cours(x, maintenant):
    """Vaut maintenant ou dans les 24 h. Un accident sans fin annoncée n'est plus cru au bout de 12 h."""
    de = datetime.fromisoformat(x["de"]) if x["de"] else None
    a = datetime.fromisoformat(x["a"]) if x["a"] else None
    if a and a <= maintenant or de and de > maintenant + timedelta(hours=24):
        return False
    return bool(a or x["quoi"] not in BREFS or de and maintenant - de < timedelta(hours=12))


def accrocher(x, reseau):
    """→ [[arête, hm depuis son début, sens]] pour chaque bout. Sens : 1 début → fin de l'arête, 2 l'inverse, 0 les deux ou inconnu."""
    from pyproj import Transformer
    out = []
    for la, lo in x["ou"]:
        p = np.array(Transformer.from_crs(4326, 2154, always_xy=True).transform(lo, la))
        ou = reseau["auto" if x["route"].startswith("A") else "tout"]
        d = np.hypot(*(reseau["xy"][ou] - p).T)
        if d.min() > LOIN_M:
            continue
        i = ou[int(d.argmin())]
        a, b = max(0, i - 1), min(len(reseau["arete"]) - 1, i + 1)
        a, b = a if reseau["arete"][a] == reseau["arete"][i] else i, b if reseau["arete"][b] == reseau["arete"][i] else i
        t, sens = (reseau["xy"][b] - reseau["xy"][a]).astype(float), 0
        if x["cap"] is not None and np.hypot(*t):
            c = float(t @ [np.sin(np.radians(x["cap"])), np.cos(np.radians(x["cap"]))] / np.hypot(*t))
            sens = 1 if c > .25 else 2 if c < -.25 else 0             # route en travers du sens annoncé : on ne tranche pas
        out.append([int(reseau["arete"][i]), round(float(reseau["km"][i]) * 10), sens])
    return out


def lire_reseau():
    with np.load(POINTS) as z:
        auto = z["autoroute"]
        return {"xy": z["xy"].astype(float), "arete": z["arete"], "km": z["km"], "auto": np.flatnonzero(auto), "tout": np.arange(len(auto)), "version": str(z["version"])}


def mettre_a_jour(m):
    try:
        b, date = lire("content.xml", 30_000_000, m.get("date"))
        numero, complet = analyser(b)
        if not complet or numero is None:
            raise ValueError("fichier complet vide")
        if numero >= m.get("dernier", 0) or not m.get("situations"):
            m.update(date=date, dernier=numero, situations=complet)
    except urllib.error.HTTPError as e:
        if e.code != 304:
            raise
    n, trous = m["dernier"], 0
    for _ in range(MAX_FICHIERS):
        n += 1
        try:
            _, s = analyser(lire(f"{n}.xml", 3_000_000)[0])
            m["situations"].update(s)
            m["dernier"], trous = n, 0
        except urllib.error.HTTPError as e:
            trous += 1
            if e.code != 404 or trous >= TROUS:
                break
        except (ValueError, TypeError, ET.ParseError):                 # un fichier illisible n'arrête pas les suivants
            m["dernier"] = n
    return m


def main():
    age = lambda f: time.time() - f.stat().st_mtime if f.exists() else 1e9
    if "--si-utile" in sys.argv:
        from bornes_direct import attente
        if age(CIBLE) < (270 if attente() < 1 else 1500):
            return
    try:
        m = json.loads(MEMOIRE.read_text(encoding="utf-8"))
        m["situations"], m["dernier"]
    except (OSError, ValueError, KeyError, TypeError):
        m = {}
    if age(MEMOIRE) > 6 * 3600:                                        # trop de retard à rattraper : on repart du fichier complet
        m = {}
    m = mettre_a_jour(m)
    maintenant, reseau, L = datetime.now(timezone.utc), None, []
    for cle in list(m["situations"]):
        garder = [x for x in m["situations"][cle] if en_cours(x, maintenant)]
        if not garder:
            del m["situations"][cle]
            continue
        m["situations"][cle] = garder
        for x in garder:
            if "sur" not in x:
                reseau = reseau or lire_reseau()
                x["sur"], x["version"] = accrocher(x, reseau), reseau["version"]
            if x["sur"] and not x["bretelle"]:
                L.append({k: v for k, v in x.items() if k in ("quoi", "route", "ville", "de", "a", "accotement", "vitesse", "periode", "sur") and v})
    version = {x["version"] for s in m["situations"].values() for x in s}
    if len(version) > 1:                                               # le réseau a changé : tout sera raccroché au prochain passage
        for s in m["situations"].values():
            for x in s:
                x.pop("sur", None)
    for f, c in ((MEMOIRE, m), (CIBLE, {"lu": maintenant.isoformat(timespec="seconds"), "routes": max(version, default=None), "liste": L})):
        tmp = f.with_suffix(".tmp")
        tmp.write_text(json.dumps(c, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
        os.replace(tmp, f)
    print(f"événements : {len(L)} sur le réseau, n° {m['dernier']}")


if __name__ == "__main__":
    main()
