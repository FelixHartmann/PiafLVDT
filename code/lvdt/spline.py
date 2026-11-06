import numpy as np
import pandas as pd
from csaps import csaps
import matplotlib.pyplot as plt



def compute_smoothing_spline(
    daily_data,
    name,
    smooth=None,
    normalize=False,
    year=None
):
    """
    Perform cubic spline smoothing of daily medians.

    Parameters
    ----------
    daily_data : dict
        Daily statistics.

    name : str
        Name of the variable.

    smooth : float, optional
        Smoothing parameter passed to csaps.

    normalize : bool, default=False
        Normalize the median values before smoothing.

    year : int or None, default=None
        If specified, compute the spline only for this year.
        If None, use all available data.

    Returns
    -------
    dict or None
        Dictionary containing times, medians and spline.
    """

    days = daily_data[name].index
    medians = daily_data[name]["median"]

    # =====================================================
    # 1. Sélection des données
    # =====================================================

    if year is not None:

        year = int(year)

        mask = days.year == year

        days = days[mask]
        medians = medians.loc[mask]

        if len(days) == 0:
            print(f"[SKIP] year {year} not found in data")
            return None

    # =====================================================
    # 2. Nettoyage
    # =====================================================

    medians = pd.to_numeric(
        medians,
        errors="coerce"
    )

    valid = np.isfinite(medians)

    days = days[valid]
    medians = medians[valid]

    if len(medians) < 5:
        print(
            f"[SKIP] year={year} -> "
            f"not enough valid points ({len(medians)})"
        )
        return None

    # =====================================================
    # 3. Temps
    # =====================================================

    if year is not None:

        # Temps exprimé en jour de l'année
        first_day_of_year = pd.Timestamp(
            year=year,
            month=1,
            day=1
        )

        times = (
            days.to_julian_date()
            - first_day_of_year.to_julian_date()
            + 1
        ).astype(int)

    else:

        # Toutes les données :
        # temps continu depuis le premier jour
        first_day = days.iloc[0]

        times = (
            days.to_julian_date()
            - first_day.to_julian_date()
        )

    # =====================================================
    # 4. Normalisation
    # =====================================================

    if normalize:

        nb_averaging_points = min(
            10,
            len(medians)
        )

        initial = np.mean(
            medians[:nb_averaging_points]
        )

        final = np.mean(
            medians[-nb_averaging_points:]
        )

        amplitude = abs(final - initial)

        if amplitude == 0 or np.isnan(amplitude):
            print(
                f"[SKIP] year={year} -> "
                "zero amplitude after normalization"
            )
            return None

        medians = (
            medians - initial
        ) / amplitude

    # =====================================================
    # 5. Vérification finale
    # =====================================================

    if (
        np.any(~np.isfinite(times))
        or
        np.any(~np.isfinite(medians))
    ):
        print(
            f"[SKIP] year={year} -> "
            "NaN detected in inputs"
        )
        return None

    # =====================================================
    # 6. Spline
    # =====================================================

    spline = csaps(
        times,
        medians,
        smooth=smooth
    )

    # =====================================================
    # 7. Debug
    # =====================================================

    print(f"[OK] year = {year}")

    print(
        "   range days:",
        days.min(),
        "->",
        days.max()
    )

    print(
        "   range values:",
        np.nanmin(medians),
        "->",
        np.nanmax(medians)
    )

    # =====================================================
    # 8. Résultat
    # =====================================================

    return {
        "times": times,
        "medians": medians,
        "spline": spline
    }

