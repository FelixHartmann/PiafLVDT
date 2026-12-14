# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

Outil d'analyse de séries dendrométriques LVDT (dendromètres sur troncs d'arbres) :
nettoyage du signal, indicateurs journaliers, lissage, détection des dates de
début et de fin de croissance. Issu d'un stage ; destiné à une équipe
biologique non programmeuse.

Le code, les docstrings et l'interface sont en français (sauf `dendro.py`, voir
plus bas). Garder cette langue dans les ajouts.

## Environnement et commandes

Pas de packaging, pas de `pyproject.toml`, pas de suite de tests, pas de dépôt
git. Les modules sont des fichiers plats importés par leur nom nu
(`from DendroDataset import DendroDataset`), ce qui impose de travailler
**depuis `lvdt/`** ou d'ajouter ce dossier au `sys.path`.

```bash
# Depuis la racine du projet
python3.13 -m venv dendro && source dendro/bin/activate
python -m pip install -r requirements.txt
python -m ipykernel install --user --name dendro --display-name "Python (dendro)"

# Vérifier l'installation
python -c "import numpy, pandas, matplotlib, scipy, pygam, csaps, sklearn, statsmodels, openpyxl, ipywidgets; print('OK')"
cd lvdt && python -c "from DendroDataset import DendroDataset; print('Modules OK')"

# Lancer l'outil
jupyter lab   # puis lvdt/Analyse_dendrometrique.ipynb, kernel « Python (dendro) », Run All Cells

# Lancer les tests (depuis lvdt)
python tests_outil.py
```

Un environnement conda `dendro` existe déjà sur le poste de Cyril :
`/home/cyril/miniforge3/envs/dendro/bin/python` (Python 3.13, toutes les
dépendances). Le `python3` du système est en 3.14, que le projet proscrit.

Contraintes de versions, non décoratives : **Python 3.12 ou 3.13** (`csaps` ne
déclare pas 3.14) et **`scipy<1.17`** (pyGAM 0.12 refuse de s'installer
au-delà).

Il y a **deux suites de tests**, une par interface, et le métier n'est testé
qu'une fois : `lvdt/tests_outil.py` (le notebook et le métier, 126
vérifications) et `application/tests_application.py` (l'interface web,
pilotée sans navigateur par le harnais `AppTest` de
Streamlit). **Lancer les deux après toute modification partagée** — c'est-à-
dire toute modification de `lvdt/`.

`lvdt/tests_outil.py` est la suite de tests du projet : du Python
ordinaire, sans pytest, qui enchaîne les huit panneaux sur
`data/dendro_pechers.csv` et affiche une ligne par vérification. Elle couvre
ce qui s'est déjà cassé en silence (pas de temps déduit, accord
détection/nettoyage, effet des seuils, choix des variables, propriétés des
indicateurs écophysiologiques). **La lancer après toute modification.** Pour
une vérification visuelle, exécuter en plus le notebook d'équipe de bout en
bout.

## Architecture

Trois couches, du bas vers le haut.

**1. `dendro.py` — code tiers, à ne pas réécrire.** Implémentation de référence
des indicateurs du papier Feuer et al. 2025 (*Plant, Cell & Environment*,
doi:10.1111/pce.15604) : `trend`, `GRO`, `TWD`, `TREX`, `omega`, `GRO_rate`,
`rolling_*_slope`, `increasing_GRO`, `df_all`. Opère sur **une seule série**
(`pd.Series` à index temporel), en anglais, resample interne. Modifier ce
fichier fait diverger les résultats de la publication : préférer un wrapper.

**2. Les modules métier**, un par étape de la chaîne, indépendants de la classe
façade et recevant des DataFrames / Series :

| Module | Rôle |
|---|---|
| `io_utils.py` | lecture tolérante (encodages, séparateurs), détection de la colonne de dates, mise en index |
| `catalogue.py` | inspection d'un fichier sans le charger (`apercu_fichier`) et chargement de colonnes choisies (`lire_colonnes`) |
| `preprocessing.py` | sauts d'aiguille transitoires et permanents (détection, seuils, correction), `fix_time_index` |
| `conversion.py` | rayon/circonférence → diamètre, unités → µm |
| `analysis.py` | valeurs journalières, semi-journalières, midi-à-midi, métriques du cycle journalier, SRI |
| `spline.py`, `csaps` / `choix_smooth.py` | lissage par spline et choix du paramètre |
| `gcv_pygam.py` | lissage GAM (pyGAM) et sélection par GCV |
| `Savitzky_Golay.py`, `choix_de_fenetres.py` | lissage savgol et choix de la fenêtre (`find_knee`) |
| `growth.py` | dates de début/fin de croissance, normalisation, export |
| `freezing.py` | épisode de gel |
| `series.py` | `Serie` et `Session` : ce qu'est une série, et les trois listes. **Aucune interface** — partagé par le notebook et l'application web |
| `indicateurs.py` | les catalogues (`VARIABLES_JOURNALIERES`, `INDICATEURS_ECOPHYSIO`, `ETIQUETTES`) et leur calcul (`calculer_journaliers`, `calculer_ecophysio`). **Aucune interface**, partagé lui aussi |
| `plot_utils.py`, `export_utils.py` | figures matplotlib (notebook) et écriture CSV |
| `plot_plotly.py` | les mêmes figures en Plotly, pour l'application web |

