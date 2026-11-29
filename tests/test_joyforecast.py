"""Tests hors ligne : formats des sources, archivage sans doublons, notation, passage complet."""
import json
import subprocess
import time
import sys
from pathlib import Path

import pytest

from config import BUOYS, SPOTS, WAVE_MODELS, WIND_MODELS, WIND_STATIONS
from joyforecast import scoring, store
from joyforecast.sources import IMOS_EPOCH, geohash, parse_bom, parse_bom_forecast, parse_buoy, parse_hourly, parse_metar

ROOT = Path(__file__).resolve().parents[1]
NOW = 1_795_000_000 - 1_795_000_000 % 3600   # une heure ronde


def test_parse_bom_converts_compass_and_calm():
    data = {"observations": {"data": [
        {"aifstime_utc": "20261129053000", "wind_spd_kt": 14, "gust_kt": 19, "wind_dir": "SSE"},
        {"aifstime_utc": "20261129052000", "wind_spd_kt": 0, "gust_kt": None, "wind_dir": "CALM"},
        {"aifstime_utc": None}]}}
    rows = parse_bom(data, "sydney_airport")
    assert rows[0] == ("sydney_airport", 1795930200, 14.0, 19.0, 157.5, "bom")
    assert rows[1][2:5] == (0.0, None, None)
    assert len(rows) == 2


def test_geohash_matches_bom_location():
    assert geohash(57.64911, 10.40744, 11) == "u4pruydqqvj"    # exemple de référence du geohash
    assert geohash(-33.9475, 151.163)[:5] == "r3gqz"            # Kyeemagh : « r3gqzex » au BOM, centré ailleurs


def test_parse_bom_forecast_reads_knots_and_compass():
    data = {"data": [{"time": "2026-11-29T11:00:00Z", "wind": {"speed_knot": 7, "gust_speed_knot": 11, "direction": "SSW"}},
                     {"time": "2026-11-29T12:00:00Z", "wind": {"speed_knot": 0, "gust_speed_knot": None, "direction": "CALM"}},
                     {"time": "2026-11-29T13:00:00Z", "wind": {"speed_knot": None}}]}
    rows = parse_bom_forecast(data, "kyeemagh", "bom", 100, lambda valid: True)
    assert rows == [("kyeemagh", "bom", 1795950000, 100, 7.0, 11.0, 202.5),
                    ("kyeemagh", "bom", 1795953600, 100, 0.0, None, 0.0)]


def test_parse_metar_uses_mean_wind_when_no_gust_reported():
    rows = parse_metar([{"obsTime": 100, "wdir": "VRB", "wspd": 12, "wgst": None}], "sydney_airport")
    assert rows == [("sydney_airport", 100, 12.0, 12.0, None, "metar")]


def test_parse_buoy_drops_bad_quality_and_fill_values():
    text = ("Dataset {\n} x.nc;\n---------------------------------------------\n"
            "TIME[3]\n27360.0, 27360.5, 27361.0\n\nWHTH[3]\n1.25, -9999.0, 2.0\n\n"
            "WPPE[3]\n10.0, 9.0, 8.0\n\nWPDI[3]\n150.0, 140.0, 130.0\n\nWMXH[3]\n2.0, 2.1, -9999.0\n\n"
            "WAVE_quality_control[3]\n1, 1, 4\n")
    assert parse_buoy(text, "SYDNEY") == [("SYDNEY", IMOS_EPOCH + 27360 * 86400, 1.25, 10.0, 150.0, 2.0)]


def test_parse_hourly_accepts_suffixed_and_plain_names():
    plain = {"time": [NOW + 3600], "wind_speed_10m": [12.34], "wind_gusts_10m": [None],
             "wind_direction_10m": [181.6]}
    suffixed = {"time": [NOW + 3600], "wind_speed_10m_gfs_seamless": [12.34]}
    keep = lambda valid: True
    assert parse_hourly(plain, "kyeemagh", "gfs_seamless", "wind", NOW, keep) == \
        [("kyeemagh", "gfs_seamless", NOW + 3600, NOW, 12.3, None, 182.0)]
    assert parse_hourly(suffixed, "kyeemagh", "gfs_seamless", "wind", NOW, keep)[0][4] == 12.3


def test_store_forecasts_skips_unchanged_values(tmp_path):
    db = store.connect(tmp_path / "w.db")
    row = lambda issued, speed: ("kyeemagh", "gfs_seamless", NOW + 7200, issued, speed, 15.0, 90.0)
    assert store.store_forecasts(db, "wind", [row(NOW, 10.0)], NOW) == 1
    assert store.store_forecasts(db, "wind", [row(NOW + 1800, 10.0)], NOW + 1800) == 0
    assert store.store_forecasts(db, "wind", [row(NOW + 3600, 11.0)], NOW + 3600) == 1


