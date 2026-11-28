---
trigger: always_on
---
# Zéro Erreur Rouge — Garde-Fou Automatique Anti-Régression

## Condition de Déclenchement Stricte
Cette règle s'applique **UNIQUEMENT** lorsqu'au moins un fichier source Python (`.py` dans `caliperf.py`, `core/`, `ui/`, `services/`, `tests/`) ou un fichier de configuration JSON chargé par l'application (`config/*.json`) a été créé ou modifié.
> [!IMPORTANT]
> **Exclusion stricte :** Cette règle ne doit **JAMAIS** être déclenchée lors de simples créations ou éditions de notes Markdown (`.md`) dans le coffre Obsidian (`MonCerveau` ou `.agents/`).

## Procédure Obligatoire
Après toute modification de code éligible :

1. Tu **DOIS OBLIGATOIREMENT** exécuter la commande de smoke test dans le terminal avant de formuler ta réponse à l'utilisateur :
   ```bash
   python tests/smoke_app.py
   ```
2. **Gestion des échecs** :
   - Si la commande échoue (code de sortie `!= 0`), tu ne dois **JAMAIS** t'arrêter ni laisser un traceback non résolu.
   - Analyse immédiatement le traceback exact affiché dans la console.
   - Corrige la cause racine de l'erreur dans le code source sans altérer les sanctuaires (`ui/theme.py`, `core/biomechanics_3d.py`, `difficulty_coef = 1.0`).
   - Relance `python tests/smoke_app.py` jusqu'à obtenir un succès complet (`code 0`).
3. Toute réponse finale à l'utilisateur après modification de code doit être validée par ce passage au vert.
