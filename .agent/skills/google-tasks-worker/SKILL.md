---
name: google-tasks-worker
description: Récupère la prochaine tâche Google Tasks [Antigravity], l'implémente, valide les tests et coche la tâche
---

# Agent Ouvrier Google Tasks (`/google-tasks-worker`)

Ce skill régit l'exécution autonome des demandes transmises via Google Tasks.

---

## 1. Déclencheur & Récupération de la Tâche

Exécute la passerelle pour obtenir la prochaine tâche ordonnée alphabétiquement :

```bash
python scripts/google_tasks_bridge.py --next
```

- **Si la sortie est `{}` (vide)** :
  Aucune tâche `[Antigravity]` en attente. Informe l'utilisateur que le carnet de tâches est à jour et termine l'exécution.
- **Si une tâche est retournée** :
  Extrait l'ID (`id`), le titre (`title`) et la description détaillée (`notes`).

---

## 2. Implémentation & Sanctuaires Stricts

1. **Analyse du besoin** :
   Identifie les modules Python et les fichiers impactés selon les instructions précisées dans `title` et `notes`.
2. **Sanctuaires intouchables** :
   - **Vidéos & Modèles de calibration** : Interdiction absolue de modifier, déplacer ou supprimer les fichiers de calibration (`models/*.task`, `*.mp4`, `*.mov`, `*.avi`).
   - **Moteur Biomécanique 3D** (`core/biomechanics_3d.py`) : Pipeline MediaPipe 3D local, Butterworth 4e ordre 3.5 Hz, seuil 1-NN $\le 3.5$, TUT ciblé à $0.00\,\text{s}$ hors bornes $\pm 12.0^\circ$.
   - **Quantification de Charge** : `difficulty_coef == 1.0` figé (aucun multiplicateur de difficulté).
   - **Sanctuaire UX** (`ui/theme.py`) : Swipe tactile `translate3d`, `#caliperf-swipe-incoming`, `syncDockGlider`, `0.28s cubic-bezier(...)`, charte sombre mate (`#0E0E10`, `#16161A`, `#FF5500`).

---

## 3. Validation Obligatoire (Zéro Erreur Rouge)

> [!CAUTION]
> **Blocage strict** : Aucun commit Git et aucun appel `--complete` ne peut être effectué tant que les 3 smoke tests ci-dessous n'ont pas renvoyé un code de sortie **`0`**.

Après toute modification de code, exécute **impérativement les 3 suites de smoke tests dans l'ordre** :

```bash
python tests/smoke_app.py && python tests/smoke_biomeca.py && python tests/smoke_ux.py
```

Ou via les wrappers équivalents :

```bash
python scripts/smoke_app.py && python scripts/smoke_biomeca.py && python scripts/smoke_ux.py
```

Le code de sortie combiné doit être strictement égal à **`0`**. En cas d'erreur :
1. Lis la traceback exacte et applique le correctif minimal sans toucher aux sanctuaires.
2. Relance la suite complète des 3 tests.
3. Maximum 3 tentatives (coupe-circuit `/fix-rouge`). Au-delà, arrête et demande l'arbitrage de l'utilisateur.

---

## 4. Commit Git, Push & Complétion de la Tâche

1. **Commit Git** :
   Ajoute les fichiers modifiés et commite avec un message reprenant l'intitulé de la tâche :
   ```bash
   git add <fichiers modifiés>
   git commit -m "feat(tasks): <titre de la tâche sans préfixe>"
   git push origin main
   ```
2. **Cocher la tâche dans Google Tasks** :
   Marque la tâche comme terminée via la passerelle :
   ```bash
   python scripts/google_tasks_bridge.py --complete <TASK_ID>
   ```
3. Affiche à l'utilisateur un résumé succinct du travail effectué et la confirmation de clôture de la tâche.
