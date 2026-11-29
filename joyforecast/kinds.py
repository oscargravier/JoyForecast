"""Les deux familles de prévisions : leurs colonnes en base et leurs variables Open-Meteo."""
from config import WAVE_MODELS, WIND_MODELS

KINDS = {
    "wind": {
        "models": WIND_MODELS,
        "cols": ("speed", "gust", "dir"),
        "vars": ("wind_speed_10m", "wind_gusts_10m", "wind_direction_10m"),
        "decimals": (1, 1, 0),
        "url": "https://api.open-meteo.com/v1/forecast",
        "params": {"wind_speed_unit": "kn"},
        "optional": (),
    },
    "wave": {
        "models": WAVE_MODELS,
        "cols": ("hs", "tp", "dir", "swell_hs", "swell_tp", "swell_dir"),
        "vars": ("wave_height", "wave_peak_period", "wave_direction",
                 "swell_wave_height", "swell_wave_peak_period", "swell_wave_direction"),
        "decimals": (2, 1, 0, 2, 1, 0),
        "url": "https://marine-api.open-meteo.com/v1/marine",
        "params": {},
        # si l'API refuse ces variables, on réessaie sans elles plutôt que de tout perdre
        "optional": ("wave_peak_period", "swell_wave_peak_period"),
    },
}
