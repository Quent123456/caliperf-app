---
name: audit-obsidian
description: Audit et synchronise les notes Obsidian avec le code réel du projet
---

# Audit & Synchronisation Obsidian (`MonCerveau`)

Ce skill vérifie la fidélité des fiches techniques du coffre `C:\Users\33686\Documents\MonCerveau\01-Caliperf\` par rapport au code source réel du dépôt `c:\Users\33686\caliperf v2`.

## Procédure d'audit

1. **Inventaire réel du dépôt** :
   - Vérifier la liste des fichiers existants (`caliperf.py`, `core/`, `ui/`, `services/`, `config/`).
   - Ne jamais laisser de chemin, fonction, constante, colonne SQL ou règle métier inventée ou obsolète.

2. **Vérification fiche par fiche** :
   - **`Architecture-Globale.md`** : contrôler l'arborescence, les responsabilités de chaque module et les dépendances réelles (`requirements.txt`).
   - **`Moteur-Biomecanique-3D.md`** : contrôler les seuils exacts dans `config/exercise_thresholds.json` (`pipeline_3d`), les fonctions réelles dans `core/biomechanics_3d.py`, `core/calibration.py`, `core/segmentation.py`, `core/metrics.py` et `core/rep_counter.py` (7 caractéristiques 3D, formule 1-NN, lissage `0.25 s`, tolérance `±12.0°`, hystérésis dynamique).
   - **`Base-de-Donnees-et-Securite.md`** : contrôler les modèles SQLAlchemy dans `core/database.py` (noms exacts des tables et colonnes), les règles d'isolation multi-tenants et les paramètres PBKDF2 / HMAC dans `core/auth.py`.
   - **`UX-et-Moteur-de-Swipe.md`** : contrôler les valeurs CSS, couleurs, polices, seuils de swipe et animations dans `ui/theme.py` et `caliperf.py`, ainsi que les automatismes dans `ui/header.py`, `ui/tab_studio.py` et `services/export_service.py`.

3. **Correction & Indexation** :
   - Corriger directement toute divergence trouvée dans les fiches de `01-Caliperf/`.
   - Mettre à jour `C:\Users\33686\Documents\MonCerveau\00-Index.md` (liens, descriptions et date `updated`).
