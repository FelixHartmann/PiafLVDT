"""
Les catalogues d'indicateurs, et leur calcul.

Ces dictionnaires sont la **source unique** : le menu d'une interface, son
tableau de définitions, les étiquettes d'axes et le choix des fonctions à
appeler en découlent tous. Ajouter une variable se fait donc en une seule
entrée ; la documenter ailleurs la ferait dériver.

Ils vivaient dans `dendro_ui.py`, le fichier du notebook. Les y laisser
aurait obligé l'application web à en tenir une copie — et une source unique
recopiée n'est plus une source unique. Le module ne connaît aucune
interface, comme `series.py`.

`dendro_ui.py` réimporte tout sous les anciens noms privés, de sorte que le
notebook et sa suite de tests ne voient aucune différence.
"""

import pandas as pd


VARIABLES_JOURNALIERES = {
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
VARIABLES_AVEC_HEURES = ("hour_min", "hour_max")

# Les variables issues du cycle journalier ne sont alignées sur les
# statistiques que si celles-ci portent aussi sur le jour calendaire entier.
VARIABLES_CYCLE = tuple(
    nom for nom, (_, _, origine) in VARIABLES_JOURNALIERES.items()
    if origine == "cycle"
)

# Libellés d'axe, pour que les graphiques se lisent sans connaître les noms
# de colonnes du code.
# Les variables journalières reprennent le libellé du catalogue : le menu et
# les axes des graphiques portent ainsi le même nom, et aucune liste séparée
# ne peut dériver de l'autre.
ETIQUETTES = {
    nom: libelle
    for nom, (libelle, _, _) in VARIABLES_JOURNALIERES.items()
}

# Deux précisions d'unité qui n'ont pas leur place dans un libellé de menu.
ETIQUETTES["Dephasage"] = "Déphasage min − max (heures)"
ETIQUETTES["hour_min"] = "Heure du minimum (h)"
ETIQUETTES["hour_max"] = "Heure du maximum (h)"

# Indicateurs écophysiologiques (étape 5). GRO, TWD et la vitesse héritent de
# l'unité du fichier de mesures, que l'outil ne cherche pas à deviner.
ETIQUETTES.update({
    "GRO": "GRO — croissance irréversible (unité du fichier)",
    "TWD": "TWD — déficit hydrique du tronc (unité du fichier)",
    "GRO_rate": "Vitesse de croissance (unité du fichier / jour)",
    "TREX": "TREX — durée de récupération (jours)",
    "omega": "Ω — fraction de jours en expansion",
})



def ajouter_dephasage(cycle):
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


INDICATEURS_ECOPHYSIO = {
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
ECOPHYSIO_AVEC_FENETRE = tuple(
    nom for nom, (_, _, _, _, fenetre) in INDICATEURS_ECOPHYSIO.items()
    if fenetre
)



def calculer_ecophysio(serie_choisie, noms, jours_fenetre):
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

        journalier = INDICATEURS_ECOPHYSIO[nom][3]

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



def calculer_journaliers(serie, voulues_stats, voulues_cycle, decalage=0,
                         debut=None, fin=None):
    """
    Le tableau journalier d'une série : statistiques et cycle réunis.

    Les variables viennent de deux fonctions de calcul distinctes
    (`compute_daily_values` et `compute_daily_cycle_metrics`), mais ce
    découpage est une affaire d'implémentation : il n'a pas à remonter dans
    une interface. On appelle l'une, l'autre ou les deux selon ce qui est
    demandé, et le résultat tient dans un seul tableau indexé par date.

    Parameters
    ----------
    voulues_stats : list of str
        Variables d'origine « stats », qui suivent l'heure de début de
        journée.
    voulues_cycle : list of str
        Variables d'origine « cycle », qui se calculent de minuit à minuit.
        L'appelant doit les avoir écartées si `decalage` n'est pas nul : les
        réunir avec des statistiques décalées donnerait une jointure bancale,
        avec des trous invisibles.
    decalage : int
        Heure à laquelle commence la journée, de 0 à 23.
    """

    morceaux = []

    if voulues_stats:

        # Les heures du minimum et du maximum demandent un parcours jour par
        # jour : on ne les calcule que si elles sont demandées.
        avec_heures = any(v in VARIABLES_AVEC_HEURES for v in voulues_stats)

        statistiques = serie.dataset.compute_daily_values(
            names=[serie.colonne],
            shift=decalage,
            return_hours=avec_heures,
        )[serie.colonne]

        morceaux.append(statistiques[voulues_stats])

    if voulues_cycle:

        cycle = ajouter_dephasage(
            serie.dataset.compute_daily_cycle_metrics(serie.colonne)
        )

        morceaux.append(
            cycle.set_index(pd.to_datetime(cycle["date"]))[voulues_cycle]
        )

    # axis=1 aligne sur les dates ; les deux sources partagent l'index
    # journalier dès lors qu'on est sur le jour calendaire entier.
    table = pd.concat(morceaux, axis=1)

    # On rétablit l'ordre du catalogue, que la concaténation ne respecte pas.
    table = table[[v for v in VARIABLES_JOURNALIERES if v in table.columns]]

    if debut is not None or fin is not None:
        table = table.loc[debut:fin]

    return table
