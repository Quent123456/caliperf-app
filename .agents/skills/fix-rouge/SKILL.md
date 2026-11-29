---
name: fix-rouge
description: Procédure de résolution chirurgicale et immédiate d'une erreur ou traceback rouge Streamlit
---

# Résolution Rapide d'Erreur Rouge Streamlit (`/fix-rouge`)

Ce skill est déclenché lorsqu'un traceback ou message d'erreur rouge Streamlit est signalé (ex. `KeyError`, `TypeError`, `ZeroDivisionError`, `AttributeError`, `ValueError`) ou lors d'un échec de validation après modification de code.

---

## 1. Localisation Chirurgicale (Zéro Token Gaspillé)

1. Lis **exclusivement** le fichier `.py` et la ligne exacte mentionnés dans la dernière ligne de la traceback.
2. Ne scanne pas l'ensemble du projet : identifie directement la variable `None`, la clé de dictionnaire absente, le type inattendu ou la division par zéro.

---

## 2. Correction Minimale & Sanctuaires

1. **Correctif minimal ciblé** :
   - Protège l'accès aux dictionnaires avec `.get(..., fallback)` ou vérification préalable de clé.
   - Préviens les divisions par zéro (`max(denominateur, 1e-6)` ou garde `if denominateur > 0:`).
   - Assure la cohérence des types (cast explicite `int()`, `float()`, `str()`).
2. **Respect absolu des sanctuaires** :
   - `ui/theme.py` : Swipe tactile `translate3d`, `#caliperf-swipe-incoming`, `syncDockGlider`, `0.28s cubic-bezier(...)`, charte sombre mate (`#0E0E10`, `#16161A`, `#FF5500`).
   - `core/biomechanics_3d.py` : Pipeline MediaPipe 3D local, Butterworth 4e ordre 3.5 Hz, seuil 1-NN $\le 3.5$, TUT ciblé à $0.00\,\text{s}$ hors bornes.
   - `core/load_quantification.py` : `difficulty_coef == 1.0` figé (aucun multiplicateur de difficulté réintroduit).
   - QC Gate : Règles de prise de vue Face/3/4/Profil, zoom 1.0x, 30/60 FPS, distance 2,5–4 m, cadrage 60–80%.

---

## 3. Commande Enchaînée & Boucle Bornée (3 Tentatives Max)

Exécute la commande de contrôle globale en une seule ligne :

```bash
python tests/smoke_app.py && python tests/smoke_biomeca.py && python tests/smoke_ux.py
```
*(ou sous PowerShell/Windows : `python tests/smoke_app.py ; if ($LASTEXITCODE -eq 0) { python tests/smoke_biomeca.py } ; if ($LASTEXITCODE -eq 0) { python tests/smoke_ux.py }` ou enchaînement `&&` dans cmd/powershell 7)*

- **Si code de sortie = 0 (Succès complet)** :
  Validation confirmée. Procède directement à la synchronisation documentaire dans `MonCerveau` (`01-Caliperf/`) et au commit/push Git.
- **Si code de sortie != 0 (Échec)** :
  - **Tentatives 1 et 2** : Analyse la nouvelle traceback, applique le correctif minimal et relance la commande.
  - **Tentative 3** : Dernière tentative de correction automatique.

---

## 4. Coupe-Circuit Strict (Arrêt d'Urgence)

Si après **3 tentatives**, l'un des smoke tests échoue toujours :
1. **Arrête immédiatement les modifications** pour éviter toute dérive ou boucle infinie.
2. Affiche la traceback complète et l'état des fichiers modifiés.
3. Demande l'arbitrage direct de l'utilisateur.
