"""
core/load_quantification.py - Calcul déterministe de la charge externe (UA), sRPE
et configuration externalisée (config/load_config.json) pour CaliPerf.
"""

from __future__ import annotations

import json
import os
import re
from typing import Any, Dict, List, Optional

_PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
LOAD_CONFIG_PATH = os.path.join(_PROJECT_ROOT, "config", "load_config.json")

# ==============================================================================
# RÈGLES DE CHARGE & TUT PAR EXERCICE (CHANTIER 01)
# ==============================================================================

DEFAULT_EXERCISE_LOAD_RULES: Dict[str, Dict[str, Any]] = {
    "handstand": {
        "mode": "EXCLUDED",
        "include_in_external_load": False,
        "effective_tut_threshold_sec": 1.5,
        "load_category": "skill_balance",
        "display_name": "Handstand (Équilibre)",
    },
    "l_sit": {
        "mode": "INCLUDED",
        "include_in_external_load": True,
        "effective_tut_threshold_sec": 1.0,
        "load_category": "strength_isometric",
        "display_name": "L-Sit",
    },
    "planche": {
        "mode": "INCLUDED",
        "include_in_external_load": True,
        "effective_tut_threshold_sec": 1.0,
        "load_category": "strength_isometric",
        "display_name": "Planche",
    },
    "full_planche": {
        "mode": "INCLUDED",
        "include_in_external_load": True,
        "effective_tut_threshold_sec": 1.0,
        "load_category": "strength_isometric",
        "display_name": "Full Planche",
    },
    "front_lever": {
        "mode": "INCLUDED",
        "include_in_external_load": True,
        "effective_tut_threshold_sec": 1.0,
        "load_category": "strength_isometric",
        "display_name": "Front Lever",
    },
    "maltese": {
        "mode": "INCLUDED",
        "include_in_external_load": True,
        "effective_tut_threshold_sec": 1.0,
        "load_category": "strength_isometric",
        "display_name": "Maltese",
    },
    "pull_ups": {
        "mode": "INCLUDED",
        "include_in_external_load": True,
        "effective_tut_threshold_sec": 0.0,
        "load_category": "dynamic_rep",
        "display_name": "Tractions (Pull-ups)",
    },
    "push_ups": {
        "mode": "INCLUDED",
        "include_in_external_load": True,
        "effective_tut_threshold_sec": 0.0,
        "load_category": "dynamic_rep",
        "display_name": "Pompes (Push-ups)",
    },
}


def resolve_exercise_rule(
    exercise: str,
    user_rules: Optional[Dict[str, Dict[str, Any]]] = None,
) -> Dict[str, Any]:
    """Résout la règle active d'un exercice selon son code/nom et les règles de l'utilisateur."""
    s_exo = _slug(exercise)
    active_rules = user_rules if user_rules is not None else DEFAULT_EXERCISE_LOAD_RULES

    if s_exo in active_rules:
        return active_rules[s_exo]

    for k, r in active_rules.items():
        if k in s_exo or s_exo in k:
            return r

    is_hs = "handstand" in s_exo or "equilibre" in s_exo
    return {
        "mode": "EXCLUDED" if is_hs else "INCLUDED",
        "include_in_external_load": not is_hs,
        "effective_tut_threshold_sec": 1.5 if is_hs else 1.0,
        "load_category": "skill_balance" if is_hs else "strength_isometric",
        "display_name": exercise,
    }


def filter_and_quantify_session_logs(
    logs: List[Dict[str, Any]],
    user_rules: Optional[Dict[str, Dict[str, Any]]] = None,
) -> Dict[str, Any]:
    """
    Filtre et quantifie une liste de séries ou séances selon les règles actives :
    - TUT brut (temps total d'entraînement)
    - TUT effectif retenu en charge
    - Volume technique séparé (ex: Handstand)
    - Charge externe globale (UA) avec difficulty_coef = 1.0 strict
    """
    total_training_time = 0.0
    effective_load_tut = 0.0
    technical_skill_time = 0.0
    total_external_load_au = 0.0
    total_srpe_load = 0.0
    enriched_logs = []

    for l in logs:
        log_copy = dict(l)
        exo = str(log_copy.get("exercise", ""))
        exo_type = str(log_copy.get("exercise_type", "isometric"))
        raw_tut = float(log_copy.get("tut_effective_sec", 0.0) or 0.0)
        reps = int(log_copy.get("reps", 0) or 0)
        bw = float(log_copy.get("bodyweight_kg", 70.0) or 70.0)
        added = float(log_copy.get("added_load_kg", 0.0) or 0.0)
        rpe_val = float(log_copy.get("rpe", 7.0) or 7.0)

        rule = resolve_exercise_rule(exo, user_rules)
        mode = str(rule.get("mode", "INCLUDED")).upper()
        thresh = float(rule.get("effective_tut_threshold_sec", 0.0) or 0.0)

        time_contribution = raw_tut if raw_tut > 0.0 else float(reps)
        total_training_time += time_contribution

        if mode == "EXCLUDED":
            technical_skill_time += raw_tut
            retained_tut = 0.0
            log_ext_au = 0.0
            log_srpe = 0.0
        elif mode == "SKILL_SPLIT":
            technical_skill_time += raw_tut
            retained_tut = max(0.0, raw_tut - thresh) if raw_tut >= thresh else 0.0
            log_ext_au = compute_external_load_au(exo_type, retained_tut, reps, 1.0, added, bw) if retained_tut > 0 else 0.0
            log_srpe = compute_srpe_load(rpe_val, exo_type, retained_tut, reps) if retained_tut > 0 else 0.0
            effective_load_tut += retained_tut
        else:  # INCLUDED
            if raw_tut >= thresh or "dyn" in exo_type.lower():
                retained_tut = raw_tut
                log_ext_au = compute_external_load_au(exo_type, retained_tut, reps, 1.0, added, bw)
                log_srpe = compute_srpe_load(rpe_val, exo_type, retained_tut, reps)
                effective_load_tut += retained_tut
            else:
                retained_tut = 0.0
                log_ext_au = 0.0
                log_srpe = 0.0

        total_external_load_au += log_ext_au
        total_srpe_load += log_srpe

        log_copy["load_rule_mode"] = mode
        log_copy["is_included_in_load"] = (mode == "INCLUDED" and retained_tut > 0)
        log_copy["retained_tut_sec"] = round(retained_tut, 2)
        log_copy["skill_volume_sec"] = round(raw_tut if mode in ("EXCLUDED", "SKILL_SPLIT") else 0.0, 2)
        log_copy["recalculated_external_load_au"] = round(log_ext_au, 2)
        enriched_logs.append(log_copy)

    return {
        "total_training_time_sec": round(total_training_time, 2),
        "effective_load_tut_sec": round(effective_load_tut, 2),
        "technical_skill_time_sec": round(technical_skill_time, 2),
        "total_external_load_au": round(total_external_load_au, 2),
        "total_srpe_load": round(total_srpe_load, 2),
        "logs": enriched_logs,
    }



