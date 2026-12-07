"""
Étape 3 — nettoyage des sauts d'aiguille.

**Une série à la fois**, et c'est délibéré : un saut d'aiguille est un défaut
mécanique d'un capteur, et les seuils qui le démasquent n'ont aucune raison
de valoir pour le capteur voisin. Le menu de cette étape désigne la série
travaillée ; les cases de la barre de gauche ne la commandent pas.

« Détecter » montre les sauts sans rien changer, avec les seuils réglés ici.
« Nettoyer » corrige exactement ceux-là — les deux boutons passent par le
même code, pour qu'ils ne puissent pas diverger. « Annuler » revient aux
données d'origine, pour cette série seule.
"""

import pandas as pd
import streamlit as st

import etat
import plot_plotly as tracer


def afficher():

    session = etat.session()

    st.title("Nettoyage des sauts d'aiguille")
    st.caption(
        "Une série à la fois : les seuils qui conviennent à un capteur ne "
        "conviennent pas au voisin."
    )

    if not etat.exiger(
        bool(session.series),
        "Chargez d'abord des séries, à l'étape « Données ».",
    ):
        return

    _montrer_message()

    serie = _choisir_serie(session)

    if serie is None:
        return

    seuils = _reglages(serie)

    _boutons(session, serie, seuils)

    _resultats(serie)


def _montrer_message():

    message = etat.rappeler("e3_message")

    if not message:
        return

    niveau, texte = message

    {"ok": st.success, "attention": st.warning,
     "erreur": st.error, "info": st.info}[niveau](texte)

    etat.oublier("e3_message")


def _choisir_serie(session):
    """
    Le menu de la série travaillée, et l'avancement du nettoyage.
    """

    cles = list(session.series)

    if session.courante not in cles:
        session.courante = cles[0]

    gauche, droite = st.columns([3, 2], vertical_alignment="center")

    with gauche:
        choix = st.selectbox(
            "Série à nettoyer", options=cles,
            index=cles.index(session.courante),
            key="e3_serie",
        )

    # Changer de série rend caducs les résultats affichés : ils portaient sur
    # l'autre.
    if choix != session.courante:
        session.courante = choix
        etat.oublier("e3_zones", "e3_figure", "e3_zooms", "e3_table",
                     "e3_effet")
        st.rerun()

    faites = [s.cle for s in session.series.values() if s.nettoyee()]

    with droite:
        st.markdown(
            f"<div style='font-size:0.8rem;color:#4C544E;padding-top:4px'>"
            f"<b>{len(faites)}</b> série(s) nettoyée(s) sur "
            f"<b>{len(session.series)}</b></div>",
            unsafe_allow_html=True,
        )
        st.progress(len(faites) / max(len(session.series), 1))

    return session.series[choix]


def _reglages(serie):

    c1, c2, c3, c4 = st.columns([3, 3, 1.4, 1.6])

    transitoire = c1.slider(
        "Seuil transitoire", min_value=1.0, max_value=200.0, value=30.0,
        step=1.0, key="e3_transitoire",
        help="Un pic qui revient aussitôt à sa valeur.",
    )

    permanent = c2.slider(
        "Seuil permanent", min_value=1.0, max_value=200.0, value=30.0,
        step=1.0, key="e3_permanent",
        help="Une marche définitive : toute la suite de la série est "
             "décalée.",
    )

    pas = c3.selectbox("Pas de temps", ["15min", "30min", "1h"], index=0,
                       key="e3_pas")

    zones_max = c4.slider("Zones détaillées", min_value=1, max_value=20,
                          value=3, key="e3_zones_max")

    reperes = serie.dataset.estimate_shift_threshold(
        serie.dataset.data[serie.colonne]
    )

    st.caption(
        f"Sur cette série, le plus grand écart entre deux points successifs "
        f"vaut **{reperes['max']:.0f}** ; 99,9 % des écarts sont sous "
        f"**{reperes['q999']:.0f}**. Un saut doit franchir le seuil en un "
        "seul pas de temps, qui dépend donc du pas d'acquisition du fichier."
    )

    return {"transitoire": transitoire, "permanent": permanent, "pas": pas,
            "zones_max": zones_max}


def _boutons(session, serie, seuils):

    c1, c2, c3 = st.columns([1, 1, 1.2])

    if c1.button("Détecter", icon=":material/search:", width="stretch"):
        _detecter(serie, seuils)
        st.rerun()

    if c2.button("Nettoyer", type="primary", icon=":material/auto_fix_high:",
                 width="stretch"):
        _nettoyer(serie, seuils)
        st.rerun()

    if c3.button("Annuler le nettoyage", icon=":material/undo:",
                 width="stretch"):
        serie.dataset.reset()
        serie.reinitialiser_resultats()
        etat.oublier("e3_zones", "e3_figure", "e3_zooms", "e3_table",
                     "e3_effet")
        etat.retenir("e3_message",
                     ("ok", f"`{serie.cle}` est revenue à son état "
                      "d'origine. Les étapes suivantes sont à relancer pour "
                      "cette série ; les autres ne sont pas touchées."))
        st.rerun()


