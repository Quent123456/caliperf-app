#!/usr/bin/env python3
"""
tests/smoke_ux.py - Contrôle de non-régression du sanctuaire UX, DA & Rendu Streamlit AppTest.
Valide par assertions :
1. Moteur de swipe tactile dans ui/theme.py : translate3d, #caliperf-swipe-incoming, syncDockGlider, 0.28s cubic-bezier(0.22, 1, 0.36, 1)
2. Charte graphique sombre mate : #0E0E10 (fond), #16161A (surface), #FF5500 (accent orange)
3. Neutralisation stricte de difficulty_coef == 1.0 dans core/load_quantification.py
4. Présence de l'injection du moteur de swipe dans caliperf.py
5. Template Plotly unifié sans propriétés dépréciées (titlefont, transparent)
6. Rendu AppTest de TOUS les onglets sur profil avec données (Élève Démo) ET profil vide (0 séance) :
   - assert not at.exception (traceback détaillé)
   - assert not at.error (aucun bandeau rouge)
   - aucune chaîne "Traceback", "ValueError", "NameError", "NaN" dans les textes rendus.
Retourne code 0 en cas de succès, 1 avec traceback en cas d'erreur.
"""

import inspect
import os
import sys
import tempfile
import time
import traceback
from datetime import datetime

# Empêcher OpenBLAS d'épuiser les allocations mémoire / threads sous Windows
os.environ["OPENBLAS_NUM_THREADS"] = "1"
os.environ["OMP_NUM_THREADS"] = "1"
os.environ["MKL_NUM_THREADS"] = "1"
os.environ["NUMEXPR_NUM_THREADS"] = "1"

PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if PROJECT_ROOT not in sys.path:
    sys.path.insert(0, PROJECT_ROOT)


# ---------------------------------------------------------------------------
# 1. Tests statiques des sanctuaires (fichiers source)
# ---------------------------------------------------------------------------

def test_theme_swipe_markers():
    """Valide la présence intégrale des marqueurs du moteur de swipe natif dans ui/theme.py."""
    theme_path = os.path.join(PROJECT_ROOT, "ui", "theme.py")
    assert os.path.isfile(theme_path), f"Fichier ui/theme.py introuvable à {theme_path}"

    with open(theme_path, "r", encoding="utf-8") as f:
        src = f.read()

    assert "translate3d" in src, "Marqueur matériel 'translate3d' manquant dans ui/theme.py"
    assert "#caliperf-swipe-incoming" in src, "Panneau '#caliperf-swipe-incoming' manquant dans ui/theme.py"
    assert "syncDockGlider" in src, "Fonction de synchronisation 'syncDockGlider' manquante dans ui/theme.py"
    assert "0.28s cubic-bezier(0.22, 1, 0.36, 1)" in src, "Timing d'animation '0.28s cubic-bezier(0.22, 1, 0.36, 1)' altéré"


def test_theme_palette():
    """Valide les couleurs de base de la charte sombre mate."""
    theme_path = os.path.join(PROJECT_ROOT, "ui", "theme.py")
    with open(theme_path, "r", encoding="utf-8") as f:
        src_upper = f.read().upper()

    assert "#0E0E10" in src_upper, "Couleur de fond '#0E0E10' manquante dans ui/theme.py"
    assert "#16161A" in src_upper, "Couleur de carte '#16161A' manquante dans ui/theme.py"
    assert "#FF5500" in src_upper, "Couleur d'accentuation '#FF5500' manquante dans ui/theme.py"


def test_difficulty_coef_sanctuary():
    """Valide que difficulty_coef est figé à 1.0 (multiplicateurs de difficulté retirés)."""
    import core.load_quantification as lq

    sig = inspect.signature(lq.compute_external_load_au)
    assert "difficulty_coef" in sig.parameters, "Paramètre 'difficulty_coef' manquant dans compute_external_load_au"
    def_val = sig.parameters["difficulty_coef"].default
    assert def_val == 1.0, f"Le coefficient de difficulté par défaut doit être 1.0, trouvé {def_val}"

    load_default = lq.compute_external_load_au("isometric", 10.0, 0, added_load_kg=0.0, bodyweight_kg=70.0)
    load_explicit = lq.compute_external_load_au("isometric", 10.0, 0, difficulty_coef=1.0, added_load_kg=0.0, bodyweight_kg=70.0)
    assert load_default == load_explicit, "Le calcul avec difficulty_coef par défaut (1.0) doit être strictement identique"
    assert load_default == 10.0, f"Charge attendue pour 10s sans lest = 10.0 AU, obtenu {load_default}"

    load_lest = lq.compute_external_load_au("isometric", 10.0, 0, added_load_kg=14.0, bodyweight_kg=70.0)
    assert load_lest == 12.0, f"Charge attendue avec lest = 12.0 AU, obtenu {load_lest}"


