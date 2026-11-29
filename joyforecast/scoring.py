"""Notation des modèles selon l'échéance, par spot et tous spots confondus.

Pour une heure prévue V et une échéance L, on prend la prévision qui était disponible L heures
avant V (la plus récente émise au plus tard à V − L) et on la compare au relevé de l'heure V.

Chaque heure reçoit un score continu (1 si exact, 0,5 à un écart de `half`). La note est la
moyenne des scores après retrait des pires heures (`trim`), ce qui la rend robuste aux ratés
isolés ; l'écart médian et la part de gros ratés sont donnés à côté. Les scores sont accumulés
dans des histogrammes : mémoire bornée quelle que soit la durée de l'historique, et agrégation
tous spots confondus par simple addition.
"""
import math
from bisect import bisect_right
from collections import Counter, defaultdict
from itertools import groupby

from config import BUOYS, SCORING, SPOTS
from .kinds import KINDS
from .store import fetch_times

ALL = "all"                                # clé de l'agrégat tous spots confondus
ERR_BIN = {"wind": 0.1, "wave": 0.02}      # résolution de l'écart médian (kt, m)
LOG_BIN = 0.01                             # résolution du coefficient de calage (en log)
MAX_FETCH_GAP_S = 2 * 3600                 # une prévision n'est « disponible » que si le modèle a
                                           # été lu avec succès dans les 2 h précédentes


def targets():
    """Ce qui est noté : le vent au point de chaque spot face à sa station, la houle au point
    de chaque bouée face à la bouée. {famille: {cible: (point de prévision, relevés)}}"""
    return {"wind": {sid: (sid, s["wind_station"]) for sid, s in SPOTS.items()},
            "wave": {bid: (f"buoy:{bid}", bid) for bid in BUOYS}}


# --- Relevés et paires prévision / relevé ---------------------------------------------------

def nearest_hour(ts):
    """Heure ronde la plus proche ; une demi-heure exacte va à l'heure suivante."""
    return (ts + 1800) // 3600 * 3600


