"""
Tests de l'outil d'analyse dendrométrique.

À lancer depuis ce dossier, avec l'environnement du projet :

    python tests_outil.py

Le script affiche une ligne par vérification et termine sur un bilan. Aucune
bibliothèque de test n'est nécessaire : c'est du Python ordinaire, pour qu'il
reste lançable sans rien installer de plus.

Les tests portent sur ce qui s'est déjà cassé en silence :

- le pas de temps déduit du fichier, dont dépendent toutes les vitesses ;
- l'accord entre la détection et la correction des sauts d'aiguille ;
- l'effet réel des seuils de nettoyage ;
- le fait que le choix des variables commande bien les sorties ;
- la cohérence des indicateurs écophysiologiques.
"""

import contextlib
import io
import sys
from pathlib import Path

import matplotlib

# Les tests ne doivent rien afficher à l'écran.
matplotlib.use("Agg")

import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
import ipywidgets as widgets


def plt_close(figure):
    plt.close(figure)


def figures_vivantes():
    """
    Ensemble des figures matplotlib actuellement ouvertes, par identité.

    On ne peut pas se fier au numéro de figure : matplotlib le réattribue à la
    figure suivante dès qu'une figure est fermée, si bien que
    `fignum_exists(f.number)` redevient vrai pour une *autre* figure.
    """

    return {id(plt.figure(numero)) for numero in plt.get_fignums()}

# Hors noyau Jupyter, `with widgets.Output():` lève une exception. Les
# panneaux s'en servent pour afficher leurs résultats, donc on neutralise la
# capture avant d'importer l'interface.
widgets.Output.__enter__ = lambda self: self
widgets.Output.__exit__ = lambda self, *a: False
widgets.Output.clear_output = lambda self, **k: None

import dendro_ui as ui
from DendroDataset import DendroDataset


RACINE = Path(__file__).resolve().parent.parent.parent

FICHIER = RACINE / "data" / "dendro_pechers.csv"

# Série de ce fichier dont les sauts restent sous 35 : c'est celle qui mettait
# le nettoyage en échec silencieux.
SERIE = "NLT1"


# ---------------------------------------------------------------------------
# Utilitaires
# ---------------------------------------------------------------------------

_resultats = []


def verifier(nom, condition, detail=""):
    """
    Enregistre et affiche le résultat d'une vérification.
    """

    _resultats.append((nom, bool(condition)))

    etat = "OK   " if condition else "ÉCHEC"

    print(f"  {etat}  {nom}" + (f"  [{detail}]" if detail else ""))


@contextlib.contextmanager
def silence():
    """
    Masque les impressions de diagnostic des modules de chargement.
    """

    with contextlib.redirect_stdout(io.StringIO()):
        yield


def charger(colonne=SERIE, fichier=None):
    """
    Prépare une session portant une seule série du fichier de test.

    C'est le cas le plus courant, et celui dont le comportement doit rester
    identique à ce qu'il était avant le multi-séries.
    """

    return charger_plusieurs([colonne], fichier=fichier)


def charger_plusieurs(colonnes, fichier=None):
    """
    Prépare une session portant plusieurs séries, toutes retenues.
    """

    chemin = str(fichier or FICHIER)

    session = ui.demarrer()

    with silence():
        session.ajouter_series(chemin, list(colonnes))

    return session


def dataset_complet(fichier=None):
    """
    Le fichier de test entier, hors session.

    Les tests de `preprocessing` ont besoin des douze colonnes à la fois. Ils
    les prennent ici plutôt que dans une session, qui ne porte désormais
    qu'une colonne par série.
    """

    with silence():
        return DendroDataset.load(fichier or FICHIER)


def descendre(racine, classe):
    """
    Collecte récursivement les widgets d'une classe donnée dans un panneau.
    """

    trouves = []

    if isinstance(racine, classe):
        trouves.append(racine)

    for enfant in getattr(racine, "children", []):
        trouves.extend(descendre(enfant, classe))

    return trouves


def bouton(panneau, fragment):
    """
    Retrouve un bouton par un fragment de son libellé.
    """

    return [b for b in descendre(panneau, widgets.Button)
            if fragment in b.description][0]


def series_du_panneau(panneau):
    """
    La liste « Séries du ou des fichiers » du panneau 1.
    """

    return [m for m in descendre(panneau, widgets.SelectMultiple)
            if m.description.startswith("Séries du")][0]


def listes_de_variables(panneau):
    """
    Les listes de variables d'un panneau, c'est-à-dire tout sauf les menus
    qui portent sur les séries.
    """

    return [m for m in descendre(panneau, widgets.SelectMultiple)
            if not m.description.startswith("Séries")]


def menu_affichage(panneau):
    """
    Le menu « Séries à afficher » d'un panneau de résultats.
    """

    return [m for m in descendre(panneau, widgets.SelectMultiple)
            if m.description.startswith("Séries à afficher")][0]


def charger_par_le_panneau(session, panneau, chemin, colonnes=None):
    """
    Déroule le panneau 1 comme le ferait l'utilisateur : inspecter, choisir,
    charger.

    `colonnes` à None prend toutes les séries proposées par le fichier.
    """

    champ = [c for c in descendre(panneau, widgets.Text)
             if "chemin" in c.description.lower()][0]

    champ.value = str(chemin)

    cliquer(bouton(panneau, "Inspecter"))

    disponibles = series_du_panneau(panneau)

    voulues = [
        rang for rang, (_, valeur) in enumerate(disponibles.options)
        if valeur[0] == str(chemin)
        and (colonnes is None or valeur[1] in colonnes)
    ]

    disponibles.index = tuple(voulues)

    cliquer(bouton(panneau, "Charger"))


def cliquer(bouton_widget):
    with silence():
        bouton_widget.click()


class CompteurDeFigures:
    """
    Compte les figures réellement tracées par un panneau.

    Les panneaux passent tous par `plot_overlay` : l'intercepter suffit à
    savoir ce qui a été tracé, sans ouvrir de fenêtre.
    """

    def __enter__(self):
        self.titres = []
        # Nombre de courbes de chaque figure : c'est lui qui dit combien de
        # séries ont réellement été superposées.
        self.courbes = []
        self._initial = ui.plot_overlay

        def relais(courbes, **kwargs):
            self.titres.append(kwargs.get("title"))
            self.courbes.append(len(courbes))
            return self._initial(courbes, **kwargs)

        ui.plot_overlay = relais
        return self

    def __exit__(self, *a):
        ui.plot_overlay = self._initial
        return False


# ---------------------------------------------------------------------------
# Tests
# ---------------------------------------------------------------------------

def test_pas_de_temps():
    """
    Le nombre de points par jour doit venir du fichier, pas d'une valeur
    par défaut : il met les dérivées à l'échelle du jour.
    """

    print("\nPas de temps déduit du fichier")

    session = charger()

    verifier(
        "fichier au pas de 15 min reconnu",
        session.dataset.points_per_day == 96,
        f"{session.dataset.points_per_day} points/jour",
    )

    # Une série au pas de 30 minutes doit donner 48, et non 96.
    index = pd.date_range("2025-01-01", periods=96 * 4, freq="30min")

    demi_heure = pd.DataFrame(
        {"capteur": np.arange(len(index), dtype=float)}, index=index
    )

    verifier(
        "fichier au pas de 30 min reconnu",
        DendroDataset.from_dataframe(demi_heure).points_per_day == 48,
    )


