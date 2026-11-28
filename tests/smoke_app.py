#!/usr/bin/env python3
"""
tests/smoke_app.py - Garde-fou automatique et smoke test rapide (< 3s, 0 token)
Valide l'intégrité de CaliPerf :
1. Import sans erreur de tous les modules core/, ui/, services/
2. Initialisation DB SQLite en mémoire (:memory:), création coach, athlète et log
3. Résistance aux données vides et nominales (load_quantification, fatigue_analysis, dashboard_load, export_service)
Retourne code 0 en cas de succès, 1 avec traceback en cas d'erreur.
"""

import importlib
import os
import sys
import time
import traceback
from datetime import datetime

# Assurer que la racine du projet est dans sys.path
PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if PROJECT_ROOT not in sys.path:
    sys.path.insert(0, PROJECT_ROOT)


def test_imports():
    """Vérifie que tous les modules Python s'importent sans SyntaxError ni ImportError."""
    folders = ["core", "ui", "services"]
    imported_count = 0
    for folder in folders:
        folder_path = os.path.join(PROJECT_ROOT, folder)
        if not os.path.isdir(folder_path):
            continue
        for fname in sorted(os.listdir(folder_path)):
            if fname.endswith(".py") and not fname.startswith("__"):
                mod_name = f"{folder}.{fname[:-3]}"
                importlib.import_module(mod_name)
                imported_count += 1
    return imported_count


def test_database_in_memory():
    """Initialise SQLite en mémoire et valide le cycle coach -> athlète -> training_log."""
    import core.database as db

    mem_url = "sqlite:///:memory:"
    db.ensure_database_initialized(mem_url)

    # 1. Création d'un coach test
    ok_c, msg_c, coach = db.register_user_sql(
        username="smoke_coach",
        password="CoachPassword123",
        role="coach",
        full_name="Coach Smoke",
        bodyweight_kg=75.0,
        db_url=mem_url,
    )
    if not ok_c or not coach:
        raise RuntimeError(f"Échec création coach: {msg_c}")

    coach_id = int(coach["id"])

    # 2. Création d'un élève test rattaché au coach
    ok_a, msg_a, athlete = db.create_athlete_for_coach(
        coach_id=coach_id,
        full_name="Athlète Smoke Test",
        username="smoke_athlete",
        password="AthletePassword123",
        bodyweight_kg=68.5,
        freq="4x / semaine",
        goal="Objectif Smoke Test",
        db_url=mem_url,
    )
    if not ok_a or not athlete:
        raise RuntimeError(f"Échec création athlète: {msg_a}")

    athlete_id = int(athlete["id"])

    # 3. Enregistrement d'une séance (log) avec difficulty_coef=1.0 strict
    log_entry = db.create_training_log(
        athlete_id=athlete_id,
        coach_id=coach_id,
        exercise="Planche",
        exercise_type="isometric",
        reps=0,
        tut_effective_sec=14.5,
        added_load_kg=0.0,
        bodyweight_kg=68.5,
        difficulty_coef=1.0,
        external_load_au=993.25,
        rpe=8.5,
        srpe_load=123.25,
        fatigue_drift_deg=3.2,
        velocity_loss_pct=None,
        notes="Séance smoke test réussie",
        date_dt=datetime.now(),
        db_url=mem_url,
    )
    if not log_entry or not log_entry.get("id"):
        raise RuntimeError("Échec création training_log en mémoire")

    # 4. Lecture des logs de l'athlète
    logs = db.get_training_logs_for_athlete(
        viewer_user=coach,
        target_athlete_id=athlete_id,
        db_url=mem_url,
    )
    if not logs or len(logs) == 0:
        raise RuntimeError("Logs introuvables après insertion")

    return coach, athlete, logs


def test_load_quantification():
    """Valide les calculs de charge avec données vides, limites (zéros) et nominales."""
    import core.load_quantification as lq

    cfg = lq.load_quantification_config()
    if not cfg:
        raise ValueError("Configuration de charge vide")

    # Cas nominal isométrique (difficulty_coef=1.0)
    load_iso = lq.compute_external_load_au("isometric", 15.0, 0, 1.0, 5.0, 70.0)
    if load_iso <= 0:
        raise ValueError("Charge isométrique invalide")

    # Cas nominal dynamique
    load_dyn = lq.compute_external_load_au("dynamic", 0.0, 10, 1.0, 0.0, 70.0)
    if load_dyn <= 0:
        raise ValueError("Charge dynamique invalide")

    # Cas limites (zéros, valeurs nulles)
    zero_load = lq.compute_external_load_au("isometric", 0.0, 0, 1.0, 0.0, 0.0)
    if zero_load != 0.0:
        raise ValueError("Charge zéro non respectée")

    srpe_nominal = lq.compute_srpe_load(7.5, "isometric", 12.0, 0)
    srpe_zero = lq.compute_srpe_load(0.0, "isometric", 0.0, 0)
    if srpe_nominal <= 0 or srpe_zero != 0.0:
        raise ValueError("Calcul sRPE invalide")

    _ = lq.get_exercise_difficulty_coef("Planche", "isometric")
    _ = lq.is_high_tendon_stress_exercise("Front Lever")


