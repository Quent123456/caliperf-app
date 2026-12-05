"""
ui/tab_video.py - Compartiment 6 : Capture Vidéo Directe dans l'application.
Permet de filmer directement des plans via la caméra intégrée (ou caméra mobile native),
avec aide contextuelle selon l'utilité :
- Calibration : protocole standardisé (nom de la figure, angle Face / 3/4 / Profil,
  guide optique QC Gate et enregistrement SQL direct dans Baselines_3D).
- Charge automatique : capture + analyse biomécanique 3D directe + calcul de charge
  (TUT / répétitions / fatigue / sRPE) et enregistrement SQL sans passer par l'onglet Studio.
"""

import base64
from datetime import datetime
import html
import io
import os
import re
import time
import zlib
from typing import Any, Dict, List, Optional

import numpy as np
import streamlit as st
import streamlit.components.v1 as components

from core.auth import normalize_role
from core.biomechanics import get_pipeline_3d_config
from core.calibration import (
    VALID_CAMERA_VIEWS,
    build_calibrated_rom_bounds,
    compute_active_feature_vectors,
    create_figure_slots,
    load_baselines_table,
    save_calibrated_slot,
)
from core.database import (
    get_coach_athletes,
    set_active_athlete_in_session,
)
from core.load_quantification import compute_set_load_bundle
from core.quality_control import evaluate_calibration_quality
from core.video_io import probe_video_duration, temporary_video_file, trim_video_file
from ui.calibration_qc import render_qc_save_gate, render_quality_diagnostic_card
from ui.calibration_tutorial import render_tutorial_button
from ui.tab_studio import (
    _get_dynamic_exercise_choices,
    _get_last_added_load_for_exercise,
    _render_intra_set_fatigue_panel,
    _render_post_save_feedback_banner,
    _save_studio_set_with_feedback,
)
from ui.theme import lucide_icon, render_html


_CAMERA_COMPONENT_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "camera_recorder")
_CAMERA_RECORDER_COMPONENT = components.declare_component(
    "caliperf_camera_recorder",
    path=_CAMERA_COMPONENT_DIR,
)


ANGLE_PROTOCOL_GUIDES: Dict[str, Dict[str, str]] = {
    "Face": {
        "title": "Angle Face (0°)",
        "placement": "Placez la caméra strictement en face de vous, dans l'axe frontal.",
        "focus": "Capture la symétrie des épaules, l'écartement des bras et la rotation du buste.",
        "reticle": "CADRAGE FACE (0°) • 60–80%",
    },
    "3/4": {
        "title": "Angle Trois-quarts (45°)",
        "placement": "Placez la caméra en diagonale à 45° devant vous.",
        "focus": "Vue d'ensemble optimale : profondeur des coudes, hanches et alignement du tronc.",
        "reticle": "CADRAGE 3/4 (45°) • 60–80%",
    },
    "Profil": {
        "title": "Angle Profil strict (90°)",
        "placement": "Placez la caméra strictement perpendiculaire (90°) à votre axe corporel.",
        "focus": "Mesure avec précision l'inclinaison du buste, l'extension des hanches et l'alignement.",
        "reticle": "CADRAGE PROFIL (90°) • 60–80%",
    },
}


class RecordedVideoFile(io.BytesIO):
    """Objet vidéo en mémoire compatible avec st.video() et temporary_video_file()."""

    def __init__(self, data: bytes, name: str, mime_type: str = "video/webm") -> None:
        super().__init__(data)
        self.name = str(name or "capture.webm")
        self.type = str(mime_type or "video/webm")
        self.size = len(data)


def _slugify(value: str, default: str = "plan") -> str:
    clean = re.sub(r"[^a-zA-Z0-9]+", "_", str(value or "").strip().lower()).strip("_")
    return clean[:40] if clean else default


def _decode_component_clip(payload: Any) -> Optional[RecordedVideoFile]:
    """Décode un clip vidéo base64 renvoyé par le composant caméra HTML5."""
    if not isinstance(payload, dict):
        return None
    b64_data = payload.get("data_b64")
    if not b64_data or not isinstance(b64_data, str):
        return None
    try:
        raw_bytes = base64.b64decode(b64_data)
    except Exception:
        return None
    if not raw_bytes:
        return None
    fname = str(payload.get("filename") or "caliperf_capture.webm")
    mime = str(payload.get("mime_type") or "video/webm")
    return RecordedVideoFile(raw_bytes, name=fname, mime_type=mime)


def _wrap_uploaded_fallback(uploaded_file: Any, filename_prefix: str) -> Optional[RecordedVideoFile]:
    """Copie un fichier vidéo importé/caméra native en RecordedVideoFile standardisé."""
    if uploaded_file is None:
        return None
    try:
        raw = uploaded_file.getvalue() if hasattr(uploaded_file, "getvalue") else uploaded_file.read()
    except Exception:
        return None
    if not raw:
        return None
    orig_name = str(getattr(uploaded_file, "name", "capture.mp4") or "capture.mp4")
    _, ext = os.path.splitext(orig_name)
    safe_ext = ext.lower() if ext.lower() in (".mp4", ".mov", ".avi", ".mkv", ".webm") else ".mp4"
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    std_name = f"{_slugify(filename_prefix, 'video')}_{stamp}{safe_ext}"
    mime = str(getattr(uploaded_file, "type", "") or "video/mp4")
    return RecordedVideoFile(raw, name=std_name, mime_type=mime)


def _probe_clip_duration(clip: Any, duration_hint: float = 0.0) -> float:
    """Durée réelle (s) d'un plan en mémoire (mise en cache par nom + taille)."""
    cache: Dict[str, float] = st.session_state.setdefault("video_tab_duration_cache", {})
    sig = f"{getattr(clip, 'name', '')}_{getattr(clip, 'size', 0)}"
    if sig in cache:
        return cache[sig]
    try:
        with temporary_video_file(clip) as tmp_path:
            dur = float(probe_video_duration(tmp_path, duration_hint))
    except Exception:
        dur = float(duration_hint or 0.0)
    cache[sig] = dur
    return dur


def _trim_recorded_clip(
    clip: Any,
    start_sec: float,
    end_sec: float,
    duration_hint: float = 0.0,
) -> Optional[RecordedVideoFile]:
    """Rogne un plan sur [start_sec, end_sec] et renvoie un RecordedVideoFile .mp4."""
    with temporary_video_file(clip) as tmp_path:
        result = trim_video_file(tmp_path, start_sec, end_sec, duration_hint)
    base_name, _ = os.path.splitext(str(getattr(clip, "name", "plan") or "plan"))
    base_name = re.sub(r"_trim\d*$", "", base_name)
    trimmed = RecordedVideoFile(result["data"], name=f"{base_name}_trim{result['ext']}", mime_type=result["mime_type"])
    cache: Dict[str, float] = st.session_state.setdefault("video_tab_duration_cache", {})
    cache[f"{trimmed.name}_{trimmed.size}"] = float(result["duration_sec"])
    trimmed.trim_info = {k: v for k, v in result.items() if k != "data"}  # type: ignore[attr-defined]
    return trimmed


