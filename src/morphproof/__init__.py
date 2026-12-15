"""MORPHPROOF: empirical compatibility evidence for code transformations."""
from .transform import transform as transform

__version__ = "0.2.0"


def verify(*args, **kwargs):
    """Compare a candidate with a frozen reference. See morphproof.oracle.verify."""
    from .oracle import verify as run
    return run(*args, **kwargs)


def replay(*args, **kwargs):
    """Retest a complete saved campaign with two trusted modules."""
    from .campaign import replay as run
    return run(*args, **kwargs)