def test_pas_de_temps_panneau():
    """
    Le panneau 1 doit laisser déduire le pas de temps, et non imposer 96.

    Le curseur « Points par jour » valait 96 et était toujours transmis à
    `DendroDataset`, ce qui court-circuitait la déduction. Sur un fichier au
    pas de 30 minutes, les vitesses de croissance sortaient deux fois trop
    grandes. 0 veut maintenant dire « déduire du fichier ».
    """

    print("\nPas de temps déduit par le panneau 1")

    import ipywidgets as widgets

    DEMI_HEURE = RACINE / "data" / "450_O70_CH_2024_et_2025.xlsx"

    if not DEMI_HEURE.exists():
        verifier(
            "fichier au pas de 30 min disponible",
            False,
            f"{DEMI_HEURE} absent",
        )
        return

    session = ui.demarrer()

    panneau = ui.panneau_fichier(session)

    chemin = [c for c in descendre(panneau, widgets.Text)
              if "chemin" in c.description.lower()][0]

    points = descendre(panneau, widgets.IntText)[0]

    verifier(
        "le réglage par défaut est « déduire du fichier »",
        points.value == 0,
        f"« Points par jour » à {points.value}",
    )

    chemin.value = str(DEMI_HEURE)

    cliquer(bouton(panneau, "Inspecter"))

    disponibles = series_du_panneau(panneau)

    verifier(
        "l'inspection liste les séries sans rien charger",
        len(disponibles.options) > 0 and not session.series,
        f"{len(disponibles.options)} série(s) proposée(s), "
        f"{len(session.series)} chargée(s)",
    )

    disponibles.index = (0,)

    cliquer(bouton(panneau, "Charger"))

    derniere = list(session.series.values())[-1] if session.series else None

    verifier(
        "le pas de 30 min est reconnu par le panneau",
        derniere is not None and derniere.dataset.points_per_day == 48,
        f"{derniere.dataset.points_per_day} points/jour"
        if derniere is not None else "aucune série chargée",
    )

    # Une valeur positive doit encore pouvoir forcer le pas de temps, pour un
    # fichier dont l'index serait trop irrégulier.
    points.value = 96

    disponibles.index = (1,)

    cliquer(bouton(panneau, "Charger"))

    derniere = list(session.series.values())[-1]

    verifier(
        "une valeur positive force toujours le pas",
        derniere.dataset.points_per_day == 96,
        f"{derniere.dataset.points_per_day} points/jour",
    )


def test_actualisation_capteurs():
    """
    Charger des séries doit actualiser la liste du panneau 2 automatiquement,
    sans clic sur « Actualiser la liste ».

    Les séries d'un second fichier **s'ajoutent** à celles du premier : c'est
    tout l'objet du multi-séries. La fenêtre de dates couvre alors les deux.
    """

    print("\nActualisation automatique de la liste des séries")

    import tempfile

    session = ui.demarrer()

    # Ordre du notebook : les panneaux sont bâtis (Run All Cells) avant que
    # le fichier ne soit chargé.
    panneau_capteur = ui.panneau_series(session)

    capteur = descendre(panneau_capteur, widgets.SelectMultiple)[0]
    debut = [c for c in descendre(panneau_capteur, widgets.DatePicker)
             if "Début" in c.description][0]
    fin = [c for c in descendre(panneau_capteur, widgets.DatePicker)
           if "Fin" in c.description][0]

    verifier("avant chargement, la liste des séries est vide",
             list(capteur.options) == [])

    panneau_fichier = ui.panneau_fichier(session)

    charger_par_le_panneau(session, panneau_fichier, FICHIER,
                           colonnes=["NLAGF1", "NLAGF2"])

    verifier(
        "la liste suit les séries chargées",
        list(capteur.options) == list(session.series),
        str(capteur.options),
    )

    # Remplir la liste ne suffit pas : ipywidgets 8.1 ne force plus de
    # sélection quand les options changent, et un menu construit vide reste
    # donc sans valeur. Le premier bouton cliqué répondait « Aucun capteur
    # sélectionné » alors que le navigateur montrait la première série.
    verifier(
        "toutes les séries sont retenues d'office",
        list(capteur.value) == list(session.series),
        str(capteur.value),
    )

    premier, dernier = session.etendue()

    verifier(
        "la fenêtre prend l'étendue des mesures",
        debut.value == premier.date() and fin.value == dernier.date(),
        f"du {debut.value} au {fin.value}",
    )

    # Un second fichier doit enrichir la liste, sans aucun bouton et sans
    # faire disparaître les séries déjà chargées.
    with tempfile.TemporaryDirectory() as dossier:

        chemin2 = Path(dossier) / "deuxieme.csv"

        index = pd.date_range("2027-03-01", periods=48, freq="30min")

        # Valeurs non incrémentales : une suite 0, 1, 2… serait supprimée
        # par `prepare_dataframe` comme colonne d'index.
        pd.DataFrame(
            {"CAP_A": (np.arange(len(index)) % 7).astype(float),
             "CAP_B": (np.arange(len(index)) % 11).astype(float)},
            index=index,
        ).to_csv(chemin2, index_label="Date")

        charger_par_le_panneau(session, panneau_fichier, chemin2)

    verifier(
        "les séries du second fichier s'ajoutent aux premières",
        list(capteur.options) == [
            "dendro_pechers / NLAGF1", "dendro_pechers / NLAGF2",
            "deuxieme / CAP_A", "deuxieme / CAP_B",
        ],
        str(capteur.options),
    )

    verifier(
        "et la clé de chaque série dit de quel fichier elle vient",
        all(" / " in c for c in capteur.options),
        str(capteur.options),
    )

    verifier(
        "la fenêtre couvre les deux fichiers",
        debut.value == session.etendue()[0].date()
        and fin.value.year == 2027,
        f"du {debut.value} au {fin.value}",
    )


def test_accord_detection_nettoyage():
    """
    « Détecter » et « Nettoyer » doivent voir les mêmes sauts.

    C'est le défaut signalé sur dendro_pechers.csv : la détection annonçait
    des dizaines de sauts que le nettoyage laissait intacts, parce que les
    deux fonctions utilisaient des seuils différents.
    """

    print("\nAccord entre détection et nettoyage")

    for seuil in (70, 40, 24):

        session = charger()

        zones = session.dataset.detect_needle_shifts(
            names=[SERIE],
            transient_kwargs={"min_shift": seuil},
            permanent_kwargs={"min_one_step_shift": seuil},
        )

        detectes = len(zones.get(SERIE, []))

        session = charger()

        with silence():
            _, rapport = session.dataset.clean(
                columns=[SERIE],
                transient_threshold=seuil,
                permanent_threshold=seuil,
                report=True,
            )

        corriges = (len(rapport["transient"].get(SERIE, {}))
                    + len(rapport["permanent"].get(SERIE, {})))

        verifier(
            f"seuil {seuil} : détection et correction d'accord",
            (detectes > 0) == (corriges > 0),
            f"{detectes} zone(s) détectée(s), {corriges} correction(s)",
        )

    # La présence ne suffit pas : il faut le même nombre de sauts des deux
    # côtés. La branche « étalement » gardait un seuil par défaut de 35 dans
    # `detect_permanent_shifts_only`, donc restait active côté détection
    # seulement. Sur RMT1 au seuil 50, « Détecter » annonçait 6 sauts que
    # « Nettoyer » laissait tous intacts.
    for colonne, seuil in (("RMT1", 50), ("NLAGF2", 40), ("NLAGF3", 36)):

        session = charger(colonne)

        zones = session.dataset.detect_needle_shifts(
            names=[colonne],
            transient_kwargs={"min_shift": seuil},
            permanent_kwargs={"min_one_step_shift": seuil},
        )

        # Les zones proches sont fusionnées : on recompte les événements
        # qu'elles réunissent, pour les comparer aux corrections.
        detectes = sum(
            1 + len(z.get("events", [])) for z in zones.get(colonne, [])
        )

        session = charger(colonne)

        with silence():
            _, rapport = session.dataset.clean(
                columns=[colonne],
                transient_threshold=seuil,
                permanent_threshold=seuil,
                report=True,
            )

        corriges = (len(rapport["transient"].get(colonne, {}))
                    + len(rapport["permanent"].get(colonne, {})))

        verifier(
            f"{colonne}, seuil {seuil} : autant de sauts annoncés que corrigés",
            detectes == corriges,
            f"{detectes} annoncé(s), {corriges} corrigé(s)",
        )


