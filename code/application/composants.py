"""
Briques d'affichage communes à plusieurs étapes.
"""

import html

import streamlit as st


def tableau_definitions(entetes, lignes, largeurs):
    """
    Un tableau dont la dernière colonne porte un paragraphe.

    `st.dataframe` met chaque cellule sur **une seule ligne** et tronque le
    reste : les modes de calcul, qui font deux ou trois lignes, y deviennent
    illisibles, et élargir la colonne ne sert à rien puisque le texte ne se
    replie pas. On rend donc un vrai tableau HTML, où le texte se replie, en
    imposant les largeurs pour que les colonnes courtes — un nom, une unité —
    ne mangent pas la place de la colonne explicative.

    Parameters
    ----------
    entetes : list of str
    lignes : list of list
        Une liste de cellules par ligne, dans l'ordre des en-têtes.
    largeurs : list of str
        Une largeur CSS par colonne, par exemple « 18% ». Mettre la colonne
        longue en dernier et lui laisser la plus grande part.
    """

    def cellule(valeur):
        return html.escape("" if valeur is None else str(valeur))

    colonnes = "".join(f'<col style="width:{l}">' for l in largeurs)

    tete = "".join(
        f'<th style="text-align:left;padding:6px 12px 6px 0;'
        f'border-bottom:1px solid #D7DCD5;font-weight:600;'
        f'color:#4C544E">{cellule(e)}</th>'
        for e in entetes
    )

    corps = "".join(
        "<tr style='vertical-align:top'>"
        + "".join(
            f'<td style="padding:7px 12px 7px 0;'
            f'border-bottom:1px solid #F0F3EF">{cellule(c)}</td>'
            for c in ligne
        )
        + "</tr>"
        for ligne in lignes
    )

    st.markdown(
        "<table style='border-collapse:collapse;width:100%;"
        "table-layout:fixed;font-size:0.86rem;line-height:1.45'>"
        f"<colgroup>{colonnes}</colgroup>"
        f"<thead><tr>{tete}</tr></thead><tbody>{corps}</tbody></table>",
        unsafe_allow_html=True,
    )
