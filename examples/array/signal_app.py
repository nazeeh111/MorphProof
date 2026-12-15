"""One-dimensional signal processing with a vectorized NumPy reference."""

import numpy as np


def offset(values):
    return values - 0.125


def magnitude(values):
    return np.abs(values * 2.5)


def squared(values):
    return np.square(values)


def energy(values):
    return squared(magnitude(offset(values)))


def report(samples):
    with np.errstate(all="ignore"):
        result = energy(samples)
        return (len(result), float(np.sum(result)), result)
