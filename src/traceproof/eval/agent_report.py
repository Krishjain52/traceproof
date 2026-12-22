"""Score investigations against labels. Pure functions, used for validation and test."""

import numpy as np
from scipy.stats import binomtest

RIGHT = {1: "escalate", 0: "likely_legitimate"}


def _rate(hits: int, n: int) -> dict:
    if not n:
        return {"hits": hits, "n": n, "rate": None}
    ci = binomtest(hits, n).proportion_ci(method="wilson")
    return {"hits": hits, "n": n, "rate": hits / n, "interval_95": [ci.low, ci.high]}


def verdicts(decisions: dict[str, str], labels: dict[str, int]) -> dict:
    """needs_human counts as not covered, and as not correct in the overall rate."""
    ids = sorted(labels)
    covered = [i for i in ids if decisions[i] != "needs_human"]
    right = [i for i in covered if decisions[i] == RIGHT[labels[i]]]
    bad = [i for i in ids if labels[i]]
    good = [i for i in ids if not labels[i]]
    return {
        "coverage": _rate(len(covered), len(ids)),
        "correct_when_covered": _rate(len(right), len(covered)),
        "correct_overall": _rate(len(right), len(ids)),
        "laundering_escalated": _rate(sum(decisions[i] == "escalate" for i in bad), len(bad)),
        "innocent_cleared": _rate(
            sum(decisions[i] == "likely_legitimate" for i in good), len(good)
        ),
        "innocent_escalated": _rate(sum(decisions[i] == "escalate" for i in good), len(good)),
    }


def compare(new: dict, old: dict, labels: dict, rounds: int = 5000, seed: int = 7) -> dict:
    """Cases where `new` decides: did it fix or break the decision `old` made?"""
    ids = sorted(labels)

    def ok(d, i):
        return d[i] == RIGHT[labels[i]]

    both = [i for i in ids if "needs_human" not in (new[i], old[i])]
    helped = sum(ok(new, i) and not ok(old, i) for i in both)
    hurt = sum(ok(old, i) and not ok(new, i) for i in both)
    difference = np.array([int(ok(new, i)) - int(ok(old, i)) for i in ids])
    rng = np.random.default_rng(seed)
    means = difference[rng.integers(0, len(ids), (rounds, len(ids)))].mean(axis=1)
    return {
        "cases_both_decided": len(both),
        "helped": helped,
        "hurt": hurt,
        "mcnemar_exact_p": float(binomtest(helped, helped + hurt).pvalue) if helped + hurt else 1.0,
        "correct_overall_difference": float(difference.mean()),
        "difference_interval_95": [float(v) for v in np.percentile(means, [2.5, 97.5])],
    }


def claim_rates(runs: list[dict], stage: str) -> dict:
    claims = [c for r in runs for c in r[stage]["claims"]]
    return _rate(sum(c["status"] != "supported" for c in claims), len(claims))


def evidence_recall(runs: list[dict], accounts: dict[str, str], patterns: dict[str, set]) -> dict:
    """Share of the true pattern's other accounts that appear in supported claims."""
    found = total = cases = 0
    for r in runs:
        truth = patterns.get(r["case_id"], set()) - {accounts[r["case_id"]]}
        if not truth:
            continue
        cited = set()
        for c in r["final"]["claims"]:
            if c["status"] == "supported":
                cited |= {c["claim"]["account"], c["claim"].get("target")}
        cases, total, found = cases + 1, total + len(truth), found + len(truth & cited)
    return {"cases": cases, "pattern_accounts": _rate(found, total)}


def cost(runs: list[dict]) -> dict:
    def middle(key):
        return float(np.median([r[key] for r in runs]))

    return {
        "median_requests": middle("requests"),
        "median_input_tokens": middle("input_tokens"),
        "median_output_tokens": middle("output_tokens"),
        "median_model_seconds": middle("model_seconds"),
        "median_tool_calls": float(np.median([len(r["tool_log"]) for r in runs])),
    }


def score(runs: list[dict], labels: dict, scores: dict, cutoff: float) -> dict:
    """runs hold conditions B and D. A is the detector with a cutoff chosen on validation."""
    by = {c: [r for r in runs if r["condition"] == c] for c in "BD"}
    for c, rs in by.items():
        if sorted(r["case_id"] for r in rs) != sorted(labels):
            raise ValueError(f"condition {c} does not cover every case exactly once")
    decisions = {
        "always_escalate": dict.fromkeys(labels, "escalate"),
        "A_detector": {
            i: "escalate" if scores[i] >= cutoff else "likely_legitimate" for i in labels
        },
        **{
            name: {r["case_id"]: r["final"]["recommendation"] for r in by[c]}
            for name, c in (("B_one_shot", "B"), ("D_full_system", "D"))
        },
        "D_before_checker": {r["case_id"]: r["first"]["recommendation"] for r in by["D"]},
    }
    d = decisions["D_full_system"]
    return {
        "cases": len(labels),
        "verdicts": {k: verdicts(v, labels) for k, v in decisions.items()},
        "D_versus_A": compare(d, decisions["A_detector"], labels),
        "D_versus_B": compare(d, decisions["B_one_shot"], labels),
        "unsupported_claims": {
            "B": claim_rates(by["B"], "final"),
            "D_before_checker": claim_rates(by["D"], "first"),
            "D_after_checker": claim_rates(by["D"], "final"),
        },
        "cost": {c: cost(rs) for c, rs in by.items()},
        "per_case": {
            i: {"label": labels[i], **{k: v[i] for k, v in decisions.items()}}
            for i in sorted(labels)
        },
    }
