"""
ui/dashboard_load.py - Tableau de bord longitudinal (Chantier 4).
Calcule et visualise :
- Charge aiguë (7j), Charge chronique (28j) et Ratio ACWR standard (moyennes mobiles)
- Monotonie et Contrainte de Foster
- Volume Hebdomadaire (7 derniers jours) : TUT effectif, Répétitions, sRPE
"""

from datetime import date, datetime, timedelta
from typing import Any, Dict, List, Optional
import numpy as np
import pandas as pd
import streamlit as st

from core.auth import normalize_role
from core.load_quantification import filter_and_quantify_session_logs, load_quantification_config
from ui.copy_fr import (
    LABEL_ACUTE_LOAD_ATHLETE,
    LABEL_ACUTE_LOAD_COACH,
    LABEL_ACWR_OPTIMAL_RANGE,
    LABEL_ACWR_TITLE,
    LABEL_CHRONIC_LOAD_ATHLETE,
    LABEL_CHRONIC_LOAD_COACH,
    LABEL_FOSTER_TITLE,
    LABEL_SKILL_SUB,
    LABEL_SKILL_VOLUME_ATHLETE,
    LABEL_SKILL_VOLUME_COACH,
)
from ui.theme import lucide_icon, render_html


def _parse_log_date(log: Dict[str, Any]) -> date:
    dt_obj = log.get("date_dt")
    if isinstance(dt_obj, datetime):
        return dt_obj.date()
    raw = str(log.get("date", "")).strip()
    if raw:
        for fmt in ("%Y-%m-%d %H:%M", "%Y-%m-%d", "%Y-%m-%dT%H:%M:%S"):
            try:
                return datetime.strptime(raw[:19], fmt).date()
            except Exception:
                continue
    return datetime.utcnow().date()


