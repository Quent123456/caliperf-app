"""
ui/manual_logger.py - Mode Chronomètre & Carnet Terrain (sans vidéo).
Composant tactile haute performance pour saisie directe sur smartphone en salle :
- Gros boutons tactiles adaptés au pouce (min-height: 48px)
- Chronomètre digital 60fps temps réel
- Prise en compte automatique des règles de charge (Handstand vs Planche)
- Contexte d'entraînement enrichi (support, RPE CR-10, alerte articulaire)
- Structure de données unifiée avec les séances vidéo en base SQL.
"""

import html
import time
from typing import Any, Dict, List, Optional
import streamlit as st
import streamlit.components.v1 as components

from core.auth import normalize_role
from core.database import (
    create_training_log,
    get_training_logs_for_athlete,
)
from core.load_quantification import compute_set_load_bundle
from ui.theme import lucide_icon, render_html


_QUICK_EXERCISES = [
    "Full Planche",
    "Straddle Planche",
    "Front Lever",
    "Handstand",
    "Dips",
    "Tractions",
    "Pompes",
    "Maltese",
]

_SUPPORT_OPTIONS = [
    ("sol", "Sol"),
    ("parallettes", "Parallettes"),
    ("anneaux", "Anneaux"),
    ("barre", "Barre"),
]

_JOINT_OPTIONS = [
    ("aucun", "Aucune gêne"),
    ("poignet", "Poignet"),
    ("épaule", "Épaule"),
    ("coude", "Coude"),
]


