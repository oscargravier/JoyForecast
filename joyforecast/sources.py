"""Accès aux sources de données et lecture de leurs formats.

Chaque source renvoie des lignes prêtes à insérer en base. `Source` lit les API, ou des
fichiers locaux en mode test (`fixtures`), avec les mêmes noms de fichiers que dans les tests.
"""
import calendar
import json
import os
import re
import time
import urllib.error
import urllib.parse
import urllib.request

from .kinds import KINDS

BOM_URL = "https://www.bom.gov.au/fwo/{product}/{product}.{station}.json"
BOM_FORECAST_URL = "https://api.weather.bom.gov.au/v1/locations/{geohash}/forecasts/hourly"
METAR_URL = "https://aviationweather.gov/api/data/metar?ids={icao}&format=json&hours=72"
BUOY_URL = ("https://thredds.aodn.org.au/thredds/dodsC/Department_of_Planning_and_Environment-"
            "New_South_Wales/Manly_Hydraulics_Laboratory/WAVE-BUOYS/REALTIME/WAVE-PARAMETERS/"
            "{buoy}/{year}/MHL_{year}{month:02d}01_{buoy}_RT_WAVE-PARAMETERS_monthly.nc.ascii"
            "?TIME,WHTH,WPPE,WPDI,WMXH,WAVE_quality_control")
FORECAST_DAYS = 8
PAST_DAYS = 2          # heures passées, pour remplir les graphes tant que l'archive est vide
IMOS_EPOCH = calendar.timegm((1950, 1, 1, 0, 0, 0))   # TIME des bouées : jours depuis 1950-01-01 UTC
COMPASS = ["N", "NNE", "NE", "ENE", "E", "ESE", "SE", "SSE",
           "S", "SSW", "SW", "WSW", "W", "WNW", "NW", "NNW"]


class HTTPError(Exception):
    """Erreur HTTP avec le message renvoyé par le serveur (Open-Meteo y dit quel paramètre il refuse)."""

    def __init__(self, code, detail):
        super().__init__(f"HTTP {code} : {detail}")
        self.code = code


class Source:
    def __init__(self, fixtures=None):
        self.fixtures = fixtures

    def _get(self, url, fixture):
        if self.fixtures:
            path = os.path.join(self.fixtures, fixture)
            if not os.path.exists(path):
                raise FileNotFoundError(fixture)
            with open(path) as f:
                return f.read()
        req = urllib.request.Request(url, headers={
            "User-Agent": "Mozilla/5.0 (compatible; JoyForecast)", "Accept": "*/*"})
        try:
            with urllib.request.urlopen(req, timeout=30) as resp:
                return resp.read().decode("utf-8")
        except urllib.error.HTTPError as exc:
            raise HTTPError(exc.code, exc.read().decode("utf-8", "replace")[:300]) from None

    def open_meteo(self, kind, model, coords):
        """Prévisions d'un modèle pour plusieurs points : une liste de réponses, dans l'ordre."""
        spec = KINDS[kind]
        params = {"latitude": ",".join(str(lat) for lat, _ in coords),
                  "longitude": ",".join(str(lon) for _, lon in coords),
                  "models": model, "timeformat": "unixtime", "forecast_days": FORECAST_DAYS, "past_days": PAST_DAYS,
                  **spec["params"]}
        fixture = f"{kind}_{model}.json"
        variables = spec["vars"]
        try:
            text = self._get(_url(spec["url"], params, variables), fixture)
        except HTTPError as exc:
            if exc.code != 400 or not spec["optional"]:
                raise
            variables = [v for v in variables if v not in spec["optional"]]
            text = self._get(_url(spec["url"], params, variables), fixture)
        data = json.loads(text)
        return data if isinstance(data, list) else [data]

    def bom(self, product):
        prefix, station = product.split(".")
        return json.loads(self._get(BOM_URL.format(product=prefix, station=station),
                                    f"bom_{product}.json"))

    def bom_forecast(self, lat, lon):
        """Prévision horaire du BOM au point (l'API n'accepte que des geohash de 6 caractères)."""
        gh = geohash(lat, lon)
        return json.loads(self._get(BOM_FORECAST_URL.format(geohash=gh), f"bomfc_{gh}.json"))

    def metar(self, icao):
        return json.loads(self._get(METAR_URL.format(icao=icao), f"metar_{icao}.json"))

    def buoy(self, buoy, year, month):
        return self._get(BUOY_URL.format(buoy=buoy, year=year, month=month),
                         f"buoy_{buoy}_{year}{month:02d}.txt")


def _url(base, params, variables):
    return base + "?" + urllib.parse.urlencode({**params, "hourly": ",".join(variables)})


