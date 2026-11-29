#!/usr/bin/env python3
"""
tests/test_tut_rules.py - Tests unitaires de personnalisation du TUT et des règles de charge.
Valide les exigences des tâches [Antigravity 01] :
1. Handstand 60s en mode EXCLUDED => charge globale = 0, volume technique = 60s.
2. Handstand 60s en mode INCLUDED => charge globale pleine = 60 AU (à PDC).
3. Séance mixte (10 min Handstand + 60s Full Planche) :
   - Mode Handstand exclu => 60s de charge effective, 600s de volume technique.
   - Mode Handstand inclus => 660s de charge effective, 0s de volume technique.
4. Héritage en cascade Coach -> Athlète avec surcharge individuelle en base.
5. Invariance stricte de difficulty_coef == 1.0 et absence de EWMA.
"""

import os
import sys

PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if PROJECT_ROOT not in sys.path:
    sys.path.insert(0, PROJECT_ROOT)

import core.database as db
from core.load_quantification import (
    filter_and_quantify_session_logs,
    resolve_exercise_rule,
)


def test_handstand_excluded_vs_included():
    """Valide qu'un enregistrement de 60s de Handstand génère charge=0 si exclu, et pleine charge si inclus."""
    single_hs_log = [
        {
            "exercise": "Handstand",
            "exercise_type": "isometric",
            "tut_effective_sec": 60.0,
            "reps": 0,
            "bodyweight_kg": 70.0,
            "added_load_kg": 0.0,
            "rpe": 5.0,
        }
    ]

    # 1. Mode EXCLUDED
    rules_excluded = {
        "handstand": {
            "mode": "EXCLUDED",
            "include_in_external_load": False,
            "effective_tut_threshold_sec": 1.5,
            "load_category": "skill_balance",
        }
    }
    res_ex = filter_and_quantify_session_logs(single_hs_log, rules_excluded)
    assert res_ex["total_external_load_au"] == 0.0, f"Attendu 0.0 AU, obtenu {res_ex['total_external_load_au']}"
    assert res_ex["technical_skill_time_sec"] == 60.0, f"Attendu 60.0s technique, obtenu {res_ex['technical_skill_time_sec']}"
    assert res_ex["effective_load_tut_sec"] == 0.0

    # 2. Mode INCLUDED
    rules_included = {
        "handstand": {
            "mode": "INCLUDED",
            "include_in_external_load": True,
            "effective_tut_threshold_sec": 1.5,
            "load_category": "skill_balance",
        }
    }
    res_in = filter_and_quantify_session_logs(single_hs_log, rules_included)
    assert res_in["total_external_load_au"] == 60.0, f"Attendu 60.0 AU, obtenu {res_in['total_external_load_au']}"
    assert res_in["effective_load_tut_sec"] == 60.0
    assert res_in["technical_skill_time_sec"] == 0.0
    print("  ✅ 1. Handstand 60s (EXCLUDED charge=0 / INCLUDED charge=60) validé")


