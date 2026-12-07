"""
Étape 2 — séries à analyser et période.

Le choix des séries s'est déplacé dans la barre de gauche, où il reste
visible à toutes les étapes. Il reste ici ce qui est propre à l'étape : la
**fenêtre de dates**, commune à toutes les séries, et la vue d'ensemble qui
les superpose.

La fenêtre est volontairement commune. Avec des fichiers de campagnes
différentes, elle est pré-remplie sur l'union des périodes, et le tableau
donne la période réelle de chacune pour que les écarts se voient.
"""

import pandas as pd
import streamlit as st

import etat
import plot_plotly as tracer


# Raccourcis de période. Chacun répond à une question courante : toute la
# série, une saison, une année.
def _raccourcis(premier, dernier):

    choix = {"Toute la période": (premier.date(), dernier.date())}

    for an in range(premier.year, dernier.year + 1):

        debut = max(pd.Timestamp(f"{an}-01-01"), premier)
        fin = min(pd.Timestamp(f"{an}-12-31"), dernier)

        if debut <= fin:
            choix[f"Année {an}"] = (debut.date(), fin.date())

        saison_debut = max(pd.Timestamp(f"{an}-04-01"), premier)
        saison_fin = min(pd.Timestamp(f"{an}-11-30"), dernier)

        if saison_debut < saison_fin:
            choix[f"Saison {an}"] = (saison_debut.date(), saison_fin.date())

    return choix


def afficher():

    session = etat.session()

    st.title("Séries à analyser et période")
    st.caption(
        "Les séries cochées « Analysée » à gauche sont celles que les étapes "
        "suivantes calculeront. La fenêtre de dates vaut pour toutes."
    )

    if not etat.exiger(
        bool(session.series),
        "Chargez d'abord des séries, à l'étape « Données ».",
    ):
        return

    premier, dernier = session.etendue()

    _periode(session, premier, dernier)

    if not etat.exiger(
        bool(session.series_selectionnees()),
        "Aucune série n'est cochée « Analysée » à gauche : il n'y a rien à "
        "tracer.",
    ):
        return

    if st.button("Voir les séries", type="primary",
                 icon=":material/show_chart:"):
        _calculer(session)

    _montrer(session)


def _periode(session, premier, dernier):

    # Première visite : la fenêtre couvre tout ce qui est chargé.
    if session.date_debut is None:
        session.date_debut = premier
    if session.date_fin is None:
        session.date_fin = dernier

    raccourcis = _raccourcis(premier, dernier)

    c1, c2, c3 = st.columns([1, 1, 2], vertical_alignment="bottom")

    debut = c1.date_input(
        "Début", value=session.date_debut.date(),
        min_value=premier.date(), max_value=dernier.date(),
    )

    fin = c2.date_input(
        "Fin", value=session.date_fin.date(),
        min_value=premier.date(), max_value=dernier.date(),
    )

    with c3:
        raccourci = st.pills(
            "Raccourcis", options=list(raccourcis),
            selection_mode="single", label_visibility="collapsed",
            key="e2_raccourci",
        )

    if raccourci:
        debut, fin = raccourcis[raccourci]

    session.date_debut = pd.Timestamp(debut)

    # La fenêtre couvre le dernier jour **entier**. Un sélecteur de date ne
    # renvoie qu'un jour : s'arrêter à son minuit écarterait toutes les
    # mesures de ce jour-là, sans le moindre message — sur un pas de 15 min,
    # 96 points par série.
    session.date_fin = pd.Timestamp(fin) + pd.Timedelta(days=1, nanoseconds=-1)

    if session.date_debut > premier:
        st.warning(
            "La fenêtre commence après le début des mesures. Le modèle GAM "
            "ne verra pas ce qui précède, et le début de croissance détecté "
            "risque de tomber sur le premier jour de la fenêtre — voir "
            "l'étape 7. Gardez la fenêtre large.",
            icon=":material/warning:",
        )


def _calculer(session):
    """
    Prépare la vue d'ensemble, et range tout ce qui sera réaffiché ensuite.
    """

    couleurs = etat.teintes()

    courbes, lignes, vides = [], [], []

    for serie in session.series_selectionnees():

        valeurs = serie.valeurs(session.date_debut, session.date_fin).dropna()

        if valeurs.empty:
            vides.append(serie.cle)
            continue

        if serie.cle in session.affichage:
            courbes.append((serie.cle, valeurs, couleurs[serie.cle]))

        lignes.append({
            "Série": serie.cle,
            "Mesures": len(valeurs),
            "Première": valeurs.index.min().date(),
            "Dernière": valeurs.index.max().date(),
            "Minimum": round(float(valeurs.min()), 2),
            "Maximum": round(float(valeurs.max()), 2),
            "Nettoyée": "oui" if serie.nettoyee() else "non",
        })

    etat.retenir("e2_table", pd.DataFrame(lignes) if lignes else None)
    etat.retenir("e2_vides", vides)
    etat.retenir("e2_figure", tracer.superposer(
        courbes,
        ylabel="Variation (unité du fichier)",
        debut=session.date_debut, fin=session.date_fin,
        hauteur=440,
    ) if courbes else None)


def _montrer(session):

    table = etat.rappeler("e2_table")
    figure = etat.rappeler("e2_figure")
    vides = etat.rappeler("e2_vides") or []

    if table is None and figure is None:
        st.caption("Cliquez sur « Voir les séries » pour tracer la "
                   "vue d'ensemble.")
        return

    if vides:
        st.warning(
            "Sans aucune mesure dans cette fenêtre : "
            + ", ".join(f"`{c}`" for c in vides),
            icon=":material/warning:",
        )

    if figure is not None:
        st.plotly_chart(figure, width="stretch",
                        config={"displaylogo": False})
        st.caption(
            "Zoom au rectangle, double-clic pour revenir à la vue "
            "d'ensemble. Le survol donne la valeur de toutes les séries à la "
            "même date ; un clic sur une entrée de légende masque sa courbe."
        )
    else:
        st.info(
            "Aucune série n'est cochée « Affichée » à gauche : le tableau "
            "ci-dessous couvre bien toutes les séries analysées, mais il n'y "
            "a rien à tracer.",
            icon=":material/visibility_off:",
        )

    if table is not None:
        st.dataframe(table, width="stretch", hide_index=True)
