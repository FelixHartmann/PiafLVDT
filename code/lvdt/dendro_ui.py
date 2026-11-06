"""
Interface interactive pour l'analyse dendrométrique.

Ce module contient toute la couche de widgets. Le notebook destiné à l'équipe
biologique n'appelle que les fonctions `panneau_*`, une par cellule, et ne
montre aucun code.

Chaque panneau suit le même motif : des réglages, un bouton d'action, une zone
de sortie. Les panneaux communiquent par un objet `Session` qui porte l'état
partagé.

Le lissage se fait par modèle GAM uniquement.
"""

import contextlib
import io
import warnings
from pathlib import Path

import ipywidgets as widgets
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from IPython.display import display, clear_output

from catalogue import apercu_fichier, cle_serie, lire_colonnes
from DendroDataset import DendroDataset
from plot_utils import plot_overlay


# ---------------------------------------------------------------------------
# Réglages d'affichage
# ---------------------------------------------------------------------------

def _activer_affichage():
    """
    Active le rendu matplotlib dans le notebook.

    Essaie d'abord le rendu interactif d'ipympl (`%matplotlib widget`), qui
    donne à chaque figure une barre d'outils : zoom par rectangle, molette,
    déplacement à la souris, retour à la vue initiale, enregistrement en PNG.
    Les figures restent des figures matplotlib ordinaires, le code de tracé
    est inchangé.

    À défaut d'ipympl, on retombe sur le rendu `inline`, c'est-à-dire des
    images fixes. L'outil reste utilisable, sans le zoom.

    Fait ici plutôt que dans une cellule, pour que le notebook reste vide de
    code.

    Returns
    -------
    bool
        True si le rendu interactif est actif.
    """

    try:
        from IPython import get_ipython

        shell = get_ipython()

        if shell is None:
            # Hors notebook (tests, exécution en script) : rien à activer.
            return False, "hors notebook"

        try:
            import ipympl  # noqa: F401

        except ImportError:
            shell.run_line_magic("matplotlib", "inline")
            return False, (
                "le paquet <code>ipympl</code> n'est pas installé dans "
                "l'environnement de ce noyau"
            )

        try:
            shell.run_line_magic("matplotlib", "widget")

        except Exception as erreur:
            shell.run_line_magic("matplotlib", "inline")
            return False, (
                "ipympl est installé mais le rendu interactif a été refusé "
                f"({type(erreur).__name__})"
            )

        import matplotlib

        # Le choix du rendu n'est acquis qu'une fois matplotlib d'accord : si
        # une cellule a déjà fixé le rendu `inline`, la magie ne change rien
        # et les figures resteraient des images sans que rien ne le signale.
        if "widget" not in matplotlib.get_backend().lower():
            return False, (
                "un autre rendu matplotlib était déjà actif "
                f"(<code>{matplotlib.get_backend()}</code>) ; redémarrez le "
                "noyau pour repartir d'un état propre"
            )

        return True, None

    except Exception as erreur:
        return False, f"{type(erreur).__name__} : {erreur}"


# Vrai quand les figures sont interactives. Commande la gestion de leur cycle
# de vie dans `_afficher_figure` : une figure fermée redevient une image fixe.
# `_RAISON_RENDU_FIXE` explique le repli, pour que `demarrer` puisse le dire
# à l'utilisatrice plutôt que de la laisser devant des images muettes.
_INTERACTIF, _RAISON_RENDU_FIXE = _activer_affichage()


def _dans_notebook():
    """
    Vrai quand on tourne dans un noyau IPython.

    Hors notebook, `display` se contente d'imprimer la représentation Python
    de l'objet : afficher un widget d'information y produirait une ligne de
    HTML brut au milieu des résultats de la suite de tests.
    """

    try:
        from IPython import get_ipython

        return get_ipython() is not None

    except Exception:
        return False


# Figures vivantes, par zone de sortie. Avec le rendu interactif, une figure
# affichée doit rester ouverte, sinon son canevas meurt et l'image se fige.
# Il faut donc les fermer plus tard, au prochain calcul du même panneau, et
# seulement celles de ce panneau : fermer toutes les figures ouvertes
# éteindrait aussi celles que les autres panneaux affichent encore.
_FIGURES_AFFICHEES = {}

plt.rcParams["figure.facecolor"] = "white"

# pyGAM et scipy émettent des avertissements de convergence très verbeux
# pendant la recherche du paramètre de lissage. Ils n'apportent rien à
# l'utilisatrice et brouillent la lecture des panneaux.
warnings.filterwarnings("ignore", category=RuntimeWarning)
warnings.filterwarnings("ignore", category=UserWarning)


_LARGEUR = widgets.Layout(width="420px")
_LARGEUR_COURTE = widgets.Layout(width="260px")
_STYLE = {"description_width": "150px"}


# ---------------------------------------------------------------------------
# État partagé
# ---------------------------------------------------------------------------

class Serie:
    """
    Une série chargée : sa provenance, ses données, ses résultats.

    Chaque série porte **son propre `DendroDataset`, à une seule colonne**.
    C'est ce qui rend le nettoyage indépendant d'une série à l'autre, et les
    seuils de détection des sauts d'aiguille sont justement très spécifiques à
    chaque capteur. `reset()`, `cleaned_columns` et le cache dendro valent pour
    tout l'objet : un dataset partagé entre les séries d'un même fichier
    obligerait chaque panneau à se souvenir de n'en toucher qu'une colonne, et
    la première distraction annulerait le nettoyage des autres.

    Le coût en mémoire est modeste. Un dataset garde quatre copies de sa
    colonne (`data`, `raw_data`, `original_data`, `na_flags`), soit moins d'un
    mégaoctet pour une saison au pas de 15 minutes.
    """

    def __init__(self, cle, chemin, colonne, dataset, unite, grandeur):

        self.cle = cle
        self.chemin = chemin
        self.colonne = colonne
        self.dataset = dataset
        self.unite = unite
        self.grandeur = grandeur

        self.reinitialiser_resultats()

    def reinitialiser_resultats(self):
        """
        Oublie tout ce qui a été calculé sur cette série.

        À appeler dès que les données changent sous les résultats — un
        nettoyage, une annulation. Les garder ferait exporter des tableaux qui
        ne correspondent plus à la série affichée.
        """

        # Étape 4 : un seul tableau, statistiques et cycle réunis.
        self.indicateurs = None

        # Étape 5
        self.ecophysio = None

        # Étape 6
        self.serie_journaliere = None
        self.serie_normalisee = None
        self.normalisee = False
        self.ajustement = None
        self.serie_ajustee = None

        # Étape 7
        self.dates_croissance = None
        self.resume_croissance = None

    # -- accès pratiques ----------------------------------------------------

    def valeurs(self, debut=None, fin=None):
        """
        La série elle-même, restreinte à la fenêtre d'analyse.
        """

        return self.dataset.data[self.colonne].loc[debut:fin]

    def medianes_journalieres(self, debut=None, fin=None):
        """
        Médianes journalières sur la fenêtre d'analyse.
        """

        return self.valeurs(debut, fin).resample("D").median().dropna()

    def annees(self, debut=None, fin=None):

        return sorted(self.medianes_journalieres(debut, fin).index.year.unique())

    def nettoyee(self):
        """
        Vrai si cette série a reçu un nettoyage des sauts d'aiguille.

        `cleaned_columns` est rempli par `DendroDataset._record_cleaning` et
        vidé par `reset()` : c'est la trace fiable, là où comparer les données
        à l'original ne dirait pas si un nettoyage sans effet a eu lieu.
        """

        return bool(self.dataset.cleaned_columns)


class Session:
    """
    État partagé entre les panneaux.

    Un seul objet `Session` circule dans tout le notebook. Chaque panneau y
    lit ce que les précédents ont produit et y dépose ses propres résultats.

    Trois listes de séries, et il faut les distinguer :

    - `series` : tout ce qui est **chargé en mémoire** (panneau 1) ;
    - `selection` : ce que les panneaux 4 à 8 **calculent** (panneau 2) ;
    - `affichage` : ce qui est **tracé**, un sous-ensemble de la sélection.

    Calculer et afficher sont séparés parce qu'ils n'ont pas le même coût :
    ajuster douze modèles GAM prend une minute, et il serait absurde de la
    repayer pour simplement retirer une courbe d'un graphique trop chargé.
    """

    def __init__(self, dossiers_donnees=None):

        self.dossiers_donnees = dossiers_donnees

        # Étape 1 : fichiers inspectés (en-têtes seulement), puis séries
        # réellement chargées. Les deux dictionnaires grandissent au fil des
        # clics et ne sont jamais reconstruits en bloc.
        self.fichiers = {}   # chemin -> apercu_fichier(chemin)
        self.series = {}     # clé -> Serie, dans l'ordre d'ajout

        # Étape 2
        self.selection = []  # clés traitées par les panneaux 4 à 8
        self.affichage = []  # clés tracées, sous-ensemble de la sélection
        self.date_debut = None
        self.date_fin = None

        # Étape 3 : la série sur laquelle travaille le panneau de nettoyage.
        # Le nettoyage reste série par série, les sauts d'aiguille n'ayant
        # aucune raison de se ressembler d'un capteur à l'autre.
        self.courante = None

        # Écouteurs à exécuter quand la liste des séries change : les panneaux
        # 2, 3 et suivants y actualisent leurs menus.
        self._ecouteurs = {}

    # -- accès pratiques ----------------------------------------------------

    def serie(self, cle=None):
        """
        Une série par sa clé, ou la série courante à défaut.
        """

        cle = cle if cle is not None else self.courante

        return self.series.get(cle)

    def series_selectionnees(self):
        """
        Les séries que les panneaux de calcul doivent traiter.
        """

        return [self.series[c] for c in self.selection if c in self.series]

    def series_affichees(self):
        """
        Les séries à tracer : l'affichage, réduit à ce qui est sélectionné.

        La réduction se fait ici plutôt qu'à chaque changement de sélection :
        une seule règle, impossible à contourner par un panneau distrait.
        """

        return [
            self.series[c] for c in self.affichage
            if c in self.series and c in self.selection
        ]

    @property
    def dataset(self):
        """
        Le `DendroDataset` de la série courante.

        Raccourci en lecture seule : le panneau de nettoyage et les messages
        de l'interface parlent tous de « la série », au singulier.
        """

        serie = self.serie()

        return serie.dataset if serie is not None else None

    @property
    def colonne(self):
        """
        Le nom de colonne de la série courante, dans son fichier d'origine.
        """

        serie = self.serie()

        return serie.colonne if serie is not None else None

    @property
    def chemin(self):
        """
        Le fichier d'où vient la série courante.
        """

        serie = self.serie()

        return serie.chemin if serie is not None else None

    def etendue(self):
        """
        Première et dernière mesure, toutes séries chargées confondues.

        Sert à pré-remplir la fenêtre d'analyse : avec des fichiers de
        campagnes différentes, la fenêtre doit couvrir l'union, pas la seule
        première série chargée.
        """

        if not self.series:
            return None, None

        debuts = [s.dataset.data.index.min() for s in self.series.values()]
        fins = [s.dataset.data.index.max() for s in self.series.values()]

        return min(debuts), max(fins)

    # -- chargement et retrait ----------------------------------------------

    def ajouter_series(self, chemin, colonnes, unite="um", grandeur="diameter",
                       points_par_jour=None):
        """
        Charge les colonnes demandées d'un fichier, une série chacune.

        Le fichier n'est lu **qu'une fois** quelle que soit la quantité de
        colonnes demandées, puis scindé : c'est ce qui évite de le relire
        douze fois pour en tirer douze capteurs.

        `points_par_jour` à None laisse `DendroDataset` déduire le pas de
        temps du fichier, ce qui est le bon réglage dans presque tous les cas.

        Returns
        -------
        list of str
            Les clés des séries ajoutées.
        """

        if chemin not in self.fichiers:
            self.fichiers[chemin] = apercu_fichier(chemin)

        catalogue = self.fichiers[chemin]

        tableau = lire_colonnes(chemin, colonnes, catalogue["date"])

        ajoutees = []

        for colonne in colonnes:

            cle = cle_serie(chemin, colonne)

            # Deux dossiers peuvent porter un fichier de même nom. On numérote
            # plutôt que d'écraser en silence la série déjà chargée.
            if cle in self.series and self.series[cle].chemin != chemin:
                numero = 2
                while f"{cle} ({numero})" in self.series:
                    numero += 1
                cle = f"{cle} ({numero})"

            # `[[colonne]]` et non `[colonne]` : `DendroDataset` attend un
            # DataFrame, et une Series lui ferait prendre les dates pour des
            # colonnes.
            dataset = DendroDataset(
                tableau[[colonne]].copy(),
                units=unite,
                metric=grandeur,
                points_per_day=points_par_jour,
            )

            self.series[cle] = Serie(
                cle=cle,
                chemin=chemin,
                colonne=colonne,
                dataset=dataset,
                unite=unite,
                grandeur=grandeur,
            )

            ajoutees.append(cle)

            if cle not in self.selection:
                self.selection.append(cle)

            if cle not in self.affichage:
                self.affichage.append(cle)

        if self.courante is None and ajoutees:
            self.courante = ajoutees[0]

        self.notifier_series()

        return ajoutees

    def retirer_series(self, cles):
        """
        Oublie des séries et libère la mémoire qu'elles occupaient.
        """

        for cle in list(cles):

            self.series.pop(cle, None)

            if cle in self.selection:
                self.selection.remove(cle)

            if cle in self.affichage:
                self.affichage.remove(cle)

            if self.courante == cle:
                self.courante = None

        if self.courante is None and self.series:
            self.courante = next(iter(self.series))

        self.notifier_series()

    # -- notifications ------------------------------------------------------

    def ecouter_series(self, cle, callback):
        """
        Exécute une action à chaque changement de la liste des séries.

        La clé identifie le panneau : relancer la cellule du panneau remplace
        l'écouteur plutôt que d'en accumuler un sur ses anciens widgets.
        """

        self._ecouteurs[cle] = callback

    def notifier_series(self):
        """
        Annonce que la liste des séries a changé.
        """

        for callback in list(self._ecouteurs.values()):
            callback()

    # Anciens noms, conservés pour le code et les notebooks non mis à jour.
    ecouter_nouveau_fichier = ecouter_series
    notifier_nouveau_fichier = notifier_series