def test_seuil_permanent_operant():
    """
    Le seuil des sauts permanents doit agir, y compris sous 35.

    Avant correction, l'examen des écarts était verrouillé sur un seuil
    interne de 35 : sur une série dont le plus grand écart vaut 28, le
    nettoyage ne faisait rien quelle que soit la valeur réglée.
    """

    print("\nEffet réel du seuil des sauts permanents")

    modifies = []

    for seuil in (70, 40, 24):

        session = charger()

        avant = session.dataset.data[SERIE].copy()

        with silence():
            session.dataset.clean(
                columns=[SERIE],
                transient_threshold=200,   # on isole les sauts permanents
                permanent_threshold=seuil,
            )

        apres = session.dataset.data[SERIE]

        modifies.append(int(((apres - avant).abs() > 0).sum()))

    verifier(
        "seuil 70 : aucun saut de cette série ne l'atteint",
        modifies[0] == 0,
        f"{modifies[0]} point(s) modifié(s)",
    )

    verifier(
        "seuil 24 : les sauts sont corrigés",
        modifies[2] > 0,
        f"{modifies[2]} point(s) modifié(s)",
    )

    verifier(
        "baisser le seuil ne corrige jamais moins",
        modifies == sorted(modifies),
        " puis ".join(str(n) for n in modifies),
    )


def test_etalement_desactive():
    """
    La branche « étalement » doit être hors service par défaut.

    Elle corrigeait un saut réparti sur deux pas de temps dès que chacun
    atteignait la moitié du seuil. Sur les séries de dendro_pechers.csv, elle
    déclenchait en période de gel : la réhydratation matinale après une nuit
    de gel remonte le tronc de plusieurs dizaines de microns en deux pas, ce
    que l'algorithme ne distingue pas d'une marche instrumentale. Le 1er
    janvier 2026, elle corrigeait 10 des 12 capteurs à la même heure — or un
    saut d'aiguille est un défaut mécanique et ne peut pas en toucher dix
    simultanément.

    Le code de la branche est conservé : lui passer un seuil la réactive.
    """

    print("\nBranche « étalement » désactivée par défaut")

    from preprocessing import remove_permanent_needle_shifts

    complet = dataset_complet()

    seuil = 33

    def corrections(deux_pas):
        """Capteurs corrigés le 1er janvier 2026, un jour de gel."""

        touches = set()

        for colonne in complet.data.columns:

            with silence():
                _, rapport = remove_permanent_needle_shifts(
                    complet.data, [colonne],
                    min_one_step_shift=seuil,
                    min_two_steps_shift=deux_pas,
                    report=True,
                )

            for horodatage in rapport.get(colonne, {}):
                if pd.Timestamp(horodatage).normalize() == pd.Timestamp("2026-01-01"):
                    touches.add(colonne)

        return touches

    avec = corrections(seuil / 2)
    sans = corrections(None)

    verifier(
        "réactivée, la branche corrige l'épisode de gel sur beaucoup de capteurs",
        len(avec) >= 8,
        f"{len(avec)} capteur(s) le 1er janvier",
    )

    verifier(
        "désactivée, elle en corrige nettement moins",
        len(sans) < len(avec) / 2,
        f"{len(sans)} capteur(s) au lieu de {len(avec)}",
    )

    # Le défaut de la fonction, et donc de toute la chaîne, est le mode strict.
    with silence():
        _, par_defaut = remove_permanent_needle_shifts(
            complet.data, [SERIE], min_one_step_shift=seuil, report=True
        )
        _, explicite = remove_permanent_needle_shifts(
            complet.data, [SERIE], min_one_step_shift=seuil,
            min_two_steps_shift=None, report=True
        )

    verifier(
        "le mode strict est le comportement par défaut",
        par_defaut == explicite,
    )

    # Aucune correction ne doit plus être plus petite que le seuil : c'était
    # la signature de l'étalement, qui rapportait chaque demi-saut. On balaie
    # toutes les séries, celle du reste des tests n'ayant aucun saut à 33.
    amplitudes = []

    for colonne in complet.data.columns:

        with silence():
            _, rapport = remove_permanent_needle_shifts(
                complet.data, [colonne],
                min_one_step_shift=seuil, report=True,
            )

        amplitudes += [abs(v) for v in rapport.get(colonne, {}).values()]

    verifier(
        "aucune correction sous le seuil réglé",
        amplitudes and all(a >= seuil for a in amplitudes),
        f"{len(amplitudes)} correction(s), la plus petite à "
        f"{min(amplitudes):.0f} pour un seuil de {seuil}"
        if amplitudes else "aucune correction, test sans portée",
    )

    # Et la branche réactivée en rapportait bien, elle, sous le seuil.
    sous_seuil = []

    for colonne in complet.data.columns:

        with silence():
            _, rapport = remove_permanent_needle_shifts(
                complet.data, [colonne],
                min_one_step_shift=seuil, min_two_steps_shift=seuil / 2,
                report=True,
            )

        sous_seuil += [abs(v) for v in rapport.get(colonne, {}).values()
                       if abs(v) < seuil]

    verifier(
        "c'est bien l'étalement qui produisait ces amplitudes trompeuses",
        len(sous_seuil) > 0,
        f"{len(sous_seuil)} correction(s) sous le seuil quand elle est active",
    )


def test_choix_des_variables():
    """
    Le choix des variables doit commander le tableau et les graphiques.

    Auparavant le tableau affichait et exportait les dix colonnes quelle que
    soit la sélection, ce qui donnait l'impression que la liste ne servait
    à rien.
    """

    print("\nChoix des variables, liste unique")

    session = charger()
    panneau = ui.panneau_indicateurs(session)

    listes = listes_de_variables(panneau)

    verifier("une seule liste de variables", len(listes) == 1,
             f"{len(listes)} liste(s)")

    liste = listes[0]
    calculer = bouton(panneau, "Calculer")

    # Un mélange de statistiques et de grandeurs du cycle doit tenir dans un
    # seul tableau, dans l'ordre du menu.
    for choix in (
        ("median", "amplitude"),
        ("min", "max", "std"),
        ("SRI",),
        ("median", "Dephasage", "Difference"),
        ("amplitude", "hour_min", "hour_max"),
    ):

        liste.value = choix

        with CompteurDeFigures() as figures:
            cliquer(calculer)

        attendu = [v for v in ui._VARIABLES_JOURNALIERES if v in choix]

        verifier(
            f"sélection {choix} respectée",
            list(session.serie().indicateurs.columns) == attendu
            and len(figures.titres) == len(attendu),
            f"tableau {list(session.serie().indicateurs.columns)}, "
            f"{len(figures.titres)} figure(s)",
        )


