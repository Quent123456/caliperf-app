"""
core/rep_counter.py - Machine à états cinématique, comptage de répétitions avec hystérésis & Pipeline 3D local
Gère :
  - Mode Isométrique ciblé : TUT effectif borné aux angles calibrés + lissage anti-micro-coupure.
  - Mode Dynamique avec hystérésis : Validation stricte par passage seuil bas ET retour verrouillage haut.
  - Pipeline 100 % déterministe (MediaPipe 3D + OpenCV + Bibliothèque calibrée).
  - Traitement par lot borné en RAM.
"""

import os
import json
from typing import Dict, Any, List, Optional, Tuple, Callable
import numpy as np

from core.biomechanics import load_exercise_thresholds, save_exercise_thresholds, extract_kinematics_from_video, get_pipeline_3d_config


def evaluate_isometric_figure(
    kinematics: Dict[str, Any],
    exercise_key: str,
    custom_thresholds: Optional[Dict[str, Any]] = None
) -> Dict[str, Any]:
    """
    Évalue une figure isométrique (Full Planche, Straddle Planche, Maltese, Front Lever).
    Incrémente le TUT effectif lorsque les angles respectent les tolérances
    ET que la vitesse verticale des hanches reste sous le seuil de stabilité.
    """
    config = custom_thresholds or load_exercise_thresholds()
    exo_cfg = config.get("exercises", {}).get(exercise_key)

    if not exo_cfg:
        exo_cfg = config.get("exercises", {}).get("full_planche", {})

    angles_cfg = exo_cfg.get("angles", {})
    stability_cfg = exo_cfg.get("stability", {})
    max_hip_vel = float(stability_cfg.get("max_hip_vertical_velocity", 0.15))
    min_hold_sec = float(stability_cfg.get("min_hold_duration_sec", 0.3))

    timestamps = kinematics["timestamps"]
    dt = kinematics["dt"]
    filtered = kinematics["angles_filtered"]

    elbow = filtered["elbow"]
    body_align = filtered["body_alignment"]
    tilt = filtered["body_horizontal_tilt"]
    hip_vel = np.abs(filtered.get("hip_vertical_velocity", np.zeros_like(elbow)))

    num_frames = len(timestamps)

    elbow_min = float(angles_cfg.get("elbow", {}).get("min", 140.0))
    align_min = float(angles_cfg.get("body_alignment", {}).get("min", 130.0))
    align_max = float(angles_cfg.get("body_alignment", {}).get("max", 195.0))
    tilt_min = float(angles_cfg.get("body_horizontal_tilt", {}).get("min", -35.0))
    tilt_max = float(angles_cfg.get("body_horizontal_tilt", {}).get("max", 35.0))

    # Masque booléen de validité frame par frame
    cond_elbow = elbow >= elbow_min
    cond_align = (body_align >= align_min) & (body_align <= align_max)
    cond_tilt = (tilt >= tilt_min) & (tilt <= tilt_max)
    cond_vel = hip_vel <= max_hip_vel

    frame_valid = cond_elbow & cond_align & cond_tilt & cond_vel

    # Identification des blocs continus de tenue
    hold_blocks: List[Dict[str, Any]] = []
    in_hold = False
    start_idx = 0

    for i in range(num_frames):
        if frame_valid[i]:
            if not in_hold:
                in_hold = True
                start_idx = i
        else:
            if in_hold:
                in_hold = False
                end_idx = i - 1
                dur = (end_idx - start_idx + 1) * dt
                if dur >= min_hold_sec:
                    hold_blocks.append({
                        "start_idx": start_idx,
                        "end_idx": end_idx,
                        "start_time": round(float(timestamps[start_idx]), 2),
                        "end_time": round(float(timestamps[end_idx]), 2),
                        "duration": round(float(dur), 2)
                    })

    if in_hold:
        dur = (num_frames - 1 - start_idx + 1) * dt
        if dur >= min_hold_sec:
            hold_blocks.append({
                "start_idx": start_idx,
                "end_idx": num_frames - 1,
                "start_time": round(float(timestamps[start_idx]), 2),
                "end_time": round(float(timestamps[num_frames - 1]), 2),
                "duration": round(float(dur), 2)
            })

    effective_tut = sum(b["duration"] for b in hold_blocks)
    max_hold = max([b["duration"] for b in hold_blocks], default=0.0)

    # Dérive angulaire sur la plus longue tenue
    drift_info: Dict[str, Any] = {}
    if hold_blocks:
        longest = max(hold_blocks, key=lambda b: b["duration"])
        s_i = longest["start_idx"]
        e_i = longest["end_idx"]
        window_size = max(1, int(round(0.4 / dt)))

        start_slice = slice(s_i, min(s_i + window_size, e_i + 1))
        end_slice = slice(max(e_i - window_size + 1, s_i), e_i + 1)

        init_align = float(np.mean(body_align[start_slice]))
        final_align = float(np.mean(body_align[end_slice]))
        align_drift = round(final_align - init_align, 1)

        init_tilt = float(np.mean(tilt[start_slice]))
        final_tilt = float(np.mean(tilt[end_slice]))
        tilt_drift = round(final_tilt - init_tilt, 1)

        init_elbow = float(np.mean(elbow[start_slice]))
        final_elbow = float(np.mean(elbow[end_slice]))
        elbow_drift = round(final_elbow - init_elbow, 1)

        drift_info = {
            "longest_hold_sec": longest["duration"],
            "alignment_drift_deg": align_drift,
            "tilt_drift_deg": tilt_drift,
            "elbow_drift_deg": elbow_drift,
            "initial_alignment": round(init_align, 1),
            "final_alignment": round(final_align, 1),
            "initial_elbow": round(init_elbow, 1),
            "final_elbow": round(final_elbow, 1)
        }

    return {
        "exercise": exercise_key,
        "type": "isometric",
        "display_name": exo_cfg.get("display_name", exercise_key),
        "effective_tut": round(effective_tut, 2),
        "max_continuous_hold": round(max_hold, 2),
        "hold_blocks": hold_blocks,
        "frame_valid_mask": frame_valid,
        "angular_drift": drift_info,
        "thresholds_used": {
            "elbow_min": elbow_min,
            "align_min": align_min,
            "align_max": align_max,
            "tilt_min": tilt_min,
            "tilt_max": tilt_max,
            "max_hip_velocity": max_hip_vel
        }
    }


