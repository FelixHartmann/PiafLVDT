"""
Étape 7 — taux de croissance et dates.

La dérivée du lissage donne le taux de croissance ; les seuils déterminent
le début et la fin de la saison. Le calcul porte sur toutes les séries
ajustées à l'étape 6, et les dates sont réunies dans un seul tableau, une
ligne par série et par année — c'est le résultat que l'équipe compare entre
arbres.

**Artefact de bord.** Le début détecté est le premier jour où la dérivée
dépasse le seuil. Si la fenêtre d'analyse a été tronquée, ce « début » n'est
que le premier jour disponible, où la dérivée du GAM est peu fiable. Le
panneau le signale ; la bonne réponse est d'élargir la fenêtre à l'étape 2,
non d'augmenter la marge de bord, qui ne ferait que décaler la réponse.
"""

import numpy as np
import pandas as pd
import streamlit as st

import etat
import plot_plotly as tracer


def afficher():

    session = etat.session()

    st.title("Taux de croissance et dates")
    st.caption(
        "La dérivée du lissage donne le taux ; les seuils déterminent le "
        "début et la fin de la saison."
    )

    ajustees = [s for s in session.series_selectionnees()
                if s.ajustement is not None]

    if not etat.exiger(
        bool(ajustees),
        "Ajustez d'abord le modèle GAM, à l'étape « Lissage », sur au moins "
        "une des séries analysées.",
    ):
        return

    reglages = _reglages(ajustees)

    gauche, droite, _ = st.columns([1, 1, 2])

    if gauche.button("Calculer les dates", type="primary",
                     icon=":material/calendar_month:", width="stretch"):
        _calculer(session, ajustees, reglages)

    deja = any(s.dates_croissance is not None for s in ajustees)

    if droite.button("Retracer sans recalculer", icon=":material/refresh:",
                     disabled=not deja, width="stretch"):
        etat.retenir("e7_message",
                     ("ok", "Tracé refait sur les dates déjà calculées : "
                      "aucun modèle n'a été réajusté."))

    _montrer(session)


def _reglages(ajustees):

    c1, c2, c3, c4 = st.columns(4)

    seuil_debut = c1.select_slider(
        "Seuil de début",
        options=[0.0001, 0.0005, 0.001, 0.002, 0.005, 0.01, 0.02, 0.05, 0.1],
        value=0.005, key="e7_seuil_debut",
        help="La dérivée doit dépasser ce seuil pour que la croissance soit "
             "déclarée commencée.",
    )

    seuil_fin = c2.slider(
        "Seuil de fin", min_value=0.5, max_value=1.0, value=0.95, step=0.01,
        key="e7_seuil_fin",
        help="Fraction du maximum atteinte : n'a de sens que sur une série "
             "normalisée.",
    )

    jour_min = c3.slider("Jour minimal", min_value=1, max_value=365,
                         value=80, key="e7_jour_min")

    marge = c4.slider("Marge de bord (j)", min_value=0, max_value=60,
                      value=0, key="e7_marge")

    manuel = st.checkbox("Saisir les dates à la main", key="e7_manuel",
                         help="La saisie s'applique à toutes les séries "
                              "retenues.")

    debut_manuel = fin_manuel = None

    if manuel:
        g, d = st.columns(2)
        debut_manuel = g.date_input("Début", value=None, key="e7_debut")
        fin_manuel = d.date_input("Fin", value=None, key="e7_fin")

    # Le seuil de fin compare la courbe à une fraction de 1 : cela n'a de
    # sens que sur une série divisée par son maximum.
    non_normalisees = [s.cle for s in ajustees if not s.normalisee]

    if non_normalisees and not manuel:
        st.warning(
            "Le lissage n'a pas été normalisé pour "
            + ", ".join(f"`{c}`" for c in non_normalisees)
            + ". Le seuil de fin compare la courbe à une fraction de 1, il "
              "n'a donc pas de sens ici. Recochez la normalisation à "
              "l'étape 6.",
            icon=":material/warning:",
        )

    return {"seuil_debut": seuil_debut, "seuil_fin": seuil_fin,
            "jour_min": jour_min, "marge": marge, "manuel": manuel,
            "debut_manuel": debut_manuel, "fin_manuel": fin_manuel}


def _en_date(an, jour):

    if jour is None:
        return None

    return (pd.Timestamp(f"{an}-01-01")
            + pd.Timedelta(days=int(jour) - 1)).date()


def _dates_dune_serie(serie, reglages):
    """
    Dates de début et de fin d'une série, depuis son ajustement GAM.
    """

    ajustement = serie.ajustement

    index = pd.DatetimeIndex(ajustement["x"])
    lisse = ajustement["smoothed"]
    valeurs = pd.Series(lisse, index=index)
    annees = sorted(index.year.unique())

    if reglages["manuel"]:

        if reglages["debut_manuel"] is None or reglages["fin_manuel"] is None:
            raise ValueError("saisie manuelle cochée, mais les deux dates ne "
                             "sont pas renseignées")

        an = pd.Timestamp(reglages["debut_manuel"]).year

        dates = {an: {
            "start": pd.Timestamp(reglages["debut_manuel"]).dayofyear,
            "stop": pd.Timestamp(reglages["fin_manuel"]).dayofyear,
        }}

    else:
        dates = serie.dataset.get_growth_start_stop_pygam(
            daily_data=valeurs,
            y_pred=lisse,
            years=annees,
            start_threshold=reglages["seuil_debut"],
            stop_threshold=reglages["seuil_fin"],
            DOY_start_min=reglages["jour_min"],
            edge_margin_days=reglages["marge"],
        )

    serie.dates_croissance = dates

    serie.resume_croissance = serie.dataset.growth_rate_summary_pygam(
        daily_data=valeurs, y_pred=lisse, years=annees,
    )


