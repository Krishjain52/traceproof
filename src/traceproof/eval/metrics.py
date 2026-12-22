"""Ranking metrics for rare events."""

import numpy as np
from sklearn.metrics import average_precision_score


def threshold_for_budget(scores, budget: float) -> float:
    """Score cutoff that flags at most `budget` of these rows. Chosen on validation only."""
    s = np.sort(np.asarray(scores))[::-1]
    k = max(1, int(len(s) * budget))
    return float(np.nextafter(s[k], np.inf)) if k < len(s) else float(s[-1])


def at_threshold(y, scores, threshold: float) -> dict:
    y, flagged = np.asarray(y).astype(bool), np.asarray(scores) >= threshold
    hits = int((y & flagged).sum())
    return {
        "flag_rate": float(flagged.mean()),
        "precision": hits / int(flagged.sum()) if flagged.any() else None,
        "recall": hits / int(y.sum()) if y.any() else None,
    }


def average_precision(y, scores) -> float:
    return float(average_precision_score(y, scores))