def _detecter(serie, seuils):
    """
    Montre les sauts sans rien changer.

    Les seuils des curseurs sont transmis à la détection. C'est ce qui lui
    évite de tourner sur ses propres seuils et d'annoncer des sauts que
    « Nettoyer » laisserait intacts.
    """

    with st.spinner("Détection…"):

        zones = serie.dataset.detect_needle_shifts(
            names=[serie.colonne],
            transient_kwargs={"min_shift": seuils["transitoire"]},
            permanent_kwargs={"min_one_step_shift": seuils["permanent"]},
        ).get(serie.colonne, [])

    valeurs = serie.dataset.data[serie.colonne]

    if not zones:
        etat.oublier("e3_figure", "e3_zooms", "e3_table")
        etat.retenir("e3_zones", [])
        etat.retenir("e3_message", (
            "attention",
            "**Aucun saut détecté avec ces seuils.** Abaissez-les pour que "
            "les sauts soient pris en compte.",
        ))
        return

    detaillees = min(seuils["zones_max"], len(zones))

    etat.retenir("e3_zones", zones)

    etat.retenir("e3_figure", tracer.vue_densemble_sauts(
        valeurs, zones, detaillees=detaillees,
        titre=None, ylabel="Variation (unité du fichier)",
    ))

    # Les numéros des zooms doivent être ceux de la vue d'ensemble : on
    # numérote sur **toutes** les zones, puis on coupe. L'inverse ferait
    # renvoyer les zooms à de mauvaises boîtes.
    etat.retenir("e3_zooms", [
        (numero, tracer.zoom_saut(valeurs, zone, numero=numero,
                                  ylabel="Variation"))
        for numero, zone in enumerate(zones, start=1)
        if numero <= detaillees
    ])

    etat.retenir("e3_table", pd.DataFrame([
        {"Zone": numero,
         "Type": zone.get("type"),
         "Date": zone.get("timestamp"),
         "Amplitude": zone.get("amplitude"),
         "Détaillée": "oui" if numero <= detaillees else "non"}
        for numero, zone in enumerate(zones, start=1)
    ]))

    reste = len(zones) - detaillees

    etat.retenir("e3_message", (
        "info",
        f"**{len(zones)} zone(s) de saut détectée(s).** Rien n'a été "
        "modifié : « Nettoyer » corrigera ces mêmes sauts."
        + (f" {reste} zone(s) non détaillée(s) — montez « Zones détaillées »."
           if reste else ""),
    ))


def _nettoyer(serie, seuils):
    """
    Corrige les sauts, et dit ce que la correction a retiré.
    """

    avant = serie.dataset.data[serie.colonne].copy()

    with st.spinner("Nettoyage…"):

        _, rapport = serie.dataset.clean(
            columns=[serie.colonne],
            transient_threshold=seuils["transitoire"],
            permanent_threshold=seuils["permanent"],
            freq=seuils["pas"],
            report=True,
        )

    apres = serie.dataset.data[serie.colonne]

    # Les étapes 4 à 7 portaient sur la série d'avant : les garder ferait
    # exporter des résultats qui ne correspondent plus aux données montrées.
    serie.reinitialiser_resultats()

    transitoires = rapport["transient"].get(serie.colonne, {})
    permanentes = rapport["permanent"].get(serie.colonne, {})

    etat.oublier("e3_zones", "e3_zooms", "e3_table")

    etat.retenir("e3_effet", tracer.avant_apres(
        avant, apres, ylabel="Variation (unité du fichier)",
    ))

    if not transitoires and not permanentes:
        etat.retenir("e3_message", (
            "attention",
            "**Aucun saut ne dépasse vos seuils : la série est inchangée.** "
            "Abaissez-les, en vous aidant des repères ci-dessus.",
        ))
        return

    ecart = (apres.reindex(avant.index) - avant).abs()

    # Un saut permanent décale toute la suite de la série : la somme des
    # décalages se retranche donc directement de la croissance mesurée. C'est
    # le chiffre qui révèle une sur-correction.
    retire = sum(abs(v) for v in permanentes.values())

    propre = avant.dropna()
    saison = abs(propre.iloc[-1] - propre.iloc[0]) if len(propre) else 0

    part = f"{100 * retire / saison:.0f} %" if saison else "indéterminée"

    etat.retenir("e3_message", (
        "ok",
        f"**Nettoyage appliqué à `{serie.cle}`.** "
        f"{len(transitoires)} saut(s) transitoire(s) et "
        f"{len(permanentes)} saut(s) permanent(s) corrigés, "
        f"{int((ecart > 0).sum())} points modifiés.\n\n"
        f"Les sauts permanents retirent **{retire:.0f}** de variation "
        f"cumulée, soit **{part}** de la variation totale de la série. "
        "Au-delà de quelques dizaines de pour cent, vérifiez sur les zooms "
        "de « Détecter » qu'il s'agit bien de sauts d'aiguille et non de "
        "croissance : remontez les seuils, puis « Annuler » et recommencez.",
    ))


def _resultats(serie):

    effet = etat.rappeler("e3_effet")

    if effet is not None:
        st.subheader("Effet du nettoyage")
        st.plotly_chart(effet, width="stretch",
                        config={"displaylogo": False})

    figure = etat.rappeler("e3_figure")

    if figure is None:
        return

    st.subheader("Sauts détectés")
    st.caption(
        "Chaque saut porte un repère triangulaire numéroté, de taille fixe à "
        "tous les niveaux de zoom, et une boîte serrée en pointillé ou en "
        "trait plein. Zoomez au rectangle sur un repère : la boîte, "
        "invisible de loin, encadre précisément le saut."
    )
    st.plotly_chart(figure, width="stretch", config={"displaylogo": False})

    table = etat.rappeler("e3_table")

    if table is not None:
        st.dataframe(table, width="stretch", hide_index=True)

    zooms = etat.rappeler("e3_zooms") or []

    if not zooms:
        return

    st.subheader(f"Vérification des {len(zooms)} première(s) zone(s)")
    st.caption("Les numéros sont ceux des repères ci-dessus.")

    for numero, zoom in zooms:
        st.plotly_chart(zoom, width="stretch",
                        config={"displaylogo": False},
                        key=f"e3_zoom_{numero}")
