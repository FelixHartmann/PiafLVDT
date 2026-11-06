"""
analysis.py
===========
Multi-sensor daily aggregation functions, extracted from analyses.ipynb
and analyses_Tronsave-Copy1.ipynb.

These operate on a DataFrame containing several sensor columns at once
and return a dict {sensor_name: DataFrame} — unlike `dendro`, which
operates on a single Series (or internally loops per-column in
multi-sensor mode).

Typical workflow
-----------------
    from analysis import compute_daily_values

    daily = compute_daily_values(df, names=['capteur_1', 'capteur_2'])
    daily['capteur_1']   # → DataFrame with min/max/mean/SRI/... per day
"""

import numpy as np
import pandas as pd
import matplotlib.pyplot as plt


def find_daily_min_max_values(series, time_index, return_hours=True):
    """
    For each period in `time_index`, compute the min/max of `series`
    and optionally the hour at which each occurs.

    Parameters
    ----------
    series : pd.Series
        Time series to analyse.
    time_index : pd.DatetimeIndex
        Period boundaries (usually daily).
    return_hours : bool, default True

    Returns
    -------
    (min_values, max_values) or (min_values, max_values, hour_min, hour_max)
    as pd.Series indexed by time_index.
    """
    min_values = pd.Series(np.nan, index=time_index)
    max_values = pd.Series(np.nan, index=time_index)
    if return_hours:
        hour_min = pd.Series(np.nan, index=time_index)
        hour_max = pd.Series(np.nan, index=time_index)

    for i, time in enumerate(time_index[:-1]):
        next_time = time_index[i + 1]
        small_delta = pd.Timedelta('1s')
        values = series[time:next_time - small_delta]
        if len(values) == 0:
            continue
        min_values.iloc[i] = values.min()
        max_values.iloc[i] = values.max()
        if return_hours:
            t_min, t_max = values.idxmin(skipna=True), values.idxmax(skipna=True)
            if t_min is not np.nan:
                hour_min.iloc[i] = t_min.hour
            if t_max is not np.nan:
                hour_max.iloc[i] = t_max.hour

    if return_hours:
        return min_values, max_values, hour_min, hour_max
    return min_values, max_values


'''def compute_daily_values(data, names, frequence='D', shift=0, return_hours=False):
    """
    Compute daily (or sub-daily) summary statistics for several sensors.

    Parameters
    ----------
    data : pd.DataFrame
        DataFrame with a DatetimeIndex, containing one column per sensor.
    names : list of str
        Names of the columns to process.
    frequence : str, default 'D'
        Aggregation period ('D' daily, '12h' semi-daily, etc.).
    shift : float, default 0
        Shift in hours applied to day boundaries (e.g. 12 → noon-to-noon).
    return_hours : bool, default False
        If True, also return the hour of daily min/max.

    Returns
    -------
    dict {name: pd.DataFrame}
        Each DataFrame has columns: min, max, mean, median, std,
        amplitude, SRI, median_diff, min_diff, max_diff
        (and hour_min/hour_max if return_hours=True).
    """
    shift_str = str(-shift) + 'h'
    daily_values = {}

    for name in names:
        series = data[name]
        start = series.index[0].date() + pd.Timedelta('1D')
        end = series.index[-1].date()
        days = pd.date_range(start=start, end=end, freq=frequence)
        days = days[:-1]
        days = days + pd.Timedelta(shift_str)

        daily_df = pd.DataFrame(index=days)
        resampler = series.resample(frequence, offset=shift_str)

        if return_hours:
            min_v, max_v, hour_min, hour_max = find_daily_min_max_values(
                series, days, return_hours=True)
            daily_df['hour_min'] = hour_min
            daily_df['hour_max'] = hour_max
        else:
            min_v, max_v = find_daily_min_max_values(series, days, return_hours=False)

        daily_df['min'] = min_v
        daily_df['max'] = max_v
        daily_df['mean'] = resampler.mean()
        daily_df['median'] = resampler.median()
        daily_df['std'] = resampler.std()
        daily_df['amplitude'] = daily_df['max'] - daily_df['min']

        # Stem Radial Increment (Deslauriers et al.)
        sri = daily_df['max'].diff()
        sri[sri < 0] = 0
        daily_df['SRI'] = sri

        daily_df['median_diff'] = daily_df['median'].diff()
        daily_df['min_diff'] = daily_df['min'].diff()
        daily_df['max_diff'] = daily_df['max'].diff()

        daily_values[name] = daily_df

    return daily_values'''

