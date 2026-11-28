"""
core/metrics.py - Quantification du Temps Sous Tension (TUT) et des Répétitions via Prototypes 3D
Caractéristiques :
- Mode Isométrique ciblé : Restreint le TUT effectif aux frames où les angles 3D restent
  dans les bornes calibrées (rom_bounds ± tolérance) avec lissage anti-micro-coupure (0.25 s).
- Mode Dynamique avec hystérésis : Valide chaque répétition par passage sous le seuil
  d'inflexion bas ET retour complet au seuil de verrouillage haut (anti-rebond).
"""

from typing import Dict, Any, List, Optional, Tuple
import numpy as np

from core.biomechanics import get_pipeline_3d_config
from core.segmentation import apply_temporal_dropout_smoothing


def _resolve_joint_bounds(
    joint_key: str,
    fallback_center: float,
    tolerance_deg: float,
    bounds_deg: Optional[Dict[str, Any]],
) -> Tuple[float, float]:
    """Résout l'intervalle [min, max] autorisé pour un angle articulaire isométrique."""
    if isinstance(bounds_deg, dict) and joint_key in bounds_deg:
        entry = bounds_deg[joint_key]
        if isinstance(entry, (list, tuple)) and len(entry) >= 2:
            return float(entry[0]) - tolerance_deg, float(entry[1]) + tolerance_deg
        if isinstance(entry, dict) and "min" in entry and "max" in entry:
            return float(entry["min"]) - tolerance_deg, float(entry["max"]) + tolerance_deg
    return fallback_center - tolerance_deg, fallback_center + tolerance_deg


def _collect_hold_blocks(
    valid_mask: np.ndarray,
    timestamps: np.ndarray,
    s_idx: int,
    e_idx: int,
    dt: float,
    min_hold_sec: float,
) -> List[Dict[str, Any]]:
    """Extrait les segments continus de maintien d'une durée >= min_hold_sec."""
    hold_blocks: List[Dict[str, Any]] = []
    in_hold = False
    start_hold_idx = 0

    for i in range(s_idx, e_idx + 1):
        if valid_mask[i]:
            if not in_hold:
                in_hold = True
                start_hold_idx = i
        elif in_hold:
            in_hold = False
            end_hold_idx = i - 1
            dur = (end_hold_idx - start_hold_idx + 1) * dt
            if dur >= min_hold_sec:
                hold_blocks.append({
                    "start_idx": start_hold_idx,
                    "end_idx": end_hold_idx,
                    "start_time": round(float(timestamps[start_hold_idx]), 2),
                    "end_time": round(float(timestamps[end_hold_idx]), 2),
                    "duration": round(float(dur), 2),
                })

    if in_hold:
        dur = (e_idx - start_hold_idx + 1) * dt
        if dur >= min_hold_sec:
            hold_blocks.append({
                "start_idx": start_hold_idx,
                "end_idx": e_idx,
                "start_time": round(float(timestamps[start_hold_idx]), 2),
                "end_time": round(float(timestamps[e_idx]), 2),
                "duration": round(float(dur), 2),
            })
    return hold_blocks


# ==============================================================================
# ÉVALUATION ISOMÉTRIQUE 3D
# ==============================================================================