def test_app_swipe_injection():
    """Valide que le routeur caliperf.py injecte bien le moteur de swipe."""
    app_path = os.path.join(PROJECT_ROOT, "caliperf.py")
    assert os.path.isfile(app_path), f"Fichier caliperf.py introuvable à {app_path}"

    with open(app_path, "r", encoding="utf-8") as f:
        app_src = f.read()

    assert "inject_swipe_engine" in app_src, "L'appel à 'inject_swipe_engine()' doit être présent dans caliperf.py"


def test_plotly_template_valid():
    """Valide que le template Plotly unifié ne contient aucune propriété dépréciée."""
    from ui.theme import get_plotly_matte_template

    tmpl = get_plotly_matte_template()
    layout = tmpl.get("layout", {})

    for axis_key in ("xaxis", "yaxis"):
        axis_cfg = layout.get(axis_key, {})
        assert "titlefont" not in axis_cfg, (
            f"Propriété dépréciée 'titlefont' trouvée dans template Plotly {axis_key}."
        )

    legend_cfg = layout.get("legend", {})
    assert legend_cfg.get("bordercolor") != "transparent", (
        "Valeur 'transparent' invalide pour legend.bordercolor. Utiliser 'rgba(0,0,0,0)'."
    )

    try:
        import plotly.graph_objects as go
        fig = go.Figure()
        fig.add_trace(go.Bar(x=["T1"], y=[1.0], name="test"))
        fig.update_layout(
            template=tmpl,
            barmode="group",
            height=200,
            yaxis=dict(title="Test (AU)", gridcolor="#263038"),
        )
    except (ValueError, TypeError) as e:
        raise AssertionError(f"Template Plotly invalide : {e}") from e


# ---------------------------------------------------------------------------
# 2. Test dynamique AppTest de TOUS les onglets
# ---------------------------------------------------------------------------

def _check_rendered_texts(at, tab_name: str, profile_desc: str):
    """Vérifie qu'aucune chaîne d'erreur brute ou anormale n'apparaît dans les textes rendus."""
    texts = []
    for attr in ("markdown", "caption", "text", "info", "warning", "error", "success", "code"):
        elements = getattr(at, attr, [])
        for el in elements:
            val = getattr(el, "value", "")
            if val:
                texts.append(str(val))

    all_rendered = " ".join(texts)
    forbidden = ["Traceback", "ValueError", "NameError", "NaN"]
    for word in forbidden:
        if word in all_rendered:
            # Exception autorisée si le mot est dans un titre ou un commentaire explicite non-erreur
            # mais ici aucun widget ne doit contenir ces marqueurs de crash
            raise AssertionError(
                f"[{tab_name} | {profile_desc}] Mot suspect '{word}' détecté dans les textes rendus Streamlit !\n"
                f"Extrait : {all_rendered[:400]}"
            )