def test_variables_de_cycle_et_decalage():
    """
    Les grandeurs du cycle journalier se calculent de minuit à minuit.

    Les réunir avec des statistiques décalées donnerait une jointure bancale :
    le panneau doit les écarter en le disant, pas produire des colonnes
    trouées.
    """

    print("\nGrandeurs de cycle et décalage horaire")

    session = charger()
    panneau = ui.panneau_indicateurs(session)

    verifier(
        "plus de menu d'agrégation",
        not descendre(panneau, widgets.Dropdown),
        f"{len(descendre(panneau, widgets.Dropdown))} menu(s) déroulant(s)",
    )

    liste = listes_de_variables(panneau)[0]
    liste.value = ("median", "Dephasage")

    decalage = [c for c in descendre(panneau, widgets.IntSlider)
                if "journée" in c.description][0]
    decalage.value = 6

    cliquer(bouton(panneau, "Calculer"))

    verifier(
        "avec décalage, le déphasage est écarté et la médiane reste",
        list(session.serie().indicateurs.columns) == ["median"],
        str(list(session.serie().indicateurs.columns)),
    )

    # Sans décalage, les deux doivent cohabiter sans trou.
    decalage.value = 0

    cliquer(bouton(panneau, "Calculer"))

    table = session.serie().indicateurs

    verifier(
        "sans décalage, les deux cohabitent",
        list(table.columns) == ["median", "Dephasage"],
        str(list(table.columns)),
    )

    verifier(
        "le déphasage n'est pas majoritairement vide",
        table["Dephasage"].notna().mean() > 0.9,
        f"{100 * table['Dephasage'].notna().mean():.0f} % de valeurs présentes",
    )

    # Le décalage doit continuer d'agir sur les statistiques.
    liste.value = ("median",)

    cliquer(bouton(panneau, "Calculer"))
    sans_decalage = session.serie().indicateurs["median"].copy()

    decalage.value = 6
    cliquer(bouton(panneau, "Calculer"))
    avec_decalage = session.serie().indicateurs["median"]

    verifier(
        "le décalage change bien les statistiques",
        not sans_decalage.equals(avec_decalage.reindex(sans_decalage.index)),
    )


def test_signe_du_decalage():
    """
    Le décalage doit être positif : `shift=6` donne des journées de 06 h
    à 06 h.

    L'offset passé à pandas valait `-shift`, ce qui faisait commencer la
    journée à `24 - shift` heures : le curseur sur 6 produisait des journées
    de 18 h à 18 h, étiquetées sur la veille. Seule la valeur 12 tombait
    juste, par symétrie, et c'était le seul usage du projet.
    """

    print("\nSigne du décalage horaire")

    session = charger()

    for heure in (0, 3, 6, 12, 18, 23):

        with silence():
            table = session.dataset.compute_daily_values(
                names=[SERIE], shift=heure
            )[SERIE]

        # La première ligne peut être tronquée : on regarde la deuxième.
        debut = table.index[1]

        verifier(
            f"curseur {heure} : la journée commence à {heure:02d} h",
            debut.hour == heure,
            f"commence à {debut.strftime('%Hh')}",
        )

    # La correction ne doit rien changer à midi-midi, seul appel du projet.
    with silence():
        midi = session.dataset.compute_noon_noon_values(names=[SERIE])[SERIE]
        douze = session.dataset.compute_daily_values(
            names=[SERIE], shift=12
        )[SERIE]

    verifier(
        "midi à midi reste identique",
        midi.equals(douze) and midi.index[1].hour == 12,
    )


def test_effet_du_decalage_affiche():
    """
    Le panneau doit écrire à côté du curseur la fenêtre obtenue et les
    variables concernées, et ce texte doit suivre le curseur.
    """

    print("\nEffet du décalage annoncé dans le panneau")

    session = charger()
    panneau = ui.panneau_indicateurs(session)

    textes = [w for w in descendre(panneau, widgets.HTML)
              if "journée" in w.value or "minuit" in w.value]

    verifier("un texte décrit le décalage", bool(textes),
             f"{len(textes)} bloc(s) trouvé(s)")

    if not textes:
        return

    effet = textes[0]

    verifier(
        "à 0, le texte annonce minuit à minuit",
        "minuit à minuit" in effet.value,
    )

    decalage = [c for c in descendre(panneau, widgets.IntSlider)
                if "journée" in c.description][0]

    decalage.value = 6

    verifier(
        "à 6, le texte annonce la fenêtre 06 h",
        "06 h à 06 h" in effet.value,
    )

    verifier(
        "le texte nomme les variables indisponibles",
        "Déphasage" in effet.value and "Indisponibles" in effet.value,
    )

    verifier(
        "le texte nomme les variables recalculées",
        "Médiane" in effet.value and "Recalculées" in effet.value,
    )


def test_definitions_affichees():
    """
    Le tableau des définitions doit couvrir toutes les variables du menu.
    """

    print("\nDéfinitions des variables")

    html = ui._tableau_des_definitions().value

    absentes = [nom for nom in ui._VARIABLES_JOURNALIERES
                if f"<code>{nom}</code>" not in html]

    verifier(
        "chaque variable du menu est documentée",
        not absentes,
        f"absentes : {absentes}" if absentes else
        f"{len(ui._VARIABLES_JOURNALIERES)} variables documentées",
    )


