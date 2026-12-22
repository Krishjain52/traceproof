"""Write the results section of the README from results/*.json, so no number is typed by hand."""

import json
from pathlib import Path

R = Path("results")
START, END = "<!-- results -->", "<!-- /results -->"
MODELS = {
    "rules": "Simple rules", "logistic": "Logistic regression", "gnn": "Graph neural network",
    "graph_no_v": "XGBoost, graph features, no `V` columns",
    "tabular_no_v": "XGBoost, table features, no `V` columns",
    "graph": "XGBoost, graph features", "tabular": "XGBoost, table features",
}  # fmt: skip
METHODS = {
    "always_escalate": "Escalate everything", "A_detector": "Detector alone",
    "B_one_shot": "One-shot LLM", "D_before_checker": "Full system, before the checker",
    "D_full_system": "Full system",
}  # fmt: skip


def load(name: str):
    path = R / f"{name}.json"
    return json.loads(path.read_text()) if path.exists() else None


def span(x) -> str:
    return f"{x[0]:.3f} to {x[1]:.3f}"


def fraud(t: dict) -> list[str]:
    head = t["models"][t["headline_model"]]
    b, graph = head["budgets"]["0.05"], t["comparisons"]["graph_features"]
    out = [
        "### Fraud detection (real, anonymised card payments)", "",
        (f"On {head['rows']:,} later transactions, the chosen model caught **{b['recall']:.1%} of fraud "
        f"at {b['precision']:.1%} precision** while flagging {b['flag_rate']:.1%} of payments. The "
        f"fraud rate is {head['fraud_rate']:.1%}."), "",
        "| Model | Average precision | 95% interval | Fraud caught | Precision |",
        "|---|---|---|---|---|",
    ]  # fmt: skip
    for k, name in sorted(MODELS.items(), key=lambda x: t["models"][x[0]]["average_precision"]):
        m = t["models"][k]
        c = m["budgets"]["0.05"]
        name = f"**{name}** (chosen on validation)" if k == t["headline_model"] else name
        out.append(f"| {name} | {m['average_precision']:.3f} | {span(m['interval_95']['average_precision'])}"
                   f" | {c['recall']:.1%} | {c['precision']:.1%} |")  # fmt: skip
    out += ["", (f"Graph features did not measurably help: they changed average precision by "
            f"{graph['difference']:+.3f} (95% interval {graph['interval_95'][0]:+.3f} to "
            f"{graph['interval_95'][1]:+.3f}). The graph network lost to XGBoost.")]  # fmt: skip
    if (m := load("rescore_match_test")) and m["match"]:
        text = (
            f"A second scorer, written without seeing the first, checked {m['numbers_compared']} numbers. "
            f"{m['identical']} were identical. The rest differ by at most {m['largest_difference']:.4f}, "
            "because the two place a cutoff slightly differently between the same two scores."
        )
        out += ["", text]
    return out


def agent(a: dict) -> list[str]:
    c, u = a["D_versus_A"], a["unsupported_claims"]
    out = ["", "### Does the agent help? (synthetic data)", "",
           (f"{a['cases']} test alerts, half laundering and half innocent. This balance is deliberate and "
           "is not the real-world rate."), "",
           "| Method | Correct | Decided | Laundering escalated | Innocent cleared |",
           "|---|---|---|---|---|"]  # fmt: skip
    for k, name in METHODS.items():
        v = a["verdicts"][k]
        cells = [f"{v[m]['hits']} of {v[m]['n']}" for m in
                 ("correct_overall", "coverage", "laundering_escalated", "innocent_cleared")]  # fmt: skip
        out.append(f"| {name} | {' | '.join(cells)} |")
    rate = lambda x: f"{x['hits']} of {x['n']}"
    out += ["", (f"Against the detector alone, the full system fixed **{c['helped']}** decisions and broke "
            f"**{c['hurt']}** (exact McNemar p = {c['mcnemar_exact_p']:.2f}). Unsupported claims went from "
            f"{rate(u['D_before_checker'])} before the checker to {rate(u['D_after_checker'])} after it.")]  # fmt: skip
    return out


def main() -> None:
    lines = ["## Results", ""]
    lines += fraud(load("test_vesta"))
    if a := load("test_agent"):
        lines += agent(a)
    if k := load("checker_error_rates"):
        lines += ["", "### Checker (synthetic data)", "",
                  (f"It caught {k['corrupted_claims_caught']:,} of {k['corrupted_claims']:,} deliberately "
                  f"corrupted claims and wrongly rejected {k['correct_claims_rejected']} of "
                  f"{k['correct_claims']} correct ones.")]  # fmt: skip
    path = Path("README.md")
    text = path.read_text()
    before, rest = text.split(START, 1)
    after = rest.split(END, 1)[1] if END in rest else rest
    path.write_text(before + START + "\n" + "\n".join(lines) + "\n" + END + after)


if __name__ == "__main__":
    main()
