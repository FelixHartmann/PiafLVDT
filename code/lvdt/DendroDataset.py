from pathlib import Path
from io_utils import (prepare_dataframe, read_csv_safe, convert_numeric_string_columns,
                      deduce_points_per_day)
from preprocessing import (
    detect_permanent_shifts_only,
    detect_needle_shifts,
    estimate_shift_threshold,
    merge_shift_zones,
    plot_detected_shifts,
    plot_shift_overview,
    zoom,
    clean_lvdt_data,
    fix_time_index,
    remove_transient_needle_shifts,
    remove_permanent_needle_shifts,
    remove_columns,
    rename_columns    
)

import pandas as pd 
from conversion import (
    convert_to_diameter,
    convert_units_to_um
)
from analysis import (
    compute_daily_values,
    compute_semidaily_values,
    compute_noon_noon_values,
    compute_daily_cycle_metrics,
    fit_growth_rate,
    fit_noise,
    growth_rate_summary,
    correlation_report,
    plot_correlation
    )




from plot_utils import (
    plot,
    plot_overlay,
    plot_daily_cycle_amplitude,
    plot_fit,
    plot_rate_curve,
    plot_noise,
    plot_savgol_window_curve
)
from growth import (get_dates_of_growth_start_and_stop,
                    get_dates_of_growth_start_and_stop_pygam,
                    growth_rate_summary_pygam,
                    normalize_daily_series,
                    put_start_stop_dates_in_dataframe,
                    write_start_stop_dates_in_csv)
from freezing import analyse_freezing_event
from spline import(compute_smoothing_spline, get_smoothing_splines, plot_smoothing_spline, plot_growth_rate, plot_splines_comparison, plot_growth_rates_comparison, plot_growth_rate_candidates, plot_smoothing_sweep, plot_smoothing_candidates)
from dendro import dendro
from export_utils import write_dict_in_csv
import matplotlib.pyplot as plt
import numpy as np
from choix_smooth import evaluate_spline_smoothing
from choix_de_fenetres import evaluate_savgol_windows, evaluate_growth_window, find_knee

from gcv_pygam import (
    evaluate_gcv_pygam,
    evaluate_spline_gcv,
    evaluate_gcv_pygam2,
    local_pygam,
    fit_pygam_window)

from Savitzky_Golay import savitzky_golay_smoothing

