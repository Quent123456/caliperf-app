---
name: check-visual-ui
description: Contrôle de rendu visuel et d'absence d'erreurs Streamlit via AppTest et Playwright
---

# Contrôle Visuel UI & Rendu Streamlit (`/check-visual-ui`)

Ce skill optionnel permet de valider le bon rendu graphique de CaliPerf sans alourdir la boucle courante `zero-erreur-rouge.md`.

---

## 1. Déclencheur Ciblé

Déclenche ce skill **exclusivement** :
1. Sur demande explicite de l'utilisateur.
2. Lors de modifications structurelles de l'interface graphique :
   - Fichiers `ui/*.py` (nouveaux composants, onglets, formulaires).
   - Moteur CSS et thème dans `ui/theme.py` (dock, typographie, layout mobile).
   - Dialogues `@st.dialog` (tutoriel vidéo, profil, etc.).
   - Refonte du Studio, du Calibrage 3D ou du Dashboard de charge.

---

## 2. Procédure d'Exécution

Exécute le test de rendu visuel via `AppTest` :

```bash
python tests/smoke_visual.py
```

### Mode Optionnel avec Capture d'Écran (`--screenshot`)
Pour inspecter visuellement l'alignement responsive, le dock 5 pilules sans débordement horizontal (`overflow-x: clip`) et l'ancrage :

```bash
python tests/smoke_visual.py --screenshot
```

- **Mobile (390 × 844)** : Simule un écran smartphone (iPhone 12/13/14) pour valider l'absence de scroll horizontal parasite et la lisibilité du dock tactile.
- **Desktop (1440 × 900)** : Valide le layout étendu et les colonnes de données.
- **Nettoyage strict** : Toutes les captures temporaires créées dans le dossier temporaire système (`tempfile.gettempdir()`) sont automatiquement supprimées avant la fin du script et ne doivent jamais être commitées.

---

## 3. Sanctuaires Intouchables

Toute modification validée par ce skill doit impérativement respecter :
1. **Moteur de Swipe Tactile** (`ui/theme.py`) : `translate3d`, `#caliperf-swipe-incoming`, `syncDockGlider`, `0.28s cubic-bezier(0.22, 1, 0.36, 1)`.
2. **Charte Visuelle Sombre Mate** : Arrière-plans `#0E0E10`, cartes `#16161A`, accents `#FF5500`.
3. **Moteur Biomécanique 3D** (`core/biomechanics_3d.py`) : Pipeline MediaPipe 3D local, Butterworth 4e ordre 3.5 Hz, classifieur 1-NN $\le 3.5$, TUT ciblé à $0.00\,\text{s}$ hors bornes.
4. **Quantification de Charge** : `difficulty_coef == 1.0` figé (aucun multiplicateur de difficulté réintroduit).
5. **Protocole QC Gate** : Règles de cadrage Face/3/4/Profil, zoom 1.0x, 30/60 FPS, distance 2,5–4 m, cadrage vertical 60–80%.