def hourly_obs(db, kind, obs_id):
    """Relevés ramenés à l'heure ronde, comme les prévisions : {heure: (valeur 1, valeur 2)}.
    Vent : moyen à ±15 min de l'heure, rafale max sur l'heure précédente (comme les modèles).
    Houle : moyennes de Hs et de Tp à ±30 min de l'heure."""
    if kind == "wind":
        speeds, gusts = defaultdict(list), {}
        for ts, speed, gust in db.execute(
                "SELECT ts, speed, gust FROM wind_obs WHERE station = ?", (obs_id,)):
            hour = nearest_hour(ts)
            if speed is not None and abs(ts - hour) <= 900:
                speeds[hour].append(speed)
            if gust is not None:
                end = -(-ts // 3600) * 3600          # fin de l'heure qui contient ts
                gusts[end] = max(gusts.get(end, gust), gust)
        return {h: (sum(v) / len(v), gusts.get(h)) for h, v in speeds.items()}
    heights, periods = defaultdict(list), defaultdict(list)
    for ts, hs, tp in db.execute("SELECT ts, hs, tp FROM wave_obs WHERE buoy = ?", (obs_id,)):
        hour = nearest_hour(ts)
        heights[hour].append(hs)
        if tp is not None:
            periods[hour].append(tp)
    return {h: (sum(v) / len(v), sum(periods[h]) / len(periods[h]) if periods[h] else None)
            for h, v in heights.items()}


def pairs(db, kind, point, obs_id, now):
    """Paires (modèle, heure prévue, échéance h, prévision 1, prévision 2, relevé 1, relevé 2)
    pour chaque échéance de SCORING["leads_h"], heures notables seulement.

    L'archive ne garde une prévision que quand elle change : la ligne en vigueur à V − L
    n'est donc valable que si le modèle a bien été lu peu avant V − L. Sinon (panne, modèle
    refusé), on ignorerait qu'elle est périmée et on la noterait comme une courte échéance."""
    obs = hourly_obs(db, kind, obs_id)
    fetched = fetch_times(db, kind)
    c1, c2 = KINDS[kind]["cols"][:2]
    rows = db.execute(f"SELECT model, valid, issued, {c1}, {c2} FROM {kind}_forecast "
                      f"WHERE point = ? AND valid <= ? ORDER BY model, valid, issued", (point, now))
    for (model, valid), group in groupby(rows, key=lambda r: (r[0], r[1])):
        o1, o2 = obs.get(valid, (None, None))
        if o1 is None:
            continue
        group = list(group)
        issued = [r[2] for r in group]
        reads = fetched.get(model, [])
        for lead in SCORING["leads_h"]:
            at = valid - lead * 3600
            i = bisect_right(issued, at) - 1
            j = bisect_right(reads, at) - 1
            if i < 0 or j < 0 or reads[j] < at - MAX_FETCH_GAP_S:
                continue
            if group[i][3] is not None and is_scored(kind, group[i][3], o1):
                yield model, valid, lead, group[i][3], group[i][4], o1, o2


# --- Règles ---------------------------------------------------------------------------------

def is_scored(kind, forecast, observed):
    floor = SCORING[kind]["min"]
    return forecast >= floor or observed >= floor


def half(kind, observed):
    """Écart qui vaut un score de 0,5."""
    rule = SCORING[kind]
    return rule["half"] if kind == "wind" else max(rule["half_min"], rule["half_rel"] * observed)


def hour_score(kind, forecast, observed):
    return 2 ** -(((forecast - observed) / half(kind, observed)) ** 2)


def calibration(db, kind, point, obs_id, now):
    """{modèle: coefficient} tel que relevé ≈ coefficient × prévision (médiane des rapports)."""
    logs = defaultdict(Counter)
    for model, _, lead, f1, _, o1, _ in pairs(db, kind, point, obs_id, now):
        if lead <= SCORING["calibration_max_lead_h"] and f1 > 0 and o1 > 0:
            logs[model][round(math.log(o1 / f1) / LOG_BIN)] += 1
    return {model: round(min(2.0, max(0.5, math.exp(median(hist) * LOG_BIN))), 3)
            for model, hist in logs.items()}


# --- Accumulation ---------------------------------------------------------------------------

def median(hist):
    """Médiane d'un histogramme {case: effectif} (en unités de case)."""
    total, seen = sum(hist.values()), 0
    for key in sorted(hist):
        seen += hist[key]
        if seen * 2 >= total:
            return key
    return None


class Tally:
    """Histogrammes des scores (bruts et calés) et des écarts pour une case
    (période, modèle, échéance)."""
    __slots__ = ("n", "misses", "scores", "scores_cal", "err1", "err2")

    def __init__(self):
        self.n = self.misses = 0
        self.scores, self.scores_cal = [0] * 101, [0] * 101
        self.err1, self.err2 = Counter(), Counter()

    def add(self, kind, f1, f2, o1, o2, coef):
        self.n += 1
        self.misses += abs(f1 - o1) > SCORING["big_miss"] * half(kind, o1)
        self.scores[round(100 * hour_score(kind, f1, o1))] += 1
        self.scores_cal[round(100 * hour_score(kind, coef * f1, o1))] += 1
        self.err1[round(abs(f1 - o1) / ERR_BIN[kind])] += 1
        if f2 is not None and o2 is not None:
            self.err2[round(abs(f2 - o2) / ERR_BIN[kind])] += 1

    def merge(self, other):
        self.n += other.n
        self.misses += other.misses
        self.scores = [a + b for a, b in zip(self.scores, other.scores)]
        self.scores_cal = [a + b for a, b in zip(self.scores_cal, other.scores_cal)]
        self.err1.update(other.err1)
        self.err2.update(other.err2)

    def summary(self, kind):
        """[heures, score %, score calé %, écart médian 1, écart médian 2, % gros ratés]"""
        unit = ERR_BIN[kind]
        med = lambda h: round(median(h) * unit, 2) if h else None
        return [self.n, trimmed_pct(self.scores), trimmed_pct(self.scores_cal),
                med(self.err1), med(self.err2), round(100 * self.misses / self.n)]


def trimmed_pct(hist):
    """Moyenne des scores (en %) après retrait des SCORING["trim"] pires heures."""
    drop = math.floor(SCORING["trim"] * sum(hist))
    kept, total = 0, 0.0
    for score, count in enumerate(hist):
        take = max(0, count - drop)
        drop -= count - take
        kept += take
        total += take * score
    return round(total / kept) if kept else None


def tally(db, kind, point, obs_id, now):
    """{(période, modèle, échéance): Tally}, et les coefficients de calage par modèle."""
    coefs = calibration(db, kind, point, obs_id, now)
    out = defaultdict(Tally)
    for model, valid, lead, f1, f2, o1, o2 in pairs(db, kind, point, obs_id, now):
        for period, days in SCORING["periods_d"].items():
            if not days or valid >= now - days * 86400:
                out[(period, model, lead)].add(kind, f1, f2, o1, o2, coefs.get(model, 1.0))
    return out, coefs


# --- Résultat exporté -----------------------------------------------------------------------

def summarize(kind, tallies):
    """{période: {modèle: {échéance: [heures, score %, score calé %, écart méd. 1, écart méd. 2, % gros ratés]}}}"""
    out = defaultdict(lambda: defaultdict(dict))
    for (period, model, lead), t in tallies.items():
        out[period][model][str(lead)] = t.summary(kind)
    return out


def notes(review, coefs):
    """Notes sur 10 à l'échéance de référence, sur tout l'historique et sur 2 jours."""
    lead = str(SCORING["note_lead_h"])
    out = {}
    for label, period in (("all", "all"), ("last_2_days", "2d")):
        out[label] = {}
        for model, by_lead in review.get(period, {}).items():
            if lead in by_lead:
                n, score, score_cal, med1, med2, big = by_lead[lead]
                out[label][model] = {"n": n, "note": score / 10, "note_cal": score_cal / 10,
                                     "coef": coefs.get(model), "median_err": [med1, med2], "big_miss": big}
    return out


def evaluate(db, now):
    review, all_notes, all_coefs = {}, {}, {}
    for kind, items in targets().items():
        merged = defaultdict(Tally)
        review[kind], all_coefs[kind] = {}, {}
        for key, (point, obs_id) in items.items():
            tallies, coefs = tally(db, kind, point, obs_id, now)
            for k, t in tallies.items():
                merged[k].merge(t)
            review[kind][key] = summarize(kind, tallies)
            all_coefs[kind][key] = coefs
        review[kind][ALL] = summarize(kind, merged)
        all_coefs[kind][ALL] = {}
        all_notes[kind] = {key: notes(r, all_coefs[kind][key]) for key, r in review[kind].items()}
    return {
        "computed": now,
        "lead_h": SCORING["note_lead_h"],
        "leads_h": list(SCORING["leads_h"]),
        "rules": {k: SCORING[k] for k in ("wind", "wave", "trim", "big_miss")},
        "notes": all_notes,
        "coefs": all_coefs,
        "review": review,
    }