**3. `DendroDataset.py` — la façade.** Porte le DataFrame multi-capteurs
(`self.data`), l'original (`self.original_data`), les NaN d'origine
(`self.na_flags`), et expose ~60 méthodes qui ne sont pour l'essentiel que des
wrappers délégant aux modules ci-dessus. C'est le point d'entrée de l'API.

**Le pont entre les deux modèles de données** est `get_series(column)` : il
fabrique un objet `dendro` pour une colonne et le mémorise dans
`self._dendro_cache`. Toutes les méthodes d'indicateurs (`TREX`, `GRO`, `TWD`,
`omega`, `df_all`…) passent par là.

**4. `dendro_ui.py` + `Analyse_dendrometrique.ipynb` — la couche équipe.** Le
notebook ne contient aucun code visible : huit cellules appelant
`ui.panneau_*(session)`. Un unique objet `Session` porte l'état partagé entre
les panneaux (catalogue des fichiers, séries chargées, sélection, affichage,
série courante, fenêtre de dates) ; **les résultats, eux, sont portés par
chaque objet `Serie`** (indicateurs, écophysiologie, série normalisée,
ajustement GAM, dates de croissance). Chaque panneau suit le même motif —
réglages, bouton, zone de sortie — et appelle
`_verifier(session, sortie, etape)` pour refuser poliment de tourner si une
étape amont manque. Les huit étapes : fichiers et séries → séries à analyser
et période → nettoyage → indicateurs journaliers → **indicateurs
écophysiologiques** → lissage GAM → taux de croissance et dates → export.

Renuméroter un panneau demande de toucher trois endroits : le titre passé à
`_panneau`, les renvois « panneau N » dans les messages, et les cellules
markdown du notebook.

**Multi-séries, novembre 2026.** L'outil traitait une seule série à la fois.
Il porte désormais plusieurs séries, prises dans un même fichier ou dans
plusieurs, et il faut distinguer **trois listes** :

| Dans `Session` | Ce que c'est | Réglé par |
|---|---|---|
| `fichiers` | catalogue `chemin → apercu_fichier(chemin)`, en-têtes seulement | panneau 1, « Inspecter » |
| `series` | `clé → Serie`, ce qui est **chargé en mémoire** | panneau 1, « Charger » |
| `selection` | les clés que les panneaux 4 à 8 **calculent** | panneau 2 |
| `affichage` | les clés **tracées**, sous-ensemble de la sélection | menu de chaque panneau de résultats |
| `courante` | la clé de la série que le panneau 3 nettoie | panneau 3 |

**Calculer et afficher sont séparés**, et c'est le point à ne pas
re-fusionner : ajuster douze modèles GAM prend une minute, et il serait
absurde de la repayer pour retirer une courbe d'un graphique trop chargé. Les
panneaux 6 et 7 ont pour cela un bouton « Retracer sans recalculer » qui
rejoue `_afficher()` sur les résultats déjà en mémoire. Le helper
`_selecteur_affichage(session, cle)` construit le menu, et
`_series_a_afficher(session, menu)` lit **le menu du panneau**, pas un état
global : deux panneaux ouverts peuvent montrer des séries différentes sans se
contredire.

**Une série = un `DendroDataset` à une seule colonne.** C'est ce qui rend le
nettoyage indépendant d'une série à l'autre : `reset()`, `cleaned_columns` et
le cache dendro valent pour tout l'objet, donc un dataset partagé entre les
séries d'un même fichier obligerait chaque panneau à se souvenir de n'en
toucher qu'une colonne — et la première distraction annulerait le nettoyage
des autres. Le coût est modeste : quatre copies d'une colonne, moins d'un
mégaoctet pour une saison au pas de 15 minutes. En contrepartie, chaque série
garde **son** `points_per_day` et **son** unité, ce qui est indispensable dès
que deux fichiers n'ont pas le même pas de temps.

La clé d'une série est `« fichier / colonne »` (`dendro_pechers / NLAGF1`),
produite par `catalogue.cle_serie`. Le nom du capteur seul ne suffirait pas :
deux placettes peuvent avoir chacune un `NLT1`.

`session.dataset`, `session.colonne` et `session.chemin` sont des
**propriétés en lecture seule** vers la série courante. Elles existent pour
que le panneau 3, qui ne travaille jamais que sur une série, reste écrit comme
avant. Ne pas chercher à leur donner un setter : c'est `ajouter_series` qui
fabrique les séries.

**On ne charge que les séries demandées.** `catalogue.apercu_fichier` lit
**200 lignes** et renvoie la liste des capteurs plus la colonne de dates ;
`catalogue.lire_colonnes` relit ensuite avec `usecols=[date] + colonnes`, les
autres colonnes n'étant pas même décodées. Deux détails qui ont coûté :