def evaluate_dynamic_movement(
    kinematics: Dict[str, Any],
    exercise_key: str,
    custom_thresholds: Optional[Dict[str, Any]] = None
) -> Dict[str, Any]:
    """
    Évalue un mouvement dynamique (Tractions, Pompes, Planche Push-ups) avec hystérésis
    explicite : passage par le seuil d'inflexion bas ET retour au seuil de verrouillage haut.
    """
    from core.metrics import count_reps_with_hysteresis

    config = custom_thresholds or load_exercise_thresholds()
    cfg_3d = get_pipeline_3d_config()
    exo_cfg = config.get("exercises", {}).get(exercise_key)

    if not exo_cfg:
        exo_cfg = config.get("exercises", {}).get("pull_ups", {})

    timing_cfg = exo_cfg.get("timing", {})
    min_rep_sec = float(timing_cfg.get("min_rep_duration_sec", 0.4))
    max_rep_sec = float(timing_cfg.get("max_rep_duration_sec", 9.0))
    min_amplitude = float(exo_cfg.get("min_amplitude_deg", 20.0))

    phases_cfg = exo_cfg.get("phases") or {}
    low_t = float(cfg_3d.get("dynamic_default_inflection_max_deg", 115.0))
    high_t = float(cfg_3d.get("dynamic_default_lockout_min_deg", 145.0))
    for p_name, p_vals in phases_cfg.items():
        if isinstance(p_vals, dict):
            if "elbow_max" in p_vals:
                low_t = float(p_vals["elbow_max"])
            if "elbow_min" in p_vals:
                high_t = float(p_vals["elbow_min"])

    timestamps = kinematics["timestamps"]
    dt = float(kinematics["dt"])
    elbow = kinematics["angles_filtered"]["elbow"]
    num_frames = len(timestamps)

    completed_reps, active_mask = count_reps_with_hysteresis(
        signal=elbow,
        timestamps=timestamps,
        dt=dt,
        s_idx=0,
        e_idx=max(0, num_frames - 1),
        low_thresh=low_t,
        high_thresh=high_t,
        min_amplitude=min_amplitude,
        min_rep_sec=min_rep_sec,
        max_rep_sec=max_rep_sec,
    )

    active_tut = sum(r["duration"] for r in completed_reps)
    avg_dur = round(active_tut / len(completed_reps), 2) if completed_reps else 0.0

    return {
        "exercise": exercise_key,
        "type": "dynamic",
        "display_name": exo_cfg.get("display_name", exercise_key),
        "valid_reps_count": len(completed_reps),
        "reps_details": completed_reps,
        "active_tut": round(float(active_tut), 2),
        "average_rep_duration": avg_dur,
        "active_frames_mask": active_mask,
        "reps_timestamps": [r["end_time"] for r in completed_reps],
        "hysteresis_bounds": {"low_thresh": round(low_t, 1), "high_thresh": round(high_t, 1)},
    }


