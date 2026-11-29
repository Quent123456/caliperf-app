---
name: journal-decision
description: Consigne et formalise les décisions d'architecture (ADR) dans 01-Caliperf/Journal-Decisions.md du coffre Obsidian MonCerveau
---

# Journal des Décisions d'Architecture (`/journal-decision`)

Ce skill formalise les choix techniques majeurs, arbitrages d'ingénierie et décisions d'architecture (ADR - *Architectural Decision Record*) dans le coffre Obsidian lié (`C:\Users\33686\Documents\MonCerveau\01-Caliperf\Journal-Decisions.md`).

## Format d'une entrée ADR

Chaque décision inscrite dans le journal doit comporter les sections suivantes :

```markdown
### ADR [Numéro] : [Titre explicite de la décision]
- **Date** : YYYY-MM-DD
- **Statut** : Accepté / Remplacé / Déprécié
- **Contexte & Problème** : Pourquoi cette décision était nécessaire (limitation technique, dépendance externe, régression constatée).
- **Décision adoptée** : Solution technique retenue et modules modifiés.
- **Alternatives écartées** : Autres pistes étudiées et motifs de rejet.
- **Conséquences & Sanctuaires** : Impacts positifs et points sanctuarisés à ne jamais régresser.
```

## Procédure d'enregistrement

1. Ouvre et lis `C:\Users\33686\Documents\MonCerveau\01-Caliperf\Journal-Decisions.md`.
2. Ajoute la nouvelle entrée ADR à la fin du document en respectant la numérotation séquentielle.
3. Vérifie que le lien vers `Journal-Decisions.md` est présent dans `00-Index.md` et dans `01-Caliperf/Architecture-Globale.md`.
4. Commite et pousse les modifications sur le dépôt distant `mon-cerveau-obsidian`.