def evaluate_isometric_3d(
    kinematics: Dict[str, Any],
    segmentation: Dict[str, Any],
    prototype: Dict[str, Any],
    tolerance_deg: Optional[float] = None,
    dropout_smoothing_sec: Optional[float] = None,
) -> Dict[str, Any]:
    """
    Évalue une figure isométrique en restreignant strictement le TUT effectif aux frames
    dans les bornes calibrées (rom_bounds ± tolérance) avec lissage anti-micro-coupure (0.25 s).
    Exclut les phases d'entrée/montée et de sortie/descente.
    """
    cfg_3d = get_pipeline_3d_config()
    tol = float(tolerance_deg if tolerance_deg is not None else cfg_3d["isometric_tolerance_deg"])
    smooth_sec = float(
        dropout_smoothing_sec if dropout_smoothing_sec is not None else cfg_3d["isometric_dropout_smoothing_sec"]
    )

    timestamps = kinematics["timestamps"]
    dt = float(kinematics["dt"])
    num_frames = len(timestamps)

    effort_win = segmentation["effort_window"]
    s_idx = int(effort_win.get("start_idx", 0))
    e_idx = int(effort_win.get("end_idx", max(0, num_frames - 1)))

    filt = kinematics["features_filtered"]
    sh_flex = filt["shoulder_flexion"]
    arm_abd = filt["arm_abduction"]
    elbow = filt["elbow_angle"]
    hip = filt["hip_angle"]
    trunk = filt["trunk_inclination"]
    vd = filt.get("ventral_dorsal")
    knee = filt.get("knee_angle")
    hip_vel = np.abs(filt["hip_vertical_velocity"]) if "hip_vertical_velocity" in filt else np.zeros(num_frames)
    detect_valid = kinematics.get("detection_valid_mask", np.ones(num_frames, dtype=bool))

    proto_means = prototype.get("mean_features") or [165.0, 15.0, 175.0, 170.0, 5.0, 1.0]
    rom_cfg = prototype.get("rom_bounds") or {}
    bounds_deg = rom_cfg.get("bounds_deg") if isinstance(rom_cfg.get("bounds_deg"), dict) else rom_cfg

    stability_cfg = prototype.get("stability") or {}
    max_hip_vel = float(stability_cfg.get("max_hip_vertical_velocity", 0.15))
    min_hold_sec = float(stability_cfg.get("min_hold_duration_sec", 0.4))

    sh_lo, sh_hi = _resolve_joint_bounds("shoulder_flexion", float(proto_means[0]), tol, bounds_deg)
    abd_lo, abd_hi = _resolve_joint_bounds("arm_abduction", float(proto_means[1]), tol, bounds_deg)
    el_lo, el_hi = _resolve_joint_bounds("elbow_angle", float(proto_means[2]), tol, bounds_deg)
    el_hi = max(el_hi, 185.0)
    hip_lo, hip_hi = _resolve_joint_bounds("hip_angle", float(proto_means[3]), tol, bounds_deg)
    tr_lo, tr_hi = _resolve_joint_bounds("trunk_inclination", float(proto_means[4]), tol, bounds_deg)

    check_knee = (knee is not None) and (
        (isinstance(bounds_deg, dict) and "knee_angle" in bounds_deg) or len(proto_means) >= 7
    )
    if check_knee:
        kn_center = float(proto_means[6]) if len(proto_means) >= 7 else 175.0
        kn_lo, kn_hi = _resolve_joint_bounds("knee_angle", kn_center, tol, bounds_deg)
        if kn_hi >= 165.0:
            kn_hi = max(kn_hi, 185.0)
    else:
        kn_lo, kn_hi = 0.0, 185.0

    # Masque brut sur la fenêtre active [s_idx, e_idx]
    raw_valid_window = np.zeros(max(0, e_idx - s_idx + 1), dtype=bool)
    proto_vd = float(proto_means[5]) if len(proto_means) >= 6 else 0.0

    for offset, i in enumerate(range(s_idx, e_idx + 1)):
        if not bool(detect_valid[i]):
            continue
        ok_sh = sh_lo <= float(sh_flex[i]) <= sh_hi
        ok_abd = abd_lo <= float(arm_abd[i]) <= abd_hi
        ok_el = el_lo <= float(elbow[i]) <= el_hi
        ok_hip = hip_lo <= float(hip[i]) <= hip_hi
        ok_trunk = tr_lo <= float(trunk[i]) <= tr_hi
        ok_knee = (kn_lo <= float(knee[i]) <= kn_hi) if check_knee else True
        ok_vd = (float(vd[i]) * proto_vd >= 0.0) if (vd is not None and proto_vd != 0.0) else True
        ok_vel = float(hip_vel[i]) <= (max_hip_vel * 1.5)

        if ok_sh and ok_abd and ok_el and ok_hip and ok_trunk and ok_knee and ok_vd and ok_vel:
            raw_valid_window[offset] = True

    # Lissage anti-micro-coupure (par défaut 0.25 s) strictement à l'intérieur de la tenue
    smoothed_window = apply_temporal_dropout_smoothing(raw_valid_window, dt, smoothing_sec=smooth_sec)
    valid_mask = np.zeros(num_frames, dtype=bool)
    if e_idx >= s_idx and len(smoothed_window) > 0:
        valid_mask[s_idx:e_idx + 1] = smoothed_window

    hold_blocks = _collect_hold_blocks(valid_mask, timestamps, s_idx, e_idx, dt, min_hold_sec)
    effective_tut = sum(b["duration"] for b in hold_blocks)

    if effective_tut == 0.0 and np.sum(valid_mask) > 0:
        effective_tut = round(float(np.sum(valid_mask) * dt), 2)

    max_hold = max([b["duration"] for b in hold_blocks], default=0.0)
    if max_hold == 0.0 and effective_tut > 0.0:
        max_hold = effective_tut

    # Dérive angulaire sur la plus longue tenue
    drift_info: Dict[str, Any] = {}
    if hold_blocks:
        longest = max(hold_blocks, key=lambda b: b["duration"])
        s_i = longest["start_idx"]
        e_i = longest["end_idx"]
        w_size = max(1, int(round(0.3 / max(dt, 1e-6))))

        start_slice = slice(s_i, min(s_i + w_size, e_i + 1))
        end_slice = slice(max(e_i - w_size + 1, s_i), e_i + 1)

        init_align = float(np.mean(hip[start_slice]))
        final_align = float(np.mean(hip[end_slice]))
        align_drift = round(final_align - init_align, 1)

        init_trunk = float(np.mean(trunk[start_slice]))
        final_trunk = float(np.mean(trunk[end_slice]))
        trunk_drift = round(final_trunk - init_trunk, 1)

        init_elbow = float(np.mean(elbow[start_slice]))
        final_elbow = float(np.mean(elbow[end_slice]))
        elbow_drift = round(final_elbow - init_elbow, 1)

        drift_info = {
            "longest_hold_sec": longest["duration"],
            "alignment_drift_deg": align_drift,
            "trunk_drift_deg": trunk_drift,
            "elbow_drift_deg": elbow_drift,
            "initial_alignment": round(init_align, 1),
            "final_alignment": round(final_align, 1),
        }

    return {
        "exercise": prototype.get("exercise"),
        "type": "isometric",
        "display_name": prototype.get("display_name", prototype.get("exercise") or "Non reconnu"),
        "effective_tut": round(float(effective_tut), 2),
        "max_continuous_hold": round(float(max_hold), 2),
        "hold_blocks": hold_blocks,
        "valid_mask": valid_mask,
        "angular_drift": drift_info,
        "tolerance_deg_used": tol,
        "dropout_smoothing_sec": smooth_sec,
    }


