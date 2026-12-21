"""Flag programs using only non-held-out outputs. No reference answers are used here."""

from itertools import combinations


def inverted(outputs):
    """In strict-to-loose order, a valid True followed by a valid False is impossible."""
    if len(outputs) != 6:
        raise ValueError("Expected six threshold levels")
    return any(a is True and b is False for a, b in combinations(outputs, 2))


def unchanged(pairs):
    """Each diagnostic pair has an independently established label change."""
    if len(pairs) != 3 or any(len(pair) != 2 for pair in pairs):
        raise ValueError("Expected three two-sided pairs")
    return any(type(a) is bool and a is b for a, b in pairs)


def flag(training, pairs=None):
    """The caller supplies exactly seven bases, excluding all levels of the eighth."""
    if len(training) != 7:
        raise ValueError("Expected seven training bases")
    flips = None if pairs is None else unchanged(pairs)
    if any(len(seq) != 6 for seq in training):
        raise ValueError("Expected full bases")
    mono = any(inverted(seq) for seq in training)
    return {
        "monotonic": mono,
        "flip": flips,
        "either": None if flips is None else mono or flips,
    }


def leave_one_out(bases, pairs=None):
    """Return a flag for each omitted base, indexed by the caller's base names."""
    if len(bases) != 8:
        raise ValueError("Expected eight distinct bases")
    return {
        key: flag([vals for k, vals in bases.items() if k != key], pairs)
        for key in bases
    }