- la colonne de dates se récupère par `prepare_dataframe(...).index.name`, et
  **non** par différence entre les colonnes d'avant et d'après — la colonne
  d'index incrémentale disparaît elle aussi, et on se retrouve avec deux
  candidates ;
- `lire_colonnes` retombe sur une lecture complète suivie d'un sous-ensemble
  si `usecols` échoue. On y perd l'économie de mémoire, pas le résultat.

**Aucune colonne n'est écartée d'office du catalogue.** Les fichiers à
en-têtes vides donnent des colonnes `Unnamed: 4` qui ne sont pas des capteurs,
mais elles portent de vraies valeurs (−200 constant dans
`R0F0_B2_L2A2__92236418_2025_07_24_1.csv`). Et l'inverse existe :
`Increment_microns`, le vrai capteur de ce fichier, vaut 0 sur les 200
premières lignes et paraîtrait donc constant. D'où le résumé min/max affiché
par le panneau 1, dont les remarques disent bien « sur ces premières lignes »,
et le choix laissé à l'utilisateur.

**Les séries s'ajoutent, elles ne se remplacent pas.** Charger un second
fichier n'efface pas les séries du premier — c'est tout l'objet du
multi-séries. `retirer_series` est la seule façon de libérer la mémoire, et
purge en même temps `selection`, `affichage` et `courante` : une clé restée
dans `selection` alors que la série n'existe plus ferait échouer le panneau
suivant sur une erreur de dictionnaire.

**Un panneau de calcul ne doit pas s'arrêter à la première série fautive.**
Les panneaux 4 à 7 attrapent l'exception série par série, la rapportent en
clair et poursuivent. Sur douze séries, abandonner au premier incident
gâcherait une minute de calcul pour rien.

**Graphiques interactifs : le cycle de vie des figures n'est pas le même
selon le rendu.** `_activer_affichage()` tente `%matplotlib widget` (ipympl)
et retombe sur `inline` si ipympl manque ; le résultat est dans `_INTERACTIF`.
Les figures restent des figures matplotlib ordinaires, aucun code de tracé n'a
changé.

En rendu interactif, **afficher `figure.canvas`, jamais `figure`**.
`display(figure)` n'émet qu'un `image/png` : le graphique apparaît, mais fixe,
sans barre d'outils et sans erreur pour l'expliquer.
`display(figure.canvas)` émet
`application/vnd.jupyter.widget-view+json`, la vue interactive. Les deux se
ressemblent à l'écran tant qu'on ne cherche pas la barre d'outils, et c'est ce
seul appel qui a rendu inertes tous les graphiques de l'outil alors qu'ipympl
fonctionnait parfaitement par ailleurs. Piège de diagnostic associé : avec le
rendu widget, une figure non fermée est **réaffichée automatiquement en fin de
cellule**, cette fois en version interactive — on croit donc que `display`
a fonctionné alors que le graphique interactif vient de l'affichage
automatique.

En rendu interactif, **ne pas fermer une figure après l'avoir affichée** :
`plt.close()` détruit son canevas et elle se fige en image. Vérifié en
exécutant un vrai noyau : avec `plt.close()`, la sortie ne contient plus que
`image/png` ; sans, elle contient
`application/vnd.jupyter.widget-view+json`. `_afficher_figure` ne ferme donc
que dans la branche `inline`, et note les figures interactives dans
`_FIGURES_AFFICHEES`, indexé **par zone de sortie**. `_executer` appelle
`_fermer_figures(sortie)` juste après `clear_output`, ce qui libère les
canevas du calcul précédent de ce panneau. L'indexation par sortie est
nécessaire : un `plt.close("all")` éteindrait aussi les figures que les autres
panneaux affichent encore.

Piège pour tester cela : **un numéro de figure est réattribué** à la figure
suivante dès qu'une figure est fermée, donc `plt.fignum_exists(f.number)`
redevient vrai pour une *autre* figure. Comparer les identités, comme le fait
`figures_vivantes()` dans la suite de tests.

Hors notebook, `_INTERACTIF` vaut False : la suite de tests emprunte donc la
branche du rendu fixe, et force le mode interactif là où elle doit l'éprouver.

**Un panneau = une liste de variables, un bouton, un tableau.** Le panneau 4 a
d'abord exposé deux listes, une par fonction de calcul
(`compute_daily_values` et `compute_daily_cycle_metrics`). C'était un
découpage d'implémentation remonté dans l'interface, et il a été jugé
incompréhensible en relecture. Les deux listes se recouvraient de surcroît :
`R_min`, `R_max` et `Amplitude` du cycle sont **les mêmes valeurs** que `min`,
`max` et `amplitude` des statistiques, les deux fonctions groupant par jour
calendaire. Seuls le déphasage et l'écart début-fin de journée étaient propres
au cycle. Ne pas réintroduire une liste par fonction appelée.

**La fenêtre du panneau 5 ne commande que deux indicateurs sur cinq**, et pas
de la même manière. Pour `GRO_rate`, c'est la longueur du filtre de
Savitzky-Golay (`window_length = points_per_day × jours`, `polyorder=1`,
`deriv=1`) : la vitesse est la pente d'une droite ajustée sur cette durée.
Pour `omega`, c'est la largeur de la fenêtre glissante centrée sur les valeurs
journalières. **GRO, TWD et TREX n'en dépendent pas** — un test le vérifie en
comparant les séries calculées à 20 et à 90 jours. Ne pas laisser entendre le
contraire dans l'interface : `_ECOPHYSIO_AVEC_FENETRE` est dérivé du
catalogue et sert à écrire la note affichée sous le curseur.

