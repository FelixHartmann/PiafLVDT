import pandas as pd 
import os
'''def get_dates_of_growth_start_and_stop(splines, names, years,
                                       start_threshold=0.005,
                                       stop_threshold=0.95,
                                       DOY_start_min=80,
                                       r_th = None,
                                       growth_th = None):
    """Return the dates of growth onset and cessation.

    Paramters
    ---------
    - splines : dictionary
        A dictionary of dictionary with the smoothing splines
        computed from normalized daily median.
        The top-level dictionary has years as keys.
        The embedded dictionary has names as keys.
        spline = splines[year][name]

    Returns
    -------
    
    """
    start_stop_times_dict = {}
    for year in years:
        print(year)
        start_stop_times_dict[year] = {}
        for name in names:
            #print(name)
            spline_data = splines[year][name]
            if spline_data is not None:

                spline = spline_data["spline"]

                dspline = spline.spline.derivative(1)
                ddspline = spline.spline.derivative(2)

                start_solutions = dspline.solve(r_th)
                t_start = [sol for sol in start_solutions
                           if sol >= DOY_start_min and ddspline(sol) > 0]
                if t_start:
                    start_time = t_start[0]
                    if ddspline(start_time) < 0:
                        print(name)
                        print(start_time)
                        print(ddspline(start_time))
                else:
                    start_time = None
                stop_solutions = spline.spline.solve(growth_th)
                t_stop = [sol for sol in stop_solutions
                          if sol >= DOY_start_min and dspline(sol) > 0]
                if t_stop:
                    stop_time = t_stop[0]
                else:
                    stop_time = None
            else:
                start_time = None
            start_stop_times_dict[year][name] = {"start": start_time,
                                                 "stop": stop_time}
    return start_stop_times_dict'''

#Quand la croissance du tronc commence-t-elle et quand s'arrête-t-elle au cours de l'année ?
def get_dates_of_growth_start_and_stop(
    splines,
    years,
    start_threshold=0.005,
    stop_threshold=0.95,
    DOY_start_min=80,
):

    start_stop_times_dict = {}

    for year in years:

        # -----------------------------
        # CAS 1 : dict multi-année
        # -----------------------------
        if isinstance(splines, dict) and year in splines:
            spline = splines[year]

        # -----------------------------
        # CAS 2 : déjà une seule année
        # -----------------------------
        elif isinstance(splines, dict) and "spline" in splines:
            spline = splines

        else:
            spline = None

        # -----------------------------
        # sécurité
        # -----------------------------
        if spline is None:
            start_stop_times_dict[year] = {
                "start": None,
                "stop": None
            }
            continue

        cspline = spline["spline"]
        dspline = cspline.spline.derivative(1)
        ddspline = cspline.spline.derivative(2)

        # onset
        start_solutions = dspline.solve(start_threshold)
        t_start = [
            sol for sol in start_solutions
            if sol >= DOY_start_min and ddspline(sol) > 0
        ]
        start_time = t_start[0] if t_start else None

        # stop
        stop_solutions = cspline.spline.solve(stop_threshold)
        t_stop = [
            sol for sol in stop_solutions
            if sol >= DOY_start_min and dspline(sol) > 0
        ]
        stop_time = t_stop[0] if t_stop else None

        start_stop_times_dict[year] = {
            "start": start_time,
            "stop": stop_time
        }

    return start_stop_times_dict



import pandas as pd
import numpy as np
import os


def normalize_daily_series(daily_data):
    """
    Normalise une série journalière par son maximum.

    C'est la normalisation attendue par la branche GAM : les seuils
    `stop_threshold` de `get_dates_of_growth_start_and_stop_pygam` comparent
    directement `y_pred` à une fraction de 1, ce qui n'a de sens que sur une
    série ramenée à un maximum unitaire.

    Parameters
    ----------
    daily_data : pandas.Series
        Série journalière (typiquement les médianes).

    Returns
    -------
    pandas.Series
        Série divisée par son maximum. Renvoyée telle quelle si le maximum
        est nul ou non fini, pour éviter une division qui produirait des NaN.
    """

    maximum = daily_data.max()

    if not np.isfinite(maximum) or maximum == 0:
        return daily_data

    return daily_data / maximum


def growth_rate_summary_pygam(daily_data, y_pred, years):
    """
    Taux de croissance maximal et jour du maximum, par année.

    Reprend le calcul mené à la main dans les notebooks : dérivée de la courbe
    GAM, puis maximum annuel.

    Returns
    -------
    pandas.DataFrame
        Colonnes `Year`, `Maximum growth rate`, `Day of maximum growth`.
    """

    growth_rate = np.gradient(y_pred)

    data = pd.DataFrame({
        "date": daily_data.index,
        "growth_rate": growth_rate
    })

    data["year"] = data["date"].dt.year
    data["DOY"] = data["date"].dt.dayofyear

    rows = []

    for year in years:

        year_data = data[data["year"] == year]

        if year_data.empty:
            continue

        idx_max = year_data["growth_rate"].idxmax()

        rows.append({
            "Year": year,
            "Maximum growth rate": round(
                year_data.loc[idx_max, "growth_rate"], 4
            ),
            "Day of maximum growth": int(
                year_data.loc[idx_max, "DOY"]
            )
        })

    return pd.DataFrame(rows)


