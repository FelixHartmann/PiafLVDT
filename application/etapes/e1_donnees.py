"""
Étape 1 — fichiers et séries.

Trois temps, et l'ordre compte : inspecter des fichiers, ce qui en donne la
liste des capteurs **sans rien charger** ; choisir les séries voulues, au
besoin dans plusieurs fichiers ; les charger.

L'inspection ne lit que les 200 premières lignes de chaque fichier. C'est ce
qui permet de proposer les capteurs de dix fichiers sans les ouvrir, puis de
ne mettre en mémoire qu'une colonne d'un fichier qui en porte douze.
"""

from pathlib import Path

import pandas as pd
import streamlit as st

import acces_fichiers
import etat
from catalogue import apercu_fichier, cle_serie


def afficher():

    session = etat.session()

    st.title("Fichiers et séries")
    st.caption(
        "Inspecter des fichiers, choisir les séries voulues, les charger. "
        "Seules les séries chargées occupent de la mémoire."
    )

    _montrer_message()

    _inspecter(session)
    _choisir(session)
    _en_memoire(session)


def _montrer_message():
    """
    Affiche le compte rendu de la dernière action, qui a survécu au rechargement.
    """

    message = etat.rappeler("e1_message")

    if not message:
        return

    niveau, texte = message

    {"ok": st.success, "attention": st.warning, "erreur": st.error}[niveau](texte)

    etat.oublier("e1_message")


# ---------------------------------------------------------------------------
# 1. Inspecter
# ---------------------------------------------------------------------------

def _inspecter(session):

    st.subheader("1 · Inspecter des fichiers")

    gauche, droite = st.columns([3, 2])

    with gauche:
        trouves = acces_fichiers.fichiers_disponibles()

        choisis = st.multiselect(
            "Fichiers du projet",
            options=trouves,
            format_func=acces_fichiers.libelle,
            help="Les dossiers data/, data2/ et data_fruitiers/ du projet.",
        )

        saisi = st.text_input(
            "Ou un chemin complet",
            placeholder="/chemin/vers/mesures.csv",
        )

    with droite:
        deposes = st.file_uploader(
            "Ou déposer des fichiers",
            type=[e.lstrip(".") for e in acces_fichiers.EXTENSIONS],
            accept_multiple_files=True,
            help="Utile pour un fichier qui n'est pas dans les dossiers du "
                 "projet. Il sera écrit dans un dossier temporaire.",
        )

    if not st.button("Inspecter", type="secondary", icon=":material/search:"):
        return

    chemins = [Path(c) for c in choisis]

    if saisi.strip():
        chemins.append(Path(saisi.strip()))

    for depose in deposes or []:
        chemins.append(acces_fichiers.enregistrer_televersement(depose))

    if not chemins:
        etat.retenir("e1_message",
                     ("attention", "Aucun fichier choisi à inspecter."))
        st.rerun()

    refus = []

    with st.spinner("Lecture des en-têtes…"):

        for chemin in chemins:

            if not chemin.exists():
                refus.append(f"`{chemin}` : fichier introuvable")
                continue

            try:
                session.fichiers[str(chemin)] = apercu_fichier(chemin)

            except Exception as erreur:
                # Un fichier illisible ne doit pas emporter les autres.
                refus.append(f"**{chemin.name}** : {erreur}")

    series = sum(len(c["colonnes"]) for c in session.fichiers.values())

    texte = (f"{len(session.fichiers)} fichier(s) inspecté(s), "
             f"{series} série(s) disponible(s). Rien n'est encore chargé : "
             "seules les premières lignes ont été lues.")

    if refus:
        texte += "\n\nNon lu(s) :\n- " + "\n- ".join(refus)

    etat.retenir("e1_message", ("attention" if refus else "ok", texte))
    st.rerun()


# ---------------------------------------------------------------------------
# 2. Choisir
# ---------------------------------------------------------------------------

def _catalogue(session):
    """
    Les séries de tous les fichiers inspectés, en un seul tableau.
    """

    lignes = []

    for chemin, apercu in session.fichiers.items():

        resume = apercu["resume"].set_index("Série")

        for colonne in apercu["colonnes"]:

            info = resume.loc[colonne] if colonne in resume.index else {}

            lignes.append({
                "Charger": False,
                "Série": str(colonne),
                "Fichier": Path(chemin).name,
                "Minimum": info.get("Minimum"),
                "Maximum": info.get("Maximum"),
                "Remarque": info.get("Remarque", ""),
                "_chemin": chemin,
            })

    return pd.DataFrame(lignes)


