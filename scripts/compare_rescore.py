"""Compare our published fraud-model results with the independently written scorer.

The two scorers may place a cutoff differently between the same two validation scores. Ours sits
just above the first row left out; the other sits on the last row flagged. New rows that score
between them are flagged by one scorer only. So the rule is exact, not a tolerance:

- numbers that use no cutoff must be identical
- if no row falls between the cutoffs, the numbers at that cutoff must be identical
- otherwise the flag rate must differ by exactly those k rows, the caught fraud by at most k rows,
  and precision must follow from the two
"""

import json
import sys
from pathlib import Path

import pandas as pd

RESULTS = Path("results")
SAME = 1e-9


def ours(split: str) -> dict:
    if split == "test":
        return json.loads((RESULTS / "test_vesta.json").read_text())["models"]
    files = RESULTS.glob("vesta_validation_*.json")
    return {f.stem.removeprefix("vesta_validation_"): json.loads(f.read_text()) for f in files}


def main() -> None:
    split = sys.argv[1]
    theirs = json.loads(Path(sys.argv[2]).read_text())["models"]
    mine = ours(split)
    if set(mine) != set(theirs):
        raise SystemExit("The two scorers cover different models.")
    compared = identical = 0
    problems, moved, largest = [], [], (0.0, "")

    def check(name: str, a: float, b: float, allowed: bool = False) -> None:
        nonlocal compared, identical, largest
        gap = abs(a - b)
        compared, identical = compared + 1, identical + (gap < SAME)
        largest = max(largest, (gap, name))
        if gap >= SAME and not allowed:
            problems.append(name)

    for v, m in mine.items():
        t = theirs[v]
        frame = pd.read_parquet(f"data/vesta/scores_{v}_{split}.parquet")
        check(f"{v} rows", m["rows"], t["rows"])
        check(f"{v} average precision", m["average_precision"], t["average_precision"])
        for group in ("seen", "unseen"):
            check(f"{v} {group}", m[f"{group}_customers"]["average_precision"],
                  t[f"average_precision_{group}"])  # fmt: skip
        fraud = t["fraud"]
        for b, x in m["budgets"].items():
            y = t["budgets"][b]
            flagged = [int((frame.score >= z["threshold"]).sum()) for z in (x, y)]
            k = flagged[0] - flagged[1]  # ours has the lower cutoff, so it can only flag more
            for key in ("flag_rate", "precision", "recall"):
                check(f"{v} {key} at {b}", x[key], y[key], allowed=k != 0)
            if b == "0.05":
                check(f"{v} recall by value", m["recall_by_value"], t["recall_by_value"], k != 0)
            if k:
                caught = [z["recall"] * fraud for z in (x, y)]
                extra = caught[0] - caught[1]
                explained = (
                    abs(extra - round(extra)) < 1e-6
                    and 0 <= round(extra) <= k
                    and all(abs(z["flag_rate"] * m["rows"] - f) < 1e-6
                            and abs(z["precision"] * f - c) < 1e-6
                            for z, f, c in zip((x, y), flagged, caught, strict=True))
                )  # fmt: skip
                moved.append({"model": v, "budget": b, "rows_between_cutoffs": k,
                              "of_which_fraud": round(extra)})  # fmt: skip
                if not explained:
                    problems.append(f"{v} at {b}: rows between cutoffs do not explain the gap")
    out = {
        "split": split,
        "numbers_compared": compared,
        "identical": identical,
        "differ_only_through_rows_between_cutoffs": compared - identical - len(problems),
        "unexplained": problems,
        "largest_difference": largest[0],
        "largest_difference_in": largest[1],
        "rows_between_cutoffs": moved,
        "match": not problems,
    }
    (RESULTS / f"rescore_match_{split}.json").write_text(json.dumps(out, indent=2) + "\n")
    print(json.dumps(out, indent=2))
    if problems:
        raise SystemExit("The scorers disagree. Do not publish until this is explained.")


if __name__ == "__main__":
    main()
