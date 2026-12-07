"""
PiafLVDT — interface web.

Seconde interface du projet, à côté du notebook `Analyse_dendrometrique.ipynb`
qui continue de vivre. Les deux s'appuient sur les mêmes modules métier et sur
les mêmes classes `Serie` et `Session` : il n'y a qu'une définition de ce
qu'est une série.

Lancement, depuis la racine du projet :

    streamlit run code/application/app.py

Deux partis pris commandent toute l'organisation.

**La barre de gauche porte l'état, la zone principale porte l'étape.** Les
séries, la période et l'avancement sont visibles en permanence ; les
réglages, boutons et résultats changent avec l'étape.

**Rien ne se recalcule tout seul.** Streamlit réexécute le script entier à
chaque clic : si les calculs n'étaient pas derrière un bouton, ajuster un
curseur relancerait douze modèles GAM. Chaque étape calcule sur commande,
range son résultat dans `etat`, et se contente de le réafficher ensuite.

C'est aussi pourquoi la navigation passe par un sélecteur et non par
`st.tabs` : Streamlit exécute le corps de **tous** les onglets à chaque
interaction, ce qui ferait redessiner huit étapes pour un clic.
"""

import amorce  # noqa: F401  — met code/lvdt sur le chemin, avant tout le reste

import streamlit as st

import barre_laterale
import etat
from amorce import DOSSIER_APPLICATION
from etapes import e1_donnees, e2_series, e3_nettoyage


LOGO = DOSSIER_APPLICATION / "static" / "logo_piaf.png"

st.set_page_config(
    page_title="PiafLVDT — analyse dendrométrique",
    page_icon=str(LOGO) if LOGO.is_file() else "🌳",
    layout="wide",
    initial_sidebar_state="expanded",
)

# Quelques retouches que le thème ne couvre pas : une barre latérale un peu
# plus large que le défaut, les séries y tenant mal, et des marges resserrées.
st.markdown(
    """
    <style>
      section[data-testid="stSidebar"] { width: 360px !important; }
      section[data-testid="stSidebar"] > div { width: 360px !important; }
      div.block-container { padding-top: 2.2rem; padding-bottom: 4rem; }
      h1 { font-size: 1.6rem !important; letter-spacing: -0.02em; }
      h2 { font-size: 1.15rem !important; }
      h3 { font-size: 1rem !important; }
    </style>
    """,
    unsafe_allow_html=True,
)


def _a_construire(numero, titre, resume):
    """
    Marque une étape encore à écrire, sans faire croire qu'elle fonctionne.
    """

    st.title(titre)
    st.info(
        f"**Étape {numero} en cours d'écriture.** {resume}\n\n"
        "Elle reste disponible dans le notebook, qui fonctionne comme avant.",
        icon=":material/construction:",
    )


PANNEAUX = {
    etat.ETAPES[0]: e1_donnees.afficher,
    etat.ETAPES[1]: e2_series.afficher,
    etat.ETAPES[2]: e3_nettoyage.afficher,
    etat.ETAPES[3]: lambda: _a_construire(
        4, "Indicateurs journaliers",
        "Statistiques sur des fenêtres de 24 heures, calculées pour toutes "
        "les séries analysées.",
    ),
    etat.ETAPES[4]: lambda: _a_construire(
        5, "Indicateurs écophysiologiques",
        "GRO, TWD, TREX, Ω et vitesse de croissance, d'après Feuer et al. "
        "(2025).",
    ),
    etat.ETAPES[5]: lambda: _a_construire(
        6, "Lissage GAM",
        "Un modèle ajusté par série retenue, sur les médianes journalières.",
    ),
    etat.ETAPES[6]: lambda: _a_construire(
        7, "Taux de croissance et dates",
        "La dérivée du lissage, et les dates de début et de fin de saison.",
    ),
    etat.ETAPES[7]: lambda: _a_construire(
        8, "Export",
        "Un jeu de fichiers CSV par série retenue.",
    ),
}


barre_laterale.dessiner()

choix = st.segmented_control(
    "Étape",
    options=etat.ETAPES,
    default=etat.etape_courante(),
    key="piaflvdt_etape",
    label_visibility="collapsed",
)

PANNEAUX.get(choix or etat.ETAPES[0], e1_donnees.afficher)()