def calibrate_and_update_thresholds(
    kinematics: Dict[str, Any],
    exercise_key: str,
    selection_range_sec: Optional[Tuple[float, float]] = None
) -> Tuple[bool, Dict[str, Any], str]:
    """Enregistre les angles d'une tenue de référence pour étalonner l'exercice."""
    try:
        config = load_exercise_thresholds()
        if exercise_key not in config.get("exercises", {}):
            return False, {}, f"Exercice inconnu : {exercise_key}"

        timestamps = kinematics["timestamps"]
        filtered = kinematics["angles_filtered"]

        if selection_range_sec:
            t_min, t_max = selection_range_sec
            mask = (timestamps >= t_min) & (timestamps <= t_max)
        else:
            mask = np.ones_like(timestamps, dtype=bool)

        if np.sum(mask) == 0:
            return False, {}, "Aucune frame dans la plage temporelle sélectionnée."

        mean_elbow = float(np.mean(filtered["elbow"][mask]))
        mean_align = float(np.mean(filtered["body_alignment"][mask]))
        mean_tilt = float(np.mean(filtered["body_horizontal_tilt"][mask]))
        mean_sh = float(np.mean(filtered["shoulder_trunk"][mask]))

        exo_entry = config["exercises"][exercise_key]
        exo_type = exo_entry.get("type", "isometric")

        if exo_type == "isometric":
            exo_entry["angles"]["elbow"]["ideal"] = round(mean_elbow, 1)
            exo_entry["angles"]["body_alignment"]["ideal"] = round(mean_align, 1)
            exo_entry["angles"]["body_horizontal_tilt"]["ideal"] = round(mean_tilt, 1)
            if "shoulder_lean" in exo_entry["angles"]:
                exo_entry["angles"]["shoulder_lean"]["ideal"] = round(mean_sh, 1)
            elif "shoulder_trunk_angle" in exo_entry["angles"]:
                exo_entry["angles"]["shoulder_trunk_angle"]["ideal"] = round(mean_sh, 1)

        save_exercise_thresholds(config)
        return True, config, "Seuils calibrés et enregistrés avec succès."
    except Exception as e:
        return False, {}, f"Erreur calibration : {e}"


# ==============================================================================
# PIPELINE 100% LOCAL 3D (BIOMÉCANIQUE, SEGMENTATION & CALIBRATION 1-NN)
# ==============================================================================

