"""
core/weekly_summary.py - Générateur de synthèse hebdomadaire automatisée CaliPerf.
Calcule la charge, la répartition par chaîne musculaire, le volume technique (Handstand)
et génère un rapport Markdown structuré synchronisable vers Obsidian (MonCerveau).
"""

import os
from datetime import date, datetime, timedelta
from typing import Any, Dict, List, Optional
import numpy as np

from core.auth import normalize_role
from core.load_quantification import filter_and_quantify_session_logs, resolve_exercise_rule


def _parse_date(log: Dict[str, Any]) -> date:
    raw = log.get("date_dt")
    if isinstance(raw, datetime):
        return raw.date()
    if isinstance(raw, date):
        return raw
    s = str(log.get("date", "")).strip()
    if s:
        for fmt in ("%Y-%m-%d %H:%M", "%Y-%m-%d", "%Y-%m-%dT%H:%M:%S"):
            try:
                return datetime.strptime(s[:19], fmt).date()
            except Exception:
                continue
    return datetime.utcnow().date()


def _get_movement_family(exercise_name: str, exo_type: str = "isometric") -> str:
    clean = str(exercise_name or "").lower().replace("-", " ").replace("_", " ")
    if "handstand" in clean or "equilibre" in clean or "équilibre" in clean:
        return "Handstand / Équilibre"
    if any(p in clean for p in ["planche", "maltese", "pouss", "dip", "pompe", "push"]):
        return "Planche / Poussée"
    if any(p in clean for p in ["lever", "traction", "pull", "tirag", "hefesto"]):
        return "Front Lever / Tirage"
    if "dyn" in str(exo_type).lower():
        return "Dynamique"
    return "Autre"