def test_apptest_all_tabs_and_profiles():
    """Teste dynamiquement tous les onglets de l'application via AppTest sur deux profils."""
    from streamlit.testing.v1 import AppTest
    import core.database as db

    temp_db_fd, temp_db_path = tempfile.mkstemp(suffix=".db")
    os.close(temp_db_fd)
    db_url = "sqlite:///" + temp_db_path.replace("\\", "/")
    os.environ["DATABASE_URL"] = db_url

    try:
        db.ensure_database_initialized(db_url)

        # Création du coach et de deux profils (avec données vs vide)
        pid = os.getpid()
        ok_c, _, coach = db.register_user_sql(
            username=f"coach_ux_{pid}",
            password="CoachPassword123",
            role="coach",
            full_name="Coach UX Test",
            bodyweight_kg=75.0,
            db_url=db_url,
        )
        assert ok_c and coach, "Échec création coach de test AppTest"
        coach_id = int(coach["id"])

        ok_a1, _, ath_data = db.create_athlete_for_coach(
            coach_id=coach_id,
            full_name="Élève Démo (Données)",
            username=f"ath_demo_{pid}",
            password="AthletePassword123",
            bodyweight_kg=70.0,
            freq="4x / semaine",
            goal="Planche & Front Lever",
            db_url=db_url,
        )
        assert ok_a1 and ath_data, "Échec création élève démo"

        ok_a2, _, ath_empty = db.create_athlete_for_coach(
            coach_id=coach_id,
            full_name="Élève Débutant (0 séance)",
            username=f"ath_empty_{pid}",
            password="AthletePassword123",
            bodyweight_kg=65.0,
            freq="3x / semaine",
            goal="Prise en main",
            db_url=db_url,
        )
        assert ok_a2 and ath_empty, "Échec création élève vide"

        # Enregistrement d'une séance pour ath_data
        db.create_training_log(
            athlete_id=int(ath_data["id"]),
            coach_id=coach_id,
            exercise="Planche",
            exercise_type="isometric",
            reps=0,
            tut_effective_sec=12.0,
            added_load_kg=0.0,
            bodyweight_kg=70.0,
            difficulty_coef=1.0,
            external_load_au=840.0,
            rpe=8.0,
            srpe_load=96.0,
            notes="Séance test smoke UX",
            date_dt=datetime.utcnow(),
            db_url=db_url,
        )

        app_file = os.path.join(PROJECT_ROOT, "caliperf.py")
        at = AppTest.from_file(app_file, default_timeout=30)
        at.session_state["app_entered"] = True
        at.session_state["current_user"] = coach

        # Détection dynamique des onglets
        tabs = [
            "🎥 Studio",
            "📐 Calibrage 3D",
            "📊 Stats & ACWR",
            "👥 Athlètes",
            "⚙️ Réglages",
            "📹 Vidéo",
        ]

        test_profiles = [
            (ath_data, "Élève Démo (avec données)"),
            (ath_empty, "Élève Vide (0 séance)"),
        ]

        for athlete_prof, prof_desc in test_profiles:
            ath_id = int(athlete_prof["id"])
            at.session_state["active_athlete_id"] = ath_id
            at.session_state["selected_athlete_id"] = ath_id

            for tab in tabs:
                at.session_state["active_tab"] = tab
                at.run()

                # 1. Vérification absence d'exception
                if len(at.exception) > 0:
                    tracebacks = "\n".join(str(e) for e in at.exception)
                    raise AssertionError(
                        f"❌ [EXCEPTION] dans l'onglet '{tab}' pour le profil '{prof_desc}' :\n{tracebacks}"
                    )

                # 2. Vérification absence d'erreur rouge
                if len(at.error) > 0:
                    errors = "\n".join(str(e.value) for e in at.error)
                    raise AssertionError(
                        f"❌ [ERREUR ROUGE] dans l'onglet '{tab}' pour le profil '{prof_desc}' :\n{errors}"
                    )

                # 3. Vérification des textes rendus
                _check_rendered_texts(at, tab, prof_desc)

                if tab == "📹 Vidéo":
                    at.radio(key="video_tab_purpose_mode").set_value("Calibration").run()
                    if len(at.exception) > 0:
                        tracebacks = "\n".join(str(e) for e in at.exception)
                        raise AssertionError(
                            f"❌ [EXCEPTION] dans l'onglet '{tab} (Calibration)' pour le profil '{prof_desc}' :\n{tracebacks}"
                        )
                    if len(at.error) > 0:
                        errors = "\n".join(str(e.value) for e in at.error)
                        raise AssertionError(
                            f"❌ [ERREUR ROUGE] dans l'onglet '{tab} (Calibration)' pour le profil '{prof_desc}' :\n{errors}"
                        )
                    _check_rendered_texts(at, f"{tab} (Calibration)", prof_desc)
                    at.radio(key="video_tab_purpose_mode").set_value("Charge automatique").run()

    finally:
        # Nettoyage SQLite temporaire
        if os.path.isfile(temp_db_path):
            try:
                os.remove(temp_db_path)
            except Exception:
                pass


