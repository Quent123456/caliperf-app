#!/usr/bin/env python3
"""
tests/smoke_visual.py - Vérification visuelle & rendu Streamlit (AppTest & Playwright)
Valide l'intégrité de CaliPerf :
1. Absence totale d'exceptions (at.exception) et d'erreurs rouges (at.error) via AppTest.
2. Rendu effectif des vues principales (Accueil, Auth, Stats & ACWR, Studio, Calibrage 3D, Athlètes, Réglages).
3. Isolation sur base SQLite temporaire nettoyée.
4. Mode optionnel --screenshot pour capturer en mobile (390x844) et desktop (1440x900) via Playwright si installé.
"""

import os
import sys

# Empêcher OpenBLAS d'épuiser les allocations mémoire / threads sous Windows
os.environ["OPENBLAS_NUM_THREADS"] = "1"
os.environ["OMP_NUM_THREADS"] = "1"
os.environ["MKL_NUM_THREADS"] = "1"
os.environ["NUMEXPR_NUM_THREADS"] = "1"

import socket
import subprocess
import tempfile
import time
from datetime import datetime

PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if PROJECT_ROOT not in sys.path:
    sys.path.insert(0, PROJECT_ROOT)


def find_free_port() -> int:
    """Trouve un port TCP libre sur la machine locale."""
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("", 0))
        s.listen(1)
        return int(s.getsockname()[1])


def run_apptest_views(app_path: str, db_url: str):
    """Exécute les rendus AppTest sur chaque vue principale de l'application."""
    from streamlit.testing.v1 import AppTest
    import core.database as db

    print("  🔍 Initialisation du banc d'essai AppTest...")
    # 1. Ensemencement rapide de la base temporaire
    db.ensure_database_initialized(db_url)
    ok_c, _, coach = db.register_user_sql(
        username=f"vis_coach_{os.getpid()}",
        password="CoachPassword123",
        role="coach",
        full_name="Coach Visual Smoke",
        bodyweight_kg=75.0,
        db_url=db_url,
    )
    if not ok_c or not coach:
        raise RuntimeError("Impossible de créer le profil coach pour le test visuel.")

    coach_id = int(coach["id"])
    ok_a, _, athlete = db.create_athlete_for_coach(
        coach_id=coach_id,
        full_name="Athlète Visual Smoke",
        username=f"vis_ath_{os.getpid()}",
        password="AthletePassword123",
        bodyweight_kg=68.0,
        freq="4x / semaine",
        goal="Contrôle Rendu UI",
        db_url=db_url,
    )
    athlete_id = int(athlete["id"]) if athlete else coach_id

    # Enregistrer une séance avec difficulty_coef = 1.0 strict
    db.create_training_log(
        athlete_id=athlete_id,
        coach_id=coach_id,
        exercise="Planche",
        exercise_type="isometric",
        reps=0,
        tut_effective_sec=12.0,
        added_load_kg=0.0,
        bodyweight_kg=68.0,
        difficulty_coef=1.0,
        external_load_au=816.0,
        rpe=7.5,
        srpe_load=90.0,
        notes="Séance test visuel",
        date_dt=datetime.now(),
        db_url=db_url,
    )

    # 2. Instanciation AppTest
    at = AppTest.from_file(app_path, default_timeout=30)

    # Étape A : Page d'atterrissage (Landing)
    print("  ✅ 1. Rendu Landing Page (Non connecté)")
    at.run()
    _assert_no_errors(at, "Landing Page")

    # Étape B : Portail d'authentification
    print("  ✅ 2. Rendu Portail d'Authentification")
    at.session_state["app_entered"] = True
    at.run()
    _assert_no_errors(at, "Portail Auth")

    # Connecter le coach
    at.session_state["current_user"] = coach

    # Étape C : Tableau de bord Stats & ACWR
    print("  ✅ 3. Rendu Vue 'Stats & ACWR'")
    at.session_state["active_tab"] = "📊 Stats & ACWR"
    at.run()
    _assert_no_errors(at, "Stats & ACWR")

    # Étape D : Studio Vidéo
    print("  ✅ 4. Rendu Vue 'Studio'")
    at.session_state["active_tab"] = "🎥 Studio"
    at.run()
    _assert_no_errors(at, "Studio Vidéo")

    # Étape E : Calibrage 3D
    print("  ✅ 5. Rendu Vue 'Calibrage 3D'")
    at.session_state["active_tab"] = "📐 Calibrage 3D"
    at.run()
    _assert_no_errors(at, "Calibrage 3D")

    # Étape F : Onglet Athlètes
    print("  ✅ 6. Rendu Vue 'Athlètes'")
    at.session_state["active_tab"] = "👥 Athlètes"
    at.run()
    _assert_no_errors(at, "Gestion Athlètes")

    # Étape G : Onglet Réglages
    print("  ✅ 7. Rendu Vue 'Réglages'")
    at.session_state["active_tab"] = "⚙️ Réglages"
    at.run()
    _assert_no_errors(at, "Réglages & Exports")

    # Étape H : Onglet Vidéo Directe
    print("  ✅ 8. Rendu Vue 'Vidéo'")
    at.session_state["active_tab"] = "📹 Vidéo"
    at.run()
    _assert_no_errors(at, "Vidéo Directe")


