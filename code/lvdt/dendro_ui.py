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

class Session:
    """
    État partagé entre les panneaux.

    Un seul objet `Session` circule dans tout le notebook. Chaque panneau y
    lit ce que les précédents ont produit et y dépose ses propres résultats.
    """

    def __init__(self, dossiers_donnees=None):

        self.dossiers_donnees = dossiers_donnees

        # Étape 1
        self.chemin = None
        self.dataset = None

        # Étape 2
        self.colonne = None
        self.date_debut = None
        self.date_fin = None

        # Étape 4 : un seul tableau, statistiques et cycle réunis
        self.indicateurs = None

        # Étape 5
        self.ecophysio = None

        # Étape 5
        self.serie_journaliere = None
        self.serie_normalisee = None
        self.normalisee = False
        self.ajustement = None

        # Étape 6
        self.dates_croissance = None
        self.resume_croissance = None

        # Écouteurs à exécuter à chaque chargement de fichier : le panneau 2
        # y actualise sa liste de capteurs.
        self._ecouteurs_nouveau_fichier = {}

    # -- accès pratiques ----------------------------------------------------

    def serie_fenetre(self):
        """
        Série du capteur choisi, restreinte à la fenêtre d'analyse.
        """

        serie = self.dataset.data[self.colonne]

        return serie.loc[self.date_debut:self.date_fin]

    def medianes_journalieres(self):
        """
        Médianes journalières du capteur choisi sur la fenêtre d'analyse.
        """

        return self.serie_fenetre().resample("D").median().dropna()

    def annees(self):

        serie = self.medianes_journalieres()

        return sorted(serie.index.year.unique())

    # -- notifications ------------------------------------------------------

    def ecouter_nouveau_fichier(self, cle, callback):
        """
        Exécute une action à chaque chargement de fichier.

        La clé identifie le panneau : relancer la cellule du panneau remplace
        l'écouteur plutôt que d'en accumuler un sur ses anciens widgets.
        """

        self._ecouteurs_nouveau_fichier[cle] = callback

    def notifier_nouveau_fichier(self):
        """
        Annonce qu'un fichier vient d'être chargé.
        """

        for callback in list(self._ecouteurs_nouveau_fichier.values()):
            callback()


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
        "fichier": (
            session.dataset is None,
            "Chargez d'abord un fichier, dans le panneau « Fichier ».",
        ),
        "capteur": (
            session.colonne is None,
            "Choisissez d'abord un capteur, dans le panneau « Capteur et période ».",
        ),
        "lissage": (
            session.ajustement is None,
            "Ajustez d'abord le modèle GAM, dans le panneau « Lissage ».",
        ),
    }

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