def get_dates_of_growth_start_and_stop_pygam(
    daily_data,
    y_pred,
    years,
    start_threshold=0.005,
    stop_threshold=0.95,
    DOY_start_min=80,
    edge_margin_days=0,
):
    """
    Dates de début et de fin de croissance à partir d'un ajustement GAM.

    Parameters
    ----------
    edge_margin_days : int, default 0
        Nombre de jours écartés au début de la fenêtre analysée, pour chaque
        année, avant de chercher le début de croissance.

        Ce garde-fou existe parce que `DOY_start_min` est inopérant dès que la
        série a déjà été tronquée plus tard que lui : après un retrait de la
        période de gel au 1er avril (jour 91), un `DOY_start_min` de 80 ne
        filtre rien et le début détecté est le premier jour disponible, qui
        est un artefact de bord du GAM et non une détection.

        La valeur 0 reproduit le comportement historique.
    """

    # ---------------------------------
    # Dérivée de la courbe GAM
    # ---------------------------------
    growth_rate = np.gradient(y_pred)

    # ---------------------------------
    # Préparation des données
    # ---------------------------------
    data = pd.DataFrame({
        "date": daily_data.index,
        "y_pred": y_pred,
        "growth_rate": growth_rate
    })

    data["year"] = data["date"].dt.year
    data["DOY"] = data["date"].dt.dayofyear

    start_stop_times_dict = {}

    for year in years:

        year_data = data[
            (data["year"] == year) &
            (data["DOY"] >= DOY_start_min)
        ].copy()

        # On écarte les premiers jours de la fenêtre réellement disponible,
        # là où la dérivée du GAM est peu fiable.
        if edge_margin_days > 0 and not year_data.empty:

            first_DOY = year_data["DOY"].iloc[0]

            year_data = year_data[
                year_data["DOY"] >= first_DOY + edge_margin_days
            ]

        if year_data.empty:
            start_stop_times_dict[year] = {
                "start": None,
                "stop": None
            }
            continue

        # ---------------------------------
        # START : dérivée > start_threshold
        # ---------------------------------
        start_data = year_data[
            year_data["growth_rate"] > start_threshold
        ]

        if not start_data.empty:
            start_time = start_data["DOY"].iloc[0]
        else:
            start_time = None

        # ---------------------------------
        # STOP : courbe GAM > stop_threshold
        # ---------------------------------
        stop_data = year_data[
            (year_data["y_pred"] >= stop_threshold) &
            (year_data["growth_rate"] > 0)
        ]

        if not stop_data.empty:
            stop_time = stop_data["DOY"].iloc[0]
        else:
            stop_time = None

        # ---------------------------------
        # Résultat
        # ---------------------------------
        start_stop_times_dict[year] = {
            "start": start_time,
            "stop": stop_time
        }

    return start_stop_times_dict


def put_start_stop_dates_in_dataframe(start_stop_dates_dict, name_col="name"):
    """
    The input dictionary should be of the form:
    dict[name] = {'start':start, 'stop':stop}

    `name_col` nomme la première colonne : « name » pour un dictionnaire
    indexé par capteur, « year » pour un dictionnaire indexé par année.
    """
    dict_out = {name_col: [], 'onset_DOY': [], 'cessation_DOY': []}
    for name, name_dict in start_stop_dates_dict.items():
        dict_out[name_col].append(name)
        start, stop = name_dict['start'], name_dict['stop']
        if start is not None:
            start = int(name_dict['start'])
        if stop is not None:
            stop = int(name_dict['stop'])
        dict_out['onset_DOY'].append(start)
        dict_out['cessation_DOY'].append(stop)
    df = pd.DataFrame(dict_out)
    return df


import os

def write_start_stop_dates_in_csv(start_stop_dates_dict, target_folder,
                                  multiyear=False,
                                  file_name="growth_onset_cessation.csv"):
    """
    The input dictionary should be of the form:
    dict[year][name] = {'start':start, 'stop':stop}

    `file_name` nomme le fichier écrit en mode non-multiyear. Le mode
    multiyear écrit un fichier par année et l'ignore.
    """

    # Crée le dossier s'il n'existe pas
    os.makedirs(target_folder, exist_ok=True)

    if multiyear:
        for year, yearly_dict in start_stop_dates_dict.items():
            df = put_start_stop_dates_in_dataframe(yearly_dict)
            nom_annuel = f"growth_onset_cessation_{year}.csv"
            df.to_csv(os.path.join(target_folder, nom_annuel),
                      sep=';', index=False)
    else:
        # La forme simple (branche GAM) est indexée par année : la première
        # colonne porte l'année, pas un nom de capteur.
        df = put_start_stop_dates_in_dataframe(start_stop_dates_dict,
                                               name_col="year")
        df.to_csv(os.path.join(target_folder, file_name),
                  sep=';', index=False)