# ---------------------------------------------------------------------------
# Briques communes
# ---------------------------------------------------------------------------

def _titre(texte, sous_titre=None):

    html = f"<h3 style='margin:0 0 2px 0'>{texte}</h3>"

    if sous_titre:
        html += (
            "<div style='color:#555;font-size:90%;margin-bottom:6px'>"
            f"{sous_titre}</div>"
        )

    return widgets.HTML(html)


def _message(sortie, texte, niveau="info"):
    """
    Affiche un message lisible dans une zone de sortie.
    """

    couleurs = {
        "info": "#1d4ed8",
        "ok": "#15803d",
        "attention": "#b45309",
        "erreur": "#b91c1c",
    }

    with sortie:
        display(widgets.HTML(
            f"<div style='color:{couleurs[niveau]}'>{texte}</div>"
        ))


def _afficher_figure(sortie, figure):
    """
    Affiche une figure dans une zone de sortie.

    En rendu interactif, c'est **le canevas** qu'il faut afficher, pas la
    figure. `display(figure)` ne produit qu'un `image/png`, donc une image
    fixe, sans la moindre erreur pour le signaler ; `display(figure.canvas)`
    produit la vue widget qui porte le zoom et le déplacement. La différence
    ne se voit qu'en comparant les types MIME émis, et c'est elle qui rendait
    tous les graphiques de l'outil inertes alors qu'ipympl fonctionnait.

    La figure est alors gardée ouverte : la fermer détruirait le canevas et la
    figerait en image. Elle est notée pour être fermée au prochain calcul du
    même panneau.

    En rendu fixe, la figure est au contraire fermée aussitôt affichée, pour
    qu'elle ne réapparaisse pas une seconde fois en fin de cellule.

    En rendu interactif, la figure est **dessinée avant** l'affichage. Le
    comm du canevas s'ouvre pendant `display`, avec l'état courant : si la
    figure n'a jamais été rendue, `_data_url` y est vide, et le premier
    canevas de la session s'initialise sans image — un objet matplotlib vide
    qu'il faut « recliquer » pour voir. Le `savefig` que fait ipympl pendant
    l'affichage arrive trop tard : après l'ouverture du comm. Le rendu forcé
    remplit `_data_url` avant ; les envois de ce rendu sont inopérants, le
    comm n'étant pas encore ouvert.
    """

    if not _INTERACTIF:

        with sortie:
            display(figure)

        plt.close(figure)

        return

    # Le bandeau de titre d'ipympl répète un nom de figure sans intérêt,
    # alors que chaque graphique porte déjà son titre.
    try:
        figure.canvas.header_visible = False
    except AttributeError:
        pass

    # Rendu forcé avant l'affichage : voir le piège `_data_url` dans la
    # docstring. `draw_idle` ne suffirait pas : ce backend l'implémente en
    # un simple message vers le frontend, qui n'est encore connecté à
    # personne.
    figure.canvas.draw()

    _FIGURES_AFFICHEES.setdefault(id(sortie), []).append(figure)

    with sortie:
        display(figure.canvas)


def _fermer_figures(sortie):
    """
    Ferme les figures du calcul précédent de ce panneau.

    Sans cela, chaque clic laisserait derrière lui des canevas vivants, qui
    s'accumulent en mémoire alors qu'ils ne sont même plus affichés.
    """

    for figure in _FIGURES_AFFICHEES.pop(id(sortie), []):
        plt.close(figure)


def _executer(bouton, statut, sortie, action, message_attente="Calcul en cours…"):
    """
    Enveloppe l'exécution d'une action de panneau.

    Désactive le bouton, affiche une ligne d'état, capture les impressions de
    debug des modules, et rapporte les erreurs en clair plutôt que sous forme
    de trace Python.
    """

    bouton.disabled = True
    statut.value = (
        f"<span style='color:#1d4ed8'>{message_attente}</span>"
    )

    sortie.clear_output(wait=True)

    # Les figures du calcul précédent viennent d'être retirées de l'affichage :
    # c'est le moment de libérer leurs canevas.
    _fermer_figures(sortie)

    tampon = io.StringIO()

    try:
        with contextlib.redirect_stdout(tampon):
            action()

        statut.value = "<span style='color:#15803d'>Terminé.</span>"

    except Exception as erreur:

        statut.value = "<span style='color:#b91c1c'>Échec.</span>"

        _message(
            sortie,
            f"<b>Le calcul n'a pas abouti.</b><br>{type(erreur).__name__} : {erreur}",
            "erreur",
        )

    finally:
        bouton.disabled = False


def _verifier(session, sortie, etape):
    """
    Vérifie qu'une étape antérieure a bien été faite.

    Retourne True si tout est en place, sinon affiche une consigne claire.
    """

    manques = {
        "series": (
            not session.series,
            "Chargez d'abord des séries, dans le panneau « Fichiers et "
            "séries ».",
        ),
        "selection": (
            not session.series_selectionnees(),
            "Aucune série retenue pour l'analyse. Choisissez-en au moins une "
            "dans le panneau « Séries à analyser et période ».",
        ),
        "courante": (
            session.serie() is None,
            "Choisissez d'abord la série à nettoyer.",
        ),
        "lissage": (
            not any(s.ajustement is not None
                    for s in session.series_selectionnees()),
            "Ajustez d'abord le modèle GAM, dans le panneau « Lissage », sur "
            "au moins une des séries retenues.",
        ),
    }

    # Anciens noms d'étapes, conservés pour ne pas réécrire tous les appels.
    manques["fichier"] = manques["series"]
    manques["capteur"] = manques["courante"]

    probleme, consigne = manques[etape]

    if probleme:
        _message(sortie, consigne, "attention")
        return False

    return True


def _tracer_par_variable(
    sortie,
    series_par_capteur,
    variables,
    titre_prefixe,
    etiquettes=None,
    start=None,
    end=None,
):
    """
    Trace une figure par variable, avec une courbe par capteur.

    Un graphique ne mélange jamais deux grandeurs : l'amplitude et le
    déphasage n'ont ni la même unité ni le même ordre de grandeur, les
    superposer rend les deux illisibles.

    Parameters
    ----------
    series_par_capteur : dict
        {nom du capteur: DataFrame indexé par date}. Un seul capteur
        aujourd'hui, plusieurs le jour où le notebook traitera un lot.
    variables : list of str
        Colonnes à tracer, une figure chacune.
    etiquettes : dict, optional
        {nom de colonne: libellé d'axe}. À défaut, le nom de la colonne.
    """

    etiquettes = etiquettes or {}

    tracees = []

    for variable in variables:

        courbes = {}

        for capteur, tableau in series_par_capteur.items():

            if variable not in tableau.columns:
                continue

            serie = tableau[variable].dropna()

            if serie.empty:
                continue

            courbes[capteur] = (serie, {"linewidth": 1.1})

        if not courbes:
            continue

        figure = plot_overlay(
            courbes,
            start=start,
            end=end,
            ylabel=etiquettes.get(variable, variable),
            title=f"{titre_prefixe} — {etiquettes.get(variable, variable)}",
            figsize=(15, 4),
        )

        _afficher_figure(sortie, figure)

        tracees.append(variable)

    return tracees


def _selecteur_affichage(session, cle_ecouteur, rangs=6):
    """
    Menu « Séries à afficher », commun aux panneaux de résultats.

    Le calcul porte sur la sélection du panneau 2, le tracé sur ce menu-ci :
    on peut donc calculer douze séries une fois et n'en regarder que trois,
    puis changer d'avis sans rien recalculer. Sur le lissage GAM, qui coûte
    quelques secondes par série, c'est la différence entre une minute d'attente
    et aucune.

    Le menu s'actualise seul quand des séries sont chargées, retirées ou
    désélectionnées, par le mécanisme d'écouteurs de la session. La clé
    identifie le panneau : relancer sa cellule remplace l'écouteur au lieu
    d'en empiler un sur des widgets morts.
    """

    menu = widgets.SelectMultiple(
        options=[],
        description="Séries à afficher :",
        rows=rangs,
        layout=_LARGEUR,
        style={"description_width": "150px"},
    )

    def remplir(_=None):

        disponibles = list(session.selection)

        # On retient ce qui était déjà affiché, et tout par défaut.
        retenues = [c for c in menu.value if c in disponibles] or disponibles

        menu.options = disponibles
        menu.value = tuple(retenues)

    session.ecouter_series(cle_ecouteur, remplir)

    remplir()

    return menu


def _series_a_afficher(session, menu):
    """
    Les séries que ce panneau doit tracer, d'après son menu d'affichage.

    C'est le menu du panneau qui fait foi, pas un état global : deux panneaux
    peuvent montrer des séries différentes sans se contredire. La valeur est
    tout de même recopiée dans la session, pour que le reste de l'interface
    sache ce qui a été regardé en dernier.
    """

    session.affichage = list(menu.value)

    return [
        session.series[cle] for cle in menu.value
        if cle in session.series and cle in session.selection
    ]


def _selecteur_serie(session, cle_ecouteur, description="Série :"):
    """
    Menu à choix unique sur les séries chargées, écrit dans `session.courante`.

    Sert au nettoyage, qui reste série par série : les seuils de détection des
    sauts d'aiguille n'ont aucune raison de se ressembler d'un capteur à
    l'autre.
    """

    menu = widgets.Dropdown(
        options=[],
        description=description,
        layout=_LARGEUR,
        style=_STYLE,
    )

    def remplir(_=None):

        menu.options = list(session.series)

        if session.courante in menu.options:
            menu.value = session.courante

        # Remplir `options` ne sélectionne rien : voir le piège ipywidgets 8.1
        # commenté dans `panneau_series`.
        elif menu.index is None and menu.options:
            menu.index = 0

    def noter(changement):
        session.courante = changement["new"]

    menu.observe(noter, names="value")

    session.ecouter_series(cle_ecouteur, remplir)

    remplir()

    return menu


def _avancement(statut, fait, total, quoi):
    """
    Affiche l'avancement d'un calcul série par série.

    Un bouton qui reste muet une minute passe pour un bouton en panne.
    """

    statut.value = (
        f"<span style='color:#1d4ed8'>{quoi} — série {fait} sur "
        f"{total}…</span>"
    )


def _panneau(titre, sous_titre, reglages, boutons, statut, sortie):
    """
    Assemble la mise en page commune à tous les panneaux.
    """

    return widgets.VBox([
        _titre(titre, sous_titre),
        widgets.VBox(reglages),
        widgets.HBox(boutons + [statut]),
        sortie,
    ])


# ---------------------------------------------------------------------------
# 1. Fichier
# ---------------------------------------------------------------------------

def _dossiers_par_defaut():

    racine = Path(__file__).resolve().parent.parent.parent

    return [
        racine / "data",
        racine / "data2",
        racine / "data_fruitiers",
    ]


def _fichiers_disponibles(dossiers):

    fichiers = []

    for dossier in dossiers:

        if not dossier.is_dir():
            continue

        for chemin in sorted(dossier.iterdir()):

            if chemin.suffix.lower() in (".csv", ".txt", ".dat", ".xlsx", ".xls"):
                fichiers.append(chemin)

    return fichiers


def _resume_des_series(series):
    """
    Tableau récapitulatif des séries chargées.
    """

    lignes = []

    for serie in series:

        donnees = serie.dataset.data

        pas = donnees.index.to_series().diff().median()

        lignes.append({
            "Série": serie.cle,
            "Fichier": Path(serie.chemin).name,
            "Colonne": serie.colonne,
            "Lignes": f"{len(donnees):,}".replace(",", " "),
            "Début": f"{donnees.index.min():%Y-%m-%d}",
            "Fin": f"{donnees.index.max():%Y-%m-%d}",
            "Pas": str(pas),
            "Points/jour": serie.dataset.points_per_day,
            "Unité": serie.unite,
        })

    return pd.DataFrame(lignes)


