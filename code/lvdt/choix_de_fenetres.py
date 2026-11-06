import numpy as np
import pandas as pd

from scipy.signal import savgol_filter
from scipy.signal import periodogram
from statsmodels.tsa.stattools import acf


def evaluate_savgol_windows(
    y,
    windows=range(5,61,2),
    polyorder=3
):
    """
    Evaluate several Savitzky-Golay window sizes.

    Returns
    -------
    summary : DataFrame

    fft_window : int

    acf_window : int
    """

    y=np.asarray(y)

    rows=[]

    n=len(y)

    for w in windows:

        if w<=polyorder:
            continue

        smooth=savgol_filter(
            y,
            window_length=w,
            polyorder=polyorder
        )

        residual=y-smooth

        rss=np.sum(residual**2)

        rmse=np.sqrt(np.mean(residual**2))

        aic=n*np.log(rss/n)+2*(polyorder+1)

        bic=n*np.log(rss/n)+(polyorder+1)*np.log(n)

        dy=savgol_filter(
            y,
            window_length=w,
            polyorder=polyorder,
            deriv=1
        )

        derivative=np.std(np.diff(dy))

        d2=savgol_filter(
            y,
            window_length=w,
            polyorder=polyorder,
            deriv=2
        )

        curvature=np.var(d2)

        rows.append({

            "Window":w,

            "RMSE":rmse,

            "AIC":aic,

            "BIC":bic,

            "Derivative":derivative,

            "Curvature":curvature

        })

    summary=pd.DataFrame(rows)

    # -------------------------
    # FFT suggestion
    # -------------------------

    freq,power=periodogram(y)

    freq=freq[1:]

    power=power[1:]

    fft_window=int(1/freq[np.argmax(power)])

    fft_window = min(fft_window, len(y))

    if fft_window % 2 == 0:
        fft_window -= 1

    # -------------------------
    # ACF suggestion
    # -------------------------

    if np.var(y) == 0:

        lag = None

    else:

        r = acf(
            y,
            nlags=min(100, len(y)//2)
        )

        idx = np.where(r < 1/np.e)[0]

        if len(idx):

            lag = idx[0]

            if lag % 2 == 0:
                lag += 1

        else:

            lag = None

    return summary,fft_window,lag
#mesure la distance max  dun point a la droite qui est (reliement du premier et dernier point) et qui est le coude 
def find_knee(x, y):

    x = np.asarray(x)
    y = np.asarray(y)

    # normalisation
    x_norm = (x - x.min()) / (x.max() - x.min())
    y_norm = (y - y.min()) / (y.max() - y.min())

    # droite entre premier et dernier point
    line = np.array([
        x_norm[-1] - x_norm[0],
        y_norm[-1] - y_norm[0]
    ])

    line = line / np.linalg.norm(line)

    # distance des points à la droite
    distances = []

    for i in range(len(x_norm)):

        point = np.array([
            x_norm[i] - x_norm[0],
            y_norm[i] - y_norm[0]
        ])

        projection = np.dot(point, line) * line

        distance = np.linalg.norm(point - projection)

        distances.append(distance)

    knee_index = np.argmax(distances)

    return x[knee_index]


def evaluate_growth_window(
    y,
    windows=range(1, 61)
):
    """
    Evaluation de la durée minimale nécessaire
    pour détecter une croissance réelle.
    
    Cette méthode estime la durée minimale nécessaire pour qu'une tendance d'augmentation 
    du diamètre émerge au-dessus des fluctuations du signal, en utilisant le rapport 
    signal/bruit (SNR)

    Parameters
    ----------
    y : array-like
        Série journalière (par exemple la médiane quotidienne).

    windows : iterable
        Fenêtres à tester (en jours).

    Returns
    -------
    DataFrame
    """

    y = np.asarray(y, dtype=float)

    results = []

    for w in windows:

        if w >= len(y):
            break

        growth = y[w:] - y[:-w]

        signal = np.mean(growth)

        noise = np.std(growth)

        if noise == 0:
            snr = np.nan
        else:
            snr = signal / noise

        results.append({

            "Window": w,
            "Mean growth": signal,
            "Noise": noise,
            "SNR": snr

        })

    return pd.DataFrame(results)