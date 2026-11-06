import numpy as np
from scipy.signal import savgol_filter


def savitzky_golay_smoothing(
    x,
    y,
    window_length,
    polyorder=3,
    return_derivative=False,
    derivative_order=1,
    delta=None
):
    """
    Smooth a signal using the Savitzky-Golay filter and optionally compute
    its numerical derivative.

    Parameters
    ----------
    x : array-like
        Independent variable (time, DOY, ...).
    y : array-like
        Signal to smooth.
    window_length : int
        Length of the moving window (must be odd).
    polyorder : int, default=3
        Polynomial degree.
    return_derivative : bool, default=False
        If True, also compute the derivative.
    derivative_order : int, default=1
        Derivative order.
    delta : float, optional
        Spacing between samples.
        If None, estimated from x.

    Returns
    -------
    result : dict
        {
            "x": x,
            "smoothed": y_smooth,
            "derivative": dy (optional)
        }
    """

    x = np.asarray(x)
    y = np.asarray(y)

    if window_length % 2 == 0:
        raise ValueError("window_length must be odd.")

    if window_length <= polyorder:
        raise ValueError("window_length must be greater than polyorder.")

    if delta is None:
        delta = np.median(np.diff(x))

    y_smooth = savgol_filter(
        y,
        window_length=window_length,
        polyorder=polyorder
    )

    result = {
        "x": x,
        "smoothed": y_smooth
    }

    if return_derivative:

        dy = savgol_filter(
            y,
            window_length=window_length,
            polyorder=polyorder,
            deriv=derivative_order,
            delta=delta
        )

        result["derivative"] = dy

    return result

