---
name: check-biomeca
description: Contrôle d'intégrité des règles biomécaniques 3D déterministes (1-NN <= 3.5, TUT ciblé 0.00s hors bornes, hystérésis >=145°/<=115°, QC Gate)
---

# Contrôle Biomécanique 3D Déterministe (`/check-biomeca`)

Ce skill permet de valider instantanément les invariants biomécaniques du moteur 3D de CaliPerf via l'exécution du test local dédié :
```bash
python tests/smoke_biomeca.py
```

## Règles et seuils vérifiés

1. **Reconnaissance 1-NN & Seuil de Rejet** :
   - Distance normalisée maximale : `max_1nn_normalized_distance <= 3.5`.
   - Pénalité d'inversion ventrale/dorsale : `+150.0`.
   - Si la distance est supérieure à 3.5, `exercise = None` et `display_name = "Non reconnu"` (sélecteur positionné sur `"À sélectionner"`).

2. **TUT Isométrique Ciblé** :
   - Tolérance angulaire : `± 12.0°` autour des bornes calibrées `rom_bounds_deg`.
   - Lissage anti-micro-coupure : `0.25 s`.
   - **Zéro durée fictive** : si aucune frame n'est tenue dans les bornes, le TUT effectif est rigoureusement égal à `0.00 s` (aucun repli arbitraire à 70% ou 3.0 s).

3. **Hystérésis Dynamique Anti-Rebond** :
   - Verrouillage haut : extension bras `≥ 145.0°`.
   - Inflexion basse : flexion `≤ 115.0°`.
   - Les hésitations et oscillations dans le bas du mouvement ne génèrent aucun double comptage.

4. **Quality Control Gate (`QC_CONFIG`)** :
   - Cadrage : marges `[0.03, 0.97]` sur `≥ 95 %` des frames, occupation du corps `45 % – 85 %`.
   - Visibilité anatomique moyenne : `≥ 0.80`.
   - Cadence minimale : `24.0 FPS`.
   - Plafond de score en cas de rejet : `49/100`.
