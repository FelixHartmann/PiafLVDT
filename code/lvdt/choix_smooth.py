import numpy as np
import pandas as pd

from csaps import csaps

from scipy.signal import find_peaks
from scipy.stats import shapiro

from sklearn.metrics import mean_squared_error

from statsmodels.tsa.stattools import acf
from statsmodels.stats.diagnostic import acorr_ljungbox

def evaluate_spline_smoothing(
        x,
        y,
        smooth_values = np.logspace(-5, -2, 30),
        nlags=20
):

    x = np.asarray(x)
    y = np.asarray(y)

    n = len(y)

    results = []

    for s in smooth_values:

        # ===============================
        # Ajustement sur toutes les données
        # ===============================

        spline = csaps(x, y, smooth=s)

        yhat = spline(x)

        residuals = y - yhat

        rss = np.sum(residuals**2)

        rmse = np.sqrt(mean_squared_error(y, yhat))

        # ===============================
        # Leave-One-Out (échantillonné)
        # ===============================

        sample_size = min(500, n)

        indices = np.linspace(
            0,
            n - 1,
            sample_size,
            dtype=int
        )

        loo_errors = []

        for idx in indices:

            mask = np.ones(n, dtype=bool)
            mask[idx] = False

            spline_loo = csaps(
                x[mask],
                y[mask],
                smooth=s
            )

            y_pred = spline_loo(x[idx])

            loo_errors.append((y[idx] - y_pred) ** 2)

        loo_rmse = np.sqrt(np.mean(loo_errors))

        # ===============================
        # Dérivées
        # ===============================

        dy = spline.spline.derivative(1)(x)

        ddy = spline.spline.derivative(2)(x)

        derivative_score = np.std(np.diff(dy))

        curvature_score = np.std(np.diff(ddy))

        # ===============================
        # Analyse des résidus
        # ===============================

        acf_values = acf(
            residuals,
            nlags=nlags,
            fft=True
        )

        max_abs_acf = np.max(np.abs(acf_values[1:]))

        lb = acorr_ljungbox(
            residuals,
            lags=[min(nlags, max(2, n//5))],
            return_df=True
        )

        ljung_pvalue = lb.lb_pvalue.iloc[0]

        # ===============================
        # Test de normalité
        # ===============================

        try:
            shapiro_pvalue = shapiro(residuals).pvalue
        except:
            shapiro_pvalue = np.nan

        # ===============================
        # Nombre de pics
        # ===============================

        peaks, _ = find_peaks(yhat)

        n_peaks = len(peaks)

        # ===============================
        # Résultats
        # ===============================

        results.append({

            "smooth": s,

            "RMSE": rmse,

            "LOOCV_RMSE": loo_rmse,

            "RSS": rss,

            "DerivativeScore": derivative_score,

            "CurvatureScore": curvature_score,

            "MaxResidualACF": max_abs_acf,

            "LjungBox_pvalue": ljung_pvalue,

            "Shapiro_pvalue": shapiro_pvalue,

            "NbPeaks": n_peaks

        })

    return pd.DataFrame(results)