"""A trusted Python candidate with different structure and explicit summation order."""


def _ordered(terms):
    result = 0.0
    for term in terms:
        result += term
    return result


def sum_squares(values):
    return _ordered(value * value for value in values)


def mean(values):
    if not values:
        raise ValueError("mean requires at least one value")
    return _ordered(values) / len(values)


def positive_energy(values):
    return _ordered(value * value for value in values if value > 0)
