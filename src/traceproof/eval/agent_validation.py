"""Score agent runs on validation cases and keep every version's result, good or bad."""

import argparse
import json
from pathlib import Path

import pandas as pd

from traceproof.eval.agent_report import score
from traceproof.eval.cases import queue, threshold
from traceproof.eval.freeze import balanced_cutoff


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("version")
    p.add_argument("note")
    p.add_argument("cases", type=Path)
    p.add_argument("labels", type=Path)
    p.add_argument("runs", type=Path, nargs="+")
    a = p.parse_args()
    runs = [json.loads(line) for f in a.runs for line in f.open()]
    cases = {c["case_id"]: c["score"] for c in json.loads(a.cases.read_text())}
    ran = {r["case_id"] for r in runs}  # a pilot may cover only the first cases in the file
    labels = {k: v for k, v in json.loads(a.labels.read_text()).items() if k in ran}
    alerts = queue(pd.read_parquet("data/ibm/validation_scored.parquet"), threshold())
    result = score(runs, labels, cases, balanced_cutoff(alerts.y, alerts.score))
    path = Path("results/agent_validation.json")
    history = json.loads(path.read_text()) if path.exists() else {
        "data": "IBM AMLworld HI-Small (synthetic), validation alerts", "versions": {}}  # fmt: skip
    history["versions"][a.version] = {"note": a.note, **result}
    path.write_text(json.dumps(history, indent=2) + "\n")
    for k, v in result["verdicts"].items():
        print(f"{k:18}", {m: f"{x['hits']}/{x['n']}" for m, x in v.items()})
    print({k: result["D_versus_A"][k] for k in ("helped", "hurt", "mcnemar_exact_p")})


if __name__ == "__main__":
    main()
