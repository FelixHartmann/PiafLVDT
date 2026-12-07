"""
Étape 8 — export.

Un jeu de fichiers CSV par série analysée, séparateur point-virgule, aux
mêmes noms que ceux du notebook : `{fichier}_{capteur}_{contenu}.csv`.
Chaque série est exportée seule, puisque c'est elle, et elle seule, qui a
reçu son nettoyage.

Deux façons de récupérer les fichiers, et la seconde n'est pas un ajout de
confort : **écrire dans un dossier n'a de sens qu'en local.** Le jour où
l'application tournera sur un serveur, le dossier sera celui du serveur et
l'équipe n'y aura pas accès. Le téléchargement d'une archive est la même
chose, par le navigateur.
"""

import io
import zipfile
from pathlib import Path

import pandas as pd
import streamlit as st

import etat


def afficher():

    session = etat.session()

    st.title("Export")
    st.caption(
        "Un jeu de fichiers CSV par série analysée, séparateur "
        "point-virgule. Le nom de chaque fichier porte celui du fichier "
        "d'origine et celui du capteur."
    )

    if not etat.exiger(
        bool(session.series_selectionnees()),
        "Cochez au moins une série « Analysée » à gauche.",
    ):
        return

    quoi = _choix()

    fichiers, manques = _preparer(session, quoi)

    _apercu(fichiers, manques)

    if not fichiers:
        return

    _telecharger(fichiers)
    _ecrire_sur_disque(fichiers)


def _choix():

    c1, c2 = st.columns(2)

    return {
        "serie": c1.checkbox("Série nettoyée", value=True, key="e8_serie"),
        "journaliers": c1.checkbox("Indicateurs journaliers", value=True,
                                   key="e8_journaliers"),
        "ecophysio": c2.checkbox(
            "Indicateurs écophysiologiques (GRO, TWD, TREX, Ω)",
            value=False, key="e8_ecophysio"),
        "dates": c2.checkbox("Dates de croissance", value=True,
                             key="e8_dates"),
    }


def _csv(tableau, index=True):
    """
    Un tableau au format du projet : point-virgule, UTF-8 avec BOM.

    Le BOM n'est pas une coquetterie : sans lui, Excel ouvre les accents de
    travers sous Windows.
    """

    return tableau.to_csv(sep=";", index=index).encode("utf-8-sig")


def _dates_en_tableau(serie):
    """
    Les dates de croissance, dans la forme attendue à l'export.

    La première colonne s'appelle `year` et non `name` : la branche GAM
    produit un dictionnaire indexé par année.
    """

    return pd.DataFrame([
        {"year": an,
         "start": bornes.get("start"),
         "stop": bornes.get("stop")}
        for an, bornes in serie.dates_croissance.items()
    ])


def _preparer(session, quoi):
    """
    Construit le contenu de chaque fichier, sans rien écrire.

    Returns
    -------
    (dict, list)
        {nom de fichier: octets}, et les raisons des exports non faits.
    """

    fichiers, manques = {}, []

    for serie in session.series_selectionnees():

        base = Path(serie.chemin).stem
        colonne = serie.colonne.replace("/", "_")
        prefixe = f"{base}_{colonne}"

        if quoi["serie"]:
            fichiers[f"{prefixe}_serie_nettoyee.csv"] = _csv(
                serie.dataset.data[[serie.colonne]]
            )

        if quoi["journaliers"]:
            if serie.indicateurs is None:
                manques.append(f"**{serie.cle}** : indicateurs journaliers "
                               "non calculés (étape 4)")
            else:
                fichiers[f"{prefixe}_indicateurs_journaliers.csv"] = _csv(
                    serie.indicateurs
                )

        if quoi["ecophysio"]:
            if serie.ecophysio is None:
                manques.append(f"**{serie.cle}** : indicateurs "
                               "écophysiologiques non calculés (étape 5)")
            else:
                fichiers[f"{prefixe}_ecophysiologie.csv"] = _csv(
                    serie.ecophysio
                )

        if quoi["dates"]:
            if serie.dates_croissance is None:
                manques.append(f"**{serie.cle}** : dates de croissance non "
                               "calculées (étape 7)")
            else:
                fichiers[f"{prefixe}_growth_onset_cessation.csv"] = _csv(
                    _dates_en_tableau(serie), index=False
                )

    return fichiers, manques


def _apercu(fichiers, manques):

    for manque in manques:
        st.warning(manque, icon=":material/warning:")

    if not fichiers:
        st.info("Rien à exporter : cochez au moins un contenu ci-dessus, et "
                "calculez-le aux étapes correspondantes.",
                icon=":material/info:")
        return

    st.subheader(f"{len(fichiers)} fichier(s) à exporter")

    st.dataframe(
        pd.DataFrame([
            {"Fichier": nom, "Taille": f"{len(contenu) / 1024:,.0f} Ko"
                .replace(",", " ")}
            for nom, contenu in fichiers.items()
        ]),
        width="stretch", hide_index=True,
    )


def _telecharger(fichiers):

    archive = io.BytesIO()

    with zipfile.ZipFile(archive, "w", zipfile.ZIP_DEFLATED) as zip_:
        for nom, contenu in fichiers.items():
            zip_.writestr(nom, contenu)

    st.download_button(
        f"Télécharger les {len(fichiers)} fichiers (archive zip)",
        data=archive.getvalue(),
        file_name="piaflvdt_resultats.zip",
        mime="application/zip",
        type="primary",
        icon=":material/download:",
    )


def _ecrire_sur_disque(fichiers):

    with st.expander("Ou écrire les fichiers dans un dossier de la machine"):

        st.caption(
            "Utile en local. Sur un serveur, le dossier serait celui du "
            "serveur : préférez alors le téléchargement."
        )

        gauche, droite = st.columns([3, 1], vertical_alignment="bottom")

        dossier = gauche.text_input("Dossier", value="./resultats",
                                    key="e8_dossier")

        if not droite.button("Écrire", icon=":material/save:",
                             width="stretch"):
            return

        cible = Path(dossier).expanduser()

        try:
            cible.mkdir(parents=True, exist_ok=True)

            for nom, contenu in fichiers.items():
                (cible / nom).write_bytes(contenu)

        except OSError as erreur:
            st.error(f"Écriture impossible dans `{cible}` : {erreur}")
            return

        st.success(
            f"{len(fichiers)} fichier(s) écrit(s) dans `{cible.resolve()}`."
        )
