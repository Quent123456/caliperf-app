---
name: check-ux-sanctuary
description: Contrôle d'intégrité du sanctuaire UX, charte graphique sombre mate, moteur de swipe tactile et neutralisation difficulty_coef == 1.0
---

# Contrôle du Sanctuaire UX & Ergonomie (`/check-ux-sanctuary`)

Ce skill vérifie immédiatement la préservation intégrale des composants sanctuarisés de CaliPerf via l'exécution du test local dédié :
```bash
python tests/smoke_ux.py
```

## Sanctuaires vérifiés

1. **Moteur de Swipe Tactile (`ui/theme.py`)** :
   - Accélération matérielle : `translate3d` sur les conteneurs d'onglets.
   - Panneau d'arrivée dynamique : `#caliperf-swipe-incoming`.
   - Synchronisation du dock mobile : `syncDockGlider`.
   - Timing d'animation : `0.28s cubic-bezier(0.22, 1, 0.36, 1)`.
   - Injection automatique dans `caliperf.py` via `inject_swipe_engine()`.

2. **Charte Graphique Sombre Mate** :
   - Fond d'application : `#0E0E10`.
   - Cartes et panneaux : `#16161A`.
   - Accentuation dynamique : `#FF5500`.

3. **Neutralisation `difficulty_coef` (`core/load_quantification.py`)** :
   - Valeur par défaut figée à `1.0`.
   - Suppression des coefficients multiplicateurs de difficulté dans l'interface et le calcul de charge (charge = `TUT × (BW + charge_ajoutée)`).