def _choisir(session):

    st.subheader("2 · Choisir les séries")

    if not session.fichiers:
        st.info("Inspectez d'abord un fichier ci-dessus.",
                icon=":material/info:")
        return

    st.caption(
        "Minimum et maximum portent sur les premières lignes seulement : ils "
        "servent à repérer les colonnes qui ne sont pas des capteurs. "
        "Attention, une vraie série peut démarrer à zéro et paraître "
        "constante."
    )

    catalogue = _catalogue(session)

    # La clé dépend des fichiers inspectés : inspecter un fichier de plus
    # repart d'un tableau propre plutôt que de reporter les cases cochées
    # sur des lignes qui ont changé de place.
    cle = "catalogue_" + "|".join(sorted(session.fichiers))

    edite = st.data_editor(
        catalogue,
        key=cle,
        width="stretch",
        hide_index=True,
        disabled=["Série", "Fichier", "Minimum", "Maximum", "Remarque"],
        column_order=["Charger", "Série", "Fichier",
                      "Minimum", "Maximum", "Remarque"],
        column_config={
            "Charger": st.column_config.CheckboxColumn(
                "Charger", width="small", default=False),
            "Minimum": st.column_config.NumberColumn(format="%.4g"),
            "Maximum": st.column_config.NumberColumn(format="%.4g"),
            "Remarque": st.column_config.TextColumn(width="medium"),
        },
    )

    retenues = edite[edite["Charger"]]

    st.subheader("3 · Charger")

    c1, c2, c3, c4 = st.columns([1, 1, 1, 2], vertical_alignment="bottom")

    unite = c1.selectbox("Unité du fichier", ["um", "mm", "cm", "m"], index=0)
    grandeur = c2.selectbox("Grandeur",
                            ["diameter", "radius", "circumference"], index=0)
    points = c3.number_input("Points par jour", min_value=0, value=0, step=1,
                             help="0 : déduit du fichier, le bon réglage "
                                  "dans presque tous les cas.")

    charger = c4.button(
        f"Charger les {len(retenues)} série(s) choisie(s)",
        type="primary", icon=":material/download:",
        disabled=retenues.empty, width="stretch",
    )

    st.caption(
        "Ces trois réglages s'appliquent aux séries du chargement suivant. "
        "Pour des fichiers d'unités différentes, chargez-les en deux fois : "
        "chaque série garde ensuite la sienne."
    )

    if not charger:
        return

    # Regroupées par fichier : chacun n'est lu qu'une fois, quel que soit le
    # nombre de colonnes qu'on lui demande.
    par_fichier = {}

    for _, ligne in retenues.iterrows():
        par_fichier.setdefault(ligne["_chemin"], []).append(ligne["Série"])

    deja = [cle_serie(chemin, colonne)
            for chemin, colonnes in par_fichier.items()
            for colonne in colonnes
            if cle_serie(chemin, colonne) in session.series]

    ajoutees, refus = [], []

    with st.spinner("Chargement des séries…"):

        for chemin, colonnes in par_fichier.items():

            try:
                ajoutees.extend(session.ajouter_series(
                    chemin, colonnes,
                    unite=unite, grandeur=grandeur,
                    points_par_jour=points if points > 0 else None,
                ))

            except Exception as erreur:
                refus.append(f"**{Path(chemin).name}** : {erreur}")

    if not ajoutees:
        etat.retenir("e1_message",
                     ("erreur", "Aucune série chargée.\n\n- "
                      + "\n- ".join(refus)))
        st.rerun()

    texte = (f"{len(ajoutees)} série(s) chargée(s). "
             f"{len(session.series)} en mémoire au total, toutes cochées "
             "« Analysée » et « Affichée » à gauche.")

    if deja:
        texte += ("\n\nRechargée(s) depuis le fichier : "
                  + ", ".join(f"`{c}`" for c in deja)
                  + " — leur nettoyage et leurs résultats sont à refaire.")

    if refus:
        texte += "\n\nNon chargée(s) :\n- " + "\n- ".join(refus)

    etat.retenir("e1_message", ("attention" if refus else "ok", texte))
    st.rerun()


# ---------------------------------------------------------------------------
# Séries en mémoire
# ---------------------------------------------------------------------------

def _en_memoire(session):

    st.subheader("Séries en mémoire")

    if not session.series:
        st.caption("Aucune série chargée pour l'instant.")
        return

    lignes = []

    for serie in session.series.values():

        donnees = serie.dataset.data
        pas = donnees.index.to_series().diff().median()

        lignes.append({
            "Série": serie.cle,
            "Lignes": len(donnees),
            "Début": donnees.index.min().date(),
            "Fin": donnees.index.max().date(),
            "Pas": str(pas),
            "Points/jour": serie.dataset.points_per_day,
            "Unité": serie.unite,
            "Nettoyée": "oui" if serie.nettoyee() else "non",
        })

    st.dataframe(pd.DataFrame(lignes), width="stretch", hide_index=True)

    gauche, droite = st.columns([3, 1], vertical_alignment="bottom")

    a_retirer = gauche.multiselect(
        "Séries à retirer de la mémoire",
        options=list(session.series),
        help="Les retirer libère la mémoire et les enlève de toutes les "
             "listes.",
    )

    if droite.button("Retirer", icon=":material/delete:",
                     disabled=not a_retirer, width="stretch"):

        session.retirer_series(a_retirer)

        etat.retenir("e1_message",
                     ("ok", f"{len(a_retirer)} série(s) retirée(s). "
                      f"Il en reste {len(session.series)} en mémoire."))
        st.rerun()
