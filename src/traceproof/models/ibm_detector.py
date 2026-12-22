"""Train the alert detector for the IBM data (synthetic) and score validation and test days.

An account-day belongs to a split only when the whole day does. The two days that contain a
split boundary are left out of all three.
"""

import json
from datetime import date
from pathlib import Path

import duckdb
import numpy as np
import xgboost as xgb

from traceproof.eval.metrics import at_threshold, average_precision, threshold_for_budget
from traceproof.features.ibm_alerts import build, fit_medians

PUBLIC, OUT, RESULTS = Path("data/public"), Path("data/ibm"), Path("results")
DAYS = {
    "fit": (date(2022, 9, 1), date(2022, 9, 4)),
    "early_stop": (date(2022, 9, 5), date(2022, 9, 5)),
    "validation": (date(2022, 9, 7), date(2022, 9, 7)),
    "test": (date(2022, 9, 9), date(2022, 9, 10)),
}
BUDGETS = (0.001, 0.005, 0.01, 0.02, 0.05)
SEED = 7


def load(con) -> None:
    con.execute("SET memory_limit = '8GB'")
    con.execute(f"CREATE TABLE train AS SELECT * FROM '{PUBLIC}/ibm_train.parquet'")
    con.execute(
        f"""CREATE TABLE tx AS SELECT * EXCLUDE (is_laundering) FROM train
        UNION ALL SELECT * EXCLUDE (is_laundering) FROM '{PUBLIC}/ibm_validation.parquet'
        UNION ALL SELECT * FROM '{PUBLIC}/ibm_test_unlabelled.parquet'"""
    )
    con.execute(
        f"""CREATE TABLE bad AS SELECT DISTINCT ts::DATE AS day, unnest([from_account, to_account])
        AS account FROM (SELECT * FROM train UNION ALL
                         SELECT * FROM '{PUBLIC}/ibm_validation.parquet') WHERE is_laundering = 1"""
    )


def main() -> None:
    con = duckdb.connect()
    load(con)
    fit_medians(con, "train", "medians")
    build(con, "tx", "medians", "features")

    def part(name: str, labelled: bool = True):
        a, b = DAYS[name]
        y = ", (b.account IS NOT NULL)::INT AS y" if labelled else ""
        join = "LEFT JOIN bad b USING (account, day)" if labelled else ""
        sql = f"SELECT f.*{y} FROM features f {join} WHERE f.day BETWEEN ? AND ? ORDER BY day, account"
        return con.execute(sql, [a, b]).df()

    fit, stop, val = part("fit"), part("early_stop"), part("validation")
    columns = [c for c in fit.columns if c not in ("day", "account", "y")]
    model = xgb.XGBClassifier(
        n_estimators=600, max_depth=7, learning_rate=0.08, subsample=0.8, colsample_bytree=0.7,
        min_child_weight=5, tree_method="hist", eval_metric="aucpr", early_stopping_rounds=40,
        random_state=SEED, n_jobs=8,
    )  # fmt: skip
    model.fit(fit[columns], fit.y, eval_set=[(stop[columns], stop.y)], verbose=False)
    scores = model.predict_proba(val[columns])[:, 1]
    rule = (val.sources + val.destinations).to_numpy()
    gain = model.get_booster().get_score(importance_type="gain")
    report = {
        "data": "IBM AMLworld HI-Small (synthetic)",
        "unit": "account-day",
        "split": "validation",
        "rows": {"fit": len(fit), "early_stop": len(stop), "validation": len(val)},
        "positive_rate": {"fit": float(fit.y.mean()), "validation": float(val.y.mean())},
        "trees": int(model.best_iteration + 1),
        "average_precision": {
            "xgboost": average_precision(val.y, scores),
            "rule_counterparty_count": average_precision(val.y, rule),
        },
        "budgets": {},
        "top_features_by_gain": sorted(gain, key=gain.get, reverse=True)[:10],
    }
    for b in BUDGETS:
        t = threshold_for_budget(scores, b)
        report["budgets"][str(b)] = {"threshold": t, **at_threshold(val.y, scores, t)}
    OUT.mkdir(parents=True, exist_ok=True)
    RESULTS.mkdir(exist_ok=True)
    model.save_model(OUT / "detector.json")
    val.assign(score=scores).to_parquet(OUT / "validation_scored.parquet")
    test = part("test", labelled=False)
    test.assign(score=np.asarray(model.predict_proba(test[columns])[:, 1])).to_parquet(
        OUT / "test_scored_unlabelled.parquet"
    )
    (RESULTS / "ibm_detector_validation.json").write_text(json.dumps(report, indent=2) + "\n")
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
