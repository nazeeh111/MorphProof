"""NumPy using one output allocation and ufunc out= throughout the pipeline."""

import numpy as np


def report(samples):
    with np.errstate(all="ignore"):
        result = np.empty_like(samples)
        np.subtract(samples, 0.125, out=result)
        np.multiply(result, 2.5, out=result)
        np.absolute(result, out=result)
        np.square(result, out=result)
        return len(result), float(np.sum(result)), result