def panneau_fichier(session):
    """
    Inspection des fichiers et chargement des séries choisies.

    Le panneau se lit en trois temps : inspecter des fichiers, choisir des
    séries parmi celles qu'ils contiennent, charger ces séries-là.

    L'inspection ne lit que les premières lignes de chaque fichier
    (`catalogue.apercu_fichier`) : la liste des capteurs est donc disponible
    sans qu'aucune donnée ait été chargée. Seules les séries effectivement
    demandées entrent ensuite en mémoire, ce qui permet de puiser une colonne
    dans un fichier qui en porte douze, et de travailler sur plusieurs
    fichiers sans tous les ouvrir.
    """

    dossiers = session.dossiers_donnees or _dossiers_par_defaut()

    fichiers = _fichiers_disponibles(dossiers)

    options = [
        (f"{c.parent.name} / {c.name}", str(c)) for c in fichiers
    ]

    liste = widgets.SelectMultiple(
        options=options,
        description="Fichiers :",
        rows=6,
        layout=_LARGEUR,
        style=_STYLE,
    )

    autre = widgets.Text(
        value="",
        placeholder="ou saisir un chemin complet",
        description="Autre chemin :",
        layout=_LARGEUR,
        style=_STYLE,
    )

    series_dispo = widgets.SelectMultiple(
        options=[],
        description="Séries du ou des fichiers :",
        rows=8,
        layout=_LARGEUR,
        style={"description_width": "150px"},
    )

    series_chargees = widgets.SelectMultiple(
        options=[],
        description="Séries chargées :",
        rows=6,
        layout=_LARGEUR,
        style={"description_width": "150px"},
    )

    unites = widgets.Dropdown(
        options=["mm", "um", "cm", "m"],
        value="um",
        description="Unité :",
        layout=_LARGEUR_COURTE,
        style=_STYLE,
    )

    grandeur = widgets.Dropdown(
        options=["diameter", "radius", "circumference"],
        value="diameter",
        description="Grandeur :",
        layout=_LARGEUR_COURTE,
        style=_STYLE,
    )

    # 0 signifie « déduire du fichier », et c'est le défaut.
    #
    # La valeur fixe de 96 qui était ici était toujours transmise à
    # `DendroDataset`, ce qui court-circuitait la déduction faite par
    # `__init__` à partir du pas de temps réel. Sur
    # data/450_O70_CH_2024_et_2025.xlsx, au pas de 30 minutes, les vitesses
    # de croissance sortaient deux fois trop grandes — et le panneau 5
    # annonçait pourtant « 96 points par jour, déduits du fichier ».
    #
    # Un nombre positif force la valeur, pour un fichier dont le pas de temps
    # serait trop irrégulier pour être déduit.
    points = widgets.IntText(
        value=0,
        description="Points par jour :",
        layout=_LARGEUR_COURTE,
        style=_STYLE,
    )

    note_points = widgets.HTML(
        "<div style='font-size:90%;color:#555;margin:-4px 0 8px 0;"
        "padding-left:6px;border-left:3px solid #ddd'>"
        "« Points par jour » à 0 : le pas de temps est déduit du fichier, "
        "ce qui est le bon réglage dans presque tous les cas. Ce nombre met "
        "les vitesses de croissance à l'échelle du jour : une valeur fausse "
        "les décale d'autant, sans message d'erreur.<br>"
        "Ces trois réglages s'appliquent aux séries chargées par le clic "
        "suivant. Pour des fichiers d'unités différentes — des millimètres "
        "d'un côté, des microns de l'autre — chargez-les en deux fois, avec "
        "le bon réglage chaque fois : chaque série garde ensuite le sien."
        "</div>"
    )

    inspecter = widgets.Button(
        description="1. Inspecter les fichiers",
        icon="search",
    )

    charger = widgets.Button(
        description="2. Charger les séries choisies",
        button_style="primary",
        icon="folder-open",
    )

    retirer = widgets.Button(
        description="Retirer les séries chargées",
        icon="trash",
    )

    statut = widgets.HTML("")
    sortie = widgets.Output()

    def _chemins_demandes():
        """
        Fichiers à inspecter : ceux de la liste, plus le chemin saisi à la main.
        """

        chemins = list(liste.value)

        saisi = autre.value.strip()

        if saisi:
            chemins.append(saisi)

        return chemins

    def actualiser_chargees(_=None):
        """
        Reflète la liste des séries en mémoire.
        """

        series_chargees.options = list(session.series)

    session.ecouter_series("series chargees", actualiser_chargees)

    actualiser_chargees()

    def action_inspecter():

        chemins = _chemins_demandes()

        if not chemins:
            _message(
                sortie,
                "Aucun fichier sélectionné. Choisissez-en un ou plusieurs "
                "dans la liste, en maintenant Ctrl.",
                "attention",
            )
            return

        refus = []

        for chemin in chemins:

            if not Path(chemin).exists():
                refus.append(f"{chemin} : fichier introuvable")
                continue

            try:
                session.fichiers[chemin] = apercu_fichier(chemin)

            except Exception as erreur:
                # Un fichier illisible ne doit pas emporter les autres.
                refus.append(f"{Path(chemin).name} : {erreur}")

        # Le menu réunit les séries de tous les fichiers inspectés jusqu'ici,
        # et pas seulement de la dernière fournée : c'est ce qui permet de
        # composer une sélection prise dans plusieurs fichiers.
        propositions = []

        for chemin, catalogue in session.fichiers.items():
            for colonne in catalogue["colonnes"]:
                propositions.append(
                    (cle_serie(chemin, colonne), (chemin, colonne))
                )

        series_dispo.options = propositions

        if refus:
            _message(
                sortie,
                "<b>Fichier(s) non lu(s) :</b><br>" + "<br>".join(refus),
                "attention",
            )

        if not propositions:
            return

        _message(
            sortie,
            f"<b>{len(session.fichiers)} fichier(s) inspecté(s), "
            f"{len(propositions)} série(s) disponible(s).</b><br>"
            "Rien n'est encore chargé : seules les premières lignes ont été "
            "lues. Choisissez les séries voulues ci-dessus, puis « Charger ».",
            "ok",
        )

        for chemin, catalogue in session.fichiers.items():

            with sortie:
                display(widgets.HTML(
                    f"<b>{Path(chemin).name}</b> — colonne de dates : "
                    f"<code>{catalogue['date']}</code>"
                ))
                display(catalogue["resume"].style.hide(axis="index"))

        _message(
            sortie,
            "Les minimums et maximums ci-dessus portent sur les premières "
            "lignes seulement. Ils servent à repérer les colonnes qui ne sont "
            "pas des capteurs, mais une série peut très bien démarrer à zéro.",
            "info",
        )

    def action_charger():

        demandees = list(series_dispo.value)

        if not demandees:
            _message(
                sortie,
                "Aucune série choisie. Inspectez d'abord un fichier, puis "
                "choisissez des séries dans la liste, en maintenant Ctrl pour "
                "en prendre plusieurs.",
                "attention",
            )
            return

        # Regroupées par fichier : chacun n'est lu qu'une fois, quel que soit
        # le nombre de colonnes qu'on lui demande.
        par_fichier = {}

        for chemin, colonne in demandees:
            par_fichier.setdefault(chemin, []).append(colonne)

        # Recharger une série déjà en mémoire la remplace par une version
        # neuve, donc annule son nettoyage et ses résultats. C'est le
        # comportement voulu — on recharge pour repartir de zéro — mais il
        # doit être dit, sans quoi un clic de trop efface un réglage patient.
        rechargees = [
            cle_serie(chemin, colonne)
            for chemin, colonnes in par_fichier.items()
            for colonne in colonnes
            if cle_serie(chemin, colonne) in session.series
        ]

        ajoutees = []
        refus = []

        for chemin, colonnes in par_fichier.items():

            try:
                ajoutees.extend(session.ajouter_series(
                    chemin,
                    colonnes,
                    unite=unites.value,
                    grandeur=grandeur.value,
                    # 0 laisse `DendroDataset` déduire le pas du fichier.
                    points_par_jour=points.value if points.value > 0 else None,
                ))

            except Exception as erreur:
                refus.append(f"{Path(chemin).name} : {erreur}")

        if refus:
            _message(
                sortie,
                "<b>Série(s) non chargée(s) :</b><br>" + "<br>".join(refus),
                "erreur",
            )

        if not ajoutees:
            return

        _message(
            sortie,
            f"<b>{len(ajoutees)} série(s) chargée(s).</b> "
            f"{len(session.series)} série(s) en mémoire au total, toutes "
            "retenues pour l'analyse. Le panneau 2 permet d'en écarter."
            + (f"<br><b>Rechargée(s) depuis le fichier :</b> "
               f"{', '.join(rechargees)} — leur nettoyage et leurs résultats "
               "sont à refaire." if rechargees else ""),
            "ok",
        )

        with sortie:
            display(
                _resume_des_series(session.series.values())
                .style.hide(axis="index")
            )

    def action_retirer():

        a_retirer = list(series_chargees.value)

        if not a_retirer:
            _message(
                sortie,
                "Aucune série choisie dans « Séries chargées ».",
                "attention",
            )
            return

        session.retirer_series(a_retirer)

        _message(
            sortie,
            f"<b>{len(a_retirer)} série(s) retirée(s).</b> "
            f"Il en reste {len(session.series)} en mémoire.",
            "ok",
        )

    inspecter.on_click(lambda _: _executer(
        inspecter, statut, sortie, action_inspecter, "Lecture des en-têtes…"
    ))

    charger.on_click(lambda _: _executer(
        charger, statut, sortie, action_charger, "Chargement des séries…"
    ))

    retirer.on_click(lambda _: _executer(
        retirer, statut, sortie, action_retirer, "Retrait…"
    ))

    return _panneau(
        "1. Fichiers et séries",
        "Trois temps : <b>inspecter</b> un ou plusieurs fichiers, ce qui en "
        "donne la liste des séries sans rien charger ; <b>choisir</b> les "
        "séries voulues, éventuellement dans plusieurs fichiers ; les "
        "<b>charger</b>. Seules les séries demandées occupent de la mémoire. "
        "Maintenez Ctrl pour faire plusieurs choix dans une liste.",
        [liste, autre, series_dispo,
         widgets.HBox([unites, grandeur, points]), note_points,
         series_chargees],
        [inspecter, charger, retirer],
        statut,
        sortie,
    )


# ---------------------------------------------------------------------------
# 2. Capteur et période
# ---------------------------------------------------------------------------

def panneau_series(session):
    """
    Choix des séries à analyser et de la fenêtre de dates.

    Les séries retenues ici sont celles que les panneaux 4 à 8 calculeront.
    L'affichage se règle ensuite panneau par panneau, parmi ces séries-là :
    on peut calculer une fois et regarder plusieurs fois.

    La fenêtre de dates est **commune à toutes les séries**. Avec des fichiers
    de campagnes différentes, elle est pré-remplie sur l'union des périodes, et
    le tableau donne la période réelle de chacune pour que les écarts se
    voient.
    """

    capteur = widgets.SelectMultiple(
        options=[],
        description="Séries à analyser :",
        rows=8,
        layout=_LARGEUR,
        style={"description_width": "150px"},
    )

    debut = widgets.DatePicker(
        description="Début d'analyse :",
        layout=_LARGEUR_COURTE,
        style=_STYLE,
    )

    fin = widgets.DatePicker(
        description="Fin d'analyse :",
        layout=_LARGEUR_COURTE,
        style=_STYLE,
    )

    avertissement = widgets.HTML("")

    actualiser = widgets.Button(
        description="Actualiser la liste",
        icon="refresh",
    )

    bouton = widgets.Button(
        description="Voir les séries",
        button_style="primary",
        icon="line-chart",
    )

    statut = widgets.HTML("")
    sortie = widgets.Output()

    def remplir(_=None):

        disponibles = list(session.series)

        # On garde ce qui était déjà retenu, et tout par défaut : charger une
        # série de plus ne doit pas défaire une sélection patiemment réglée.
        retenues = [c for c in capteur.value if c in disponibles]

        capteur.options = disponibles

        # Remplir `options` ne sélectionne rien : depuis ipywidgets 8.1,
        # `_propagate_options` sort sans rien faire quand `index` vaut None
        # (« we don't want to force a selection if the options list changed »,
        # widget_selection.py). Le menu du panneau est construit vide, donc
        # avec index None, et le restait après le chargement : le navigateur
        # affichait pourtant la première série, le premier bouton cliqué
        # répondait « aucune série », et il fallait toucher le menu pour que
        # l'outil démarre.
        capteur.value = tuple(retenues or disponibles)

        # Pré-remplit la fenêtre sur l'étendue de toutes les séries chargées.
        premier, dernier = session.etendue()

        if premier is None:
            return

        if debut.value is None:
            debut.value = premier.date()

        if fin.value is None:
            fin.value = dernier.date()

    def action():

        if not _verifier(session, sortie, "series"):
            return

        if not capteur.value:
            _message(
                sortie,
                "Aucune série retenue. Choisissez-en au moins une dans la "
                "liste, en maintenant Ctrl pour en prendre plusieurs.",
                "attention",
            )
            return

        session.selection = list(capteur.value)
        session.date_debut = pd.Timestamp(debut.value) if debut.value else None
        session.date_fin = pd.Timestamp(fin.value) if fin.value else None

        # La sélection a changé : les panneaux de résultats réduisent leur
        # menu d'affichage à ce qui reste.
        session.notifier_series()

        courbes = {}
        lignes = []
        vides = []

        for serie in session.series_selectionnees():

            valeurs = serie.valeurs(session.date_debut, session.date_fin).dropna()

            if valeurs.empty:
                vides.append(serie.cle)
                continue

            courbes[serie.cle] = (valeurs, {"linewidth": 0.8})

            lignes.append({
                "Série": serie.cle,
                "Mesures dans la fenêtre": f"{len(valeurs):,}".replace(",", " "),
                "Première": f"{valeurs.index.min():%Y-%m-%d}",
                "Dernière": f"{valeurs.index.max():%Y-%m-%d}",
                "Minimum": round(float(valeurs.min()), 2),
                "Maximum": round(float(valeurs.max()), 2),
                "Nettoyée": "oui" if serie.nettoyee() else "non",
            })

        if not courbes:
            _message(
                sortie,
                "La fenêtre choisie ne contient aucune mesure, pour aucune "
                "des séries retenues.",
                "attention",
            )
            return

        _message(
            sortie,
            f"<b>{len(courbes)} série(s) retenue(s) pour l'analyse.</b>"
            + (f"<br>Sans mesure dans cette fenêtre, donc non tracée(s) : "
               f"{', '.join(vides)}." if vides else ""),
            "ok",
        )

        with sortie:
            display(pd.DataFrame(lignes).style.hide(axis="index"))

        figure = plot_overlay(
            courbes,
            title="Séries retenues, sur la fenêtre choisie",
            figsize=(15, 5),
        )

        _afficher_figure(sortie, figure)

    def surveiller_fenetre(_=None):
        """
        Prévient si la fenêtre coupe le début des mesures.

        Tronquer avant d'ajuster le GAM déplace le début de croissance
        détecté sur le premier jour de la fenêtre. Le panneau 7 le
        redétectera, mais autant le signaler ici.
        """

        premier, _dernier = session.etendue()

        if premier is None or debut.value is None:
            avertissement.value = ""
            return

        if debut.value > premier.date():
            avertissement.value = (
                "<div style='color:#b45309;font-size:90%'>"
                "La fenêtre commence après le début des mesures. "
                "Le modèle GAM ne verra pas ce qui précède, et le début de "
                "croissance détecté risque de tomber sur le premier jour de "
                "la fenêtre. Voir le panneau 7."
                "</div>"
            )
        else:
            avertissement.value = ""

    def nouvelles_series(_=None):
        """
        La liste des séries a changé : on actualise le menu et on remet la
        fenêtre à l'étendue réelle des mesures, la précédente pouvant ne plus
        rien recouvrir.
        """

        premier, dernier = session.etendue()

        if premier is not None:
            debut.value = premier.date()
            fin.value = dernier.date()

        remplir()

    actualiser.on_click(remplir)
    debut.observe(surveiller_fenetre, names="value")
    session.ecouter_series("capteurs", nouvelles_series)

    bouton.on_click(lambda _: _executer(
        bouton, statut, sortie, action, "Tracé…"
    ))

    remplir()

    return _panneau(
        "2. Séries à analyser et période",
        "Choisissez les séries à étudier — maintenez Ctrl pour en prendre "
        "plusieurs — et la fenêtre de dates, commune à toutes. "
        "Ces séries sont celles que les panneaux suivants calculeront ; "
        "chaque panneau de résultats permettra ensuite de n'en afficher "
        "qu'une partie. "
        "Si la liste est vide, cliquez sur « Actualiser la liste ».",
        [capteur, widgets.HBox([debut, fin]), avertissement],
        [actualiser, bouton],
        statut,
        sortie,
    )