def panneau_fichier(session):
    """
    Choix et chargement du fichier de mesures.
    """

    dossiers = session.dossiers_donnees or _dossiers_par_defaut()

    fichiers = _fichiers_disponibles(dossiers)

    options = [
        (f"{c.parent.name} / {c.name}", str(c)) for c in fichiers
    ]

    liste = widgets.Dropdown(
        options=options or [("Aucun fichier trouvé", "")],
        description="Fichier :",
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
        "les décale d'autant, sans message d'erreur."
        "</div>"
    )

    bouton = widgets.Button(
        description="Charger le fichier",
        button_style="primary",
        icon="folder-open",
    )

    statut = widgets.HTML("")
    sortie = widgets.Output()

    def action():

        chemin = autre.value.strip() or liste.value

        if not chemin:
            _message(sortie, "Aucun fichier sélectionné.", "attention")
            return

        if not Path(chemin).exists():
            _message(sortie, f"Fichier introuvable : {chemin}", "erreur")
            return

        brut = DendroDataset.load(chemin)

        # `load` applique son unité par défaut. On reconstruit donc l'objet,
        # mais sur le DataFrame brut, avant conversion : reconstruire sur
        # `brut.data` appliquerait la conversion de `load` puis celle
        # choisie ici, soit deux conversions en une.
        dataset = DendroDataset(
            brut.raw_data,
            units=unites.value,
            metric=grandeur.value,
            # 0 laisse `DendroDataset.__init__` déduire le pas du fichier.
            points_per_day=points.value if points.value > 0 else None,
        )

        session.chemin = chemin
        session.dataset = dataset
        session.colonne = None

        # Les panneaux en aval apprennent l'arrivée du fichier : le panneau 2
        # actualise alors sa liste de capteurs.
        session.notifier_nouveau_fichier()

        donnees = dataset.data

        pas = donnees.index.to_series().diff().median()

        resume = pd.DataFrame({
            "Information": [
                "Fichier",
                "Lignes",
                "Première mesure",
                "Dernière mesure",
                "Pas de temps médian",
                "Colonnes",
            ],
            "Valeur": [
                Path(chemin).name,
                f"{len(donnees):,}".replace(",", " "),
                f"{donnees.index.min():%Y-%m-%d %H:%M}",
                f"{donnees.index.max():%Y-%m-%d %H:%M}",
                str(pas),
                str(len(donnees.columns)),
            ],
        })

        _message(sortie, "<b>Fichier chargé.</b>", "ok")

        with sortie:
            display(resume.style.hide(axis="index"))
            display(widgets.HTML(
                "<b>Colonnes disponibles :</b><br>"
                + "<br>".join(str(c) for c in donnees.columns)
            ))

    bouton.on_click(lambda _: _executer(
        bouton, statut, sortie, action, "Lecture du fichier…"
    ))

    return _panneau(
        "1. Fichier",
        "Choisissez le fichier de mesures, puis cliquez sur « Charger ».",
        [liste, autre, widgets.HBox([unites, grandeur, points]),
         note_points],
        [bouton],
        statut,
        sortie,
    )


# ---------------------------------------------------------------------------
# 2. Capteur et période
# ---------------------------------------------------------------------------

def panneau_capteur(session):
    """
    Choix du capteur et de la fenêtre d'analyse.
    """

    capteur = widgets.Dropdown(
        options=[],
        description="Capteur :",
        layout=_LARGEUR,
        style=_STYLE,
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
        description="Voir la série",
        button_style="primary",
        icon="line-chart",
    )

    statut = widgets.HTML("")
    sortie = widgets.Output()

    def remplir(_=None):

        if session.dataset is None:
            capteur.options = []
            return

        colonnes = list(session.dataset.data.columns)

        capteur.options = colonnes

        # Sélectionne le premier capteur quand aucun ne l'est encore.
        #
        # Remplir `options` ne suffit pas : depuis ipywidgets 8.1,
        # `_propagate_options` sort sans rien faire quand `index` vaut None
        # (« we don't want to force a selection if the options list
        # changed », widget_selection.py). Le menu du panneau est construit
        # vide, donc avec index None, et le restait après le chargement : le
        # navigateur affichait pourtant le premier capteur, le premier bouton
        # cliqué répondait « Aucun capteur sélectionné », et il fallait
        # toucher le menu pour que l'outil démarre.
        if capteur.index is None and colonnes:
            capteur.index = 0

        # Pré-remplit la fenêtre avec l'étendue réelle des mesures.
        index = session.dataset.data.index

        if debut.value is None:
            debut.value = index.min().date()

        if fin.value is None:
            fin.value = index.max().date()

    def action():

        if not _verifier(session, sortie, "fichier"):
            return

        if not capteur.value:
            _message(sortie, "Aucun capteur sélectionné.", "attention")
            return

        session.colonne = capteur.value
        session.date_debut = pd.Timestamp(debut.value) if debut.value else None
        session.date_fin = pd.Timestamp(fin.value) if fin.value else None

        serie = session.serie_fenetre().dropna()

        if serie.empty:
            _message(
                sortie,
                "La fenêtre choisie ne contient aucune mesure.",
                "attention",
            )
            return

        figure = session.dataset.plot_overlay(
            {session.colonne: (serie, {"linewidth": 0.8})},
            title=f"{session.colonne} — série sur la fenêtre choisie",
            figsize=(15, 5),
        )

        _afficher_figure(sortie, figure)

        _message(
            sortie,
            f"{len(serie):,} mesures".replace(",", " ")
            + f", du {serie.index.min():%Y-%m-%d} au {serie.index.max():%Y-%m-%d}.",
            "ok",
        )

    def surveiller_fenetre(_=None):
        """
        Prévient si la fenêtre coupe le début de la série.

        Tronquer avant d'ajuster le GAM déplace le début de croissance
        détecté sur le premier jour de la fenêtre. Le panneau 7 le
        redétectera, mais autant le signaler ici.
        """

        if session.dataset is None or debut.value is None:
            avertissement.value = ""
            return

        premier = session.dataset.data.index.min().date()

        if debut.value > premier:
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

    def nouveau_fichier(_=None):
        """
        Un nouveau fichier vient d'être chargé : on actualise la liste des
        capteurs et on remet la fenêtre à l'étendue réelle des mesures, la
        précédente ne correspondant plus au fichier.
        """

        if session.dataset is None:
            remplir()
            return

        index = session.dataset.data.index

        debut.value = index.min().date()
        fin.value = index.max().date()

        remplir()

    actualiser.on_click(remplir)
    debut.observe(surveiller_fenetre, names="value")
    session.ecouter_nouveau_fichier("capteurs", nouveau_fichier)

    bouton.on_click(lambda _: _executer(
        bouton, statut, sortie, action, "Tracé…"
    ))

    remplir()

    return _panneau(
        "2. Capteur et période",
        "Choisissez le capteur à étudier et la fenêtre de dates. "
        "Si la liste est vide, cliquez sur « Actualiser la liste ».",
        [capteur, widgets.HBox([debut, fin]), avertissement],
        [actualiser, bouton],
        statut,
        sortie,
    )