'''def compute_smoothing_spline(daily_data, name,
                             smooth=None,
                             normalize=False, year=None):
    """
    Perform cubic spline smoothing of daily medians.
    Robust version with safety checks + debug prints.
    """

    days = daily_data[name].index

    # =========================
    # YEAR FILTER
    # =========================
    if year is None:
        medians = daily_data[name]["median"]
        first_year = days[0].year
    else:
        year = str(year)
        try:
            days = days[days.slice_indexer(start=year, end=year)]
            medians = daily_data[name]["median"].loc[year]
        except KeyError:
            print(f"[SKIP] year {year} not found in data")
            return None

        first_year = int(year)

    # =========================
    # CLEAN DATA
    # =========================
    medians = pd.to_numeric(medians, errors="coerce")

    valid_indices = np.isfinite(medians)
    days = days[valid_indices]
    medians = medians[valid_indices]

    if len(medians) < 5:
        print(f"[SKIP] year {year} -> not enough valid points ({len(medians)})")
        return None

    # =========================
    # TIME (DOY)
    # =========================
    first_day_of_year = pd.Timestamp(year=first_year, month=1, day=1)
    times = (days.to_julian_date() - first_day_of_year.to_julian_date() + 1).astype("int")

    # =========================
    # NORMALISATION
    # =========================
    if normalize:
        nb_averaging_points = min(10, len(medians))

        initial = np.mean(medians[:nb_averaging_points])
        final = np.mean(medians[-nb_averaging_points:])

        amplitude = abs(final - initial)

        if amplitude == 0 or np.isnan(amplitude):
            print(f"[SKIP] year {year} -> zero amplitude after normalization")
            return None

        medians = (medians - initial) / amplitude

    # =========================
    # FINAL SAFETY CHECK
    # =========================
    if np.any(~np.isfinite(times)) or np.any(~np.isfinite(medians)):
        print(f"[SKIP] year {year} -> NaN detected in inputs")
        return None

    # =========================
    # SPLINE
    # =========================
    spline = csaps(times, medians, smooth=smooth)

    print(f"[OK] year = {year}")
    print("   range days:", days.min(), "->", days.max())
    print("   range values:", np.nanmin(medians), "->", np.nanmax(medians))

    return {
        "times": times,
        "medians": medians,
        "spline": spline
    }'''



def get_smoothing_splines(daily_values, names, years,
                          smooth=None, normalize=True):
    """
    Get cubic spline smoothing of the daily medians of LVDT curves.

    Parameters
    ----------
    daily_values : DataFrame, or dict of DataFrames
        LVDT data processed on a daily basis.
    names : sequence of str
       Names of the LVDT series to smooth.
    years : sequence of int
       Years over which LVDT series are smoothed.
    smooth : float, default None
        The smoothing parameter, in the range [0, 1].
        If None, a smoothing parameter is automatically computed
        for each spline.
    normalize : bool, default True
        If True, normalize daily medians before smoothing.

    Returns
    -------
    A a tuple of 3 dictioonaries:
    - times_dict : sequences of Days Of Year at which a median was computed
    - medians_dict : sequences of daily medians
    - splines_dict : cubic smoothing splines
    For each of this dicts, data are accessed using 'dict[year][name]'.

    Notes
    -----
    Spline computation relies on the CSAPS liibrary:
    https://pypi.org/project/csaps/
    """
    times_dict = {}
    medians_dict = {}
    splines_dict = {}
    for year in years:
        print(year)
        times_dict[year] = {}
        medians_dict[year] = {}
        splines_dict[year] = {}
        for name in names:
            #print(name)
            results = compute_smoothing_spline(
                    daily_values, name, year=year,
                    smooth=smooth, normalize=normalize)
            if results is not None:
                times_dict[year][name] = results["times"]
                medians_dict[year][name] = results["medians"]
                splines_dict[year][name] = results["spline"]
            else:
                times_dict[year][name] = None
                medians_dict[year][name] = None
                splines_dict[year][name] = None
    return times_dict, medians_dict, splines_dict


def plot_smoothing_spline(
    spline,
    name,
    year=None,
    ax=None,
    figsize=(10, 4),
    show_points=True
):
    """
    Plot daily medians together with the smoothing spline.

    Parameters
    ----------
    spline : dict
        Result returned by compute_smoothing_spline().

    name : str
        Name of the variable.

    year : int or None, default=None
        Year displayed in the title.
        If None, all available years are displayed.

    ax : matplotlib.axes.Axes, optional
        Existing axes.

    figsize : tuple, default=(10, 4)
        Figure size.

    show_points : bool, default=True
        Display daily median points.
    """

    # --------------------------------------------------
    # 1. Vérification
    # --------------------------------------------------

    if spline is None:
        print(
            f"[WARNING] No spline available "
            f"for {name} ({year})"
        )
        return None

    required_keys = {"times", "medians", "spline"}

    if (
        not isinstance(spline, dict)
        or not required_keys.issubset(spline.keys())
    ):
        print(
            f"[WARNING] Invalid spline format "
            f"for {name} ({year})"
        )
        return None

    # --------------------------------------------------
    # 2. Figure
    # --------------------------------------------------

    if ax is None:
        fig, ax = plt.subplots(figsize=figsize)
    else:
        fig = ax.figure

    # --------------------------------------------------
    # 3. Données
    # --------------------------------------------------

    xx = np.asarray(spline["times"])
    y = np.asarray(spline["medians"])

    mask = np.isfinite(xx) & np.isfinite(y)

    xx = xx[mask]
    y = y[mask]

    # --------------------------------------------------
    # 4. Médianes quotidiennes
    # --------------------------------------------------

    if show_points:
        ax.scatter(
            xx,
            y,
            s=3,
            color="black",
            label="Daily medians",
            zorder=3
        )

    # --------------------------------------------------
    # 5. Spline
    # --------------------------------------------------

    yy = spline["spline"](xx)

    ax.plot(
        xx,
        yy,
        lw=2,
        color="red",
        label="Spline"
    )

    # --------------------------------------------------
    # 6. Mise en forme
    # --------------------------------------------------

    ax.grid(True)

    if year is None:
        ax.set_xlabel("Time (days)")
        ax.set_title(f"{name} — all available years")
    else:
        ax.set_xlabel("Day of year")
        ax.set_title(f"{name} ({year})")

    ax.set_ylabel("Radius variation (µm)")
    ax.legend()

    return fig

