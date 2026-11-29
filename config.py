"""Réglages de JoyForecast : spots, sources, modèles et règles de notation.

C'est le seul fichier à modifier pour ajouter un spot ou changer une tolérance.
"""

# Stations de vent BOM (JSON des 72 dernières heures, toutes les 10 min).
# `metar` : code OACI utilisé en repli si le BOM refuse la requête.
WIND_STATIONS = {
    "sydney_airport": {"name": "Sydney Airport", "bom": "IDN60901.94767", "metar": "YSSY"},
    "bellambi": {"name": "Bellambi", "bom": "IDN60901.94749"},
    "north_head": {"name": "North Head", "bom": "IDN60901.95768"},
}

# Bouées Manly Hydraulics Laboratory publiées par l'AODN (environ toutes les heures).
# Leur position sert aussi de point de prévision : les modèles de houle y sont notés.
BUOYS = {
    "SYDNEY": {"name": "Bouée de Sydney", "lat": -33.75, "lon": 151.40},
    "PORT-KEMBLA": {"name": "Bouée de Port Kembla", "lat": -34.47, "lon": 151.03},
}

# mode "wind" : vent seul (kite, wing, windsurf) ; mode "surf" : houle + vent.
# `home` : spot affiché à l'ouverture de la page dans ce mode.
SPOTS = {
    "kyeemagh": {"name": "Kyeemagh", "mode": "wind", "home": True,
                 "lat": -33.9475, "lon": 151.1630, "wind_station": "sydney_airport"},
    "maroubra": {"name": "Maroubra", "mode": "surf", "home": True,
                 "lat": -33.9500, "lon": 151.2580, "wind_station": "sydney_airport", "buoy": "SYDNEY"},
    "sandon_point": {"name": "Sandon Point", "mode": "surf",
                     "lat": -34.3230, "lon": 150.9250, "wind_station": "bellambi", "buoy": "PORT-KEMBLA"},
    "narrabeen": {"name": "Narrabeen", "mode": "surf",
                  "lat": -33.7130, "lon": 151.3040, "wind_station": "north_head", "buoy": "SYDNEY"},
}

# Modèles Open-Meteo. `color` : rang dans la palette de la page ; un même fournisseur
# garde la même couleur pour le vent et pour la houle.
WIND_MODELS = {
    # Pas d'ACCESS-G sur Open-Meteo : il n'en reçoit plus depuis fin juin 2025 (que des valeurs nulles).
    "ecmwf_ifs025": {"label": "ECMWF", "color": 1},
    "gfs_seamless": {"label": "GFS", "color": 2},
    "icon_seamless": {"label": "ICON", "color": 3},
    "meteofrance_seamless": {"label": "Météo-France", "color": 4},
    "ukmo_seamless": {"label": "UKMO", "color": 5},
    # Prévision officielle du BOM, lue sur l'API de son site (3 jours, nœuds entiers, 16 directions).
    # Ce n'est pas un service public : sa réponse dit « You must not use, copy or share it ».
    "bom": {"label": "BOM", "color": 6, "source": "bom"},
}
WAVE_MODELS = {
    "ecmwf_wam025": {"label": "ECMWF WAM", "color": 1},          # sorties toutes les 3 h
    "ncep_gfswave025": {"label": "GFS-Wave", "color": 2},
    "gwam": {"label": "DWD GWAM", "color": 3},
    "meteofrance_wave": {"label": "Météo-France MFWAM", "color": 4},  # sorties toutes les 3 h
}

# Notation des modèles (voir scoring.py).
# Chaque heure reçoit un score continu entre 0 et 1 selon l'écart prévision − relevé :
# 1 si exact, 0,5 à un écart de `half`, quasi nul au-delà de 3 × `half` (score = 2^-(écart/half)²).
# La note est la moyenne de ces scores après avoir retiré les `trim` pires heures : un raté
# isolé ne fait pas chuter la note. Un « gros raté » est un écart de plus de `big_miss` × `half`.
# Une heure n'est notée que si le relevé OU la prévision atteint `min` : on ignore le petit temps
# sur lequel tout le monde est d'accord, mais on garde les fausses alertes.
SCORING = {
    "wind": {"min": 10, "half": 3},                            # nœuds, sur le vent moyen
    "wave": {"min": 0.8, "half_rel": 0.20, "half_min": 0.20},  # Hs : 20 % du relevé, au moins 0,2 m
    "trim": 0.10,
    "big_miss": 2,
    # Coefficient de calage : relevé ≈ coefficient × prévision (médiane des rapports, échéances
    # jusqu'à `calibration_max_lead_h`). Corrige par exemple une bouée au large plus forte que
    # la maille du modèle. La note « calée » applique ce coefficient avant de noter.
    "calibration_max_lead_h": 48,
    "note_lead_h": 6,      # la note de l'accueil utilise la prévision disponible 6 h avant
    "leads_h": (1, 2, 3, 6, 9, 12, 15, 18, 21, 24, 30, 36, 48, 60, 72, 96, 120, 144, 168),
    "periods_d": {"all": None, "7d": 7, "2d": 2},
}