**Les catalogues vivent dans `indicateurs.py`**, pas dans `dendro_ui.py`, et
les deux interfaces les partagent. `dendro_ui.py` les réimporte sous leurs
anciens noms privés (`_VARIABLES_JOURNALIERES`…), de sorte que le reste de
ce fichier est inchangé.

`INDICATEURS_ECOPHYSIO` est la source unique du panneau 5 et de l'étape 5,
sur le même principe que `VARIABLES_JOURNALIERES` pour le panneau 4 : nom de
colonne → (libellé, mode de calcul, unité, produit au pas journalier, dépend
de la fenêtre). Le menu, le tableau de définitions replié, la note sur la
fenêtre et le réalignement des indicateurs journaliers en découlent tous.

`VARIABLES_JOURNALIERES` est la source unique du panneau 4 et de l'étape 4 :
nom de colonne → (libellé, mode de calcul, origine `"stats"` ou `"cycle"`).
Le menu, le tableau de définitions, les étiquettes d'axes (`ETIQUETTES`) et
le choix des fonctions à appeler en découlent tous. Ajouter une variable se
fait donc en une seule entrée, pour les **deux** interfaces ; la documenter
ailleurs la ferait dériver.

Le calcul du tableau journalier est lui aussi partagé :
`indicateurs.calculer_journaliers`, appelé par le panneau 4 du notebook comme
par l'étape 4 de l'application. Un test compare les objets des deux côtés —
une source unique recopiée n'est plus une source unique.

Les variables d'origine `"cycle"` se calculent de minuit à minuit : elles ne
sont alignables sur les statistiques que si le décalage horaire est nul.
Sinon le panneau les écarte et le dit, plutôt que produire une jointure
trouée. Tout tient dans `session.indicateurs` : il n'y a plus de
`session.cycle` ni d'export séparé du cycle.

**Agrégations retirées du panneau 4, octobre 2026.** Les modes
semi-journalier (12 h) et midi à midi ont été retirés de l'interface à la
demande du responsable, qui y reviendra si le besoin se présente. Le panneau
ne calcule plus que des journées de 24 h, avec une heure de début réglable
qui couvre le cas midi à midi (curseur sur 12). `compute_semidaily_values` et
`compute_noon_noon_values` **restent** dans `analysis.py` et dans la façade :
ne pas les supprimer, les réexposer suffira.

**Signe de `shift` dans `compute_daily_values`, corrigé en octobre 2026.**
L'offset passé à `resample` valait `-shift`, si bien que la journée commençait
à `24 - shift` heures : `shift=6` donnait des fenêtres de 18 h à 18 h,
étiquetées sur la veille. Le défaut était invisible parce que le seul appel du
projet est `compute_noon_noon_values`, qui utilise `shift=12` — à midi les
deux conventions coïncident. `shift` vaut désormais l'heure de début, de 0 à
23, et la suite de tests le vérifie pour six valeurs. Ne pas réintroduire le
signe négatif.

Le curseur correspondant s'intitule « La journée commence à » et non
« Décalage », et le panneau affiche sous lui, en direct, la fenêtre obtenue
plus la liste des variables recalculées et des variables indisponibles. Ce
texte est produit par `_decrire_decalage`, depuis `_VARIABLES_JOURNALIERES` :
il n'y a pas de liste de variables à tenir à jour en double.

Toute méthode ajoutée à `DendroDataset` et destinée à l'équipe doit être
exposée par un panneau, sinon elle est inaccessible depuis le notebook.

## 5. `application/` — la seconde interface, en Streamlit

**Le notebook n'est pas remplacé.** Il est validé et continue de vivre ;
l'application web est une seconde interface sur le même cœur. Les deux
partagent `series.py`, donc la même définition d'une série, et les mêmes
modules de calcul. Ne jamais faire dépendre l'une de l'autre.

```
app.py                     (à la racine) point d'entrée Streamlit : aiguillage
                           (barre latérale + étape choisie) ; met application/
                           et lvdt/ sur sys.path avant tout import métier
application/
    amorce.py              fournit RACINE et DOSSIER_APPLICATION ; met lvdt
                           sur sys.path, avant tout import métier
    etat.py                le pont entre `Session` et st.session_state
    acces_fichiers.py      d'où viennent les fichiers
    barre_laterale.py      le panneau de gauche
    etapes/eN_*.py         une étape par module, chacun exposant `afficher()`
    static/logo_piaf.png   le logo du laboratoire
.streamlit/config.toml     le thème (à la racine, à côté d'app.py)
```

Lancement : depuis la racine, `streamlit run app.py`
(ou `./lancer_application.sh`). `app.py` étant à la racine, Streamlit y lit
`.streamlit/config.toml`. C'est aussi l'organisation qu'impose Streamlit
Community Cloud : `app.py` et `requirements.txt` à la racine du dépôt.