def compute_daily_values(data, names, frequence='24h', shift=0, return_hours=False):
    """
    Compute daily (or sub-daily) summary statistics for several sensors.

    All original metrics are preserved:
    min, max, mean, median, std,
    amplitude, SRI, median_diff, min_diff, max_diff
    plus optional hour_min/hour_max.

    Parameters
    ----------
    shift : int, default 0
        Heure à laquelle commence la journée d'agrégation. `shift=6` donne des
        journées de 06 h à 06 h le lendemain, `shift=12` des journées de midi
        à midi. Doit rester entre 0 et 23.

        Le signe a été corrigé en octobre 2026 : l'offset passé à pandas était
        `-shift`, ce qui faisait commencer la journée à `24 - shift` heures.
        `shift=6` démarrait donc la journée à 18 h, et l'étiquette de la ligne
        tombait sur la veille. Le défaut était resté invisible parce que le
        seul appel du projet est `compute_noon_noon_values`, qui utilise
        `shift=12` : à midi, les deux conventions coïncident, `-12 h` et
        `+12 h` désignant le même instant de la journée.

    Notes
    -----
    `frequence` must stay Tick-like ('24h', '12h', '6h'). With the calendar
    alias 'D', pandas ignores the `offset` argument, and `shift` is silently
    dropped: the noon-to-noon windows would fall back to midnight-to-midnight
    without any error.
    """

    shift_str = str(shift) + 'h'
    daily_values = {}

    for name in names:
        series = data[name]

        # sécurité type numérique (important pour éviter NaN silencieux)
        series = pd.to_numeric(series, errors='coerce')

        # resample unique (SOURCE DE VÉRITÉ)
        resampler = series.resample(frequence, offset=shift_str)

        # stats de base
        daily_df = pd.DataFrame(index=resampler.mean().index)

        daily_df["min"] = resampler.min()
        daily_df["max"] = resampler.max()
        daily_df["mean"] = resampler.mean()
        daily_df["median"] = resampler.median()
        daily_df["std"] = resampler.std()

        # amplitude
        daily_df["amplitude"] = daily_df["max"] - daily_df["min"]

        # SRI (Stem Radial Increment)
        sri = daily_df["max"].diff()
        sri = sri.clip(lower=0)
        daily_df["SRI"] = sri

        # diffs
        daily_df["median_diff"] = daily_df["median"].diff()
        daily_df["min_diff"] = daily_df["min"].diff()
        daily_df["max_diff"] = daily_df["max"].diff()

        # =========================
        # HOURS OF MIN / MAX
        # =========================
        if return_hours:
            def get_hour(x):
                if len(x) == 0:
                    return np.nan
                return x.idxmin().hour, x.idxmax().hour

            hour_min = []
            hour_max = []

            for t in daily_df.index:
                window = series.loc[t:t + pd.Timedelta(frequence) - pd.Timedelta("1s")]
                if len(window) == 0:
                    hour_min.append(np.nan)
                    hour_max.append(np.nan)
                else:
                    t_min = window.idxmin()
                    t_max = window.idxmax()

                    hour_min.append(t_min.hour if pd.notna(t_min) else np.nan)
                    hour_max.append(t_max.hour if pd.notna(t_max) else np.nan)

            daily_df["hour_min"] = hour_min
            daily_df["hour_max"] = hour_max

        daily_values[name] = daily_df

    return daily_values


def compute_semidaily_values(data, names):
    """
    Compute semi-daily (12h) summary statistics. Wrapper around
    compute_daily_values(frequence='12h').

    Returns
    -------
    dict {name: pd.DataFrame}
    """
    return compute_daily_values(data, names, frequence='12h')


def compute_noon_noon_values(data, names, return_hours=False):
    """
    Compute daily summary statistics over noon-to-noon windows.
    Wrapper around compute_daily_values(shift=12).

    Returns
    -------
    dict {name: pd.DataFrame}
    """
    return compute_daily_values(data, names, shift=12, return_hours=return_hours)