def evaluate_uncalibrated_isometric_3d(
    kinematics: Dict[str, Any],
    segmentation: Dict[str, Any],
    dropout_smoothing_sec: Optional[float] = None,
) -> Dict[str, Any]:
    """
    Mesure déterministe du TUT isométrique par MediaPipe/OpenCV sans figure calibrée
    (aucune durée fictive : uniquement les frames stables de détection valide).
    """
    cfg_3d = get_pipeline_3d_config()
    smooth_sec = float(
        dropout_smoothing_sec if dropout_smoothing_sec is not None else cfg_3d["isometric_dropout_smoothing_sec"]
    )
    timestamps = kinematics["timestamps"]
    dt = float(kinematics["dt"])
    num_frames = len(timestamps)
    effort_win = segmentation.get("effort_window") or {}
    s_idx = int(effort_win.get("start_idx", 0))
    e_idx = int(effort_win.get("end_idx", max(0, num_frames - 1)))

    filt = kinematics["features_filtered"]
    hip_vel = np.abs(filt["hip_vertical_velocity"]) if "hip_vertical_velocity" in filt else np.zeros(num_frames)
    detect_valid = kinematics.get("detection_valid_mask", np.ones(num_frames, dtype=bool))

    raw_win = np.zeros(max(0, e_idx - s_idx + 1), dtype=bool)
    for offset, i in enumerate(range(s_idx, e_idx + 1)):
        if bool(detect_valid[i]) and float(hip_vel[i]) <= 0.25:
            raw_win[offset] = True

    smoothed = apply_temporal_dropout_smoothing(raw_win, dt, smoothing_sec=smooth_sec)
    valid_mask = np.zeros(num_frames, dtype=bool)
    if e_idx >= s_idx and len(smoothed) > 0:
        valid_mask[s_idx:e_idx + 1] = smoothed

    hold_blocks = _collect_hold_blocks(valid_mask, timestamps, s_idx, e_idx, dt, min_hold_sec=0.35)
    effective_tut = sum(b["duration"] for b in hold_blocks)
    if effective_tut == 0.0 and np.sum(valid_mask) > 0:
        effective_tut = round(float(np.sum(valid_mask) * dt), 2)
    max_hold = max([b["duration"] for b in hold_blocks], default=effective_tut)

    return {
        "exercise": None,
        "type": "isometric",
        "display_name": "Non reconnu",
        "effective_tut": round(float(effective_tut), 2),
        "max_continuous_hold": round(float(max_hold), 2),
        "hold_blocks": hold_blocks,
        "valid_mask": valid_mask,
        "angular_drift": {},
    }


