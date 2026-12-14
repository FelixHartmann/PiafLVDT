# Installation de l'environnement Python

Le projet offre deux interfaces sur les mêmes calculs : une **interface web**,
celle de l'usage courant, et le **notebook Jupyter**, la version de référence.
Un seul environnement sert aux deux. Le notebook demande une étape de plus,
signalée en son temps.

## 0. Version de Python

Utiliser **Python 3.12 ou 3.13**.

Éviter Python 3.14 : `csaps` ne déclare pas encore ce support. Et ne pas
laisser pip choisir librement `scipy` : `pygam` exige `scipy < 1.17` et
l'installation échoue au-delà. La borne est déjà inscrite dans
`requirements.txt`.

## 1. Créer l'environnement virtuel

L'environnement s'appelle **`dendro`**, comme le kernel Jupyter et comme la
variante conda plus bas : un seul nom à retenir, et l'invite du terminal
affiche `(dendro)` dès qu'il est actif. On ne risque donc pas d'installer
les dépendances dans le Python du système, ni de travailler dans un
environnement de base en croyant être dans celui du projet.

Depuis le dossier racine du projet :

```bash
python3.13 -m venv dendro
```

Sous Linux ou macOS :

```bash
source dendro/bin/activate
```

Sous Windows CMD :

```cmd
dendro\Scripts\activate
```

Sous PowerShell :

```powershell
dendro\Scripts\Activate.ps1
```

## 2. Installer les dépendances

```bash
python -m pip install --upgrade pip
python -m pip install -r requirements.txt
```

## 3. Vérifier l'installation

```bash
python -c "import streamlit, plotly, numpy, pandas, scipy, pygam, csaps, sklearn, statsmodels, openpyxl; print('Installation OK')"
```

Puis, depuis le dossier `lvdt` :

```bash
python -c "from DendroDataset import DendroDataset; print('Modules OK')"
```

## 4. Lancer l'interface web

Depuis la racine du projet, l'environnement étant actif :

```bash
./lancer_application.sh
```

L'application s'ouvre dans le navigateur. Pour l'arrêter, `Ctrl+C` dans le
terminal.

Elle suit les huit étapes du projet. La **barre de gauche** porte ce qui vaut
partout — séries, période, avancement — et chaque série y a deux cases :
*Analysée* commande ce qui est calculé, *Affichée* seulement ce qui est tracé.

Les graphiques sont en **Plotly** : zoom au rectangle, double-clic pour
revenir, survol qui donne la valeur de toutes les séries à la même date, clic
sur la légende pour masquer une courbe. Plotly y remplace matplotlib parce que
Streamlit n'affiche une figure matplotlib qu'en image fixe, or l'inspection
des sauts d'aiguille repose sur le zoom.

> `app.py` et le thème (`.streamlit/config.toml`) sont à la racine du projet —
> c'est la disposition qu'exige Streamlit Community Cloud, qui cherche
> `app.py` et `requirements.txt` à la racine du dépôt. Le script se place donc
> à la racine avant de lancer Streamlit, qui lit son thème depuis le dossier
> courant.

## 5. Lancer le notebook

Une étape d'installation supplémentaire, à ne faire qu'une fois :

```bash
python -m ipykernel install --user --name dendro --display-name "Python (dendro)"
```

Le notebook demande aussi `ipywidgets` et `ipympl`, déjà dans
`requirements.txt` :

```bash
python -c "import ipywidgets, ipympl; print('Notebook OK')"
```

Puis :

```bash
jupyter lab
```

Ouvrir **`lvdt/Analyse_dendrometrique.ipynb`**, choisir le kernel
*Python (dendro)*, puis menu *Run* et *Run All Cells*.

C'est le notebook destiné à l'équipe : il ne contient aucun code visible,
seulement huit panneaux de réglages et de boutons. Il reste utile pour qui
veut ajouter une cellule de Python et travailler directement sur les objets
du projet.

Les graphiques y sont interactifs : chacun porte une petite barre d'outils sur
sa gauche, avec la loupe pour zoomer sur un rectangle, la croix fléchée pour
se déplacer dans le graphique, et la maison pour revenir à la vue d'ensemble.
La molette zoome également.

Cette interactivité vient du paquet `ipympl`. S'il n'est pas installé, le
notebook fonctionne quand même, mais les graphiques sont des images fixes.

## 6. Vérifier que l'outil fonctionne

Deux suites de tests, une par interface :

```bash
cd application && python tests_application.py
cd lvdt        && python tests_outil.py
```

La première pilote l'application web sans navigateur ; la seconde enchaîne
les huit panneaux du notebook sur `data/dendro_pechers.csv`. Chacune affiche
une ligne par vérification.

À lancer après toute modification du code, et **les deux** après une
modification de `lvdt/`, qui est partagé par les deux interfaces.

## Variante avec conda

Si vous utilisez conda ou mamba plutôt que venv :

```bash
mamba create -n dendro -c conda-forge python=3.13 numpy pandas "scipy<1.17" \
    matplotlib scikit-learn statsmodels openpyxl \
    jupyterlab notebook ipywidgets ipykernel
mamba activate dendro
python -m pip install pygam csaps ipympl streamlit plotly
python -m ipykernel install --user --name dendro --display-name "Python (dendro)"
```

`pygam` et `csaps` ne sont pas sur conda-forge, ils s'installent par pip dans
l'environnement conda. `ipympl` y est, mais l'installer par pip au même moment
évite un conflit de résolution. `streamlit` et `plotly` s'installent par pip
également ; ils ne touchent ni à `pandas`, ni à `numpy`, ni à `scipy`.

## 7. Travailler à plusieurs : le dépôt git

Le projet est suivi par git, ce qui remplace l'échange d'archives `.zip` :
l'historique est conservé et les modifications de chacun se fusionnent.

**Avant de commiter `Analyse_dendrometrique.ipynb`, vider ses sorties.**
Dans JupyterLab : menu *Kernel*, puis *Restart Kernel and Clear All Outputs*,
puis sauvegarder. L'interface web, elle, n'a rien à nettoyer.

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

Un conseil qui évite le gros des ennuis : `git pull` **avant** de commencer à
travailler, pas seulement quand le `git push` est refusé. Et une fois pour
toutes, dans ce dépôt :

```bash
git config pull.rebase true
```

L'historique reste alors une ligne droite, sans commit de fusion vide.

## Remarque importante

Les fichiers Python du projet (`DendroDataset.py`, `dendro_ui.py`,
`series.py`, `analysis.py`, etc.) ne sont pas installés par
`requirements.txt`. Ils doivent rester dans le projet : le notebook les trouve
parce qu'il s'exécute dans leur dossier, et l'interface web parce que son
point d'entrée `app.py` (à la racine) met `application/` et `lvdt/` sur le
chemin d'import, avec l'aide de `amorce.py`.

`requirements.txt` ne contient que les bibliothèques externes.
