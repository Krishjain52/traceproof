"""Time-based splits. The Kaggle notebook imports this same code."""

from dataclasses import dataclass

import numpy as np

TRAIN_FRACTION = 0.60
VALIDATION_FRACTION = 0.15


@dataclass(frozen=True)
class Cutoffs:
    """train: t < validation_start; validation: up to test_start; test: the rest."""

    validation_start: object
    test_start: object


def time_cutoffs(times) -> Cutoffs:
    """Cut a 60/15/25 split. Rows sharing a timestamp always land in the same split."""
    ordered = np.sort(np.asarray(times))
    n = len(ordered)
    if n < 4:
        raise ValueError("need at least 4 rows to split")
    a = ordered[int(n * TRAIN_FRACTION)]
    b = ordered[int(n * (TRAIN_FRACTION + VALIDATION_FRACTION))]
    if not ordered[0] < a < b:
        raise ValueError("too few distinct timestamps for three non-empty splits")
    return Cutoffs(a, b)


def assign_split(times, cutoffs: Cutoffs) -> np.ndarray:
    t = np.asarray(times)
    return np.where(
        t < cutoffs.validation_start,
        "train",
        np.where(t < cutoffs.test_start, "validation", "test"),
    )


def last_full_day(daily_counts: list[tuple], min_share: float = 0.10):
    """Last day to keep: trailing days below min_share of median volume are cut.

    The rule looks at volume only, never labels, so it reveals nothing about the test period.
    """
    if not daily_counts:
        raise ValueError("no days")
    days = sorted(daily_counts)
    floor = min_share * float(np.median([count for _, count in days]))
    while days[-1][1] < floor:
        days.pop()
    return days[-1][0]