# ==============================================================================
# HYSTÉRÉSIS ANTI-REBOND & ÉVALUATION DYNAMIQUE 3D
# ==============================================================================

def _resolve_dynamic_hysteresis_bounds(
    rom_cfg: Dict[str, Any],
    cfg_3d: Dict[str, float],
    min_amplitude: float,
) -> Tuple[float, float]:
    """Calcule (seuil_inflexion_bas, seuil_verrouillage_haut) avec bande d'hystérésis explicite."""
    margin = float(cfg_3d.get("dynamic_hysteresis_margin_deg", 12.0))

    if "inflection_max_deg" in rom_cfg and "lockout_min_deg" in rom_cfg:
        low_t = float(rom_cfg["inflection_max_deg"])
        high_t = float(rom_cfg["lockout_min_deg"])
    elif "lockout_angle" in rom_cfg and "inflection_angle" in rom_cfg:
        lockout = float(rom_cfg["lockout_angle"])
        inflect = float(rom_cfg["inflection_angle"])
        span = max(0.0, lockout - inflect)
        pad = min(margin, 0.25 * span) if span > 2.0 * margin else (0.20 * span)
        low_t = inflect + pad
        high_t = lockout - pad
    else:
        low_t = float(cfg_3d.get("dynamic_default_inflection_max_deg", 115.0))
        high_t = float(cfg_3d.get("dynamic_default_lockout_min_deg", 145.0))

    if high_t <= low_t:
        mid = 0.5 * (high_t + low_t)
        half_band = max(7.5, 0.30 * min_amplitude)
        low_t = mid - half_band
        high_t = mid + half_band
    return low_t, high_t


def count_reps_with_hysteresis(
    signal: np.ndarray,
    timestamps: np.ndarray,
    dt: float,
    s_idx: int,
    e_idx: int,
    low_thresh: float,
    high_thresh: float,
    min_amplitude: float = 18.0,
    min_rep_sec: float = 0.4,
    max_rep_sec: float = 9.0,
) -> Tuple[List[Dict[str, Any]], np.ndarray]:
    """
    Machine à états finie avec hystérésis explicite anti-rebond :
    1. L'athlète doit passer depuis le verrouillage (>= high_thresh) vers l'inflexion basse (<= low_thresh).
    2. Toute hésitation/rebond sous high_thresh reste dans l'état bas sans doubler le comptage.
    3. La répétition n'est validée qu'au retour complet >= high_thresh.
    """
    num_frames = len(timestamps)
    active_mask = np.zeros(num_frames, dtype=bool)
    completed_reps: List[Dict[str, Any]] = []

    if num_frames == 0 or e_idx <= s_idx or (e_idx - s_idx + 1) < 3:
        return completed_reps, active_mask

    state = "WAIT_LOCKOUT"
    last_high_idx = s_idx
    high_peak_val = float(signal[s_idx])
    min_val = float(signal[s_idx])
    min_idx = s_idx

    for idx in range(s_idx, e_idx + 1):
        val = float(signal[idx])

        if state == "WAIT_LOCKOUT":
            if val >= high_thresh:
                state = "AT_TOP"
                last_high_idx = idx
                high_peak_val = val
        elif state == "AT_TOP":
            if val >= high_thresh:
                last_high_idx = idx
                high_peak_val = max(high_peak_val, val)
            elif val <= low_thresh:
                state = "IN_BOTTOM"
                min_val = val
                min_idx = idx
        elif state == "IN_BOTTOM":
            if val < min_val:
                min_val = val
                min_idx = idx
            elif val >= high_thresh:
                start_i = last_high_idx
                end_i = idx
                dur = max(0.0, float(timestamps[end_i] - timestamps[start_i]))
                amp = high_peak_val - min_val

                if dur >= min_rep_sec and dur <= (max_rep_sec * 2.0) and amp >= min_amplitude:
                    active_mask[start_i:end_i + 1] = True
                    t_start = round(float(timestamps[start_i]), 2)
                    t_end = round(float(timestamps[end_i]), 2)
                    t_inf = round(float(timestamps[min_idx]), 2)
                    t_p1 = max(0.05, round(t_inf - t_start, 2))
                    t_p2 = max(0.05, round(t_end - t_inf, 2))
                    completed_reps.append({
                        "rep_number": len(completed_reps) + 1,
                        "start_time": t_start,
                        "end_time": t_end,
                        "duration": round(float(dur), 2),
                        "inflection_angle": round(float(min_val), 1),
                        "t_phase_1": t_p1,
                        "t_phase_2": t_p2,
                        "tempo_label": f"{t_p1}s / {t_p2}s",
                    })

                state = "AT_TOP"
                last_high_idx = idx
                high_peak_val = val

    return completed_reps, active_mask