# Ancien nom du panneau 2, conservé pour les notebooks non mis à jour.
panneau_capteur = panneau_series


# ---------------------------------------------------------------------------
# 3. Nettoyage
# ---------------------------------------------------------------------------

def panneau_nettoyage(session):
    """
    Détection et correction des sauts d'aiguille, série par série.

    Le nettoyage ne porte que sur **une** série à la fois, et c'est délibéré :
    un saut d'aiguille est un défaut mécanique d'un capteur, les seuils qui le
    démasquent n'ont aucune raison de valoir pour le capteur voisin. Le menu
    ci-dessous désigne la série travaillée ; les autres restent intactes.
    """

    serie_a_nettoyer = _selecteur_serie(
        session, "nettoyage", "Série à nettoyer :"
    )

    # Compte les séries déjà nettoyées : avec douze séries à traiter une par
    # une, c'est la seule façon de savoir où l'on en est.
    etat = widgets.HTML()

    def _actualiser_etat(_=None):

        total = len(session.series)

        if not total:
            etat.value = ""
            return

        faites = [s.cle for s in session.series.values() if s.nettoyee()]

        etat.value = (
            "<div style='font-size:90%;color:#555;margin:-4px 0 8px 0;"
            "padding-left:6px;border-left:3px solid #ddd'>"
            f"<b>{len(faites)} série(s) nettoyée(s) sur {total}.</b>"
            + (f"<br>Déjà nettoyée(s) : {', '.join(faites)}." if faites
               else "<br>Aucune série nettoyée pour l'instant.")
            + "</div>"
        )

    session.ecouter_series("etat nettoyage", _actualiser_etat)

    _actualiser_etat()

    seuil_transitoire = widgets.FloatSlider(
        value=30, min=1, max=200, step=1,
        description="Seuil transitoire (µm) :",
        continuous_update=False,
        readout_format=".0f",
        layout=_LARGEUR,
        style=_STYLE,
    )

    seuil_permanent = widgets.FloatSlider(
        value=30, min=1, max=200, step=1,
        description="Seuil permanent (µm) :",
        continuous_update=False,
        readout_format=".0f",
        layout=_LARGEUR,
        style=_STYLE,
    )

    pas = widgets.Dropdown(
        options=["15min", "30min", "1h"],
        value="15min",
        description="Pas de temps :",
        layout=_LARGEUR_COURTE,
        style=_STYLE,
    )

    zones_max = widgets.IntSlider(
        value=5, min=1, max=20,
        description="Zones à montrer :",
        continuous_update=False,
        layout=_LARGEUR,
        style=_STYLE,
    )

    detecter = widgets.Button(
        description="Détecter les sauts",
        icon="search",
    )

    nettoyer = widgets.Button(
        description="Nettoyer",
        button_style="primary",
        icon="magic",
    )

    annuler = widgets.Button(
        description="Annuler le nettoyage",
        icon="undo",
    )

    statut = widgets.HTML("")
    sortie = widgets.Output()

    def _seuils():
        """
        Seuils communs à la détection et au nettoyage.

        Les deux boutons doivent voir exactement les mêmes valeurs, sinon la
        détection annonce des sauts que le nettoyage ignore. C'est le défaut
        qui a été signalé sur dendro_pechers.csv.

        La branche « étalement », qui acceptait un saut réparti sur deux pas
        de temps dès que chacun atteignait la moitié du seuil, n'est plus
        utilisée : elle déclenchait sur les remontées rapides du dégel. Le
        code en est conservé dans `remove_permanent_needle_shifts`, où un
        seuil explicite la réactive.
        """

        return {
            "transitoire": seuil_transitoire.value,
            "permanent": seuil_permanent.value,
        }

    def _aide_au_reglage(serie, seuils):
        """
        Explique une absence de détection en situant les seuils par rapport
        aux écarts réellement présents dans la série.

        Sans cela, le panneau répond « aucun saut » sur une série qui en
        contient visiblement, et rien n'indique qu'il faut baisser les seuils.
        """

        reperes = session.dataset.estimate_shift_threshold(serie)

        return (
            "Sur cette série, le plus grand écart entre deux points "
            f"successifs est de <b>{reperes['max']:.0f}</b> "
            f"(99,9 % des écarts sont sous {reperes['q999']:.0f}). "
            f"Vos seuils sont à {seuils['transitoire']:.0f} (transitoire) et "
            f"{seuils['permanent']:.0f} (permanent). "
            "Abaissez-les pour que les sauts soient pris en compte."
        )

    def action_detecter():

        if not _verifier(session, sortie, "capteur"):
            return

        seuils = _seuils()

        # Les seuils des curseurs sont transmis à la détection. Auparavant
        # celle-ci tournait sur ses propres seuils codés en dur, d'où son
        # désaccord avec le nettoyage.
        zones = session.dataset.detect_needle_shifts(
            names=[session.colonne],
            transient_kwargs={"min_shift": seuils["transitoire"]},
            permanent_kwargs={"min_one_step_shift": seuils["permanent"]},
        )

        trouvees = zones.get(session.colonne, [])

        if not trouvees:
            _message(
                sortie,
                "<b>Aucun saut détecté avec ces seuils.</b><br>"
                + _aide_au_reglage(
                    session.dataset.data[session.colonne], seuils
                ),
                "attention",
            )
            return

        detaillees = min(zones_max.value, len(trouvees))

        _message(
            sortie,
            f"<b>{len(trouvees)} zone(s) de saut détectée(s).</b> "
            "Rien n'a été modifié. « Nettoyer » corrigera ces mêmes sauts.",
            "info",
        )

        # D'abord la série entière, pour situer les sauts les uns par rapport
        # aux autres et dans la saison. Les zooms qui suivent ne le permettent
        # pas : leurs numéros renvoient aux boîtes de cette vue d'ensemble.
        vue = session.dataset.plot_shift_overview(
            zones,
            session.colonne,
            max_details=detaillees,
        )

        if vue is not None:
            _afficher_figure(sortie, vue)

        reste = len(trouvees) - detaillees

        _message(
            sortie,
            f"<b>Détail des {detaillees} première(s) zone(s)</b>, "
            "pour vérification. Les numéros sont ceux des boîtes ci-dessus."
            + (f" {reste} zone(s) non détaillée(s) : augmentez « Zones à "
               "montrer » pour les voir." if reste else ""),
            "info",
        )

        table = pd.DataFrame([
            {
                "Zone": numero,
                "Type": z.get("type"),
                "Date": z.get("timestamp"),
                "Amplitude": z.get("amplitude"),
            }
            for numero, z in enumerate(trouvees[:detaillees], start=1)
        ])

        with sortie:
            display(table.style.hide(axis="index"))

        figures = session.dataset.plot_detected_shifts(
            zones,
            session.colonne,
            max_plots=detaillees,
        )

        for figure in figures or []:
            _afficher_figure(sortie, figure)

    def action_nettoyer():

        if not _verifier(session, sortie, "capteur"):
            return

        seuils = _seuils()

        avant = session.dataset.data[session.colonne].copy()

        _, rapport = session.dataset.clean(
            columns=[session.colonne],
            transient_threshold=seuils["transitoire"],
            permanent_threshold=seuils["permanent"],
            freq=pas.value,
            report=True,
        )

        apres = session.dataset.data[session.colonne]

        # Les étapes 4 à 7 ont été calculées sur la série d'avant nettoyage.
        # Les garder ferait exporter des résultats qui ne correspondent plus
        # aux données affichées. Seule cette série est concernée : les autres
        # n'ont pas bougé.
        session.serie().reinitialiser_resultats()

        _actualiser_etat()

        figure = session.dataset.plot_overlay(
            {
                "Avant nettoyage": (avant, {"linewidth": 0.7, "alpha": 0.6}),
                "Après nettoyage": (apres, {"linewidth": 0.9}),
            },
            start=session.date_debut,
            end=session.date_fin,
            ylabel="Variation",
            title=f"{session.courante} — effet du nettoyage",
            figsize=(15, 5),
        )

        _afficher_figure(sortie, figure)

        ecart = (apres.reindex(avant.index) - avant).abs()

        corrections_transitoires = rapport["transient"].get(session.colonne, {})
        corrections_permanentes = rapport["permanent"].get(session.colonne, {})

        if not corrections_transitoires and not corrections_permanentes:
            _message(
                sortie,
                "<b>Aucun saut ne dépasse vos seuils : la série est "
                "inchangée.</b><br>" + _aide_au_reglage(avant, seuils),
                "attention",
            )
            return

        # Un saut permanent est corrigé en décalant toute la suite de la série.
        # La somme des décalages se retranche donc directement de la croissance
        # mesurée : c'est le chiffre à surveiller pour repérer une
        # sur-correction, bien plus parlant que le nombre de points touchés.
        retire = sum(abs(v) for v in corrections_permanentes.values())

        saison = abs(avant.dropna().iloc[-1] - avant.dropna().iloc[0])

        part = f"{100 * retire / saison:.0f} %" if saison else "indéterminée"

        _message(
            sortie,
            "<b>Nettoyage appliqué.</b><br>"
            f"{len(corrections_transitoires)} saut(s) transitoire(s) et "
            f"{len(corrections_permanentes)} saut(s) permanent(s) corrigés, "
            f"{int((ecart > 0).sum())} points modifiés.<br>"
            f"Les sauts permanents retirent <b>{retire:.0f}</b> de variation "
            f"cumulée, soit {part} de la variation totale de la série.<br>"
            "Au-delà de quelques dizaines de pour cent, vérifiez sur les "
            "zooms de « Détecter » que ce sont bien des sauts d'aiguille et "
            "non de la croissance : remontez les seuils si nécessaire, puis "
            "« Annuler » et recommencez.",
            "ok",
        )

    def action_annuler():

        if not _verifier(session, sortie, "courante"):
            return

        session.dataset.reset()

        session.serie().reinitialiser_resultats()

        _actualiser_etat()

        _message(
            sortie,
            f"<b>{session.courante}</b> remise à son état initial. "
            "Les étapes suivantes sont à relancer pour cette série. "
            "Les autres séries ne sont pas touchées.",
            "ok",
        )

    detecter.on_click(lambda _: _executer(
        detecter, statut, sortie, action_detecter, "Détection…"
    ))

    nettoyer.on_click(lambda _: _executer(
        nettoyer, statut, sortie, action_nettoyer, "Nettoyage…"
    ))

    annuler.on_click(lambda _: _executer(
        annuler, statut, sortie, action_annuler, "Annulation…"
    ))

    return _panneau(
        "3. Nettoyage",
        "Une série à la fois : les sauts d'aiguille sont propres à chaque "
        "capteur, et les seuils qui conviennent à l'un ne conviennent pas à "
        "l'autre. "
        "« Détecter » montre les sauts sans rien changer, avec les seuils "
        "réglés ici. « Nettoyer » corrige exactement ces mêmes sauts. "
        "« Annuler » revient aux données d'origine, pour cette série seule. "
        "Un saut doit franchir le seuil en un seul pas de temps : les seuils "
        "portent sur l'écart entre deux points successifs et dépendent donc "
        "du pas d'acquisition du fichier.",
        [serie_a_nettoyer, etat, seuil_transitoire, seuil_permanent,
         widgets.HBox([pas, zones_max])],
        [detecter, nettoyer, annuler],
        statut,
        sortie,
    )


# ---------------------------------------------------------------------------
# 4. Indicateurs journaliers
# ---------------------------------------------------------------------------

