# Installation de l'environnement Python

## 0. Version de Python

Utiliser **Python 3.12 ou 3.13**.

Éviter Python 3.14 : `csaps` ne déclare pas encore ce support. Et ne pas
laisser pip choisir librement `scipy` : `pygam` exige `scipy < 1.17` et
l'installation échoue au-delà. La borne est déjà inscrite dans
`requirements.txt`.

## 1. Créer l'environnement virtuel

Depuis le dossier racine du projet :

```bash
python3.13 -m venv .venv
```

Sous Linux ou macOS :

```bash
source .venv/bin/activate
```

Sous Windows CMD :

```cmd
.venv\Scripts\activate
```

Sous PowerShell :

```powershell
.venv\Scripts\Activate.ps1
```

## 2. Installer les dépendances

```bash
python -m pip install --upgrade pip
python -m pip install -r requirements.txt
```

## 3. Utiliser l'environnement dans Jupyter

```bash
python -m ipykernel install --user --name dendro --display-name "Python (dendro)"
```

Puis sélectionner le kernel **Python (dendro)** dans VS Code ou JupyterLab.

## 4. Vérifier l'installation

```bash
python -c "import numpy, pandas, matplotlib, scipy, pygam, csaps, sklearn, statsmodels, openpyxl, ipywidgets, ipympl; print('Installation OK')"
```

Puis, depuis le dossier `code/lvdt` :

```bash
python -c "from DendroDataset import DendroDataset; print('Modules OK')"
```

## 5. Lancer l'outil

```bash
jupyter lab
```

Ouvrir **`code/lvdt/Analyse_dendrometrique.ipynb`**, choisir le kernel
*Python (dendro)*, puis menu *Run* et *Run All Cells*.

C'est le notebook destiné à l'équipe : il ne contient aucun code visible,
seulement huit panneaux de réglages et de boutons.

Les graphiques sont interactifs : chacun porte une petite barre d'outils sur
sa gauche, avec la loupe pour zoomer sur un rectangle, la croix fléchée pour
se déplacer dans le graphique, et la maison pour revenir à la vue d'ensemble.
La molette zoome également.

Cette interactivité vient du paquet `ipympl`. S'il n'est pas installé, l'outil
fonctionne quand même, mais les graphiques sont des images fixes.

## 6. Vérifier que l'outil fonctionne

Depuis le dossier `code/lvdt` :

```bash
python tests_outil.py
```

Le script enchaîne les huit panneaux sur le jeu de données
`data/dendro_pechers.csv` et affiche une ligne par vérification. À lancer
après toute modification du code.

## Variante avec conda

Si vous utilisez conda ou mamba plutôt que venv :

```bash
mamba create -n dendro -c conda-forge python=3.13 numpy pandas "scipy<1.17" \
    matplotlib scikit-learn statsmodels openpyxl \
    jupyterlab notebook ipywidgets ipykernel
mamba activate dendro
python -m pip install pygam csaps ipympl
python -m ipykernel install --user --name dendro --display-name "Python (dendro)"
```

`pygam` et `csaps` ne sont pas sur conda-forge, ils s'installent par pip dans
l'environnement conda. `ipympl` y est, mais l'installer par pip au même moment
évite un conflit de résolution.

## Remarque importante

Les fichiers Python du projet (`DendroDataset.py`, `dendro_ui.py`,
`analysis.py`, `spline.py`, etc.) ne sont pas installés par
`requirements.txt`. Ils doivent rester dans le projet et être importables
depuis le notebook, c'est-à-dire dans le même dossier que celui-ci.

`requirements.txt` ne contient que les bibliothèques externes.
