"""Compare our published fraud-model results with the independently written scorer."""

import json
import sys
from pathlib import Path

RESULTS = Path("results")
LIMIT = 5e-4  # cutoffs may sit anywhere between two scores, which can move a few test rows


def ours(split: str) -> dict:
    if split == "test":
        return json.loads((RESULTS / "test_vesta.json").read_text())["models"]
    files = RESULTS.glob("vesta_validation_*.json")
    return {f.stem.removeprefix("vesta_validation_"): json.loads(f.read_text()) for f in files}


def main() -> None:
    split = sys.argv[1]
    theirs = json.loads(Path(sys.argv[2]).read_text())["models"]
    mine, rows = ours(split), []
    if set(mine) != set(theirs):
        raise SystemExit("The two scorers cover different models.")
    for v, m in mine.items():
        t = theirs[v]
        pairs = {
            "rows": (m["rows"], t["rows"]),
            "average_precision": (m["average_precision"], t["average_precision"]),
            "seen": (m["seen_customers"]["average_precision"], t["average_precision_seen"]),
            "unseen": (m["unseen_customers"]["average_precision"], t["average_precision_unseen"]),
            "recall_by_value": (m["recall_by_value"], t["recall_by_value"]),
        }
        for b, x in m["budgets"].items():
            for k in ("flag_rate", "precision", "recall"):
                pairs[f"{k}@{b}"] = (x[k], t["budgets"][b][k])
        rows += [(abs(a - b), v, k, a, b) for k, (a, b) in pairs.items()]
    rows.sort(reverse=True)
    exact = max(r[0] for r in rows if "@" not in r[2] and r[2] != "recall_by_value")
    out = {
        "split": split,
        "numbers_compared": len(rows),
        "identical_to_1e-9": sum(r[0] < 1e-9 for r in rows),
        "largest_difference": rows[0][0],
        "largest_difference_in": f"{rows[0][1]} {rows[0][2]}",
        "largest_average_precision_difference": exact,
        "match": exact < 1e-9 and rows[0][0] < LIMIT,
    }
    (RESULTS / f"rescore_match_{split}.json").write_text(json.dumps(out, indent=2) + "\n")
    print(json.dumps(out, indent=2))
    if not out["match"]:
        raise SystemExit("The scorers disagree. Do not publish until this is explained.")


if __name__ == "__main__":
    main()