def test_vue_densemble_des_sauts():
    """
    « Détecter » doit montrer d'abord la série entière avec les sauts
    encadrés, puis le détail limité par le curseur « Zones à montrer ».

    Les numéros des boîtes doivent correspondre à ceux des zooms, sans quoi
    la vérification zone par zone est impossible.
    """

    print("\nVue d'ensemble des sauts détectés")

    session = charger("NLAGF1")

    seuil = 24

    zones = session.dataset.detect_needle_shifts(
        names=["NLAGF1"],
        transient_kwargs={"min_shift": seuil},
        permanent_kwargs={"min_one_step_shift": seuil},
    )

    trouvees = zones["NLAGF1"]

    verifier("des sauts sont détectés", len(trouvees) > 5,
             f"{len(trouvees)} zone(s)")

    detaillees = 5

    vue = session.dataset.plot_shift_overview(
        zones, "NLAGF1", max_details=detaillees
    )

    verifier("une vue d'ensemble est produite", vue is not None)

    if vue is None:
        return

    axe = vue.axes[0]

    verifier(
        "une boîte par saut détecté",
        len(axe.patches) == len(trouvees),
        f"{len(axe.patches)} boîte(s) pour {len(trouvees)} zone(s)",
    )

    verifier(
        "chaque saut porte son numéro",
        [t.get_text() for t in axe.texts]
        == [str(i) for i in range(1, len(trouvees) + 1)],
    )

    # Un marqueur par saut, plus la courbe elle-même. Le marqueur se dessine
    # en points d'écran : c'est lui qui reste visible quel que soit le zoom.
    verifier(
        "un marqueur par saut, en plus de la courbe",
        len(axe.lines) == len(trouvees) + 1,
        f"{len(axe.lines)} tracé(s) pour {len(trouvees)} saut(s)",
    )

    # La boîte, elle, est en coordonnées de données et doit serrer le saut :
    # deux pas d'échantillonnage de part et d'autre, soit une heure pour une
    # série au pas de 15 minutes. Une boîte large resterait large en zoomant
    # et ses bords sortiraient de l'écran.
    pas_en_jours = 1 / 96

    simples = [boite for boite, zone in zip(axe.patches, trouvees)
               if not zone.get("events")]

    verifier(
        "la boîte serre le saut, à deux pas de part et d'autre",
        simples and all(
            abs(boite.get_width() - 4 * pas_en_jours) < 1e-9
            for boite in simples
        ),
        f"{len(simples)} boîte(s) simple(s) de "
        f"{simples[0].get_width() * 24:.1f} h" if simples else "aucune",
    )

    # Même les zones fusionnées, qui couvrent plusieurs sauts proches, doivent
    # rester sous la distance de fusion d'un jour, plus les marges.
    verifier(
        "aucune boîte ne dépasse la distance de fusion",
        max(boite.get_width() for boite in axe.patches) <= 1 + 4 * pas_en_jours,
        f"la plus large fait {max(b.get_width() for b in axe.patches) * 24:.1f} h",
    )

    # Les zones détaillées sont en trait plein, les autres en pointillé.
    pleins = [q for q in axe.patches if q.get_linestyle() == "-"]

    verifier(
        "les sauts détaillés se distinguent des autres",
        len(pleins) == detaillees,
        f"{len(pleins)} en trait plein sur {len(trouvees)}",
    )

    # La boîte doit encadrer le saut, pas la saison : sa hauteur reste petite
    # devant l'amplitude totale de la série.
    etendue = float(session.dataset.data["NLAGF1"].max()
                    - session.dataset.data["NLAGF1"].min())

    plus_haute = max(q.get_height() for q in axe.patches)

    verifier(
        "les boîtes encadrent le saut, pas la croissance",
        plus_haute < 0.25 * etendue,
        f"boîte la plus haute {plus_haute:.0f} pour une série de {etendue:.0f}",
    )

    plt_close(vue)

    # Les zooms reprennent la même numérotation.
    zooms = session.dataset.plot_detected_shifts(
        zones, "NLAGF1", max_plots=3
    )

    verifier(
        "les zooms sont numérotés comme les boîtes",
        [f.axes[0].get_title().split(" —")[0] for f in zooms]
        == ["Zone 1", "Zone 2", "Zone 3"],
    )

    for f in zooms:
        plt_close(f)

    # Sans saut détecté, pas de figure vide.
    verifier(
        "aucune vue d'ensemble s'il n'y a aucun saut",
        session.dataset.plot_shift_overview({"NLAGF1": []}, "NLAGF1") is None,
    )


def test_canevas_et_non_figure():
    """
    En rendu interactif, c'est le canevas qui doit être affiché.

    `display(figure)` n'émet qu'un `image/png` : le graphique s'affiche, mais
    fixe, sans barre d'outils et sans la moindre erreur pour l'expliquer.
    Seul `display(figure.canvas)` émet la vue widget interactive. C'est une
    régression invisible à l'œil du développeur et coûteuse à diagnostiquer :
    d'où ce test.
    """

    print("\nAffichage du canevas plutôt que de la figure")

    initial = ui._INTERACTIF
    vrai_display = ui.display

    recus = []

    def espion(objet):
        recus.append(objet)

    ui._INTERACTIF = True
    ui.display = espion
    ui._FIGURES_AFFICHEES.clear()

    try:
        figure = plt.figure()
        sortie = widgets.Output()

        ui._afficher_figure(sortie, figure)

        verifier(
            "un seul objet est affiché",
            len(recus) == 1,
            f"{len(recus)} objet(s)",
        )

        if recus:
            verifier(
                "c'est le canevas, pas la figure",
                recus[0] is figure.canvas,
                type(recus[0]).__name__,
            )

        verifier(
            "la figure reste ouverte",
            id(figure) in figures_vivantes(),
        )

        # La figure doit être rendue avant l'affichage : sans cela, le comm
        # du canevas s'ouvre avec une image vide et le premier graphique de
        # la session apparaît muet (il faut recliquer pour le voir).
        verifier(
            "la figure est dessinée avant l'affichage",
            not figure.stale,
        )

    finally:
        ui.display = vrai_display
        ui._INTERACTIF = initial
        for liste in ui._FIGURES_AFFICHEES.values():
            for f in liste:
                plt.close(f)
        ui._FIGURES_AFFICHEES.clear()

    # En rendu fixe, c'est bien la figure qui part à l'affichage, et elle est
    # refermée pour ne pas réapparaître en fin de cellule.
    recus.clear()
    ui.display = espion

    try:
        figure = plt.figure()
        ui._afficher_figure(widgets.Output(), figure)

        verifier(
            "en rendu fixe, c'est la figure qui est affichée",
            len(recus) == 1 and recus[0] is figure,
        )

        verifier(
            "et elle est refermée",
            id(figure) not in figures_vivantes(),
        )

    finally:
        ui.display = vrai_display


def test_figures_interactives():
    """
    En rendu interactif, les figures affichées doivent rester ouvertes, et
    celles du calcul précédent être fermées au calcul suivant.

    Une figure fermée perd son canevas et se fige en image : c'est ce que
    faisait `_afficher_figure`, qui fermait systématiquement. À l'inverse, ne
    jamais fermer laisserait s'accumuler les canevas de tous les clics.

    Le test force le mode interactif : la suite tourne sans notebook, donc
    `_INTERACTIF` y vaut False et c'est la branche du rendu fixe qui
    s'exécuterait.
    """

    print("\nCycle de vie des figures interactives")

    initial = ui._INTERACTIF
    ui._INTERACTIF = True
    ui._FIGURES_AFFICHEES.clear()

    try:
        session = charger("NLAGF1")
        panneau = ui.panneau_nettoyage(session)

        for curseur in descendre(panneau, widgets.FloatSlider):
            curseur.value = 24

        zones_max = [c for c in descendre(panneau, widgets.IntSlider)
                     if "Zones" in c.description][0]
        zones_max.value = 2

        detecter = bouton(panneau, "Détecter")

        cliquer(detecter)

        retenues = sum(len(v) for v in ui._FIGURES_AFFICHEES.values())

        verifier(
            "les figures restent ouvertes pour rester manipulables",
            retenues > 0,
            f"{retenues} figure(s) vivante(s)",
        )

        ouvertes = [f for liste in ui._FIGURES_AFFICHEES.values()
                    for f in liste]

        vivantes = figures_vivantes()

        verifier(
            "elles ne sont pas fermées",
            all(id(f) in vivantes for f in ouvertes),
        )

        anciennes = list(ouvertes)

        cliquer(detecter)

        verifier(
            "un second calcul ne les accumule pas",
            sum(len(v) for v in ui._FIGURES_AFFICHEES.values()) == retenues,
            f"{sum(len(v) for v in ui._FIGURES_AFFICHEES.values())} figure(s)",
        )

        vivantes = figures_vivantes()

        verifier(
            "les figures du calcul précédent sont bien fermées",
            not any(id(f) in vivantes for f in anciennes),
            f"{sum(id(f) in vivantes for f in anciennes)} ancienne(s) encore "
            "ouverte(s)",
        )

    finally:
        for liste in ui._FIGURES_AFFICHEES.values():
            for f in liste:
                plt.close(f)
        ui._FIGURES_AFFICHEES.clear()
        ui._INTERACTIF = initial


def test_invalidation_apres_nettoyage():
    """
    Nettoyer rend périmés les résultats des étapes suivantes.

    Les laisser en session ferait exporter des chiffres calculés sur des
    données qui n'existent plus.
    """

    print("\nInvalidation des étapes suivantes après nettoyage")

    session = charger()

    cliquer(bouton(ui.panneau_indicateurs(session), "Calculer"))

    panneau = ui.panneau_nettoyage(session)

    for curseur in descendre(panneau, widgets.FloatSlider):
        if "permanent" in curseur.description:
            curseur.value = 24

    cliquer(bouton(panneau, "Nettoyer"))

    verifier(
        "les indicateurs journaliers sont remis à zéro",
        session.serie().indicateurs is None,
    )


