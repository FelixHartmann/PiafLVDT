"""
Rend les modules métier importables par l'application.

Les modules du projet sont des fichiers plats importés par leur nom nu
(`from DendroDataset import DendroDataset`), ce qui suppose que `code/lvdt`
soit sur le chemin d'import. Le notebook y parvient parce qu'il est exécuté
depuis ce dossier ; l'application, elle, vit ailleurs.

Importer ce module ajoute `code/lvdt` au chemin. Il doit donc venir **avant**
tout import métier, et `app.py` s'en charge une fois pour toutes.
"""

import sys
from pathlib import Path

# code/application/amorce.py -> code/application -> code -> racine du projet
DOSSIER_APPLICATION = Path(__file__).resolve().parent
RACINE = DOSSIER_APPLICATION.parent.parent
DOSSIER_METIER = RACINE / "code" / "lvdt"

if str(DOSSIER_METIER) not in sys.path:
    sys.path.insert(0, str(DOSSIER_METIER))