def render_field_stopwatch_and_logger(
    athlete_user: Dict[str, Any],
    viewer_user: Dict[str, Any],
) -> None:
    """Rend le module Chrono Terrain tactile pour saisie rapide de séance."""
    if not athlete_user or not viewer_user:
        return

    aid = int(athlete_user["id"])
    u_id = int(viewer_user["id"])
    u_role = normalize_role(viewer_user.get("role", "athlete"))
    coach_ref = u_id if u_role == "coach" else athlete_user.get("coach_id")
    bw_ref = float(athlete_user.get("bodyweight_kg", 70.0) or 70.0)
    ath_name = str(athlete_user.get("full_name") or athlete_user.get("username", "Athlète"))

    # Initialisation de l'état du chronomètre
    sw_state = st.session_state.setdefault("_field_stopwatch", {
        "tst_val": 0.0,
        "running": False,
        "start_time": 0.0,
        "last_saved": None,
    })

    # ==========================================================================
    # CHRONOMÈTRE TACTILE DIRECT
    # ==========================================================================
    if sw_state["running"]:
        elapsed_now = max(0.0, float(sw_state["tst_val"]) + (time.time() - float(sw_state["start_time"])))
        components.html(f"""
        <!DOCTYPE html>
        <html>
        <head>
        <link href="https://fonts.googleapis.com/css2?family=Inter:wght@600&family=JetBrains+Mono:wght@700&display=swap" rel="stylesheet">
        <style>
            html, body {{ margin: 0; padding: 0; background: transparent; font-family: 'Inter', sans-serif; overflow: hidden; }}
            .wrap {{ text-align: center; padding: 4px 0; }}
            .sub {{ font-size: 11px; color: #FF5500; font-weight: 600; letter-spacing: 0.06em; text-transform: uppercase; }}
            .timer {{ font-family: 'JetBrains Mono', monospace; font-variant-numeric: tabular-nums; font-size: 40px; font-weight: 700; color: #F4F4F6; line-height: 1.1; }}
            .unit {{ font-size: 18px; color: #8E8E98; margin-left: 3px; }}
        </style>
        </head>
        <body>
            <div class="wrap">
                <div class="sub">● CHRONO TERRAIN EN COURS</div>
                <div class="timer"><span id="val">{elapsed_now:.2f}</span><span class="unit">s</span></div>
            </div>
            <script>
                var baseVal = {elapsed_now:.4f};
                var t0 = performance.now();
                var el = document.getElementById('val');
                function tick() {{
                    el.textContent = (baseVal + (performance.now() - t0) / 1000.0).toFixed(2);
                    requestAnimationFrame(tick);
                }}
                requestAnimationFrame(tick);
            </script>
        </body>
        </html>
        """, height=70)
    else:
        disp_tst = float(sw_state["tst_val"])
        render_html(f"""
            <div style="text-align: center; padding: 0.25rem 0 0.45rem 0;">
                <span class="digital-sub" style="color:#8E8E98; font-size:0.7rem; font-weight:600; letter-spacing:0.06em;">CHRONO DE TERRAIN</span>
                <div class="digital-timer" style="font-family:'JetBrains Mono',monospace; font-size:2.2rem; font-weight:700; color:#F4F4F6;">
                    {disp_tst:.2f}<span style="font-size:1.15rem; color:#8E8E98; margin-left:3px;">s</span>
                </div>
            </div>
        """)

    col_btn1, col_btn2 = st.columns(2)
    with col_btn1:
        if st.button("Pause" if sw_state["running"] else "Démarrer Chrono", key="btn_field_sw_run", type="primary", use_container_width=True):
            if sw_state["running"]:
                sw_state["tst_val"] += time.time() - sw_state["start_time"]
                sw_state["running"] = False
            else:
                sw_state["start_time"] = time.time()
                sw_state["running"] = True
            st.rerun()
    with col_btn2:
        if st.button("Remettre à zéro", key="btn_field_sw_reset", use_container_width=True):
            sw_state["tst_val"] = 0.0
            sw_state["running"] = False
            st.rerun()

    # ==========================================================================
    # FORMULAIRE TACTILE D'ENREGISTREMENT RAPIDE
    # ==========================================================================
    with st.form("form_field_logger"):
        st.markdown(f"**Enregistrer pour :** {html.escape(ath_name)} ({bw_ref:.1f} kg)")

        # Choix rapide d'exercice
        c_exo1, c_exo2 = st.columns([1.5, 1.0])
        with c_exo1:
            chosen_exo = st.selectbox("Exercice :", _QUICK_EXERCISES, key="field_log_exo_choice")
        with c_exo2:
            custom_exo = st.text_input("Ou exercice libre :", placeholder="ex: Hefesto", key="field_log_custom_exo").strip()

        active_exo = custom_exo if custom_exo else chosen_exo
        is_dynamic_default = any(d in active_exo.lower() for d in ["traction", "pompe", "dips", "pull", "push"])

        c_t1, c_t2 = st.columns(2)
        with c_t1:
            exo_type = st.selectbox(
                "Type :",
                ["isometric", "dynamic"],
                index=1 if is_dynamic_default else 0,
                format_func=lambda x: "Isométrique (Maintien)" if x == "isometric" else "Dynamique (Répétitions)",
                key="field_log_type",
            )
        with c_t2:
            recorded_tut = st.number_input(
                "Temps (s) :",
                min_value=0.0,
                max_value=3600.0,
                value=round(float(sw_state["tst_val"]), 2),
                step=0.5,
                key="field_log_tut",
            )

        c_n1, c_n2 = st.columns(2)
        with c_n1:
            reps_val = st.number_input("Répétitions :", min_value=0, max_value=200, value=0, step=1, key="field_log_reps")
        with c_n2:
            added_kg = st.number_input("Lest (kg) :", min_value=0.0, max_value=200.0, value=0.0, step=1.25, key="field_log_lest")

        # Contexte de séance (RPE, support, alerte articulaire)
        rpe_val = st.slider("Effort ressenti RPE (CR-10) :", min_value=1.0, max_value=10.0, value=7.5, step=0.5, key="field_log_rpe")

        c_ctx1, c_ctx2 = st.columns(2)
        with c_ctx1:
            support_val = st.selectbox(
                "Support d'entraînement :",
                [k for k, _ in _SUPPORT_OPTIONS],
                format_func=lambda x: dict(_SUPPORT_OPTIONS).get(x, x),
                key="field_log_support",
            )
        with c_ctx2:
            joint_val = st.selectbox(
                "Alerte articulaire :",
                [k for k, _ in _JOINT_OPTIONS],
                format_func=lambda x: dict(_JOINT_OPTIONS).get(x, x),
                key="field_log_joint",
            )

        field_notes = st.text_input("Notes de terrain :", placeholder="ex: Sol glissant, excellente forme", key="field_log_notes")

        if st.form_submit_button("Enregistrer la série", type="primary", use_container_width=True):
            if recorded_tut <= 0.0 and reps_val <= 0:
                st.warning("Indiquez un temps sous tension > 0s ou au moins 1 répétition.")
            else:
                bundle = compute_set_load_bundle(
                    exercise=active_exo,
                    exo_type=exo_type,
                    tut_effective_sec=float(recorded_tut),
                    reps=int(reps_val),
                    added_load_kg=float(added_kg),
                    bodyweight_kg=bw_ref,
                    rpe=float(rpe_val),
                )
                create_training_log(
                    athlete_id=aid,
                    coach_id=coach_ref,
                    exercise=active_exo,
                    exercise_type=exo_type,
                    reps=int(reps_val),
                    tut_effective_sec=float(recorded_tut),
                    added_load_kg=float(added_kg),
                    bodyweight_kg=bw_ref,
                    difficulty_coef=1.0,
                    external_load_au=float(bundle["external_load_au"]),
                    rpe=float(rpe_val),
                    srpe_load=float(bundle["srpe_load"]),
                    support=support_val,
                    joint_feedback=joint_val,
                    notes=field_notes or "Chrono Terrain",
                )
                sw_state["tst_val"] = 0.0
                sw_state["running"] = False
                st.toast(f"Série enregistrée ({active_exo}) pour {ath_name}.")
                time.sleep(0.2)
                st.rerun()
