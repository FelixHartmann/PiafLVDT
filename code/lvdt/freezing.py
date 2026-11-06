"""
freezing.py
===========
Multi-sensor frost/stress event analysis, extracted from
analyses_Tronsave-Copy1.ipynb (analyse_freezing_event).

For a single-sensor equivalent see dendro.analyse_stress_event().
"""

import pandas as pd


def analyse_freezing_event(data, names, prefreezing_date, recovery_date):
    """
    Analyse a frost (or other stress) event across several sensors.

    For each sensor, computes the pre-event mean value, the minimum
    reached during the event, the post-event (recovered) mean value,
    and the percentage of diameter recovery.

    Parameters
    ----------
    data : pd.DataFrame
        DataFrame with a DatetimeIndex, one column per sensor.
    names : list of str
        Sensor columns to analyse.
    prefreezing_date : str or slice-compatible
        Date (or date range) considered as the pre-event baseline.
    recovery_date : str or slice-compatible
        Date (or date range) considered as the post-event recovery period.

    Returns
    -------
    pd.DataFrame
        One row per sensor, columns:
        prefreezing_radius, minimal_radius, recovered_radius,
        percentage_diameter_recovery
    """
    result = {}

    for name in names:
        series = data[name]
        prefreezing = series[prefreezing_date].mean()
        recovered = series[recovery_date].mean()
        minimum = series[prefreezing_date:recovery_date].min()

        recovery_pct = float('nan')
        if (prefreezing - minimum) != 0:
            recovery_pct = 100 * (recovered - minimum) / (prefreezing - minimum)

        result[name] = {
            'prefreezing_radius': prefreezing,
            'minimal_radius': minimum,
            'recovered_radius': recovered,
            'percentage_diameter_recovery': recovery_pct,
        }

    return pd.DataFrame(result).transpose()