def _set_active_clip(clip: RecordedVideoFile) -> None:
    """Remplace le plan actif et réinitialise les analyses dépendantes."""
    st.session_state["video_tab_active_clip"] = clip
    st.session_state["video_tab_calib_analysis"] = None
    st.session_state["video_tab_load_result"] = None
    st.session_state["video_tab_auto_ran_for"] = None


def _render_trim_panel(active_clip: RecordedVideoFile) -> None:
    """Rognage temporel post-capture côté serveur (plans importés / caméra native)."""
    full_dur = _probe_clip_duration(active_clip)
    already_trimmed = bool(getattr(active_clip, "trim_info", None))
    title = "✂️ Rogner le plan (début / fin)" + (" • déjà rogné" if already_trimmed else "")
    with st.expander(title, expanded=False):
        if full_dur < 1.0:
            st.caption("Plan trop court ou durée illisible : rognage indisponible.")
            return
        sig = f"{active_clip.name}_{active_clip.size}"
        slider_key = f"video_tab_trim_range_{zlib.crc32(sig.encode('utf-8')):08x}"
        start_sel, end_sel = st.slider(
            "Sélection à conserver (secondes)",
            min_value=0.0,
            max_value=float(round(full_dur, 1)),
            value=(0.0, float(round(full_dur, 1))),
            step=0.1,
            key=slider_key,
            help="Supprimez la préparation de l'athlète ou l'attente du drop musical avant l'analyse 3D.",
        )
        span = max(0.0, end_sel - start_sel)
        st.caption(f"Conservé : {start_sel:.1f} s → {end_sel:.1f} s • {span:.1f} s sur {full_dur:.1f} s")
        try:
            st.video(active_clip, start_time=float(start_sel), end_time=float(end_sel))
        except Exception:
            st.video(active_clip)
        no_change = start_sel <= 0.05 and end_sel >= round(full_dur, 1) - 0.05
        if st.button(
            "Appliquer le rognage",
            key=f"btn_video_tab_apply_trim_{slider_key}",
            type="primary",
            use_container_width=True,
            disabled=no_change or span < 0.5,
        ):
            with st.spinner("Rognage du plan en cours..."):
                try:
                    trimmed = _trim_recorded_clip(active_clip, start_sel, end_sel, full_dur)
                except Exception as exc:
                    st.error(f"Rognage impossible : {exc}")
                    return
            if trimmed is not None:
                _set_active_clip(trimmed)
                st.toast(f"Plan rogné : {span:.1f} s conservées")
                st.rerun()


def _render_task_assistance_card(
    mode: str,
    figure_name: str = "",
    camera_view: str = "Profil",
    movement_type: str = "isometric",
) -> None:
    """Affiche l'aide contextuelle à la réalisation de la tâche selon le mode choisi."""
    if mode == "Calibration":
        guide = ANGLE_PROTOCOL_GUIDES.get(camera_view, ANGLE_PROTOCOL_GUIDES["Profil"])
        fig_display = html.escape(figure_name.strip() or "Figure à définir")
        exec_rule = (
            "<b>3 à 5 secondes</b> de tenue stricte et immobile en position cible."
            if movement_type == "isometric" else
            "<b>2 à 3 répétitions</b> propres, amplitude complète et tempo maîtrisé."
        )
        ico_target = lucide_icon("target", color="#FF5500", size=14)
        render_html(f"""
            <div class="cali-card-accent" style="padding: 11px 13px; margin: 0.45rem 0 0.7rem 0;">
                <div style="display:flex; justify-content:space-between; align-items:center; flex-wrap:wrap; gap:6px; margin-bottom:6px;">
                    <span style="display:inline-flex;align-items:center;gap:6px;font-size:0.82rem;font-weight:700;letter-spacing:0.05em;text-transform:uppercase;color:#F4F4F6;">
                        {ico_target} Aide protocole Calibration • {fig_display}
                    </span>
                    <span class="badge-gold">{html.escape(guide['title'])}</span>
                </div>
                <div style="font-size:0.8rem; color:#F4F4F6; line-height:1.45; margin-bottom:6px;">
                    <b>Position caméra :</b> {html.escape(guide['placement'])}
                    <span style="color:#8E8E98;">({html.escape(guide['focus'])})</span>
                </div>
                <div style="font-size:0.79rem; color:#F4F4F6; line-height:1.45; margin-bottom:8px;">
                    <b>Exécution attendue :</b> {exec_rule}
                </div>
                <div style="display:grid; grid-template-columns:repeat(auto-fit, minmax(150px, 1fr)); gap:6px;">
                    <div style="background:#0E0E10; border:1px solid #2A2A32; border-radius:4px; padding:6px 8px; font-size:0.74rem; color:#8E8E98;">
                        <b style="color:#F4F4F6; display:block;">1. Zoom 1.0x strict</b>
                        Capteur principal uniquement (pas de 0.5x).
                    </div>
                    <div style="background:#0E0E10; border:1px solid #2A2A32; border-radius:4px; padding:6px 8px; font-size:0.74rem; color:#8E8E98;">
                        <b style="color:#F4F4F6; display:block;">2. Distance 2,5–4 m</b>
                        Corps entier occupant 60 % à 80 % du cadre.
                    </div>
                    <div style="background:#0E0E10; border:1px solid #2A2A32; border-radius:4px; padding:6px 8px; font-size:0.74rem; color:#8E8E98;">
                        <b style="color:#F4F4F6; display:block;">3. 30/60 FPS & fixe</b>
                        Support stable hauteur bassin, sans contre-jour.
                    </div>
                </div>
            </div>
        """)
    else:
        ico_act = lucide_icon("activity", color="#FF5500", size=14)
        render_html(f"""
            <div class="cali-card-accent" style="padding: 11px 13px; margin: 0.45rem 0 0.7rem 0;">
                <div style="display:flex; justify-content:space-between; align-items:center; flex-wrap:wrap; gap:6px; margin-bottom:6px;">
                    <span style="display:inline-flex;align-items:center;gap:6px;font-size:0.82rem;font-weight:700;letter-spacing:0.05em;text-transform:uppercase;color:#F4F4F6;">
                        {ico_act} Aide Charge Automatique • Flux direct sans Studio
                    </span>
                    <span class="badge-lime">Analyse directe</span>
                </div>
                <div style="font-size:0.8rem; color:#8E8E98; line-height:1.45; margin-bottom:8px;">
                    Filmez directement votre série ici : dès la validation du plan, CaliPerf détecte la figure (1-NN),
                    calcule votre <b style="color:#F4F4F6;">TUT effectif / répétitions</b>, évalue la fatigue et
                    enregistre votre charge sans repasser par l'onglet Studio.
                </div>
                <div style="display:grid; grid-template-columns:repeat(auto-fit, minmax(150px, 1fr)); gap:6px;">
                    <div style="background:#0E0E10; border:1px solid #2A2A32; border-radius:4px; padding:6px 8px; font-size:0.74rem; color:#8E8E98;">
                        <b style="color:#F4F4F6; display:block;">1. Marge 1 s avant/après</b>
                        Laissez 1 s calme avant l'entrée et après la fin.
                    </div>
                    <div style="background:#0E0E10; border:1px solid #2A2A32; border-radius:4px; padding:6px 8px; font-size:0.74rem; color:#8E8E98;">
                        <b style="color:#F4F4F6; display:block;">2. Corps entier 60–80 %</b>
                        Zoom 1.0x, 2,5–4 m, tête aux pieds visibles.
                    </div>
                    <div style="background:#0E0E10; border:1px solid #2A2A32; border-radius:4px; padding:6px 8px; font-size:0.74rem; color:#8E8E98;">
                        <b style="color:#F4F4F6; display:block;">3. Angle calibré</b>
                        Filmez sous un angle proche de vos figures (Face, 3/4 ou Profil).
                    </div>
                </div>
            </div>
        """)


