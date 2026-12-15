"""Exact signed-64 prefix sums for the bounded integer development example."""

import numpy as np


def max_subarray(array: list[int]) -> int:
    sums = np.cumsum(array, dtype=np.int64)
    low = np.empty_like(sums)
    low[0] = 0
    low[1:] = sums[:-1]
    np.minimum.accumulate(low, out=low)
    np.subtract(sums, low, out=sums)
    return int(sums.max())
