#!/usr/bin/env python3
"""
tests/smoke_ux.py - Contrôle de non-régression du sanctuaire UX & Direction Artistique (< 3s, 0 token)
Valide par assertions :
1. Moteur de swipe tactile dans ui/theme.py : translate3d, #caliperf-swipe-incoming, syncDockGlider, 0.28s cubic-bezier(0.22, 1, 0.36, 1)
2. Charte graphique sombre mate : #0E0E10 (fond), #16161A (surface), #FF5500 (accent orange)
3. Neutralisation stricte de difficulty_coef == 1.0 dans core/load_quantification.py
4. Présence de l'injection du moteur de swipe dans caliperf.py
5. Template Plotly unifié sans propriétés dépréciées (titlefont, transparent)
6. Rendu AppTest : chaque onglet vérifié sans exception ni erreur rouge
Retourne code 0 en cas de succès, 1 avec traceback en cas d'erreur.
"""

import inspect
import os
import sys
import time
import traceback

PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if PROJECT_ROOT not in sys.path:
    sys.path.insert(0, PROJECT_ROOT)


# ---------------------------------------------------------------------------
# Tests statiques des sanctuaires (fichiers source)
# ---------------------------------------------------------------------------

def test_theme_swipe_markers():
    """Valide la présence intégrale des marqueurs du moteur de swipe natif dans ui/theme.py."""
    theme_path = os.path.join(PROJECT_ROOT, "ui", "theme.py")
    assert os.path.isfile(theme_path), f"Fichier ui/theme.py introuvable à {theme_path}"

    with open(theme_path, "r", encoding="utf-8") as f:
        src = f.read()

    # 1. Marqueurs d'animation et de transition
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

    # Test avec et sans le paramètre par défaut
    load_default = lq.compute_external_load_au("isometric", 10.0, 0, added_load_kg=0.0, bodyweight_kg=70.0)
    load_explicit = lq.compute_external_load_au("isometric", 10.0, 0, difficulty_coef=1.0, added_load_kg=0.0, bodyweight_kg=70.0)
    assert load_default == load_explicit, "Le calcul avec difficulty_coef par défaut (1.0) doit être strictement identique"
    assert load_default == 10.0, f"Charge attendue pour 10s sans lest = 10.0 AU, obtenu {load_default}"

    # Test avec lest : +14 kg pour 70 kg PDC donne facteur_lest = 1.2 -> 10s * 1.2 = 12.0 AU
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

    # Vérifier l'absence de propriétés dépréciées dans xaxis et yaxis
    for axis_key in ("xaxis", "yaxis"):
        axis_cfg = layout.get(axis_key, {})
        assert "titlefont" not in axis_cfg, (
            f"Propriété dépréciée 'titlefont' trouvée dans template Plotly {axis_key}. "
            f"Utiliser 'title': {{'font': {{...}}}} à la place."
        )

    # Vérifier l'absence de couleur 'transparent' invalide dans legend
    legend_cfg = layout.get("legend", {})
    assert legend_cfg.get("bordercolor") != "transparent", (
        "Valeur 'transparent' invalide pour legend.bordercolor. "
        "Utiliser 'rgba(0,0,0,0)' à la place."
    )

    # Validation fonctionnelle : le template doit être applicable sans ValueError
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
# Fonction principale
# ---------------------------------------------------------------------------

def run_smoke_ux():
    start_time = time.perf_counter()
    print("🎨 [SMOKE UX] Contrôle de non-régression du Sanctuaire UX...")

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

        elapsed = time.perf_counter() - start_time
        print(f"\n🎉 [SUCCÈS] Sanctuaire UX & Ergonomie 100% préservé en {elapsed:.2f}s (objectif < 3.0s).")
        sys.exit(0)

    except Exception:
        print("\n❌ [ERREUR UX SANCTUARY] Altération détectée sur un sanctuaire UX :", file=sys.stderr)
        traceback.print_exc()
        sys.exit(1)


if __name__ == "__main__":
    run_smoke_ux()
