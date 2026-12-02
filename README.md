# JoyForecast

Prévisions et relevés de vent et de houle pour mes spots de Sydney, avec une note pour chaque modèle.

- **Prévisions** (`docs/index.html`). Deux modes :
  - **Vent** (kite, wing) : le vent seul. Spot d'accueil : Kyeemagh.
  - **Surf** : la houle et le vent. Spot d'accueil : Maroubra.

  Un menu déroulant permet de choisir un autre spot, ou de **comparer tous les spots** du mode. Chaque graphe affiche les modèles superposés ou un seul à la fois, avec les relevés par-dessus. À l'ouverture, la fenêtre couvre 48 h de passé, puis la journée en cours, plus le lendemain après 16 h (heure de Sydney). On zoome sur l'axe du temps en pinçant à deux doigts (téléphone) ou avec la molette ou le trackpad (ordinateur), on fait glisser le graphe pour remonter jusqu'à 7 jours en arrière ou aller jusqu'à 7 jours devant, et un double tap (ou double clic) revient à la fenêtre d'origine. Un trait vertical marque l'heure actuelle. La note des modèles s'affiche en bas : celle du vent en mode vent, celle de la houle en mode surf.
- **Revue des modèles** (`docs/review.html`). La fiabilité et l'erreur de chaque modèle selon l'échéance, c'est-à-dire combien de temps avant l'heure prévue la prévision était disponible, de 1 h à 7 jours. On peut l'afficher pour tous les spots ou spot par spot, sur tout l'historique ou sur les 7 derniers jours.

| | Prévisions (Open-Meteo, gratuit) | Relevés |
|---|---|---|
| Vent | ECMWF, GFS, ICON, Météo-France, UKMO, ACCESS-G (BOM), au point de chaque spot | Stations BOM : Sydney Airport (repli METAR YSSY), Bellambi, North Head |
| Houle | ECMWF WAM, GFS-Wave, DWD GWAM, Météo-France MFWAM : hauteur significative, période de pic, direction, houle primaire | Bouées Manly Hydraulics Laboratory de Sydney et de Port Kembla, via l'AODN |

Tout tourne gratuitement sur GitHub :
- une GitHub Action lit les relevés toutes les 10 min, les prévisions toutes les 30 min et recalcule les notes toutes les heures ;
- GitHub Pages sert les pages.

## Installation (une fois, environ 5 minutes)

1. Sur <https://github.com/new>, crée le dépôt **Public** `JoyForecast`, sans README.
2. Depuis un ordinateur, dans le dossier décompressé :
   ```bash
   git init -b main && git add . && git commit -m "JoyForecast"
   git remote add origin https://github.com/OscarGrv/JoyForecast.git
   git push -u origin main
   ```
   L'envoi par l'interface web (*Add file → Upload files*) peut aussi marcher, mais le dossier caché `.github` est souvent ignoré au glisser-déposer. Dans ce cas, crée les deux fichiers de `.github/workflows/` à la main avec *Add file → Create new file*.
3. **Settings → Pages** : choisis la source **Deploy from a branch** (pas *GitHub Actions*), la branche **main** et le dossier **/docs**. Aucun workflow de déploiement n'est alors nécessaire : si GitHub en a créé un (par exemple `.github/workflows/static.yml`, qui utilise `upload-artifact`), supprime-le.
4. Onglet **Actions** : accepte l'activation des workflows si GitHub la demande. Ouvre *Mise à jour vent et houle*, puis clique sur *Run workflow*. Ensuite, tout tourne seul.
5. La page est à l'adresse <https://oscargrv.github.io/JoyForecast/>. Tu peux l'ajouter à l'écran d'accueil du téléphone : elle se recharge toute seule toutes les 5 min.

## Notation

Pour une heure prévue V et une échéance L, on prend **la prévision disponible L heures avant V**, c'est-à-dire la plus récente émise au plus tard à V − L, et on la compare au relevé de l'heure V.

- **Ce qui est comparé :**
  - **Vent :** chaque modèle est évalué au point du spot, face à la station du spot. Le vent moyen relevé est la moyenne des relevés à ±15 min de l'heure. La rafale relevée est la rafale maximale de l'heure précédente, comme dans les modèles.
  - **Houle :** chaque modèle est évalué **au point de la bouée**, sur la hauteur significative. On ne mélange ainsi pas l'erreur du modèle avec la différence entre le large et la plage.
- **Score de chaque heure, entre 0 et 1 :** score = 2^−(écart/half)². Une prévision exacte vaut 1. Le score tombe à 0,5 à un écart de `half` (3 kt pour le vent, 20 % de la bouée pour la houle avec au moins 0,2 m), et devient presque nul au-delà de trois fois cet écart.
- **Note sur 10 et fiabilité :** c'est la moyenne des scores après **retrait des 10 % pires heures**. Un raté isolé ne fait donc pas chuter la note d'un modèle bon le reste du temps. La note utilise la prévision disponible 6 h avant ; la courbe de fiabilité de la page « Revue » donne la même mesure pour chaque échéance.
- **À côté de la note :**
  - l'**écart médian**, insensible aux ratés isolés ;
  - la part de **gros ratés**, c'est-à-dire un écart de plus de 2 × `half`, pour garder cette information sans qu'elle écrase la note.
- **Coefficient de calage :** relevé ≈ coefficient × prévision. C'est la médiane des rapports relevé / prévision, calculée par modèle et par cible sur les échéances jusqu'à 48 h. Il mesure un écart systématique, par exemple une bouée au large plus forte que la maille du modèle. La note « calée » applique ce coefficient avant de noter. La page « Revue » permet de basculer entre prévisions brutes et calées.
- **Heures ignorées :** une heure n'est notée que si le relevé **ou** la prévision atteint **10 kt** pour le vent, ou **0,8 m** pour la houle. Le petit temps sur lequel tout le monde est d'accord ne compte donc pas, mais une fausse alerte compte.

