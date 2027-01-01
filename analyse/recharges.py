"""
Factures de recharge publiques (Chargemap), envoyées depuis la page Réglages.

Énergie et prix sont ceux de la facture : ils incluent les pertes de charge.
"""
import pandas as pd

SEUIL_RAPIDE_KW = 22      # au-dessus, c'est forcément du courant continu : le
                          # chargeur embarqué de l'e-208 plafonne à 7,4 ou 11 kW


PAYS = {"F": "France", "FR": "France", "CH": "Suisse", "B": "Belgique", "BE": "Belgique", "L": "Luxembourg", "LU": "Luxembourg", "D": "Allemagne", "DE": "Allemagne",
        "A": "Autriche", "AT": "Autriche", "E": "Espagne", "ES": "Espagne", "I": "Italie", "IT": "Italie", "NL": "Pays-Bas", "P": "Portugal", "PT": "Portugal"}


def _pays(code):
    """Le pays d'un code postal, sans colonne `pays` : « CH-1000 » le dit ; cinq chiffres seuls, la France ; sinon, hors de France."""
    code = str(code or "").strip().upper()
    prefixe, _, _ = code.partition("-")
    if prefixe in PAYS:
        return PAYS[prefixe]
    return "France" if len(code) == 5 and code.isdigit() else "Hors de France"


def lire(chemin):
    d = pd.read_csv(chemin, sep=";", encoding="utf-8-sig", comment="#", dtype={"code_postal": str})
    d.columns = [c.strip() for c in d.columns]
    for c in ("debut", "fin"):
        d[c] = pd.to_datetime(d["date"] + " " + d[c], format="%d/%m/%Y %H:%M:%S")
    d.loc[d["fin"] < d["debut"], "fin"] += pd.Timedelta(days=1)     # passage de minuit
    d = d[d["energie_kwh"] > 0.1].reset_index(drop=True)            # sessions avortées
    d["minutes"] = (d["fin"] - d["debut"]).dt.total_seconds() / 60
    d["kw"] = d["energie_kwh"] / d["minutes"] * 60
    d["rapide"] = d["kw"] > SEUIL_RAPIDE_KW
    dit = d["pays"].fillna("").astype(str).str.strip() if "pays" in d else pd.Series("", index=d.index)
    d["pays"] = [str(a)[:30] or _pays(b) for a, b in zip(dit, d["code_postal"])]
    return d.drop(columns="date")


# Un même réseau change d'écriture d'une facture à l'autre (« IONITY », « Ionity France »). Le mot sert aussi à le reconnaître dans le nom d'une borne.
RESEAUX = {"ionity": "Ionity", "electra": "Electra", "allego": "Allego", "atlante": "Atlante", "powerdot": "Powerdot", "dreamenergy": "Dream Energy",
           "ikea": "Ikea", "fastned": "Fastned", "tesla": "Tesla", "totalenergies": "TotalEnergies", "izivia": "Izivia", "reveo": "Révéo", "lidl": "Lidl"}


def reseau(nom):
    bas = nom.lower().replace("é", "e").replace(" ", "")               # « Power Dot » et « Powerdot »
    return next((m for m in RESEAUX if m in bas), None)


def par_reseau(d, pays="France"):
    """Prix payé par réseau dans ce pays (partout, s'il n'y a rien), du moins cher au plus cher. `bas` et `haut` : la recharge la moins chère et la plus chère."""
    d = (d[d["pays"] == pays] if (d["pays"] == pays).any() else d).assign(mot=lambda x: x["reseau"].map(reseau), p=lambda x: x["cout_eur"] / x["energie_kwh"])
    out = [{"mot": m, "nom": RESEAUX[m], "n": len(s), "kwh": float(s["energie_kwh"].sum()), "prix": float(s["cout_eur"].sum() / s["energie_kwh"].sum()),
            "bas": float(s["p"].min()), "haut": float(s["p"].max()), "kw": float(s["energie_kwh"].sum() / s["minutes"].sum() * 60),
            "rapide": bool(s["rapide"].all())} for m, s in d.dropna(subset=["mot"]).groupby("mot")]
    return sorted(out, key=lambda x: x["prix"])


def resume(d):
    """Prix moyens pondérés par l'énergie, puissance sur la charge rapide seule."""
    def bloc(s):
        return {"n": len(s), "kwh": float(s["energie_kwh"].sum()),
                "eur": float(s["cout_eur"].sum()),
                "prix": float(s["cout_eur"].sum() / s["energie_kwh"].sum())}
    r = d[d["rapide"]]
    return {"total": bloc(d), "pays": {p: bloc(s) for p, s in d.groupby("pays")},
            "kw_median": float(r["kw"].median()), "kw_max": float(r["kw"].max()),
            "n_rapides": len(r), "debut": d["debut"].min(), "fin": d["fin"].max()}