# Catalogue des variables journalières : une seule liste pour l'utilisatrice.
#
# Chaque entrée donne le libellé du menu, la méthode de calcul en clair, et
# l'origine du calcul :
#   "stats"  -> compute_daily_values, qui suit l'agrégation et le décalage
#               choisis dans le panneau ;
#   "cycle"  -> compute_daily_cycle_metrics, qui groupe toujours par jour
#               calendaire et ne suit donc ni l'agrégation ni le décalage.
#
# Le panneau proposait auparavant deux listes, une par fonction. Elles se
# recouvraient : R_min, R_max et Amplitude du cycle sont les mêmes valeurs que
# min, max et amplitude des statistiques, les deux fonctions groupant par jour.
# Seuls le déphasage et l'écart début-fin de journée étaient propres au cycle,
# et c'est tout ce qui en est conservé ici.
#
# Ce dictionnaire est la source unique : le menu, le tableau de définitions
# affiché dans le panneau et le choix des fonctions à appeler en découlent
# tous, de sorte qu'ils ne peuvent pas se contredire.
_VARIABLES_JOURNALIERES = {
    "median": (
        "Médiane",
        "médiane des valeurs de la journée",
        "stats",
    ),
    "mean": (
        "Moyenne",
        "moyenne des valeurs de la journée",
        "stats",
    ),
    "min": (
        "Minimum",
        "plus petite valeur de la journée",
        "stats",
    ),
    "max": (
        "Maximum",
        "plus grande valeur de la journée",
        "stats",
    ),
    "std": (
        "Écart-type",
        "écart-type des valeurs de la journée",
        "stats",
    ),
    "amplitude": (
        "Amplitude",
        "maximum − minimum du jour, soit la contraction diurne",
        "stats",
    ),
    "SRI": (
        "SRI, incrément radial",
        "hausse du maximum par rapport à la veille ; les baisses sont "
        "ramenées à zéro, car un retrait du tronc n'est pas une croissance "
        "négative",
        "stats",
    ),
    "median_diff": (
        "Variation de la médiane",
        "médiane du jour moins médiane de la veille",
        "stats",
    ),
    "min_diff": (
        "Variation du minimum",
        "minimum du jour moins minimum de la veille",
        "stats",
    ),
    "max_diff": (
        "Variation du maximum",
        "maximum du jour moins maximum de la veille",
        "stats",
    ),
    "hour_min": (
        "Heure du minimum",
        "heure à laquelle le minimum du jour est atteint",
        "stats",
    ),
    "hour_max": (
        "Heure du maximum",
        "heure à laquelle le maximum du jour est atteint",
        "stats",
    ),
    "Dephasage": (
        "Déphasage min − max",
        "écart en heures entre l'heure du minimum et celle du maximum ; "
        "négatif quand le minimum précède le maximum, cas d'une journée de "
        "contraction puis réhydratation",
        "cycle",
    ),
    "Difference": (
        "Écart début − fin de journée",
        "dernière valeur de la journée moins la première ; mesure le gain "
        "net sur 24 h, là où l'amplitude mesure le creux intra-journalier",
        "cycle",
    ),
}

# Les variables qui demandent les heures du minimum et du maximum, donc
# l'option return_hours de compute_daily_values.
_VARIABLES_AVEC_HEURES = ("hour_min", "hour_max")

# Les variables issues du cycle journalier ne sont alignées sur les
# statistiques que si celles-ci portent aussi sur le jour calendaire entier.
_VARIABLES_CYCLE = tuple(
    nom for nom, (_, _, origine) in _VARIABLES_JOURNALIERES.items()
    if origine == "cycle"
)

# Libellés d'axe, pour que les graphiques se lisent sans connaître les noms
# de colonnes du code.
# Les variables journalières reprennent le libellé du catalogue : le menu et
# les axes des graphiques portent ainsi le même nom, et aucune liste séparée
# ne peut dériver de l'autre.
_ETIQUETTES = {
    nom: libelle
    for nom, (libelle, _, _) in _VARIABLES_JOURNALIERES.items()
}

# Deux précisions d'unité qui n'ont pas leur place dans un libellé de menu.
_ETIQUETTES["Dephasage"] = "Déphasage min − max (heures)"
_ETIQUETTES["hour_min"] = "Heure du minimum (h)"
_ETIQUETTES["hour_max"] = "Heure du maximum (h)"

# Indicateurs écophysiologiques (étape 5). GRO, TWD et la vitesse héritent de
# l'unité du fichier de mesures, que l'outil ne cherche pas à deviner.
_ETIQUETTES.update({
    "GRO": "GRO — croissance irréversible (unité du fichier)",
    "TWD": "TWD — déficit hydrique du tronc (unité du fichier)",
    "GRO_rate": "Vitesse de croissance (unité du fichier / jour)",
    "TREX": "TREX — durée de récupération (jours)",
    "omega": "Ω — fraction de jours en expansion",
})


def _tableau_des_definitions():
    """
    Tableau des variables journalières et de leur mode de calcul.

    Construit depuis `_VARIABLES_JOURNALIERES`, pour que la documentation
    affichée ne puisse pas s'écarter de ce que le menu propose réellement.
    """

    lignes = []

    for nom, (libelle, methode, origine) in _VARIABLES_JOURNALIERES.items():

        note = (
            " <i>(de minuit à minuit ; indisponible si la journée commence "
            "à une autre heure)</i>"
            if origine == "cycle"
            else " <i>(suit l'heure de début de journée)</i>"
        )

        lignes.append(
            "<tr>"
            f"<td style='padding:2px 10px 2px 0'><b>{libelle}</b></td>"
            f"<td style='padding:2px 10px 2px 0'><code>{nom}</code></td>"
            f"<td style='padding:2px 0'>{methode}{note}</td>"
            "</tr>"
        )

    return widgets.HTML(
        "<div style='font-size:90%'>"
        "<table style='border-collapse:collapse'>"
        "<tr style='text-align:left;border-bottom:1px solid #ccc'>"
        "<th style='padding:2px 10px 2px 0'>Variable</th>"
        "<th style='padding:2px 10px 2px 0'>Colonne exportée</th>"
        "<th style='padding:2px 0'>Mode de calcul</th></tr>"
        + "".join(lignes)
        + "</table>"
        "<p>Les valeurs sont dans l'unité du fichier de mesures. "
        "Le déphasage et les heures des extremums sont en heures.</p>"
        "</div>"
    )


def _horodatage(date):
    """
    Convertit une date de widget en Timestamp, en laissant passer None.
    """

    return pd.Timestamp(date) if date is not None else None


def _ajouter_dephasage(cycle):
    """
    Ajoute le déphasage entre l'heure du minimum et celle du maximum.

    `compute_daily_cycle_metrics` fournit T_min et T_max sous forme
    d'horodatages complets. Le déphasage en est la différence, exprimée en
    heures : négatif quand le minimum précède le maximum, ce qui est le cas
    d'une journée de contraction puis réhydratation.

    La colonne `Difference` déjà présente est autre chose : l'écart entre la
    première et la dernière valeur de la journée.
    """

    cycle = cycle.copy()

    ecart = pd.to_datetime(cycle["T_min"]) - pd.to_datetime(cycle["T_max"])

    cycle["Dephasage"] = ecart.dt.total_seconds() / 3600.0

    return cycle


def panneau_indicateurs(session):
    """
    Indicateurs journaliers : une seule liste de variables, un seul tableau.

    Les variables viennent de deux fonctions de calcul distinctes
    (`compute_daily_values` et `compute_daily_cycle_metrics`), mais ce
    découpage est une affaire d'implémentation : il n'a pas à remonter dans
    l'interface. Le panneau appelle l'une, l'autre ou les deux selon ce qui
    est demandé, et réunit le résultat dans un tableau unique indexé par date.
    """

    # Les agrégations semi-journalière et midi à midi ont été retirées du
    # panneau : tout est calculé sur la journée de 24 h. Les fonctions
    # `compute_semidaily_values` et `compute_noon_noon_values` restent dans
    # DendroDataset, prêtes à être réexposées si le besoin revient.
    decalage = widgets.IntSlider(
        value=0, min=0, max=23,
        description="La journée commence à :",
        continuous_update=False,
        readout_format="d",
        layout=_LARGEUR,
        style={"description_width": "190px"},
    )

    # Le décalage est le réglage le plus facile à mal lire du panneau : il
    # change toutes les statistiques sans toucher aux deux grandeurs de cycle.
    # Son effet est donc écrit à côté du curseur et suit ses mouvements.
    effet_decalage = widgets.HTML()

    def _decrire_decalage(_=None):

        heure = decalage.value

        if heure == 0:
            fenetre = (
                "Journées de <b>minuit à minuit</b>, le découpage habituel."
            )
        else:
            fenetre = (
                f"Journées de <b>{heure:02d} h à {heure:02d} h le "
                f"lendemain</b>. Chaque ligne du tableau porte la date du "
                f"jour où la fenêtre commence."
            )

        concernees = ", ".join(
            _VARIABLES_JOURNALIERES[nom][0]
            for nom in _VARIABLES_JOURNALIERES
            if nom not in _VARIABLES_CYCLE
        )

        epargnees = ", ".join(
            _VARIABLES_JOURNALIERES[nom][0] for nom in _VARIABLES_CYCLE
        )

        if heure == 0:
            consequence = (
                f"Toutes les variables sont disponibles, "
                f"{epargnees} comprises."
            )
        else:
            consequence = (
                f"<b>Recalculées sur cette fenêtre :</b> {concernees}.<br>"
                f"<b>Indisponibles :</b> {epargnees} — elles se calculent de "
                f"minuit à minuit et seront écartées du résultat. "
                f"Remettez le curseur à 0 pour les obtenir."
            )

        effet_decalage.value = (
            "<div style='font-size:90%;color:#555;margin:-4px 0 8px 0;"
            "padding-left:6px;border-left:3px solid #ddd'>"
            f"{fenetre}<br>{consequence}"
            "</div>"
        )

    decalage.observe(_decrire_decalage, names="value")
    _decrire_decalage()

    variables = widgets.SelectMultiple(
        options=[(libelle, nom) for nom, (libelle, _, _)
                 in _VARIABLES_JOURNALIERES.items()],
        value=("median", "amplitude"),
        description="Variables :",
        rows=8,
        layout=_LARGEUR,
        style=_STYLE,
    )

    # Les définitions sont pliées par défaut : présentes pour qui en a besoin,
    # sans occuper l'écran de qui les connaît déjà.
    definitions = widgets.Accordion(
        children=[_tableau_des_definitions()],
        selected_index=None,
    )
    definitions.set_title(0, "Définition des variables et mode de calcul")

    debut_cycle = widgets.DatePicker(
        description="Zoom, début :",
        layout=_LARGEUR_COURTE,
        style=_STYLE,
    )

    fin_cycle = widgets.DatePicker(
        description="Zoom, fin :",
        layout=_LARGEUR_COURTE,
        style=_STYLE,
    )

    affichage = _selecteur_affichage(session, "indicateurs journaliers")

    bouton_calcul = widgets.Button(
        description="Calculer et tracer",
        button_style="primary",
        icon="table",
    )

    statut = widgets.HTML("")
    sortie = widgets.Output()

    def _statistiques(serie, avec_heures):
        """
        Statistiques journalières sur des fenêtres de 24 h.
        """

        resultat = serie.dataset.compute_daily_values(
            names=[serie.colonne],
            shift=decalage.value,
            return_hours=avec_heures,
        )

        return resultat[serie.colonne]

    def _cycle(serie):
        """
        Grandeurs du cycle journalier, indexées par date pour pouvoir être
        réunies avec les statistiques.
        """

        cycle = _ajouter_dephasage(
            serie.dataset.compute_daily_cycle_metrics(serie.colonne)
        )

        return cycle.set_index(pd.to_datetime(cycle["date"]))

    def _tableau_dune_serie(serie, voulues_stats, voulues_cycle):
        """
        Le tableau d'une série : statistiques et cycle réunis par la date.
        """

        morceaux = []

        if voulues_stats:
            # Les heures du minimum et du maximum demandent un parcours jour
            # par jour : on ne les calcule que si elles sont demandées.
            avec_heures = any(
                v in _VARIABLES_AVEC_HEURES for v in voulues_stats
            )

            morceaux.append(_statistiques(serie, avec_heures)[voulues_stats])

        if voulues_cycle:
            morceaux.append(_cycle(serie)[voulues_cycle])

        # axis=1 aligne sur les dates ; les deux sources partagent l'index
        # journalier dès lors qu'on est sur le jour calendaire entier.
        table = pd.concat(morceaux, axis=1)

        # On rétablit l'ordre du menu, que la concaténation ne respecte pas.
        table = table[[v for v in _VARIABLES_JOURNALIERES if v in table.columns]]

        if session.date_debut is not None or session.date_fin is not None:
            table = table.loc[session.date_debut:session.date_fin]

        return table

    def action():

        if not _verifier(session, sortie, "selection"):
            return

        choisies = list(variables.value)

        if not choisies:
            _message(
                sortie,
                "<b>Aucune variable sélectionnée.</b> Choisissez-en au moins "
                "une dans la liste, en maintenant Ctrl pour en prendre "
                "plusieurs.",
                "attention",
            )
            return

        ignorees = []

        # Le cycle journalier groupe par jour calendaire, de minuit à minuit.
        # Le réunir avec des statistiques décalées donnerait une jointure
        # bancale, avec des trous invisibles : on écarte plutôt ces variables
        # en le disant.
        voulues_cycle = [v for v in choisies if v in _VARIABLES_CYCLE]

        if voulues_cycle and decalage.value != 0:
            libelles = ", ".join(
                _VARIABLES_JOURNALIERES[v][0] for v in voulues_cycle
            )
            ignorees.append(
                f"{libelles} se calcule de minuit à minuit : remettez le "
                "décalage à 0 pour l'obtenir"
            )
            choisies = [v for v in choisies if v not in _VARIABLES_CYCLE]
            voulues_cycle = []

        voulues_stats = [v for v in choisies if v not in _VARIABLES_CYCLE]

        if not choisies:
            _message(
                sortie,
                "<b>Rien à calculer.</b><br>" + " ; ".join(ignorees) + ".",
                "attention",
            )
            return

        # -- calcul, sur toutes les séries retenues ----------------------
        retenues = session.series_selectionnees()

        refus = []
        recapitulatif = []

        for numero, serie in enumerate(retenues, start=1):

            _avancement(statut, numero, len(retenues), "Indicateurs journaliers")

            try:
                serie.indicateurs = _tableau_dune_serie(
                    serie, voulues_stats, voulues_cycle
                )

            except Exception as erreur:
                # Une série bancale ne doit pas emporter les autres : on la
                # signale et on poursuit.
                serie.indicateurs = None
                refus.append(f"{serie.cle} : {type(erreur).__name__} : {erreur}")
                continue

            recapitulatif.append({
                "Série": serie.cle,
                "Jours": len(serie.indicateurs),
                "Variables": len(serie.indicateurs.columns),
                "Début": f"{serie.indicateurs.index.min():%Y-%m-%d}"
                         if len(serie.indicateurs) else "—",
                "Fin": f"{serie.indicateurs.index.max():%Y-%m-%d}"
                       if len(serie.indicateurs) else "—",
            })

        if not recapitulatif:
            _message(
                sortie,
                "<b>Aucune série n'a pu être calculée.</b><br>"
                + "<br>".join(refus),
                "erreur",
            )
            return

        _message(
            sortie,
            f"<b>{len(recapitulatif)} série(s) calculée(s), "
            f"{len(choisies)} variable(s).</b> "
            "Seules les variables choisies sont mises au tableau, tracées et "
            "exportées."
            + ("<br>À noter : " + " ; ".join(ignorees) + "."
               if ignorees else "")
            + ("<br><b>Non calculée(s) :</b><br>" + "<br>".join(refus)
               if refus else ""),
            "ok",
        )

        with sortie:
            display(pd.DataFrame(recapitulatif).style.hide(axis="index"))

        # -- tracé, sur les seules séries demandées à l'affichage --------
        tables = {
            serie.cle: serie.indicateurs
            for serie in _series_a_afficher(session, affichage)
            if serie.indicateurs is not None
        }

        if not tables:
            _message(
                sortie,
                "Aucune série à afficher. Les résultats sont calculés et "
                "exportables ; choisissez des séries dans « Séries à "
                "afficher » pour les voir tracées.",
                "attention",
            )
            return

        with sortie:
            display(widgets.HTML(
                f"<b>Aperçu de {list(tables)[0]}</b>"
            ))
            display(list(tables.values())[0].head(10))

        # Un graphique par grandeur, une courbe par série : l'amplitude et le
        # déphasage n'ont ni la même unité ni le même ordre de grandeur, les
        # superposer rendrait les deux illisibles.
        colonnes = [
            v for v in _VARIABLES_JOURNALIERES
            if any(v in t.columns for t in tables.values())
        ]

        _tracer_par_variable(
            sortie,
            tables,
            colonnes,
            titre_prefixe=(list(tables)[0] if len(tables) == 1
                           else "Indicateurs journaliers"),
            etiquettes=_ETIQUETTES,
            start=_horodatage(debut_cycle.value),
            end=_horodatage(fin_cycle.value),
        )

    bouton_calcul.on_click(lambda _: _executer(
        bouton_calcul, statut, sortie, action, "Calcul des indicateurs…"
    ))

    return _panneau(
        "4. Indicateurs journaliers",
        "Statistiques sur des fenêtres de 24 heures, calculées pour toutes "
        "les séries retenues au panneau 2. "
        "Choisissez les variables à calculer, en maintenant Ctrl pour en "
        "prendre plusieurs. Dépliez « Définition des variables » pour savoir "
        "comment chacune est calculée. "
        "Un graphique par grandeur, une courbe par série affichée ; les deux "
        "dates ne servent qu'à zoomer : laissez-les vides pour voir toute la "
        "période.",
        [decalage, effet_decalage, variables, definitions,
         affichage, widgets.HBox([debut_cycle, fin_cycle])],
        [bouton_calcul],
        statut,
        sortie,
    )


