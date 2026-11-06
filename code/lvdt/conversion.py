import numpy as np

def convert_units_to_um(data, units):
    """Convert the input values to microns regardless of their original physical units."""
    print("Convert to microns.")
    # verify that the unit is supported
    if units not in ['m', 'cm', 'mm', 'um']:
        raise ValueError("units must be one of 'm', 'cm', 'mm', or 'um'")

    # convert all units to microns
    if units == 'm':
        return data * 1e6  # meters to microns
    elif units == 'cm':
        return data * 1e4  # centimeters to microns
    elif units == 'mm':
        return data * 1e3  # millimeters to microns
    elif units == 'um':
        return data         # already in microns

def convert_units_to_mm(data, units):
    """Convert the input values to millimeters regardless of their original physical units."""
    print("Convert to millimeters.")
    # verify that the unit is supported
    if units not in ['m', 'cm', 'mm', 'um']:
        raise ValueError("units must be one of 'm', 'cm', 'mm', or 'um'")

    # convert all units to mm
    if units == 'm':
        return data * 1000  # meters to mm
    elif units == 'cm':
        return data * 10    # centimeters to mm
    elif units == 'mm':
        return data         # already in mm
    elif units == 'um':
        return data / 1000  # micrometers to mm

def convert_to_diameter(data, metric, initial_diameter_in_mm):
    """Convert the input data to diameter in µm, based on the specified measurement type."""
    # verify that the metric is supported
    if metric not in ['diameter', 'circumference', 'radius']:
        raise ValueError("metric must be one of 'diameter', 'circumference', or 'radius'")

    # Conversion from millimeters to microns
    initial_diameter_in_um = 1000 * initial_diameter_in_mm

    # convert to diameter depending on input type
    if metric == 'diameter':
        return data + initial_diameter_in_um  # already in diameter
    elif metric == 'circumference':
        return data / np.pi + initial_diameter_in_um  # convert circumference to diameter
    elif metric == 'radius':
        return data * 2 + initial_diameter_in_um  # convert radius to diameter
