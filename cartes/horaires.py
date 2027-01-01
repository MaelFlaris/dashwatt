"""Lit les horaires déclarés des bornes (format « opening_hours », en anglais ou en français).

    semaine("Mo-Fr 08:00-12:00,14:00-18:00")  ->  7 listes [[480, 720], [840, 1080]] … en minutes, lundi d'abord
    0 : ouvert en permanence ; None : illisible ou absent.
"""
import re

JOURS = {"mo": 0, "tu": 1, "we": 2, "th": 3, "fr": 4, "sa": 5, "su": 6, "lu": 0, "ma": 1, "me": 2, "je": 3, "ve": 4, "di": 6}
J = "(?:" + "|".join(JOURS) + ")"
MORCEAU = re.compile(rf"\s*(?:(?P<jours>{J}(?:\s*-\s*{J})?(?:\s*,\s*{J}(?:\s*-\s*{J})?)*)\b|(?P<h1>\d{{1,2}}):(?P<m1>\d\d)\s*-\s*(?P<h2>\d{{1,2}}):(?P<m2>\d\d)"
                     r"|(?P<ferme>off|closed)\b|(?P<toujours>24/7)|(?P<sep>[,;]))\s*", re.I)


def semaine(texte):
    s = re.sub(r"\b(mon|tue|wed|thu|fri|sat|sun)\b", lambda m: m[0][:2], str(texte or "").strip(), flags=re.I)
    if not s or s.lower() == "nan":
        return None
    S, jours, i, remis = [[] for _ in range(7)], range(7), 0, set()
    regle = lu = 0                                      # « ; » ouvre une règle, qui remplace la précédente pour ses jours
    while i < len(s):
        m = MORCEAU.match(s, i)
        if not m or m.end() == i:
            return None                                 # un seul mot inconnu : on ne devine pas
        i = m.end()
        if m["toujours"]:
            return 0
        if m["sep"]:
            if m["sep"] == ";":
                regle, jours = regle + 1, range(7)
        elif m["jours"]:
            jours = []
            for bout in m["jours"].lower().split(","):
                b = [JOURS[x.strip()] for x in bout.split("-")]
                jours += [(b[0] + k) % 7 for k in range((b[-1] - b[0]) % 7 + 1)]
        else:
            lu += 1
            for j in jours:
                if (regle, j) not in remis and any(r < regle for r, k in remis if k == j):
                    S[j] = []
                remis.add((regle, j))
            if m["ferme"]:
                continue
            a, b = int(m["h1"]) * 60 + int(m["m1"]), int(m["h2"]) * 60 + int(m["m2"])
            if a >= 1440 or b > 1440:
                return None
            if b == 0 or b >= 1435:
                b = 1440
            for j in jours:
                if b > a:
                    S[j].append([a, b])
                else:                                   # passe minuit
                    S[j].append([a, 1440])
                    S[(j + 1) % 7].append([0, b])
    if not lu:
        return None
    for j, l in enumerate(S):                           # tranches qui se touchent ou se recouvrent
        f = []
        for a, b in sorted(l):
            if f and a <= f[-1][1]:
                f[-1][1] = max(f[-1][1], b)
            else:
                f.append([a, b])
        S[j] = f
    return 0 if all(l and l[0][0] <= 5 and l[0][1] == 1440 for l in S) else S if any(S) else None