def evaluate_dynamic_3d(
    kinematics: Dict[str, Any],
    segmentation: Dict[str, Any],
    prototype: Dict[str, Any],
) -> Dict[str, Any]:
    """
    Évalue un mouvement dynamique (Tractions, Pompes, Planche Push-ups)
    par hystérésis stricte entre seuil d'inflexion bas et seuil de verrouillage haut.
    """
    cfg_3d = get_pipeline_3d_config()
    timestamps = kinematics["timestamps"]
    dt = float(kinematics["dt"])
    num_frames = len(timestamps)

    effort_win = segmentation["effort_window"]
    s_idx = int(effort_win.get("start_idx", 0))
    e_idx = int(effort_win.get("end_idx", max(0, num_frames - 1)))

    filt = kinematics["features_filtered"]
    elbow = filt["elbow_angle"]
    sh_flex = filt.get("shoulder_flexion")

    rom_cfg = prototype.get("rom_bounds") or {}
    min_amplitude = float(rom_cfg.get("min_amplitude_deg", 18.0))
    min_rep_sec = float(rom_cfg.get("min_rep_duration_sec", 0.4))
    max_rep_sec = float(rom_cfg.get("max_rep_duration_sec", 9.0))

    low_t, high_t = _resolve_dynamic_hysteresis_bounds(rom_cfg, cfg_3d, min_amplitude)
    completed_reps, active_mask = count_reps_with_hysteresis(
        signal=elbow,
        timestamps=timestamps,
        dt=dt,
        s_idx=s_idx,
        e_idx=e_idx,
        low_thresh=low_t,
        high_thresh=high_t,
        min_amplitude=min_amplitude,
        min_rep_sec=min_rep_sec,
        max_rep_sec=max_rep_sec,
    )

    # Repli secondaire uniquement si aucune rep coude mais oscillation ample sur l'épaule (tractions serrées)
    if len(completed_reps) == 0 and sh_flex is not None and (e_idx - s_idx + 1) >= 5:
        sh_seg = sh_flex[s_idx:e_idx + 1]
        sh_ptp = float(np.ptp(sh_seg))
        if sh_ptp >= max(min_amplitude * 1.2, 24.0):
            p25, p75 = np.percentile(sh_seg, [25, 75])
            if (p75 - p25) >= min_amplitude * 0.6:
                completed_reps, active_mask = count_reps_with_hysteresis(
                    signal=sh_flex,
                    timestamps=timestamps,
                    dt=dt,
                    s_idx=s_idx,
                    e_idx=e_idx,
                    low_thresh=float(p25),
                    high_thresh=float(p75),
                    min_amplitude=min_amplitude,
                    min_rep_sec=min_rep_sec,
                    max_rep_sec=max_rep_sec,
                )

    active_tut = sum(r["duration"] for r in completed_reps)
    avg_dur = round(active_tut / len(completed_reps), 2) if completed_reps else 0.0

    return {
        "exercise": prototype.get("exercise"),
        "type": "dynamic",
        "display_name": prototype.get("display_name", prototype.get("exercise") or "Non reconnu"),
        "valid_reps_count": len(completed_reps),
        "reps_details": completed_reps,
        "active_tut": round(float(active_tut), 2),
        "average_rep_duration": avg_dur,
        "active_frames_mask": active_mask,
        "reps_timestamps": [r["end_time"] for r in completed_reps],
        "hysteresis_bounds": {"low_thresh": round(low_t, 1), "high_thresh": round(high_t, 1)},
    }
