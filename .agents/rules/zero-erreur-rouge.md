---
trigger: always_on
---
# Zéro Erreur Rouge — Garde-Fou Automatique & Boucle d'Auto-Vérification Bornée

## 1. Déclencheur Ciblé
Cette règle s'active **UNIQUEMENT** lorsqu'au moins un fichier source Python (`.py` dans `caliperf.py`, `core/`, `ui/`, `services/`, `tests/`) ou un fichier de configuration JSON applicative (`config/*.json`) a été créé ou modifié.

> [!IMPORTANT]
> **Exclusion stricte :** Cette règle ne doit **JAMAIS** être déclenchée lors de simples créations ou éditions de notes Markdown (`.md`) dans le coffre Obsidian (`MonCerveau` ou `.agents/`).

---

## 2. Commande Enchaînée Unique
Dès qu'une modification éligible a été effectuée, exécute obligatoirement en une seule commande enchaînée dans le terminal avant toute réponse :

```bash
python tests/smoke_app.py && python tests/smoke_biomeca.py && python tests/smoke_ux.py
```

Cette suite exécute successivement :
1. `smoke_app.py` : Imports des 26 modules, SQLite en mémoire, quantification de charge, analyse de fatigue, ACWR standard et exports.
2. `smoke_biomeca.py` : Seuil 1-NN $\le 3.5$, TUT ciblé à $0.00\,\text{s}$ hors bornes $\pm 12.0^\circ$, hystérésis $\ge 145^\circ / \le 115^\circ$ et seuils stricts du QC Gate.
3. `smoke_ux.py` : Intégrité du moteur de swipe tactile `translate3d`, animations $0.28\,\text{s}$, charte sombre mate (`#0E0E10`, `#16161A`, `#FF5500`) et sanctuarisation de `difficulty_coef == 1.0`.

---

## 3. Boucle d'Auto-Correction Bornée (Max 3 Tentatives)

### Itération 1 à 3 :
- **Si code de sortie = 0 (Succès complet)** :
  Valide le passage au vert et poursuis directement vers la synchronisation documentaire Obsidian (`MonCerveau`) et le commit/push Git.
- **Si code de sortie != 0 (Échec)** :
  1. Lis et analyse la traceback exacte affichée dans la console pour cibler la ligne et la variable en cause.
  2. Applique **uniquement le correctif minimal nécessaire**, en respectant scrupuleusement les sanctuaires :
     - `ui/theme.py` : swipe tactile `translate3d`, `#caliperf-swipe-incoming`, `syncDockGlider`, `0.28s cubic-bezier(0.22, 1, 0.36, 1)`, palette `#0E0E10` / `#16161A` / `#FF5500`.
     - `core/biomechanics_3d.py` : 100% local MediaPipe, Butterworth 4e ordre 3.5 Hz, 1-NN $\le 3.5$, TUT ciblé à $0.00\,\text{s}$ hors bornes.
     - `core/load_quantification.py` : `difficulty_coef == 1.0` figé (aucun multiplicateur de difficulté).
     - QC Gate : Règles de prise de vue Face/3/4/Profil, zoom 1.0x, 30/60 FPS, distance 2,5–4 m, cadrage 60–80%.
  3. Relance immédiatement la commande enchaînée unique.

---

## 4. Coupe-Circuit Strict (Arrêt d'Urgence)
Si après **3 tentatives consécutives** les tests échouent encore (code de sortie != 0) :
1. **Arrête immédiatement toute tentative de modification automatique** (interdiction formelle de tourner en boucle infinie).
2. Affiche à l'utilisateur :
   - Le log d'erreur et la traceback exacte du test défaillant.
   - Les hypothèses de diagnostic et les fichiers impactés.
3. Demande l'arbitrage explicite de l'utilisateur avant d'effectuer toute nouvelle action.