def plot_growth_rate(
    spline,
    name,
    year=None,
    ax=None,
    figsize=(10,4)
):

    dspline = spline["spline"].spline.derivative(1)

    xx = spline["times"]

    if ax is None:
        fig, ax = plt.subplots(figsize=figsize)
    else:
        fig = ax.figure

    ax.plot(
        xx,
        dspline(xx),
        color="forestgreen",
        lw=2
    )

    ax.axhline(
        0,
        color="black",
        ls="--"
    )

    ax.grid(True)

    if year is None:
        ax.set_xlabel("Time (days)")
        ax.set_title(f"Growth rate — {name}")
    else:
        ax.set_xlabel("Day of year")
        ax.set_ylabel("Growth rate (µm/day)")
        ax.set_title(f"Growth rate — {name} ({year})")

    return fig

    
def plot_growth_rate_candidates(
    candidates,
    name,
    ax=None,
    figsize=(12, 5)
):
    """
    Plot the growth-rate curves for all smoothing candidates.
    """

    if ax is None:
        fig, ax = plt.subplots(figsize=figsize)
    else:
        fig = ax.figure

    for smooth, spline in candidates.items():

        if spline is None:
            continue

        dspline = spline["spline"].spline.derivative(1)

        xx = np.asarray(spline["times"])

        ax.plot(
            xx,
            dspline(xx),
            lw=1.5,
            label=f"smooth={smooth}"
        )

    ax.axhline(
        0,
        color="black",
        linestyle="--"
    )

    ax.grid(True)

    ax.set_xlabel("Time (days)")
    ax.set_ylabel("Growth rate (µm/day)")
    ax.set_title(
        f"Growth rate — smoothing candidates — {name}"
    )

    ax.legend()

    return fig

def plot_splines_comparison(
    splines,
    years,
    name,
    ax=None
):
    if ax is None:
        fig, ax = plt.subplots(figsize=(10,4))

    for year in years:

        spline = splines[year]

        if spline is None:
            continue

        t = spline["times"]

        ax.plot(
            t,
            spline["spline"](t),
            lw=2,
            label=str(year)
        )

    ax.set_title(f"Spline comparison - {name}")
    ax.set_ylabel("Radius variation (µm)")
    ax.grid(True)
    ax.legend()

    return ax

def plot_growth_rates_comparison(
    splines,
    years,
    name,
    ax=None
):

    if ax is None:
        fig, ax = plt.subplots(figsize=(10, 4))

    for year in years:

        spline = splines[year]

        if spline is None:
            continue

        t = spline["times"]

        rate = spline["spline"].spline.derivative(1)(t)

        ax.plot(
            t,
            rate,
            lw=2,
            label=str(year)
        )

    ax.set_title(f"Growth rate comparison - {name}")
    ax.set_ylabel("Growth rate (µm/day)")
    ax.grid(True)
    ax.legend()

    return ax

def plot_smoothing_candidates(
    daily_data,
    best_results,
    name,
    start=None,
    end=None,
):
    """Trace une spline pour chaque valeur candidate de smooth."""

    for _, row in best_results.iterrows():

        spline = compute_smoothing_spline(
            daily_data=daily_data,
            name=name,
            smooth=row["smooth"],
        )

        plot_smoothing_spline(
            spline,
            name=name,
        )

def plot_smoothing_sweep(
    daily_data,
    smooth_values,
    name,
):
    """Teste et trace plusieurs valeurs de smooth."""

    for smooth in smooth_values:

        spline = compute_smoothing_spline(
            daily_data=daily_data,
            name=name,
            smooth=smooth,
        )

        plot_smoothing_spline(
            spline,
            name=name,
        )