def _render_calibration_post_capture(
    clip: RecordedVideoFile,
    curr_u: Dict[str, Any],
    is_coach: bool,
    figure_name: str,
    camera_view: str,
    movement_type: str,
    df_base: Any,
) -> None:
    """Vérification QC Gate et enregistrement SQL direct d'un plan filmé en mode Calibration."""
    st.video(clip)

    clean_fig = str(figure_name or "").strip()
    if not clean_fig:
        st.warning("Indiquez d'abord le **nom de la figure** ci-dessus pour lancer la vérification QC Gate et l'enregistrement.")
        return

    clip_sig = f"{clip.name}_{clip.size}_{clean_fig}_{camera_view}_{movement_type}"
    pending = st.session_state.get("video_tab_calib_analysis")
    has_pending = bool(pending and pending.get("clip_sig") == clip_sig)

    btn_lbl = (
        f"Réanalyser le plan ({clean_fig} • {camera_view})"
        if has_pending else
        f"Analyser et vérifier la vidéo QC Gate ({clean_fig} • {camera_view})"
    )
    if st.button(
        btn_lbl,
        key="btn_video_tab_run_calib_qc",
        type="secondary" if has_pending else "primary",
        use_container_width=True,
    ):
        with st.spinner("Extraction 3D MediaPipe & contrôle qualité QC Gate en cours..."):
            try:
                from core.biomechanics_3d import extract_3d_kinematics_from_video
                from core.segmentation import segment_and_classify_video

                with temporary_video_file(clip) as temp_path:
                    kin_cal = extract_3d_kinematics_from_video(temp_path)
                seg_cal = segment_and_classify_video(kin_cal)
                means_cal, stds_cal = compute_active_feature_vectors(kin_cal, seg_cal["effort_window"])
                rom_data = build_calibrated_rom_bounds(kin_cal, seg_cal["effort_window"], movement_type)

                st.session_state["video_tab_calib_analysis"] = {
                    "clip_sig": clip_sig,
                    "kinematics": kin_cal,
                    "segmentation": seg_cal,
                    "means": [round(float(x), 1) for x in means_cal],
                    "stds": [round(float(x), 1) for x in stds_cal],
                    "rom": rom_data,
                }
                pending = st.session_state["video_tab_calib_analysis"]
                has_pending = True
            except Exception as err_cal:
                st.session_state["video_tab_calib_analysis"] = None
                has_pending = False
                st.error(f"Erreur d'analyse de calibration : {err_cal}")

    if not (has_pending and pending):
        return

    qc_report = evaluate_calibration_quality(
        kinematics=pending["kinematics"],
        segmentation=pending["segmentation"],
        camera_view=camera_view,
        exo_type=movement_type,
        exercise_name=clean_fig,
    )
    render_quality_diagnostic_card(qc_report)

    means_preview = pending.get("means", [])
    if len(means_preview) >= 6:
        st.caption(
            f"Angles 3D mesurés ({clean_fig} • {camera_view}) : "
            f"Coude {means_preview[2]:.1f}° • Épaule {means_preview[0]:.1f}° • "
            f"Hanche {means_preview[3]:.1f}° • Buste {means_preview[4]:.1f}°"
        )

    if not is_coach:
        st.info(
            "Diagnostic qualité terminé. L'enregistrement dans la bibliothèque de figures de référence "
            "est réservé au compte Coach."
        )
        st.download_button(
            "Télécharger ce plan standardisé",
            data=clip.getvalue(),
            file_name=clip.name,
            mime=clip.type,
            use_container_width=True,
            key="btn_dl_athlete_calib_clip",
        )
        return

    confirm_key = re.sub(r"[^a-zA-Z0-9_]+", "_", f"chk_vid_qc_{clip_sig}")
    clicked_save, qc_confirmed = render_qc_save_gate(
        report=qc_report,
        save_button_key="btn_video_tab_save_calib",
        confirm_checkbox_key=confirm_key,
        button_label=f"Enregistrer la figure « {clean_fig} » ({camera_view})",
    )

    if clicked_save:
        existing_figs = (
            [str(x).strip().lower() for x in df_base["exercise"].unique()]
            if not df_base.empty and "exercise" in df_base.columns else []
        )
        if clean_fig.lower() not in existing_figs:
            ok_create, msg_create = create_figure_slots(
                clean_fig,
                exo_type=movement_type,
                user=curr_u,
                is_shared=False,
            )
            if not ok_create:
                st.error(msg_create)
                return

        sub_match = (
            df_base[df_base["exercise"].str.lower() == clean_fig.lower()]
            if not df_base.empty and "exercise" in df_base.columns else None
        )
        is_shared_cur = bool(sub_match["is_shared"].iloc[0]) if (sub_match is not None and not sub_match.empty) else False

        ok_save, msg_save = save_calibrated_slot(
            exercise_name=clean_fig,
            camera_view=camera_view,
            exo_type=movement_type,
            mean_features=pending["means"],
            std_features=pending["stds"],
            rom_bounds=pending.get("rom"),
            user=curr_u,
            is_shared=is_shared_cur,
            quality_report=qc_report,
            qc_confirmed_warning=qc_confirmed,
        )
        if ok_save:
            st.session_state["last_calib_preview"] = {
                "exercise": clean_fig,
                "camera_view": camera_view,
                "means": pending["means"],
                "stds": pending["stds"],
                "rom": pending.get("rom"),
                "quality_score": qc_report.global_score,
            }
            st.session_state["video_tab_calib_analysis"] = None
            st.session_state["video_tab_active_clip"] = None
            st.toast(f"{clean_fig} ({camera_view}) enregistré dans la bibliothèque 3D.")
            time.sleep(0.2)
            st.rerun()
        else:
            st.error(msg_save)