def test_fatigue_analysis():
    """Valide l'analyse de dérive avec structures vides et données cinématiques synthétiques."""
    import numpy as np
    import core.fatigue_analysis as fa

    # Données vides (zéro plantage)
    res_empty = fa.analyze_intra_set_fatigue({}, {})
    if res_empty.get("available") is not False:
        raise ValueError("Faibles données doivent renvoyer available=False")

    # Données nominales isométriques
    mock_kin = {
        "timestamps": [0.04 * i for i in range(25)],
        "dt": 0.04,
        "features_filtered": {
            "shoulder_flexion": np.linspace(90.0, 84.0, 25),
            "hip_angle": np.linspace(180.0, 176.0, 25),
            "elbow_angle": np.linspace(180.0, 180.0, 25),
            "trunk_inclination": np.linspace(0.0, 3.0, 25),
        },
    }
    mock_seg = {
        "type": "isometric",
        "effort_window": {"start_idx": 0, "end_idx": 24},
    }
    res_iso = fa.analyze_intra_set_fatigue(mock_kin, mock_seg)
    if not res_iso.get("available"):
        raise ValueError("Analyse fatigue iso valide attendue")


def test_dashboard_load(sample_logs):
    """Valide les calculs longitudinaux de charge standard (ACWR sans EWMA) sur liste vide et historique réel."""
    import ui.dashboard_load as dl

    # Cas 1: Aucun log (liste vide - écran vierge d'un nouvel élève)
    res_empty = dl.compute_longitudinal_metrics([])
    if "acute_load" not in res_empty or "chronic_load" not in res_empty or "acwr" not in res_empty:
        raise KeyError("Clés obligatoires (acute_load, chronic_load, acwr) manquantes sur liste vide de logs")

    # Cas 2: Liste avec des séances
    res_full = dl.compute_longitudinal_metrics(sample_logs)
    if not res_full or "daily_df" not in res_full:
        raise ValueError("Échec calcul longitudinal sur logs réels")


def test_export_service(sample_logs):
    """Valide la génération CSV et Excel sur données vides et complètes."""
    import pandas as pd
    import services.export_service as exp

    # 1. Logs DataFrame vide et rempli
    df_empty = exp.build_logs_export_dataframe([])
    csv_empty = exp.export_dataframe_to_csv_bytes(df_empty)
    if not csv_empty:
        raise ValueError("Export CSV vide a échoué")

    df_full = exp.build_logs_export_dataframe(sample_logs)
    csv_full = exp.export_dataframe_to_csv_bytes(df_full)
    if not csv_full or len(csv_full) <= len(csv_empty):
        raise ValueError("Export CSV rempli invalide")

    # 2. Baselines export
    df_base = exp.build_baselines_export_dataframe(pd.DataFrame())

    # 3. Workbook XLSX (vide puis complet)
    xlsx_empty = exp.export_workbook_xlsx_bytes([], pd.DataFrame(), df_base)
    if not xlsx_empty or len(xlsx_empty) < 100:
        raise ValueError("Export XLSX vide invalide")

    dummy_summary = pd.DataFrame([{"Date": "2026-11-28", "ACWR": 1.05}])
    xlsx_full = exp.export_workbook_xlsx_bytes(sample_logs, dummy_summary, df_base)
    if not xlsx_full or len(xlsx_full) < 100:
        raise ValueError("Export XLSX complet invalide")


def run_smoke_test():
    """Orchestre la suite smoke test et chronomètre l'exécution."""
    start_time = time.perf_counter()
    print("🚀 [SMOKE APP] Démarrage du contrôle d'intégrité CaliPerf...")

    try:
        # Étape 1 : Imports
        n_mods = test_imports()
        print(f"  ✅ 1. Imports validés : {n_mods} modules core/, ui/, services/")

        # Étape 2 : DB SQLite en mémoire
        coach, athlete, logs = test_database_in_memory()
        print(f"  ✅ 2. DB en mémoire : coach id={coach['id']}, athlète id={athlete['id']}, {len(logs)} log(s)")

        # Étape 3 : Quantification de charge
        test_load_quantification()
        print("  ✅ 3. Load quantification (nominal + limites zéros) validé")

        # Étape 4 : Analyse fatigue
        test_fatigue_analysis()
        print("  ✅ 4. Fatigue analysis (vide + cinématique synthétique) validé")

        # Étape 5 : Dashboard longitudinal standard (ACWR sans EWMA)
        test_dashboard_load(logs)
        print("  ✅ 5. Dashboard load standard (ACWR sans EWMA, vide + séances) validé")

        # Étape 6 : Services d'export CSV / XLSX
        test_export_service(logs)
        print("  ✅ 6. Services d'export (CSV UTF-8-SIG & Excel XLSX) validés")

        elapsed = time.perf_counter() - start_time
        print(f"\n🎉 [SUCCÈS] Tous les tests smoke passent avec brio en {elapsed:.2f}s (objectif < 3.0s).")
        sys.exit(0)

    except Exception:
        print("\n❌ [ERREUR ROUGE] Échec du smoke test CaliPerf :", file=sys.stderr)
        traceback.print_exc()
        sys.exit(1)


if __name__ == "__main__":
    run_smoke_test()
