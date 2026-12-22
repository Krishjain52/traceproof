"""Every reported number for a Vesta model, from labels and scores. Used for validation and test."""

import numpy as np
import pandas as pd

from traceproof.eval.metrics import at_threshold, average_precision

DAY = 86400


def day_bootstrap(frame: pd.DataFrame, threshold: float, rounds: int = 500, seed: int = 7) -> dict:
    """95% intervals from resampling whole days, because fraud on one day is not independent."""
    days = [g for _, g in frame.groupby(frame.t // DAY)]
    arrays = [(g.y.to_numpy(), g.score.to_numpy()) for g in days]
    rng, stats = np.random.default_rng(seed), []
    for _ in range(rounds):
        pick = rng.integers(0, len(arrays), len(arrays))
        y = np.concatenate([arrays[i][0] for i in pick])
        s = np.concatenate([arrays[i][1] for i in pick])
        cut = at_threshold(y, s, threshold)
        stats.append((average_precision(y, s), cut["precision"], cut["recall"]))
    low, high = np.nanpercentile(np.array(stats, dtype=float), [2.5, 97.5], axis=0)
    names = ("average_precision", "precision", "recall")
    return {n: [float(a), float(b)] for n, a, b in zip(names, low, high, strict=True)}


def paired_difference(t, y, new, old, rounds: int = 500, seed: int = 7) -> dict:
    """Average precision of `new` minus `old`, resampling the same whole days for both."""
    frame = pd.DataFrame({"d": np.asarray(t) // DAY, "y": np.asarray(y), "n": np.asarray(new),
                          "o": np.asarray(old)})  # fmt: skip
    days = [g[["y", "n", "o"]].to_numpy() for _, g in frame.groupby("d")]
    rng, diffs = np.random.default_rng(seed), []
    for _ in range(rounds):
        a = np.concatenate([days[i] for i in rng.integers(0, len(days), len(days))])
        diffs.append(average_precision(a[:, 0], a[:, 1]) - average_precision(a[:, 0], a[:, 2]))
    point = average_precision(frame.y, frame.n) - average_precision(frame.y, frame.o)
    return {
        "difference": point,
        "interval_95": [float(v) for v in np.percentile(diffs, [2.5, 97.5])],
    }


COMPARISONS = {
    "graph_features": ("graph", "tabular"),
    "graph_features_without_v": ("graph_no_v", "tabular_no_v"),
    "v_columns": ("tabular", "tabular_no_v"),
    "gnn_against_best_table_model": ("gnn", "tabular"),
}


def compare_variants(frames: dict[str, pd.DataFrame], y: pd.Series) -> dict:
    """What each ingredient adds, for every pair of models that exists."""
    out = {}
    for name, (new, old) in COMPARISONS.items():
        if new in frames and old in frames:
            a, b = frames[new], frames[old].loc[frames[new].index]
            out[name] = {"new": new, "old": old,
                         **paired_difference(a.t, y.loc[a.index], a.score, b.score)}  # fmt: skip
    return out


def calibration(y, score, bins: int = 10) -> list[dict]:
    order = np.array_split(np.argsort(score, kind="stable"), bins)
    y, score = np.asarray(y), np.asarray(score)
    return [{"mean_score": float(score[i].mean()), "fraud_rate": float(y[i].mean())} for i in order]


def report(frame: pd.DataFrame, thresholds: dict[str, float], headline: str = "0.05") -> dict:
    """frame columns: t, amount, seen (proxy customer appeared in training), y, score."""
    t = thresholds[headline]
    caught = (frame.y == 1) & (frame.score >= t)

    def group(g: pd.DataFrame) -> dict:
        ap = average_precision(g.y, g.score) if g.y.any() else None
        return {"rows": len(g), "fraud": int(g.y.sum()), "average_precision": ap,
                **at_threshold(g.y, g.score, t)}  # fmt: skip

    week = (frame.t - frame.t.min()) // (7 * DAY) + 1
    return {
        "rows": len(frame),
        "fraud_rate": float(frame.y.mean()),
        "average_precision": average_precision(frame.y, frame.score),
        "headline_budget": headline,
        "budgets": {b: {"threshold": v, **at_threshold(frame.y, frame.score, v)}
                    for b, v in thresholds.items()},
        "recall_by_value": float(frame.amount[caught].sum() / frame.amount[frame.y == 1].sum()),
        "interval_95": day_bootstrap(frame, t),
        "seen_customers": group(frame[frame.seen]),
        "unseen_customers": group(frame[~frame.seen]),
        "by_week": {int(k): group(g) for k, g in frame.groupby(week)},
        "calibration": calibration(frame.y, frame.score),
    }  # fmt: skip