def test_scoring_uses_forecast_available_at_each_lead(tmp_path):
    db = store.connect(tmp_path / "w.db")
    valid = NOW
    # Prévision émise 24 h avant : 22 kt ; mise à jour 3 h avant : 15 kt. Relevé : 15 kt.
    # Le modèle a été lu avec succès toutes les 30 min.
    db.executemany("INSERT INTO wind_forecast VALUES (?,?,?,?,?,?,?)", [
        ("kyeemagh", "gfs_seamless", valid, valid - 24 * 3600, 22.0, 25.0, 90.0),
        ("kyeemagh", "gfs_seamless", valid, valid - 3 * 3600, 15.0, 19.0, 90.0)])
    for t in range(valid - 30 * 3600, valid, 1800):
        store.log_fetch(db, "wind", "gfs_seamless", t)
    db.executemany("INSERT INTO wind_obs VALUES (?,?,?,?,?,?)", [
        ("sydney_airport", valid - 600, 15.0, 18.0, 90.0, "bom"),
        ("sydney_airport", valid, 15.0, 20.0, 90.0, "bom")])
    leads = {lead: (f1, o1) for _, _, lead, f1, _, o1, _ in
             scoring.pairs(db, "wind", "kyeemagh", "sydney_airport", NOW + 3600)}
    assert leads[3] == (15.0, 15.0) and leads[24] == (22.0, 15.0) and 48 not in leads
    tallies, _ = scoring.tally(db, "wind", "kyeemagh", "sydney_airport", NOW + 3600)
    n, score, _, med1, med2, big = tallies[("all", "gfs_seamless", 3)].summary("wind")
    assert (n, score, med1, med2, big) == (1, 100, 0.0, 1.0, 0)
    n, score, _, med1, _, big = tallies[("all", "gfs_seamless", 24)].summary("wind")
    assert (score, med1, big) == (2, 7.0, 100)   # 7 kt d'écart > 2 × half : gros raté


def test_stale_forecast_is_not_scored(tmp_path):
    """Un modèle en panne pendant 3 jours : sa dernière prévision ne doit pas compter
    comme une prévision à courte échéance."""
    db = store.connect(tmp_path / "w.db")
    db.execute("INSERT INTO wind_forecast VALUES (?,?,?,?,?,?,?)",
               ("kyeemagh", "gfs_seamless", NOW, NOW - 72 * 3600, 15.0, 19.0, 90.0))
    store.log_fetch(db, "wind", "gfs_seamless", NOW - 72 * 3600)
    db.execute("INSERT INTO wind_obs VALUES (?,?,?,?,?,?)", ("sydney_airport", NOW, 15.0, 20.0, 90.0, "bom"))
    leads = [lead for _, _, lead, *_ in scoring.pairs(db, "wind", "kyeemagh", "sydney_airport", NOW + 3600)]
    assert leads == [72]


def test_score_is_continuous_and_trimmed():
    assert scoring.hour_score("wind", 13, 10) == 0.5          # écart d'un `half` (3 kt)
    assert scoring.hour_score("wave", 1.2, 1.0) == pytest.approx(0.5)   # 20 % de 1 m
    hist = [0] * 101
    hist[0], hist[100] = 1, 9                                 # un raté complet sur 10 heures
    assert scoring.trimmed_pct(hist) == 100                   # retiré par le rognage de 10 %


def test_calibration_coefficient_is_median_ratio(tmp_path):
    db = store.connect(tmp_path / "w.db")
    for i, (f, o) in enumerate([(1.0, 0.8), (1.5, 1.2), (2.0, 1.6), (1.0, 3.0)]):
        valid = NOW + i * 3600
        db.execute("INSERT INTO wave_forecast VALUES (?,?,?,?,?,?,?,?,?,?)",
                   ("buoy:SYDNEY", "gwam", valid, valid - 7200, f, 10.0, 150.0, f, 10.0, 150.0))
        db.execute("INSERT INTO wave_obs VALUES (?,?,?,?,?,?)", ("SYDNEY", valid, o, 10.0, 150.0, None))
        store.log_fetch(db, "wave", "gwam", valid - 7200)
    coefs = scoring.calibration(db, "wave", "buoy:SYDNEY", "SYDNEY", NOW + 10 * 3600)
    assert coefs["gwam"] == pytest.approx(0.8, abs=0.01)


def test_light_wind_is_ignored_unless_forecast_or_obs_reaches_threshold():
    assert not scoring.is_scored("wind", 6, 8)
    assert scoring.is_scored("wind", 12, 4)     # fausse alerte : notée
    assert scoring.is_scored("wave", 0.5, 1.0)