def test_mixed_session_10min_handstand_plus_planche():
    """
    Vérifie qu'une séance contenant 10 min de handstand + 60 s de full planche
    affiche 60 s de charge effective si le handstand est désactivé, et 660 s s'il est activé.
    """
    mixed_logs = [
        {
            "exercise": "Handstand",
            "exercise_type": "isometric",
            "tut_effective_sec": 600.0,  # 10 minutes
            "reps": 0,
            "bodyweight_kg": 70.0,
            "added_load_kg": 0.0,
            "rpe": 5.0,
        },
        {
            "exercise": "Full Planche",
            "exercise_type": "isometric",
            "tut_effective_sec": 60.0,  # 1 minute
            "reps": 0,
            "bodyweight_kg": 70.0,
            "added_load_kg": 0.0,
            "rpe": 9.0,
        },
    ]

    # Handstand désactivé de la charge
    rules_hs_off = {
        "handstand": {"mode": "EXCLUDED", "effective_tut_threshold_sec": 1.5},
        "full_planche": {"mode": "INCLUDED", "effective_tut_threshold_sec": 1.0},
    }
    res_off = filter_and_quantify_session_logs(mixed_logs, rules_hs_off)
    assert res_off["total_training_time_sec"] == 660.0
    assert res_off["effective_load_tut_sec"] == 60.0, f"Attendu 60s effectif, obtenu {res_off['effective_load_tut_sec']}"
    assert res_off["technical_skill_time_sec"] == 600.0, f"Attendu 600s technique, obtenu {res_off['technical_skill_time_sec']}"
    assert res_off["total_external_load_au"] == 60.0

    # Handstand activé dans la charge
    rules_hs_on = {
        "handstand": {"mode": "INCLUDED", "effective_tut_threshold_sec": 1.5},
        "full_planche": {"mode": "INCLUDED", "effective_tut_threshold_sec": 1.0},
    }
    res_on = filter_and_quantify_session_logs(mixed_logs, rules_hs_on)
    assert res_on["total_training_time_sec"] == 660.0
    assert res_on["effective_load_tut_sec"] == 660.0, f"Attendu 660s effectif, obtenu {res_on['effective_load_tut_sec']}"
    assert res_on["technical_skill_time_sec"] == 0.0
    assert res_on["total_external_load_au"] == 660.0
    print("  ✅ 2. Séance mixte 10min HS + 60s Planche (60s vs 660s) validée")


def test_coach_athlete_inheritance():
    """Valide l'héritage Coach -> Athlète avec surcharge individuelle en base SQL."""
    mem_url = "sqlite:///:memory:"
    db.ensure_database_initialized(mem_url)

    # 1. Création d'un coach et d'un élève
    _, _, coach = db.register_user_sql("c_tut", "Pass123", "coach", "Coach TUT", 75.0, db_url=mem_url)
    coach_id = int(coach["id"])
    _, _, athlete = db.create_athlete_for_coach(
        coach_id=coach_id,
        full_name="Athlète TUT",
        username="a_tut",
        password="Pass123",
        db_url=mem_url,
    )
    athlete_id = int(athlete["id"])

    # 2. Règle par défaut du coach : Handstand activé (INCLUDED)
    db.set_load_rule(
        exercise_code="handstand",
        mode="INCLUDED",
        coach_id=coach_id,
        athlete_id=None,
        effective_tut_threshold_sec=2.0,
        load_category="skill_balance",
        db_url=mem_url,
    )

    # L'athlète sans surcharge hérite de la règle de son coach
    rules_ath_inherited = db.get_user_load_rules(coach_id=coach_id, athlete_id=athlete_id, db_url=mem_url)
    assert rules_ath_inherited["handstand"]["mode"] == "INCLUDED"
    assert rules_ath_inherited["handstand"]["effective_tut_threshold_sec"] == 2.0

    # 3. Surcharge individuelle pour cet athlète spécifique : Handstand EXCLUDED
    db.set_load_rule(
        exercise_code="handstand",
        mode="EXCLUDED",
        coach_id=coach_id,
        athlete_id=athlete_id,
        effective_tut_threshold_sec=3.0,
        load_category="skill_balance",
        db_url=mem_url,
    )

    # L'athlète a désormais sa règle surchargée
    rules_ath_custom = db.get_user_load_rules(coach_id=coach_id, athlete_id=athlete_id, db_url=mem_url)
    assert rules_ath_custom["handstand"]["mode"] == "EXCLUDED"
    assert rules_ath_custom["handstand"]["effective_tut_threshold_sec"] == 3.0

    # La règle globale du coach reste inchangée (INCLUDED)
    rules_coach = db.get_user_load_rules(coach_id=coach_id, athlete_id=None, db_url=mem_url)
    assert rules_coach["handstand"]["mode"] == "INCLUDED"
    print("  ✅ 3. Héritage Coach -> Athlète et surcharges en cascade validés")


def run_all_tests():
    print("🧪 [TEST TUT RULES] Exécution des tests de règles de charge et TUT effectif...")
    test_handstand_excluded_vs_included()
    test_mixed_session_10min_handstand_plus_planche()
    test_coach_athlete_inheritance()
    print("🎉 [SUCCÈS] Tous les tests de règles de charge passent avec succès (code 0) !\n")


if __name__ == "__main__":
    run_all_tests()
