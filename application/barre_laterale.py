"""
Le panneau de gauche : ce qui est vrai partout.

Il répond à une question qu'on se pose à toutes les étapes et à laquelle le
notebook ne répond nulle part : **sur quoi suis-je en train de travailler ?**
Il porte la liste des séries, la période, et l'avancement. Tout le reste —
réglages, boutons, résultats — est à droite et change avec l'étape.

Deux colonnes de cases, et elles ne font pas la même chose :

- **Analysée** décide de ce qui est *calculé* aux étapes 4 à 8 ;
- **Affichée** décide de ce qui est *tracé*, et ne recalcule rien.

C'est cette séparation qui permet de calculer douze séries une fois et de
n'en regarder que trois, puis de changer d'avis sans attendre.
"""

from pathlib import Path

import streamlit as st

import etat
from amorce import DOSSIER_APPLICATION


LOGO = DOSSIER_APPLICATION / "static" / "logo_piaf.png"


def _appliquer_action_groupee(session):
    """
    Exécute « Tout afficher » ou « Tout masquer » demandé à l'exécution
    précédente.

    Il faut le faire **avant** de créer les cases : Streamlit refuse qu'on
    écrive la valeur d'un widget déjà instancié dans la même exécution. Les
    boutons se contentent donc de poser un drapeau et de relancer.
    """

    action = st.session_state.pop("action_affichage", None)

    if action is None:
        return

    for cle in session.series:
        st.session_state[f"affichee_{cle}"] = (action == "tout")


def _ligne_serie(serie, teinte, session):
    """
    Une série : son nom, sa couleur, et ses deux cases.
    """

    nom, col_a, col_b = st.columns([6, 2, 2], vertical_alignment="center")

    with nom:
        marque = (
            " <span style='color:#15803D;font-weight:700' title='nettoyée'>"
            "&#10003;</span>" if serie.nettoyee() else ""
        )
        st.markdown(
            f"<div style='line-height:1.25'>"
            f"<span style='display:inline-block;width:9px;height:9px;"
            f"border-radius:50%;background:{teinte};margin-right:7px'></span>"
            f"<span style='font-weight:600;font-size:0.9rem'>"
            f"{serie.colonne}</span>{marque}"
            f"<br><span style='color:#6B736D;font-size:0.72rem;"
            f"padding-left:16px'>{Path(serie.chemin).stem}</span></div>",
            unsafe_allow_html=True,
        )

    with col_a:
        analysee = st.checkbox(
            "Analysée", value=(serie.cle in session.selection),
            key=f"analysee_{serie.cle}", label_visibility="collapsed",
            help=f"Calculer {serie.cle} aux étapes 4 à 8",
        )

    with col_b:
        affichee = st.checkbox(
            "Affichée", value=(serie.cle in session.affichage),
            key=f"affichee_{serie.cle}", label_visibility="collapsed",
            disabled=not analysee,
            help=f"Tracer {serie.cle} sur les graphiques",
        )

    return analysee, affichee


def dessiner():
    """
    Construit la barre latérale et répercute les cases dans la session.
    """

    session = etat.session()

    with st.sidebar:

        entete = st.columns([1, 3], vertical_alignment="center")

        with entete[0]:
            if LOGO.is_file():
                st.image(str(LOGO), width=46)

        with entete[1]:
            st.markdown(
                "<div style='line-height:1.2'>"
                "<span style='font-size:1.1rem;font-weight:700'>PiafLVDT</span>"
                "<br><span style='color:#6B736D;font-size:0.75rem'>"
                "Séries dendrométriques</span></div>",
                unsafe_allow_html=True,
            )

        st.divider()

        if not session.series:
            st.caption(
                "Aucune série chargée. Commencez par l'étape « Données »."
            )
            return

        _appliquer_action_groupee(session)

        st.markdown(
            "<div style='display:flex;justify-content:space-between;"
            "align-items:baseline;margin-bottom:2px'>"
            "<span style='font-size:0.72rem;font-weight:700;color:#6B736D;"
            "letter-spacing:.05em'>SÉRIES</span>"
            f"<span style='font-size:0.72rem;color:#6B736D'>"
            f"{len(session.series)} chargée(s)</span></div>",
            unsafe_allow_html=True,
        )

        entetes = st.columns([6, 2, 2])
        entetes[1].markdown(
            "<div style='font-size:0.66rem;font-weight:700;color:#6B736D;"
            "text-align:center'>ANAL.</div>", unsafe_allow_html=True)
        entetes[2].markdown(
            "<div style='font-size:0.66rem;font-weight:700;color:#6B736D;"
            "text-align:center'>AFF.</div>", unsafe_allow_html=True)

        couleurs = etat.teintes()

        analysees, affichees = [], []

        for cle, serie in session.series.items():

            coche_a, coche_b = _ligne_serie(serie, couleurs[cle], session)

            if coche_a:
                analysees.append(cle)
            if coche_b:
                affichees.append(cle)

        # Les cases font foi : la session suit ce que montre l'écran.
        session.selection = analysees
        session.affichage = affichees

        gauche, droite = st.columns(2)

        if gauche.button("Tout afficher", width="stretch"):
            st.session_state["action_affichage"] = "tout"
            st.rerun()

        if droite.button("Tout masquer", width="stretch"):
            st.session_state["action_affichage"] = "rien"
            st.rerun()

        st.caption(
            "**Analysée** : la série entre dans les calculs. "
            "**Affichée** : sa courbe apparaît sur les graphiques — "
            "décocher ne recalcule rien."
        )

        st.divider()

        _recapitulatif(session)


def _recapitulatif(session):
    """
    Où l'on en est, en trois lignes.
    """

    debut, fin = session.date_debut, session.date_fin

    if debut is None or fin is None:
        premier, dernier = session.etendue()
        periode = (f"{premier:%d/%m/%y} → {dernier:%d/%m/%y}"
                   if premier is not None else "—")
        note = " (toute l'étendue)"
    else:
        periode = f"{debut:%d/%m/%y} → {fin:%d/%m/%y}"
        note = ""

    nettoyees = sum(1 for s in session.series.values() if s.nettoyee())
    ajustees = sum(1 for s in session.series.values()
                   if s.ajustement is not None)

    st.markdown(
        "<div style='font-size:0.72rem;font-weight:700;color:#6B736D;"
        "letter-spacing:.05em;margin-bottom:6px'>OÙ L'ON EN EST</div>",
        unsafe_allow_html=True,
    )

    for libelle, valeur in (
        ("Période", periode + note),
        ("Analysées", f"{len(session.selection)} sur {len(session.series)}"),
        ("Nettoyées", f"{nettoyees} sur {len(session.series)}"),
        ("Modèles ajustés", f"{ajustees} sur {len(session.selection) or 1}"),
    ):
        st.markdown(
            f"<div style='display:flex;justify-content:space-between;"
            f"font-size:0.8rem;padding:1px 0'>"
            f"<span style='color:#4C544E'>{libelle}</span>"
            f"<span style='font-weight:600'>{valeur}</span></div>",
            unsafe_allow_html=True,
        )