def compute_longitudinal_metrics(
    logs: List[Dict[str, Any]],
    config: Optional[Dict[str, Any]] = None,
    user_rules: Optional[Dict[str, Dict[str, Any]]] = None,
) -> Dict[str, Any]:
    """
    Calcule les séries quotidiennes de charge aiguë (7j) et chronique (28j),
    le ratio ACWR standard (moyennes glissantes), la Monotonie/Contrainte de Foster
    et le Volume Hebdomadaire (7 derniers jours), avec distinction du volume technique.
    """
    cfg = config or load_quantification_config()
    win_cfg = cfg.get("acwr_windows", cfg.get("ewma", {}))
    zones_cfg = cfg.get("acwr_zones", {})

    n_acute = max(1, int(win_cfg.get("acute_days", 7)))
    n_chronic = max(n_acute + 1, int(win_cfg.get("chronic_days", 28)))
    chronic_floor = float(win_cfg.get("min_chronic_floor", 1.0))

    # Filtrage et séparation charge mécanique vs volume technique
    quantified = filter_and_quantify_session_logs(logs, user_rules)
    filtered_logs = quantified["logs"]

    today = datetime.utcnow().date()
    parsed_dates = [_parse_log_date(l) for l in filtered_logs] if filtered_logs else []
    min_date = min(parsed_dates) if parsed_dates else (today - timedelta(days=n_chronic - 1))
    start_date = min(min_date, today - timedelta(days=n_chronic - 1))
    end_date = max([today] + parsed_dates) if parsed_dates else today

    n_days = (end_date - start_date).days + 1
    date_grid = [start_date + timedelta(days=i) for i in range(n_days)]
    ext_by_day: Dict[date, float] = {d: 0.0 for d in date_grid}
    srpe_by_day: Dict[date, float] = {d: 0.0 for d in date_grid}
    tut_by_day: Dict[date, float] = {d: 0.0 for d in date_grid}
    skill_by_day: Dict[date, float] = {d: 0.0 for d in date_grid}
    reps_by_day: Dict[date, int] = {d: 0 for d in date_grid}

    for log, d in zip(filtered_logs, parsed_dates):
        ext_val = float(log.get("recalculated_external_load_au", log.get("external_load_au", 0.0)) or 0.0)
        srpe_val = float(log.get("srpe_load", 0.0) or 0.0)
        tut_val = float(log.get("retained_tut_sec", log.get("tut_effective_sec", 0.0)) or 0.0)
        skill_val = float(log.get("skill_volume_sec", 0.0) or 0.0)
        reps_val = int(log.get("reps", 0) or 0)

        ext_by_day[d] = ext_by_day.get(d, 0.0) + ext_val
        srpe_by_day[d] = srpe_by_day.get(d, 0.0) + srpe_val
        tut_by_day[d] = tut_by_day.get(d, 0.0) + tut_val
        skill_by_day[d] = skill_by_day.get(d, 0.0) + skill_val
        reps_by_day[d] = reps_by_day.get(d, 0) + reps_val

    acute_series: List[float] = []
    chronic_series: List[float] = []
    acwr_series: List[float] = []

    for i in range(len(date_grid)):
        start_a = max(0, i - n_acute + 1)
        acute_window_loads = [ext_by_day[date_grid[j]] for j in range(start_a, i + 1)]
        cur_a = round(float(np.mean(acute_window_loads)), 2) if acute_window_loads else 0.0

        start_c = max(0, i - n_chronic + 1)
        chronic_window_loads = [ext_by_day[date_grid[j]] for j in range(start_c, i + 1)]
        cur_c = round(float(np.mean(chronic_window_loads)), 2) if chronic_window_loads else 0.0

        ratio = round(cur_a / max(cur_c, chronic_floor), 2) if cur_a > 0 else 0.0
        acute_series.append(cur_a)
        chronic_series.append(cur_c)
        acwr_series.append(ratio)

    last_7_days = [end_date - timedelta(days=k) for k in range(6, -1, -1)]
    week_loads = np.array([ext_by_day.get(d, 0.0) for d in last_7_days], dtype=np.float64)
    week_sum = float(np.sum(week_loads))
    week_mean = float(np.mean(week_loads))
    week_std = float(np.std(week_loads, ddof=0))

    prev_7_days = [end_date - timedelta(days=k) for k in range(13, 6, -1)]
    prev_week_loads = np.array([ext_by_day.get(d, 0.0) for d in prev_7_days], dtype=np.float64)
    prev_week_sum = float(np.sum(prev_week_loads))
    delta_week_load = round(week_sum - prev_week_sum, 1)

    if week_sum <= 0.0:
        foster_monotony = 0.0
        foster_strain = 0.0
    else:
        foster_monotony = round(min(10.0, week_mean / max(week_std, 1.0)), 2)
        foster_strain = round(week_sum * foster_monotony, 1)

    weekly_tut_sec = round(sum(tut_by_day.get(d, 0.0) for d in last_7_days), 1)
    weekly_skill_sec = round(sum(skill_by_day.get(d, 0.0) for d in last_7_days), 1)
    weekly_skill_min = round(weekly_skill_sec / 60.0, 1)
    total_skill_sec = round(sum(skill_by_day.values()), 1)
    weekly_reps = int(sum(reps_by_day.get(d, 0) for d in last_7_days))
    weekly_srpe = round(sum(srpe_by_day.get(d, 0.0) for d in last_7_days), 1)

    cur_acute = acute_series[-1] if acute_series else 0.0
    cur_chronic = chronic_series[-1] if chronic_series else 0.0
    cur_acwr = acwr_series[-1] if acwr_series else 0.0

    sweet_min = float(zones_cfg.get("sweet_spot_min", 0.80))
    sweet_max = float(zones_cfg.get("sweet_spot_max", 1.30))
    caut_max = float(zones_cfg.get("caution_max", 1.50))

    if cur_acwr == 0.0:
        acwr_zone_lbl = "Aucune charge active"
        acwr_color = "#8E8E98"
    elif cur_acwr < sweet_min:
        acwr_zone_lbl = "Sous-charge (< 0,8)"
        acwr_color = "#8E8E98"
    elif cur_acwr <= sweet_max:
        acwr_zone_lbl = "Zone optimale (0,8 – 1,3)"
        acwr_color = "#4ADE80"
    elif cur_acwr <= caut_max:
        acwr_zone_lbl = "Vigilance (1,3 – 1,5)"
        acwr_color = "#F59E0B"
    else:
        acwr_zone_lbl = "Surcharge (> 1,5)"
        acwr_color = "#FF5500"

    daily_df = pd.DataFrame({
        "Date": [d.strftime("%Y-%m-%d") for d in date_grid],
        "Charge du jour": [round(ext_by_day[d], 2) for d in date_grid],
        "Charge sRPE": [round(srpe_by_day[d], 2) for d in date_grid],
        "Charge récente (7j)": acute_series,
        "Charge habituelle (28j)": chronic_series,
        "Ratio de charge": acwr_series,
    })

    return {
        "acute_load": cur_acute,
        "chronic_load": cur_chronic,
        "acwr": cur_acwr,
        "acwr_label": acwr_zone_lbl,
        "acwr_color": acwr_color,
        "weekly_load_au": round(week_sum, 1),
        "delta_week_load": delta_week_load,
        "prev_weekly_load_au": round(prev_week_sum, 1),
        "weekly_tut_sec": weekly_tut_sec,
        "weekly_skill_sec": weekly_skill_sec,
        "weekly_skill_min": weekly_skill_min,
        "total_skill_sec": total_skill_sec,
        "weekly_reps": weekly_reps,
        "weekly_srpe": weekly_srpe,
        "foster_monotony": foster_monotony,
        "foster_strain": foster_strain,
        "zones_cfg": zones_cfg,
        "daily_df": daily_df,
        "enriched_logs": filtered_logs,
    }