Tous ces réglages sont dans `config.py`, bloc `SCORING`. Les scores sont accumulés dans des histogrammes : la mémoire utilisée reste bornée quelle que soit la durée de l'historique.

## Organisation du code

```
config.py                 spots, stations, bouées, modèles, règles de notation : tout ce qui se règle
collect.py                le passage complet, lancé par GitHub Actions
joyforecast/
  kinds.py                les deux familles (vent, houle) : colonnes et variables Open-Meteo
  sources.py              accès aux API et lecture de leurs formats
  store.py                base SQLite : archivage sans doublons, plafond de taille
  scoring.py              scores, notes, calage et revue selon l'échéance
  export.py               construction de data.json
docs/                     le site (GitHub Pages)
  index.html, review.html les deux pages
  common.js, app.css      code et styles partagés
tests/                    tests hors ligne (pytest), lancés à chaque push
```

**Ajouter des choses :**
- **Un spot :** ajoute une ligne dans `SPOTS` de `config.py`, avec son mode, ses coordonnées, sa station de vent et, pour le surf, sa bouée. Les pages le prennent en compte toutes seules.
- **Un modèle :** ajoute une ligne dans `WIND_MODELS` ou `WAVE_MODELS` (identifiant Open-Meteo, libellé, rang de couleur).
- **Une station BOM :** ajoute une ligne dans `WIND_STATIONS`. L'identifiant figure dans l'adresse de la page « Latest Weather Observations » de la station.
- **Une échéance ou une tolérance :** modifie `SCORING`.

Tests : `python3 -m pytest -q`. Un passage complet hors ligne : `python3 collect.py --fixtures DOSSIER --now 1795000000`. Il lit des fichiers locaux à la place des API ; les noms attendus sont dans `joyforecast/sources.py`.

## Données

La branche `data` contient deux fichiers :
- `data.json`, que lisent les pages ;
- `weather.db.gz`, l'archive SQLite complète.

Elle est réécrite à chaque passage, sans historique, pour que le dépôt ne gonfle pas.

Une prévision n'est archivée que quand sa valeur change. Chaque lecture réussie d'un modèle est notée à part (table `fetches`) : une prévision n'est notée que si le modèle a été lu avec succès dans les 2 h précédant l'échéance. Un modèle en panne n'est donc pas noté sur des valeurs périmées, et le pied de page le signale au bout de 6 h.

Les prévisions sont gardées jusqu'à 7 jours d'échéance, mais seulement une heure sur trois au-delà de 2 jours. La base est plafonnée à 150 Mo non compressée, soit environ 25 à 35 Mo une fois compressée, loin de la limite GitHub de 100 Mo par fichier. Au-delà, les données les plus anciennes sont supprimées. En simulation, la base grossit d'environ 1,3 Mo par jour, soit environ 4 mois d'historique. On peut monter `MAX_DB_MB` dans `collect.py` : l'action refuse de publier une archive compressée de plus de 95 Mo.

Si la branche `data` existe mais ne peut pas être lue, l'action s'arrête au lieu de repartir d'une base vide : l'archive n'est jamais écrasée par erreur.

```bash
git fetch origin data && git show origin/data:weather.db.gz | gunzip > weather.db && sqlite3 weather.db
```

| Table | Colonnes |
|---|---|
| `wind_obs` | `station`, `ts` (UTC, s), `speed`, `gust` (kt), `dir` (°, d'où vient le vent), `source` |
| `wave_obs` | `buoy`, `ts`, `hs` (m), `tp` (période de pic, s), `dir` (°), `hmax` (m) |
| `wind_forecast` | `point` (spot), `model`, `valid` (heure prévue), `issued` (heure de collecte), `speed`, `gust`, `dir` |
| `wave_forecast` | `point` (spot ou `buoy:SYDNEY`…), `model`, `valid`, `issued`, `hs`, `tp`, `dir`, `swell_hs`, `swell_tp`, `swell_dir` |

## Dépannage

- **« Données indisponibles (HTTP 404) » sur la page :** la branche `data` n'existe pas encore. Dans l'onglet *Actions*, lance *Mise à jour vent et houle* et attends qu'il passe au vert. S'il est rouge, ouvre l'exécution : le journal de l'étape en échec donne la cause. Le dépôt doit aussi être **public**, car la page lit `raw.githubusercontent.com` sans se connecter.
- **Une erreur en pied de page :** une source ou un modèle a échoué pendant le dernier passage, mais le reste a été enregistré. Pour Open-Meteo, le message indique le paramètre refusé.

## Limites

- **Résolution des modèles :** elle est grossière près de la côte (9 à 25 km). Les effets locaux, comme la baie, l'abri d'une pointe ou un banc, sont mal rendus.
- **Bouées :** elles mesurent au large. À la plage, la houle est souvent plus petite.
- **Fichiers JSON du BOM :** ils ne sont pas une API officielle. Si une source tombe, le pied de page affiche l'erreur et le reste continue de marcher.
- **Tâches planifiées GitHub :** elles peuvent prendre du retard aux heures chargées. GitHub les met aussi en pause après 60 jours sans activité sur le dépôt : il suffit alors de réactiver le workflow dans l'onglet *Actions*.
- **Tests :** le code est testé sur des données simulées, aux formats de chaque source, mais pas encore sur les vraies API. Au premier lancement, regarde le pied de page : un identifiant de modèle refusé par Open-Meteo se corrige dans `config.py`.
