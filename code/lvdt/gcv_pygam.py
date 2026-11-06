import numpy as np
import pandas as pd

from pygam import LinearGAM, s

import numpy as np
import pandas as pd

from scipy.interpolate import UnivariateSpline
from scipy.signal import find_peaks
from scipy.stats import shapiro

from sklearn.metrics import mean_squared_error

from statsmodels.tsa.stattools import acf
from statsmodels.stats.diagnostic import acorr_ljungbox


def evaluate_spline_gcv(
    x,
    y,
    smooth_values = np.linspace(2e7, 2e8, 20),
    nlags=20,
):

    x = np.asarray(x)
    y = np.asarray(y)

    n = len(y)

    results = []

    for s in smooth_values:

        spline = UnivariateSpline(
            x,
            y,
            s=s
        )

        yhat = spline(x)

        residuals = y-yhat

        rss = np.sum(residuals**2)

        rmse = np.sqrt(mean_squared_error(y,yhat))

        # nombre de coefficients = approximation des ddl effectifs
        df = len(spline.get_coeffs())

        gcv = (rss/n)/((1-df/n)**2)

        dy = spline.derivative(1)(x)
        ddy = spline.derivative(2)(x)

        derivative_score = np.std(np.diff(dy))
        curvature_score = np.std(np.diff(ddy))

        acf_values = acf(residuals,nlags=nlags,fft=True)

        max_abs_acf=np.max(np.abs(acf_values[1:]))

        lb = acorr_ljungbox(
            residuals,
            lags=[min(nlags,max(2,n//5))],
            return_df=True
        )

        ljung_pvalue = lb.lb_pvalue.iloc[0]

        try:
            shapiro_pvalue = shapiro(residuals).pvalue
        except:
            shapiro_pvalue=np.nan

        peaks,_=find_peaks(yhat)

        results.append({

            "s":s,
            "GCV":gcv,
            "RMSE":rmse,
            "RSS":rss,
            "EffectiveDF":df,
            "DerivativeScore":derivative_score,
            "CurvatureScore":curvature_score,
            "MaxResidualACF":max_abs_acf,
            "LjungBox_pvalue":ljung_pvalue,
            "Shapiro_pvalue":shapiro_pvalue,
            "NbPeaks":len(peaks)

        })

    return pd.DataFrame(results)

def evaluate_gcv_pygam(
    x,
    y,
    lam_values=np.logspace(-4, 2, 60)
):

    x = np.asarray(x)
    y = np.asarray(y)

    X = x.reshape(-1,1)

    results = []

    best_gcv = np.inf
    best_model = None

    for lam in lam_values:

        gam = LinearGAM(
            s(0, n_splines=20),
            lam=lam
        )

        gam.fit(X, y)

        yhat = gam.predict(X)

        residuals = y - yhat

        rss = np.sum(residuals**2)

        gcv = gam.statistics_["GCV"]

        results.append({

            "lambda": lam,
            "GCV": gcv,
            "EffectiveDF": gam.statistics_["edof"],
            "RSS": rss,
            "RMSE": np.sqrt(np.mean(residuals**2))

        })

        if gcv < best_gcv:
            best_gcv = gcv
            best_model = gam

    summary = pd.DataFrame(results)

    y_smooth = best_model.predict(X)

    return summary, best_model, y_smooth

def evaluate_gcv_pygam2(x, y, n_splines=None, year=None):

    # Le filtrage par année doit se faire avant toute conversion en tableau :
    # `np.asarray` détruit l'index temporel et `.year` n'existe plus ensuite.
    if year is not None:

        index = pd.DatetimeIndex(x)

        mask = index.year == year

        x = index[mask]
        y = np.asarray(y)[mask]

    x = np.asarray(x)
    y = np.asarray(y)

    # x utilisé par PyGAM
    x_model = np.arange(len(x))

    X = x_model.reshape(-1, 1)

    if n_splines is None:
        gam = LinearGAM(s(0))
    else:
        gam = LinearGAM(
            s(
                0,
                n_splines=n_splines
            )
        )

    gam.gridsearch(X, y)

    yhat = gam.predict(X)

    residuals = y - yhat

    return {
        "year": year,
        "lambda": gam.lam,
        "GCV": gam.statistics_["GCV"],
        "EffectiveDF": gam.statistics_["edof"],
        "RSS": np.sum(residuals**2),
        "RMSE": np.sqrt(np.mean(residuals**2)),
        "x": x,
        "x_model": x_model,
        "smoothed": yhat,
        "model": gam
    }



def local_pygam(
    series,
    window_days=7,
    overlap_days=3,
):
    """
    Applique PyGAM sur des fenêtres temporelles glissantes.

    Parameters
    ----------
    series : pandas.Series
        Série temporelle avec un DatetimeIndex.

    window_days : int
        Durée d'une fenêtre (jours).

    overlap_days : int
        Recouvrement entre deux fenêtres (jours).

    Returns
    -------
    pandas.Series
        Série lissée.
    """

    smoothed = np.zeros(len(series))
    counts = np.zeros(len(series))

    start = series.index.min()
    last = series.index.max()

    step = pd.Timedelta(days=window_days - overlap_days)

    while start < last:

        end = start + pd.Timedelta(days=window_days)

        mask = (series.index >= start) & (series.index < end)

        y_window = series.loc[mask]

        if len(y_window) < 5:
            start += step
            continue

        x = np.arange(len(y_window)).reshape(-1, 1)

        gam = LinearGAM().fit(x, y_window.values)

        y_pred = gam.predict(x)

        idx = np.where(mask)[0]

        smoothed[idx] += y_pred
        counts[idx] += 1

        start += step

    counts[counts == 0] = 1

    smoothed /= counts

    return pd.Series(smoothed, index=series.index)




def fit_pygam_window(
    data,
    column,
    start,
    end,
):
    mask = (
        (data.index >= pd.Timestamp(start))
        & (data.index <= pd.Timestamp(end))
    )

    data_period = data.loc[mask]

    X = np.arange(
        len(data_period)
    ).reshape(-1, 1)

    y = data_period[column].to_numpy()

    gam = LinearGAM(s(0)).fit(X, y)

    yhat = gam.predict(X)

    return {
        "index": data_period.index,
        "x": X.flatten(),
        "original": y,
        "smoothed": yhat,
        "label": "PyGAM (période)",
        "model": gam,
    }