def analyze_single_video_pipeline(
    video_path: str,
    api_key: str = "",
    forced_exercise: Optional[str] = None,
    custom_tolerance: Optional[float] = None,
    user: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """
    Exécute le pipeline 100 % local et déterministe :
    1. Extraction cinématique 3D métrique via pose_world_landmarks et filtrage Butterworth.
    2. Découpage automatique de la fenêtre d'effort et séparation Statique vs Dynamique.
    3. Reconnaissance 1-NN sur angles 3D invariants avec seuil de rejet.
    4. Quantification exacte du TUT effectif, des répétitions par hystérésis et de la fatigue.
    """
    from core.biomechanics_3d import extract_3d_kinematics_from_video
    from core.segmentation import segment_and_classify_video
    from core.calibration import identify_exercise_1nn
    from core.metrics import (
        evaluate_dynamic_3d,
        evaluate_isometric_3d,
        evaluate_uncalibrated_isometric_3d,
    )
    from core.fatigue_analysis import analyze_intra_set_fatigue

    tol_val = (
        float(custom_tolerance)
        if custom_tolerance is not None else
        float(get_pipeline_3d_config()["isometric_tolerance_deg"])
    )

    # 1. Extraction 3D avec cache sur hash vidéo
    kin_3d = extract_3d_kinematics_from_video(video_path)

    # 2. Segmentation temporelle et classification statique/dynamique
    segmentation = segment_and_classify_video(kin_3d)

    # 3. Identification 1-NN multi-angles avec seuil de rejet
    ident = identify_exercise_1nn(kin_3d, segmentation, forced_exercise=forced_exercise, user=user)
    proto = ident.get("matched_prototype")
    is_unrecognized = (
        proto is None
        or ident.get("exercise") is None
        or ident.get("status") in ("uncalibrated", "unrecognized")
    )

    # 4. Quantification biomécanique déterministe (zéro repli fictif)
    final_type = ident.get("type", segmentation.get("type", "isometric"))
    eval_res: Dict[str, Any] = {}
    final_tut = 0.0
    final_reps = 0
    drift_str = "Stable"
    status_str = "✅ 3D Calibré"

    if is_unrecognized:
        status_str = "⏳ Non reconnu"
        if final_type == "dynamic":
            eval_res = evaluate_dynamic_3d(
                kin_3d,
                segmentation,
                {"exercise": None, "display_name": "Non reconnu", "rom_bounds": None},
            )
            final_tut = float(eval_res.get("active_tut", 0.0))
            final_reps = int(eval_res.get("valid_reps_count", 0))
            drift_str = f"Non reconnu • {final_reps} reps mesurées"
        else:
            eval_res = evaluate_uncalibrated_isometric_3d(kin_3d, segmentation)
            final_tut = float(eval_res.get("effective_tut", 0.0))
            final_reps = 0
            drift_str = f"Non reconnu • Maintien mesuré ({final_tut}s)"
    else:
        if final_type == "isometric":
            eval_res = evaluate_isometric_3d(kin_3d, segmentation, proto, tolerance_deg=tol_val)
            final_tut = float(eval_res.get("effective_tut", 0.0))
            final_reps = 0
            drift_data = eval_res.get("angular_drift", {})
            if drift_data:
                drift_str = f"{drift_data.get('alignment_drift_deg', 0.0):+0.1f}° alignement | Max: {eval_res.get('max_continuous_hold', 0.0)}s"
            else:
                drift_str = f"Maintien ciblé ({final_tut}s)"
        else:
            eval_res = evaluate_dynamic_3d(kin_3d, segmentation, proto)
            final_tut = float(eval_res.get("active_tut", 0.0))
            final_reps = int(eval_res.get("valid_reps_count", 0))
            drift_str = f"Tempo : {eval_res.get('average_rep_duration', 0.0)}s/rep ({final_reps} reps)"

    # 5. Indice de fatigue intra-série (dérive Δθ ou perte de vélocité %)
    fatigue_res = analyze_intra_set_fatigue(kin_3d, segmentation, evaluation=eval_res, exo_type=final_type)

    return {
        "video_path": video_path,
        "filename": os.path.basename(video_path),
        "exercise_key": None if is_unrecognized else ident.get("exercise"),
        "exercise_display": "Non reconnu" if is_unrecognized else ident.get("display_name", ident.get("exercise")),
        "camera_view": ident.get("camera_view", "Profil"),
        "type": final_type,
        "tut": round(float(final_tut), 2),
        "reps": int(final_reps),
        "drift": drift_str[:65],
        "confidence": float(ident.get("confidence", 0.0 if is_unrecognized else 0.95)),
        "kinematics": kin_3d,
        "segmentation": segmentation,
        "evaluation": eval_res,
        "identification": ident,
        "fatigue": fatigue_res,
        "status": status_str,
    }


def reevaluate_for_exercise(
    kinematics: Dict[str, Any],
    segmentation: Dict[str, Any],
    exercise_name: str,
    custom_tolerance: Optional[float] = None,
    user: Optional[Dict[str, Any]] = None,
) -> Optional[Dict[str, Any]]:
    """
    Réévalue instantanément une cinématique déjà extraite contre une figure calibrée
    choisie manuellement après analyse (ex. sélection isométrique depuis Studio).
    Retourne None si l'exercice n'a pas de prototype calibré correspondant.
    """
    from core.calibration import identify_exercise_1nn
    from core.metrics import evaluate_dynamic_3d, evaluate_isometric_3d
    from core.fatigue_analysis import analyze_intra_set_fatigue

    clean_name = str(exercise_name or "").strip()
    if not clean_name or clean_name in ("À sélectionner", "Non reconnu"):
        return None

    ident = identify_exercise_1nn(
        kinematics,
        segmentation,
        forced_exercise=clean_name,
        user=user,
    )
    proto = ident.get("matched_prototype")
    if proto is None or str(proto.get("exercise", "")).strip().lower() != clean_name.lower():
        return None

    tol_val = (
        float(custom_tolerance)
        if custom_tolerance is not None else
        float(get_pipeline_3d_config()["isometric_tolerance_deg"])
    )
    final_type = str(proto.get("type", segmentation.get("type", "isometric")))

    if final_type == "isometric":
        eval_res = evaluate_isometric_3d(kinematics, segmentation, proto, tolerance_deg=tol_val)
        final_tut = float(eval_res.get("effective_tut", 0.0))
        final_reps = 0
        drift_data = eval_res.get("angular_drift", {})
        drift_str = (
            f"{drift_data.get('alignment_drift_deg', 0.0):+0.1f}° alignement | Max: {eval_res.get('max_continuous_hold', 0.0)}s"
            if drift_data else f"Maintien ciblé ({final_tut}s)"
        )
    else:
        eval_res = evaluate_dynamic_3d(kinematics, segmentation, proto)
        final_tut = float(eval_res.get("active_tut", 0.0))
        final_reps = int(eval_res.get("valid_reps_count", 0))
        drift_str = f"Tempo : {eval_res.get('average_rep_duration', 0.0)}s/rep ({final_reps} reps)"

    fatigue_res = analyze_intra_set_fatigue(kinematics, segmentation, evaluation=eval_res, exo_type=final_type)
    return {
        "exercise_key": proto["exercise"],
        "exercise_display": proto.get("display_name", proto["exercise"]),
        "type": final_type,
        "tut": round(float(final_tut), 2),
        "reps": int(final_reps),
        "drift": drift_str[:65],
        "evaluation": eval_res,
        "identification": ident,
        "fatigue": fatigue_res,
        "status": "✅ 3D Calibré",
    }


def process_video_batch_parallel(
    video_paths: List[str],
    api_key: str = "",
    progress_callback: Optional[Callable[[float, str], None]] = None,
    user: Optional[Dict[str, Any]] = None,
    cleanup_after: bool = False,
) -> List[Dict[str, Any]]:
    """
    Traite un lot de vidéos en bornant la mémoire RAM (max 2 workers concurrents + gc.collect).
    """
    import concurrent.futures
    import gc
    from core.video_io import cleanup_temp_file_and_gc

    total = len(video_paths)
    if total == 0:
        return []

    results: List[Dict[str, Any]] = [None] * total
    completed = 0
    max_workers = min(2, max(1, os.cpu_count() or 2))

    def _worker(idx_and_path):
        idx, path = idx_and_path
        try:
            res = analyze_single_video_pipeline(path, api_key, user=user)
            return idx, res
        except Exception as e:
            return idx, {
                "video_path": path,
                "filename": os.path.basename(path),
                "exercise_key": None,
                "exercise_display": "Non reconnu",
                "type": "isometric",
                "tut": 0.0,
                "reps": 0,
                "drift": f"Erreur d'analyse : {str(e)[:40]}",
                "confidence": 0.0,
                "camera_view": "Profil",
                "kinematics": None,
                "segmentation": None,
                "evaluation": {},
                "fatigue": {"available": False},
                "status": "⚠️ Erreur vidéo",
            }
        finally:
            if cleanup_after:
                cleanup_temp_file_and_gc(path)
            else:
                gc.collect()

    with concurrent.futures.ThreadPoolExecutor(max_workers=max_workers) as executor:
        futures = [executor.submit(_worker, (i, p)) for i, p in enumerate(video_paths)]
        for f in concurrent.futures.as_completed(futures):
            idx, res = f.result()
            results[idx] = res
            completed += 1
            if progress_callback:
                frac = completed / float(total)
                fn = res["filename"]
                exo = res["exercise_display"]
                tut = res["tut"]
                reps = res["reps"]
                progress_callback(frac, f"Traitement ({completed}/{total}) : {fn} -> {exo} ({tut}s, {reps} reps)")

    return results


def process_uploaded_batch_streaming(
    uploaded_files: List[Any],
    user: Optional[Dict[str, Any]] = None,
    progress_callback: Optional[Callable[[float, str], None]] = None,
) -> List[Dict[str, Any]]:
    """
    Traite un lot jusqu'à 10 vidéos uploadées en écriture/suppression flux par fichier
    afin de maintenir la consommation RAM bien sous le plafond de 1 Go.
    """
    from core.video_io import temporary_video_file

    total = len(uploaded_files)
    if total == 0:
        return []

    results: List[Dict[str, Any]] = []
    for idx, up_f in enumerate(uploaded_files):
        orig_name = getattr(up_f, "name", f"video_{idx + 1}.mp4")
        try:
            with temporary_video_file(up_f) as tmp_path:
                res = analyze_single_video_pipeline(tmp_path, api_key="", user=user)
                res["filename"] = orig_name
        except Exception as e:
            res = {
                "video_path": "",
                "filename": orig_name,
                "exercise_key": None,
                "exercise_display": "Non reconnu",
                "type": "isometric",
                "tut": 0.0,
                "reps": 0,
                "drift": f"Erreur d'analyse : {str(e)[:40]}",
                "confidence": 0.0,
                "camera_view": "Profil",
                "kinematics": None,
                "segmentation": None,
                "evaluation": {},
                "fatigue": {"available": False},
                "status": "⚠️ Erreur vidéo",
            }

        results.append(res)
        if progress_callback:
            progress_callback(
                (idx + 1) / float(total),
                f"Traitement ({idx + 1}/{total}) : {orig_name} -> {res['exercise_display']} ({res['tut']}s, {res['reps']} reps)"
            )

    return results