# ---------------------------------------------------------------------------
# 3. Nettoyage
# ---------------------------------------------------------------------------

def panneau_nettoyage(session):
    """
    Détection et correction des sauts d'aiguille.
    """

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
        # Les garder en session ferait exporter des résultats qui ne
        # correspondent plus aux données affichées.
        session.indicateurs = None
        session.ecophysio = None
        session.ajustement = None
        session.dates_croissance = None

        figure = session.dataset.plot_overlay(
            {
                "Avant nettoyage": (avant, {"linewidth": 0.7, "alpha": 0.6}),
                "Après nettoyage": (apres, {"linewidth": 0.9}),
            },
            start=session.date_debut,
            end=session.date_fin,
            ylabel="Variation",
            title=f"{session.colonne} — effet du nettoyage",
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

        if not _verifier(session, sortie, "fichier"):
            return

        session.dataset.reset()

        session.indicateurs = None
        session.ecophysio = None
        session.ajustement = None
        session.dates_croissance = None

        _message(
            sortie,
            "Série remise à son état initial. "
            "Les étapes suivantes sont à relancer.",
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
        "« Détecter » montre les sauts d'aiguille sans rien changer, avec les "
        "seuils réglés ici. « Nettoyer » corrige exactement ces mêmes sauts. "
        "« Annuler » revient aux données d'origine. "
        "Un saut doit franchir le seuil en un seul pas de temps : les seuils "
        "portent sur l'écart entre deux points successifs et dépendent donc "
        "du pas d'acquisition du fichier.",
        [seuil_transitoire, seuil_permanent,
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

    bouton_calcul = widgets.Button(
        description="Calculer et tracer",
        button_style="primary",
        icon="table",
    )

    statut = widgets.HTML("")
    sortie = widgets.Output()

    def _statistiques(nom, avec_heures):
        """
        Statistiques journalières sur des fenêtres de 24 h.
        """

        resultat = session.dataset.compute_daily_values(
            names=[nom],
            shift=decalage.value,
            return_hours=avec_heures,
        )

        return resultat[nom]

    def _cycle(nom):
        """
        Grandeurs du cycle journalier, indexées par date pour pouvoir être
        réunies avec les statistiques.
        """

        cycle = _ajouter_dephasage(
            session.dataset.compute_daily_cycle_metrics(nom)
        )

        return cycle.set_index(pd.to_datetime(cycle["date"]))

    def action():

        if not _verifier(session, sortie, "capteur"):
            return

        nom = session.colonne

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

        morceaux = []

        if voulues_stats:
            # Les heures du minimum et du maximum demandent un parcours jour
            # par jour : on ne les calcule que si elles sont demandées.
            avec_heures = any(
                v in _VARIABLES_AVEC_HEURES for v in voulues_stats
            )

            table_stats = _statistiques(nom, avec_heures)
            morceaux.append(table_stats[voulues_stats])

        if voulues_cycle:
            morceaux.append(_cycle(nom)[voulues_cycle])

        if not morceaux:
            _message(
                sortie,
                "<b>Rien à calculer.</b><br>" + " ; ".join(ignorees) + ".",
                "attention",
            )
            return

        # axis=1 aligne sur les dates ; les deux sources partagent l'index
        # journalier dès lors qu'on est sur le jour calendaire entier.
        table = pd.concat(morceaux, axis=1)

        # On rétablit l'ordre du menu, que la concaténation ne respecte pas.
        table = table[[v for v in _VARIABLES_JOURNALIERES if v in table.columns]]

        if session.date_debut is not None or session.date_fin is not None:
            table = table.loc[session.date_debut:session.date_fin]

        session.indicateurs = table

        _message(
            sortie,
            f"<b>{len(table)} jours calculés, "
            f"{len(table.columns)} variable(s).</b> "
            "Seules les variables choisies sont mises au tableau, tracées et "
            "exportées."
            + ("<br>À noter : " + " ; ".join(ignorees) + "."
               if ignorees else ""),
            "ok",
        )

        with sortie:
            display(table.head(10))

        # Un graphique par grandeur : l'amplitude et le déphasage n'ont ni la
        # même unité ni le même ordre de grandeur, les superposer rend les
        # deux illisibles.
        _tracer_par_variable(
            sortie,
            {nom: table},
            list(table.columns),
            titre_prefixe=nom,
            etiquettes=_ETIQUETTES,
            start=_horodatage(debut_cycle.value),
            end=_horodatage(fin_cycle.value),
        )

    bouton_calcul.on_click(lambda _: _executer(
        bouton_calcul, statut, sortie, action, "Calcul des indicateurs…"
    ))

    return _panneau(
        "4. Indicateurs journaliers",
        "Statistiques sur des fenêtres de 24 heures. "
        "Choisissez les variables à calculer, en maintenant Ctrl pour en "
        "prendre plusieurs. Dépliez « Définition des variables » pour savoir "
        "comment chacune est calculée. "
        "Un graphique par grandeur, et les deux dates ne servent qu'à "
        "zoomer : laissez-les vides pour voir toute la période.",
        [decalage, effet_decalage, variables, definitions,
         widgets.HBox([debut_cycle, fin_cycle])],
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


def _calculer_ecophysio(session, noms, jours_fenetre):
    """
    Calcule les indicateurs écophysiologiques demandés.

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

    serie = session.dataset.get_series(session.colonne)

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

    bouton = widgets.Button(
        description="Calculer les indicateurs",
        button_style="primary",
        icon="leaf",
    )

    statut = widgets.HTML("")
    sortie = widgets.Output()

    def action():

        if not _verifier(session, sortie, "capteur"):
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

        table, refus = _calculer_ecophysio(
            session, choisis, jours_fenetre.value
        )

        if not len(table.columns):
            _message(
                sortie,
                "<b>Aucun indicateur n'a pu être calculé.</b><br>"
                + "<br>".join(refus),
                "attention",
            )
            return

        session.ecophysio = table

        message = (
            f"<b>{len(table.columns)} indicateur(s) calculé(s)</b> sur "
            f"{len(table)} points, au pas de "
            f"{24 / session.dataset.points_per_day:.2f} h "
            f"({session.dataset.points_per_day} points par jour, déduits du "
            "fichier)."
        )

        if refus:
            message += "<br>Non calculé(s) : " + " ; ".join(refus) + "."

        _message(sortie, message, "ok")

        with sortie:
            display(table.head(10))

        # Le tracé, lui, se limite à la fenêtre d'analyse de l'étape 2.
        _tracer_par_variable(
            sortie,
            {session.colonne: table},
            list(table.columns),
            titre_prefixe=session.colonne,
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
        "et al. (2025). Dépliez « Définition des indicateurs » pour savoir "
        "comment chacun est calculé et dans quelle unité. "
        "Le calcul porte sur toute la série, car GRO cumule depuis le premier "
        "jour de mesure ; seul l'affichage suit la fenêtre de dates de "
        "l'étape 2.",
        [indicateurs, jours_fenetre, effet_fenetre, definitions],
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

    actualiser = widgets.Button(
        description="Actualiser les années",
        icon="refresh",
    )

    bouton = widgets.Button(
        description="Ajuster le modèle",
        button_style="primary",
        icon="bolt",
    )

    statut = widgets.HTML("")
    sortie = widgets.Output()

    def basculer(changement):
        n_splines.disabled = changement["new"]

    auto_splines.observe(basculer, names="value")

    def remplir(_=None):

        if session.dataset is None or session.colonne is None:
            return

        annees = session.annees()

        annee.options = [("Toutes les années", None)] + [
            (str(a), a) for a in annees
        ]

    def action():

        if not _verifier(session, sortie, "capteur"):
            return

        medianes = session.medianes_journalieres()

        if len(medianes) < 10:
            _message(
                sortie,
                f"Seulement {len(medianes)} jours disponibles, "
                "c'est trop peu pour ajuster un modèle.",
                "attention",
            )
            return

        session.serie_journaliere = medianes

        if normaliser.value:
            serie = session.dataset.normalize_daily(medianes)
        else:
            serie = medianes

        session.serie_normalisee = serie
        session.normalisee = normaliser.value

        ajustement = session.dataset.evaluate_gcv_pygam2(
            x=serie.index,
            y=serie.values,
            n_splines=None if auto_splines.value else n_splines.value,
            year=annee.value,
        )

        session.ajustement = ajustement

        index = pd.DatetimeIndex(ajustement["x"])
        lisse = ajustement["smoothed"]

        session.serie_ajustee = pd.Series(lisse, index=index)

        figure = session.dataset.plot_overlay(
            {
                "Médianes journalières": (
                    serie.loc[index], {"linewidth": 0.9, "alpha": 0.6}
                ),
                "Lissage GAM": (
                    session.serie_ajustee, {"linewidth": 2}
                ),
            },
            ylabel="Variation normalisée" if normaliser.value else "Variation",
            title=f"{session.colonne} — lissage GAM",
            figsize=(15, 5),
        )

        _afficher_figure(sortie, figure)

        qualite = pd.DataFrame({
            "Indicateur": [
                "Jours ajustés",
                "Lambda retenu",
                "GCV",
                "Degrés de liberté effectifs",
                "RMSE",
            ],
            "Valeur": [
                str(len(index)),
                f"{np.ravel(ajustement['lambda'])[0]:.4g}",
                f"{ajustement['GCV']:.4g}",
                f"{ajustement['EffectiveDF']:.2f}",
                f"{ajustement['RMSE']:.4g}",
            ],
        })

        with sortie:
            display(qualite.style.hide(axis="index"))

    actualiser.on_click(remplir)

    bouton.on_click(lambda _: _executer(
        bouton, statut, sortie, action, "Ajustement du modèle GAM…"
    ))

    remplir()

    return _panneau(
        "6. Lissage GAM",
        "Le modèle est ajusté sur les médianes journalières. "
        "Laissez la normalisation cochée si vous voulez les dates de croissance.",
        [auto_splines, n_splines, normaliser,
         widgets.HBox([annee, actualiser])],
        [bouton],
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

    bouton = widgets.Button(
        description="Calculer les dates",
        button_style="primary",
        icon="calendar",
    )

    statut = widgets.HTML("")
    sortie = widgets.Output()

    def basculer(changement):
        debut_manuel.disabled = not changement["new"]
        fin_manuel.disabled = not changement["new"]

    manuel.observe(basculer, names="value")

    def action():

        if not _verifier(session, sortie, "lissage"):
            return

        ajustement = session.ajustement

        index = pd.DatetimeIndex(ajustement["x"])
        lisse = ajustement["smoothed"]

        serie = pd.Series(lisse, index=index)

        taux = pd.Series(np.gradient(lisse), index=index)

        # -- courbe du taux de croissance -------------------------------
        figure = session.dataset.plot_rate_curve(
            taux,
            ylabel="Taux de croissance par jour",
            title=f"{session.colonne} — dérivée du lissage GAM",
        )

        figure.axes[0].axhline(0, color="grey", linewidth=0.8)

        _afficher_figure(sortie, figure)

        annees = sorted(index.year.unique())

        # -- dates -------------------------------------------------------
        if manuel.value:

            if debut_manuel.value is None or fin_manuel.value is None:
                _message(
                    sortie,
                    "Saisie manuelle cochée : renseignez les deux dates.",
                    "attention",
                )
                return

            an = pd.Timestamp(debut_manuel.value).year

            dates = {an: {
                "start": pd.Timestamp(debut_manuel.value).dayofyear,
                "stop": pd.Timestamp(fin_manuel.value).dayofyear,
            }}

        else:

            if not session.normalisee:
                _message(
                    sortie,
                    "Le lissage n'a pas été normalisé. Le seuil de fin "
                    "compare la courbe à une fraction de 1, il n'a donc "
                    "pas de sens ici. Recochez la normalisation au panneau 6.",
                    "attention",
                )

            dates = session.dataset.get_growth_start_stop_pygam(
                daily_data=serie,
                y_pred=lisse,
                years=annees,
                start_threshold=seuil_debut.value,
                stop_threshold=seuil_fin.value,
                DOY_start_min=jour_min.value,
                edge_margin_days=marge.value,
            )

        session.dates_croissance = dates

        resume = session.dataset.growth_rate_summary_pygam(
            daily_data=serie,
            y_pred=lisse,
            years=annees,
        )

        session.resume_croissance = resume

        # -- tableau lisible ---------------------------------------------
        lignes = []

        for an, bornes in dates.items():

            def en_date(jour):
                if jour is None:
                    return "non détecté"
                return (
                    pd.Timestamp(f"{an}-01-01")
                    + pd.Timedelta(days=int(jour) - 1)
                ).strftime("%Y-%m-%d")

            lignes.append({
                "Année": an,
                "Début": en_date(bornes["start"]),
                "Jour de début": bornes["start"],
                "Fin": en_date(bornes["stop"]),
                "Jour de fin": bornes["stop"],
            })

        table = pd.DataFrame(lignes)

        with sortie:
            display(table.style.hide(axis="index"))
            display(resume.style.hide(axis="index"))

        # -- graphe de synthèse ------------------------------------------
        figure, axe = plt.subplots(figsize=(15, 5))

        axe.plot(serie.index, serie.values, linewidth=1.4,
                 label="Lissage GAM")

        premier = True

        for an, bornes in dates.items():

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
        axe.set_ylabel("Variation normalisée" if session.normalisee else "Variation")
        axe.set_title(f"{session.colonne} — dates de croissance")
        axe.legend()
        axe.grid(True, alpha=0.3)
        figure.tight_layout()

        _afficher_figure(sortie, figure)

        # -- garde-fou sur l'artefact de bord ----------------------------
        _signaler_bord(sortie, dates, index, resume)

    def _signaler_bord(sortie, dates, index, resume):
        """
        Prévient quand le début détecté tombe sur le premier jour analysé.

        Dans ce cas la valeur n'est pas une détection : c'est le bord de la
        fenêtre. Le cas se produit dès que la série a été tronquée après le
        vrai départ de croissance.
        """

        premier_jour = index.min()

        for an, bornes in dates.items():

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
                "<b>Attention.</b> Le début de croissance détecté pour "
                f"{an} tombe sur le premier jour analysé "
                f"({date_debut:%Y-%m-%d}). Ce n'est pas une détection, c'est "
                "le bord de la fenêtre : la croissance avait déjà commencé "
                "avant. Élargissez la fenêtre au panneau 2 plutôt que "
                "d'augmenter la marge de bord, qui ne ferait que décaler "
                "la réponse d'autant.",
                "attention",
            )

    bouton.on_click(lambda _: _executer(
        bouton, statut, sortie, action, "Calcul des dates…"
    ))

    return _panneau(
        "7. Taux de croissance et dates",
        "La dérivée du lissage donne le taux de croissance. "
        "Les seuils déterminent le début et la fin de la saison.",
        [seuil_debut, seuil_fin, jour_min, marge,
         manuel, widgets.HBox([debut_manuel, fin_manuel])],
        [bouton],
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

    def action():

        if not _verifier(session, sortie, "fichier"):
            return

        cible = Path(dossier.value).expanduser()
        cible.mkdir(parents=True, exist_ok=True)

        base = Path(session.chemin).stem
        colonne = (session.colonne or "serie").replace("/", "_")

        ecrits = []

        if serie_nettoyee.value:
            # Seule la série du capteur sélectionné est exportée : c'est elle,
            # et elle seule, qui a reçu le nettoyage des sauts. Le nom du
            # fichier suit le modèle des autres exports (base + capteur).
            if session.colonne is None:
                _message(
                    sortie,
                    "Aucun capteur sélectionné : la série nettoyée n'a pas "
                    "été exportée. Choisissez un capteur dans le panneau "
                    "« Capteur et période ».",
                    "attention",
                )
            else:
                chemin = cible / f"{base}_{colonne}_serie_nettoyee.csv"
                session.dataset.data[[session.colonne]].to_csv(
                    chemin, sep=";"
                )
                ecrits.append(chemin)

        if indicateurs.value:
            if session.indicateurs is None:
                _message(
                    sortie,
                    "Indicateurs journaliers non calculés, panneau 4 ignoré.",
                    "attention",
                )
            else:
                chemin = cible / f"{base}_{colonne}_indicateurs_journaliers.csv"
                session.indicateurs.to_csv(chemin, sep=";")
                ecrits.append(chemin)

        if ecophysio.value:
            if session.ecophysio is None:
                _message(
                    sortie,
                    "Indicateurs écophysiologiques non calculés, "
                    "panneau 5 ignoré.",
                    "attention",
                )
            else:
                chemin = cible / f"{base}_{colonne}_ecophysiologie.csv"
                session.ecophysio.to_csv(chemin, sep=";")
                ecrits.append(chemin)

        if dates.value:
            if session.dates_croissance is None:
                _message(
                    sortie,
                    "Dates de croissance non calculées, panneau 7 ignoré.",
                    "attention",
                )
            else:
                # multiyear=True attend un dictionnaire imbriqué par capteur,
                # dict[annee][capteur]. La branche GAM produit dict[annee],
                # qui correspond à la forme simple : l'année y tient le rôle
                # de la première colonne (renommée « year »). Le nom du
                # fichier suit le modèle des autres exports (base + capteur).
                nom = f"{base}_{colonne}_growth_onset_cessation.csv"
                session.dataset.export_growth_dates(
                    session.dates_croissance,
                    str(cible),
                    multiyear=False,
                    file_name=nom,
                )
                ecrits.append(cible / nom)

                # if session.resume_croissance is not None:
                #     chemin = cible / f"{base}_{colonne}_taux_maximal.csv"
                #     session.resume_croissance.to_csv(
                #         chemin, sep=";", index=False
                #     )
                #     ecrits.append(chemin)

        if not ecrits:
            _message(sortie, "Rien à exporter.", "attention")
            return

        _message(
            sortie,
            "<b>Export terminé.</b><br>"
            + "<br>".join(str(c) for c in ecrits),
            "ok",
        )

    bouton.on_click(lambda _: _executer(
        bouton, statut, sortie, action, "Écriture des fichiers…"
    ))

    return _panneau(
        "8. Export",
        "Les fichiers sont écrits au format CSV, séparateur point-virgule.",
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
