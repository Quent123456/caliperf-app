#!/usr/bin/env python3
"""
tests/smoke_biomeca.py - Contrôle d'intégrité biomécanique déterministe (< 2s, 0 token)
Valide par assertions :
1. Seuil de rejet 1-NN <= 3.5 et rejet des postures aberrantes
2. TUT isométrique à 0.00 s hors bornes ± 12.0° (aucun repli fictif à 70% ou 3s)
3. Hystérésis dynamique (verrouillage >= 145°, inflexion <= 115°, anti-rebond)
4. Seuils stricts du QC Gate dans QC_CONFIG (cadrage 3-97%, occupation 45-85%, visibilité 80%, FPS >= 24)
Retourne code 0 en cas de succès, 1 avec traceback en cas d'erreur.
"""

import os
import sys
import time
import traceback
import numpy as np

# Assurer que la racine du projet est dans sys.path
PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if PROJECT_ROOT not in sys.path:
    sys.path.insert(0, PROJECT_ROOT)


def test_1nn_rejection_threshold():
    """Valide le seuil 1-NN <= 3.5 et le comportement de rejet sur figure inconnue."""
    from core.biomechanics import get_pipeline_3d_config
    from core.calibration import match_baseline_3d

    cfg = get_pipeline_3d_config()
    max_dist = float(cfg.get("max_1nn_normalized_distance", 3.5))
    assert max_dist <= 3.5, f"Le seuil maximal 1-NN doit être <= 3.5, trouvé {max_dist}"

    # Simulation d'un vecteur de caractéristiques complètement aberrant (distance >> 3.5)
    aberrant_kin = {
        "timestamps": [0.0],
        "dt": 0.04,
        "features_filtered": {
            "shoulder_flexion": np.array([10.0]),
            "arm_abduction": np.array([170.0]),
            "elbow_angle": np.array([45.0]),
            "hip_angle": np.array([60.0]),
            "knee_angle": np.array([60.0]),
            "trunk_inclination": np.array([85.0]),
            "ventral_dorsal": np.array([-1.0]),
        }
    }
    aberrant_seg = {"type": "isometric", "effort_window": {"start_idx": 0, "end_idx": 0}}

    # Le moteur doit rejeter et retourner exercise = None / "Non reconnu"
    res = match_baseline_3d(aberrant_kin, aberrant_seg, baselines_path=None, max_distance=max_dist)
    assert res.get("exercise") is None, f"Une posture aberrante doit être rejetée (exercise=None), obtenu {res.get('exercise')}"
    assert res.get("display_name") == "Non reconnu", f"display_name doit valoir 'Non reconnu', obtenu {res.get('display_name')}"


def test_isometric_tut_targeted_zero_fallback():
    """Valide le calcul strict du TUT : 0.00 s hors bornes ± 12.0°, zéro durée fictive."""
    from core.biomechanics import get_pipeline_3d_config
    from core.metrics import evaluate_isometric_3d

    cfg = get_pipeline_3d_config()
    tol = float(cfg.get("isometric_tolerance_deg", 12.0))
    assert tol == 12.0, f"Tolérance angulaire attendue = 12.0°, trouvée {tol}"

    proto = {
        "rom_bounds_deg": {
            "shoulder_flexion": (85.0, 95.0),
            "elbow_angle": (175.0, 180.0),
        },
        "features_mean": {"shoulder_flexion": 90.0, "elbow_angle": 180.0},
    }

    # Signal actif de 25 frames (1.0 s à 25 FPS) mais avec shoulder_flexion à 140° (hors bornes 95+12=107°)
    mock_kin = {
        "timestamps": [0.04 * i for i in range(25)],
        "dt": 0.04,
        "features_filtered": {
            "shoulder_flexion": np.full(25, 140.0),
            "arm_abduction": np.full(25, 15.0),
            "elbow_angle": np.full(25, 180.0),
            "hip_angle": np.full(25, 175.0),
            "trunk_inclination": np.full(25, 5.0),
        },
    }
    mock_seg = {"type": "isometric", "effort_window": {"start_idx": 0, "end_idx": 24}}

    eval_res = evaluate_isometric_3d(mock_kin, mock_seg, proto)
    tut_eff = float(eval_res.get("effective_tut", -1.0))
    assert tut_eff == 0.0, f"TUT effectif hors bornes doit valoir strictement 0.00 s (zéro durée fictive), obtenu {tut_eff}"
    assert np.sum(eval_res.get("valid_mask", [])) == 0, "Aucune frame ne doit être validée hors bornes"


