"""Draw the test cases. A human runs this once, after the freeze:  make draw-cases

It reads sealed labels to balance the sample, writes the cases without labels, and keeps the
answer key in the sealed folder.
"""

import argparse
import json
import secrets
import subprocess
from pathlib import Path

import pandas as pd

from traceproof.eval.cases import add_past_rate, draw, queue, with_explanations
from traceproof.eval.freeze import verify


def draw_test(scored: Path, model: Path, sealed: Path, out: Path, frozen: dict) -> int:
    key = sealed / "case_key.json"
    if key.exists() or out.exists():
        raise SystemExit("Test cases were already drawn. Nothing was changed.")
    alerts = queue(pd.read_parquet(scored), frozen["alert_threshold"])
    labels = pd.read_parquet(sealed / "ibm_test_labels.parquet")
    tx = pd.read_parquet(
        "data/public/ibm_test_unlabelled.parquet",
        columns=["txn_id", "ts", "from_account", "to_account"],
    ).merge(labels[labels.is_laundering == 1][["txn_id"]], on="txn_id")
    day = tx.ts.dt.date
    bad = set(zip(day, tx.from_account, strict=True)) | set(zip(day, tx.to_account, strict=True))
    y = [
        int((d, a) in bad)
        for d, a in zip(pd.to_datetime(alerts.day).dt.date, alerts.account, strict=True)
    ]
    # A fixed seed would let anyone replay the draw and recover the labels from the case order.
    seed = secrets.randbits(128)
    cases = draw(alerts.assign(y=y), y, frozen["cases_per_class"], seed)
    listed = add_past_rate(with_explanations(cases, model, "T"), frozen["past_rates"])
    key.write_text(json.dumps({c["case_id"]: int(v) for c, v in zip(listed, cases.y, strict=True)}))
    (sealed / "draw_seed.txt").write_text(str(seed))
    out.write_text(json.dumps(listed, indent=1))
    return len(listed)


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--sealed", type=Path, default=Path.home() / "traceproof-sealed/ibm")
    a = p.parse_args()
    if subprocess.run(
        ["git", "rev-parse", "-q", "--verify", "freeze-v1"], check=False, capture_output=True
    ).returncode:
        raise SystemExit("Freeze the protocol first (tag freeze-v1).")
    frozen = json.loads(Path("results/frozen.json").read_text())
    verify(frozen)
    n = draw_test(
        Path("data/ibm/test_scored_unlabelled.parquet"), Path("data/ibm/detector.json"), a.sealed,
        Path("data/ibm/test_cases.json"), frozen,
    )  # fmt: skip
    print(f"Drew {n} test cases. No labels were shown.")


if __name__ == "__main__":
    main()
