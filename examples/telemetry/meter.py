"""An ordered stream of instrument readings with a per-channel envelope."""


def calibrate(values):
    return [(sample - 0.125) * 2.5 for sample in values]


def rectify(values):
    return [abs(sample) for sample in values]


def envelope(values):
    return rectify(calibrate(values))


class Meter:
    def __init__(self):
        self.peak = 0.0
        self.level = 0.0

    def update(self, values):
        if len(values) == 0:
            raise ValueError("no readings")
        for v in values:
            if v > self.peak:
                self.peak = v
            self.level = self.level * 0.875 + v * 0.125
        return self.level


meters = {}


def submit(channel, samples):
    if channel not in meters:
        meters[channel] = Meter()
    instance = meters[channel]
    level = instance.update(envelope(samples))
    return {"channel": channel, "level": level, "peak": instance.peak}
