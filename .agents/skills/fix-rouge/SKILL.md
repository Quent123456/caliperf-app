---
name: fix-rouge
description: Procédure de résolution chirurgicale et immédiate d'une erreur ou traceback rouge Streamlit
---

# Résolution Rapide d'Erreur Rouge Streamlit (`/fix-rouge`)

Ce skill est déclenché lorsqu'un traceback ou message d'erreur rouge Streamlit est signalé (ex. `KeyError`, `TypeError`, `ZeroDivisionError`, `AttributeError`, `ValueError`).

## Procédure de résolution

1. **Localisation chirurgicale (Zéro token gaspillé)** :
   - Lis **exclusivement** le fichier `.py` et la ligne exacte mentionnés dans la dernière ligne du traceback.
   - Ne scanne pas l'ensemble du projet : identifie directement la variable `None`, la clé de dictionnaire manquante, le type inattendu ou la division par zéro.

2. **Correction de la cause racine** :
   - Protège l'accès aux dictionnaires avec `.get(..., fallback)` ou vérification de nullité.
   - Préviens les divisions par zéro (`max(denominateur, 1e-6)` ou garde `if denominateur > 0`).
   - Assure la cohérence des types (cast explicite `int()`, `float()`, `str()`).
   - **Respect strict des sanctuaires** : ne modifie jamais les animations de swipe dans `ui/theme.py`, le pipeline déterministe dans `core/biomechanics_3d.py`, ni la neutralisation `difficulty_coef = 1.0`.

3. **Validation automatique** :
   - Exécute immédiatement le smoke test :
     ```bash
     python tests/smoke_app.py
     ```
   - Si le test échoue, corrige jusqu'au vert complet (`code 0`).

4. **Vérification d'absence de régression** :
   - Vérifie que la correction n'a pas cassé le flux utilisateur dans Streamlit ni les fiches techniques du coffre Obsidian.
   - Si l'architecture ou un contrat de fonction a évolué, synchronise immédiatement la note dans `C:\Users\33686\Documents\MonCerveau\01-Caliperf\`.
