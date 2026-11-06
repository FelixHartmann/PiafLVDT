# PiafLVDT — analyse de séries dendrométriques LVDT

![Aperçu de l'outil PiafLVDT : import, nettoyage, indicateurs, lissage](page_presentation/image1.png)

Outil d'analyse des mesures de dendromètres LVDT posés sur troncs d'arbres :
nettoyage du signal, indicateurs journaliers et écophysiologiques, lissage,
puis détection des dates de début et de fin de saison de croissance.

L'outil s'utilise depuis un notebook Jupyter **sans écrire une ligne de
code** : huit panneaux de réglages et de boutons, à suivre dans l'ordre.

1. Fichiers de mesures et séries à charger
2. Séries à analyser et période
3. Nettoyage des sauts d'aiguille, série par série
4. Indicateurs journaliers
5. Indicateurs écophysiologiques (GRO, TWD, TREX, Ω, vitesse)
6. Lissage par modèle GAM
7. Taux de croissance et dates de début et de fin de croissance
8. Export des résultats en CSV

Plusieurs séries peuvent être étudiées ensemble, prises dans un même fichier
ou dans plusieurs. Elles sont nettoyées une par une — les sauts d'aiguille
sont propres à chaque capteur — puis analysées en bloc et superposées sur les
mêmes graphiques. Seules les séries demandées sont chargées en mémoire : les
fichiers sont d'abord inspectés, ce qui en donne la liste des capteurs sans
les ouvrir.

Les indicateurs écophysiologiques reprennent l'implémentation de référence de
Feuer et al. (2025), *Tree Growth, Contraction, and Recovery*, « Plant, Cell &
Environment », [doi:10.1111/pce.15604](https://doi.org/10.1111/pce.15604).

## Installation

Deux contraintes de versions, qui ne sont pas décoratives : **Python 3.12 ou
3.13** (`csaps` ne déclare pas encore 3.14) et **`scipy < 1.17`** (`pygam`
refuse de s'installer au-delà ; la borne est déjà dans `requirements.txt`).

```bash
python3.13 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
python -m ipykernel install --user --name dendro --display-name "Python (dendro)"
```

Vérifier que tout est en place :

```bash
python -c "import numpy, pandas, matplotlib, scipy, pygam, csaps, sklearn, statsmodels, openpyxl, ipywidgets, ipympl; print('Installation OK')"
```

La variante conda ou mamba, les détails et le dépannage sont dans
**`GUIDE_INSTALLATION_ENVIRONNEMENT.md`**.

## Lancer l'outil

```bash
jupyter lab
```

Ouvrir `code/lvdt/Analyse_dendrometrique.ipynb`, choisir le kernel
*Python (dendro)*, puis menu *Run* et *Run All Cells*. Les huit panneaux
apparaissent.

Les graphiques sont interactifs grâce au paquet `ipympl` : chacun porte une
barre d'outils avec la loupe pour zoomer, la croix fléchée pour se déplacer et
la maison pour revenir à la vue d'ensemble. Sans `ipympl`, l'outil fonctionne
quand même, mais les graphiques sont des images fixes.

## Vérifier que l'outil fonctionne

```bash
cd code/lvdt
python tests_outil.py
```

Le script enchaîne les huit panneaux sur `data/dendro_pechers.csv` et affiche
une ligne par vérification. **À lancer après toute modification du code.**

## Attention : vider les sorties du notebook avant de le commiter

Avant de commiter `code/lvdt/Analyse_dendrometrique.ipynb`, dans JupyterLab :
menu *Kernel*, puis *Restart Kernel and Clear All Outputs*, puis sauvegarder.

Ses sorties ne sont que des vues de widgets, qui ne réaffichent rien sans
noyau vivant : on ne perd donc aucune information. En revanche elles changent
à chaque exécution, et git ne sait pas fusionner le JSON d'un notebook : sans
ce nettoyage, deux personnes qui modifient le notebook obtiennent un conflit à
régler à la main.

**Exception :** `code/lvdt/analyse_placette_d_troncais.ipynb` garde ses
sorties. C'est un notebook de démonstration, ses graphiques sont son contenu.

Avant chaque commit, un coup d'œil à `git status --short` et
`git diff --stat` évite d'embarquer un notebook simplement ré-exécuté.

## Organisation du dépôt

| Chemin | Contenu |
|---|---|
| `code/lvdt/Analyse_dendrometrique.ipynb` | le notebook d'équipe, celui à utiliser |
| `code/lvdt/dendro_ui.py` | les huit panneaux de l'interface |
| `code/lvdt/DendroDataset.py` | l'API, point d'entrée du traitement |
| `code/lvdt/dendro.py` | indicateurs de Feuer et al. (2025), code tiers |
| `code/lvdt/tests_outil.py` | la suite de tests |
| `data/` | jeux de données d'exemple |
| `GUIDE_INSTALLATION_ENVIRONNEMENT.md` | installation détaillée |
| `CLAUDE.md` | notes de développement : architecture et pièges connus |

`Documentation_outil_python_dendrometrie.docx` est la documentation
utilisateur en 18 sections. Elle est **antérieure aux corrections d'octobre
2026** et ne décrit pas encore le panneau des indicateurs écophysiologiques ni
le nouveau comportement des seuils de nettoyage : à reprendre avant diffusion.