def test_dynamic_hysteresis_anti_rebond():
    """Valide la machine à états de l'hystérésis (>= 145° haut, <= 115° bas, anti-double-comptage)."""
    from core.biomechanics import get_pipeline_3d_config
    from core.metrics import count_reps_with_hysteresis

    cfg = get_pipeline_3d_config()
    lockout_thresh = float(cfg.get("dynamic_default_lockout_min_deg", 145.0))
    inflect_thresh = float(cfg.get("dynamic_default_inflection_max_deg", 115.0))
    assert lockout_thresh >= 145.0, f"Seuil haut d'extension attendu >= 145.0°, obtenu {lockout_thresh}"
    assert inflect_thresh <= 115.0, f"Seuil bas d'inflexion attendu <= 115.0°, obtenu {inflect_thresh}"

    # Signal avec 1 rep complète + 1 hésitation au creux (105° -> 125° -> 105°) qui ne remonte jamais à 145°
    signal = np.array([
        160.0, 150.0, 130.0, 105.0, 125.0, 105.0, 135.0, 150.0, 160.0,  # 1 seule rep complète
        140.0, 120.0, 108.0, 122.0, 110.0                               # Descente inachevée sans remontée
    ], dtype=np.float64)
    dt = 0.1
    ts = np.array([dt * i for i in range(len(signal))], dtype=np.float64)

    reps, _ = count_reps_with_hysteresis(
        signal=signal,
        timestamps=ts,
        dt=dt,
        s_idx=0,
        e_idx=len(signal) - 1,
        low_thresh=inflect_thresh,
        high_thresh=lockout_thresh,
        min_amplitude=15.0,
        min_rep_sec=0.2,
    )
    assert len(reps) == 1, f"L'hystérésis doit compter exactement 1 rep (anti-double-comptage sur hésitation), obtenu {len(reps)}"


def test_qc_gate_config():
    """Valide la centralisation des seuils stricts du Quality Control Gate."""
    from core.quality_control import QC_CONFIG

    framing = QC_CONFIG.get("framing", {})
    assert framing.get("margin_min") == 0.03, "Marge min cadrage attendue = 0.03"
    assert framing.get("margin_max") == 0.97, "Marge max cadrage attendue = 0.97"
    assert framing.get("bbox_span_min") == 0.45, "Occupation min du corps attendue = 0.45 (45%)"
    assert framing.get("bbox_span_max") == 0.85, "Occupation max du corps attendue = 0.85 (85%)"

    vis = QC_CONFIG.get("visibility", {})
    assert vis.get("min_mean_visibility") == 0.80, "Visibilité moyenne min attendue = 0.80"

    temporal = QC_CONFIG.get("temporal", {})
    assert temporal.get("min_fps_reject") == 24.0, "FPS minimal bloquant attendu = 24.0"

    scoring = QC_CONFIG.get("scoring", {})
    assert scoring.get("max_score_on_reject") == 49, "Score max en cas de rejet attendu = 49"


def run_smoke_biomeca():
    start_time = time.perf_counter()
    print("🔬 [SMOKE BIOMECA] Validation des règles biomécaniques 3D...")

    try:
        test_1nn_rejection_threshold()
        print("  ✅ 1. Seuil 1-NN <= 3.5 & rejet figure inconnue validé")

        test_isometric_tut_targeted_zero_fallback()
        print("  ✅ 2. TUT ciblé ±12.0° & 0.00s hors bornes (zéro repli fictif) validé")

        test_dynamic_hysteresis_anti_rebond()
        print("  ✅ 3. Hystérésis dynamique >=145° / <=115° (anti-rebond) validé")

        test_qc_gate_config()
        print("  ✅ 4. Seuils stricts QC Gate (cadrage, visibilité, FPS) validés")

        elapsed = time.perf_counter() - start_time
        print(f"\n🎉 [SUCCÈS] Contrôles biomécaniques validés en {elapsed:.2f}s (objectif < 2.0s).")
        sys.exit(0)

    except Exception:
        print("\n❌ [ERREUR BIOMECA] Échec du contrôle biomécanique :", file=sys.stderr)
        traceback.print_exc()
        sys.exit(1)


if __name__ == "__main__":
    run_smoke_biomeca()