def load_quantification_config(config_path: str = LOAD_CONFIG_PATH) -> Dict[str, Any]:
    """Charge la configuration des coefficients, zones ACWR, fatigue et stress tendineux."""
    with open(config_path, "r", encoding="utf-8") as f:
        return json.load(f)


def _slug(name: str) -> str:
    return re.sub(r"[^a-z0-9]+", "_", (name or "").strip().lower()).strip("_")


def get_exercise_difficulty_coef(
    exercise: str,
    exo_type: str = "isometric",
    config: Dict[str, Any] = None,
) -> float:
    """Retourne le coefficient biomécanique de difficulté configuré pour une figure."""
    cfg = config or load_quantification_config()
    coef_cfg = cfg.get("load_coefficients", {})
    by_exo = coef_cfg.get("by_exercise", {})
    key = _slug(exercise)

    if key in by_exo:
        return float(by_exo[key])

    for k, val in by_exo.items():
        if k in key or key in k:
            return float(val)

    is_dyn = "dyn" in str(exo_type).lower()
    return float(coef_cfg.get("default_dynamic" if is_dyn else "default_isometric", 1.2))


def is_high_tendon_stress_exercise(exercise: str, config: Dict[str, Any] = None) -> bool:
    """Détermine si la figure sollicite un fort levier articulaire / stress tendineux."""
    cfg = config or load_quantification_config()
    tendon_list: List[str] = cfg.get("tendon_stress_exercises", [])
    s_exo = _slug(exercise)
    if not s_exo:
        return False
    for ref in tendon_list:
        s_ref = _slug(ref)
        if s_ref == s_exo or s_ref in s_exo or s_exo in s_ref:
            return True
    return False


def compute_external_load_au(
    exo_type: str,
    tut_effective_sec: float,
    reps: int,
    difficulty_coef: float = 1.0,
    added_load_kg: float = 0.0,
    bodyweight_kg: float = 70.0,
) -> float:
    """
    Calcule la charge externe évolutive sans multiplicateurs opaques :
    - Facteur de lest : (1 + Lest / PDC) uniquement si Lest > 0, sinon 1.0
    - Isométrique : TUT_effectif * facteur_lest
    - Dynamique   : (Reps * TUT_actif si TUT > 0 sinon Reps) * facteur_lest
    """
    tut = max(0.0, float(tut_effective_sec or 0.0))
    bw = max(25.0, float(bodyweight_kg or 70.0))
    added = max(0.0, float(added_load_kg or 0.0))
    weight_factor = (1.0 + added / bw) if added > 0.0 else 1.0
    is_dyn = "dyn" in str(exo_type).lower()

    if is_dyn:
        n_reps = max(0, int(reps or 0))
        base = (float(n_reps) * tut) if tut > 0.0 else float(n_reps)
        return round(base * weight_factor, 2)

    return round(tut * weight_factor, 2)


def compute_srpe_load(
    rpe: float,
    exo_type: str,
    tut_effective_sec: float,
    reps: int,
) -> float:
    """
    Calcule la charge interne sRPE = RPE * TUT_effectif (ou RPE * Reps si dynamique sans TUT).
    """
    clean_rpe = max(1.0, min(10.0, float(rpe or 1.0)))
    tut = max(0.0, float(tut_effective_sec or 0.0))
    is_dyn = "dyn" in str(exo_type).lower()
    if is_dyn and tut <= 0.0:
        return round(clean_rpe * float(max(0, int(reps or 0))), 2)
    return round(clean_rpe * tut, 2)


def compute_set_load_bundle(
    exercise: str,
    exo_type: str,
    tut_effective_sec: float,
    reps: int,
    added_load_kg: float,
    bodyweight_kg: float,
    rpe: float,
    difficulty_coef: float = None,
) -> Dict[str, Any]:
    """Calcule en un appel l'ensemble des métriques de charge d'une série (sans coefficient opaque)."""
    ext_au = compute_external_load_au(
        exo_type=exo_type,
        tut_effective_sec=tut_effective_sec,
        reps=reps,
        added_load_kg=added_load_kg,
        bodyweight_kg=bodyweight_kg,
    )
    srpe = compute_srpe_load(
        rpe=rpe,
        exo_type=exo_type,
        tut_effective_sec=tut_effective_sec,
        reps=reps,
    )
    return {
        "difficulty_coef": 1.0,
        "external_load_au": ext_au,
        "srpe_load": srpe,
        "is_tendon_stress": False,
    }
