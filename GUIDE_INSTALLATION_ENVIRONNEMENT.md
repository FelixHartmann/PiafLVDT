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

## 6. Lancer l'interface web

Depuis la racine du projet, l'environnement étant actif :

```bash
./lancer_application.sh
```

L'application s'ouvre dans le navigateur. C'est une seconde interface, à
côté du notebook, qui suit les mêmes huit étapes ; le notebook continue de
fonctionner comme avant.

Elle demande deux paquets de plus, déjà dans `requirements.txt` :

```bash
python -m pip install streamlit plotly
```

`plotly` y remplace `matplotlib` pour les graphiques : Streamlit n'affiche
une figure matplotlib qu'en image fixe, or l'inspection des sauts d'aiguille
repose sur le zoom.

## 7. Vérifier que l'outil fonctionne

Deux suites de tests, une par interface :

```bash
cd code/lvdt && python tests_outil.py
cd code/application && python tests_application.py
```

La première enchaîne les huit panneaux du notebook sur
`data/dendro_pechers.csv` ; la seconde pilote l'application web sans
navigateur. Chacune affiche une ligne par vérification. À lancer après toute
modification du code.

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

## 8. Travailler à plusieurs : le dépôt git

Le projet est suivi par git, ce qui remplace l'échange d'archives `.zip` :
l'historique est conservé et les modifications de chacun se fusionnent.

**Avant de commiter `Analyse_dendrometrique.ipynb`, vider ses sorties.**
Dans JupyterLab : menu *Kernel*, puis *Restart Kernel and Clear All Outputs*,
puis sauvegarder.

Deux raisons, et la seconde est la vraie :

1. Les seules sorties de ce notebook sont des vues de widgets. Une vue de
   widget sauvegardée ne réaffiche rien sans noyau vivant : elle ne vaut donc
   rien dans le dépôt. On ne perd aucune information en la vidant.
2. Les sorties changent à chaque exécution, ne serait-ce que par les
   identifiants internes des widgets. Sans ce nettoyage, chaque exécution
   produit un écart à commiter, et surtout : si deux personnes modifient le
   notebook, git ne sait pas fusionner son JSON et le conflit se règle à la
   main. C'est le principal piège des notebooks en gestion de version.

**Exception : `analyse_placette_d_troncais.ipynb` garde ses sorties.** C'est
un notebook de démonstration, et ses graphiques sont précisément ce qu'il a à
montrer. Ne pas le vider.

Pour vérifier ce qu'on est en train de commiter, avant de le faire :

```bash
git status --short
git diff --stat
```

Si un `.ipynb` apparaît alors qu'on n'a pas voulu le modifier, c'est qu'il a
simplement été ré-exécuté : vider ses sorties, ou laisser la modification de
côté avec `git restore` plutôt que de l'embarquer.

## Remarque importante

Les fichiers Python du projet (`DendroDataset.py`, `dendro_ui.py`,
`analysis.py`, `spline.py`, etc.) ne sont pas installés par
`requirements.txt`. Ils doivent rester dans le projet et être importables
depuis le notebook, c'est-à-dire dans le même dossier que celui-ci.

`requirements.txt` ne contient que les bibliothèques externes.
