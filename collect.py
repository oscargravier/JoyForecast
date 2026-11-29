#!/usr/bin/env python3
"""JoyForecast : collecte vent et houle, archive dans SQLite, note les modèles, exporte data.json.

Lancé toutes les 10 minutes par GitHub Actions. Relevés à chaque passage ; prévisions toutes
les 30 minutes (les modèles ne changent pas plus vite) ; notes toutes les heures.

Le script ne s'arrête jamais en erreur après la collecte : les relevés BOM ne remontent que
72 h en arrière, donc la base doit être publiée même si la notation ou l'export échouent.
Les erreurs sont listées dans data.json et affichées en pied de page.
"""
import argparse
import json
import os
import time
import traceback

from config import BUOYS, SCORING, SPOTS, WIND_STATIONS
from joyforecast import export, scoring, store
from joyforecast.kinds import KINDS
from joyforecast.sources import Source, parse_bom, parse_bom_forecast, parse_buoy, parse_hourly, parse_metar

MAX_DB_MB = 150            # base brute ; ~25-35 Mo compressée, loin de la limite GitHub de 100 Mo
HORIZON_H = max(SCORING["leads_h"]) + 2    # la plus longue échéance notée doit être archivée
PAST_H = 48               # heures passées gardées pour l'affichage (voir store_hindcast)
DENSE_HORIZON_H = 50       # au-delà, on n'archive qu'une heure sur trois (en UTC)
FORECAST_EVERY_S = 25 * 60     # « toutes les 30 min », avec de la marge pour le retard des tâches GitHub
SCORES_EVERY_S = 55 * 60


def wind_obs(src, status):
    rows = []
    for sid, st in WIND_STATIONS.items():
        attempts = [("bom", lambda: parse_bom(src.bom(st["bom"]), sid))]
        if st.get("metar"):
            attempts.append(("metar", lambda: parse_metar(src.metar(st["metar"]), sid)))
        for name, read in attempts:
            try:
                rows += read()
                status["wind_obs_source"][sid] = name
                break
            except Exception as exc:  # une source en panne ne doit pas bloquer les autres
                status["errors"].append(f"vent {sid} ({name}) : {exc}")
    return rows


def wave_obs(src, status, now):
    year, month, day = time.gmtime(now)[:3]
    months = [(year, month)]
    if day <= 3:   # la fenêtre affichée déborde sur le mois précédent
        months.append((year - 1, 12) if month == 1 else (year, month - 1))
    rows = []
    for buoy in BUOYS:
        for y, m in months:
            try:
                rows += parse_buoy(src.buoy(buoy, y, m), buoy)
            except Exception as exc:
                status["errors"].append(f"bouée {buoy} {y}-{m:02d} : {exc}")
    return rows


def forecast_points(kind):
    """Points de prévision : chaque spot pour le vent ; chaque spot de surf et chaque bouée pour la houle."""
    if kind == "wind":
        return {sid: (s["lat"], s["lon"]) for sid, s in SPOTS.items()}
    points = {sid: (s["lat"], s["lon"]) for sid, s in SPOTS.items() if s["mode"] == "surf"}
    points.update({f"buoy:{bid}": (b["lat"], b["lon"]) for bid, b in BUOYS.items()})
    return points


def forecasts(db, src, kind, now, status):
    """Lit les prévisions de chaque modèle et les archive ; note chaque lecture réussie."""
    points = forecast_points(kind)
    keep = lambda valid: (0 < valid - now <= HORIZON_H * 3600
                          and (valid - now <= DENSE_HORIZON_H * 3600 or valid % (3 * 3600) == 0))
    new = 0
    for model, info in KINDS[kind]["models"].items():   # une requête par modèle : un modèle refusé n'emporte pas les autres
        try:
            if info.get("source") == "bom":     # pas d'heures passées : rien pour l'affichage d'avant
                rows = [row for point, (lat, lon) in points.items()
                        for row in parse_bom_forecast(src.bom_forecast(lat, lon), point, model, now, keep)]
                new += store.store_forecasts(db, kind, rows, now)
                store.log_fetch(db, kind, model, now)
                continue
            answers = src.open_meteo(kind, model, list(points.values()))
            rows = [row for point, answer in zip(points, answers)
                    for row in parse_hourly(answer["hourly"], point, model, kind, now, keep)]
            past = [row[:3] + row[4:] for point, answer in zip(points, answers)
                    for row in parse_hourly(answer["hourly"], point, model, kind, now,
                                            lambda valid: -PAST_H * 3600 <= valid - now <= 0)]
        except Exception as exc:
            status["errors"].append(f"prévision {kind} {model} : {exc}")
            continue
        new += store.store_forecasts(db, kind, rows, now)
        store.store_hindcast(db, kind, past)
        store.log_fetch(db, kind, model, now)
    return new


def safe(step, status, fallback=None):
    """Exécute une étape ; en cas d'erreur, la note dans le statut et renvoie `fallback`."""
    try:
        return step()
    except Exception as exc:
        status["errors"].append(f"{step.__name__} : {exc}")
        traceback.print_exc()
        return fallback


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--db", default="weather.db")
    ap.add_argument("--out", default="data.json")
    ap.add_argument("--fixtures", help="dossier de fichiers locaux à lire à la place des API (tests)")
    ap.add_argument("--now", type=int, help="horodatage UNIX à utiliser (tests)")
    args = ap.parse_args()

    now = args.now or int(time.time())
    src = Source(args.fixtures)
    db = store.connect(args.db)
    status = {"errors": [], "wind_obs_source": {}, "new_forecasts": {}}

    store.insert_obs(db, "wind_obs", wind_obs(src, status))
    store.insert_obs(db, "wave_obs", wave_obs(src, status, now))
    if store.due(db, "forecasts", now, FORECAST_EVERY_S):
        for kind in KINDS:
            status["new_forecasts"][kind] = forecasts(db, src, kind, now, status)
        store.remember(db, "forecasts", now)
    db.commit()

    def prune():
        store.prune(db, args.db, MAX_DB_MB * 1024 * 1024, now)

    def scores():
        previous = store.recall(db, "scores")
        if previous is not None and not store.due(db, "scores", now, SCORES_EVERY_S):
            return previous
        fresh = scoring.evaluate(db, now)
        store.remember(db, "scores", now, fresh)
        db.commit()
        return fresh

    def build():
        data = export.build(db, now, safe(scores, status, store.recall(db, "scores")), status)
        tmp = args.out + ".tmp"
        with open(tmp, "w") as f:
            json.dump(data, f, separators=(",", ":"), ensure_ascii=False)
        os.replace(tmp, args.out)   # en cas d'échec, le data.json précédent reste en place

    safe(prune, status)
    safe(build, status)
    print(json.dumps(status, ensure_ascii=False))


if __name__ == "__main__":
    main()