def test_video_recorder_viewport_and_trim():
    """Vérifie le cadrage plein capteur (sans bandes noires) et le rognage temporel."""
    recorder_html_path = os.path.join(PROJECT_ROOT, "ui", "camera_recorder", "index.html")
    assert os.path.isfile(recorder_html_path), "ui/camera_recorder/index.html introuvable."
    with open(recorder_html_path, "r", encoding="utf-8") as fh:
        html_src = fh.read()

    for marker in (
        "syncViewportToVideo",
        "is-portrait",
        "trim-panel",
        "trim-start-range",
        "trim-end-range",
        "btn-mark-start",
        "btn-mark-end",
        "btn-preview-trim",
        "trim_applied",
        "trim_start_sec",
        "trim_end_sec",
    ):
        assert marker in html_src, f"Marqueur caméra/rognage absent de index.html : {marker}"

    import cv2
    import numpy as np
    import tempfile
    from core.video_io import probe_video_duration, trim_video_file

    tmp = tempfile.NamedTemporaryFile(delete=False, prefix="caliperf_smoke_trim_", suffix=".mp4")
    tmp_path = tmp.name
    tmp.close()
    try:
        # Vidéo synthétique portrait (180x320) de 4.0s à 30 FPS (120 images)
        writer = cv2.VideoWriter(tmp_path, cv2.VideoWriter_fourcc(*"mp4v"), 30.0, (180, 320))
        assert writer.isOpened(), "Impossible de créer la vidéo synthétique de test."
        for i in range(120):
            frame = np.full((320, 180, 3), i * 2, dtype=np.uint8)
            writer.write(frame)
        writer.release()

        full_dur = probe_video_duration(tmp_path)
        assert 3.8 <= full_dur <= 4.2, f"Durée sondée inattendue : {full_dur}"

        trimmed = trim_video_file(tmp_path, start_sec=1.0, end_sec=3.0, duration_hint=full_dur)
        assert trimmed["ext"] == ".mp4", f"Extension inattendue : {trimmed['ext']}"
        assert trimmed["mime_type"] == "video/mp4"
        assert 55 <= trimmed["frames"] <= 62, f"Nombre d'images rognées inattendu : {trimmed['frames']}"
        assert 1.8 <= trimmed["duration_sec"] <= 2.2, f"Durée rognée inattendue : {trimmed['duration_sec']}"
        assert 28.0 <= trimmed["fps"] <= 32.0, f"FPS rogné inattendu : {trimmed['fps']}"
        assert len(trimmed["data"]) > 1000, "Sortie vidéo rognée trop petite."
    finally:
        if os.path.isfile(tmp_path):
            try:
                os.remove(tmp_path)
            except Exception:
                pass


# ---------------------------------------------------------------------------
# Point d'entrée principal
# ---------------------------------------------------------------------------

def run_smoke_ux():
    start_time = time.perf_counter()
    print("🎨 [SMOKE UX] Contrôle de non-régression du Sanctuaire UX & AppTest...")

    try:
        test_theme_swipe_markers()
        print("  ✅ 1. Moteur de swipe tactile (translate3d, #caliperf-swipe-incoming, syncDockGlider, 0.28s) intact")

        test_theme_palette()
        print("  ✅ 2. Charte sombre mate (#0E0E10, #16161A, #FF5500) validée")

        test_difficulty_coef_sanctuary()
        print("  ✅ 3. Sanctuaire difficulty_coef == 1.0 (charge 10.0 AU sans lest / 12.0 AU avec +14kg) validé")

        test_app_swipe_injection()
        print("  ✅ 4. Injection du moteur de swipe dans caliperf.py confirmée")

        test_plotly_template_valid()
        print("  ✅ 5. Template Plotly unifié valide (zéro propriété dépréciée, rendu fonctionnel)")

        test_apptest_all_tabs_and_profiles()
        print("  ✅ 6. Rendu AppTest de TOUS les onglets validé (profil données + profil vide, 0 exception, 0 erreur rouge)")

        test_video_recorder_viewport_and_trim()
        print("  ✅ 7. Cadrage plein capteur (sans bandes noires) + rognage temporel post-capture validés")

        elapsed = time.perf_counter() - start_time
        print(f"\n🎉 [SUCCÈS] Sanctuaire UX & Rendu AppTest 100% validés en {elapsed:.2f}s.")
        sys.exit(0)

    except Exception:
        print("\n❌ [ERREUR UX SANCTUARY] Altération détectée sur un composant UX :", file=sys.stderr)
        traceback.print_exc()
        sys.exit(1)


if __name__ == "__main__":
    run_smoke_ux()
