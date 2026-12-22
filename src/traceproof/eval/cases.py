"""Draw evaluation cases from the alert queue. Validation cases only; see draw_test.py."""

import json
from datetime import datetime, time
from pathlib import Path

import duckdb
import numpy as np
import pandas as pd
import xgboost as xgb

ALERT_BUDGET = "0.005"
SEED = 7


def queue(scored: pd.DataFrame, threshold: float) -> pd.DataFrame:
    """All alerts at the frozen threshold, one per account (its first alert)."""
    alerts = scored[scored.score >= threshold].sort_values(["day", "account"])
    return alerts.drop_duplicates("account").reset_index(drop=True)


def draw(alerts: pd.DataFrame, y, per_class: int, seed: int = SEED) -> pd.DataFrame:
    """Equal numbers of laundering and innocent alerts, both from the same queue."""
    rng, y = np.random.default_rng(seed), np.asarray(y)
    picked = [rng.choice(np.flatnonzero(y == c), per_class, replace=False) for c in (0, 1)]
    return alerts.iloc[rng.permutation(np.concatenate(picked))].reset_index(drop=True)


def with_explanations(cases: pd.DataFrame, model_path: Path, prefix: str) -> list[dict]:
    model = xgb.Booster(model_file=str(model_path))
    names = model.feature_names
    parts = model.predict(xgb.DMatrix(cases[names].astype(float)), pred_contribs=True)[:, :-1]
    out = []
    for i, row in cases.iterrows():
        top = np.argsort(-np.abs(parts[i]))[:5]
        score = round(float(row.score), 4)
        out.append(
            {
                "case_id": f"{prefix}{i + 1:03d}",
                "account": row.account,
                "as_of": datetime.combine(
                    pd.Timestamp(row.day).date(), time(23, 59, 59)
                ).isoformat(),
                "score": score,
                "explanation": {
                    "account": row.account,
                    "score": score,
                    "main_features": [
                        {
                            "feature": names[j],
                            "value": None if pd.isna(row[names[j]]) else float(row[names[j]]),
                            "pushes_score": "up" if parts[i][j] > 0 else "down",
                        }
                        for j in top
                    ],
                },
            }
        )
    return out


def past_rates(alerts: pd.DataFrame, bands: int = 5) -> list[dict]:
    """How often validation alerts in each score band were laundering. Frozen before the test."""
    order = np.array_split(alerts.sort_values("score").index.to_numpy(), bands)
    out, floor = [], 0.0
    for i, idx in enumerate(order):
        part = alerts.loc[idx]
        top = 1.0 if i == bands - 1 else round(float(part.score.max()), 4)
        out.append({"from": floor, "to": top, "rate": round(float(part.y.mean()), 2)})
        floor = top
    return out


def add_past_rate(cases: list[dict], rates: list[dict]) -> list[dict]:
    def text(score):
        band = next(r for r in rates if score <= r["to"])
        return f"{band['rate']:.0%} of past alerts scoring {band['from']} to {band['to']} were laundering"

    return [c | {"past_rate": text(c["score"])} for c in cases]


def threshold() -> float:
    report = json.loads(Path("results/ibm_detector_validation.json").read_text())
    return report["budgets"][ALERT_BUDGET]["threshold"]


def connect() -> duckdb.DuckDBPyConnection:
    """The unlabelled base table that both the tools and the checker read."""
    con = duckdb.connect()
    con.execute("SET memory_limit = '6GB'")
    con.execute(
        """CREATE TABLE tx AS
        SELECT * EXCLUDE (is_laundering) FROM 'data/public/ibm_train.parquet' UNION ALL
        SELECT * EXCLUDE (is_laundering) FROM 'data/public/ibm_validation.parquet' UNION ALL
        SELECT * FROM 'data/public/ibm_test_unlabelled.parquet'"""
    )
    return con


def main() -> None:
    alerts = queue(pd.read_parquet("data/ibm/validation_scored.parquet"), threshold())
    cases = draw(alerts, alerts.y, per_class=15)
    listed = with_explanations(cases, Path("data/ibm/detector.json"), "V")
    Path("data/ibm/validation_cases.json").write_text(json.dumps(listed, indent=1))
    labels = {c["case_id"]: int(y) for c, y in zip(listed, cases.y, strict=True)}
    Path("data/ibm/validation_labels.json").write_text(json.dumps(labels))
    # A second, separate draw checks prompt changes on cases that did not inspire them.
    unused = alerts[~alerts.account.isin(cases.account)].reset_index(drop=True)
    fresh = draw(unused, unused.y, per_class=10, seed=SEED + 1)
    rest = unused[~unused.account.isin(fresh.account)]
    rates = past_rates(rest.reset_index(drop=True))
    Path("data/ibm/past_rates.json").write_text(json.dumps(rates))
    listed_b = add_past_rate(with_explanations(fresh, Path("data/ibm/detector.json"), "W"), rates)
    Path("data/ibm/validation2_cases.json").write_text(json.dumps(listed_b, indent=1))
    labels = {c["case_id"]: int(y) for c, y in zip(listed_b, fresh.y, strict=True)}
    Path("data/ibm/validation2_labels.json").write_text(json.dumps(labels))
    print(len(listed_b), "fresh cases;", rates)
    print(len(alerts), "alerts,", int(alerts.y.sum()), "laundering; drew", len(listed), "cases")


if __name__ == "__main__":
    main()
