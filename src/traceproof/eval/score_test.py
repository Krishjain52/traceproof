"""Score the frozen test predictions. A human runs this once per part:  make score-vesta, ...

Every run is appended to results/ledger.jsonl with the hashes of what was scored. A rerun
needs a written reason, and both runs stay on record.
"""

import argparse
import hashlib
import json
import subprocess
from datetime import UTC, datetime
from pathlib import Path

import pandas as pd

from traceproof.eval import agent_report
from traceproof.eval.freeze import verify
from traceproof.eval.metrics import at_threshold, average_precision
from traceproof.eval.vesta_report import compare_variants, report

RESULTS = Path("results")
SEALED = Path.home() / "traceproof-sealed"


def score_vesta(sealed: Path, frozen: dict, data: Path = Path("data/vesta")) -> tuple[dict, list]:
    labels = pd.read_parquet(sealed / "vesta/vesta_test_labels.parquet")
    y = labels.set_index("TransactionID").isFraud
    out, used, frames = {}, [], {}
    for variant, thresholds in frozen["vesta_thresholds"].items():
        path = data / f"scores_{variant}_test.parquet"
        frame = pd.read_parquet(path)
        if len(frame) != len(y):
            raise RuntimeError(f"{variant}: predictions and labels differ in length")
        frames[variant] = frame
        out[variant] = report(frame.assign(y=y.loc[frame.index]), thresholds)
        used.append(path)
    result = {
        "data": "Vesta / IEEE-CIS (real, anonymised)",
        "split": "test",
        "headline_model": frozen["headline_model"],
        "models": out,
        "comparisons": compare_variants(frames, y),
    }
    return result, used


def _labelled_test(sealed: Path) -> pd.DataFrame:
    tx = pd.read_parquet("data/public/ibm_test_unlabelled.parquet")
    return tx.merge(pd.read_parquet(sealed / "ibm/ibm_test_labels.parquet"), on="txn_id")


def score_detector(sealed: Path, frozen: dict) -> tuple[dict, list]:
    path = Path("data/ibm/test_scored_unlabelled.parquet")
    scored, tx = pd.read_parquet(path), _labelled_test(sealed)
    tx = tx[tx.is_laundering == 1]
    day = tx.ts.dt.date
    bad = set(zip(day, tx.from_account, strict=True)) | set(zip(day, tx.to_account, strict=True))
    days = pd.to_datetime(scored.day).dt.date
    y = pd.Series([(d, a) in bad for d, a in zip(days, scored.account, strict=True)]).astype(int)
    return {
        "data": "IBM AMLworld HI-Small (synthetic)", "split": "test", "unit": "account-day",
        "rows": len(scored), "positive_rate": float(y.mean()),
        "average_precision": average_precision(y, scored.score),
        "at_alert_threshold": at_threshold(y, scored.score, frozen["alert_threshold"]),
    }, [path]  # fmt: skip


def true_patterns(sealed: Path, cases: list[dict]) -> dict[str, set]:
    """Accounts in the laundering patterns that touch each case on its alert day, up to then."""
    files = ("ibm_train", "ibm_validation", "ibm_test_unlabelled")
    columns = ["txn_id", "ts", "from_account", "to_account"]
    tx = pd.concat(pd.read_parquet(f"data/public/{f}.parquet", columns=columns) for f in files)
    steps = pd.read_parquet(sealed / "ibm/ibm_patterns_sealed.parquet").merge(tx, on="txn_id")
    out = {}
    for c in cases:
        as_of = pd.Timestamp(c["as_of"])
        past = steps[steps.ts <= as_of]
        mine = (past.from_account == c["account"]) | (past.to_account == c["account"])
        ids = past[mine & (past.ts.dt.date == as_of.date())].pattern_id
        hit = past[past.pattern_id.isin(ids)]
        out[c["case_id"]] = set(hit.from_account) | set(hit.to_account)
    return out


def score_agent(sealed: Path, frozen: dict) -> tuple[dict, list]:
    cases_path, runs_path = Path("data/ibm/test_cases.json"), Path("data/ibm/test_runs.jsonl")
    cases = json.loads(cases_path.read_text())
    runs = [json.loads(line) for line in runs_path.open()]
    labels = json.loads((sealed / "ibm/case_key.json").read_text())
    result = agent_report.score(
        runs, labels, {c["case_id"]: c["score"] for c in cases},
        frozen["detector_cutoff_for_condition_a"],
    )  # fmt: skip
    accounts = {c["case_id"]: c["account"] for c in cases}
    patterns = true_patterns(sealed, cases)
    result["evidence_recall"] = {
        c: agent_report.evidence_recall(
            [r for r in runs if r["condition"] == c], accounts, patterns
        )
        for c in "BD"
    }
    note = "Balanced sample of alerts, not the real-world rate."
    return {"data": "IBM AMLworld HI-Small (synthetic)", "split": "test", "note": note,
            "model": frozen["agent_model"], **result}, [cases_path, runs_path]  # fmt: skip


PARTS = {"vesta": score_vesta, "detector": score_detector, "agent": score_agent}


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("part", choices=sorted(PARTS))
    p.add_argument("--reason", help="required when scoring a part again")
    a = p.parse_args()
    ledger = RESULTS / "ledger.jsonl"
    earlier = [json.loads(x) for x in ledger.open()] if ledger.exists() else []
    run = 1 + sum(e["part"] == a.part for e in earlier)
    if run > 1 and not a.reason:
        raise SystemExit("Already scored. A rerun needs --reason, and both runs are published.")
    frozen = json.loads((RESULTS / "frozen.json").read_text())
    verify(frozen)
    result, used = PARTS[a.part](SEALED, frozen)
    commit = subprocess.run(
        ["git", "rev-parse", "HEAD"], check=False, capture_output=True, text=True
    ).stdout.strip()
    entry = {
        "part": a.part, "run": run, "time": datetime.now(UTC).isoformat(timespec="seconds"),
        "commit": commit, "reason": a.reason or "first scoring",
        "sha256": {str(f): hashlib.sha256(f.read_bytes()).hexdigest() for f in used},
    }  # fmt: skip
    suffix = "" if run == 1 else f"_run{run}"
    (RESULTS / f"test_{a.part}{suffix}.json").write_text(json.dumps(result, indent=2) + "\n")
    with ledger.open("a") as f:
        f.write(json.dumps(entry) + "\n")
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