# ---------------------------------------------------------------------------
# 5. Indicateurs écophysiologiques
# ---------------------------------------------------------------------------

# Indicateurs de la classe `dendro`, issue des travaux de Feuer et al. (2025),
# « Tree Growth, Contraction, and Recovery », Plant, Cell & Environment,
# doi:10.1111/pce.15604.
#
# Chaque entrée donne, dans l'ordre :
#   - le libellé du menu ;
#   - le mode de calcul en clair, pour le tableau de définitions du panneau ;
#   - l'unité ;
#   - si l'indicateur est produit au pas journalier, auquel cas il faut le
#     réaligner sur l'index de la série pour le mettre dans le même tableau ;
#   - s'il dépend de la fenêtre glissante.
#
# Comme pour le panneau 4, ce dictionnaire est la source unique : le menu, le
# tableau de définitions et la note sur la fenêtre en découlent tous.
_INDICATEURS_ECOPHYSIO = {
    "GRO": (
        "GRO — croissance irréversible",
        "maximum cumulé, depuis le début des mesures, du signal lissé sur "
        "24 h. Ne peut que croître : une contraction du tronc ne la fait "
        "jamais reculer, d'où « irréversible »",
        "unité du fichier",
        False,
        False,
    ),
    "TWD": (
        "TWD — déficit hydrique du tronc",
        "écart entre GRO et le signal lissé sur 24 h. Vaut zéro quand le "
        "tronc est à son maximum historique, et grandit à mesure qu'il se "
        "contracte sous l'effet de la demande en eau",
        "unité du fichier",
        False,
        False,
    ),
    "GRO_rate": (
        "Vitesse de croissance",
        "pente de GRO, estimée par un filtre de Savitzky-Golay d'ordre 1 : "
        "une droite est ajustée sur la fenêtre choisie et sa pente est "
        "ramenée au jour",
        "unité du fichier par jour",
        False,
        True,
    ),
    "TREX": (
        "TREX — durée de récupération",
        "compté sur le TWD journalier. Un jour dont le déficit dépasse celui "
        "du dernier jour de référence ajoute 1 à la valeur de ce jour-là. "
        "Retombe à zéro dès que le déficit s'annule, c'est-à-dire dès que le "
        "tronc retrouve son maximum",
        "jours",
        True,
        False,
    ),
    "omega": (
        "Ω — jours en expansion",
        "part des jours en expansion, c'est-à-dire dont la variation "
        "journalière est positive, dans une fenêtre glissante centrée",
        "fraction entre 0 et 1",
        True,
        True,
    ),
}

# Les indicateurs que la fenêtre glissante commande réellement.
_ECOPHYSIO_AVEC_FENETRE = tuple(
    nom for nom, (_, _, _, _, fenetre) in _INDICATEURS_ECOPHYSIO.items()
    if fenetre
)


def _tableau_des_indicateurs():
    """
    Tableau des indicateurs écophysiologiques et de leur mode de calcul.

    Construit depuis `_INDICATEURS_ECOPHYSIO`, pour que la documentation
    affichée ne puisse pas s'écarter de ce que le menu propose réellement.
    """

    lignes = []

    for nom, (libelle, methode, unite, _, fenetre) in (
        _INDICATEURS_ECOPHYSIO.items()
    ):

        note = (
            " <i>(dépend de la fenêtre)</i>" if fenetre else ""
        )

        lignes.append(
            "<tr style='vertical-align:top'>"
            f"<td style='padding:3px 10px 3px 0'><b>{libelle}</b></td>"
            f"<td style='padding:3px 10px 3px 0'><code>{nom}</code></td>"
            f"<td style='padding:3px 10px 3px 0'>{unite}</td>"
            f"<td style='padding:3px 0'>{methode}{note}</td>"
            "</tr>"
        )

    return widgets.HTML(
        "<div style='font-size:90%'>"
        "<table style='border-collapse:collapse'>"
        "<tr style='text-align:left;border-bottom:1px solid #ccc'>"
        "<th style='padding:3px 10px 3px 0'>Indicateur</th>"
        "<th style='padding:3px 10px 3px 0'>Colonne</th>"
        "<th style='padding:3px 10px 3px 0'>Unité</th>"
        "<th style='padding:3px 0'>Mode de calcul</th></tr>"
        + "".join(lignes)
        + "</table>"
        "<p>Le « signal lissé sur 24 h » est la moyenne glissante centrée sur "
        "un jour, qui efface le cycle jour-nuit pour ne garder que la "
        "tendance.<br>"
        "Ces indicateurs proviennent de Feuer et al. (2025), "
        "<i>Tree Growth, Contraction, and Recovery</i>, "
        "Plant, Cell &amp; Environment, doi:10.1111/pce.15604.</p>"
        "</div>"
    )


def _calculer_ecophysio(serie_choisie, noms, jours_fenetre):
    """
    Calcule les indicateurs écophysiologiques demandés, pour une série.

    Le calcul porte sur **toute** la série, pas sur la fenêtre d'analyse de
    l'étape 2 : GRO est un maximum cumulé depuis le début des mesures, et le
    tronquer donnerait un déficit hydrique faussement nul au premier jour. La
    fenêtre ne sert qu'au tracé.

    Returns
    -------
    (pandas.DataFrame, list of str)
        Le tableau des indicateurs réalignés sur l'index de la série, et la
        liste en clair des indicateurs qui n'ont pas pu être calculés.
    """

    serie = serie_choisie.dataset.get_series(serie_choisie.colonne)

    index = serie.data.index

    colonnes = {}
    refus = []

    for nom in noms:

        journalier = _INDICATEURS_ECOPHYSIO[nom][3]

        if nom == "GRO":
            valeurs = serie.GRO()

        elif nom == "TWD":
            valeurs = serie.TWD()

        elif nom == "GRO_rate":
            # La dérivée passe par un filtre de Savitzky-Golay dont la fenêtre
            # vaut points_per_day × jours. Plus longue que la série, scipy
            # s'arrête sur une erreur peu lisible : on l'annonce en clair.
            if serie.points_per_day * jours_fenetre > len(serie.data):
                jours_possibles = len(serie.data) // serie.points_per_day
                refus.append(
                    f"la vitesse de croissance demande une fenêtre de "
                    f"{jours_fenetre} jours alors que la série n'en compte "
                    f"que {jours_possibles} : réduisez la fenêtre"
                )
                continue

            valeurs = serie.GRO_rate(days_in_window=jours_fenetre)

        elif nom == "TREX":
            valeurs = serie.TREX()

        else:
            valeurs = serie.omega(days_in_window=jours_fenetre)

        # TREX et Ω sortent au pas journalier. On les reporte sur l'index de
        # la série par report de la dernière valeur connue, comme le fait
        # `dendro.df_all`, pour que tout tienne dans un seul tableau.
        if journalier:
            valeurs = valeurs.reindex(index).ffill()

        colonnes[nom] = valeurs

    return pd.DataFrame(colonnes, index=index), refus


def panneau_ecophysio(session):
    """
    Indicateurs écophysiologiques de la classe `dendro` : GRO, TWD, TREX, Ω
    et vitesse de croissance.
    """

    indicateurs = widgets.SelectMultiple(
        options=[(libelle, nom) for nom, (libelle, _, _, _, _)
                 in _INDICATEURS_ECOPHYSIO.items()],
        value=("GRO", "TWD"),
        description="Indicateurs :",
        rows=5,
        layout=_LARGEUR,
        style=_STYLE,
    )

    jours_fenetre = widgets.IntSlider(
        value=45, min=5, max=120, step=5,
        description="Fenêtre glissante (j) :",
        continuous_update=False,
        layout=_LARGEUR,
        style={"description_width": "190px"},
    )

    # La fenêtre ne commande que deux des cinq indicateurs, et pas de la même
    # manière pour les deux. Sans cette note, on croit volontiers qu'elle
    # s'applique à tous — ou qu'elle change GRO, qui n'en dépend pas du tout.
    effet_fenetre = widgets.HTML()

    def _decrire_fenetre(_=None):

        jours = jours_fenetre.value

        concernes = ", ".join(
            _INDICATEURS_ECOPHYSIO[nom][0] for nom in _ECOPHYSIO_AVEC_FENETRE
        )

        epargnes = ", ".join(
            _INDICATEURS_ECOPHYSIO[nom][0]
            for nom in _INDICATEURS_ECOPHYSIO
            if nom not in _ECOPHYSIO_AVEC_FENETRE
        )

        effet_fenetre.value = (
            "<div style='font-size:90%;color:#555;margin:-4px 0 8px 0;"
            "padding-left:6px;border-left:3px solid #ddd'>"
            f"<b>Concernés :</b> {concernes}.<br>"
            f"La vitesse est la pente d'une droite ajustée sur "
            f"{jours} jours, Ω la part de jours en expansion sur ces mêmes "
            f"{jours} jours. Une fenêtre large lisse et atténue les "
            "variations, une fenêtre étroite les fait ressortir mais suit "
            "aussi le bruit.<br>"
            f"<b>Sans effet sur :</b> {epargnes}, qui ne dépendent d'aucune "
            "fenêtre."
            "</div>"
        )

    jours_fenetre.observe(_decrire_fenetre, names="value")
    _decrire_fenetre()

    # Définitions pliées par défaut, comme au panneau 4.
    definitions = widgets.Accordion(
        children=[_tableau_des_indicateurs()],
        selected_index=None,
    )
    definitions.set_title(0, "Définition des indicateurs et mode de calcul")

    affichage = _selecteur_affichage(session, "ecophysiologie")

    bouton = widgets.Button(
        description="Calculer les indicateurs",
        button_style="primary",
        icon="leaf",
    )

    statut = widgets.HTML("")
    sortie = widgets.Output()

    def action():

        if not _verifier(session, sortie, "selection"):
            return

        choisis = list(indicateurs.value)

        if not choisis:
            _message(
                sortie,
                "<b>Aucun indicateur sélectionné.</b> Choisissez-en au moins "
                "un dans la liste, en maintenant Ctrl pour en prendre "
                "plusieurs.",
                "attention",
            )
            return

        # -- calcul, sur toutes les séries retenues ----------------------
        retenues = session.series_selectionnees()

        recapitulatif = []
        refus = []

        for numero, serie in enumerate(retenues, start=1):

            _avancement(
                statut, numero, len(retenues), "Indicateurs écophysiologiques"
            )

            try:
                table, non_calcules = _calculer_ecophysio(
                    serie, choisis, jours_fenetre.value
                )

            except Exception as erreur:
                serie.ecophysio = None
                refus.append(f"{serie.cle} : {type(erreur).__name__} : {erreur}")
                continue

            for raison in non_calcules:
                refus.append(f"{serie.cle} : {raison}")

            if not len(table.columns):
                serie.ecophysio = None
                continue

            serie.ecophysio = table

            recapitulatif.append({
                "Série": serie.cle,
                "Indicateurs": len(table.columns),
                "Points": len(table),
                "Points/jour": serie.dataset.points_per_day,
                "Pas": f"{24 / serie.dataset.points_per_day:.2f} h",
            })

        if not recapitulatif:
            _message(
                sortie,
                "<b>Aucun indicateur n'a pu être calculé.</b><br>"
                + "<br>".join(refus),
                "attention",
            )
            return

        _message(
            sortie,
            f"<b>{len(recapitulatif)} série(s) calculée(s).</b> "
            "Le pas de temps est déduit de chaque fichier."
            + ("<br>Non calculé(s) : " + " ; ".join(refus) + "."
               if refus else ""),
            "ok",
        )

        with sortie:
            display(pd.DataFrame(recapitulatif).style.hide(axis="index"))

        # -- tracé, sur les seules séries demandées à l'affichage --------
        tables = {
            serie.cle: serie.ecophysio
            for serie in _series_a_afficher(session, affichage)
            if serie.ecophysio is not None
        }

        if not tables:
            _message(
                sortie,
                "Aucune série à afficher. Les résultats sont calculés et "
                "exportables ; choisissez des séries dans « Séries à "
                "afficher » pour les voir tracées.",
                "attention",
            )
            return

        with sortie:
            display(widgets.HTML(f"<b>Aperçu de {list(tables)[0]}</b>"))
            display(list(tables.values())[0].head(10))

        colonnes = [
            nom for nom in _INDICATEURS_ECOPHYSIO
            if any(nom in t.columns for t in tables.values())
        ]

        # Le tracé, lui, se limite à la fenêtre d'analyse de l'étape 2.
        _tracer_par_variable(
            sortie,
            tables,
            colonnes,
            titre_prefixe=(list(tables)[0] if len(tables) == 1
                           else "Indicateurs écophysiologiques"),
            etiquettes=_ETIQUETTES,
            start=session.date_debut,
            end=session.date_fin,
        )

    bouton.on_click(lambda _: _executer(
        bouton, statut, sortie, action, "Calcul des indicateurs…"
    ))

    return _panneau(
        "5. Indicateurs écophysiologiques",
        "Indicateurs de croissance et de contrainte hydrique, d'après Feuer "
        "et al. (2025), calculés pour toutes les séries retenues au "
        "panneau 2. Dépliez « Définition des indicateurs » pour savoir "
        "comment chacun est calculé et dans quelle unité. "
        "Le calcul porte sur toute la série, car GRO cumule depuis le premier "
        "jour de mesure ; seul l'affichage suit la fenêtre de dates de "
        "l'étape 2.",
        [indicateurs, jours_fenetre, effet_fenetre, definitions, affichage],
        [bouton],
        statut,
        sortie,
    )


