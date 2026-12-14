"""
Ce qu'est une série, et l'état partagé qui en porte plusieurs.

Ce module ne connaît **aucune interface**. Ni ipywidgets, ni Streamlit, ni
matplotlib : il ne manipule que des `DendroDataset` et des DataFrames. C'est
ce qui permet au notebook d'équipe et à l'application Streamlit de travailler
sur les mêmes notions sans que l'un dépende de l'autre.

`Serie` et `Session` vivaient dans `dendro_ui.py`, qui est le fichier du
notebook. Les y laisser aurait obligé la seconde interface soit à importer
tout ipywidgets pour s'en servir, soit à redéfinir « une série » de son côté —
et deux définitions finissent toujours par diverger. Le déplacement est une
pure translation : `dendro_ui.py` réimporte les deux classes, et la suite de
tests du notebook le vérifie.
"""

from catalogue import apercu_fichier, cle_serie, lire_colonnes
from DendroDataset import DendroDataset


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

    def __init__(self, cle, chemin, colonne, dataset, unite, grandeur, rang=0):

        self.cle = cle
        self.chemin = chemin
        self.colonne = colonne
        self.dataset = dataset
        self.unite = unite
        self.grandeur = grandeur

        # Numéro d'ordre attribué au chargement et jamais réattribué. Il sert
        # aux interfaces à donner à chaque série une couleur qui lui reste :
        # masquer une courbe ne doit pas repeindre les autres, sans quoi on
        # croit lire une série alors qu'on en lit une autre. Le notebook ne
        # s'en sert pas ; il est là pour que les deux interfaces puissent.
        self.rang = rang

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

        # Compteur des rangs distribués aux séries. Il n'est jamais remis à
        # zéro, même après un retrait : deux séries successives ne doivent
        # pas hériter du même rang, donc de la même couleur.
        self._rang_suivant = 0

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

            # Une série rechargée garde son rang, donc sa couleur : on la
            # recharge pour repartir de données propres, pas pour la voir
            # changer d'aspect sur les graphiques.
            if cle in self.series:
                rang = self.series[cle].rang
            else:
                rang = self._rang_suivant
                self._rang_suivant += 1

            self.series[cle] = Serie(
                cle=cle,
                chemin=chemin,
                colonne=colonne,
                dataset=dataset,
                unite=unite,
                grandeur=grandeur,
                rang=rang,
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