def compute_daily_cycle_metrics(time, values):
    """
    Calcule les indicateurs du cycle journalier.

    Parameters
    ----------
    time : pandas.DatetimeIndex
        Dates et heures des observations.

    values : array-like
        Valeurs de la série temporelle.

    Returns
    -------
    pandas.DataFrame
        Tableau contenant :
        - date
        - R_min
        - T_min
        - R_max
        - T_max
        - Amplitude
        - Difference
    """

    df = pd.DataFrame({
        "time": time,
        "value": values
    })

    df["date"] = df["time"].dt.date

    results = []

    for date, group in df.groupby("date"):

        if len(group) < 2:
            continue

        # Minimum journalier
        idx_min = group["value"].idxmin()

        R_min = group.loc[idx_min, "value"]
        T_min = group.loc[idx_min, "time"]

        # Maximum journalier
        idx_max = group["value"].idxmax()

        R_max = group.loc[idx_max, "value"]
        T_max = group.loc[idx_max, "time"]

        # Amplitude journalière
        amplitude = R_max - R_min

        # Différence entre début et fin de journée
        daily_difference = (
            group.iloc[-1]["value"]
            - group.iloc[0]["value"]
        )

        results.append({
            "date": date,
            "R_min": R_min,
            "T_min": T_min,
            "R_max": R_max,
            "T_max": T_max,
            "Amplitude": amplitude,
            "Difference": daily_difference
        })

    return pd.DataFrame(results)


def fit_growth_rate(fit, mode="gradient"):
    """
    Calcule le taux de croissance à partir d'un ajustement lissé.

    mode="gradient" : dérivée en µm/jour en utilisant le temps réel.
    mode="index"    : dérivée en µm/point.
    """
    idx = fit.get("index")

    if mode == "gradient" and idx is not None:
        days = (idx - idx[0]).total_seconds() / 86400
        rate = np.gradient(fit["smoothed"], days)
    else:
        rate = np.gradient(fit["smoothed"], fit["x"])

    return pd.Series(
        rate,
        index=idx if idx is not None else fit["x"]
    )


def fit_noise(fit, verbose=True):
    """
    Calcule le résidu : original - lissé.
    """
    noise = (
        np.asarray(fit["original"])
        - np.asarray(fit["smoothed"])
    )

    idx = fit.get("index")

    noise = pd.Series(
        noise,
        index=idx if idx is not None else fit["x"]
    )

    if verbose:
        print("=== Bruit ===")
        print(f"Moyenne du bruit    : {noise.mean():.3f} µm")
        print(f"Écart-type du bruit : {noise.std():.3f} µm")
        print(f"RMSE                : {np.sqrt((noise ** 2).mean()):.3f} µm")

    return noise


def growth_rate_summary(splines, years):
    """
    Tableau récapitulatif du taux de croissance maximal par année.
    """
    rows = []

    for year in years:
        spline = splines[year]["spline"]

        dspline = spline.spline.derivative(1)
        xx = spline.spline.x
        rate = dspline(xx)

        rows.append({
            "Year": year,
            "Maximum growth rate (µm/day)": round(rate.max(), 2),
            "Day of maximum growth": int(xx[rate.argmax()])
        })

    return pd.DataFrame(rows)


def correlation_report(
    s1,
    s2,
    name1="A",
    name2="B"
):
    """
    Calcule la corrélation entre deux séries.
    """
    comparison = pd.concat(
        [
            s1.rename(name1),
            s2.rename(name2)
        ],
        axis=1
    ).dropna()

    return comparison[name1].corr(comparison[name2])

def plot_correlation(
    s1,
    s2,
    name1="A",
    name2="B",
):
    correlation = correlation_report(
        s1,
        s2,
        name1,
        name2,
    )

    comparison = pd.concat(
        [
            s1.rename(name1),
            s2.rename(name2)
        ],
        axis=1
    ).dropna()

    fig, ax = plt.subplots(figsize=(8, 6))

    ax.scatter(
        comparison[name1],
        comparison[name2],
        alpha=0.3,
    )

    ax.set_xlabel(name1)
    ax.set_ylabel(name2)

    ax.set_title(
        f"Correlation between {name1} and {name2}"
        f" — r = {correlation:.4f}"
    )

    ax.grid(True)

    fig.tight_layout()

    return fig, correlation