# ---------------------------------------------------------------------------
# 6. Lissage GAM
# ---------------------------------------------------------------------------

def panneau_lissage(session):
    """
    Ajustement du modèle GAM sur les médianes journalières.
    """

    auto_splines = widgets.Checkbox(
        value=True,
        description="Laisser le modèle choisir le nombre de splines",
        indent=False,
    )

    n_splines = widgets.IntSlider(
        value=25, min=5, max=300, step=5,
        description="Nombre de splines :",
        continuous_update=False,
        disabled=True,
        layout=_LARGEUR,
        style=_STYLE,
    )

    normaliser = widgets.Checkbox(
        value=True,
        description="Normaliser par le maximum (requis pour l'étape 7)",
        indent=False,
    )

    annee = widgets.Dropdown(
        options=[("Toutes les années", None)],
        value=None,
        description="Année :",
        layout=_LARGEUR_COURTE,
        style=_STYLE,
    )

    affichage = _selecteur_affichage(session, "lissage")

    actualiser = widgets.Button(
        description="Actualiser les années",
        icon="refresh",
    )

    bouton = widgets.Button(
        description="Ajuster le modèle",
        button_style="primary",
        icon="bolt",
    )

    retracer = widgets.Button(
        description="Retracer sans recalculer",
        icon="refresh",
    )

    statut = widgets.HTML("")
    sortie = widgets.Output()

    def basculer(changement):
        n_splines.disabled = changement["new"]

    auto_splines.observe(basculer, names="value")

    def remplir(_=None):
        """
        Années couvertes, toutes séries chargées confondues.
        """

        annees = set()

        for serie in session.series.values():
            try:
                annees.update(serie.annees(session.date_debut, session.date_fin))
            except Exception:
                # Une série vide sur la fenêtre n'a pas d'année à offrir ;
                # ce n'est pas une raison pour priver les autres du menu.
                continue

        annee.options = [("Toutes les années", None)] + [
            (str(a), a) for a in sorted(annees)
        ]

    def _ajuster(serie):
        """
        Ajuste le modèle sur une série et range le résultat sur elle.
        """

        medianes = serie.medianes_journalieres(
            session.date_debut, session.date_fin
        )

        if len(medianes) < 10:
            raise ValueError(
                f"seulement {len(medianes)} jour(s) disponible(s), c'est trop "
                "peu pour ajuster un modèle"
            )

        serie.serie_journaliere = medianes

        valeurs = (
            serie.dataset.normalize_daily(medianes) if normaliser.value
            else medianes
        )

        serie.serie_normalisee = valeurs
        serie.normalisee = normaliser.value

        ajustement = serie.dataset.evaluate_gcv_pygam2(
            x=valeurs.index,
            y=valeurs.values,
            n_splines=None if auto_splines.value else n_splines.value,
            year=annee.value,
        )

        serie.ajustement = ajustement

        serie.serie_ajustee = pd.Series(
            ajustement["smoothed"],
            index=pd.DatetimeIndex(ajustement["x"]),
        )

    def _tracer(serie):
        """
        Une figure par série : les médianes et leur lissage.

        Superposer plusieurs séries ici ne dirait rien — ce qu'on regarde,
        c'est l'écart entre la courbe brute et son lissage, et il faut les
        deux courbes par série pour le voir.
        """

        index = serie.serie_ajustee.index

        figure = plot_overlay(
            {
                "Médianes journalières": (
                    serie.serie_normalisee.loc[index],
                    {"linewidth": 0.9, "alpha": 0.6},
                ),
                "Lissage GAM": (serie.serie_ajustee, {"linewidth": 2}),
            },
            ylabel="Variation normalisée" if serie.normalisee else "Variation",
            title=f"{serie.cle} — lissage GAM",
            figsize=(15, 5),
        )

        _afficher_figure(sortie, figure)

    def _afficher():
        """
        Trace les séries demandées, depuis les ajustements déjà calculés.
        """

        a_tracer = [
            serie for serie in _series_a_afficher(session, affichage)
            if serie.ajustement is not None
        ]

        if not a_tracer:
            _message(
                sortie,
                "Aucune série ajustée à afficher. Choisissez des séries dans "
                "« Séries à afficher », ou ajustez d'abord le modèle.",
                "attention",
            )
            return

        for serie in a_tracer:
            _tracer(serie)

    def _qualite(series):
        """
        Une ligne par série : de quoi comparer les ajustements d'un coup d'œil.
        """

        return pd.DataFrame([
            {
                "Série": serie.cle,
                "Jours ajustés": len(serie.serie_ajustee),
                "Lambda": f"{np.ravel(serie.ajustement['lambda'])[0]:.4g}",
                "GCV": f"{serie.ajustement['GCV']:.4g}",
                "Degrés de liberté": f"{serie.ajustement['EffectiveDF']:.2f}",
                "RMSE": f"{serie.ajustement['RMSE']:.4g}",
                "Normalisée": "oui" if serie.normalisee else "non",
            }
            for serie in series
        ])

    def action_ajuster():

        if not _verifier(session, sortie, "selection"):
            return

        retenues = session.series_selectionnees()

        if len(retenues) > 3:
            _message(
                sortie,
                f"<b>{len(retenues)} séries à ajuster.</b> Comptez quelques "
                "secondes chacune ; l'avancement s'affiche à droite du "
                "bouton. Une fois les modèles ajustés, « Retracer sans "
                "recalculer » change les séries montrées sans refaire ce "
                "travail.",
                "info",
            )

        faits = []
        refus = []

        for numero, serie in enumerate(retenues, start=1):

            _avancement(statut, numero, len(retenues), "Lissage GAM")

            try:
                _ajuster(serie)
                faits.append(serie)

            except Exception as erreur:
                serie.ajustement = None
                refus.append(f"{serie.cle} : {erreur}")

        if not faits:
            _message(
                sortie,
                "<b>Aucun modèle n'a pu être ajusté.</b><br>"
                + "<br>".join(refus),
                "attention",
            )
            return

        _message(
            sortie,
            f"<b>{len(faits)} modèle(s) ajusté(s).</b>"
            + ("<br>Non ajusté(s) : " + " ; ".join(refus) + "."
               if refus else ""),
            "ok",
        )

        with sortie:
            display(_qualite(faits).style.hide(axis="index"))

        _afficher()

    def action_retracer():

        if not _verifier(session, sortie, "lissage"):
            return

        _afficher()

    actualiser.on_click(remplir)

    session.ecouter_series("annees lissage", remplir)

    bouton.on_click(lambda _: _executer(
        bouton, statut, sortie, action_ajuster, "Ajustement du modèle GAM…"
    ))

    retracer.on_click(lambda _: _executer(
        retracer, statut, sortie, action_retracer, "Tracé…"
    ))

    remplir()

    return _panneau(
        "6. Lissage GAM",
        "Le modèle est ajusté sur les médianes journalières de chaque série "
        "retenue au panneau 2. C'est l'étape la plus lente : quelques "
        "secondes par série. « Retracer sans recalculer » permet ensuite de "
        "changer les séries montrées sans repayer ce calcul. "
        "Laissez la normalisation cochée si vous voulez les dates de "
        "croissance.",
        [auto_splines, n_splines, normaliser,
         widgets.HBox([annee, actualiser]), affichage],
        [bouton, retracer],
        statut,
        sortie,
    )


# ---------------------------------------------------------------------------
# 7. Taux de croissance et dates
# ---------------------------------------------------------------------------

