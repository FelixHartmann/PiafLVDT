"""
D'où viennent les fichiers de mesures.

Tout l'accès aux fichiers est enfermé ici, et le reste de l'application ne
manipule que des **chemins**. C'est ce qui permettra de passer de l'exécution
locale, où l'on parcourt les dossiers `data/` du projet, à un hébergement sur
serveur, où l'équipe téléversera ses fichiers : seul ce module changera.

Les deux modes fonctionnent déjà. En local, la liste des dossiers sert de
point de départ ; un fichier déposé dans la zone de téléversement est écrit
dans un dossier temporaire propre à la session et devient un chemin comme un
autre.
"""

import tempfile
from pathlib import Path

from amorce import RACINE


# Extensions que `DendroDataset.load` et `catalogue` savent lire.
EXTENSIONS = (".csv", ".txt", ".dat", ".xlsx", ".xls")


def dossiers_par_defaut():
    """
    Les dossiers de données du projet.

    Mêmes dossiers que le notebook, pour que les deux interfaces proposent
    les mêmes fichiers.
    """

    return [RACINE / "data", RACINE / "data2", RACINE / "data_fruitiers"]


def fichiers_disponibles(dossiers=None):
    """
    Les fichiers de mesures trouvés dans ces dossiers, triés.
    """

    trouves = []

    for dossier in (dossiers or dossiers_par_defaut()):

        if not dossier.is_dir():
            continue

        for chemin in sorted(dossier.iterdir()):
            if chemin.suffix.lower() in EXTENSIONS:
                trouves.append(chemin)

    return trouves


def libelle(chemin):
    """
    Le nom court d'un fichier, tel qu'on le montre dans une liste.
    """

    chemin = Path(chemin)

    return f"{chemin.parent.name} / {chemin.name}"


def _dossier_depot():
    """
    Le dossier où atterrissent les fichiers téléversés.

    Un seul dossier par processus : les fichiers y restent le temps de la
    session, puis le système les nettoie.
    """

    global _DEPOT

    try:
        return _DEPOT
    except NameError:
        pass

    _DEPOT = Path(tempfile.mkdtemp(prefix="piaflvdt_"))

    return _DEPOT


def enregistrer_televersement(fichier):
    """
    Écrit un fichier téléversé sur le disque et renvoie son chemin.

    L'objet reçu est celui de `st.file_uploader`. Le reste de l'application
    ne voit qu'un chemin, exactement comme pour un fichier choisi dans
    `data/` — c'est tout l'intérêt de passer par ici.
    """

    cible = _dossier_depot() / fichier.name

    cible.write_bytes(fichier.getbuffer())

    return cible
