"""
Étape 6 — lissage GAM.

Un modèle ajusté par série analysée, sur ses médianes journalières. C'est
l'étape la plus lente du parcours : quelques secondes par série, donc une
minute pour douze.

D'où le second bouton, « Retracer sans recalculer » : les ajustements
restent en mémoire, et changer les séries affichées ne doit pas les refaire.
C'est tout l'intérêt de séparer ce que l'on calcule de ce que l'on regarde.

**Garder la normalisation cochée** si l'on veut les dates de l'étape 7 : le
seuil de fin y compare la courbe à une fraction de 1, ce qui n'a de sens que
sur une série divisée par son maximum.
"""

import numpy as np
import pandas as pd
import streamlit as st

import etat
import plot_plotly as tracer


def afficher():

    session = etat.session()

    st.title("Lissage GAM")
    st.caption(
        "Un modèle par série analysée, ajusté sur ses médianes journalières."
    )

    if not etat.exiger(
        bool(session.series_selectionnees()),
        "Cochez au moins une série « Analysée » à gauche.",
    ):
        return

    reglages = _reglages(session)

    gauche, droite, _ = st.columns([1, 1, 2])

    if gauche.button("Ajuster le modèle", type="primary",
                     icon=":material/bolt:", width="stretch"):
        _ajuster_toutes(session, reglages)

    deja = any(s.ajustement is not None
               for s in session.series_selectionnees())

    if droite.button("Retracer sans recalculer", icon=":material/refresh:",
                     disabled=not deja, width="stretch"):
        etat.retenir("e6_message",
                     ("ok", "Tracé refait sur les ajustements déjà en "
                      "mémoire : aucun modèle n'a été réajusté."))

    _montrer(session)


def _reglages(session):

    c1, c2, c3 = st.columns([2, 2, 2])

    with c1:
        auto = st.checkbox("Laisser le modèle choisir le nombre de splines",
                           value=True, key="e6_auto")
        splines = st.slider("Nombre de splines", min_value=5, max_value=300,
                            value=25, step=5, disabled=auto, key="e6_splines")

    with c2:
        normaliser = st.checkbox(
            "Normaliser par le maximum", value=True, key="e6_normaliser",
            help="Requis pour les dates de l'étape 7.",
        )

        if not normaliser:
            st.warning(
                "Sans normalisation, les dates de fin de l'étape 7 seront "
                "absurdes.", icon=":material/warning:",
            )

    annees = sorted({an
                     for serie in session.series.values()
                     for an in _annees(serie, session)})

    with c3:
        annee = st.selectbox(
            "Année", options=[None] + annees,
            format_func=lambda a: "Toutes les années" if a is None else str(a),
            key="e6_annee",
        )

    retenues = session.series_selectionnees()

    if len(retenues) > 3:
        st.info(
            f"{len(retenues)} séries à ajuster : comptez quelques secondes "
            "chacune. Une fois les modèles ajustés, « Retracer sans "
            "recalculer » change les séries montrées sans refaire ce travail.",
            icon=":material/schedule:",
        )

    return {"auto": auto, "splines": splines,
            "normaliser": normaliser, "annee": annee}


def _annees(serie, session):

    try:
        return serie.annees(session.date_debut, session.date_fin)
    except Exception:
        # Une série vide sur la fenêtre n'a pas d'année à offrir ; ce n'est
        # pas une raison pour priver les autres du menu.
        return []


def _ajuster(serie, session, reglages):
    """
    Ajuste le modèle d'une série et range le résultat sur elle.
    """

    medianes = serie.medianes_journalieres(session.date_debut,
                                           session.date_fin)

    if len(medianes) < 10:
        raise ValueError(
            f"seulement {len(medianes)} jour(s) disponible(s), c'est trop "
            "peu pour ajuster un modèle"
        )

    serie.serie_journaliere = medianes

    valeurs = (serie.dataset.normalize_daily(medianes)
               if reglages["normaliser"] else medianes)

    serie.serie_normalisee = valeurs
    serie.normalisee = reglages["normaliser"]

    ajustement = serie.dataset.evaluate_gcv_pygam2(
        x=valeurs.index,
        y=valeurs.values,
        n_splines=None if reglages["auto"] else reglages["splines"],
        year=reglages["annee"],
    )

    serie.ajustement = ajustement
    serie.serie_ajustee = pd.Series(
        ajustement["smoothed"], index=pd.DatetimeIndex(ajustement["x"])
    )