def panneau_croissance(session):
    """
    Dérivée du GAM, dates de début et de fin de croissance.
    """

    seuil_debut = widgets.FloatLogSlider(
        value=0.005, base=10, min=-4, max=-1, step=0.05,
        description="Seuil de début :",
        continuous_update=False,
        readout_format=".4f",
        layout=_LARGEUR,
        style=_STYLE,
    )

    seuil_fin = widgets.FloatSlider(
        value=0.95, min=0.5, max=1.0, step=0.01,
        description="Seuil de fin :",
        continuous_update=False,
        readout_format=".2f",
        layout=_LARGEUR,
        style=_STYLE,
    )

    jour_min = widgets.IntSlider(
        value=80, min=1, max=365,
        description="Jour minimal :",
        continuous_update=False,
        layout=_LARGEUR,
        style=_STYLE,
    )

    marge = widgets.IntSlider(
        value=0, min=0, max=60,
        description="Marge de bord (j) :",
        continuous_update=False,
        layout=_LARGEUR,
        style=_STYLE,
    )

    manuel = widgets.Checkbox(
        value=False,
        description="Saisir les dates à la main",
        indent=False,
    )

    debut_manuel = widgets.DatePicker(
        description="Début :",
        disabled=True,
        layout=_LARGEUR_COURTE,
        style=_STYLE,
    )

    fin_manuel = widgets.DatePicker(
        description="Fin :",
        disabled=True,
        layout=_LARGEUR_COURTE,
        style=_STYLE,
    )

    affichage = _selecteur_affichage(session, "croissance")

    bouton = widgets.Button(
        description="Calculer les dates",
        button_style="primary",
        icon="calendar",
    )

    retracer = widgets.Button(
        description="Retracer sans recalculer",
        icon="refresh",
    )

    statut = widgets.HTML("")
    sortie = widgets.Output()

    def basculer(changement):
        debut_manuel.disabled = not changement["new"]
        fin_manuel.disabled = not changement["new"]

    manuel.observe(basculer, names="value")

    def _en_date(an, jour):
        """
        Le jour de l'année, en date lisible.
        """

        if jour is None:
            return "non détecté"

        return (
            pd.Timestamp(f"{an}-01-01") + pd.Timedelta(days=int(jour) - 1)
        ).strftime("%Y-%m-%d")

    def _dates_dune_serie(serie):
        """
        Dates de début et de fin de croissance d'une série, depuis son
        ajustement GAM. Range le résultat sur la série.
        """

        ajustement = serie.ajustement

        index = pd.DatetimeIndex(ajustement["x"])
        lisse = ajustement["smoothed"]

        valeurs = pd.Series(lisse, index=index)

        annees = sorted(index.year.unique())

        if manuel.value:

            if debut_manuel.value is None or fin_manuel.value is None:
                raise ValueError(
                    "saisie manuelle cochée, mais les deux dates ne sont pas "
                    "renseignées"
                )

            an = pd.Timestamp(debut_manuel.value).year

            dates = {an: {
                "start": pd.Timestamp(debut_manuel.value).dayofyear,
                "stop": pd.Timestamp(fin_manuel.value).dayofyear,
            }}

        else:

            dates = serie.dataset.get_growth_start_stop_pygam(
                daily_data=valeurs,
                y_pred=lisse,
                years=annees,
                start_threshold=seuil_debut.value,
                stop_threshold=seuil_fin.value,
                DOY_start_min=jour_min.value,
                edge_margin_days=marge.value,
            )

        serie.dates_croissance = dates

        serie.resume_croissance = serie.dataset.growth_rate_summary_pygam(
            daily_data=valeurs,
            y_pred=lisse,
            years=annees,
        )

    def _signaler_bord(serie):
        """
        Prévient quand le début détecté tombe sur le premier jour analysé.

        Dans ce cas la valeur n'est pas une détection : c'est le bord de la
        fenêtre. Le cas se produit dès que la série a été tronquée après le
        vrai départ de croissance.
        """

        premier_jour = pd.DatetimeIndex(serie.ajustement["x"]).min()

        for an, bornes in serie.dates_croissance.items():

            if bornes["start"] is None:
                continue

            date_debut = (
                pd.Timestamp(f"{an}-01-01")
                + pd.Timedelta(days=int(bornes["start"]) - 1)
            )

            if (date_debut - premier_jour).days > 1:
                continue

            _message(
                sortie,
                f"<b>Attention, {serie.cle}.</b> Le début de croissance "
                f"détecté pour {an} tombe sur le premier jour analysé "
                f"({date_debut:%Y-%m-%d}). Ce n'est pas une détection, c'est "
                "le bord de la fenêtre : la croissance avait déjà commencé "
                "avant. Élargissez la fenêtre au panneau 2 plutôt que "
                "d'augmenter la marge de bord, qui ne ferait que décaler "
                "la réponse d'autant.",
                "attention",
            )

    def _tracer(serie):
        """
        Les deux figures d'une série : la dérivée, puis le lissage marqué des
        dates détectées.
        """

        index = pd.DatetimeIndex(serie.ajustement["x"])
        lisse = serie.ajustement["smoothed"]

        valeurs = pd.Series(lisse, index=index)

        # -- courbe du taux de croissance -------------------------------
        figure = serie.dataset.plot_rate_curve(
            pd.Series(np.gradient(lisse), index=index),
            ylabel="Taux de croissance par jour",
            title=f"{serie.cle} — dérivée du lissage GAM",
        )

        figure.axes[0].axhline(0, color="grey", linewidth=0.8)

        _afficher_figure(sortie, figure)

        # -- graphe de synthèse ------------------------------------------
        figure, axe = plt.subplots(figsize=(15, 5))

        axe.plot(valeurs.index, valeurs.values, linewidth=1.4,
                 label="Lissage GAM")

        premier = True

        for an, bornes in serie.dates_croissance.items():

            if bornes["start"] is not None:
                axe.axvline(
                    pd.Timestamp(f"{an}-01-01")
                    + pd.Timedelta(days=int(bornes["start"]) - 1),
                    color="#22C55E", linestyle="--", linewidth=1.4,
                    label="Début de croissance" if premier else None,
                )

            if bornes["stop"] is not None:
                axe.axvline(
                    pd.Timestamp(f"{an}-01-01")
                    + pd.Timedelta(days=int(bornes["stop"]) - 1),
                    color="#DC2626", linestyle="--", linewidth=1.4,
                    label="Fin de croissance" if premier else None,
                )

            premier = False

        axe.set_xlabel("Date")
        axe.set_ylabel(
            "Variation normalisée" if serie.normalisee else "Variation"
        )
        axe.set_title(f"{serie.cle} — dates de croissance")
        axe.legend()
        axe.grid(True, alpha=0.3)
        figure.tight_layout()

        _afficher_figure(sortie, figure)

        _signaler_bord(serie)

    def _afficher():
        """
        Trace les séries demandées, depuis les dates déjà calculées.
        """

        a_tracer = [
            serie for serie in _series_a_afficher(session, affichage)
            if serie.dates_croissance is not None
        ]

        if not a_tracer:
            _message(
                sortie,
                "Aucune série à afficher. Choisissez des séries dans "
                "« Séries à afficher », ou calculez d'abord les dates.",
                "attention",
            )
            return

        for serie in a_tracer:
            _tracer(serie)

    def action_calculer():

        if not _verifier(session, sortie, "lissage"):
            return

        retenues = [
            serie for serie in session.series_selectionnees()
            if serie.ajustement is not None
        ]

        # Le seuil de fin compare la courbe à une fraction de 1 : cela n'a de
        # sens que sur une série divisée par son maximum.
        non_normalisees = [s.cle for s in retenues if not s.normalisee]

        if non_normalisees and not manuel.value:
            _message(
                sortie,
                "Le lissage n'a pas été normalisé pour "
                f"{', '.join(non_normalisees)}. Le seuil de fin compare la "
                "courbe à une fraction de 1, il n'a donc pas de sens ici. "
                "Recochez la normalisation au panneau 6.",
                "attention",
            )

        lignes = []
        refus = []

        for numero, serie in enumerate(retenues, start=1):

            _avancement(statut, numero, len(retenues), "Dates de croissance")

            try:
                _dates_dune_serie(serie)

            except Exception as erreur:
                serie.dates_croissance = None
                refus.append(f"{serie.cle} : {erreur}")
                continue

            for an, bornes in serie.dates_croissance.items():
                lignes.append({
                    "Série": serie.cle,
                    "Année": an,
                    "Début": _en_date(an, bornes["start"]),
                    "Jour de début": bornes["start"],
                    "Fin": _en_date(an, bornes["stop"]),
                    "Jour de fin": bornes["stop"],
                })

        if not lignes:
            _message(
                sortie,
                "<b>Aucune date n'a pu être calculée.</b><br>"
                + "<br>".join(refus),
                "attention",
            )
            return

        _message(
            sortie,
            f"<b>Dates calculées pour {len(set(l['Série'] for l in lignes))} "
            "série(s).</b>"
            + ("<br>Non calculée(s) : " + " ; ".join(refus) + "."
               if refus else ""),
            "ok",
        )

        # Un seul tableau, série par série et année par année : c'est le
        # résultat que l'équipe compare entre arbres.
        with sortie:
            display(pd.DataFrame(lignes).style.hide(axis="index"))

            for serie in retenues:
                if serie.resume_croissance is not None:
                    display(widgets.HTML(
                        f"<b>{serie.cle}</b> — taux de croissance"
                    ))
                    display(serie.resume_croissance.style.hide(axis="index"))

        _afficher()

    def action_retracer():

        if not _verifier(session, sortie, "lissage"):
            return

        _afficher()

    bouton.on_click(lambda _: _executer(
        bouton, statut, sortie, action_calculer, "Calcul des dates…"
    ))

    retracer.on_click(lambda _: _executer(
        retracer, statut, sortie, action_retracer, "Tracé…"
    ))

    return _panneau(
        "7. Taux de croissance et dates",
        "La dérivée du lissage donne le taux de croissance. "
        "Les seuils déterminent le début et la fin de la saison. "
        "Le calcul porte sur toutes les séries ajustées au panneau 6 ; les "
        "dates sont réunies dans un seul tableau, une ligne par série et par "
        "année. "
        "La saisie manuelle, si elle est cochée, s'applique à toutes les "
        "séries retenues.",
        [seuil_debut, seuil_fin, jour_min, marge,
         manuel, widgets.HBox([debut_manuel, fin_manuel]), affichage],
        [bouton, retracer],
        statut,
        sortie,
    )


# ---------------------------------------------------------------------------
# 8. Export
# ---------------------------------------------------------------------------

def panneau_export(session):
    """
    Écriture des résultats sur disque.
    """

    dossier = widgets.Text(
        value="./resultats",
        description="Dossier :",
        layout=_LARGEUR,
        style=_STYLE,
    )

    serie_nettoyee = widgets.Checkbox(
        value=True, description="Série nettoyée", indent=False,
    )

    indicateurs = widgets.Checkbox(
        value=True, description="Indicateurs journaliers", indent=False,
    )

    ecophysio = widgets.Checkbox(
        value=False,
        description="Indicateurs écophysiologiques (GRO, TWD, TREX, Ω)",
        indent=False,
    )

    dates = widgets.Checkbox(
        value=True, description="Dates de croissance", indent=False,
    )

    bouton = widgets.Button(
        description="Exporter",
        button_style="primary",
        icon="download",
    )

    statut = widgets.HTML("")
    sortie = widgets.Output()

    def _exporter_une_serie(serie, cible):
        """
        Écrit les fichiers demandés pour une série, et dit ce qui manquait.

        Returns
        -------
        (list of Path, list of str)
            Les fichiers écrits, et les raisons des exports non faits.
        """

        base = Path(serie.chemin).stem
        colonne = serie.colonne.replace("/", "_")

        ecrits = []
        manques = []

        if serie_nettoyee.value:
            # Chaque série est exportée seule, sous son propre nom : c'est
            # elle, et elle seule, qui a reçu son nettoyage.
            chemin = cible / f"{base}_{colonne}_serie_nettoyee.csv"
            serie.dataset.data[[serie.colonne]].to_csv(chemin, sep=";")
            ecrits.append(chemin)

        if indicateurs.value:
            if serie.indicateurs is None:
                manques.append("indicateurs journaliers non calculés")
            else:
                chemin = cible / f"{base}_{colonne}_indicateurs_journaliers.csv"
                serie.indicateurs.to_csv(chemin, sep=";")
                ecrits.append(chemin)

        if ecophysio.value:
            if serie.ecophysio is None:
                manques.append("indicateurs écophysiologiques non calculés")
            else:
                chemin = cible / f"{base}_{colonne}_ecophysiologie.csv"
                serie.ecophysio.to_csv(chemin, sep=";")
                ecrits.append(chemin)

        if dates.value:
            if serie.dates_croissance is None:
                manques.append("dates de croissance non calculées")
            else:
                # multiyear=True attend un dictionnaire imbriqué par capteur,
                # dict[annee][capteur]. La branche GAM produit dict[annee],
                # qui correspond à la forme simple : l'année y tient le rôle
                # de la première colonne (renommée « year »). Le nom du
                # fichier suit le modèle des autres exports (base + capteur).
                nom = f"{base}_{colonne}_growth_onset_cessation.csv"
                serie.dataset.export_growth_dates(
                    serie.dates_croissance,
                    str(cible),
                    multiyear=False,
                    file_name=nom,
                )
                ecrits.append(cible / nom)

                # if serie.resume_croissance is not None:
                #     chemin = cible / f"{base}_{colonne}_taux_maximal.csv"
                #     serie.resume_croissance.to_csv(
                #         chemin, sep=";", index=False
                #     )
                #     ecrits.append(chemin)

        return ecrits, manques

    def action():

        if not _verifier(session, sortie, "selection"):
            return

        cible = Path(dossier.value).expanduser()
        cible.mkdir(parents=True, exist_ok=True)

        ecrits = []
        manques = []

        for serie in session.series_selectionnees():

            fichiers, raisons = _exporter_une_serie(serie, cible)

            ecrits.extend(fichiers)

            manques.extend(f"{serie.cle} : {raison}" for raison in raisons)

        if manques:
            _message(
                sortie,
                "<b>Non exporté :</b><br>" + "<br>".join(manques),
                "attention",
            )

        if not ecrits:
            _message(sortie, "Rien à exporter.", "attention")
            return

        _message(
            sortie,
            f"<b>Export terminé : {len(ecrits)} fichier(s).</b><br>"
            + "<br>".join(str(c) for c in ecrits),
            "ok",
        )

    bouton.on_click(lambda _: _executer(
        bouton, statut, sortie, action, "Écriture des fichiers…"
    ))

    return _panneau(
        "8. Export",
        "Les fichiers sont écrits au format CSV, séparateur point-virgule, "
        "<b>un jeu de fichiers par série retenue</b> au panneau 2. Le nom de "
        "chaque fichier porte celui du fichier d'origine et celui du capteur.",
        [dossier, serie_nettoyee, indicateurs, ecophysio, dates],
        [bouton],
        statut,
        sortie,
    )


# ---------------------------------------------------------------------------
# Point d'entrée du notebook
# ---------------------------------------------------------------------------

def etat_du_rendu():
    """
    Message sur l'état du rendu graphique.

    Des figures muettes, sans barre d'outils, ne disent pas pourquoi elles le
    sont : paquet absent, rendu déjà fixé par une cellule antérieure, noyau
    démarré avant l'installation. Ce message tranche entre ces cas, et évite
    de chercher du côté du navigateur quand la cause est côté Python.
    """

    if _INTERACTIF:
        return widgets.HTML(
            "<div style='font-size:90%;color:#15803d'>"
            "Graphiques interactifs actifs. Chaque graphique a une barre "
            "d'outils : loupe pour zoomer, croix fléchée pour se déplacer, "
            "maison pour revenir à la vue d'ensemble."
            "</div>"
        )

    return widgets.HTML(
        "<div style='font-size:90%;color:#b45309;border-left:3px solid "
        "#f59e0b;padding-left:8px'>"
        "<b>Graphiques en images fixes, sans zoom ni déplacement.</b><br>"
        f"Cause : {_RAISON_RENDU_FIXE}.<br>"
        "Pour y remédier : installez <code>ipympl</code> dans "
        "l'environnement du noyau "
        "(<code>python -m pip install ipympl</code>), relancez le serveur "
        "<code>jupyter lab</code> — les extensions ne sont découvertes qu'au "
        "démarrage —, puis <i>Restart Kernel and Run All Cells</i>."
        "</div>"
    )


def demarrer(dossiers_donnees=None):
    """
    Crée la session partagée par tous les panneaux.

    Affiche au passage l'état du rendu graphique : c'est la première cellule
    du notebook, donc l'endroit où l'utilisatrice peut le voir avant d'avoir
    tracé quoi que ce soit.
    """

    if _dans_notebook():
        display(etat_du_rendu())

    return Session(dossiers_donnees=dossiers_donnees)
