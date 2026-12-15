"""A controlled application for measuring the sensitivity of different observations."""


def twice(values):
    return [x * 2.0 for x in values]


class Sensor:
    def __init__(self):
        self.last = 0.0
        self.peak = 0.0

    def update(self, values):
        if not values:
            raise ValueError("empty")
        for value in values:
            self.last = value
            if value > self.peak:
                self.peak = value
        return self.last


sensors = {"a": Sensor()}


def serve(values):
    result = twice(values)
    sensors["a"].update(result)
    return result