def _run_direct_load_analysis(
    clip: RecordedVideoFile,
    forced_opt: tuple,
    custom_tol: float,
    curr_u: Dict[str, Any],
) -> Optional[Dict[str, Any]]:
    """Exécute le pipeline biomécanique 3D complet sur le plan filmé dans l'onglet Vidéo."""
    from core.rep_counter import analyze_single_video_pipeline

    forced_key = None if forced_opt[0] == "auto" else forced_opt[0]
    with temporary_video_file(clip) as temp_path:
        res = analyze_single_video_pipeline(
            temp_path,
            forced_exercise=forced_key,
            custom_tolerance=float(custom_tol),
            user=curr_u,
        )
    res["filename"] = clip.name
    st.session_state["video_tab_load_result"] = {
        "clip_name": clip.name,
        "clip_size": clip.size,
        "result": res,
        "detected_exo": "À sélectionner" if res.get("exercise_key") is None else res["exercise_display"],
        "exo_type": res.get("type", "isometric"),
        "tut": float(res.get("tut", 0.0) or 0.0),
        "reps": int(res.get("reps", 0) or 0),
        "rpe": 7.5,
        "added_load_kg": 0.0,
        "_recalc_exo": "À sélectionner" if res.get("exercise_key") is None else res["exercise_display"],
        "_recalc_tol": float(custom_tol),
    }
    st.session_state[f"vid_val_exo_sel_{clip.name}"] = st.session_state["video_tab_load_result"]["detected_exo"]
    st.session_state.biomech_results[clip.name] = res
    st.session_state.processed_videos.add(clip.name)
    return st.session_state["video_tab_load_result"]


