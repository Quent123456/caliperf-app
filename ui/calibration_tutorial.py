"""
ui/calibration_tutorial.py
Fiche tutorielle standardisée pour la calibration 3D dans CaliPerf.
Affiche une boîte de dialogue modale native (@st.dialog) guidant l'enregistrement
des figures de référence (Face, 3/4, Profil) et les 5 règles optiques fondamentales.
"""

import streamlit as st
from ui.theme import lucide_icon, render_html


def _build_tutorial_content():
    """Génère le contenu pédagogique du protocole de prise de vue."""
    ico_tgt = lucide_icon("target", color="#FF5500", size=15)
    render_html(f"""
        <div class="cali-card-accent" style="padding: 10px 14px; margin-bottom: 1rem;">
            <p style="margin: 0; font-size: 0.86rem; color: #F4F4F6; line-height: 1.45;">
                {ico_tgt} <b>Objectif :</b> Standardiser la prise de vue afin que les mesures d'angles articulaires
                soient reproductibles et identiques quel que soit le smartphone utilisé.
            </p>
        </div>
    """)

    st.markdown("#### Les 3 angles obligatoires par figure")
    c1, c2, c3 = st.columns(3)

    with c1:
        with st.container(border=True):
            render_html("""
                <div style="text-align:center;">
                    <h4 style="margin:4px 0; font-size:0.9rem; color:#FF5500;">Face (0°)</h4>
                    <p style="font-size:0.78rem; color:#8E8E98; margin:0;">
                        Symétrie des épaules, écartement des bras et rotation du buste.
                    </p>
                </div>
            """)

    with c2:
        with st.container(border=True):
            render_html("""
                <div style="text-align:center;">
                    <h4 style="margin:4px 0; font-size:0.9rem; color:#F4F4F6;">Trois-quarts (45°)</h4>
                    <p style="font-size:0.78rem; color:#8E8E98; margin:0;">
                        Vue d'ensemble : profondeur coudes, hanches et tronc.
                    </p>
                </div>
            """)

    with c3:
        with st.container(border=True):
            render_html("""
                <div style="text-align:center;">
                    <h4 style="margin:4px 0; font-size:0.9rem; color:#8E8E98;">Profil strict (90°)</h4>
                    <p style="font-size:0.78rem; color:#8E8E98; margin:0;">
                        Inclinaison du buste, extension des hanches et alignement.
                    </p>
                </div>
            """)

    render_html("""
        <div style="padding: 8px 12px; background: #16161A; border: 1px solid #2A2A32; border-radius: 5px; margin: 8px 0 16px 0; font-size:0.82rem; color:#F4F4F6;">
            <b>Protocole d'enregistrement :</b>
            <b>3 à 5 secondes</b> de tenue stricte pour les figures isométriques •
            <b>2 à 3 répétitions propres</b> pour les mouvements dynamiques.
        </div>
    """)

    st.markdown("#### Les 5 règles de prise de vue")
    r1, r2 = st.columns(2)

    with r1:
        with st.container(border=True):
            st.markdown("##### 1. Zoom / Focale")
            st.markdown(
                "- **Zoom 1.0x strict** (capteur principal).\n"
                "- **Pas d'ultra-grand angle (0.5x)** : les déformations faussent la lecture des angles."
            )

        with st.container(border=True):
            st.markdown("##### 2. Distance & Cadrage")
            st.markdown(
                "- **Distance : 2,5 à 4 mètres** (3 à 4 pas du smartphone).\n"
                "- Le corps entier doit occuper **60 % à 80 % du cadre**, de la tête aux pieds."
            )

        with st.container(border=True):
            st.markdown("##### 3. Cadence vidéo (FPS)")
            st.markdown(
                "- **30 ou 60 FPS constants**.\n"
                "- Évitez les ralentis extrêmes (120/240 FPS) ou modes nuit automatiques."
            )

    with r2:
        with st.container(border=True):
            st.markdown("##### 4. Hauteur & Stabilité")
            st.markdown(
                "- **Hauteur bassin recommandée** sur support fixe.\n"
                "- Au sol (parallettes) accepté tant que tout le corps reste cadré."
            )

        with st.container(border=True):
            st.markdown("##### 5. Tenue, Éclairage & Reflets")
            st.markdown(
                "- Vêtements près du corps contrastant avec l'arrière-plan.\n"
                "- Éclairage uniforme, **sans contre-jour ni miroir** dans le champ."
            )

    st.info(
        "**Rappel Coach :** La précision de reconnaissance et de mesure de dérive dépend directement de la netteté de vos vidéos de référence."
    )

    if st.button("J'ai compris", type="primary", use_container_width=True, key="btn_close_tuto_modal"):
        st.rerun()


if hasattr(st, "dialog"):
    @st.dialog("Guide de prise de vue — Figures de référence", width="large")
    def open_calibration_tutorial():
        """Ouvre la fenêtre modale du protocole de prise de vue."""
        _build_tutorial_content()
else:
    def open_calibration_tutorial():
        """Fallback si st.dialog n'est pas présent."""
        with st.container(border=True):
            st.subheader("Guide de prise de vue")
            _build_tutorial_content()


def render_tutorial_button(key: str = "btn_tuto_calibration_3d"):
    """Rend un bouton discret permettant d'ouvrir le guide de prise de vue."""
    if st.button("Guide de prise de vue", key=key, use_container_width=True, type="secondary"):
        open_calibration_tutorial()