def _assert_no_errors(at, view_name: str):
    """Vérifie l'absence absolue d'exceptions ou d'erreurs Streamlit."""
    if len(at.exception) > 0:
        err_msg = "\n".join(str(e) for e in at.exception)
        raise AssertionError(f"[{view_name}] Exception détectée dans AppTest :\n{err_msg}")
    if len(at.error) > 0:
        err_msg = "\n".join(str(e.value) for e in at.error)
        raise AssertionError(f"[{view_name}] Erreur rouge (st.error) détectée dans AppTest :\n{err_msg}")


def run_screenshot_inspection(app_path: str, db_url: str):
    """Démarre Streamlit et capture en mobile (390x844) et desktop (1440x900) via Playwright."""
    try:
        from playwright.sync_api import sync_playwright
    except (ImportError, ModuleNotFoundError):
        print("\n  ℹ️ [INFO Playwright] Option --screenshot demandée mais Playwright n'est pas installé.")
        print("     Pour activer la capture réelle : pip install playwright && playwright install chromium")
        print("     Validation AppTest maintenue au vert (zéro régression).")
        return

    port = find_free_port()
    env = os.environ.copy()
    env["DATABASE_URL"] = db_url

    cmd = [
        sys.executable,
        "-m",
        "streamlit",
        "run",
        app_path,
        f"--server.port={port}",
        "--server.headless=true",
        "--browser.gatherUsageStats=false",
    ]

    print(f"\n  🚀 Démarrage Streamlit pour inspection visuelle sur port {port}...")
    proc = subprocess.Popen(cmd, env=env, stdout=subprocess.PIPE, stderr=subprocess.PIPE)

    temp_screenshots = []
    try:
        # Attente que le serveur réponde
        target_url = f"http://localhost:{port}"
        started = False
        import urllib.request
        for _ in range(30):
            time.sleep(0.5)
            try:
                with urllib.request.urlopen(f"{target_url}/_stcore/health", timeout=1) as resp:
                    if resp.status == 200:
                        started = True
                        break
            except Exception:
                pass

        if not started:
            raise RuntimeError(f"Le serveur Streamlit n'a pas répondu sur {target_url} après 15 secondes.")

        print("  📸 Capture des résolutions mobile et desktop via Playwright...")
        with sync_playwright() as p:
            browser = p.chromium.launch(headless=True)

            # 1. Rendu Mobile (iPhone 12/13/14 : 390x844)
            page_mobile = browser.new_page(viewport={"width": 390, "height": 844})
            page_mobile.goto(target_url, wait_until="networkidle")
            page_mobile.wait_for_timeout(1000)

            mobile_path = os.path.join(tempfile.gettempdir(), f"caliperf_mobile_390x844_{os.getpid()}.png")
            page_mobile.screenshot(path=mobile_path, full_page=False)
            temp_screenshots.append(mobile_path)

            if not os.path.exists(mobile_path) or os.path.getsize(mobile_path) < 1000:
                raise AssertionError(f"Échec capture mobile {mobile_path}")
            print(f"    📱 Capture mobile validée ({os.path.getsize(mobile_path)} octets)")

            # 2. Rendu Desktop (1440x900)
            page_desktop = browser.new_page(viewport={"width": 1440, "height": 900})
            page_desktop.goto(target_url, wait_until="networkidle")
            page_desktop.wait_for_timeout(1000)

            desktop_path = os.path.join(tempfile.gettempdir(), f"caliperf_desktop_1440x900_{os.getpid()}.png")
            page_desktop.screenshot(path=desktop_path, full_page=False)
            temp_screenshots.append(desktop_path)

            if not os.path.exists(desktop_path) or os.path.getsize(desktop_path) < 1000:
                raise AssertionError(f"Échec capture desktop {desktop_path}")
            print(f"    💻 Capture desktop validée ({os.path.getsize(desktop_path)} octets)")

            browser.close()

    finally:
        # Arrêt propre du serveur Streamlit
        proc.terminate()
        try:
            proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            proc.kill()

        # Nettoyage strict des captures temporaires
        for shot in temp_screenshots:
            if os.path.exists(shot):
                try:
                    os.remove(shot)
                except Exception:
                    pass
        print("  🧹 Captures temporaires nettoyées avec succès.")


def main():
    start_time = time.time()
    print("🎨 [SMOKE VISUAL] Démarrage de la vérification de rendu Streamlit...")

    # Ciblage de app.py ou caliperf.py
    app_path = os.path.join(PROJECT_ROOT, "app.py")
    if not os.path.exists(app_path):
        app_path = os.path.join(PROJECT_ROOT, "caliperf.py")

    # Base SQLite temporaire isolée
    temp_dir = tempfile.gettempdir()
    temp_db = os.path.join(temp_dir, f"caliperf_smoke_vis_{os.getpid()}_{int(time.time())}.db")
    db_url = f"sqlite:///{temp_db}"
    os.environ["DATABASE_URL"] = db_url

    try:
        # 1. Vérification des 7 vues via AppTest
        run_apptest_views(app_path, db_url)

        # 2. Mode optionnel screenshot
        if "--screenshot" in sys.argv:
            run_screenshot_inspection(app_path, db_url)

        duration = time.time() - start_time
        print(f"\n🎉 [SUCCÈS] Vérification visuelle validée à 100% en {duration:.2f}s (zéro erreur rouge).")
        sys.exit(0)

    except Exception as exc:
        print(f"\n❌ [ÉCHEC VISUEL] Erreur détectée : {exc}")
        import traceback
        traceback.print_exc()
        sys.exit(1)

    finally:
        # Nettoyage de la base temporaire
        if os.path.exists(temp_db):
            try:
                os.remove(temp_db)
            except Exception:
                pass


if __name__ == "__main__":
    main()