def test_indicateurs_ecophysiologiques():
    """
    GRO, TWD, TREX, Ω et la vitesse de croissance doivent se calculer et
    respecter leurs propriétés de définition.
    """

    print("\nIndicateurs écophysiologiques")

    session = charger()
    panneau = ui.panneau_ecophysio(session)

    liste = listes_de_variables(panneau)[0]
    liste.value = ("GRO", "TWD", "GRO_rate", "TREX", "omega")

    with CompteurDeFigures() as figures:
        cliquer(bouton(panneau, "Calculer"))

    table = session.serie().ecophysio

    verifier(
        "les cinq indicateurs sont calculés",
        table is not None and len(table.columns) == 5,
        str(list(table.columns)) if table is not None else "aucun",
    )

    verifier("un graphique par indicateur", len(figures.titres) == 5)

    if table is None:
        return

    # GRO est un maximum cumulé : il ne peut pas décroître.
    verifier(
        "GRO ne décroît jamais",
        bool((table["GRO"].diff().dropna() >= -1e-9).all()),
    )

    # TWD est l'écart entre GRO et le signal courant, donc positif ou nul.
    verifier("TWD reste positif ou nul", float(table["TWD"].min()) >= 0)

    # Ω est une fraction de jours.
    verifier(
        "Ω reste entre 0 et 1",
        float(table["omega"].min()) >= 0 and float(table["omega"].max()) <= 1,
    )

    # TREX se compte en jours entiers.
    verifier(
        "TREX est un nombre de jours entier",
        bool(np.allclose(table["TREX"].dropna() % 1, 0)),
        f"maximum {table['TREX'].max():.0f} jours",
    )


def test_role_de_la_fenetre():
    """
    La fenêtre ne doit agir que sur la vitesse de croissance et sur Ω.

    GRO, TWD et TREX n'en dépendent pas : GRO est un maximum cumulé, TWD son
    écart au signal, TREX un comptage de jours. Documenter le contraire, ou
    laisser croire que la fenêtre les change, induirait en erreur sur
    l'interprétation des résultats.
    """

    print("\nRôle de la fenêtre glissante")

    session = charger()

    sans_fenetre = [nom for nom in ui._INDICATEURS_ECOPHYSIO
                    if nom not in ui._ECOPHYSIO_AVEC_FENETRE]

    courte, _ = ui._calculer_ecophysio(
        session, list(ui._INDICATEURS_ECOPHYSIO), jours_fenetre=20
    )
    longue, _ = ui._calculer_ecophysio(
        session, list(ui._INDICATEURS_ECOPHYSIO), jours_fenetre=90
    )

    for nom in sans_fenetre:
        verifier(
            f"{nom} est insensible à la fenêtre",
            courte[nom].equals(longue[nom]),
        )

    for nom in ui._ECOPHYSIO_AVEC_FENETRE:
        verifier(
            f"{nom} change bien avec la fenêtre",
            not courte[nom].equals(longue[nom]),
        )

    # Une fenêtre large lisse : l'écart-type doit diminuer. C'est ce que dit
    # la note affichée sous le curseur, et c'est vérifiable.
    for nom in ui._ECOPHYSIO_AVEC_FENETRE:
        verifier(
            f"une fenêtre large lisse {nom}",
            longue[nom].std() < courte[nom].std(),
            f"écart-type {courte[nom].std():.3g} à 20 j "
            f"contre {longue[nom].std():.3g} à 90 j",
        )


def test_definitions_des_indicateurs():
    """
    Le tableau des définitions doit couvrir tous les indicateurs du menu,
    avec leur unité, et signaler ceux que la fenêtre commande.
    """

    print("\nDéfinitions des indicateurs écophysiologiques")

    html = ui._tableau_des_indicateurs().value

    absents = [nom for nom in ui._INDICATEURS_ECOPHYSIO
               if f"<code>{nom}</code>" not in html]

    verifier(
        "chaque indicateur du menu est documenté",
        not absents,
        f"absents : {absents}" if absents
        else f"{len(ui._INDICATEURS_ECOPHYSIO)} indicateurs documentés",
    )

    verifier(
        "l'unité de chacun est donnée",
        all(unite in html for (_, _, unite, _, _)
            in ui._INDICATEURS_ECOPHYSIO.values()),
    )

    verifier(
        "la dépendance à la fenêtre est signalée",
        html.count("dépend de la fenêtre") == len(ui._ECOPHYSIO_AVEC_FENETRE),
        f"{html.count('dépend de la fenêtre')} mention(s) pour "
        f"{len(ui._ECOPHYSIO_AVEC_FENETRE)} indicateur(s)",
    )

    verifier(
        "la source est citée",
        "Feuer" in html and "pce.15604" in html,
    )


def test_fenetre_trop_longue():
    """
    Une fenêtre plus longue que la série doit donner un message clair, pas
    une erreur de scipy.
    """

    print("\nFenêtre plus longue que la série")

    index = pd.date_range("2025-06-01", periods=96 * 20, freq="15min")

    courte = pd.DataFrame(
        {"capteur": np.linspace(0, 100, len(index))}, index=index
    )

    serie = ui.Serie(
        cle="essai / capteur",
        chemin="essai.csv",
        colonne="capteur",
        dataset=DendroDataset.from_dataframe(courte),
        unite="um",
        grandeur="diameter",
    )

    table, refus = ui._calculer_ecophysio(
        serie, ["GRO", "GRO_rate"], jours_fenetre=45
    )

    verifier(
        "la vitesse est écartée et GRO reste calculé",
        list(table.columns) == ["GRO"] and len(refus) == 1,
        refus[0] if refus else "aucun refus",
    )


def test_catalogue_sans_chargement():
    """
    L'inspection doit lister les mêmes séries qu'un chargement complet, sans
    charger le fichier.

    C'est ce qui permet de proposer les capteurs de dix fichiers sans les
    ouvrir : si la liste diffère de la vérité, l'utilisateur choisit des
    séries qui n'existent pas.
    """

    print("\nCatalogue des fichiers, sans chargement")

    import catalogue

    fichiers = [
        FICHIER,
        RACINE / "data" / "R0F0_B2_L2A2__92236418_2025_07_24_1.csv",
        RACINE / "data" / "450_O70_CH_2024_et_2025.xlsx",
    ]

    for fichier in fichiers:

        if not fichier.is_file():
            continue

        apercu = catalogue.apercu_fichier(fichier)

        with silence():
            complet = DendroDataset.load(fichier)

        verifier(
            f"{fichier.name} : l'aperçu liste les vraies séries",
            apercu["colonnes"] == list(complet.data.columns),
            f"{len(apercu['colonnes'])} série(s) annoncée(s), "
            f"{len(complet.data.columns)} réelle(s)",
        )

        # La colonne de dates doit être nommée : c'est elle qui sera relue
        # avec les séries demandées.
        verifier(
            f"{fichier.name} : la colonne de dates est reconnue",
            apercu["date"] is not None
            and apercu["date"] not in apercu["colonnes"],
            repr(apercu["date"]),
        )

        # Et le chargement sélectif doit redonner exactement cette colonne.
        voulue = apercu["colonnes"][-1]

        partiel = catalogue.lire_colonnes(fichier, [voulue], apercu["date"])

        verifier(
            f"{fichier.name} : le chargement sélectif ne ramène que la série "
            "demandée",
            list(partiel.columns) == [voulue]
            and len(partiel) == len(complet.data),
            f"{list(partiel.columns)}, {len(partiel)} lignes",
        )