def _render_autoload_post_capture(
    clip: RecordedVideoFile,
    curr_u: Dict[str, Any],
    u_id: int,
    u_role: str,
    active_profile: Dict[str, Any],
    selectable: List[Dict[str, Any]],
    profile_map: Dict[int, Dict[str, Any]],
    forced_opt: tuple,
    custom_tol: float,
    auto_run: bool,
) -> None:
    """Analyse 3D directe et formulaire SQL de charge automatique dans l'onglet Vidéo."""
    state_entry = st.session_state.get("video_tab_load_result")
    matches_clip = bool(
        state_entry
        and state_entry.get("clip_name") == clip.name
        and state_entry.get("clip_size") == clip.size
    )

    # Déclenchement automatique dès la fin de capture (zéro passage par l'onglet Studio)
    if auto_run and not matches_clip and st.session_state.get("video_tab_auto_ran_for") != clip.name:
        st.session_state["video_tab_auto_ran_for"] = clip.name
        with st.spinner("Analyse biomécanique 3D et calcul de charge automatique en cours..."):
            try:
                state_entry = _run_direct_load_analysis(clip, forced_opt, custom_tol, curr_u)
                matches_clip = True
                res_auto = state_entry["result"]
                toast_lbl = "Non reconnu" if res_auto.get("exercise_key") is None else res_auto["exercise_display"]
                st.toast(f"{toast_lbl} : {state_entry['tut']:.2f} s | {state_entry['reps']} reps")
            except Exception as err_auto:
                st.error(f"Erreur lors de l'analyse automatique : {err_auto}")

    c_run, c_studio = st.columns([2.2, 1.0])
    with c_run:
        run_lbl = "Relancer l'analyse 3D" if matches_clip else "Lancer l'analyse & charge automatique"
        if st.button(
            run_lbl,
            key=f"btn_video_tab_run_load_{clip.name}",
            type="secondary" if matches_clip else "primary",
            use_container_width=True,
        ):
            with st.spinner("Analyse biomécanique 3D en cours..."):
                try:
                    state_entry = _run_direct_load_analysis(clip, forced_opt, custom_tol, curr_u)
                    matches_clip = True
                    res_man = state_entry["result"]
                    toast_lbl = "Non reconnu" if res_man.get("exercise_key") is None else res_man["exercise_display"]
                    st.toast(f"{toast_lbl} : {state_entry['tut']:.2f} s | {state_entry['reps']} reps")
                    time.sleep(0.15)
                    st.rerun()
                except Exception as err_run:
                    st.error(f"Erreur lors de l'analyse vidéo : {err_run}")
    with c_studio:
        if st.button("Ouvrir dans Studio", key=f"btn_send_to_studio_{clip.name}", use_container_width=True):
            existing = list(st.session_state.get("active_uploaded_files") or [])
            if not any(getattr(f, "name", None) == clip.name for f in existing):
                existing.insert(0, clip)
            st.session_state.active_uploaded_files = existing[:10]
            st.session_state.active_video_idx = 0
            st.session_state["active_tab"] = "🎥 Studio"
            st.rerun()

    st.video(clip)

    bio_cur = state_entry["result"] if (matches_clip and state_entry) else {}
    if bio_cur:
        det_exo = bio_cur.get("exercise_display") or "Non reconnu"
        det_type_lbl = "Isométrique" if bio_cur.get("type") == "isometric" else "Dynamique"
        det_tut = float(bio_cur.get("tut", 0.0) or 0.0)
        det_reps = int(bio_cur.get("reps", 0) or 0)
        det_drift = str(bio_cur.get("drift", "Stable"))

        render_html(f"""
            <div class="cali-card" style="padding: 12px 14px; margin-bottom: 0.75rem;">
                <div style="display:flex; justify-content:space-between; align-items:center; flex-wrap:wrap; gap:6px; margin-bottom:8px;">
                    <span style="font-size:0.9rem; font-weight:600; letter-spacing:0.04em; text-transform:uppercase; color:#F4F4F6;">{html.escape(det_exo)}</span>
                    <span class="badge-cyan">{det_type_lbl}</span>
                </div>
                <div style="display:grid; grid-template-columns:repeat(3,1fr); gap:8px; text-align:center;">
                    <div style="background:#0E0E10; border:1px solid #2A2A32; border-radius:4px; padding:7px 4px;">
                        <div style="font-size:0.62rem; color:#8E8E98; font-weight:600; letter-spacing:0.05em; text-transform:uppercase;">{"TUT effectif" if u_role == "coach" else "Temps"}</div>
                        <div class="cali-tabular" style="font-size:1.12rem; font-weight:700; color:#FF5500; font-family:'JetBrains Mono',monospace;">{det_tut:.2f} s</div>
                    </div>
                    <div style="background:#0E0E10; border:1px solid #2A2A32; border-radius:4px; padding:7px 4px;">
                        <div style="font-size:0.62rem; color:#8E8E98; font-weight:600; letter-spacing:0.05em; text-transform:uppercase;">Répétitions</div>
                        <div class="cali-tabular" style="font-size:1.12rem; font-weight:700; color:#F4F4F6; font-family:'JetBrains Mono',monospace;">{det_reps}</div>
                    </div>
                    <div style="background:#0E0E10; border:1px solid #2A2A32; border-radius:4px; padding:7px 4px;">
                        <div style="font-size:0.62rem; color:#8E8E98; font-weight:600; letter-spacing:0.05em; text-transform:uppercase;">Observation</div>
                        <div style="font-size:0.74rem; font-weight:600; color:#F4F4F6; line-height:1.25;">{html.escape(det_drift)}</div>
                    </div>
                </div>
            </div>
        """)
        if u_role == "coach":
            _render_intra_set_fatigue_panel(bio_cur, clip.name)

    # Formulaire direct de validation & enregistrement SQL (sans passer par Studio)
    if not matches_clip or not state_entry:
        state_entry = {
            "clip_name": clip.name,
            "clip_size": clip.size,
            "result": {},
            "detected_exo": forced_opt[0] if forced_opt[0] != "auto" else "À sélectionner",
            "exo_type": "isometric",
            "tut": 0.0,
            "reps": 0,
            "rpe": 7.5,
            "added_load_kg": 0.0,
        }

    exo_choices = _get_dynamic_exercise_choices(curr_u)
    valid_exo_names = [label for key, label in exo_choices if key != "auto"]
    selector_options = ["À sélectionner"] + valid_exo_names + ["Autre (saisie libre)"]

    raw_detected = state_entry.get("detected_exo") or "À sélectionner"
    if raw_detected == "Non reconnu":
        raw_detected = "À sélectionner"

    sel_key = f"vid_val_exo_sel_{clip.name}"
    if sel_key not in st.session_state:
        st.session_state[sel_key] = raw_detected if raw_detected in selector_options else "Autre (saisie libre)"

    st.markdown("##### Enregistrement direct de la charge")
    chosen_sel_exo = st.selectbox("Exercice :", options=selector_options, key=sel_key)
    if chosen_sel_exo == "Autre (saisie libre)":
        default_free = raw_detected if raw_detected not in ("À sélectionner", "Non reconnu") and raw_detected not in valid_exo_names else ""
        val_exo = st.text_input("Nom du mouvement :", value=default_free, key=f"vid_val_exo_free_{clip.name}").strip()
    else:
        val_exo = chosen_sel_exo

    # Recalcul ciblé à la volée si l'utilisateur change d'exercice après analyse
    if (
        bio_cur
        and bio_cur.get("kinematics") is not None
        and bio_cur.get("segmentation") is not None
        and chosen_sel_exo not in ("À sélectionner", "Autre (saisie libre)")
        and (state_entry.get("_recalc_exo") != chosen_sel_exo or state_entry.get("_recalc_tol") != float(custom_tol))
    ):
        from core.rep_counter import reevaluate_for_exercise
        re_res = reevaluate_for_exercise(
            bio_cur["kinematics"],
            bio_cur["segmentation"],
            chosen_sel_exo,
            custom_tolerance=float(custom_tol),
            user=curr_u,
        )
        if re_res is not None:
            state_entry["tut"] = float(re_res["tut"])
            state_entry["reps"] = int(re_res["reps"])
            state_entry["exo_type"] = re_res["type"]
            state_entry["detected_exo"] = re_res["exercise_display"]
            bio_cur.update({
                k: re_res[k]
                for k in ("exercise_key", "exercise_display", "type", "tut", "reps", "drift", "evaluation", "identification", "fatigue", "status")
            })
        state_entry["_recalc_exo"] = chosen_sel_exo
        state_entry["_recalc_tol"] = float(custom_tol)
        state_entry.pop("_lest_ctx", None)

    opt_ids = [int(p["id"]) for p in selectable]
    default_aid = int(active_profile["id"]) if int(active_profile["id"]) in opt_ids else opt_ids[0]
    prefill_exo = "" if val_exo == "À sélectionner" else str(val_exo)
    lest_ctx_key = (default_aid, prefill_exo.strip().lower())
    if state_entry.get("_lest_ctx") != lest_ctx_key:
        state_entry["added_load_kg"] = _get_last_added_load_for_exercise(curr_u, default_aid, prefill_exo)
        state_entry["_lest_ctx"] = lest_ctx_key

    fat_cur = bio_cur.get("fatigue") or {}

    with st.form(key=f"video_direct_load_form_{clip.name}"):
        c_ath1, c_tp2 = st.columns([1.4, 1.0])
        with c_ath1:
            sel_aid = st.selectbox(
                "Athlète :",
                options=opt_ids,
                index=opt_ids.index(default_aid) if default_aid in opt_ids else 0,
                format_func=lambda pid: profile_map[pid]["full_name"],
            )
            target_ath_obj = profile_map[int(sel_aid)]
        with c_tp2:
            cur_tp = str(bio_cur.get("type", state_entry.get("exo_type", "isometric")))
            val_type = st.selectbox(
                "Type :",
                ["isometric", "dynamic"],
                index=1 if cur_tp == "dynamic" else 0,
                format_func=lambda x: "Isométrique" if x == "isometric" else "Dynamique",
            )

        recalc_sig = f"{state_entry.get('_recalc_exo', 'init')}_{state_entry.get('_recalc_tol', '12')}"
        c_num1, c_num2, c_num3 = st.columns(3)
        with c_num1:
            val_tut = st.number_input(
                "TUT effectif (s) :" if u_role == "coach" else "Temps sous tension (s) :",
                min_value=0.0,
                max_value=3600.0,
                value=round(float(state_entry.get("tut", 0.0)), 2),
                step=0.5,
                key=f"vid_tut_{clip.name}_{recalc_sig}",
            )
        with c_num2:
            val_reps = st.number_input(
                "Répétitions :",
                min_value=0,
                max_value=200,
                value=int(state_entry.get("reps", 0)),
                step=1,
                key=f"vid_reps_{clip.name}_{recalc_sig}",
            )
        with c_num3:
            val_lest = st.number_input(
                "Lest (kg) :",
                min_value=0.0,
                max_value=200.0,
                value=float(state_entry.get("added_load_kg", 0.0)),
                step=1.25,
            )

        bw_ref = float(target_ath_obj.get("bodyweight_kg", 70.0) or 70.0)
        rpe_lbl = f"RPE (1–10) • Poids {bw_ref:.0f} kg :" if u_role == "coach" else "RPE (1–10) :"
        rpe_score = st.slider(rpe_lbl, min_value=1.0, max_value=10.0, value=float(state_entry.get("rpe", 7.5)), step=0.5)

        preview_bundle = compute_set_load_bundle(
            exercise=val_exo,
            exo_type=val_type,
            tut_effective_sec=val_tut,
            reps=val_reps,
            added_load_kg=val_lest,
            bodyweight_kg=bw_ref,
            rpe=rpe_score,
        )

        pondered_badge = (
            f'<span>Volume pondéré : <b class="cali-tabular" style="color:#F4F4F6;font-family:\'JetBrains Mono\',monospace;">{preview_bundle["external_load_au"]:.1f}</b></span>'
            if (u_role == "coach" and float(val_lest or 0.0) > 0.0) else ""
        )
        srpe_span = (
            f'<span>Charge sRPE : <b class="cali-tabular" style="color:#FF5500;font-family:\'JetBrains Mono\',monospace;">{preview_bundle["srpe_load"]:.1f}</b></span>'
            if u_role == "coach" else
            f'<span>RPE : <b class="cali-tabular" style="color:#FF5500;font-family:\'JetBrains Mono\',monospace;">{rpe_score:.1f}/10</b></span>'
        )
        render_html(f"""
            <div style="background:#0E0E10;border:1px solid #2A2A32;border-radius:5px;padding:8px 10px;margin:4px 0 8px 0;font-size:0.78rem;display:flex;justify-content:space-between;flex-wrap:wrap;gap:6px;color:#8E8E98;">
                <span>{"TUT" if u_role == "coach" else "Temps"} : <b class="cali-tabular" style="color:#F4F4F6;font-family:'JetBrains Mono',monospace;">{val_tut:.1f} s</b></span>
                {pondered_badge}
                {srpe_span}
            </div>
        """)

        c_sup, c_jnt = st.columns(2)
        with c_sup:
            v_support = st.selectbox(
                "Support :",
                ["sol", "parallettes", "anneaux", "barre"],
                format_func=lambda s: {"sol": "Sol", "parallettes": "Parallettes", "anneaux": "Anneaux", "barre": "Barre"}.get(s, s),
                key=f"vid_direct_support_{clip.name}",
            )
        with c_jnt:
            v_joint = st.selectbox(
                "Alerte articulaire :",
                ["aucun", "poignet", "épaule", "coude"],
                format_func=lambda j: {"aucun": "Aucune gêne", "poignet": "Poignet", "épaule": "Épaule", "coude": "Coude"}.get(j, j),
                key=f"vid_direct_joint_{clip.name}",
            )

        coach_notes = st.text_input("Notes / Consignes :", placeholder="Ex: Capture directe, bon alignement")
        if st.form_submit_button("Enregistrer la séance", type="primary", use_container_width=True):
            if not val_exo or val_exo == "À sélectionner":
                st.warning("Veuillez sélectionner un exercice avant d'enregistrer la séance.")
            elif val_tut <= 0 and val_reps <= 0:
                st.warning("Indiquez un temps sous tension > 0 s ou au moins 1 répétition.")
            else:
                state_entry["detected_exo"] = val_exo
                state_entry["tut"] = float(val_tut)
                state_entry["reps"] = int(val_reps)
                state_entry["added_load_kg"] = float(val_lest)
                state_entry["rpe"] = float(rpe_score)

                saved_bundle = _save_studio_set_with_feedback(
                    curr_u=curr_u,
                    u_id=u_id,
                    u_role=u_role,
                    target_ath_obj=target_ath_obj,
                    exercise=val_exo,
                    exo_type=val_type,
                    reps=int(val_reps),
                    tut_sec=float(val_tut),
                    added_load_kg=float(val_lest),
                    rpe=float(rpe_score),
                    fatigue_drift_deg=fat_cur.get("fatigue_drift_deg"),
                    velocity_loss_pct=fat_cur.get("velocity_loss_pct"),
                    support=v_support,
                    joint_feedback=v_joint,
                    notes=coach_notes or f"Capture directe: {clip.name}",
                )
                st.toast(f"Séance enregistrée : {target_ath_obj['full_name']} • Charge {saved_bundle['srpe_load']}")
                time.sleep(0.2)
                st.rerun()


