"""
Rend les modules métier importables par l'application.

Les modules du projet sont des fichiers plats importés par leur nom nu
(`from DendroDataset import DendroDataset`), ce qui suppose que `lvdt`
soit sur le chemin d'import. Le notebook y parvient parce qu'il est exécuté
depuis ce dossier ; l'application, elle, vit ailleurs.

Importer ce module ajoute `lvdt` au chemin. Il doit donc venir **avant**
tout import métier. `app.py` (à la racine, point d'entrée Streamlit) ajoute
en outre `application/`, son propre dossier, qu'aucun autre module ne
pourrait trouver en premier.
"""

import sys
from pathlib import Path

# application/amorce.py -> application -> racine du projet
DOSSIER_APPLICATION = Path(__file__).resolve().parent
RACINE = DOSSIER_APPLICATION.parent
DOSSIER_METIER = RACINE / "lvdt"

if str(DOSSIER_METIER) not in sys.path:
    sys.path.insert(0, str(DOSSIER_METIER))