**Le dossier ne s'appelle pas `streamlit/`**, et c'est délibéré : un dossier
de ce nom à côté du script masquerait le vrai paquet `streamlit` à l'import.

**Streamlit réexécute tout le script à chaque clic.** Trois conséquences qui
commandent toute l'organisation :

1. **Rien ne se calcule tout seul.** Chaque étape calcule sur un clic de
   bouton, range son résultat par `etat.retenir`, et se contente de le
   réafficher ensuite. Sans cela, bouger un curseur relancerait douze
   modèles GAM.
2. **L'état vit dans `st.session_state`, jamais dans un cache.**
   `st.cache_data` sérialise ses valeurs : un `Serie` qu'on nettoie est un
   objet mutable, le nettoyage y serait perdu sans le moindre message.
3. **La navigation ne passe pas par `st.tabs`.** Streamlit exécute le corps
   de *tous* les onglets à chaque interaction, ce qui ferait redessiner huit
   étapes pour un clic. D'où `st.segmented_control`, qui ne rend que l'étape
   choisie.

**Après une action qui change l'état, appeler `st.rerun()`.** La barre
latérale est dessinée *avant* l'étape : sans relance, elle montrerait l'état
d'avant le clic. Le compte rendu de l'action survit à la relance parce qu'il
est rangé par `etat.retenir` avant elle.

**On ne peut pas écrire la valeur d'un widget déjà instancié** dans la même
exécution — Streamlit lève une exception. Les boutons « Tout afficher » et
« Tout masquer » posent donc un drapeau et relancent ;
`_appliquer_action_groupee` l'applique au début de l'exécution suivante,
avant que les cases ne soient créées.

**La couleur d'une série suit son rang de chargement**, porté par
`Serie.rang` et distribué par `Session`, jamais sa place dans la liste
affichée. Masquer une courbe ne doit pas repeindre les autres : sinon on
croit lire une série alors qu'on en lit une autre. Un rang n'est jamais
réattribué, même après un retrait, et une série rechargée garde le sien.

**L'accès aux fichiers est enfermé dans `acces_fichiers.py`**, et le reste de
l'application ne manipule que des chemins. C'est ce qui permettra de passer
à un hébergement sur serveur en ne changeant que ce module : un fichier
téléversé y est écrit sur disque et devient un chemin comme un autre. Les
deux modes fonctionnent déjà.

**La fenêtre de dates couvre le dernier jour entier.** Un sélecteur de date
ne renvoie qu'un jour : `date_fin` vaut donc la **fin** de ce jour, et non
son minuit, sans quoi toutes les mesures du dernier jour seraient écartées
en silence — 96 points par série au pas de 15 min. À noter que le notebook,
lui, tronque bien à minuit (`pd.Timestamp(fin.value)` dans `panneau_series`) :
le comportement n'a pas été changé de son côté, le notebook étant gelé.

**`AppTest` ne sait pas cocher les cases d'un `st.data_editor`.** La suite de
tests écrit directement son état d'édition
(`{"edited_rows": {0: {"Charger": True}}, …}`), qui est ce que le widget
transmet. Et les objets widgets d'une exécution ne commandent plus rien à la
suivante : il faut les relire après chaque `at.run()`.

**Les huit étapes sont écrites.** L'export y propose une archive à
télécharger en plus de l'écriture dans un dossier : ce n'est pas du confort,
c'est ce qui le rendra utilisable une fois l'application sur un serveur, où
le dossier serait celui du serveur.

**Les catalogues et les calculs sont partagés, pas recopiés.**
`indicateurs.py` porte `VARIABLES_JOURNALIERES`, `INDICATEURS_ECOPHYSIO`,
`ETIQUETTES`, `calculer_journaliers` et `calculer_ecophysio` ; `dendro_ui.py`
les réimporte sous leurs anciens noms privés, de sorte que le notebook et sa
suite de tests ne voient aucune différence. Un test vérifie que ce sont bien
les **mêmes objets** des deux côtés : une source unique recopiée n'est plus
une source unique.

## Pièges à connaître

**Cache dendro et nettoyage.** Après toute modification de `self.data`, il faut
appeler `self._invalidate_dendro_cache()`. Sans cela, `GRO`/`TWD`/`TREX`
restent calculés sur la série d'avant le nettoyage, silencieusement. C'est fait
dans les méthodes existantes ; le reproduire dans toute nouvelle méthode qui
touche `self.data`.

**Double conversion.** `DendroDataset.__init__` convertit déjà en diamètre et
en µm. `get_series` force donc `units="um", metric="diameter"` et n'accepte
plus de paramètre d'unité, justement pour qu'on ne puisse pas y propager les
unités de l'utilisateur et appliquer la conversion deux fois. Règle générale :
toute reconversion repart de `self.raw_data` (le DataFrame avant conversion,
conservé par `__init__`), jamais de `self.data` qui est déjà converti. C'est
ainsi que l'interface reconstruisait le dataset sur `data` déjà converti par
`load`, ce qui plaçait la série hors échelle d'un facteur 1000.

