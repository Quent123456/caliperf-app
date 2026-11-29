"""
ui/tab_athletes.py - Compartiment 4 : Gestion isolée des athlètes SQL & PDC.
"""

import html
import time
from urllib.parse import quote
import streamlit as st

from core.auth import normalize_role
from core.database import (
    create_athlete_for_coach,
    delete_athlete_for_coach,
    get_coach_athletes,
    get_training_logs_for_athlete,
    get_user_by_id,
    get_user_load_rules,
    link_athlete_to_coach_by_code,
    login_user_in_session,
    set_active_athlete_in_session,
    update_athlete_for_coach,
    update_user_profile_sql,
)
from ui.copy_fr import EMPTY_ATHLETES_DESC, EMPTY_ATHLETES_TITLE
from ui.dashboard_load import compute_longitudinal_metrics
from ui.theme import lucide_icon, render_empty_state, render_html


def _build_coach_invite_url(invite_code: str) -> str:
    """Construit l'URL partageable ?invite=<CODE> en s'appuyant sur l'hôte courant si disponible."""
    code_q = quote(str(invite_code or "").strip())
    rel = f"?invite={code_q}"
    try:
        headers = getattr(getattr(st, "context", None), "headers", None) or {}
        host = headers.get("Host") or headers.get("host") or ""
        proto = headers.get("X-Forwarded-Proto") or headers.get("x-forwarded-proto") or ("https" if host and "127.0.0.1" not in host and "localhost" not in host else "http")
        if host:
            return f"{proto}://{host}/{rel}"
    except Exception:
        pass
    return rel