def _get_movement_family(exercise_name: str, exo_type: str = "isometric") -> str:
    name_clean = str(exercise_name or "").lower().replace("-", " ").replace("_", " ")
    if "handstand" in name_clean or "equilibre" in name_clean or "équilibre" in name_clean:
        return "Handstand / Équilibre"
    if any(p in name_clean for p in ["planche", "maltese", "pouss", "dip", "pompe", "push"]):
        return "Planche / Poussée"
    if any(p in name_clean for p in ["lever", "traction", "pull", "tirag", "hefesto"]):
        return "Front Lever / Tirage"
    if "dyn" in str(exo_type).lower():
        return "Dynamique"
    return "Autre"


def _render_family_breakdown_section(logs: List[Dict[str, Any]], user_rules: Optional[Dict[str, Any]] = None) -> None:
    """Affiche le graphique Plotly de décomposition de charge par famille sur 4 semaines."""
    if not logs:
        return

    st.markdown("##### Répartition par famille de mouvements (4 semaines)")
    mode = st.radio(
        "Mode d'affichage :",
        ["Charge retenue uniquement", "Volume total incluant figures exclues"],
        horizontal=True,
        key="family_chart_mode_radio",
        label_visibility="collapsed",
    )
    is_retained_only = (mode == "Charge retenue uniquement")

    today = datetime.utcnow().date()
    weeks = [
        ("S-3", today - timedelta(days=27), today - timedelta(days=21)),
        ("S-2", today - timedelta(days=20), today - timedelta(days=14)),
        ("S-1", today - timedelta(days=13), today - timedelta(days=7)),
        ("En cours (7j)", today - timedelta(days=6), today),
    ]
    fam_labels = ["Planche / Poussée", "Front Lever / Tirage", "Handstand / Équilibre", "Dynamique"]
    fam_colors = {
        "Planche / Poussée": "#FF5500",
        "Front Lever / Tirage": "#38BDF8",
        "Handstand / Équilibre": "#EAB308",
        "Dynamique": "#4ADE80",
    }
    data_by_fam = {f: [0.0, 0.0, 0.0, 0.0] for f in fam_labels}

    from core.load_quantification import resolve_exercise_rule

    for log in logs:
        d = _parse_log_date(log)
        exo = str(log.get("exercise", ""))
        exo_type = str(log.get("exercise_type", "isometric"))
        fam = _get_movement_family(exo, exo_type)
        if fam not in data_by_fam:
            fam = "Planche / Poussée"

        rule = resolve_exercise_rule(exo, user_rules)
        rule_mode = str(rule.get("mode", "INCLUDED")).upper()

        tut_raw = float(log.get("tut_effective_sec", 0.0) or 0.0)
        reps = int(log.get("reps", 0) or 0)
        if is_retained_only:
            val = 0.0 if rule_mode == "EXCLUDED" else float(log.get("external_load_au", tut_raw) or tut_raw)
        else:
            val = float(tut_raw if tut_raw > 0 else (reps * 3.0))

        for idx, (_, w_start, w_end) in enumerate(weeks):
            if w_start <= d <= w_end:
                data_by_fam[fam][idx] += val

    try:
        import plotly.graph_objects as go
        from ui.theme import get_plotly_matte_template
        has_plotly = True
    except ImportError:
        has_plotly = False

    if has_plotly:
        fig = go.Figure()
        week_names = [w[0] for w in weeks]
        for fam in fam_labels:
            fig.add_trace(go.Bar(
                x=week_names,
                y=[round(v, 1) for v in data_by_fam[fam]],
                name=fam,
                marker_color=fam_colors[fam],
            ))
        matte_tmpl = get_plotly_matte_template()
        y_title = "Charge (AU)" if is_retained_only else "Volume total (s)"
        fig.update_layout(
            template=matte_tmpl,
            barmode="group",
            height=240,
            yaxis=dict(title=y_title, gridcolor="#263038", linecolor="#2A343D"),
            legend=dict(orientation="h", yanchor="bottom", y=1.02, xanchor="right", x=1),
        )
        st.plotly_chart(fig, use_container_width=True)
    else:
        st.caption("Plotly indisponible pour le graphique par famille.")


