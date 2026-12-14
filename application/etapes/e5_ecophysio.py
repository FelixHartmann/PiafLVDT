"""
Étape 5 — indicateurs écophysiologiques.

GRO, TWD, TREX, Ω et vitesse de croissance, d'après Feuer et al. (2025),
*Plant, Cell & Environment*, doi:10.1111/pce.15604.

Le calcul porte sur **toute** la série, pas sur la fenêtre de l'étape 2 :
GRO est un maximum cumulé depuis le début des mesures, et le tronquer
donnerait un déficit hydrique faussement nul au premier jour. La fenêtre ne
sert qu'au tracé.

La fenêtre glissante ne commande que **deux** des cinq indicateurs, et pas de
la même manière : pour la vitesse, c'est la longueur du filtre de
Savitzky-Golay ; pour Ω, la largeur de la fenêtre centrée. GRO, TWD et TREX
n'en dépendent pas. La note sous le curseur le dit, et elle est dérivée du
catalogue plutôt qu'écrite à la main.
"""

import pandas as pd
import streamlit as st

import composants
import etat
import plot_plotly as tracer
from indicateurs import (
    ECOPHYSIO_AVEC_FENETRE,
    ETIQUETTES,
    INDICATEURS_ECOPHYSIO,
    calculer_ecophysio,
)


def afficher():

    session = etat.session()

    st.title("Indicateurs écophysiologiques")
    st.caption(
        "Croissance et contrainte hydrique, d'après Feuer et al. (2025). "
        "Calculés pour toutes les séries cochées « Analysée »."
    )

    if not etat.exiger(
        bool(session.series_selectionnees()),
        "Cochez au moins une série « Analysée » à gauche.",
    ):
        return

    choisis, jours = _reglages()
    _definitions()

    if st.button("Calculer", type="primary", icon=":material/eco:",
                 disabled=not choisis):
        _calculer(session, choisis, jours)

    _montrer(session)


def _reglages():

    gauche, droite = st.columns([3, 2])

    with gauche:
        choisis = st.multiselect(
            "Indicateurs à calculer",
            options=list(INDICATEURS_ECOPHYSIO),
            default=["GRO", "TWD"],
            format_func=lambda n: INDICATEURS_ECOPHYSIO[n][0],
            key="e5_indicateurs",
        )

    with droite:
        jours = st.slider(
            "Fenêtre glissante", min_value=5, max_value=120, value=45,
            step=5, format="%d jours", key="e5_fenetre",
        )

    concernes = ", ".join(INDICATEURS_ECOPHYSIO[n][0]
                          for n in ECOPHYSIO_AVEC_FENETRE)
    epargnes = ", ".join(INDICATEURS_ECOPHYSIO[n][0]
                         for n in INDICATEURS_ECOPHYSIO
                         if n not in ECOPHYSIO_AVEC_FENETRE)

    st.caption(
        f"**Concernés par la fenêtre :** {concernes}. La vitesse est la "
        f"pente d'une droite ajustée sur {jours} jours, Ω la part de jours "
        f"en expansion sur ces mêmes {jours} jours. Une fenêtre large lisse "
        "et atténue, une fenêtre étroite fait ressortir les variations mais "
        f"suit aussi le bruit.\n\n**Sans effet sur :** {epargnes}."
    )

    return choisis, jours


def _definitions():

    with st.expander("Définition des indicateurs et mode de calcul"):

        # Le mode de calcul fait deux ou trois lignes : il lui faut la
        # majorité de la largeur, et un tableau où le texte se replie.
        composants.tableau_definitions(
            ["Indicateur", "Colonne", "Unité", "Mode de calcul"],
            [
                [libelle, nom, unite,
                 methode + (" (dépend de la fenêtre)" if fenetre else "")]
                for nom, (libelle, methode, unite, _journalier, fenetre)
                in INDICATEURS_ECOPHYSIO.items()
            ],
            largeurs=["17%", "10%", "14%", "59%"],
        )

        st.caption(
            "Le « signal lissé sur 24 h » est la moyenne glissante centrée "
            "sur un jour, qui efface le cycle jour-nuit pour ne garder que "
            "la tendance. Source : Feuer et al. (2025), *Plant, Cell & "
            "Environment*, doi:10.1111/pce.15604."
        )


def _calculer(session, choisis, jours):

    retenues = session.series_selectionnees()

    recapitulatif, refus = [], []

    barre = st.progress(0.0, text="Calcul…")

    for numero, serie in enumerate(retenues, start=1):

        barre.progress(numero / len(retenues),
                       text=f"{serie.cle} — {numero} sur {len(retenues)}")

        try:
            table, non_calcules = calculer_ecophysio(serie, choisis, jours)

        except Exception as erreur:
            serie.ecophysio = None
            refus.append(f"**{serie.cle}** : {type(erreur).__name__} — {erreur}")
            continue

        for raison in non_calcules:
            refus.append(f"**{serie.cle}** : {raison}")

        if not len(table.columns):
            serie.ecophysio = None
            continue

        serie.ecophysio = table

        recapitulatif.append({
            "Série": serie.cle,
            "Indicateurs": len(table.columns),
            "Points": len(table),
            "Points / jour": serie.dataset.points_per_day,
            "Pas": f"{24 / serie.dataset.points_per_day:.2f} h",
        })

    barre.empty()

    if not recapitulatif:
        etat.oublier("e5_recap")
        etat.retenir("e5_message",
                     ("attention",
                      "Aucun indicateur n'a pu être calculé.\n\n- "
                      + "\n- ".join(refus)))
        return

    etat.retenir("e5_recap", pd.DataFrame(recapitulatif))
    etat.retenir("e5_colonnes", list(choisis))

    texte = (f"{len(recapitulatif)} série(s) calculée(s). Le pas de temps "
             "est déduit de chaque fichier.")

    if refus:
        texte += "\n\nNon calculé(s) :\n- " + "\n- ".join(refus)

    etat.retenir("e5_message", ("attention" if refus else "ok", texte))


def _montrer(session):

    message = etat.rappeler("e5_message")

    if message:
        niveau, texte = message
        {"ok": st.success, "attention": st.warning,
         "erreur": st.error}[niveau](texte)

    recap = etat.rappeler("e5_recap")

    if recap is None:
        st.caption("Cliquez sur « Calculer » pour obtenir les indicateurs.")
        return

    st.dataframe(recap, width="stretch", hide_index=True)

    tables = {s.cle: s.ecophysio for s in session.series_affichees()
              if s.ecophysio is not None}

    if not tables:
        st.info(
            "Aucune série à afficher : les résultats sont calculés et "
            "exportables, mais aucune série n'est cochée « Affichée ».",
            icon=":material/visibility_off:",
        )
        return

    with st.expander(f"Aperçu du tableau de {list(tables)[0]}"):
        st.dataframe(list(tables.values())[0].head(20), width="stretch")

    colonnes = [n for n in etat.rappeler("e5_colonnes", [])
                if any(n in t.columns for t in tables.values())]

    # Le tracé, lui, se limite à la fenêtre de dates de l'étape 2.
    for variable, libelle, figure in tracer.par_variable(
        tables, colonnes, etiquettes=ETIQUETTES, teintes=etat.teintes(),
        debut=session.date_debut, fin=session.date_fin,
    ):
        st.subheader(libelle)
        st.plotly_chart(figure, width="stretch",
                        config={"displaylogo": False},
                        key=f"e5_fig_{variable}")