@pytest.fixture
def fixtures(tmp_path):
    """Un jeu minimal de réponses d'API pour un passage complet de collect.py."""
    fx = tmp_path / "fx"
    fx.mkdir()
    hours = [NOW + i * 3600 for i in range(1, 49)]
    for kind, models, n_points in (("wind", WIND_MODELS, len(SPOTS)),
                                   ("wave", WAVE_MODELS, sum(s["mode"] == "surf" for s in SPOTS.values()) + len(BUOYS))):
        names = ("wind_speed_10m", "wind_gusts_10m", "wind_direction_10m") if kind == "wind" else \
            ("wave_height", "wave_peak_period", "wave_direction", "swell_wave_height",
             "swell_wave_peak_period", "swell_wave_direction")
        for model, info in models.items():
            if info.get("source") == "bom":
                for s in SPOTS.values():
                    (fx / f"bomfc_{geohash(s['lat'], s['lon'])}.json").write_text(json.dumps({"data": [
                        {"time": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(h)),
                         "wind": {"speed_knot": 7, "gust_speed_knot": 11, "direction": "S"}} for h in hours]}))
                continue
            loc = {"hourly": {"time": hours, **{n: [1.5] * len(hours) for n in names}}}
            (fx / f"{kind}_{model}.json").write_text(json.dumps([loc] * n_points))
    for st in WIND_STATIONS.values():
        (fx / f"bom_{st['bom']}.json").write_text(json.dumps({"observations": {"data": [
            {"aifstime_utc": "20261129053000", "wind_spd_kt": 14, "gust_kt": 19, "wind_dir": "E"}]}}))
    return fx


def test_collect_end_to_end(tmp_path, fixtures):
    out = tmp_path / "data.json"
    cmd = [sys.executable, str(ROOT / "collect.py"), "--db", str(tmp_path / "w.db"), "--out", str(out),
           "--fixtures", str(fixtures), "--now", str(NOW)]
    result = subprocess.run(cmd, capture_output=True, text=True, cwd=ROOT)
    assert result.returncode == 0, result.stderr
    data = json.loads(out.read_text())
    assert data["status"]["new_forecasts"] == {"wind": 48 * len(WIND_MODELS) * len(SPOTS),
                                               "wave": 48 * len(WAVE_MODELS) * 5}
    assert all("bouée" in e for e in data["status"]["errors"])   # pas de fichier de bouée fourni
    assert set(data["scores"]["review"]["wind"]) == set(SPOTS) | {"all"}
    assert set(data["scores"]["coefs"]["wave"]) == set(BUOYS) | {"all"}
    assert [s["id"] for s in data["spots"] if s["home"]] == ["kyeemagh", "maroubra"]
    assert set(data["last_fetch"]) == {"wind", "wave"}


def test_collect_keeps_going_when_scoring_fails(tmp_path, fixtures, monkeypatch):
    """Une erreur de notation ne doit pas empêcher d'enregistrer la base et data.json."""
    import collect
    from joyforecast import scoring as scoring_module

    def broken(db, now):
        raise RuntimeError("boum")
    monkeypatch.setattr(scoring_module, "evaluate", broken)
    out = tmp_path / "data.json"
    monkeypatch.setattr(sys, "argv", ["collect.py", "--db", str(tmp_path / "w.db"), "--out", str(out),
                                      "--fixtures", str(fixtures), "--now", str(NOW)])
    collect.main()
    data = json.loads(out.read_text())
    assert any("boum" in e for e in data["status"]["errors"])
    assert data["scores"]["notes"] == {}


def test_hindcast_fills_past_hours_for_display_only(tmp_path):
    """Les heures passées d'Open-Meteo remplissent les graphes, sans remplacer une vraie prévision."""
    db = store.connect(tmp_path / "w.db")
    store.store_hindcast(db, "wind", [("kyeemagh", "gfs_seamless", NOW - 7200, 20.0, 25.0, 90.0),
                                      ("kyeemagh", "gfs_seamless", NOW - 3600, 20.0, 25.0, 90.0)])
    store.store_forecasts(db, "wind", [("kyeemagh", "gfs_seamless", NOW - 3600, NOW - 7200, 12.0, 15.0, 80.0)], NOW - 7200)
    store.store_hindcast(db, "wind", [("kyeemagh", "gfs_seamless", NOW - 7200, 30.0, 35.0, 90.0)])
    rows = store.latest_forecasts(db, "wind", "kyeemagh", NOW - 86400, NOW)["gfs_seamless"]
    assert rows == [[NOW - 7200, 20.0, 25.0, 90.0], [NOW - 3600, 12.0, 15.0, 80.0]]
    assert db.execute("SELECT COUNT(*) FROM wind_forecast").fetchone()[0] == 1   # la notation ne lit que celle-ci
