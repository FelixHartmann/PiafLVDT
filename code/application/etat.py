"""
Le pont entre l'objet `Session` du projet et l'état de Streamlit.

Streamlit réexécute tout le script à chaque clic. Ce qui doit survivre d'une
exécution à l'autre vit donc dans `st.session_state` — et **pas** dans un
cache (`st.cache_data`), qui sérialise ses valeurs : un `Serie` qu'on nettoie
est un objet mutable, il n'y survivrait pas, et le nettoyage serait perdu
sans le moindre message.

D'où la règle de toute l'application : **rien ne se calcule tout seul.**
Chaque étape calcule sur un clic de bouton, range son résultat ici, et se
contente de le réafficher aux exécutions suivantes.
"""

import streamlit as st

from plot_plotly import couleur
from series import Session


_CLE_SESSION = "piaflvdt_session"
_CLE_ETAPE = "piaflvdt_etape"


def session():
    """
    La `Session` du projet, créée au premier passage.
    """

    if _CLE_SESSION not in st.session_state:
        st.session_state[_CLE_SESSION] = Session()

    return st.session_state[_CLE_SESSION]


def teintes():
    """
    La couleur de chaque série chargée, par son rang de chargement.

    Passer par le rang et non par la place dans la liste affichée est ce qui
    garantit qu'une série garde sa couleur quand on en masque une autre.
    """

    return {cle: couleur(serie.rang)
            for cle, serie in session().series.items()}


# -- mémoire des étapes -----------------------------------------------------

def retenir(cle, valeur):
    """
    Range un résultat d'étape pour les exécutions suivantes.
    """

    st.session_state[f"resultat_{cle}"] = valeur


def rappeler(cle, defaut=None):
    """
    Relit un résultat d'étape.
    """

    return st.session_state.get(f"resultat_{cle}", defaut)


def oublier(*cles):
    """
    Efface des résultats d'étape devenus faux.
    """

    for cle in cles:
        st.session_state.pop(f"resultat_{cle}", None)


# -- navigation -------------------------------------------------------------

ETAPES = [
    "1 · Données",
    "2 · Séries et période",
    "3 · Nettoyage",
    "4 · Indicateurs journaliers",
    "5 · Écophysiologie",
    "6 · Lissage GAM",
    "7 · Taux et dates",
    "8 · Export",
]


def etape_courante():

    return st.session_state.get(_CLE_ETAPE, ETAPES[0])


def aller_a(etape):

    st.session_state[_CLE_ETAPE] = etape


# -- petits services communs ------------------------------------------------

def exiger(condition, consigne):
    """
    Refuse poliment de continuer tant qu'une étape amont manque.

    Returns
    -------
    bool
        True si l'on peut continuer.
    """

    if condition:
        return True

    st.info(consigne, icon=":material/info:")

    return False


def series_a_afficher():
    """
    Les séries à tracer : celles qui sont cochées « Affichée », réduites à
    celles qui sont analysées.
    """

    return session().series_affichees()
