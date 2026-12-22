"""Collect every setting chosen on validation into results/frozen.json, before any test run."""

import hashlib
import json
from pathlib import Path

import numpy as np
import pandas as pd

from traceproof.eval.cases import ALERT_BUDGET, queue, threshold
from traceproof.eval.vesta_report import compare_variants

RESULTS = Path("results")
CASES_PER_CLASS = 30
MODEL = "gemini-3.1-flash-lite"


def fingerprints() -> dict[str, str]:
    """Hashes of everything that decides a test result: code, prompts, models and predictions."""
    files = [
        *Path("src/traceproof").rglob("*.py"),
        *Path("data/vesta").glob("scores_*_test.parquet"),
        Path("data/ibm/detector.json"),
        Path("data/ibm/test_scored_unlabelled.parquet"),
        Path("docs/PROTOCOL.md"),
    ]
    display = {"src/traceproof/eval/export_site.py", "src/traceproof/demo.py"}
    return {
        str(f): hashlib.sha256(f.read_bytes()).hexdigest()
        for f in sorted(files)
        if str(f) not in display
    }


def verify(frozen: dict) -> None:
    """Refuse to go on if anything changed since the freeze."""
    now = fingerprints()
    changed = [f for f in {*now, *frozen["sha256"]} if now.get(f) != frozen["sha256"].get(f)]
    if changed:
        raise SystemExit(f"Changed since the freeze: {', '.join(sorted(changed))}")


def balanced_cutoff(y, scores) -> float:
    """Detector cutoff with the best balanced accuracy, since the test cases are balanced."""
    y, scores = np.asarray(y).astype(bool), np.asarray(scores)
    options = np.unique(scores)
    value = [((scores[y] >= c).mean() + (scores[~y] < c).mean()) / 2 for c in options]
    return float(options[int(np.argmax(value))])


def main() -> None:
    alerts = queue(pd.read_parquet("data/ibm/validation_scored.parquet"), threshold())
    vesta, precision, frames = {}, {}, {}
    for path in sorted(RESULTS.glob("vesta_validation_*.json")):
        r = json.loads(path.read_text())
        vesta[r["variant"]] = {b: v["threshold"] for b, v in r["budgets"].items()}
        precision[r["variant"]] = r["average_precision"]
        frames[r["variant"]] = pd.read_parquet(
            f"data/vesta/scores_{r['variant']}_validation.parquet"
        )
    if not vesta:
        raise SystemExit("Train the Vesta models first.")
    frozen = {
        "alert_budget": ALERT_BUDGET,
        "alert_threshold": threshold(),
        "detector_cutoff_for_condition_a": balanced_cutoff(alerts.y, alerts.score),
        "past_rates": json.loads(Path("data/ibm/past_rates.json").read_text()),
        "cases_per_class": CASES_PER_CLASS,
        "agent_model": MODEL,
        "headline_model": max(precision, key=precision.get),
        "vesta_thresholds": vesta,
        "sha256": fingerprints(),
    }
    y = next(iter(frames.values())).y
    comparisons = {"split": "validation", **compare_variants(frames, y)}
    (RESULTS / "vesta_comparisons_validation.json").write_text(
        json.dumps(comparisons, indent=2) + "\n"
    )
    (RESULTS / "frozen.json").write_text(json.dumps(frozen, indent=2) + "\n")
    print(json.dumps(frozen, indent=2))


if __name__ == "__main__":
    main()
