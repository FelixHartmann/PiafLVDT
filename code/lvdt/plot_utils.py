import matplotlib.pyplot as plt
import matplotlib.dates as mdates
import numpy as np
import pandas as pd

from analysis import correlation_report


def _default_axes(ax, title=None, ylabel=None):
    """Apply common formatting to an axes."""
    ax.xaxis.set_major_formatter(mdates.DateFormatter('%b %Y'))
    ax.xaxis.set_major_locator(mdates.MonthLocator())
    plt.setp(ax.xaxis.get_majorticklabels(), rotation=45, ha='right')
    if title:
        ax.set_title(title, fontsize=11)
    if ylabel:
        ax.set_ylabel(ylabel, fontsize=9)
    ax.grid(True, alpha=0.3)

def plot(dataframe, columns=None, start_date=None, end_date=None,
         figsize=(12, 4), title='Raw sensor data', ax=None):
    """
    Plot one or more raw columns of a DataFrame over an optional date range.

    Generic helper used by DendroDataset.plot_original() / plot_raw().

    Parameters
    ----------
    dataframe : pd.DataFrame
        DataFrame with a DatetimeIndex.
    columns : list of str or None, default None
        Columns to plot. If None, all columns are plotted.
    start_date : str or None, default None
    end_date : str or None, default None
    figsize : tuple, default (14, 5)
    title : str, default 'Raw sensor data'
        Plot title.
    ax : matplotlib.axes.Axes or None

    Returns
    -------
    matplotlib.axes.Axes
    """
    if columns is None:
        columns = list(dataframe.columns)

    segment = dataframe.loc[start_date:end_date, columns]

    if ax is None:
        fig, ax = plt.subplots(figsize=figsize)

    for col in columns:
        ax.plot(segment.index, segment[col], lw=0.8, label=col)

    _default_axes(ax, title=title, ylabel='Value')
    ax.legend(fontsize=8)
    plt.tight_layout()
    return ax



def plot_overlay(
    series_dict,
    start=None,
    end=None,
    xlabel="Date",
    ylabel="Increment (µm)",
    title="",
    figsize=(14, 6),
):
    """Superpose plusieurs courbes sur un même graphique."""

    fig, ax = plt.subplots(figsize=figsize)

    for label, value in series_dict.items():

        if isinstance(value, tuple):
            series, kwargs = value
        else:
            series, kwargs = value, {}

        if start is not None or end is not None:
            series = series.loc[start:end]

        ax.plot(
            series.index,
            series.values,
            label=label,
            **kwargs
        )

    ax.set_xlabel(xlabel)
    ax.set_ylabel(ylabel)
    ax.set_title(title)
    ax.legend()
    ax.grid(True)
    fig.tight_layout()

    return fig

def plot_fit(
    fit,
    start=None,
    end=None,
    title=None,
    ylabel="Increment (µm)",
    show_original=True,
    figsize=(14, 6),
):
    """Trace les données originales et la série lissée."""

    idx = fit.get("index")
    x = idx if idx is not None else fit["x"]

    if idx is not None:
        mask = (idx >= pd.Timestamp(start)) if start else np.ones(len(idx), dtype=bool)

        if end is not None:
            mask &= idx <= pd.Timestamp(end)
    else:
        mask = slice(None)

    fig, ax = plt.subplots(figsize=figsize)

    if show_original and fit.get("original") is not None:
        ax.plot(
            np.asarray(x)[mask],
            np.asarray(fit["original"])[mask],
            alpha=0.3,
            label="Original"
        )

    ax.plot(
        np.asarray(x)[mask],
        np.asarray(fit["smoothed"])[mask],
        linewidth=2,
        label=fit.get("label", "Lissé")
    )

    ax.set_xlabel("Date" if idx is not None else "Index")
    ax.set_ylabel(ylabel)
    ax.set_title(title or fit.get("label", ""))
    ax.legend()
    ax.grid(True)

    fig.tight_layout()

    return fig

def plot_rate_curve(
    rate,
    start=None,
    end=None,
    ylabel="Taux de croissance (µm/jour)",
    title="Taux de croissance",
    figsize=(15, 5),
):
    return plot_overlay(
        {"Taux de croissance": rate},
        start=start,
        end=end,
        ylabel=ylabel,
        title=title,
        figsize=figsize,
    )

def plot_daily_cycle_amplitude(
    data,
    daily_raw,
    column,
    start=None,
    end=None,
    figsize=(15, 6),
):
    """Trace Rmin/Rmax et l'amplitude sur les données brutes."""

    daily_raw = daily_raw.copy()

    daily_raw["date"] = pd.to_datetime(daily_raw["date"])
    daily_raw["T_min"] = pd.to_datetime(daily_raw["T_min"])
    daily_raw["T_max"] = pd.to_datetime(daily_raw["T_max"])

    if start is not None:
        daily_raw = daily_raw[
            daily_raw["date"] >= pd.Timestamp(start)
        ]

    if end is not None:
        daily_raw = daily_raw[
            daily_raw["date"] <= pd.Timestamp(end)
        ]

    raw_period = data.loc[start:end, column]

    fig, ax = plt.subplots(figsize=figsize)

    ax.plot(
        raw_period.index,
        raw_period,
        alpha=0.5,
        linewidth=0.8,
        label="Données brutes"
    )

    ax.scatter(
        daily_raw["T_min"],
        daily_raw["R_min"],
        s=50,
        label="Rmin"
    )

    ax.scatter(
        daily_raw["T_max"],
        daily_raw["R_max"],
        s=50,
        label="Rmax"
    )

    for _, row in daily_raw.iterrows():

        ax.plot(
            [row["T_min"], row["T_max"]],
            [row["R_min"], row["R_max"]],
            linewidth=1.5
        )

        t_mid = (
            row["T_min"]
            + (row["T_max"] - row["T_min"]) / 2
        )

        r_mid = (
            row["R_min"]
            + row["R_max"]
        ) / 2

        ax.annotate(
            f"A = {row['Amplitude']}",
            xy=(t_mid, r_mid),
            xytext=(0, 8),
            textcoords="offset points",
            ha="center",
            fontsize=9
        )

    ax.set_xlabel("Date")
    ax.set_ylabel(f"{column} (µm)")
    ax.set_title(
        "Cycle journalier (Rmin / Rmax / Amplitude)"
    )
    ax.legend()
    ax.grid(True)

    fig.tight_layout()

    return fig

def plot_savgol_window_curve(
    summary,
    metric="Curvature",
    figsize=(10, 6),
):
    fig, ax = plt.subplots(figsize=figsize)

    ax.plot(
        summary["Window"],
        summary[metric],
        marker="o"
    )

    ax.set_xlabel("Window size")
    ax.set_ylabel(metric)
    ax.set_title(
        f"Evolution de la {metric.lower()} "
        "selon la fenêtre Savitzky-Golay"
    )

    ax.grid(True)

    fig.tight_layout()

    return fig

def plot_noise(
    noise,
    start=None,
    end=None,
    ylabel="Résidu (µm)",
    title="Bruit résiduel",
    figsize=(15, 5),
):
    """Trace le bruit résiduel autour d'une tendance, avec la ligne zéro."""

    fig = plot_overlay(
        {"Bruit résiduel": (noise, {"linewidth": 0.8})},
        start=start,
        end=end,
        ylabel=ylabel,
        title=title,
        figsize=figsize,
    )

    fig.axes[0].axhline(0, color="grey", linewidth=0.8)

    return fig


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