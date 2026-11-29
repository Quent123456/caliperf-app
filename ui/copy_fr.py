"""
ui/copy_fr.py - Dictionnaire de micro-copie humaine & terminologie terrain CaliPerf.
Élimine le jargon statistique brut (zéro EWMA, NaN, None) et harmonise les libellés
de télémétrie sportive pour coachs et athlètes.
"""

from typing import Any, Optional

# ==============================================================================
# LIBELLÉS DE CHARGE & TÉLÉMÉTRIE SPORTIVE (TERRAIN)
# ==============================================================================
LABEL_EXTERNAL_LOAD = "Charge mécanique (AU)"
LABEL_ACUTE_LOAD_COACH = "Charge aiguë (7j)"
LABEL_ACUTE_LOAD_ATHLETE = "Charge récente (7j)"
LABEL_CHRONIC_LOAD_COACH = "Charge habituelle (28j)"
LABEL_CHRONIC_LOAD_ATHLETE = "Charge de fond (28j)"

LABEL_ACWR_TITLE = "Équilibre de charge (ACWR)"
LABEL_ACWR_BADGE_OPTIMAL = "Zone optimale (Progression)"
LABEL_ACWR_BADGE_UNDERLOAD = "Sous-charge (Récupération)"
LABEL_ACWR_BADGE_CAUTION = "Vigilance (Charge élevée)"
LABEL_ACWR_BADGE_OVERLOAD = "Risque accru de surmenage"

LABEL_ACWR_OPTIMAL_RANGE = "Zone optimale : 0.8 – 1.3"
LABEL_FOSTER_TITLE = "Régularité & Contrainte"
LABEL_SKILL_VOLUME_COACH = "Volume Technique (7j)"
LABEL_SKILL_VOLUME_ATHLETE = "Volume Équilibre (7j)"
LABEL_SKILL_SUB = "Pratique isolée sans impact articulaire lourd"

LABEL_TUT_EFFECTIVE = "Temps sous tension effectif"
LABEL_TUT_RAW = "TUT brut"
LABEL_REPS_VALIDATED = "Répétitions validées"
LABEL_RPE_SCALE = "Effort ressenti (CR-10)"
LABEL_FATIGUE_DRIFT = "Dérive posturale"
LABEL_VELOCITY_LOSS = "Perte de vitesse"

# ==============================================================================
# ÉTATS VIDES GUIDÉS & PÉDAGOGIQUES
# ==============================================================================
EMPTY_STUDIO_TITLE = "Studio d'analyse prêt"
EMPTY_STUDIO_DESC = (
    "Importez une vidéo d'entraînement pour analyser vos angles articulaires "
    "et mesurer votre temps sous tension au dixième de seconde."
)
EMPTY_STUDIO_ACTION = "Importer une vidéo"

EMPTY_STATS_TITLE = "Aucune séance enregistrée"
EMPTY_STATS_DESC = (
    "Enregistrez votre première séance dans le Studio ou via le chronomètre "
    "pour activer le suivi longitudinal de charge et vos graphiques de progression."
)
EMPTY_STATS_ACTION = "Ouvrir le Studio"

EMPTY_CALIBRATION_TITLE = "Bibliothèque de figures prête"
EMPTY_CALIBRATION_DESC = (
    "Enregistrez vos premières figures de référence depuis une vidéo validée au Quality Control Gate "
    "pour activer la détection automatique de vos mouvements."
)
EMPTY_CALIBRATION_ACTION = "Calibrer une figure"

EMPTY_ATHLETES_TITLE = "Aucun élève pour le moment"
EMPTY_ATHLETES_DESC = (
    "Partagez votre code d'invitation avec vos athlètes pour suivre leur volume, "
    "leurs records et leur équilibre de charge à distance."
)
EMPTY_ATHLETES_ACTION = "Créer un profil élève"

# ==============================================================================
# FONCTIONS DE FORMATTAGE LISIBLE SANS JARGON (ZÉRO NaN / NONE)
# ==============================================================================
def format_tut_display(seconds: Optional[float]) -> str:
    """Formate un temps en secondes de manière lisible (ex. 12.4s ou 1m 30s)."""
    if seconds is None:
        return "0.0s"
    try:
        val = float(seconds)
        if val <= 0:
            return "0.0s"
        if val >= 60.0:
            mins = int(val // 60)
            secs = val % 60
            return f"{mins}m {secs:.1f}s"
        return f"{val:.1f}s"
    except (ValueError, TypeError):
        return "0.0s"


def format_ratio_display(ratio: Optional[float]) -> str:
    """Formate un ratio ACWR de manière sûre."""
    if ratio is None:
        return "0.00"
    try:
        val = float(ratio)
        return f"{val:.2f}"
    except (ValueError, TypeError):
        return "0.00"


def format_kg_display(kg: Optional[float]) -> str:
    """Formate une charge additionnelle en kg."""
    if kg is None or float(kg) <= 0:
        return "Poids de corps"
    try:
        val = float(kg)
        return f"+{val:.1f} kg"
    except (ValueError, TypeError):
        return "Poids de corps"
