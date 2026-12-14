# PiafLVDT — analyse de séries dendrométriques LVDT

![Aperçu de l'outil PiafLVDT : import, nettoyage, indicateurs, lissage](page_presentation/image1.png)

Outil d'analyse des mesures de dendromètres LVDT posés sur troncs d'arbres :
nettoyage du signal, indicateurs journaliers et écophysiologiques, lissage,
puis détection des dates de début et de fin de saison de croissance.

Il s'utilise **sans écrire une ligne de code** : huit étapes de réglages et de
boutons, à suivre dans l'ordre.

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

![Capture de l'interface web à l'étape 5 : à gauche la liste des séries avec
leurs cases Analysée et Affichée, la période et l'avancement ; à droite le
choix des indicateurs, le tableau de leurs définitions, et les courbes de GRO
et de TWD pour deux pêchers superposés](page_presentation/streamlit_aspect.png)

*L'interface web, à l'étape des indicateurs écophysiologiques. La barre de
gauche porte ce qui vaut partout — les séries et leurs deux cases, la
période, l'avancement — pendant que la zone principale ne montre que l'étape
en cours. Ici, GRO et TWD de deux pêchers superposés sur la saison 2025 : le
déficit hydrique culmine mi-juillet sur les deux arbres, et la croissance
irréversible ne recule jamais.*

## Deux interfaces, un même cœur

Les mêmes huit étapes et exactement les mêmes calculs sont offerts de deux
façons. Les deux partagent les mêmes modules, la même définition d'une série
et les mêmes catalogues d'indicateurs : les résultats sont identiques, et on
passe de l'une à l'autre sans rien perdre.

| | **Interface web** | **Notebook Jupyter** |
|---|---|---|
| Pour qui | l'usage courant | la référence, et pour aller plus loin |
| Lancement | `./lancer_application.sh` | `jupyter lab` |
| Navigation | une barre latérale et huit onglets | huit cellules à dérouler |
| Graphiques | Plotly : zoom, survol, légende cliquable | matplotlib + `ipympl` |
| Écrire du Python | non | oui, dans une cellule |

**Commencez par l'interface web.** Le notebook reste la version validée par
l'équipe ; il garde son intérêt pour qui veut ajouter une cellule de Python et
travailler directement sur les objets du projet.

## Installation

Deux contraintes de versions, qui ne sont pas décoratives : **Python 3.12 ou
3.13** (`csaps` ne déclare pas encore 3.14) et **`scipy < 1.17`** (`pygam`
refuse de s'installer au-delà ; la borne est déjà dans `requirements.txt`).

```bash
python3.13 -m venv dendro
source dendro/bin/activate
python -m pip install -r requirements.txt
```

L'environnement s'appelle **`dendro`**, comme le kernel Jupyter : l'invite du
terminal affiche `(dendro)` dès qu'il est actif, ce qui évite d'installer les
dépendances dans le Python du système par mégarde.

Vérifier que tout est en place :

```bash
python -c "import streamlit, plotly, numpy, pandas, scipy, pygam, csaps, sklearn, statsmodels, openpyxl; print('Installation OK')"
```

Une étape de plus, **seulement si vous voulez aussi le notebook** :

```bash
python -m ipykernel install --user --name dendro --display-name "Python (dendro)"
```

La variante conda ou mamba, les détails et le dépannage sont dans
**`GUIDE_INSTALLATION_ENVIRONNEMENT.md`**.

## Lancer l'interface web

```bash
./lancer_application.sh
```

L'application s'ouvre dans le navigateur. Deux choses à savoir avant de
commencer.

**La barre de gauche porte ce qui vaut partout** — la liste des séries, la
période, l'avancement — et reste visible à toutes les étapes. Vous savez donc
toujours sur quoi vous travaillez.

**Chaque série y a deux cases**, et elles ne font pas la même chose :

- **Analysée** décide de ce qui est *calculé* aux étapes 4 à 8 ;
- **Affichée** décide seulement de ce qui est *tracé*. La décocher ne
  recalcule rien : la recocher fait réapparaître la courbe aussitôt.

C'est ce qui permet de calculer douze séries une fois et de n'en regarder que
trois, puis de changer d'avis sans attendre. Les étapes 6 et 7, les plus
lentes, ont pour cela un bouton **« Retracer sans recalculer »**.

Les graphiques sont en Plotly : zoom au rectangle, double-clic pour revenir à
la vue d'ensemble, survol qui donne la valeur de toutes les séries à la même
date, et clic sur une entrée de légende pour masquer sa courbe.

À l'étape 8, les résultats se récupèrent soit en **archive téléchargée**, soit
écrits dans un dossier de la machine. Le téléchargement est le bon choix si
l'application tourne un jour sur un serveur, où le dossier serait celui du
serveur.

## Lancer le notebook

```bash
jupyter lab
```

Ouvrir `lvdt/Analyse_dendrometrique.ipynb`, choisir le kernel
*Python (dendro)*, puis menu *Run* et *Run All Cells*. Les huit panneaux
apparaissent.

Les graphiques y sont interactifs grâce au paquet `ipympl` : chacun porte une
barre d'outils avec la loupe pour zoomer, la croix fléchée pour se déplacer et
la maison pour revenir à la vue d'ensemble. Sans `ipympl`, le notebook
fonctionne quand même, mais les graphiques sont des images fixes.

## Vérifier que l'outil fonctionne

Deux suites de tests, une par interface. Du Python ordinaire, sans pytest :

```bash
cd application && python tests_application.py   # l'interface web
cd lvdt        && python tests_outil.py         # le notebook et le métier
```

Chacune affiche une ligne par vérification. **À lancer après toute
modification du code** — et les deux après une modification de `lvdt/`,
qui est partagé.

## Attention : vider les sorties du notebook avant de le commiter

Cette précaution ne concerne que le notebook ; l'interface web n'a pas de
sorties à nettoyer.

Avant de commiter `lvdt/Analyse_dendrometrique.ipynb`, dans JupyterLab :
menu *Kernel*, puis *Restart Kernel and Clear All Outputs*, puis sauvegarder.

Ses sorties ne sont que des vues de widgets, qui ne réaffichent rien sans
noyau vivant : on ne perd donc aucune information. En revanche elles changent
à chaque exécution, et git ne sait pas fusionner le JSON d'un notebook : sans
ce nettoyage, deux personnes qui modifient le notebook obtiennent un conflit à
régler à la main.

**Exception :** `lvdt/analyse_placette_d_troncais.ipynb` garde ses
sorties. C'est un notebook de démonstration, ses graphiques sont son contenu.

Avant chaque commit, un coup d'œil à `git status --short` et
`git diff --stat` évite d'embarquer un notebook simplement ré-exécuté.

## Organisation du dépôt

| Chemin | Contenu |
|---|---|
| `app.py` | point d'entrée Streamlit ; à la racine, comme l'exige Streamlit Cloud |
| `requirements.txt` | dépendances, lu par Streamlit Cloud depuis la racine |
| `.streamlit/config.toml` | thème et réglages de l'interface web |
| `lancer_application.sh` | lance l'interface web |
| `application/` | l'interface web : modules et une étape par module |
| `application/tests_application.py` | tests de l'interface web |
| `lvdt/Analyse_dendrometrique.ipynb` | le notebook d'équipe |
| `lvdt/dendro_ui.py` | les huit panneaux du notebook |
| `lvdt/tests_outil.py` | tests du notebook et du métier |
| `lvdt/DendroDataset.py` | l'API, point d'entrée du traitement |
| `lvdt/series.py` | ce qu'est une série ; partagé par les deux interfaces |
| `lvdt/indicateurs.py` | catalogues des variables et des indicateurs, et leur calcul ; partagés |
| `lvdt/dendro.py` | indicateurs de Feuer et al. (2025), code tiers |
| `lvdt/plot_utils.py` | figures matplotlib, pour le notebook |
| `lvdt/plot_plotly.py` | figures Plotly, pour l'interface web |
| `data/` | jeux de données d'exemple |
| `GUIDE_INSTALLATION_ENVIRONNEMENT.md` | installation détaillée |
| `CLAUDE.md` | notes de développement : architecture et pièges connus |

`Documentation_outil_python_dendrometrie.docx` est la documentation
utilisateur en 18 sections. Elle est **antérieure aux corrections d'octobre
2026** et ne décrit ni le panneau des indicateurs écophysiologiques, ni le
multi-séries, ni l'interface web : à reprendre avant diffusion.
