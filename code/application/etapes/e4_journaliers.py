"""
Étape 4 — indicateurs journaliers.

Statistiques sur des fenêtres de 24 heures, calculées pour **toutes** les
séries analysées ; seules les séries affichées sont tracées.

Une seule liste de variables, et c'est délibéré. Le notebook en a d'abord
proposé deux, une par fonction de calcul : c'était un découpage
d'implémentation remonté dans l'interface, et les deux listes se recouvraient.
Ne pas réintroduire une liste par fonction appelée.

Le curseur « La journée commence à » est le réglage le plus facile à mal
lire : il change toutes les statistiques sans toucher aux deux grandeurs de
cycle, qui se calculent de minuit à minuit. Son effet est donc écrit à côté
de lui et suit ses mouvements.
"""

import pandas as pd
import streamlit as st

import composants
import etat
import plot_plotly as tracer
from indicateurs import (
    ETIQUETTES,
    VARIABLES_CYCLE,
    VARIABLES_JOURNALIERES,
    calculer_journaliers,
)


def afficher():

    session = etat.session()

    st.title("Indicateurs journaliers")
    st.caption(
        "Statistiques sur des fenêtres de 24 heures, pour toutes les séries "
        "cochées « Analysée »."
    )

    if not etat.exiger(
        bool(session.series_selectionnees()),
        "Cochez au moins une série « Analysée » à gauche.",
    ):
        return

    decalage = _decalage()
    choisies = _variables()
    _definitions()

    if st.button("Calculer", type="primary", icon=":material/table:",
                 disabled=not choisies):
        _calculer(session, choisies, decalage)

    _montrer(session)


def _decalage():

    gauche, droite = st.columns([2, 3])

    with gauche:
        heure = st.slider(
            "La journée commence à", min_value=0, max_value=23, value=0,
            format="%d h", key="e4_decalage",
        )

    concernees = ", ".join(
        VARIABLES_JOURNALIERES[n][0] for n in VARIABLES_JOURNALIERES
        if n not in VARIABLES_CYCLE
    )
    epargnees = ", ".join(
        VARIABLES_JOURNALIERES[n][0] for n in VARIABLES_CYCLE
    )

    with droite:
        if heure == 0:
            st.caption(
                "Journées de **minuit à minuit**, le découpage habituel. "
                f"Toutes les variables sont disponibles, {epargnees} "
                "comprises."
            )
        else:
            st.caption(
                f"Journées de **{heure:02d} h à {heure:02d} h le "
                f"lendemain** ; chaque ligne porte la date du jour où la "
                f"fenêtre commence.\n\n"
                f"**Recalculées :** {concernees}.\n\n"
                f"**Indisponibles :** {epargnees} — elles se calculent de "
                "minuit à minuit et seront écartées. Remettez le curseur à 0 "
                "pour les obtenir."
            )

    return heure


def _variables():

    return st.multiselect(
        "Variables à calculer",
        options=list(VARIABLES_JOURNALIERES),
        default=["median", "amplitude"],
        format_func=lambda n: VARIABLES_JOURNALIERES[n][0],
        key="e4_variables",
        help="Seules les variables choisies sont calculées, tracées et "
             "exportées.",
    )


def _definitions():
    """
    Le tableau des définitions, construit depuis le catalogue.

    Il ne peut donc pas s'écarter de ce que le menu propose réellement.
    """

    with st.expander("Définition des variables et mode de calcul"):

        # Le mode de calcul fait plusieurs lignes : il passe en dernier et
        # prend la majorité de la largeur, dans un tableau où le texte se
        # replie au lieu d'être tronqué.
        composants.tableau_definitions(
            ["Variable", "Colonne exportée", "Fenêtre", "Mode de calcul"],
            [
                [libelle, nom,
                 "de minuit à minuit" if origine == "cycle"
                 else "suit l'heure de début",
                 methode]
                for nom, (libelle, methode, origine)
                in VARIABLES_JOURNALIERES.items()
            ],
            largeurs=["18%", "14%", "16%", "52%"],
        )

        st.caption(
            "Les valeurs sont dans l'unité du fichier de mesures. Le "
            "déphasage et les heures des extremums sont en heures."
        )