def _alertes_de_bord(serie):
    """
    Signale les débuts qui tombent sur le premier jour analysé.

    Ce n'est alors pas une détection, c'est le bord de la fenêtre : la
    croissance avait déjà commencé avant.
    """

    premier = pd.DatetimeIndex(serie.ajustement["x"]).min()

    alertes = []

    for an, bornes in (serie.dates_croissance or {}).items():

        if bornes.get("start") is None:
            continue

        quand = (pd.Timestamp(f"{an}-01-01")
                 + pd.Timedelta(days=int(bornes["start"]) - 1))

        if (quand - premier).days > 1:
            continue

        alertes.append(
            f"**{serie.cle}, {an}.** Le début détecté tombe sur le premier "
            f"jour analysé ({quand:%Y-%m-%d}) : ce n'est pas une détection, "
            "c'est le bord de la fenêtre."
        )

    return alertes


def _calculer(session, ajustees, reglages):

    lignes, refus, alertes = [], [], []

    barre = st.progress(0.0, text="Calcul des dates…")

    for numero, serie in enumerate(ajustees, start=1):

        barre.progress(numero / len(ajustees),
                       text=f"{serie.cle} — {numero} sur {len(ajustees)}")

        try:
            _dates_dune_serie(serie, reglages)

        except Exception as erreur:
            serie.dates_croissance = None
            refus.append(f"**{serie.cle}** : {erreur}")
            continue

        alertes.extend(_alertes_de_bord(serie))

        for an, bornes in serie.dates_croissance.items():

            debut = _en_date(an, bornes.get("start"))
            fin = _en_date(an, bornes.get("stop"))

            lignes.append({
                "Série": serie.cle,
                "Année": an,
                "Début": debut,
                "Jour de début": bornes.get("start"),
                "Fin": fin,
                "Jour de fin": bornes.get("stop"),
                "Durée (j)": ((fin - debut).days
                              if debut and fin else None),
            })

    barre.empty()

    if not lignes:
        etat.oublier("e7_dates")
        etat.retenir("e7_message",
                     ("attention", "Aucune date n'a pu être calculée.\n\n- "
                      + "\n- ".join(refus)))
        return

    etat.retenir("e7_dates", pd.DataFrame(lignes))
    etat.retenir("e7_alertes", alertes)

    texte = (f"Dates calculées pour "
             f"{len({l['Série'] for l in lignes})} série(s).")

    if refus:
        texte += "\n\nNon calculée(s) :\n- " + "\n- ".join(refus)

    etat.retenir("e7_message", ("attention" if refus else "ok", texte))


def _montrer(session):

    message = etat.rappeler("e7_message")

    if message:
        niveau, texte = message
        {"ok": st.success, "attention": st.warning,
         "erreur": st.error}[niveau](texte)

    dates = etat.rappeler("e7_dates")

    if dates is None:
        st.caption("Cliquez sur « Calculer les dates » pour commencer.")
        return

    st.subheader("Dates de croissance, toutes séries")
    st.dataframe(dates, width="stretch", hide_index=True)

    for alerte in etat.rappeler("e7_alertes", []):
        st.warning(
            alerte + " Élargissez la fenêtre à l'étape 2 plutôt que "
            "d'augmenter la marge de bord, qui ne ferait que décaler la "
            "réponse d'autant.",
            icon=":material/warning:",
        )

    a_tracer = [s for s in session.series_affichees()
                if s.dates_croissance is not None]

    if not a_tracer:
        st.info(
            "Aucune série à afficher : les dates sont calculées et "
            "exportables, mais aucune série n'est cochée « Affichée ».",
            icon=":material/visibility_off:",
        )
        return

    teintes = etat.teintes()

    for serie in a_tracer:

        st.subheader(serie.cle)

        index = pd.DatetimeIndex(serie.ajustement["x"])
        lisse = serie.ajustement["smoothed"]

        st.plotly_chart(
            tracer.dates_croissance(
                pd.Series(lisse, index=index),
                serie.dates_croissance,
                ylabel=("Variation normalisée" if serie.normalisee
                        else "Variation"),
                teinte=teintes[serie.cle],
            ),
            width="stretch", config={"displaylogo": False},
            key=f"e7_dates_{serie.cle}",
        )

        st.plotly_chart(
            tracer.courbe_taux(
                pd.Series(np.gradient(lisse), index=index),
                teinte=teintes[serie.cle],
            ),
            width="stretch", config={"displaylogo": False},
            key=f"e7_taux_{serie.cle}",
        )

        if serie.resume_croissance is not None:
            with st.expander(f"Taux de croissance — {serie.cle}"):
                st.dataframe(serie.resume_croissance, width="stretch",
                             hide_index=True)