**`points_per_day` se déduit des données**, via `io_utils.deduce_points_per_day`
appelée par `DendroDataset.__init__` quand l'argument vaut `None` (le cas par
défaut). Ce nombre sert d'unité aux fenêtres glissantes et met les dérivées à
l'échelle du jour : la valeur fixe de 96 qui précédait rendait les vitesses
deux fois trop grandes sur `data/450_O70_CH_2024_et_2025.xlsx`, qui est au pas
de 30 minutes. Ne pas revenir à une constante. Noter que `dendro`, lui, garde
son défaut de 48 — mais `get_series` lui passe toujours la valeur de la façade.

Le champ « Points par jour » du panneau 1 vaut **0, qui veut dire « déduire du
fichier »**, et la valeur n'est transmise que si elle est positive. Il valait
96 et était toujours transmis, ce qui court-circuitait la déduction : sur
`data/450_O70_CH_2024_et_2025.xlsx` (pas de 30 min), la série était
suréchantillonnée à 15 min et les vitesses sortaient deux fois trop grandes,
tandis que le panneau 5 annonçait « 96 points par jour, déduits du fichier ».
Garder la valeur positive comme une sortie de secours pour un fichier au pas
trop irrégulier, pas comme un défaut.

**Unités des fichiers et conversion.** Les mesures sont généralement en µm
(`Increment_µM`, et les valeurs de `dendro_pechers.csv` vont de 0 à ~3000 sur
une saison). `DendroDataset` convertit donc en µm et son unité par défaut est
`'um'` : sur ces fichiers la conversion est l'identité. L'unité du fichier se
déclare à l'étape 1 du notebook, et la conversion est appliquée une seule
fois, sur le brut. GRO, TWD et la vitesse de croissance héritent de l'unité
du fichier ; d'où les libellés « unité du fichier » dans l'interface, plutôt
qu'une unité affirmée à tort.

**La normalisation est requise par l'étape 6.**
`get_dates_of_growth_start_and_stop_pygam` compare `y_pred` à `stop_threshold`
(0.95 par défaut), une fraction de 1 : cela n'a de sens que sur une série
divisée par son maximum (`normalize_daily_series`). Décocher la normalisation à
l'étape 5 rend les dates de fin absurdes.

**Artefact de bord du GAM.** Le début de croissance détecté est le premier jour
où la dérivée dépasse `start_threshold`. Si la fenêtre d'analyse a été tronquée
(retrait de la période de gel par exemple), `DOY_start_min` ne filtre plus rien
et le « début » détecté n'est que le premier jour disponible, où la dérivée du
GAM est peu fiable. D'où `edge_margin_days`, qui écarte les premiers jours de
la fenêtre réellement disponible. Le panneau 6 avertit quand le début tombe sur
le premier jour analysé. Conseil à l'utilisateur : garder la fenêtre large à
l'étape 2.

**Les fichiers de mesures sont sales, et `io_utils` compense.** CSV à
séparateur `;` et décimale `,`, en-têtes partiellement vides
(`;Temps;;Temperature;;;Increment_microns;;`), colonne d'index incrémentale en
tête, encodages variables. `read_csv_safe` essaie utf-8, cp1252, latin1,
ISO-8859-1 ; `prepare_dataframe` supprime les colonnes purement incrémentales,
détecte la colonne de dates par score de parsing (seuil 0,8) et la met en
index ; `convert_numeric_string_columns` convertit les colonnes texte à ≥80 %
numériques. `DendroDataset.load` et `prepare_dataframe` impriment beaucoup de
diagnostics — c'est volontaire mais verbeux.

**Le sélecteur de fichiers dépend de l'arborescence.**
`_dossiers_par_defaut()` dans `dendro_ui.py` remonte trois niveaux depuis le
fichier (`Path(__file__).parent.parent.parent`) pour trouver `data/`, `data2/`
et `data_fruitiers/`. Déplacer `dendro_ui.py` casse le panneau 1 sans erreur
explicite.

**Les listes de séries s'actualisent par notification.** Quand la liste des
séries change — chargement, retrait, nouvelle sélection —
`session.notifier_series()` exécute les écouteurs inscrits par
`session.ecouter_series(cle, callback)`. Les clés en service aujourd'hui :
`« capteurs »` (panneau 2), `« series chargees »` et `« nettoyage »`
(panneaux 1 et 3), `« etat nettoyage »`, `« annees lissage »`, et une par
menu d'affichage (`« indicateurs journaliers »`, `« ecophysiologie »`,
`« lissage »`, `« croissance »`). La clé remplace l'écouteur à chaque
exécution de la cellule du panneau — relancer la cellule n'accumule donc pas
d'écouteurs sur des widgets morts. Ajouter un panneau qui doit réagir passe
par ce même mécanisme, avec sa propre clé.
`ecouter_nouveau_fichier` et `notifier_nouveau_fichier` restent comme alias
des anciens noms.

