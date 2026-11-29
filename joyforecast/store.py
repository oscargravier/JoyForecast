"""Base SQLite : schéma, archivage des prévisions sans doublons, plafond de taille."""
import json
import os
import sqlite3

from .kinds import KINDS

SCHEMA = """
CREATE TABLE IF NOT EXISTS wind_obs (
    station TEXT, ts INTEGER, speed REAL, gust REAL, dir REAL, source TEXT,
    PRIMARY KEY (station, ts)) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS wave_obs (
    buoy TEXT, ts INTEGER, hs REAL, tp REAL, dir REAL, hmax REAL,
    PRIMARY KEY (buoy, ts)) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS wind_forecast (
    point TEXT, model TEXT, valid INTEGER, issued INTEGER, speed REAL, gust REAL, dir REAL,
    PRIMARY KEY (point, model, valid, issued)) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS wave_forecast (
    point TEXT, model TEXT, valid INTEGER, issued INTEGER,
    hs REAL, tp REAL, dir REAL, swell_hs REAL, swell_tp REAL, swell_dir REAL,
    PRIMARY KEY (point, model, valid, issued)) WITHOUT ROWID;
-- Heures passées renvoyées par Open-Meteo (past_days) : seulement pour l'affichage, jamais notées.
CREATE TABLE IF NOT EXISTS wind_hindcast (
    point TEXT, model TEXT, valid INTEGER, speed REAL, gust REAL, dir REAL,
    PRIMARY KEY (point, model, valid)) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS wave_hindcast (
    point TEXT, model TEXT, valid INTEGER,
    hs REAL, tp REAL, dir REAL, swell_hs REAL, swell_tp REAL, swell_dir REAL,
    PRIMARY KEY (point, model, valid)) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS fetches (
    kind TEXT, model TEXT, issued INTEGER,
    PRIMARY KEY (kind, model, issued)) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS meta (key TEXT PRIMARY KEY, value TEXT);
"""
TIME_COLUMNS = {"wind_obs": "ts", "wave_obs": "ts", "wind_forecast": "valid", "wave_forecast": "valid",
                "wind_hindcast": "valid", "wave_hindcast": "valid",
                "fetches": "issued"}


def connect(path):
    db = sqlite3.connect(path)
    db.executescript(SCHEMA)
    return db


def insert_obs(db, table, rows):
    if rows:
        db.executemany(f"INSERT OR IGNORE INTO {table} VALUES ({','.join('?' * len(rows[0]))})", rows)


def in_effect_sql(kind):
    """Prévision en vigueur pour l'heure `valid` : la plus récente émise au moins `lead` s avant."""
    table, cols = f"{kind}_forecast", ", ".join(KINDS[kind]["cols"])
    return f"""
SELECT model, valid, {cols} FROM {table} x
WHERE point = :point AND valid BETWEEN :since AND :until
  AND issued = (SELECT MAX(issued) FROM {table} y
                WHERE y.point = x.point AND y.model = x.model AND y.valid = x.valid
                  AND y.issued <= x.valid - :lead)"""


def latest_forecasts(db, kind, point, since, until):
    """{modèle: [[heure, valeurs…], …]} avec, pour chaque heure, la dernière prévision émise avant.
    Les heures passées sans prévision archivée (premiers jours) sont prises dans `{kind}_hindcast`."""
    out = {m: {} for m in KINDS[kind]["models"]}
    for model, valid, *values in db.execute(
            in_effect_sql(kind), {"point": point, "since": since, "until": until, "lead": 0}):
        out.setdefault(model, {})[valid] = [valid, *values]
    cols = ", ".join(KINDS[kind]["cols"])
    for model, valid, *values in db.execute(
            f"SELECT model, valid, {cols} FROM {kind}_hindcast WHERE point = ? AND valid BETWEEN ? AND ?",
            (point, since, until)):
        out.setdefault(model, {}).setdefault(valid, [valid, *values])
    return {m: [rows[v] for v in sorted(rows)] for m, rows in out.items()}


def store_hindcast(db, kind, rows):
    """Heures passées (point, modèle, heure, valeurs…) : la première valeur reçue est gardée."""
    if rows:
        marks = ",".join("?" * (3 + len(KINDS[kind]["cols"])))
        db.executemany(f"INSERT OR IGNORE INTO {kind}_hindcast VALUES ({marks})", rows)


def store_forecasts(db, kind, rows, now):
    """N'archive une prévision que si elle diffère de la dernière connue pour la même heure."""
    latest = {}
    for point in {r[0] for r in rows}:
        for model, valid, *values in db.execute(
                in_effect_sql(kind), {"point": point, "since": now, "until": now + 30 * 86400,
                                      "lead": -30 * 86400}):
            latest[(point, model, valid)] = tuple(values)
    fresh = [r for r in rows if latest.get(r[:3]) != tuple(r[4:])]
    marks = ",".join("?" * (4 + len(KINDS[kind]["cols"])))
    db.executemany(f"INSERT OR IGNORE INTO {kind}_forecast VALUES ({marks})", fresh)
    return len(fresh)


def log_fetch(db, kind, model, issued):
    """Une lecture réussie : sans ce journal, « valeur inchangée » et « lecture ratée »
    se confondraient dans l'archive dédoublonnée."""
    db.execute("INSERT OR IGNORE INTO fetches VALUES (?, ?, ?)", (kind, model, issued))


def fetch_times(db, kind):
    """{modèle: [heures de lecture réussie, triées]}"""
    out = {}
    for model, issued in db.execute(
            "SELECT model, issued FROM fetches WHERE kind = ? ORDER BY model, issued", (kind,)):
        out.setdefault(model, []).append(issued)
    return out


def last_fetches(db):
    """{famille: {modèle: dernière lecture réussie}}"""
    out = {}
    for kind, model, issued in db.execute("SELECT kind, model, MAX(issued) FROM fetches GROUP BY kind, model"):
        out.setdefault(kind, {})[model] = issued
    return out


def prune(db, path, max_bytes, now):
    """Supprime les données les plus anciennes, 10 % de la durée couverte à la fois."""
    while os.path.getsize(path) > max_bytes:
        firsts = [db.execute(f"SELECT MIN({c}) FROM {t}").fetchone()[0] for t, c in TIME_COLUMNS.items()]
        firsts = [t for t in firsts if t is not None]
        if not firsts:
            return
        oldest = min(firsts)
        cutoff = oldest + (now - oldest) // 10
        removed = sum(db.execute(f"DELETE FROM {t} WHERE {c} < ?", (cutoff,)).rowcount
                      for t, c in TIME_COLUMNS.items())
        db.commit()
        db.execute("VACUUM")
        if not removed:
            return


# Petit stockage clé → valeur, pour espacer les tâches et garder les notes entre deux passages.

def due(db, key, now, every_s):
    row = db.execute("SELECT value FROM meta WHERE key = ?", (key,)).fetchone()
    return row is None or now - json.loads(row[0])["at"] >= every_s


def remember(db, key, now, value=None):
    db.execute("INSERT OR REPLACE INTO meta VALUES (?, ?)", (key, json.dumps({"at": now, "value": value})))


def recall(db, key):
    row = db.execute("SELECT value FROM meta WHERE key = ?", (key,)).fetchone()
    return json.loads(row[0])["value"] if row else None