def generate_weekly_summary(
    athlete_user: Dict[str, Any],
    logs: List[Dict[str, Any]],
    user_rules: Optional[Dict[str, Any]] = None,
    target_date: Optional[date] = None,
) -> Dict[str, Any]:
    """
    Génère la synthèse hebdomadaire complète pour un athlète :
    - Dates de début (lundi) et fin (dimanche)
    - Charge mécanique hebdomadaire et variation vs S-1
    - Volume technique exclus (Handstand)
    - Répartition par famille de mouvements
    - Format Markdown prêt pour export Obsidian
    """
    ref_date = target_date or datetime.utcnow().date()
    # Calcul du lundi de la semaine de référence
    week_start = ref_date - timedelta(days=ref_date.weekday())
    week_end = week_start + timedelta(days=6)
    prev_week_start = week_start - timedelta(days=7)
    prev_week_end = week_start - timedelta(days=1)

    quantified = filter_and_quantify_session_logs(logs, user_rules)
    filtered_logs = quantified["logs"]

    curr_logs = []
    prev_logs = []
    for l in filtered_logs:
        d = _parse_date(l)
        if week_start <= d <= week_end:
            curr_logs.append(l)
        elif prev_week_start <= d <= prev_week_end:
            prev_logs.append(l)

    # Métriques semaine courante
    curr_ext_load = sum(float(l.get("recalculated_external_load_au", l.get("external_load_au", 0.0)) or 0.0) for l in curr_logs)
    curr_srpe_load = sum(float(l.get("srpe_load", 0.0) or 0.0) for l in curr_logs)
    curr_tut_retained = sum(float(l.get("retained_tut_sec", l.get("tut_effective_sec", 0.0)) or 0.0) for l in curr_logs)
    curr_skill_sec = sum(float(l.get("skill_volume_sec", 0.0) or 0.0) for l in curr_logs)
    curr_reps = sum(int(l.get("reps", 0) or 0) for l in curr_logs)
    sessions_count = len(curr_logs)

    # Métriques semaine précédente pour delta
    prev_ext_load = sum(float(l.get("recalculated_external_load_au", l.get("external_load_au", 0.0)) or 0.0) for l in prev_logs)
    delta_load = curr_ext_load - prev_ext_load
    delta_pct = ((delta_load / prev_ext_load) * 100.0) if prev_ext_load > 0 else 0.0

    # Répartition par famille
    family_breakdown: Dict[str, Dict[str, float]] = {
        "Planche / Poussée": {"tut_sec": 0.0, "load_au": 0.0, "reps": 0},
        "Front Lever / Tirage": {"tut_sec": 0.0, "load_au": 0.0, "reps": 0},
        "Handstand / Équilibre": {"tut_sec": 0.0, "load_au": 0.0, "reps": 0},
        "Dynamique": {"tut_sec": 0.0, "load_au": 0.0, "reps": 0},
    }

    for l in curr_logs:
        exo = str(l.get("exercise", ""))
        exo_type = str(l.get("exercise_type", "isometric"))
        fam = _get_movement_family(exo, exo_type)
        if fam not in family_breakdown:
            fam = "Planche / Poussée"
        tut = float(l.get("tut_effective_sec", 0.0) or 0.0)
        reps = int(l.get("reps", 0) or 0)
        load = float(l.get("recalculated_external_load_au", l.get("external_load_au", 0.0)) or 0.0)
        family_breakdown[fam]["tut_sec"] += tut
        family_breakdown[fam]["load_au"] += load
        family_breakdown[fam]["reps"] += reps

    # Contexte athlète
    ath_name = str(athlete_user.get("full_name") or athlete_user.get("username", "Athlète"))
    ath_bw = float(athlete_user.get("bodyweight_kg", 70.0) or 70.0)

    # Génération du rapport Markdown Obsidian
    start_str = week_start.strftime("%d/%m/%Y")
    end_str = week_end.strftime("%d/%m/%Y")
    delta_str = f"{delta_load:+.1f} AU ({delta_pct:+.1f}%)" if prev_ext_load > 0 else "Première référence"

    md_lines = [
        f"# 📅 Bilan Hebdomadaire CaliPerf — Semaine du {start_str} au {end_str}",
        f"",
        f"- **Athlète :** {ath_name} ({ath_bw:.1f} kg)",
        f"- **Séances réalisées :** {sessions_count}",
        f"- **Charge mécanique totale :** {curr_ext_load:.1f} AU ({delta_str} vs S-1)",
        f"- **Charge ressentie (sRPE) :** {curr_srpe_load:.0f} AU",
        f"- **Temps sous tension effectif :** {curr_tut_retained:.1f} s",
        f"- **Volume Technique & Équilibre (Handstand) :** {curr_skill_sec / 60.0:.1f} min ({curr_skill_sec:.0f} s)",
        f"",
        f"## 📊 Répartition par Chaîne / Famille de Mouvements",
        f"",
    ]
    for fam, stats in family_breakdown.items():
        if fam == "Dynamique":
            md_lines.append(f"- **{fam} :** {int(stats['reps'])} répétitions ({stats['load_au']:.1f} AU)")
        elif fam == "Handstand / Équilibre":
            md_lines.append(f"- **{fam} :** {stats['tut_sec']:.1f} s ({stats['tut_sec']/60.0:.1f} min) — *Exclu du risque mécanique*")
        else:
            md_lines.append(f"- **{fam} :** {stats['tut_sec']:.1f} s de maintien ({stats['load_au']:.1f} AU)")

    md_lines.append("")
    md_lines.append(f"*Généré automatiquement par CaliPerf Pro le {datetime.now().strftime('%d/%m/%Y à %H:%M')}.*")
    markdown_content = "\n".join(md_lines)

    return {
        "week_start": week_start,
        "week_end": week_end,
        "athlete_name": ath_name,
        "athlete_bw": ath_bw,
        "sessions_count": sessions_count,
        "external_load_au": round(curr_ext_load, 1),
        "prev_load_au": round(prev_ext_load, 1),
        "delta_load": round(delta_load, 1),
        "delta_pct": round(delta_pct, 1),
        "tut_retained_sec": round(curr_tut_retained, 1),
        "skill_volume_sec": round(curr_skill_sec, 1),
        "skill_volume_min": round(curr_skill_sec / 60.0, 1),
        "reps_total": curr_reps,
        "srpe_load": round(curr_srpe_load, 1),
        "family_breakdown": family_breakdown,
        "markdown_content": markdown_content,
    }


def save_weekly_summary_to_obsidian(
    summary: Dict[str, Any],
    vault_path: str = r"C:\Users\33686\Documents\MonCerveau",
) -> Optional[str]:
    """Sauvegarde le bilan hebdomadaire dans le dossier 01-Caliperf/Bilans-Hebdomadaires/ du coffre Obsidian."""
    if not os.path.isdir(vault_path):
        return None

    target_dir = os.path.join(vault_path, "01-Caliperf", "Bilans-Hebdomadaires")
    os.makedirs(target_dir, exist_ok=True)

    w_start = summary["week_start"]
    safe_name = "".join(c if c.isalnum() else "_" for c in str(summary.get("athlete_name", "Athlete"))).strip("_")
    filename = f"Bilan-{w_start.strftime('%Y-%m-%d')}-{safe_name}.md"
    file_path = os.path.join(target_dir, filename)

    with open(file_path, "w", encoding="utf-8") as f:
        f.write(summary["markdown_content"])

    return file_path