def render_tab_video() -> None:
    """Rend le 6e onglet Vidéo : capture directe + protocole Calibration ou Charge automatique."""
    curr_u = st.session_state.get("current_user")
    if not curr_u:
        st.warning("Connectez-vous pour accéder à la capture vidéo directe.")
        return

    u_id = int(curr_u["id"])
    u_role = normalize_role(curr_u.get("role", "athlete"))
    is_coach = (u_role == "coach")
    active_profile = st.session_state.get("active_athlete_profile") or curr_u

    # En-tête mat
    col_hdr, col_tuto = st.columns([2.5, 1.3])
    with col_hdr:
        ico_cam = lucide_icon("camera", color="#FF5500", size=16)
        render_html(f"""
            <div style="margin-bottom: 0.35rem;">
                <h3 style="display:flex;align-items:center;gap:8px;margin:0; font-size:1.05rem; font-weight:600; letter-spacing:0.06em; text-transform:uppercase; color:#F4F4F6;">
                    {ico_cam} Capture Vidéo Directe
                </h3>
                <p style="margin:3px 0 0 0; font-size:0.82rem; color:#8E8E98; line-height:1.4;">
                    Filmez directement vos plans dans CaliPerf avec protocole guidé pour la calibration ou la charge automatique.
                </p>
            </div>
        """)
    with col_tuto:
        render_tutorial_button(key="btn_tuto_video_tab_header")

    # ==========================================================================
    # ÉTAPE 1 : CHOIX DE L'UTILITÉ (CALIBRATION vs CHARGE AUTOMATIQUE)
    # ==========================================================================
    purpose_mode = st.radio(
        "Utilité du plan filmé :",
        options=["Charge automatique", "Calibration"],
        horizontal=True,
        key="video_tab_purpose_mode",
    )

    # Initialisation des variables de contexte
    df_base = load_baselines_table(user=curr_u)
    calib_figure_name = ""
    calib_camera_view = "Profil"
    calib_movement_type = "isometric"
    selectable = [curr_u]
    profile_map = {u_id: curr_u}
    forced_opt = ("auto", "Détection automatique")
    cfg_3d = get_pipeline_3d_config()
    custom_tol = float(cfg_3d.get("isometric_tolerance_deg", 12.0))
    auto_run_load = True

    if purpose_mode == "Calibration":
        distinct_figures = (
            [str(x).strip() for x in df_base["exercise"].unique() if str(x).strip()]
            if not df_base.empty and "exercise" in df_base.columns else []
        )

        with st.container(border=True):
            render_html(
                '<div style="font-size:0.74rem;font-weight:700;letter-spacing:0.06em;text-transform:uppercase;color:#FF5500;margin-bottom:6px;">'
                'Protocole de calibration standardisé'
                '</div>'
            )
            fig_options = distinct_figures + ["+ Nouvelle figure..."]
            c_fig, c_ang = st.columns([1.45, 1.0])
            with c_fig:
                chosen_fig_opt = st.selectbox(
                    "Nom de la figure :",
                    options=fig_options,
                    key="video_calib_figure_select",
                )
                if chosen_fig_opt == "+ Nouvelle figure...":
                    calib_figure_name = st.text_input(
                        "Saisir le nom de la nouvelle figure :",
                        placeholder="ex: Full Planche, Maltese, Front Lever, Tractions...",
                        key="video_calib_new_figure_name",
                    ).strip()
                    new_type_lbl = st.radio(
                        "Type de mouvement :",
                        ["Isométrique", "Dynamique"],
                        horizontal=True,
                        key="video_calib_new_figure_type",
                    )
                    calib_movement_type = "isometric" if new_type_lbl == "Isométrique" else "dynamic"
                    sub_fig_df = None
                else:
                    calib_figure_name = chosen_fig_opt
                    sub_fig_df = df_base[df_base["exercise"] == calib_figure_name]
                    calib_movement_type = (
                        str(sub_fig_df["type"].iloc[0])
                        if not sub_fig_df.empty else "isometric"
                    )

            with c_ang:
                def _fmt_cam_view(view_name: str) -> str:
                    if sub_fig_df is not None and not sub_fig_df.empty:
                        match = sub_fig_df[sub_fig_df["camera_view"] == view_name]
                        if not match.empty and match.iloc[0]["status"] == "calibrated":
                            return f"{view_name} (Enregistré)"
                        return f"{view_name} (À faire)"
                    return view_name

                calib_camera_view = st.selectbox(
                    "Angle de prise de vue :",
                    options=VALID_CAMERA_VIEWS,
                    format_func=_fmt_cam_view,
                    key="video_calib_camera_view",
                )

            # Pilules d'avancement des 3 angles (Face / 3/4 / Profil) pour cette figure
            if sub_fig_df is not None and not sub_fig_df.empty:
                pills_html = []
                for v_name in VALID_CAMERA_VIEWS:
                    v_row = sub_fig_df[sub_fig_df["camera_view"] == v_name]
                    is_cal = not v_row.empty and v_row.iloc[0]["status"] == "calibrated"
                    q_val = v_row.iloc[0]["quality_score"] if not v_row.empty else None
                    q_txt = f" ({int(q_val)}/100)" if (is_cal and q_val is not None and not np.isnan(q_val)) else ""
                    cls = "badge-lime cali-tabular" if is_cal else ("badge-gold" if v_name == calib_camera_view else "badge-amber")
                    st_lbl = "Prêt" if is_cal else ("Cible" if v_name == calib_camera_view else "À faire")
                    pills_html.append(f'<span class="{cls}">{v_name} • {st_lbl}{q_txt}</span>')
                render_html(f"<div style='display:flex;gap:6px;flex-wrap:wrap;margin-top:4px;'>{''.join(pills_html)}</div>")

        _render_task_assistance_card(
            mode="Calibration",
            figure_name=calib_figure_name,
            camera_view=calib_camera_view,
            movement_type=calib_movement_type,
        )

        guide_meta = ANGLE_PROTOCOL_GUIDES.get(calib_camera_view, ANGLE_PROTOCOL_GUIDES["Profil"])
        cam_args = {
            "mode": "calibration",
            "protocol_badge": f"CALIBRATION • {calib_figure_name or 'FIGURE'} • {calib_camera_view.upper()}",
            "target_hint": "Tenue stricte 3–5 s" if calib_movement_type == "isometric" else "2–3 répétitions propres",
            "reticle_label": guide_meta["reticle"],
            "hud_left": f"Zoom 1.0x • 2,5–4 m • {calib_camera_view}",
            "hud_right": "30/60 FPS • Protocole QC Gate",
            "filename_prefix": f"calib_{_slugify(calib_figure_name, 'figure')}_{_slugify(calib_camera_view, 'angle')}",
        }
    else:
        # Mode Charge automatique : sélecteur d'athlète + bannière PR + options d'analyse
        if is_coach:
            profile_map = st.session_state.get("selectable_profiles_map")
            opt_ids_top = st.session_state.get("selectable_profile_ids")
            if not profile_map or not opt_ids_top:
                coach_athletes = get_coach_athletes(u_id)
                selectable = [curr_u] + coach_athletes
                profile_map = {int(p["id"]): p for p in selectable}
                opt_ids_top = [int(p["id"]) for p in selectable]
            else:
                selectable = [profile_map[pid] for pid in opt_ids_top]

            def _on_video_ath_change() -> None:
                chosen = st.session_state.get("video_athlete_select")
                if chosen is not None:
                    set_active_athlete_in_session(int(chosen), sync_widgets=True)

            cur_aid = int(
                st.session_state.get("selected_athlete_id")
                or st.session_state.get("active_athlete_id")
                or u_id
            )
            if cur_aid not in profile_map:
                cur_aid = u_id
            st.session_state["video_athlete_select"] = cur_aid

            sel_top_id = st.selectbox(
                "Athlète suivi :",
                options=opt_ids_top,
                format_func=lambda pid: (
                    f"Moi-même ({profile_map[pid]['full_name']})"
                    if pid == u_id else
                    f"{profile_map[pid]['full_name']} ({profile_map[pid]['bodyweight_kg']:.0f} kg)"
                ),
                key="video_athlete_select",
                on_change=_on_video_ath_change,
            )
            active_profile = profile_map[int(sel_top_id)]
            st.session_state["active_athlete_profile"] = active_profile

        _render_post_save_feedback_banner()
        _render_task_assistance_card(mode="Charge automatique")

        exo_choices = _get_dynamic_exercise_choices(curr_u)
        c_opt1, c_opt2 = st.columns([1.25, 1.15])
        with c_opt1:
            forced_opt = st.selectbox(
                "Exercice (auto ou choisi) :",
                exo_choices,
                format_func=lambda x: x[1],
                key="video_tab_forced_exo",
            )
        with c_opt2:
            custom_tol = st.slider(
                "Tolérance de détection (°) :",
                min_value=6.0,
                max_value=25.0,
                value=float(cfg_3d.get("isometric_tolerance_deg", 12.0)),
                step=1.0,
                key="video_tab_tol_slider",
            )
        auto_run_load = st.checkbox(
            "Lancer automatiquement l'analyse 3D et le calcul de charge dès la fin du film",
            value=True,
            key="video_tab_auto_analyze_chk",
        )

        ath_slug = _slugify(active_profile.get("full_name", "athlete"), "athlete")
        exo_hint = forced_opt[1] if forced_opt[0] != "auto" else "Détection auto 1-NN"
        cam_args = {
            "mode": "auto_load",
            "protocol_badge": f"CHARGE AUTO • {active_profile.get('full_name', 'Athlète')}",
            "target_hint": f"{exo_hint} • Flux direct",
            "reticle_label": "ZONE CORPS 60–80%",
            "hud_left": "Zoom 1.0x • 2,5–4 m • Marge 1 s",
            "hud_right": "Analyse 3D directe sans Studio",
            "filename_prefix": f"serie_{ath_slug}",
        }

    # ==========================================================================
    # ÉTAPE 2 : FILMER DIRECTEMENT DANS L'APPLICATION (CAMÉRA INTÉGRÉE)
    # ==========================================================================
    captured_payload = _CAMERA_RECORDER_COMPONENT(
        key="caliperf_direct_camera_recorder",
        default=None,
        **cam_args,
    )

    if isinstance(captured_payload, dict):
        clip_id = str(captured_payload.get("clip_id") or "")
        if clip_id and clip_id != st.session_state.get("video_tab_last_clip_id"):
            decoded_clip = _decode_component_clip(captured_payload)
            if decoded_clip is not None:
                st.session_state["video_tab_last_clip_id"] = clip_id
                final_clip = decoded_clip
                if bool(captured_payload.get("trim_applied")):
                    try:
                        t_start = float(captured_payload.get("trim_start_sec") or 0.0)
                        t_end = float(captured_payload.get("trim_end_sec") or 0.0)
                        dur_hint = float(captured_payload.get("duration_sec") or 0.0)
                        with st.spinner(f"Rognage du plan ({t_start:.1f} s → {t_end:.1f} s)..."):
                            trimmed = _trim_recorded_clip(decoded_clip, t_start, t_end, dur_hint)
                        if trimmed is not None:
                            final_clip = trimmed
                    except Exception as exc:
                        st.warning(f"Rognage impossible ({exc}) : le plan complet est conservé.")
                _set_active_clip(final_clip)
                st.toast(f"Plan capturé : {final_clip.name} ({final_clip.size / (1024 * 1024):.2f} Mo)")

    with st.expander("Alternative : caméra smartphone native / fichier volumineux", expanded=False):
        fallback_upload = st.file_uploader(
            "Filmer ou sélectionner un plan vidéo (.mp4, .mov, .avi, .webm)",
            type=["mp4", "mov", "avi", "webm"],
            key="video_tab_fallback_uploader",
        )
        if fallback_upload is not None:
            fb_sig = f"{getattr(fallback_upload, 'name', '')}_{getattr(fallback_upload, 'size', 0)}"
            if fb_sig != st.session_state.get("video_tab_last_fb_sig"):
                wrapped = _wrap_uploaded_fallback(fallback_upload, cam_args["filename_prefix"])
                if wrapped is not None:
                    st.session_state["video_tab_last_fb_sig"] = fb_sig
                    _set_active_clip(wrapped)
                    st.toast(f"Plan chargé : {wrapped.name}")

    # ==========================================================================
    # ÉTAPE 3 : TRAITEMENT DIRECT DU PLAN FILMÉ
    # ==========================================================================
    active_clip: Optional[RecordedVideoFile] = st.session_state.get("video_tab_active_clip")
    if active_clip is None:
        return

    trim_info = getattr(active_clip, "trim_info", None) or {}
    trim_badge = (
        f" • ✂️ {float(trim_info.get('start_sec', 0.0)):.1f}–{float(trim_info.get('end_sec', 0.0)):.1f} s"
        if trim_info else ""
    )
    c_info, c_clr = st.columns([2.6, 1.0])
    with c_info:
        size_mb = active_clip.size / (1024.0 * 1024.0)
        render_html(f"""
            <div class="cali-card" style="padding:8px 12px; margin:0.4rem 0 0.55rem 0; display:flex; justify-content:space-between; align-items:center; flex-wrap:wrap; gap:6px;">
                <span style="font-size:0.8rem; font-weight:600; color:#F4F4F6;">
                    Plan actif : <span style="font-family:'JetBrains Mono',monospace; color:#FF5500;">{html.escape(active_clip.name)}</span>
                </span>
                <span class="badge-cyan cali-tabular">{size_mb:.2f} Mo • {html.escape(purpose_mode)}{html.escape(trim_badge)}</span>
            </div>
        """)
    with c_clr:
        if st.button("Effacer le plan", key="btn_video_tab_clear_clip", use_container_width=True):
            st.session_state["video_tab_active_clip"] = None
            st.session_state["video_tab_calib_analysis"] = None
            st.session_state["video_tab_load_result"] = None
            st.session_state["video_tab_auto_ran_for"] = None
            st.rerun()

    _render_trim_panel(active_clip)

    if purpose_mode == "Calibration":
        _render_calibration_post_capture(
            clip=active_clip,
            curr_u=curr_u,
            is_coach=is_coach,
            figure_name=calib_figure_name,
            camera_view=calib_camera_view,
            movement_type=calib_movement_type,
            df_base=df_base,
        )
    else:
        _render_autoload_post_capture(
            clip=active_clip,
            curr_u=curr_u,
            u_id=u_id,
            u_role=u_role,
            active_profile=active_profile,
            selectable=selectable,
            profile_map=profile_map,
            forced_opt=forced_opt,
            custom_tol=custom_tol,
            auto_run=auto_run_load,
        )