**Remplir `options` ne sélectionne rien** : depuis ipywidgets 8.1,
`_propagate_options` sort sans rien faire quand `index` vaut `None`
(« we don't want to force a selection if the options list changed »,
`widget_selection.py`). Le menu du panneau 2 est construit vide, donc avec
`index = None`, et le restait après le chargement : le navigateur affichait
pourtant le premier capteur, le premier bouton cliqué répondait « Aucun
capteur sélectionné », et il fallait toucher le menu pour que l'outil
démarre. D'où l'affectation explicite de `.value` dans chaque `remplir`, et la
vérification de `capteur.value` — et pas seulement de `capteur.options` — dans
la suite de tests. Même piège pour tout menu qu'un panneau remplirait après
coup, `SelectMultiple` compris.

**L'export du panneau 8 écrit un jeu de fichiers par série retenue**
(novembre 2026 ; auparavant, le seul capteur courant). Chaque série est
exportée seule, sous son propre nom — `{fichier}_{capteur}_{contenu}.csv` —
puisque c'est elle, et elle seule, qui a reçu son nettoyage. Les dates de
croissance suivent le même modèle, via le paramètre
`file_name` ajouté à `write_start_stop_dates_in_csv` et à
`DendroDataset.export_growth_dates`. Dans ce fichier, la première colonne
s'appelle `year` et non `name` : la branche GAM produit un dictionnaire indexé
par année, d'où le paramètre `name_col` de `put_start_stop_dates_in_dataframe`.

L'export du taux maximal (`_taux_maximal.csv`) est **mis en commentaire** dans
`_exporter_une_serie`. `serie.resume_croissance` est toujours calculé et
affiché par le panneau 7 : seule l'écriture du fichier est désactivée. À
trancher — réactiver ou supprimer — plutôt qu'à laisser en commentaire.

**`DendroDataset.cleaned_columns` sert enfin.** Le dictionnaire est rempli
par `_record_cleaning` à chaque `clean` (seuils, pas de temps, nombre de
corrections par colonne) et vidé par `reset`. Depuis le multi-séries,
`Serie.nettoyee()` le lit pour que le panneau 3 affiche « n série(s)
nettoyée(s) sur m » et le panneau 2 une colonne « Nettoyée ». C'est la trace
fiable : comparer les données à l'original ne dirait pas si un nettoyage sans
effet a eu lieu. Noter que `clean` demande désormais le rapport à
`clean_lvdt_data` dans tous les cas, `report=False` ne changeant plus que la
valeur retournée.

**Lissage : seul le GAM est exposé.** L'interface n'utilise que
`evaluate_gcv_pygam2`. Les branches spline (`csaps`) et Savitzky–Golay existent
dans l'API et les notebooks d'exploration, mais pas dans le notebook d'équipe.

**Seuils de nettoyage : détection et correction doivent rester soudées.**
`detect_permanent_shifts_only` délègue à `remove_permanent_needle_shifts` sur
une copie du tableau, précisément pour qu'elles ne puissent plus diverger.
L'ancienne version refaisait le test avec ses propres seuils codés en dur (20
et 10) et sans vérifier que le saut était permanent : elle annonçait des
dizaines de sauts que « Nettoyer » laissait intacts. Ne pas réintroduire de
logique de détection séparée.

**Partager le code ne suffit pas : il faut aussi les mêmes défauts.**
`detect_permanent_shifts_only` gardait `min_two_steps_shift=35` alors que
`clean_lvdt_data` et `DendroDataset.clean` sont à `None`. La branche
« étalement » restait donc active du seul côté de la détection, et le
désaccord était de retour : sur `dendro_pechers.csv` au seuil 50,
« Détecter » annonçait 6 sauts sur RMT1 que « Nettoyer » laissait tous
intacts. Les deux valent `None` désormais, `DendroDataset.remove_permanent_shifts`
comprise, et la suite de tests compare les **effectifs** des deux côtés, non
plus seulement leur présence.

Dans `remove_permanent_needle_shifts`, le verrou d'examen d'un écart est
`min(min_one_step_shift, min_two_steps_shift)`, et non `min_two_steps_shift`
seul : sinon le seuil « un pas » est inopérant pour toute valeur inférieure à
celle du seuil « deux pas ». Avec les valeurs par défaut (70 et 35) le verrou
vaut 35 dans les deux cas, donc le comportement par défaut est inchangé — la
suite de tests le vérifie en comparant les sorties.

**La branche « étalement » est désactivée, octobre 2026.** Elle corrigeait un
saut réparti sur deux pas de temps dès que *chacun* atteignait
`min_two_steps_shift`. Sur `data/dendro_pechers.csv`, elle se déclenchait en
période de gel : la réhydratation matinale après une nuit de gel fait remonter
le tronc de plusieurs dizaines de microns en deux pas, ce que l'algorithme ne
distingue pas d'une marche instrumentale. Le 1er janvier 2026 elle corrigeait
**10 des 12 capteurs à la même heure** — or un saut d'aiguille est un défaut
mécanique d'un capteur et ne peut pas en toucher dix simultanément. La
désactiver fait passer le total de 114 à 55 corrections, et cet épisode de 10
capteurs à 4.

