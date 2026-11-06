"""
Catalogue des fichiers de mesures et chargement sélectif des séries.

Deux opérations, volontairement séparées, parce que l'outil doit pouvoir
proposer une liste de capteurs **avant** d'avoir chargé quoi que ce soit :

- `apercu_fichier` ne lit que les premières lignes d'un fichier et dit quelles
  séries il contient ;
- `lire_colonnes` relit ensuite le fichier en ne gardant que les colonnes
  demandées.

Sans cette séparation, afficher la liste des capteurs de dix fichiers
obligerait à charger ces dix fichiers entiers pour n'en garder, souvent,
qu'une colonne chacun. Le pas de 15 minutes d'une saison fait déjà 35 000
lignes par capteur : la mémoire se remplit vite, et pour rien.

Tout passe par `io_utils`, qui sait déjà composer avec les fichiers de mesures
réels : encodages variables, séparateur `;`, décimale `,`, en-têtes
partiellement vides, colonne d'index incrémentale en tête.
"""

import contextlib
import io
from pathlib import Path

import pandas as pd

from io_utils import (
    convert_numeric_string_columns,
    prepare_dataframe,
    read_csv_safe,
)


# Fichiers lus par pandas en tableur plutôt qu'en texte.
_EXTENSIONS_TABLEUR = (".xlsx", ".xls")


@contextlib.contextmanager
def _silence():
    """
    Masque les diagnostics de `prepare_dataframe`.

    Cette fonction imprime une dizaine de lignes par appel — c'est voulu au
    chargement d'un fichier, mais inquisitionner dix fichiers en produirait des
    pages au milieu du panneau.
    """

    with contextlib.redirect_stdout(io.StringIO()):
        yield


def _lire_brut(chemin, usecols=None, lignes=None):
    """
    Lecture brute d'un fichier de mesures, avant toute mise en forme.

    Parameters
    ----------
    usecols : list of str, optional
        Colonnes à lire. Les autres ne sont pas même décodées.
    lignes : int, optional
        Nombre de lignes à lire, pour un simple aperçu.
    """

    chemin = str(chemin)

    if chemin.lower().endswith(_EXTENSIONS_TABLEUR):

        tableau = pd.read_excel(chemin, usecols=usecols, nrows=lignes)

        return convert_numeric_string_columns(tableau)

    return read_csv_safe(
        chemin,
        sep=None,
        decimal=",",
        engine="python",
        usecols=usecols,
        nrows=lignes,
    )


def cle_serie(chemin, colonne):
    """
    Nom sous lequel une série est désignée dans toute l'interface.

    Le nom du capteur seul ne suffit pas dès que deux fichiers sont ouverts :
    deux placettes peuvent très bien avoir chacune un capteur `NLT1`.
    """

    return f"{Path(chemin).stem} / {colonne}"


def apercu_fichier(chemin, lignes=200):
    """
    Dit quelles séries contient un fichier, sans le charger.

    Seules les `lignes` premières lignes sont lues : assez pour que
    `prepare_dataframe` reconnaisse la colonne de dates et pour donner un ordre
    de grandeur de chaque colonne, mille fois moins que le fichier entier.

    Returns
    -------
    dict
        - `chemin` : le fichier ;
        - `date` : nom de la colonne de dates ;
        - `colonnes` : noms des séries disponibles ;
        - `resume` : DataFrame donnant, par colonne, son minimum, son maximum
          et une remarque quand la colonne est constante.

    Notes
    -----
    La colonne de dates se récupère par `index.name` après mise en forme, et
    non en comparant les listes de colonnes d'avant et d'après : `prepare_dataframe`
    retire aussi les colonnes d'index incrémentales, qui disparaîtraient donc
    de la même manière.

    **Aucune colonne n'est écartée d'office.** Les fichiers à en-têtes vides
    produisent des colonnes `Unnamed: 4` qui ne sont pas des capteurs, mais
    elles contiennent de vraies valeurs (−200 constant dans
    `R0F0_B2_L2A2__92236418_2025_07_24_1.csv`) : rien ne permet de les
    distinguer à coup sûr d'un capteur en panne. Et l'inverse se produit aussi
    — `Increment_microns`, le capteur de ce même fichier, vaut 0 sur les 200
    premières lignes et paraîtrait donc constant. Le résumé donne de quoi
    trancher à l'œil, le choix reste à l'utilisateur.
    """

    with _silence():
        brut = _lire_brut(chemin, lignes=lignes)
        apercu = prepare_dataframe(brut.copy())

    lignes_resume = []

    for colonne in apercu.columns:

        valeurs = pd.to_numeric(apercu[colonne], errors="coerce")

        mini = valeurs.min()
        maxi = valeurs.max()

        # « Sur ces premières lignes », et pas « constante » tout court :
        # `Increment_microns` est bien le capteur du fichier
        # R0F0_B2_L2A2__…csv, mais il vaut 0 pendant les 200 premières lignes.
        # Une remarque affirmative ferait écarter la bonne colonne.
        if valeurs.notna().sum() == 0:
            remarque = "aucune valeur numérique sur ces premières lignes"
        elif mini == maxi:
            remarque = "ne varie pas sur ces premières lignes"
        else:
            remarque = ""

        lignes_resume.append({
            "Série": colonne,
            "Minimum": mini,
            "Maximum": maxi,
            "Remarque": remarque,
        })

    return {
        "chemin": str(chemin),
        "date": apercu.index.name,
        "colonnes": list(apercu.columns),
        "resume": pd.DataFrame(lignes_resume),
    }


def lire_colonnes(chemin, colonnes, colonne_date):
    """
    Charge un fichier en ne gardant que les colonnes demandées.

    Les colonnes écartées ne sont pas décodées du tout : c'est ce qui permet de
    puiser une seule série dans un fichier qui en porte douze.

    Parameters
    ----------
    chemin : str or Path
    colonnes : list of str
        Séries à charger, telles que les a nommées `apercu_fichier`.
    colonne_date : str
        Colonne de dates, donnée par `apercu_fichier`.

    Returns
    -------
    pandas.DataFrame
        Indexé par la date, avec exactement les colonnes demandées, dans
        l'ordre demandé.
    """

    colonnes = list(colonnes)

    voulues = [colonne_date] + [c for c in colonnes if c != colonne_date]

    try:
        with _silence():
            tableau = _lire_brut(chemin, usecols=voulues)

    except (ValueError, KeyError):
        # `usecols` refuse une colonne qu'il ne retrouve pas dans l'en-tête.
        # Plutôt que d'abandonner, on relit tout et on taille ensuite : on y
        # perd l'économie de mémoire, pas le résultat.
        with _silence():
            tableau = _lire_brut(chemin)

        absentes = [c for c in voulues if c not in tableau.columns]

        if absentes:
            raise ValueError(
                f"Colonne(s) introuvable(s) dans {Path(chemin).name} : "
                f"{', '.join(map(str, absentes))}."
            )

        tableau = tableau[voulues]

    with _silence():
        tableau = prepare_dataframe(tableau)

    # `prepare_dataframe` supprime les colonnes purement incrémentales. Une
    # série de mesures qui le serait par hasard disparaîtrait ici sans bruit.
    absentes = [c for c in colonnes if c not in tableau.columns]

    if absentes:
        raise ValueError(
            f"{', '.join(map(str, absentes))} : colonne(s) écartée(s) à la "
            f"lecture de {Path(chemin).name}, sans doute prise(s) pour une "
            "colonne d'index. Chargez le fichier entier au panneau 1 si vous "
            "en avez besoin."
        )

    return tableau[colonnes]
