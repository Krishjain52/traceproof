"""Collect every setting chosen on validation into results/frozen.json, before any test run."""

import hashlib
import json
from pathlib import Path

import numpy as np
import pandas as pd

from traceproof.agent import prompts
from traceproof.eval.cases import ALERT_BUDGET, queue, threshold

RESULTS = Path("results")
CASES_PER_CLASS = 30
MODEL = "gemini-3.5-flash-lite"


def balanced_cutoff(y, scores) -> float:
    """Detector cutoff with the best balanced accuracy, since the test cases are balanced."""
    y, scores = np.asarray(y).astype(bool), np.asarray(scores)
    options = np.unique(scores)
    value = [((scores[y] >= c).mean() + (scores[~y] < c).mean()) / 2 for c in options]
    return float(options[int(np.argmax(value))])


def main() -> None:
    alerts = queue(pd.read_parquet("data/ibm/validation_scored.parquet"), threshold())
    text = json.dumps(
        [prompts.TOOL_AGENT, prompts.ONE_SHOT, prompts.REPAIR, prompts.TOOLS, prompts.SUBMIT]
    )
    vesta = {}
    for path in sorted(RESULTS.glob("vesta_validation_*.json")):
        r = json.loads(path.read_text())
        vesta[r["variant"]] = {b: v["threshold"] for b, v in r["budgets"].items()}
    if not vesta:
        raise SystemExit("Train the Vesta models first.")
    frozen = {
        "alert_budget": ALERT_BUDGET,
        "alert_threshold": threshold(),
        "detector_cutoff_for_condition_a": balanced_cutoff(alerts.y, alerts.score),
        "past_rates": json.loads(Path("data/ibm/past_rates.json").read_text()),
        "cases_per_class": CASES_PER_CLASS,
        "agent_model": MODEL,
        "prompt_sha256": hashlib.sha256(text.encode()).hexdigest(),
        "vesta_thresholds": vesta,
    }
    (RESULTS / "frozen.json").write_text(json.dumps(frozen, indent=2) + "\n")
    print(json.dumps(frozen, indent=2))


if __name__ == "__main__":
    main()