def _ajuster_toutes(session, reglages):

    retenues = session.series_selectionnees()

    faits, refus = [], []

    with st.status(f"Ajustement de {len(retenues)} modèle(s)…",
                   expanded=True) as statut:

        for numero, serie in enumerate(retenues, start=1):

            st.write(f"{serie.cle} — série {numero} sur {len(retenues)}")

            try:
                _ajuster(serie, session, reglages)
                faits.append(serie)

            except Exception as erreur:
                serie.ajustement = None
                refus.append(f"**{serie.cle}** : {erreur}")

        statut.update(label=f"{len(faits)} modèle(s) ajusté(s)",
                      state="complete", expanded=False)

    if not faits:
        etat.oublier("e6_qualite")
        etat.retenir("e6_message",
                     ("attention", "Aucun modèle n'a pu être ajusté.\n\n- "
                      + "\n- ".join(refus)))
        return

    etat.retenir("e6_qualite", pd.DataFrame([
        {
            "Série": serie.cle,
            "Jours ajustés": len(serie.serie_ajustee),
            "Lambda": float(np.ravel(serie.ajustement["lambda"])[0]),
            "GCV": float(serie.ajustement["GCV"]),
            "Degrés de liberté": float(serie.ajustement["EffectiveDF"]),
            "RMSE": float(serie.ajustement["RMSE"]),
            "Normalisée": "oui" if serie.normalisee else "non",
        }
        for serie in faits
    ]))

    texte = f"{len(faits)} modèle(s) ajusté(s)."

    if refus:
        texte += "\n\nNon ajusté(s) :\n- " + "\n- ".join(refus)

    etat.retenir("e6_message", ("attention" if refus else "ok", texte))


def _montrer(session):

    message = etat.rappeler("e6_message")

    if message:
        niveau, texte = message
        {"ok": st.success, "attention": st.warning,
         "erreur": st.error}[niveau](texte)

    qualite = etat.rappeler("e6_qualite")

    if qualite is None:
        st.caption("Cliquez sur « Ajuster le modèle » pour commencer.")
        return

    st.subheader("Qualité des ajustements")
    st.dataframe(
        qualite, width="stretch", hide_index=True,
        column_config={
            "Lambda": st.column_config.NumberColumn(format="%.4g"),
            "GCV": st.column_config.NumberColumn(format="%.4g"),
            "Degrés de liberté": st.column_config.NumberColumn(format="%.2f"),
            "RMSE": st.column_config.NumberColumn(format="%.4g"),
        },
    )

    a_tracer = [s for s in session.series_affichees()
                if s.ajustement is not None]

    if not a_tracer:
        st.info(
            "Aucune série ajustée n'est cochée « Affichée » : les modèles "
            "restent en mémoire pour l'étape 7.",
            icon=":material/visibility_off:",
        )
        return

    teintes = etat.teintes()

    # Une figure par série : ce qu'on regarde, c'est l'écart entre la courbe
    # brute et son lissage, et il faut les deux courbes pour le voir.
    for serie in a_tracer:
        st.subheader(serie.cle)
        st.plotly_chart(
            tracer.lissage(
                serie.serie_normalisee.loc[serie.serie_ajustee.index],
                serie.serie_ajustee,
                ylabel=("Variation normalisée" if serie.normalisee
                        else "Variation"),
                teinte=teintes[serie.cle],
            ),
            width="stretch", config={"displaylogo": False},
            key=f"e6_fig_{serie.cle}",
        )
