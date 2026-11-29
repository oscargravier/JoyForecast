"""Construction de data.json, le seul fichier que lisent les pages."""
from config import BUOYS, SCORING, SPOTS, WAVE_MODELS, WIND_MODELS, WIND_STATIONS
from .store import last_fetches, latest_forecasts

PAST_WINDOW_H = 48        # historique affiché sur les graphes
FUTURE_WINDOW_H = 36      # les graphes vont au plus jusqu'à minuit le lendemain (heure de Sydney)

# Notes vides, tant qu'aucune notation n'a abouti (premier lancement).
NO_SCORES = {"computed": None, "lead_h": SCORING["note_lead_h"], "leads_h": list(SCORING["leads_h"]),
             "rules": {k: SCORING[k] for k in ("wind", "wave", "trim", "big_miss")},
             "notes": {}, "coefs": {}, "review": {}}


def build(db, now, scores, status):
    since, until = now - PAST_WINDOW_H * 3600, now + FUTURE_WINDOW_H * 3600
    surf = [sid for sid, s in SPOTS.items() if s["mode"] == "surf"]
    obs = lambda sql, key: db.execute(sql, (key, since)).fetchall()
    return {
        "generated": now,
        "spots": [{"id": sid, "home": False, "buoy": None, **s} for sid, s in SPOTS.items()],
        "wind_stations": {sid: {"name": s["name"]} for sid, s in WIND_STATIONS.items()},
        "buoys": {bid: {"name": b["name"], "spots": [s["name"] for s in SPOTS.values() if s.get("buoy") == bid]}
                  for bid, b in BUOYS.items()},
        "wind_models": [{"id": m, **v} for m, v in WIND_MODELS.items()],
        "wave_models": [{"id": m, **v} for m, v in WAVE_MODELS.items()],
        "wind_obs": {sid: obs("SELECT ts, speed, gust, dir FROM wind_obs WHERE station = ? AND ts >= ? "
                              "ORDER BY ts", sid) for sid in WIND_STATIONS},
        "wave_obs": {bid: obs("SELECT ts, hs, tp, dir FROM wave_obs WHERE buoy = ? AND ts >= ? "
                              "ORDER BY ts", bid) for bid in BUOYS},
        "wind_forecast": {sid: latest_forecasts(db, "wind", sid, since, until) for sid in SPOTS},
        "wave_forecast": {sid: latest_forecasts(db, "wave", sid, since, until) for sid in surf},
        "last_fetch": last_fetches(db),   # pour signaler un modèle dont les prévisions sont périmées
        "scores": scores or NO_SCORES,
        "status": status,
    }