def _render_personal_records_table(logs: List[Dict[str, Any]]) -> None:
    """Affiche le récapitulatif compact des records personnels (PRs) par figure."""
    if not logs:
        return
    st.markdown("##### Records Personnels (PRs)")
    exos: Dict[str, Dict[str, Any]] = {}
    for log in sorted(logs, key=lambda x: str(x.get("date", ""))):
        exo = str(log.get("exercise", "")).strip()
        if not exo:
            continue
        tut = float(log.get("tut_effective_sec", 0.0) or 0.0)
        reps = int(log.get("reps", 0) or 0)
        dt = str(log.get("date", ""))[:10]
        is_dyn = "dyn" in str(log.get("exercise_type", "")).lower()

        if exo not in exos:
            exos[exo] = {
                "exercise": exo,
                "is_dyn": is_dyn,
                "best_tut": tut,
                "best_reps": reps,
                "date": dt,
                "prev_tut": 0.0,
                "prev_reps": 0,
            }
        else:
            rec = exos[exo]
            if is_dyn and reps > rec["best_reps"]:
                rec["prev_reps"] = rec["best_reps"]
                rec["best_reps"] = reps
                rec["date"] = dt
            elif not is_dyn and tut > rec["best_tut"]:
                rec["prev_tut"] = rec["best_tut"]
                rec["best_tut"] = tut
                rec["date"] = dt

    rows = []
    for exo, data in sorted(exos.items()):
        if data["is_dyn"]:
            delta = f"+{data['best_reps'] - data['prev_reps']} reps" if data["prev_reps"] > 0 else "1er PR"
            perf = f"{data['best_reps']} reps"
        else:
            d_s = data["best_tut"] - data["prev_tut"]
            delta = f"+{d_s:.1f}s" if data["prev_tut"] > 0 else "1er PR"
            perf = f"{data['best_tut']:.1f}s"

        rows.append({
            "Figure": exo,
            "Meilleure Performance": perf,
            "Date": data["date"],
            "Progression": delta,
        })

    if rows:
        st.dataframe(pd.DataFrame(rows), use_container_width=True, hide_index=True)



