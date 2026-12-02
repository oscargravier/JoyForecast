# JoyForecast : état du projet et suite du travail

Ce fichier sert à reprendre le travail dans une nouvelle conversation. Le README décrit le fonctionnement ; ici, on trouve ce qui a été décidé, ce qui reste incertain et la suite.

## Ce que veut Oscar

- **Une page perso de vent et de houle** pour ses spots de Sydney, qui se met à jour toute seule et qu'il consulte sur son téléphone.
  - Hébergement : GitHub Pages et GitHub Actions, dépôt public `OscarGrv/JoyForecast`.
- **Deux modes :**
  - **Vent** (kite, wing, windsurf) : le vent seul, spot d'accueil Kyeemagh.
  - **Surf** : houle + vent, spot d'accueil Maroubra, autres spots Sandon Point et Narrabeen.
- **Un menu déroulant** pour changer de spot, et une option « Tous les spots » pour les comparer et repérer le meilleur.
- **Graphes :**
  - tous les modèles superposés, ou un modèle à la fois (vent moyen + rafales, houle + houle primaire) ;
  - les relevés tracés par-dessus ;
  - la direction sur un graphe à part ;
  - tout en nœuds.
- **Fenêtre de temps :** à l'ouverture, 48 h de relevés passés, puis la journée en cours, plus le lendemain à partir de 16 h (heure de Sydney). Zoom (pincement, molette) et glisser pour aller de 7 jours en arrière à 7 jours devant (chartjs-plugin-zoom + hammerjs) ; double tap pour revenir.
- **Archive de toutes les prévisions et de tous les relevés**, avec un plafond de taille : au-delà, les données les plus anciennes sont supprimées.
- **Notes des modèles sur l'accueil :** la note du vent seulement en mode vent, celle de la houle seulement en mode surf.
- **Une page « Revue des modèles »** (mode vent ou surf, tous les spots ou spot par spot) : la fiabilité de chaque modèle selon l'échéance, sur un axe compressé de 1 h à 7 jours.
- **Notation, telle que demandée par Oscar :**
  - un score continu selon l'écart, sans seuil fixe, robuste aux ratés : on retire les 10 % pires heures ;
  - on ignore le vent sous 10 kt et la houle sous 0,8 m (règle retenue : sauf si le relevé ou la prévision dépasse le seuil) ;
  - la direction n'entre pas dans la note ;
  - pour la houle, un coefficient de calage entre la prévision et la bouée.
- **Fréquence :** les relevés toutes les 10 min ; les prévisions moins souvent, toutes les 30 min.
- **Code :** propre et modulaire, pour pouvoir ajouter des options au fur et à mesure. Les textes de l'interface sont en français.

## Choix faits

- **Sources :**
  - prévisions Open-Meteo, une requête par modèle ;
  - vent : stations BOM Sydney Airport 94767 (repli METAR YSSY), Bellambi 94749 et North Head 95768 ;
  - houle : bouées MHL Sydney et Port Kembla, lues sur le THREDDS de l'AODN au format OPeNDAP `.ascii`.
- **Modèles de vent :** `ecmwf_ifs025`, `gfs_seamless`, `icon_seamless`, `meteofrance_seamless`, `ukmo_seamless`, `bom_access_global`.
- **Modèles de houle :** `ecmwf_wam025`, `ncep_gfswave025`, `gwam`, `meteofrance_wave`.
- **Stockage :** une base SQLite compressée sur la branche orpheline `data`, réécrite à chaque passage (force-push). Une prévision n'est archivée que quand elle change, et chaque lecture réussie est notée dans la table `fetches`. Le plafond est de 150 Mo non compressé.
- **Notation (`joyforecast/scoring.py`) :**
  - Score par heure : 2^-(écart/half)², avec half = 3 kt pour le vent, et pour la houle 20 % de la bouée (au moins 0,2 m).
  - Note sur 10 : moyenne des scores après retrait des 10 % pires heures, à l'échéance 6 h.
  - Indicateurs : écart médian, et pourcentage de gros ratés (écart supérieur à 2 × half).
  - Coefficient de calage : médiane des rapports relevé / prévision, avec une note « calée ».
  - Le vent est noté au point du spot, face à la station ; la houle au point de la bouée, face à la bouée.
- **Spot des Northern Beaches :** Narrabeen, choisi par défaut sans confirmation d'Oscar.

## État actuel

- **Tests :** 12 tests hors ligne passent (`python3 -m pytest -q`). Une simulation de 8 jours et le rendu sur téléphone, en mode clair et sombre, sont vérifiés.
- **Audit :** un agent séparé a audité le code, et toutes ses remarques ont été corrigées : pas d'écrasement de l'archive, modèles en panne non notés, échéance 7 j, XSS, taille, Node 24…
- **Jamais testé sur les vraies API**, car le réseau était bloqué dans la session de développement.
- **Sur GitHub, la page affichait « Données indisponibles (HTTP 404) »**, c'est-à-dire que la branche `data` n'existe pas encore. Causes probables :
  - l'action *Mise à jour vent et houle* n'a pas encore tourné, ou a échoué ;
  - le dépôt n'est pas public ;
  - Pages n'est pas réglé sur *Deploy from a branch → main → /docs*.
- **Avertissement Node.js 20 sur `actions/upload-artifact@v4` :** il venait d'un workflow Pages ajouté par GitHub, probablement `static.yml`. Il est à supprimer une fois Pages réglé sur « Deploy from a branch ». Nos workflows utilisent `checkout@v5` et `setup-python@v6`.

## Prochaines étapes

1. Remplacer le contenu du dépôt par ce dossier, puis faire un push.
2. Régler Pages sur `main` → `/docs` et supprimer le workflow Pages ajouté par GitHub.
3. Lancer l'action à la main et lire le journal.
4. Ouvrir la page et lire le pied de page. Les erreurs probables à surveiller :
   - **un identifiant de modèle refusé par Open-Meteo :** surtout `gwam`, `ecmwf_wam025`, `bom_access_global` et `ukmo_seamless`. Le message donne la raison, et la correction se fait dans `config.py` ;
   - **le format `.ascii` des bouées :** il a été reconstitué d'après la description des fichiers, sans voir de vraie réponse. Le parseur est `parse_opendap_ascii` dans `joyforecast/sources.py` ;
   - **le BOM qui bloque les adresses IP de GitHub :** le repli METAR n'existe que pour Sydney Airport.
5. Après quelques jours, regarder la page Revue. Vérifier aussi les coefficients de calage de la houle : ils sont calculés sur les mêmes données que la note.

## Pour reprendre dans une nouvelle conversation

Donne ce dossier à Claude (dossier lié ou zip joint) et dis-lui :

> Voici mon projet JoyForecast (page de prévisions vent et houle pour Sydney, GitHub Pages + Actions). Lis HANDOFF.md puis README.md, et continue à partir des « Prochaines étapes ».