def _calculer(session, choisies, decalage):
    """
    Calcule le tableau de chaque série analysée.
    """

    ignorees = []

    voulues_cycle = [v for v in choisies if v in VARIABLES_CYCLE]

    # Le cycle journalier groupe de minuit à minuit. Le réunir avec des
    # statistiques décalées donnerait une jointure bancale, avec des trous
    # invisibles : on écarte plutôt ces variables en le disant.
    if voulues_cycle and decalage != 0:
        ignorees.append(
            ", ".join(VARIABLES_JOURNALIERES[v][0] for v in voulues_cycle)
            + " se calcule de minuit à minuit : remettez le curseur à 0 pour "
              "l'obtenir"
        )
        choisies = [v for v in choisies if v not in VARIABLES_CYCLE]
        voulues_cycle = []

    voulues_stats = [v for v in choisies if v not in VARIABLES_CYCLE]

    if not choisies:
        etat.retenir("e4_message",
                     ("attention", "Rien à calculer. " + " ; ".join(ignorees)))
        etat.oublier("e4_recap", "e4_figures")
        return

    retenues = session.series_selectionnees()

    recapitulatif, refus = [], []

    barre = st.progress(0.0, text="Calcul…")

    for numero, serie in enumerate(retenues, start=1):

        barre.progress(numero / len(retenues),
                       text=f"{serie.cle} — {numero} sur {len(retenues)}")

        try:
            serie.indicateurs = calculer_journaliers(
                serie, voulues_stats, voulues_cycle,
                decalage=decalage,
                debut=session.date_debut, fin=session.date_fin,
            )

        except Exception as erreur:
            # Une série bancale ne doit pas emporter les autres.
            serie.indicateurs = None
            refus.append(f"**{serie.cle}** : {type(erreur).__name__} — {erreur}")
            continue

        recapitulatif.append({
            "Série": serie.cle,
            "Jours": len(serie.indicateurs),
            "Variables": len(serie.indicateurs.columns),
            "Début": (serie.indicateurs.index.min().date()
                      if len(serie.indicateurs) else None),
            "Fin": (serie.indicateurs.index.max().date()
                    if len(serie.indicateurs) else None),
        })

    barre.empty()

    if not recapitulatif:
        etat.oublier("e4_recap", "e4_figures")
        etat.retenir("e4_message",
                     ("erreur", "Aucune série n'a pu être calculée.\n\n- "
                      + "\n- ".join(refus)))
        return

    etat.retenir("e4_recap", pd.DataFrame(recapitulatif))
    etat.retenir("e4_colonnes", list(choisies))

    texte = (f"{len(recapitulatif)} série(s) calculée(s), "
             f"{len(choisies)} variable(s).")

    if ignorees:
        texte += "\n\nÀ noter : " + " ; ".join(ignorees) + "."
    if refus:
        texte += "\n\nNon calculée(s) :\n- " + "\n- ".join(refus)

    etat.retenir("e4_message",
                 ("attention" if (refus or ignorees) else "ok", texte))


def _montrer(session):

    message = etat.rappeler("e4_message")

    if message:
        niveau, texte = message
        {"ok": st.success, "attention": st.warning,
         "erreur": st.error}[niveau](texte)

    recap = etat.rappeler("e4_recap")

    if recap is None:
        st.caption("Cliquez sur « Calculer » pour obtenir les tableaux.")
        return

    st.dataframe(recap, width="stretch", hide_index=True)

    affichees = session.series_affichees()

    tables = {s.cle: s.indicateurs for s in affichees
              if s.indicateurs is not None}

    if not tables:
        st.info(
            "Aucune série à afficher : les résultats sont calculés et "
            "exportables, mais aucune série n'est cochée « Affichée ».",
            icon=":material/visibility_off:",
        )
        return

    with st.expander(f"Aperçu du tableau de {list(tables)[0]}"):
        st.dataframe(list(tables.values())[0].head(20), width="stretch")

    # Un graphique par grandeur : l'amplitude et le déphasage n'ont ni la
    # même unité ni le même ordre de grandeur, les superposer rendrait les
    # deux illisibles.
    colonnes = [v for v in etat.rappeler("e4_colonnes", [])
                if any(v in t.columns for t in tables.values())]

    teintes = etat.teintes()

    for variable, libelle, figure in tracer.par_variable(
        tables, colonnes, etiquettes=ETIQUETTES, teintes=teintes,
    ):
        st.subheader(libelle)
        st.plotly_chart(figure, width="stretch",
                        config={"displaylogo": False},
                        key=f"e4_fig_{variable}")