def render_tab_athletes() -> None:
    """Rend la gestion des élèves pour le coach (isolation coach_id) ou le profil élève."""
    curr_u = st.session_state.get("current_user")
    if not curr_u:
        return

    u_id = int(curr_u["id"])
    u_role = normalize_role(curr_u.get("role", "athlete"))

    if u_role != "coach":
        fresh_u = get_user_by_id(u_id) or curr_u
        render_html("""
            <div style="margin-bottom: 0.75rem;">
                <h3 style="margin:0; font-size:1.18rem; font-weight:800; color:#F8FAFC;">
                    Mon suivi & rattachement coach
                </h3>
                <p style="margin:3px 0 0 0; font-size:0.82rem; color:#94A3B8;">
                    Renseignez votre poids de corps et associez votre coach avec son code d'invitation.
                </p>
            </div>
        """)
        with st.form("athlete_self_profile_form"):
            bw = st.number_input("Poids de corps (kg) :", min_value=25.0, max_value=250.0, value=float(fresh_u.get("bodyweight_kg", 70.0)), step=0.5)
            freq = st.selectbox("Fréquence :", ["2x / semaine", "3x / semaine", "4x / semaine", "5x / semaine", "6x / semaine"], index=2)
            goal = st.text_input("Objectif principal :", value=str(fresh_u.get("goal", "")))
            if st.form_submit_button("Enregistrer mon profil", type="primary", use_container_width=True):
                ok_u, msg_u, upd_u = update_user_profile_sql(u_id, bodyweight_kg=bw, freq=freq, goal=goal)
                if ok_u and upd_u:
                    login_user_in_session(upd_u)
                    st.success("Profil mis à jour.")
                    time.sleep(0.25)
                    st.rerun()

        if fresh_u.get("coach_id"):
            coach_u = get_user_by_id(int(fresh_u["coach_id"]))
            if coach_u:
                st.info(f"Coach rattaché : **{coach_u['full_name']}** (@{coach_u['username']})")
        else:
            with st.form("athlete_join_coach_form"):
                code_inp = st.text_input("Code d'invitation de votre coach :", placeholder="ex: CALI-1A2B3C")
                if st.form_submit_button("Rejoindre ce coach", use_container_width=True):
                    ok_l, msg_l, upd_u = link_athlete_to_coach_by_code(u_id, code_inp)
                    if ok_l and upd_u:
                        login_user_in_session(upd_u)
                        st.success(msg_l)
                        time.sleep(0.3)
                        st.rerun()
                    else:
                        st.error(msg_l)
        return

    # Vue Coach
    invite_code = curr_u.get("invite_code") or "—"
    invite_url = _build_coach_invite_url(invite_code) if invite_code != "—" else "—"
    ico_usr = lucide_icon("users", color="#FF5500", size=16)
    render_html(f"""
        <div style="margin-bottom: 0.55rem;">
            <h3 style="display:flex;align-items:center;gap:8px;margin:0; font-size:1.05rem; font-weight:600; letter-spacing:0.06em; text-transform:uppercase; color:#F4F4F6;">
                {ico_usr} Mes athlètes & invitations
            </h3>
            <p style="margin:3px 0 0 0; font-size:0.82rem; color:#8E8E98;">
                Code invitation coach : <b class="cali-tabular" style="color:#FF5500; font-family:'JetBrains Mono',monospace;">{html.escape(invite_code)}</b>
            </p>
        </div>
    """)
    if invite_code != "—":
        with st.container(border=True):
            st.caption("Lien d'invitation élève prêt à partager (pré-remplit automatiquement l'inscription) :")
            st.code(invite_url, language=None)

    with st.expander("Ajouter un élève", expanded=False):
        with st.form("add_student_tab_form", clear_on_submit=True):
            c_n1, c_n2 = st.columns([1.6, 1.0])
            with c_n1:
                new_full = st.text_input("Nom complet / Prénom :", placeholder="ex: Lucas Martin")
            with c_n2:
                new_bw = st.number_input("Poids de corps (kg) :", min_value=25.0, max_value=250.0, value=70.0, step=0.5)

            c_cr1, c_cr2 = st.columns(2)
            with c_cr1:
                new_uname = st.text_input("Identifiant de connexion (optionnel) :", placeholder="ex: lucas_m")
            with c_cr2:
                new_pwd = st.text_input("Mot de passe initial :", value="caliperf123", type="password")

            new_freq = st.selectbox(
                "Fréquence hebdomadaire :",
                ["2x / semaine", "3x / semaine", "4x / semaine", "5x / semaine", "6x / semaine", "Quotidien"],
                index=2
            )
            new_goal = st.text_area(
                "Objectif principal :",
                placeholder="Ex: Débloquer le Front Lever & séries de Dips lestés"
            )

            if st.form_submit_button("Enregistrer l'athlète", type="primary", use_container_width=True):
                ok_a, msg_a, new_ath = create_athlete_for_coach(
                    coach_id=u_id,
                    full_name=new_full,
                    username=new_uname,
                    password=new_pwd,
                    bodyweight_kg=new_bw,
                    freq=new_freq,
                    goal=new_goal,
                )
                if ok_a and new_ath:
                    st.success(msg_a)
                    time.sleep(0.3)
                    st.rerun()
                else:
                    st.error(msg_a)

    athletes = get_coach_athletes(u_id)
    if not athletes:
        render_empty_state(
            title=EMPTY_ATHLETES_TITLE,
            description=EMPTY_ATHLETES_DESC,
            icon="users",
        )
        return

    # Cockpit Coach Multi-Athlètes
    render_html(f"""
        <div class="cali-card" style="padding:10px 13px; margin-bottom:0.75rem;">
            <div style="font-size:0.86rem; font-weight:700; color:#F4F4F6; margin-bottom:8px; text-transform:uppercase; letter-spacing:0.05em; display:flex; align-items:center; gap:6px;">
                {lucide_icon('activity', color='#FF5500', size=15)} Cockpit Multi-Athlètes ({len(athletes)})
            </div>
            <div style="display:grid; grid-template-columns:repeat(auto-fit, minmax(210px, 1fr)); gap:8px;">
    """)
    for ath in athletes:
        aid = int(ath["id"])
        ath_logs = get_training_logs_for_athlete(curr_u, target_athlete_id=aid)
        rules_a = get_user_load_rules(coach_id=u_id, athlete_id=aid)
        m_a = compute_longitudinal_metrics(ath_logs, user_rules=rules_a)
        acwr_val = m_a["acwr"]
        acwr_color = m_a["acwr_color"]
        skill_m = m_a["weekly_skill_min"]
        nb_s = len(ath_logs)
        safe_a_name = html.escape(str(ath["full_name"]))
        render_html(f"""
            <div style="background:#0E0E10; border:1px solid #2A2A32; border-radius:5px; padding:7px 9px;">
                <div style="display:flex; justify-content:space-between; align-items:center;">
                    <span style="font-size:0.82rem; font-weight:600; color:#F4F4F6;">{safe_a_name}</span>
                    <span class="cali-tabular" style="font-size:0.72rem; font-weight:700; color:{acwr_color};">ACWR {acwr_val:.2f}</span>
                </div>
                <div style="display:flex; justify-content:space-between; margin-top:4px; font-size:0.7rem; color:#8E8E98;">
                    <span>{nb_s} séance(s)</span>
                    <span style="color:#38BDF8;">Skill : {skill_m:.1f} min</span>
                </div>
            </div>
        """)
    render_html("</div></div>")

    search_s = ""
    if len(athletes) > 3:
        search_s = st.text_input("Rechercher un athlète :", placeholder="Nom ou identifiant...", key="search_athletes_input").strip().lower()

    matched = [
        a for a in athletes
        if not search_s or search_s in str(a["full_name"]).lower() or search_s in str(a["username"]).lower()
    ]
    if not matched:
        st.caption("Aucun athlète ne correspond à cette recherche.")
        return

    for ath in matched:
        aid = int(ath["id"])
        nb_logs = int(ath.get("session_count", 0) or 0)
        avg_tut = float(ath.get("avg_tut", 0.0) or 0.0)
        avg_rpe = float(ath.get("avg_rpe", 0.0) or 0.0)
        safe_name = html.escape(str(ath["full_name"]))
        safe_uname = html.escape(str(ath["username"]))
        safe_freq = html.escape(str(ath.get("freq", "4x / semaine")))
        safe_goal = html.escape(str(ath.get("goal", "") or "Objectif général"))
        bw_val = float(ath.get("bodyweight_kg", 70.0))
        is_selected = int(st.session_state.get("selected_athlete_id") or st.session_state.get("active_athlete_id") or u_id) == aid
        demo_pill = '<span class="badge-amber">Démo</span>' if ath.get("is_demo") else ""

        border_style = "border-left:3px solid #FF5500;" if is_selected else ""
        render_html(f"""
            <div class="cali-card" style="{border_style}">
                <div style="display:flex; justify-content:space-between; align-items:center; flex-wrap:wrap; gap:6px;">
                    <div>
                        <h4 style="margin:0; font-size:0.96rem; font-weight:700; color:#F4F4F6;">{safe_name} <small style="color:#8E8E98; font-weight:500;">@{safe_uname}</small></h4>
                    </div>
                    <div style="display:flex; gap:6px; flex-wrap:wrap;">
                        {demo_pill}
                        <span class="badge-lime cali-tabular">{nb_logs} séances</span>
                        <span class="badge-cyan cali-tabular">{bw_val:.0f} kg</span>
                        <span class="badge-amber cali-tabular">TUT moy. {avg_tut:.1f}s • RPE {avg_rpe:.1f}</span>
                    </div>
                </div>
                <div style="margin-top:8px; font-size:0.8rem; color:#8E8E98;">
                    Fréquence : <b style="color:#F4F4F6;">{safe_freq}</b>
                </div>
                <div style="margin-top:6px; font-size:0.8rem; color:#F4F4F6; background:#0E0E10; border:1px solid #2A2A32; padding:7px 10px; border-radius:4px;">
                    <b>Objectif :</b> {safe_goal}
                </div>
            </div>
        """)

        c_sel, c_ed, c_del = st.columns([1.3, 1.5, 1.0])
        with c_sel:
            lbl_s = "Voir ses stats (Actif)" if is_selected else "Suivre cet élève"
            if st.button(lbl_s, key=f"sel_ath_{aid}", type="primary" if is_selected else "secondary", use_container_width=True):
                set_active_athlete_in_session(aid, sync_widgets=False)
                st.session_state["active_athlete_profile"] = ath
                st.session_state["active_tab"] = "📊 Stats & ACWR"
                st.toast(f"Suivi ouvert : {ath['full_name']}")
                st.rerun()
        with c_ed:
            with st.expander("Modifier", expanded=False):
                with st.form(f"edit_stud_form_{aid}"):
                    freq_opts = ["2x / semaine", "3x / semaine", "4x / semaine", "5x / semaine", "6x / semaine", "Quotidien"]
                    cur_f = ath.get("freq", "4x / semaine")
                    f_idx = freq_opts.index(cur_f) if cur_f in freq_opts else 2
                    upd_bw = st.number_input("Poids (kg) :", min_value=25.0, max_value=250.0, value=bw_val, step=0.5)
                    upd_freq = st.selectbox("Fréquence :", freq_opts, index=f_idx)
                    upd_goal = st.text_input("Objectif :", value=str(ath.get("goal", "")))
                    if st.form_submit_button("Enregistrer", use_container_width=True):
                        ok_up, msg_up = update_athlete_for_coach(u_id, aid, upd_bw, upd_freq, upd_goal)
                        if ok_up:
                            st.toast(msg_up)
                            time.sleep(0.2)
                            st.rerun()
                        else:
                            st.error(msg_up)
        with c_del:
            if st.button("Supprimer", key=f"del_stud_{aid}", use_container_width=True):
                ok_dl, msg_dl = delete_athlete_for_coach(u_id, aid)
                if ok_dl:
                    if int(st.session_state.get("active_athlete_id") or 0) == aid:
                        st.session_state.active_athlete_id = u_id
                    st.toast(msg_dl)
                    time.sleep(0.25)
                    st.rerun()
                else:
                    st.error(msg_dl)