def render_longitudinal_dashboard(athlete_user: Dict[str, Any], logs: List[Dict[str, Any]]) -> Dict[str, Any]:
    """
    Affiche la télémétrie de charge : vue technique complète côté Coach,
    vue simplifiée côté Élève, graphiques épurés (fond transparent, grille #222228,
    courbes nettes 2px #FF5500 / #8E8E98, police JetBrains Mono).
    """
    cfg = load_quantification_config()
    viewer_u = st.session_state.get("current_user") or athlete_user
    c_id = viewer_u.get("coach_id") or (viewer_u.get("id") if normalize_role(viewer_u.get("role", "")) == "coach" else None)
    a_id = athlete_user.get("id")
    
    try:
        from core.database import get_user_load_rules
        user_rules = get_user_load_rules(coach_id=c_id, athlete_id=a_id)
    except Exception:
        user_rules = None

    metrics = compute_longitudinal_metrics(logs, config=cfg, user_rules=user_rules)

    viewer_u = st.session_state.get("current_user") or athlete_user
    is_coach_view = normalize_role(viewer_u.get("role", "athlete")) == "coach"
    ath_name = str(athlete_user.get("full_name") or athlete_user.get("username", "Athlète"))

    ico_act = lucide_icon("activity", color="#FF5500", size=14)
    render_html(f"""
        <div class="cali-card" style="padding:9px 12px;margin-bottom:0.75rem;">
            <div style="display:flex;justify-content:space-between;align-items:center;flex-wrap:wrap;gap:6px;">
                <span style="display:inline-flex;align-items:center;gap:6px;font-size:0.84rem;font-weight:600;letter-spacing:0.04em;text-transform:uppercase;color:#F4F4F6;">{ico_act} {ath_name}</span>
                <span class="cali-tabular" style="font-size:0.74rem;font-weight:600;color:{metrics['acwr_color']};">{metrics['acwr_label']}</span>
            </div>
        </div>
    """)

    d_sign = f"{metrics.get('delta_week_load', 0.0):+.1f}"
    delta_s1_txt = f"{d_sign} vs S-1" if metrics.get('delta_week_load', 0.0) != 0.0 else "= vs S-1"

    if is_coach_view:
        render_html(f"""
            <div style="display:grid;grid-template-columns:repeat(auto-fit,minmax(150px,1fr));gap:8px;margin-bottom:1rem;">
                <div class="cali-kpi-tile">
                    <div class="cali-kpi-lbl">{LABEL_ACUTE_LOAD_COACH}</div>
                    <div class="cali-kpi-val" style="color:#FF5500;">{metrics['acute_load']:.1f}</div>
                    <div class="cali-tabular" style="font-size:0.66rem;color:#8E8E98;margin-top:3px;">{delta_s1_txt}</div>
                </div>
                <div class="cali-kpi-tile">
                    <div class="cali-kpi-lbl">{LABEL_CHRONIC_LOAD_COACH}</div>
                    <div class="cali-kpi-val" style="color:#F4F4F6;">{metrics['chronic_load']:.1f}</div>
                </div>
                <div class="cali-kpi-tile">
                    <div class="cali-kpi-lbl">{LABEL_ACWR_TITLE}</div>
                    <div class="cali-kpi-val" style="color:{metrics['acwr_color']};">{metrics['acwr']:.2f}</div>
                    <div class="cali-tabular" style="font-size:0.66rem;color:#8E8E98;margin-top:3px;">{LABEL_ACWR_OPTIMAL_RANGE}</div>
                </div>
                <div class="cali-kpi-tile">
                    <div class="cali-kpi-lbl">{LABEL_FOSTER_TITLE}</div>
                    <div class="cali-kpi-val" style="font-size:1.15rem;color:#F4F4F6;">{metrics['foster_monotony']:.2f} <span style="font-size:0.78rem;color:#8E8E98;">| {metrics['foster_strain']:.0f}</span></div>
                </div>
                <div class="cali-kpi-tile">
                    <div class="cali-kpi-lbl">{LABEL_SKILL_VOLUME_COACH}</div>
                    <div class="cali-kpi-val" style="color:#38BDF8;">{metrics['weekly_skill_min']:.1f} <span style="font-size:0.75rem;color:#8E8E98;">min</span></div>
                    <div class="cali-tabular" style="font-size:0.66rem;color:#8E8E98;margin-top:3px;">{LABEL_SKILL_SUB}</div>
                </div>
            </div>
        """)
    else:
        render_html(f"""
            <div style="display:grid;grid-template-columns:repeat(auto-fit,minmax(140px,1fr));gap:8px;margin-bottom:1rem;">
                <div class="cali-kpi-tile">
                    <div class="cali-kpi-lbl">{LABEL_ACUTE_LOAD_ATHLETE}</div>
                    <div class="cali-kpi-val" style="color:#FF5500;">{metrics['acute_load']:.1f}</div>
                    <div class="cali-tabular" style="font-size:0.66rem;color:#8E8E98;margin-top:3px;">{delta_s1_txt}</div>
                </div>
                <div class="cali-kpi-tile">
                    <div class="cali-kpi-lbl">{LABEL_ACWR_TITLE}</div>
                    <div class="cali-kpi-val" style="color:{metrics['acwr_color']};">{metrics['acwr']:.2f}</div>
                    <div class="cali-tabular" style="font-size:0.66rem;color:#8E8E98;margin-top:3px;">{LABEL_ACWR_OPTIMAL_RANGE}</div>
                </div>
                <div class="cali-kpi-tile">
                    <div class="cali-kpi-lbl">{LABEL_SKILL_VOLUME_ATHLETE}</div>
                    <div class="cali-kpi-val" style="color:#38BDF8;">{metrics['weekly_skill_min']:.1f} <span style="font-size:0.75rem;color:#8E8E98;">min</span></div>
                    <div class="cali-tabular" style="font-size:0.66rem;color:#8E8E98;margin-top:3px;">{LABEL_SKILL_SUB}</div>
                </div>
            </div>
        """)

    df_d = metrics["daily_df"].copy()
    zones = metrics["zones_cfg"]

    try:
        import altair as alt
        has_altair = True
    except ImportError:
        has_altair = False

    if has_altair and not df_d.empty:
        df_d["DateObj"] = pd.to_datetime(df_d["Date"])

        axis_cfg = dict(
            labelFont="JetBrains Mono",
            titleFont="JetBrains Mono",
            labelColor="#8E8E98",
            titleColor="#8E8E98",
            labelFontSize=10,
            titleFontSize=10,
            gridColor="#222228",
            domainColor="#2A2A32",
            tickColor="#2A2A32",
        )

        # Graphique 1 : Charge 7j vs 28j
        st.markdown("##### Évolution de la charge (7j vs 28j)")
        bars = (
            alt.Chart(df_d)
            .mark_bar(color="#8E8E98", opacity=0.22, cornerRadiusTopLeft=2, cornerRadiusTopRight=2)
            .encode(
                x=alt.X("DateObj:T", title=None, axis=alt.Axis(format="%d/%m", tickCount=5, grid=False, labelFont="JetBrains Mono", labelColor="#8E8E98", domainColor="#2A2A32", tickColor="#2A2A32")),
                y=alt.Y(
                    "Charge du jour:Q",
                    title="Charge",
                    scale=alt.Scale(domainMin=0),
                    axis=alt.Axis(**axis_cfg),
                ),
                tooltip=[
                    alt.Tooltip("Date:N", title="Date"),
                    alt.Tooltip("Charge du jour:Q", title="Charge du jour", format=".1f"),
                    alt.Tooltip("Charge récente (7j):Q", title="Charge 7j", format=".1f"),
                    alt.Tooltip("Charge habituelle (28j):Q", title="Charge 28j", format=".1f"),
                ],
            )
        )
        load_melt = df_d.melt(
            id_vars=["DateObj", "Date"],
            value_vars=["Charge récente (7j)", "Charge habituelle (28j)"],
            var_name="Courbe",
            value_name="Valeur",
        )
        lines = (
            alt.Chart(load_melt)
            .mark_line(strokeWidth=2.0)
            .encode(
                x=alt.X("DateObj:T", title=None),
                y=alt.Y("Valeur:Q", scale=alt.Scale(domainMin=0)),
                color=alt.Color(
                    "Courbe:N",
                    scale=alt.Scale(
                        domain=["Charge récente (7j)", "Charge habituelle (28j)"],
                        range=["#FF5500", "#8E8E98"],
                    ),
                    legend=alt.Legend(orient="top", title=None, labelColor="#F4F4F6", labelFont="Inter", columns=2),
                ),
                strokeDash=alt.StrokeDash(
                    "Courbe:N",
                    scale=alt.Scale(
                        domain=["Charge récente (7j)", "Charge habituelle (28j)"],
                        range=[[1, 0], [5, 4]],
                    ),
                    legend=None,
                ),
            )
        )
        chart_load = (
            alt.layer(bars, lines)
            .properties(height=220, background="transparent")
            .configure_view(strokeWidth=0, fill="transparent")
            .configure_axis(gridColor="#222228", domainColor="#2A2A32", tickColor="#2A2A32")
        )
        st.altair_chart(chart_load, use_container_width=True)

        # Graphique 2 : Ratio de charge (Coach complet, Élève optionnel)
        if is_coach_view:
            st.markdown("##### Ratio de charge (7j / 28j)")
            st.caption("Zone optimale : 0.80 – 1.30 • Seuil d'alerte : 1.50")
            sweet_min = float(zones.get("sweet_spot_min", 0.80))
            sweet_max = float(zones.get("sweet_spot_max", 1.30))
            caut_max = float(zones.get("caution_max", 1.50))
            max_acwr_val = max(1.8, float(df_d["Ratio de charge"].max() or 0.0) * 1.15)

            band_df = pd.DataFrame({
                "DateStart": [df_d["DateObj"].min()],
                "DateEnd": [df_d["DateObj"].max()],
                "yMin": [sweet_min],
                "yMax": [sweet_max],
            })
            opt_band = (
                alt.Chart(band_df)
                .mark_rect(color="#8E8E98", opacity=0.10)
                .encode(x="DateStart:T", x2="DateEnd:T", y="yMin:Q", y2="yMax:Q")
            )
            danger_rule = (
                alt.Chart(pd.DataFrame({"y": [caut_max]}))
                .mark_rule(color="#8E8E98", strokeDash=[4, 4], strokeWidth=1.2)
                .encode(y="y:Q")
            )
            acwr_line = (
                alt.Chart(df_d)
                .mark_line(color="#FF5500", strokeWidth=2.0, point=alt.OverlayMarkDef(color="#FF5500", size=26))
                .encode(
                    x=alt.X("DateObj:T", title=None, axis=alt.Axis(format="%d/%m", tickCount=5, grid=False, labelFont="JetBrains Mono", labelColor="#8E8E98", domainColor="#2A2A32", tickColor="#2A2A32")),
                    y=alt.Y(
                        "Ratio de charge:Q",
                        title="Ratio",
                        scale=alt.Scale(domainMin=0, domain=[0, max_acwr_val]),
                        axis=alt.Axis(**axis_cfg),
                    ),
                    tooltip=[
                        alt.Tooltip("Date:N", title="Date"),
                        alt.Tooltip("Ratio de charge:Q", title="Ratio de charge", format=".2f"),
                    ],
                )
            )
            chart_acwr = (
                alt.layer(opt_band, danger_rule, acwr_line)
                .properties(height=180, background="transparent")
                .configure_view(strokeWidth=0, fill="transparent")
                .configure_axis(gridColor="#222228", domainColor="#2A2A32", tickColor="#2A2A32")
            )
            st.altair_chart(chart_acwr, use_container_width=True)
    else:
        st.line_chart(df_d.set_index("Date")[["Charge récente (7j)", "Charge habituelle (28j)"]])

    # Encart Volume Hebdomadaire (7 derniers jours)
    srpe_lbl = "Charge sRPE" if is_coach_view else "Charge ressentie"
    tut_lbl = "TUT cumulé" if is_coach_view else "Temps sous tension"
    ico_cal = lucide_icon("calendar", color="#8E8E98", size=14)
    render_html(f"""
        <div class="cali-card" style="padding:12px 14px;margin-top:0.5rem;">
            <div style="display:flex;align-items:center;gap:6px;font-size:0.78rem;font-weight:600;letter-spacing:0.06em;text-transform:uppercase;color:#F4F4F6;margin-bottom:8px;">
                {ico_cal} Volume Hebdomadaire (7 derniers jours)
            </div>
            <div style="display:grid;grid-template-columns:repeat(auto-fit,minmax(110px,1fr));gap:8px;text-align:center;">
                <div style="background:#0E0E10;border:1px solid #2A2A32;border-radius:4px;padding:8px 4px;">
                    <div style="font-size:0.64rem;color:#8E8E98;font-weight:600;letter-spacing:0.05em;text-transform:uppercase;">{tut_lbl}</div>
                    <div class="cali-tabular" style="font-size:1.12rem;font-weight:700;color:#FF5500;font-family:'JetBrains Mono',monospace;">{metrics['weekly_tut_sec']:.1f}s</div>
                </div>
                <div style="background:#0E0E10;border:1px solid #2A2A32;border-radius:4px;padding:8px 4px;">
                    <div style="font-size:0.64rem;color:#8E8E98;font-weight:600;letter-spacing:0.05em;text-transform:uppercase;">Volume Technique</div>
                    <div class="cali-tabular" style="font-size:1.12rem;font-weight:700;color:#38BDF8;font-family:'JetBrains Mono',monospace;">{metrics['weekly_skill_sec']:.1f}s</div>
                </div>
                <div style="background:#0E0E10;border:1px solid #2A2A32;border-radius:4px;padding:8px 4px;">
                    <div style="font-size:0.64rem;color:#8E8E98;font-weight:600;letter-spacing:0.05em;text-transform:uppercase;">Répétitions</div>
                    <div class="cali-tabular" style="font-size:1.12rem;font-weight:700;color:#F4F4F6;font-family:'JetBrains Mono',monospace;">{metrics['weekly_reps']}</div>
                </div>
                <div style="background:#0E0E10;border:1px solid #2A2A32;border-radius:4px;padding:8px 4px;">
                    <div style="font-size:0.64rem;color:#8E8E98;font-weight:600;letter-spacing:0.05em;text-transform:uppercase;">{srpe_lbl}</div>
                    <div class="cali-tabular" style="font-size:1.12rem;font-weight:700;color:#F4F4F6;font-family:'JetBrains Mono',monospace;">{metrics['weekly_srpe']:.0f}</div>
                </div>
            </div>
            <div style="display:flex;align-items:center;gap:6px;font-size:0.68rem;color:#8E8E98;margin-top:8px;">
                <span class="badge-cyan" style="font-size:0.62rem;padding:2px 6px;">TUT Effectif</span>
                <span>Figures de force incluses à 100% • Équilibre (Handstand) comptabilisé à part en volume technique.</span>
            </div>
        </div>
    """)

    _render_family_breakdown_section(logs, user_rules=user_rules)
    _render_personal_records_table(logs)

    return metrics