def test_series_independantes():
    """
    Chaque série doit porter son propre jeu de données, à une seule colonne.

    C'est ce qui rend le nettoyage indépendant d'une série à l'autre : les
    seuils de détection des sauts sont propres à chaque capteur, et nettoyer
    l'une ne doit toucher aucune autre.
    """

    print("\nSéries indépendantes les unes des autres")

    session = charger_plusieurs(["NLAGF1", "NLT1", "RMT1"])

    verifier(
        "chaque série ne porte que sa colonne",
        all(list(s.dataset.data.columns) == [s.colonne]
            for s in session.series.values()),
        ", ".join(f"{s.cle} -> {list(s.dataset.data.columns)}"
                  for s in session.series.values()),
    )

    verifier(
        "toutes les séries chargées sont retenues et affichées d'office",
        list(session.selection) == list(session.series)
        and list(session.affichage) == list(session.series),
        f"{len(session.selection)} retenue(s), "
        f"{len(session.affichage)} affichée(s)",
    )

    # Nettoyer la série courante ne doit rien changer aux deux autres.
    session.courante = "dendro_pechers / NLT1"

    temoins = {
        cle: serie.dataset.data[serie.colonne].copy()
        for cle, serie in session.series.items()
    }

    panneau = ui.panneau_nettoyage(session)

    for curseur in descendre(panneau, widgets.FloatSlider):
        curseur.value = 24

    cliquer(bouton(panneau, "Nettoyer"))

    nettoyee = session.series["dendro_pechers / NLT1"]

    verifier(
        "la série nettoyée a bien changé",
        not nettoyee.dataset.data[nettoyee.colonne].equals(
            temoins["dendro_pechers / NLT1"]
        ),
    )

    intactes = [
        cle for cle, serie in session.series.items()
        if cle != "dendro_pechers / NLT1"
        and serie.dataset.data[serie.colonne].equals(temoins[cle])
    ]

    verifier(
        "les autres séries sont intactes",
        len(intactes) == 2,
        f"{len(intactes)} série(s) inchangée(s) sur 2",
    )

    verifier(
        "seule la série nettoyée est marquée comme telle",
        [s.cle for s in session.series.values() if s.nettoyee()]
        == ["dendro_pechers / NLT1"],
        str([s.cle for s in session.series.values() if s.nettoyee()]),
    )


def test_pas_de_temps_par_serie():
    """
    Deux séries venues de fichiers différents doivent garder chacune le pas
    de temps de son fichier.

    Un pas de temps partagé mettrait les vitesses de croissance de l'une à
    l'échelle de l'autre, d'un facteur deux ici, et sans rien signaler.
    """

    print("\nPas de temps propre à chaque fichier")

    AUTRE = RACINE / "data" / "450_O70_CH_2024_et_2025.xlsx"

    if not AUTRE.is_file():
        verifier("second fichier disponible", False, f"{AUTRE} absent")
        return

    session = charger_plusieurs(["NLAGF1"])

    with silence():
        session.ajouter_series(str(AUTRE), ["LVDT (mm)"], unite="mm")

    pas = {s.cle: s.dataset.points_per_day for s in session.series.values()}

    verifier(
        "chaque série garde le pas de son fichier",
        pas.get("dendro_pechers / NLAGF1") == 96
        and pas.get("450_O70_CH_2024_et_2025 / LVDT (mm)") == 48,
        str(pas),
    )

    verifier(
        "chaque série garde l'unité déclarée à son chargement",
        session.series["dendro_pechers / NLAGF1"].unite == "um"
        and session.series["450_O70_CH_2024_et_2025 / LVDT (mm)"].unite == "mm",
    )

    # Et les deux séries doivent cohabiter dans une même fenêtre de dates.
    premier, dernier = session.etendue()

    verifier(
        "l'étendue couvre les deux campagnes",
        premier.year <= 2024 and dernier.year >= 2025,
        f"du {premier:%Y-%m-%d} au {dernier:%Y-%m-%d}",
    )


def test_calcul_et_affichage_separes():
    """
    Le calcul porte sur la sélection, le tracé sur l'affichage.

    C'est la distinction qui permet de calculer douze séries une fois et de
    n'en regarder que trois, sans tout recalculer à chaque changement d'avis.
    """

    print("\nSéries calculées et séries affichées")

    session = charger_plusieurs(["NLAGF1", "NLT1", "RMT1"])

    panneau = ui.panneau_indicateurs(session)

    liste = listes_de_variables(panneau)[0]
    liste.value = ("median", "amplitude")

    affichage = menu_affichage(panneau)

    verifier(
        "le menu d'affichage propose les séries retenues",
        list(affichage.options) == list(session.selection)
        and list(affichage.value) == list(session.selection),
        str(affichage.options),
    )

    # Trois séries affichées : une figure par variable, trois courbes chacune.
    with CompteurDeFigures() as figures:
        cliquer(bouton(panneau, "Calculer"))

    verifier(
        "trois séries superposées sur une figure par variable",
        figures.titres and len(figures.titres) == 2
        and figures.courbes == [3, 3],
        f"{len(figures.titres)} figure(s), courbes {figures.courbes}",
    )

    verifier(
        "chaque série porte son propre tableau",
        all(s.indicateurs is not None and len(s.indicateurs.columns) == 2
            for s in session.series.values()),
    )

    # On réduit l'affichage sans toucher à la sélection : moins de courbes,
    # mais les résultats restent calculés pour les trois séries.
    affichage.value = ("dendro_pechers / NLT1",)

    with CompteurDeFigures() as figures:
        cliquer(bouton(panneau, "Calculer"))

    verifier(
        "réduire l'affichage réduit les courbes tracées",
        figures.courbes == [1, 1],
        f"courbes {figures.courbes}",
    )

    verifier(
        "mais les trois séries restent calculées",
        all(s.indicateurs is not None for s in session.series.values()),
        f"{sum(s.indicateurs is not None for s in session.series.values())} "
        "série(s) calculée(s) sur 3",
    )

    # Écarter une série de la sélection, en revanche, doit l'écarter du
    # calcul : elle n'a plus à être recalculée ni exportée.
    session.selection = ["dendro_pechers / NLAGF1"]

    for serie in session.series.values():
        serie.indicateurs = None

    cliquer(bouton(panneau, "Calculer"))

    calculees = [s.cle for s in session.series.values()
                 if s.indicateurs is not None]

    verifier(
        "une série écartée de la sélection n'est plus calculée",
        calculees == ["dendro_pechers / NLAGF1"],
        str(calculees),
    )


def test_retrait_de_series():
    """
    Retirer une série doit la faire disparaître de partout : mémoire,
    sélection, affichage et série courante.

    Une clé restée dans `selection` alors que la série n'existe plus ferait
    échouer le panneau suivant sur une erreur de dictionnaire.
    """

    print("\nRetrait de séries")

    session = charger_plusieurs(["NLAGF1", "NLT1"])

    session.courante = "dendro_pechers / NLT1"

    session.retirer_series(["dendro_pechers / NLT1"])

    verifier(
        "la série est retirée de la mémoire",
        list(session.series) == ["dendro_pechers / NLAGF1"],
        str(list(session.series)),
    )

    verifier(
        "et de la sélection comme de l'affichage",
        "dendro_pechers / NLT1" not in session.selection
        and "dendro_pechers / NLT1" not in session.affichage,
        f"sélection {session.selection}, affichage {session.affichage}",
    )

    verifier(
        "la série courante retombe sur une série existante",
        session.courante == "dendro_pechers / NLAGF1",
        repr(session.courante),
    )

    session.retirer_series(["dendro_pechers / NLAGF1"])

    verifier(
        "tout retirer laisse une session vide, sans série courante",
        not session.series and session.courante is None
        and not session.selection,
    )