def geohash(lat, lon, precision=6):
    alphabet, bits, out = "0123456789bcdefghjkmnpqrstuvwxyz", [], ""
    ranges, even = [[-90.0, 90.0], [-180.0, 180.0]], True
    while len(out) < precision:
        r, v = (ranges[1], lon) if even else (ranges[0], lat)
        mid = (r[0] + r[1]) / 2
        bits.append(v >= mid)
        r[0 if v >= mid else 1] = mid
        even = not even
        if len(bits) == 5:
            out += alphabet[sum(b << (4 - i) for i, b in enumerate(bits))]
            bits = []
    return out


def num(value):
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def parse_bom(data, station):
    """JSON d'observations BOM → (station, ts, vent kt, rafale kt, direction °, source)."""
    rows = []
    for d in data["observations"]["data"]:
        stamp = d.get("aifstime_utc")
        if not stamp:
            continue
        label = (d.get("wind_dir") or "").upper()
        rows.append((station, calendar.timegm(time.strptime(stamp, "%Y%m%d%H%M%S")),
                     0.0 if label == "CALM" else num(d.get("wind_spd_kt")),
                     num(d.get("gust_kt")),
                     COMPASS.index(label) * 22.5 if label in COMPASS else None, "bom"))
    return rows


def parse_bom_forecast(data, point, model, issued, keep):
    """Prévision horaire du BOM → mêmes lignes que parse_hourly (vent en nœuds, direction d'où il vient)."""
    rows = []
    for d in data["data"]:
        wind = d.get("wind") or {}
        speed = num(wind.get("speed_knot"))
        valid = calendar.timegm(time.strptime(d["time"], "%Y-%m-%dT%H:%M:%SZ"))
        if speed is None or not keep(valid):
            continue
        label = (wind.get("direction") or "").upper()
        rows.append((point, model, valid, issued, speed, num(wind.get("gust_speed_knot")),
                     0.0 if speed == 0 and label == "CALM" else (COMPASS.index(label) * 22.5 if label in COMPASS else None)))
    return rows


def parse_metar(data, station):
    rows = []
    for m in data:
        speed, gust = num(m.get("wspd")), num(m.get("wgst"))
        # Un METAR ne mentionne la rafale que si elle est marquée : sinon rafale ≈ vent moyen.
        rows.append((station, int(m["obsTime"]), speed, speed if gust is None else gust,
                     num(m.get("wdir")), "metar"))
    return rows


def parse_opendap_ascii(text):
    """Réponse .ascii d'un serveur OPeNDAP : '<VAR>[n]' puis les valeurs séparées par des virgules."""
    body = text.split("-" * 10, 1)[-1]
    out, name = {}, None
    for line in body.splitlines():
        line = line.strip()
        if not line:
            name = None
            continue
        header = re.fullmatch(r"([\w.]+)\[\d+\]", line)
        if header:
            name = header.group(1).split(".")[-1]
            out[name] = []
        elif name:
            out[name].extend(float(v) for v in line.split(",") if v.strip())
    return out


def parse_buoy(text, buoy):
    """Paramètres de vagues MHL → (bouée, ts, Hs m, Tp s, direction °, Hmax m)."""
    d = parse_opendap_ascii(text)
    clean = lambda v: None if v is None or v <= -999 else round(v, 2)
    qc = d.get("WAVE_quality_control") or [1] * len(d["TIME"])
    rows = []
    for t, hs, tp, di, hmax, flag in zip(d["TIME"], d["WHTH"], d["WPPE"], d["WPDI"], d["WMXH"], qc):
        if flag >= 3 or clean(hs) is None:   # drapeaux IMOS : 3 et 4 = mauvaise donnée
            continue
        rows.append((buoy, round(IMOS_EPOCH + t * 86400), clean(hs), clean(tp), clean(di), clean(hmax)))
    return rows


def parse_hourly(hourly, point, model, kind, issued, keep):
    """Série horaire Open-Meteo → (point, modèle, heure prévue, heure d'émission, valeurs…).
    `keep(valid)` décide quelles heures archiver."""
    spec = KINDS[kind]
    times = hourly["time"]
    # Avec un seul modèle demandé, Open-Meteo ne suffixe pas les noms de variables.
    series = [hourly.get(v) or hourly.get(f"{v}_{model}") or [None] * len(times) for v in spec["vars"]]
    rows = []
    for i, t in enumerate(times):
        values = [None if s[i] is None else round(s[i], dec) for s, dec in zip(series, spec["decimals"])]
        if values[0] is not None and keep(int(t)):
            rows.append((point, model, int(t), issued, *values))
    return rows