`min_two_steps_shift=None` désactive la branche, et c'est le défaut de
`remove_permanent_needle_shifts`, de `clean_lvdt_data` et de
`DendroDataset.clean`. **Le code de la branche est conservé** à la demande du
responsable : lui passer un nombre la réactive. Ne pas le supprimer.

Effet de bord utile : les amplitudes rapportées ne peuvent plus être
inférieures au seuil réglé. L'étalement rapportait chaque demi-saut, si bien
qu'un seuil de 33 produisait des corrections affichées à −21 ou 19, ce qui
paraissait incohérent.

**Il reste des détections simultanées sur plusieurs capteurs** (6 le 30 juin,
5 le 1er août, 4 le 1er janvier) : le critère transverse — refuser un écart
détecté à la même heure sur plusieurs capteurs — a été évoqué et remis à plus
tard. Le fichier contient tous les capteurs, l'information est disponible.

**« Détecter » produit deux niveaux de lecture, dans cet ordre.** D'abord
`plot_shift_overview` : la série entière avec chaque saut encadré et numéroté,
pour situer les sauts dans la saison. Ensuite `plot_detected_shifts` : un zoom
par saut, limité par le curseur « Zones à montrer ». **Les numéros doivent
rester alignés** — `plot_detected_shifts` numérote avec un `enumerate` sur
*toutes* les zones et coupe ensuite, pas l'inverse, sinon les numéros des
zooms ne renvoient plus aux bonnes boîtes. Les zones au-delà du curseur sont
encadrées en pointillé plutôt qu'en trait plein.

**Deux repères par saut, parce qu'il y a deux échelles de lecture**, et c'est
le point à ne pas simplifier. Un **marqueur** triangulaire, tracé avec
`offset_copy(..., units="points")`, donc décalé en coordonnées d'écran : il
garde sa taille et sa position relative à tous les niveaux de zoom, et c'est
lui qui rend les sauts repérables sur la série entière. Une **boîte serrée**,
à deux pas d'échantillonnage de part et d'autre du saut (une heure pour du
15 min), en coordonnées de données : quasi invisible de loin, elle délimite
précisément le saut dès qu'on zoome.

Une seule boîte large ne peut pas faire les deux : large en coordonnées de
données, elle reste large en zoomant, ses bords sortent de l'écran et il ne
reste rien à voir — c'est le défaut qu'avait la première version. Deux boîtes
auraient le même travers. Pour une zone fusionnée, la boîte couvre tous les
sauts qu'elle réunit, pas seulement celui qui porte l'horodatage.

La hauteur se mesure sur la fenêtre serrée, jamais sur la fenêtre de contexte
des zones, qui court sur dix jours : en pleine croissance elle donnerait des
boîtes de plusieurs centaines de microns encadrant la croissance et non le
saut. Des tests vérifient la largeur (quatre pas exactement pour une zone non
fusionnée) et la hauteur (sous le quart de l'amplitude de la série).

**Il n'y a pas de seuil de nettoyage automatique, et c'est volontaire.** Les
règles testées sur les douze séries de `dendro_pechers.csv` retiraient entre
0 % et 51 % de la variation saisonnière selon le capteur : aucune n'est
publiable. Le panneau donne à la place les éléments pour choisir — plus grand
écart présent dans la série, quantiles hauts, et après coup la part de
variation retirée par les corrections. `estimate_shift_threshold` renvoie ces
repères (un dict), pas un seuil.

## Notebooks

Le projet est suivi par git. **Vider les sorties de
`Analyse_dendrometrique.ipynb` avant de le commiter** (choix de l'équipe,
sans filtre automatique : voir la section 7 du guide d'installation). Ses
sorties ne sont que des vues de widgets, mortes sans noyau, et elles changent
à chaque exécution — ce que git ne sait pas fusionner.
`analyse_placette_d_troncais.ipynb` garde les siennes : ses graphiques sont
son contenu.

- `Analyse_dendrometrique.ipynb` — **le notebook d'équipe**, celui à maintenir.
- `analyse_placette_d_troncais.ipynb` — démonstration pas à pas du pipeline
  pyGAM sur la placette D ; utile pour comprendre l'enchaînement réel.

`notebook_final_DendroDataset_complet.ipynb` et `test copy.ipynb` ont été
supprimés en octobre 2026 : le premier était périmé (il appelait
`dataset.summary()` et importait `dendro_dataset_extension`, qui n'existent ni
l'un ni l'autre), le second était un brouillon de 5 Mo. Les deux restent dans
`../../resultats_ikram.zip` si besoin.

## Documentation existante

- `GUIDE_INSTALLATION_ENVIRONNEMENT.md` — installation, variante conda,
  vérifications, lancement des tests. À mettre à jour si les dépendances
  changent.
- `Documentation_outil_python_dendrometrie.docx` — documentation utilisateur en
  18 sections (architecture, usage de `DendroDataset`, workflow conseillé,
  dépannage, référence rapide des appels). Écrite pour l'équipe biologique.
  **Antérieure aux corrections d'octobre 2026** : elle ne décrit ni le panneau
  des indicateurs écophysiologiques, ni la déduction du pas de temps, ni le
  nouveau comportement des seuils de nettoyage. À reprendre avant diffusion.