def test_parcours_complet():
    """
    Les huit panneaux doivent s'enchaîner sans erreur, jusqu'à l'export.
    """

    print("\nParcours complet des huit panneaux")

    import tempfile

    session = charger()
    session.date_debut = pd.Timestamp("2025-06-01")
    session.date_fin = pd.Timestamp("2025-11-30")

    panneau = ui.panneau_nettoyage(session)

    for curseur in descendre(panneau, widgets.FloatSlider):
        curseur.value = 40

    cliquer(bouton(panneau, "Détecter"))
    cliquer(bouton(panneau, "Nettoyer"))

    cliquer(bouton(ui.panneau_indicateurs(session), "Calculer"))
    cliquer(bouton(ui.panneau_ecophysio(session), "Calculer"))
    cliquer(bouton(ui.panneau_lissage(session), "Ajuster"))

    verifier("le modèle GAM est ajusté", session.serie().ajustement is not None)

    cliquer(bouton(ui.panneau_croissance(session), "Calculer"))

    verifier(
        "les dates de croissance sont trouvées",
        session.serie().dates_croissance is not None,
        str(session.serie().dates_croissance),
    )

    with tempfile.TemporaryDirectory() as dossier:

        panneau = ui.panneau_export(session)

        for champ in descendre(panneau, widgets.Text):
            if "Dossier" in champ.description:
                champ.value = dossier

        for case in descendre(panneau, widgets.Checkbox):
            case.value = True

        cliquer(bouton(panneau, "Exporter"))

        ecrits = sorted(p.name for p in Path(dossier).iterdir())

        verifier(
            "les indicateurs écophysiologiques sont exportés",
            any("ecophysiologie" in nom for nom in ecrits),
            f"{len(ecrits)} fichier(s)",
        )


def test_parcours_multiseries():
    """
    Les huit panneaux doivent s'enchaîner sur plusieurs séries à la fois,
    jusqu'à l'export, qui produit un jeu de fichiers par série.

    C'est le garde-fou du multi-séries : tout le reste peut passer alors que
    la chaîne complète casse sur la deuxième série.
    """

    print("\nParcours complet sur trois séries")

    import tempfile

    session = charger_plusieurs(["NLAGF1", "NLT1", "RMT1"])
    session.date_debut = pd.Timestamp("2025-06-01")
    session.date_fin = pd.Timestamp("2025-11-30")

    # Nettoyage, série par série : c'est le seul panneau qui ne boucle pas.
    panneau = ui.panneau_nettoyage(session)

    for curseur in descendre(panneau, widgets.FloatSlider):
        curseur.value = 40

    for cle in list(session.series):
        session.courante = cle
        cliquer(bouton(panneau, "Nettoyer"))

    verifier(
        "les trois séries ont été nettoyées",
        all(s.nettoyee() for s in session.series.values()),
        f"{sum(s.nettoyee() for s in session.series.values())} sur 3",
    )

    cliquer(bouton(ui.panneau_indicateurs(session), "Calculer"))
    cliquer(bouton(ui.panneau_ecophysio(session), "Calculer"))

    panneau_lissage = ui.panneau_lissage(session)

    cliquer(bouton(panneau_lissage, "Ajuster"))

    verifier(
        "chaque série a son propre ajustement GAM",
        all(s.ajustement is not None for s in session.series.values())
        and len({id(s.ajustement) for s in session.series.values()}) == 3,
        f"{sum(s.ajustement is not None for s in session.series.values())} "
        "ajustement(s) sur 3",
    )

    # « Retracer » ne doit rien recalculer : les ajustements doivent être les
    # mêmes objets après coup.
    avant = {cle: id(s.ajustement) for cle, s in session.series.items()}

    menu = menu_affichage(panneau_lissage)
    menu.value = ("dendro_pechers / NLT1",)

    with CompteurDeFigures() as figures:
        cliquer(bouton(panneau_lissage, "Retracer"))

    verifier(
        "« Retracer » ne trace que la série demandée, sans recalculer",
        len(figures.titres) == 1
        and {cle: id(s.ajustement) for cle, s in session.series.items()} == avant,
        f"{len(figures.titres)} figure(s)",
    )

    cliquer(bouton(ui.panneau_croissance(session), "Calculer"))

    verifier(
        "les dates sont trouvées pour les trois séries",
        all(s.dates_croissance is not None for s in session.series.values()),
        ", ".join(
            f"{s.cle} : {list(s.dates_croissance.values())[0]}"
            for s in session.series.values()
            if s.dates_croissance
        ),
    )

    with tempfile.TemporaryDirectory() as dossier:

        panneau = ui.panneau_export(session)

        for champ in descendre(panneau, widgets.Text):
            if "Dossier" in champ.description:
                champ.value = dossier

        for case in descendre(panneau, widgets.Checkbox):
            case.value = True

        cliquer(bouton(panneau, "Exporter"))

        ecrits = sorted(p.name for p in Path(dossier).iterdir())

        verifier(
            "l'export produit un jeu de fichiers par série",
            len(ecrits) == 12
            and all(any(colonne in nom for nom in ecrits)
                    for colonne in ("NLAGF1", "NLT1", "RMT1")),
            f"{len(ecrits)} fichier(s) : {', '.join(ecrits[:3])}…",
        )


# ---------------------------------------------------------------------------
# Exécution
# ---------------------------------------------------------------------------

def principal():

    if not FICHIER.is_file():
        print(f"Fichier de test absent : {FICHIER}")
        print("Les tests ont besoin de ce jeu de données.")
        return 1

    print(f"Tests de l'outil dendrométrique — jeu de données {FICHIER.name}")

    for test in (
        test_pas_de_temps,
        test_pas_de_temps_panneau,
        test_actualisation_capteurs,
        test_accord_detection_nettoyage,
        test_seuil_permanent_operant,
        test_etalement_desactive,
        test_choix_des_variables,
        test_variables_de_cycle_et_decalage,
        test_signe_du_decalage,
        test_effet_du_decalage_affiche,
        test_definitions_affichees,
        test_vue_densemble_des_sauts,
        test_canevas_et_non_figure,
        test_figures_interactives,
        test_invalidation_apres_nettoyage,
        test_indicateurs_ecophysiologiques,
        test_role_de_la_fenetre,
        test_definitions_des_indicateurs,
        test_fenetre_trop_longue,
        test_catalogue_sans_chargement,
        test_series_independantes,
        test_pas_de_temps_par_serie,
        test_calcul_et_affichage_separes,
        test_retrait_de_series,
        test_parcours_complet,
        test_parcours_multiseries,
    ):
        test()

    echecs = [nom for nom, ok in _resultats if not ok]

    print()
    print("-" * 70)

    if echecs:
        print(f"{len(echecs)} échec(s) sur {len(_resultats)} vérifications :")
        for nom in echecs:
            print(f"  - {nom}")
        return 1

    print(f"Les {len(_resultats)} vérifications passent.")
    return 0


if __name__ == "__main__":
    sys.exit(principal())