class DendroDataset:
    """
    Classe principale de l'API dendrométrique.

    Cette classe encapsule :
        - chargement des données
        - nettoyage temporel
        - correction des sauts transients
        - correction des sauts permanents
        - calcul des indicateurs
        - visualisation
        - export CSV
    """

    def __init__(
        self,
        data,
        units='um',
        metric='diameter',
        initial_diameter_in_mm=0,
        points_per_day=None
    ):

        # `points_per_day` commande le pas des fenêtres glissantes et la mise
        # à l'échelle des dérivées (mm/jour). Une valeur fausse décale tous les
        # taux de croissance sans rien signaler, d'où la déduction à partir de
        # l'index plutôt qu'une valeur par défaut.
        if points_per_day is None:
            points_per_day = deduce_points_per_day(data)

        self.points_per_day = points_per_day

        # nom de la série
        self.name = data.name if hasattr(data, 'name') else None

        # données de travail
        self.data = data.copy()

        # Version avant toute conversion (unités, géométrie). Les chargeurs
        # qui appliquent une unité par défaut (load) et l'interface, qui
        # reconstruit l'objet avec l'unité choisie par l'utilisateur, doivent
        # repartir de là — jamais de `self.data`, déjà converti.
        self.raw_data = data.copy()

        self._dendro_cache = {}

        # conversion unités
        self.data = convert_units_to_um(
        self.data,
        units
        )

        # conversion géométrique
        self.data = convert_to_diameter(
        self.data,
        metric,
        initial_diameter_in_mm
        )

        # sauvegarde version originale
        self.original_data = self.data.copy()

        # mémorisation des NaN d'origine
        self.na_flags = self.data.isna()

        # début / fin réels des mesures
        self.start = data.first_valid_index()
        self.end = data.last_valid_index()

        # Colonnes ayant subi le nettoyage des sauts d'aiguille, avec le détail
        # du dernier nettoyage appliqué à chacune (seuils, pas de temps et
        # nombre de corrections). Sert à tracer quelles colonnes du jeu de
        # données ont réellement été nettoyées, puis à l'export. Vide au départ
        # et réinitialisé par `reset`.
        self.cleaned_columns = {}


    def get_series(
        self,
        column
    ):
        """
        Renvoie l'objet `dendro` d'une colonne, pour les indicateurs
        écophysiologiques (GRO, TWD, TREX, omega…).

        Les objets sont mis en cache et le cache est vidé par
        `_invalidate_dendro_cache` à chaque modification de `self.data`.

        Pas de paramètre d'unité ni de métrique ici, volontairement :
        `__init__` a déjà converti les données en diamètre et en micromètres.
        Repasser les unités de l'utilisateur appliquerait la conversion une
        seconde fois.
        """

        if column not in self.data.columns:

            raise ValueError(
                f"Colonne '{column}' introuvable."
                f"Colonnes disponibles : {list(self.data.columns)}"
            )

        if column not in self._dendro_cache:

            self._dendro_cache[column] = dendro(
                self.data[column],
                units="um",
                metric="diameter",
                points_per_day=self.points_per_day
            )

        return self._dendro_cache[column]
    # =====================================================
    # LOADING
    # =====================================================

    @classmethod
    def load(
        cls,
        source_file
    ):
        """
        Charge n'importe quel fichier
        et retourne un objet Data.
        """

        ext = Path(
            source_file
        ).suffix.lower()

        if ext in [
            ".csv",
            ".txt",
            ".dat"
        ]:

            df = read_csv_safe(
                source_file,
                sep=None,
                decimal=",",
                engine="python"
            )

        elif ext in [
            ".xlsx",
            ".xls"
        ]:

            df = pd.read_excel(source_file)
            df = convert_numeric_string_columns(df)

        else:

            raise ValueError(
                f"Format non supporté : {ext}"
            )

        df = prepare_dataframe(df)
        #print(df['Temps'].head(10))
        print(type(df.index))          # doit afficher <class 'pandas.core.indexes.datetimes.DatetimeIndex'>
        print(df.columns)               # la colonne date ne doit plus apparaître ici
        print(df.dtypes)  
        print(df.head())

        return cls(df)

    
    
    # =====================================================
    # IMPORT
    # =====================================================

    @classmethod
    def from_dataframe(
        cls,
        dataframe
    ):

        return cls(dataframe)

    # =====================================================
    # GETTERS
    # =====================================================

    def get_dataframe(self):

        return self.data

    def _invalidate_dendro_cache(self):
        """
        Vide le cache des objets dendro.

        À appeler après toute modification de `self.data`. Sans cela, les
        indicateurs GRO, TWD et TREX resteraient calculés sur la série
        d'avant le nettoyage, sans aucun signe visible.
        """

        self._dendro_cache.clear()

    def reset(self):

        self.data = self.original_data.copy()

        # Les objets dendro mis en cache ont été construits sur l'ancienne
        # série : les conserver donnerait des indicateurs calculés sur des
        # données qui n'existent plus.
        self._dendro_cache.clear()

        # La série revient à son état d'origine : aucune colonne n'est plus
        # nettoyée, on efface donc la trace du nettoyage.
        self.cleaned_columns.clear()

        return self

    def copy(self):

        return DendroDataset(
            self.data.copy()
        )
    
    # ca on aura besoin que si on laisse classe dendro comme elle est on fait renvoyer objet dendro avc une colonne donné 
    #plus tard on laisse user choisit la colonne
    '''def get_series(self, name):
        """
        Retourne un objet dendro associé
        à une colonne du DataFrame.
        """

        return dendro(
            self.data[name]
        )'''

    # =====================================================
    # VISUALISATION
    # =====================================================
    def zoom(
        self,
        start=None,
        end=None,
        columns=None
    ):

        # preprocessing.zoom attend le dataset lui-même, pas son DataFrame.
        return zoom(
            self,
            start=start,
            end=end,
            columns=columns
        )
    
    def plot_original(self, columns=None, start_date=None, end_date=None,
                      title='Données brutes — avant tout traitement'):
        """Affiche les données brutes d'origine (avant tout nettoyage)."""
        plot(
            self.original_data,
            columns=columns,
            start_date=start_date,
            end_date=end_date,
            title=title,
        )
        return self

    def plot_raw(self, columns=None, start_date=None, end_date=None,
                 title='Données après nettoyage'):
        """Affiche les données de travail actuelles (après nettoyage éventuel)."""
        plot(
            self.data,
            columns=columns,
            start_date=start_date,
            end_date=end_date,
            title=title,
        )
        return self

    def plot_overlay(
        self,
        series_dict,
        start=None,
        end=None,
        xlabel="Date",
        ylabel="Increment (µm)",
        title="",
        figsize=(14, 6),
    ):
        return plot_overlay(
            series_dict,
            start=start,
            end=end,
            xlabel=xlabel,
            ylabel=ylabel,
            title=title,
            figsize=figsize,
        )

    # =====================================================
    # PREPROCESSING
    # =====================================================

    def detect_needle_shifts(
        self,
        names,
        transient_kwargs=None,
        permanent_kwargs=None,
        context_before="3D",
        context_after="7D",
        merge_distance="1D"
    ):
        return detect_needle_shifts(
            self,
            names=names,
            transient_kwargs=transient_kwargs,
            permanent_kwargs=permanent_kwargs,
            context_before=context_before,
            context_after=context_after,
            merge_distance=merge_distance
        )
    def plot_shift_overview(
        self,
        zones,
        name,
        max_details=None
    ):
        """
        Série entière, chaque saut détecté encadré et numéroté.
        """

        return plot_shift_overview(
            self.data,
            zones,
            name,
            max_details=max_details
        )

    def plot_detected_shifts(
        self,
        zones,
        name,
        max_plots=None
    ):
        return plot_detected_shifts(
            self.data,
            zones,
            name,
            max_plots=max_plots
        )


    def fix_time_index(
        self,
        freq="15min"
    ):

        self.data = fix_time_index(
            self.data,
            freq=freq
        )


        self._invalidate_dendro_cache()

        return self

    def remove_transient_shifts(
        self,
        columns,
        min_shift=35,
        search_range=1
    ):

        self.data = remove_transient_needle_shifts(
            self.data,
            columns,
            min_shift=min_shift,
            search_range=search_range
        )


        self._invalidate_dendro_cache()

        return self
    
    def estimate_shift_threshold(
    self,
    data
    ):
        """
        Repères sur la distribution des écarts entre points successifs.

        Sert à choisir un seuil de nettoyage en connaissance de cause, pas à
        le fixer automatiquement : voir `preprocessing.estimate_shift_threshold`.

        Parameters
        ----------
        data : pandas.Series
            Série à analyser.

        Returns
        -------
        dict
            {'q99': ..., 'q999': ..., 'max': ...}
        """


        y = data.dropna()
        return estimate_shift_threshold(y)

    def remove_permanent_shifts(
        self,
        columns,
        min_one_step_shift=70,
        min_two_steps_shift=None,
        search_range=1
    ):
        """
        Retire les sauts permanents d'une ou plusieurs colonnes.

        `min_two_steps_shift=None` désactive la branche « étalement », comme
        pour `clean` : c'est le réglage retenu depuis octobre 2026. Lui passer
        un nombre la réactive.
        """

        self.data = remove_permanent_needle_shifts(
            self.data,
            columns,
            min_one_step_shift=min_one_step_shift,
            min_two_steps_shift=min_two_steps_shift,
            search_range=search_range
        )


        self._invalidate_dendro_cache()

        return self

    def _record_cleaning(
    self,
    columns,
    rapport,
    transient_threshold=35,
    permanent_threshold=70,
    freq="15min",
    ):
        """
        Trace, dans `self.cleaned_columns`, le nettoyage de sauts appliqué aux
        colonnes visées.

        Pour chaque colonne, enregistre les seuils utilisés, le pas de temps et
        le nombre de corrections transitoires et permanentes réellement
        appliquées. C'est cette métadonnée qui permet de savoir, sur le jeu de
        données (et à l'export), quelles colonnes ont été nettoyées.
        """

        if isinstance(columns, str):
            columns = [columns]

        for column in columns:

            corrections_transitoires = rapport.get("transient", {}).get(column, {})
            corrections_permanentes = rapport.get("permanent", {}).get(column, {})

            self.cleaned_columns[column] = {
                "transient_threshold": transient_threshold,
                "permanent_threshold": permanent_threshold,
                "freq": freq,
                "transient_corrections": len(corrections_transitoires),
                "permanent_corrections": len(corrections_permanentes),
            }

    def clean(
    self,
    columns,
    transient_threshold=35,
    permanent_threshold=70,
    two_steps_threshold=None,
    freq="15min",
    report=False,
    ):
        """
        Nettoie les séries : index temporel régulier, puis retrait des sauts
        d'aiguille transitoires et permanents.

        Parameters
        ----------
        columns : str or list of str
            Colonnes à nettoyer.
        transient_threshold : float, default 35
            Seuil des sauts transitoires.
        permanent_threshold : float, default 70
            Seuil des sauts permanents en un pas de temps.
        two_steps_threshold : float or None, default None
            Seuil de la branche « étalement » sur deux pas de temps. None la
            désactive, ce qui est le réglage retenu : elle déclenchait sur les
            variations rapides du dégel. Lui passer un nombre la réactive.
        freq : str, default "15min"
            Pas de temps de la grille reconstruite.
        report : bool, default False
            Si True, renvoie (self, rapport) au lieu de self, le rapport
            donnant les corrections appliquées par type et par date.

            Le nettoyage est en outre tracé dans `self.cleaned_columns`
            (colonnes visées, seuils et nombre de corrections), quel que soit
            `report`.

        Returns
        -------
        DendroDataset, ou (DendroDataset, dict) si report=True
        """

        # Le rapport est demandé systématiquement, même quand `report` est
        # False : il sert à tracer quelles colonnes ont été nettoyées et avec
        # quels seuils, indépendamment de la valeur retournée.
        self.data, rapport = clean_lvdt_data(
            self.data,
            columns=columns,
            transient_threshold=transient_threshold,
            permanent_threshold=permanent_threshold,
            two_steps_threshold=two_steps_threshold,
            freq=freq,
            report=True
        )

        self._record_cleaning(
            columns,
            rapport,
            transient_threshold=transient_threshold,
            permanent_threshold=permanent_threshold,
            freq=freq,
        )

        self._invalidate_dendro_cache()

        if report:
            return self, rapport

        return self
    
    def remove_columns(self, columns):
        """
        Supprime des colonnes du dataset.
        """

        self.data = remove_columns(
            self.data,
            columns
        )


        self._invalidate_dendro_cache()

        return self
    
    def rename_columns(self, mapping):
        """
        Renomme les colonnes du dataset.
        """

        self.data = rename_columns(
            self.data,
            mapping
        )


        self._invalidate_dendro_cache()

        return self

    # =====================================================
    # ANALYSIS
    # =====================================================

    def compute_daily_values(
        self,
        names,
        frequence="24h",
        shift=0,
        return_hours=False
    ):

        return compute_daily_values(
            self.data,
            names,
            frequence=frequence,
            shift=shift,
            return_hours=return_hours
        )

    def compute_semidaily_values(
        self,
        names
    ):

        return compute_semidaily_values(
            self.data,
            names
        )

    def compute_noon_noon_values(
        self,
        names,
        return_hours=False
    ):

        return compute_noon_noon_values(
            self.data,
            names,
            return_hours=return_hours
        )

    def compute_daily_cycle_metrics(self, name):
        """
        Calcule les indicateurs du cycle journalier
        pour une série du dataset.

        Parameters
        ----------
        name : str
            Nom de la colonne à analyser.

        Returns
        -------
        pandas.DataFrame
            Indicateurs journaliers.
        """

        if name not in self.data.columns:
            raise ValueError(
                f"La série '{name}' n'existe pas dans le dataset."
            )

        return compute_daily_cycle_metrics(
            self.data.index,
            self.data[name].values
        )
    def plot_daily_cycle_amplitude(
        self,
        daily_raw,
        column,
        start=None,
        end=None,
    ):
        return plot_daily_cycle_amplitude(
            self.data,
            daily_raw,
            column,
            start=start,
            end=end,
        )
    
    
    def evaluate_smoothing(
        self,
        column,
        data="raw",
        smooth_values = np.logspace(-5, -2, 30),
        nlags=20      
    ):

        if data == "raw":

            x = np.arange(len(self.data))
            y = self.data[column].to_numpy()

        elif data == "median":

            daily = self.compute_daily_values(names=[column])

            y = daily[column]["median"].to_numpy()
            x = np.arange(len(y))

        else:
            raise ValueError(
                "data must be either 'raw' or 'median'."
            )

        return evaluate_spline_smoothing(
            x=x,
            y=y,
            smooth_values=smooth_values,
            nlags=nlags
        )
    def evaluate_gcv_pygam(
        self,
        column,
        lam_values=np.logspace(-4, 2, 60)
    ):

        x = np.arange(len(self.data))

        y = self.data[column].to_numpy()

        return evaluate_gcv_pygam(
            x,
            y,
            lam_values=lam_values
        )
    def evaluate_gcv(
        self,
        column,
        smooth_values = np.linspace(2e7, 2e8, 20)
    ):

        x = np.arange(len(self.data))

        y = self.data[column].to_numpy()

        return evaluate_spline_gcv(
            x=x,
            y=y,
            smooth_values=smooth_values
        )
    def evaluate_gcv_pygam2(
        self,
        column=None,
        x=None,
        y=None,
        n_splines=None,
        year=None,
        data=None
    ):
        """
        Évalue un modèle PyGAM.

        Deux possibilités :
        1. Fournir x et y explicitement.
        2. Fournir seulement column, pour utiliser les données du dataset,
           ou celles passées dans `data`.
        """

        # -------------------------------------------------
        # Cas 1 : x et y fournis explicitement
        # -------------------------------------------------

        if x is not None or y is not None:

            if x is None or y is None:
                raise ValueError(
                    "x et y doivent être fournis ensemble."
                )

            return evaluate_gcv_pygam2(
                x,
                y,
                n_splines=n_splines,
                year=year
            )

        # -------------------------------------------------
        # Cas 2 : utilisation des données du dataset
        # -------------------------------------------------

        if column is None:
            raise ValueError(
                "Fournir soit column, soit x et y."
            )

        if data is None:
            data = self.data

        x = data.index
        y = data[column].to_numpy()

        return evaluate_gcv_pygam2(
            x,
            y,
            n_splines=n_splines,
            year=year
        )
    def local_pygam(
        self,
        name,
        window_days=7,
        overlap_days=3,
    ):
        """
        Applique un lissage PyGAM local sur une série du dataset.
        """

        if name not in self.data.columns:
            raise ValueError(
                f"La série '{name}' n'existe pas dans le dataset."
            )

        return local_pygam(
            self.data[name],
            window_days=window_days,
            overlap_days=overlap_days,
        )
    
    
    def evaluate_savgol_windows(
    self,
    data,
    year=None,
    windows=range(5, 61, 2),
    polyorder=3
    ):
        """
        Evaluate Savitzky-Golay window sizes.

        Parameters
        ----------
        data : Series
            Signal à analyser.

        year : int or None
            Si None, utilise toutes les données.
        """

        if year is None:
            y = data.dropna().to_numpy()
        else:
            y = (
                data.loc[data.index.year == year]
                .dropna()
                .to_numpy()
            )

        return evaluate_savgol_windows(
            y=y,
            windows=windows,
            polyorder=polyorder
        )
    

    def evaluate_growth_window(
        self,
        daily_values,
        year,
        name,
        column="median",
        windows=range(1, 31)
    ):
        """
        Evaluate the minimum number of days required
        for the growth signal to dominate the noise.

        Parameters
        ----------
        daily_values : dict
            Output of compute_daily_values().
        year : int
            Year to analyse.
        name : str
            Variable name.
        column : str
            Daily statistic to use ("median", "mean", ...).
        windows : iterable
            Window lengths in days.

        Returns
        -------
        pandas.DataFrame
        """

        series = daily_values[name][column]

        y = (
            series
            .loc[series.index.year == year]
            .dropna()
            .to_numpy()
        )

        return evaluate_growth_window(
            y,
            windows=windows
        )
    
    def evaluate_knee_window(self, summary):

        best_window_derivative = find_knee(
            summary["Window"],
            summary["Derivative"]
        )

        best_window_curvature = find_knee(
            summary["Window"],
            summary["Curvature"]
        )

        best_window = round(
        (best_window_derivative + best_window_curvature) / 2
        )

        return (
            best_window_derivative,
            best_window_curvature,
            best_window
        )
    
    def evaluate_savgol_smoothing(
    self,
    daily_values,
    column,
    window_length,
    year=None,
    polyorder=3,
    return_derivative=False,
    derivative_order=1,
    ):
        """
        Apply Savitzky-Golay smoothing.

        Parameters
        ----------
        daily_values : pandas.DataFrame

        column : str
            Column to smooth.

        window_length : int

        year : int, optional
            Year to analyse.
            If None, the whole dataset is used.

        polyorder : int

        return_derivative : bool

        derivative_order : int

        Returns
        -------
        dict
        """

        if year is None:
            data = daily_values
        else:
            data = daily_values.loc[daily_values.index.year == year]

        x = np.arange(len(data))
        y = data[column].to_numpy()

        result = savitzky_golay_smoothing(
            x=x,
            y=y,
            window_length=window_length,
            polyorder=polyorder,
            return_derivative=return_derivative,
            derivative_order=derivative_order,
        )

        return result
    

    def compute_smoothing_spline(
        self,
        daily_values,
        name,
        smooth=None,
        normalize=False,
        year=None
    ):
        return compute_smoothing_spline(
            daily_data=daily_values,
            name=name,
            smooth=smooth,
            normalize=normalize,
            year=year
        )
    
    def plot_smoothing_spline(
        self,
        splines,
        name,
        year=None,
        ax=None,
        figsize=(10,4),
        show_points=True
    ):
        return plot_smoothing_spline(
            spline=splines,
            name=name,
            year=year,
            ax=ax,
            figsize=figsize,
            show_points=show_points
        )
    def plot_growth_rate(
        self,
        splines,
        name,
        year=None,
        ax=None,
        figsize=(10,4)
    ):
        return plot_growth_rate(
            spline=splines,
            name=name,
            year=year,
            ax=ax,
            figsize=figsize
        )
    def plot_growth_rate_candidates(
        self,
        candidates,
        name,
        ax=None,
        figsize=(12, 5)
    ):
        return plot_growth_rate_candidates(
            candidates=candidates,
            name=name,
            ax=ax,
            figsize=figsize
        )
    
    def plot_splines_comparison(
        self,
        splines,
        years,
        name,
        ax=None
    ):
        """
        Compare the smoothing spline of one sensor over several years.
        """

        return plot_splines_comparison(
            splines=splines,
            years=years,
            name=name,
            ax=ax
        )


    def plot_growth_rates_comparison(
        self,
        splines,
        years,
        name,
        ax=None
    ):
        """
        Compare radial growth rates over several years.
        """

        return plot_growth_rates_comparison(
            splines=splines,
            years=years,
            name=name,
            ax=ax
        )
    def fit_growth_rate(
        self,
        fit,
        mode="gradient",
    ):
        return fit_growth_rate(
            fit,
            mode=mode,
        )
    def plot_rate_curve(
        self,
        rate,
        start=None,
        end=None,
        ylabel="Taux de croissance (µm/jour)",
        title="Taux de croissance",
    ):
        return plot_rate_curve(
            rate,
            start=start,
            end=end,
            ylabel=ylabel,
            title=title,
        )
    def fit_noise(
        self,
        fit,
        verbose=True,
    ):
        return fit_noise(
            fit,
            verbose=verbose,
        )
    def plot_noise(
        self,
        noise,
        start=None,
        end=None,
        title="Bruit résiduel",
    ):
        return plot_noise(
            noise,
            start=start,
            end=end,
            title=title,
        )
    def plot_smoothing_candidates(
        self,
        best_results,
        name,
        daily,
        start=None,
        end=None,
    ):
        return plot_smoothing_candidates(
            daily_data=daily,
            best_results=best_results,
            name=name,
            start=start,
            end=end,
        )
    def plot_smoothing_sweep(
        self,
        smooth_values,
        name,
        daily,
    ):
        return plot_smoothing_sweep(
            daily_data=daily,
            smooth_values=smooth_values,
            name=name,
        )
    def fit_pygam_window(
        self,
        column,
        start,
        end,
    ):
        return fit_pygam_window(
            self.data,
            column,
            start,
            end,
        )
    def plot_correlation(
        self,
        s1,
        s2,
        name1="A",
        name2="B",
    ):
        return plot_correlation(
            s1,
            s2,
            name1=name1,
            name2=name2,
        )
    
    def correlation_report(
        self,
        s1,
        s2,
        name1="A",
        name2="B",
    ):
        return correlation_report(
            s1,
            s2,
            name1=name1,
            name2=name2,
        )
            
    def get_growth_start_stop(
    self,
    splines,
    years,
    start_threshold=0.005,
    stop_threshold=0.95,
    DOY_start_min=80
    ):

        return get_dates_of_growth_start_and_stop(
            splines=splines,
            years=years,
            start_threshold=start_threshold,
            stop_threshold=stop_threshold,
            DOY_start_min=DOY_start_min
        )

    def get_growth_start_stop_pygam(
    self,
    daily_data,
    y_pred,
    years,
    start_threshold=0.005,
    stop_threshold=0.95,
    DOY_start_min=80,
    edge_margin_days=0
    ):
        """
        Dates de début et de fin de croissance à partir d'un ajustement GAM.

        Pendant de `get_growth_start_stop`, qui n'accepte que des splines
        csaps. Ici la dérivée est obtenue par différences finies sur la
        courbe ajustée.

        `daily_data` doit être normalisée par son maximum, sinon
        `stop_threshold` n'a pas de sens. Voir `normalize_daily`.
        """

        return get_dates_of_growth_start_and_stop_pygam(
            daily_data=daily_data,
            y_pred=y_pred,
            years=years,
            start_threshold=start_threshold,
            stop_threshold=stop_threshold,
            DOY_start_min=DOY_start_min,
            edge_margin_days=edge_margin_days
        )

    def normalize_daily(self, daily_data):
        """
        Normalise une série journalière par son maximum.
        """

        return normalize_daily_series(daily_data)

    def growth_rate_summary_pygam(
    self,
    daily_data,
    y_pred,
    years
    ):
        """
        Taux de croissance maximal et jour du maximum, par année.
        """

        return growth_rate_summary_pygam(
            daily_data=daily_data,
            y_pred=y_pred,
            years=years
        )

    def growth_dates_to_dataframe(
    self,
    growth_dates
    ):

        return put_start_stop_dates_in_dataframe(
            growth_dates
        )
    
    def export_growth_dates(
    self,
    growth_dates,
    target_folder,
    multiyear=False,
    file_name="growth_onset_cessation.csv"
    ):

        write_start_stop_dates_in_csv(
            growth_dates,
            target_folder,
            multiyear,
            file_name
        )

    def export_dict(
    self,
    dictionary,
    filename,
    col1="name",
    col2="value"
    ):
        """
        Écrit un dictionnaire dans un CSV à deux colonnes.

        `col1` et `col2` nomment ces colonnes ; ils sont obligatoires côté
        export_utils.write_dict_in_csv.
        """

        write_dict_in_csv(
            dictionary,
            col1,
            col2,
            filename
        )

    def analyse_freezing_event(
    self,
    *args,
    **kwargs
    ):

        return analyse_freezing_event(
            *args,
            **kwargs
        )

    # =====================================================
    # EXPORT
    # =====================================================

    def save_csv(
        self,
        filename
    ):

        self.data.to_csv(
            filename,
            sep=";"
        )

        return self
    
        
    # =====================================================
    # DENDRO ANALYSES
    # =====================================================

    def TREX(self, column):

        return self.get_series(column).TREX()
    def compute_trend(self, column):
        """
        Compute the 1-day rolling trend for a dataset column.
        """

        dendro_series = self.get_series(column)

        return dendro_series.trend()

    def GRO(self, column, trend=True):

        return self.get_series(column).GRO(
            trend=trend
        )

    def compute_gro(self, column, series=None, trend=True):
        """
        Compute GRO for a dataset column or an external series.

        """

        dendro_series = self.get_series(column)

        return dendro_series.compute_gro(
            series=series,
            trend=trend
        )
    
    def TWD(self, column, trend=True):

        return self.get_series(column).TWD(
            trend=trend
        )
    
    def GRO_rate(self,
        column,
        days_in_window=45,
        trend=True):

        return self.get_series(column).GRO_rate(
            days_in_window=days_in_window,
            trend=trend
        )

    def omega(
        self,
        column,
        days_in_window=45
    ):

        return self.get_series(column).omega(
            days_in_window=days_in_window
        )


    def rolling_dbh_slope(
        self,
        column,
        days_in_window=45
    ):

        return self.get_series(column).rolling_dbh_slope(
            days_in_window=days_in_window
        )


    def rolling_TREX_slope(
        self,
        column,
        days_in_window=45
    ):

        return self.get_series(column).rolling_TREX_slope(
            days_in_window=days_in_window
        )


    def increasing_GRO(
        self,
        column,
        trex_threshold=7,
        look_ahead_threshold=2
    ):

        return self.get_series(column).increasing_GRO(
            trex_threshold=trex_threshold,
            look_ahead_threshold=look_ahead_threshold
        )


    def df_all(
        self,
        column,
        days_in_window=45,
        trex_threshold=7,
        look_ahead_threshold=2
    ):

        return self.get_series(column).df_all(
            days_in_window=days_in_window,
            trex_threshold=trex_threshold,
            look_ahead_threshold=look_ahead_threshold
        )

