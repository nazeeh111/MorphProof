"""A native recurrence via SciPy lfilter with the original channel interface."""

import numpy as np
from scipy.signal import lfilter


class Meter:
    def __init__(self):
        self.peak = 0.0
        self.level = 0.0

    def update(self, values):
        if len(values) == 0:
            raise ValueError("no readings")
        self.peak = float(np.fmax.reduce(values, initial=self.peak))
        out, _ = lfilter([0.125], [1.0, -0.875], values, zi=[self.level * 0.875])
        self.level = float(out[-1])
        return self.level


meters = {}


def submit(channel, samples):
    if channel not in meters:
        meters[channel] = Meter()
    arr = np.array(samples, dtype=np.float64)
    arr -= 0.125
    arr *= 2.5
    np.abs(arr, out=arr)
    instance = meters[channel]
    level = instance.update(arr)
    return {"channel": channel, "level": level, "peak": instance.peak}
