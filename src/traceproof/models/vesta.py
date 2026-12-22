"""Fraud models on the Vesta data (real, anonymised card transactions).

  python -m traceproof.models.vesta prepare
  python -m traceproof.models.vesta train <variant>

The last 15% of training time is used for early stopping, so validation stays clean for
choosing thresholds and comparing models. Test rows are scored without labels.
"""

import argparse
import json
from pathlib import Path

import duckdb
import numpy as np
import pandas as pd
import xgboost as xgb
from sklearn.impute import SimpleImputer
from sklearn.linear_model import LogisticRegression
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler

from traceproof.eval.metrics import threshold_for_budget
from traceproof.eval.vesta_report import report
from traceproof.features.vesta import KEYS, TabularEncoder, entity_features

PUBLIC, OUT, RESULTS = Path("data/public"), Path("data/vesta"), Path("results")
BUDGETS = (0.01, 0.02, 0.05, 0.10)
VARIANTS = ("rules", "logistic", "tabular", "tabular_no_v", "graph", "graph_no_v")
SEED = 7


def prepare() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    con = duckdb.connect()
    con.execute("SET memory_limit = '6GB'")
    files = ("vesta_train", "vesta_validation", "vesta_test_unlabelled")
    needed = "TransactionID, TransactionDT, TransactionAmt, card1, addr1, D1, P_emaildomain, " \
             "DeviceInfo, id_30, id_31, id_33"  # fmt: skip
    con.execute(
        "CREATE VIEW all_rows AS "
        + " UNION ALL ".join(f"SELECT {needed} FROM '{PUBLIC}/{f}.parquet'" for f in files)
    )
    entity_features(con, "all_rows").to_parquet(OUT / "entity.parquet")
    seen = con.execute(
        f"""WITH k AS ({KEYS.format(rows="all_rows")}),
        tr AS (SELECT DISTINCT proxy_customer FROM k
               WHERE t <= (SELECT max(TransactionDT) FROM '{PUBLIC}/vesta_train.parquet'))
        SELECT id, proxy_customer IS NOT NULL AND proxy_customer IN (SELECT * FROM tr
               WHERE proxy_customer IS NOT NULL) AS seen FROM k"""
    ).df()
    seen.set_index("id").to_parquet(OUT / "seen.parquet")
    train = pd.read_parquet(PUBLIC / "vesta_train.parquet").set_index("TransactionID", drop=False)
    encoder = TabularEncoder().fit(train)
    for name, file in zip(("train", "validation", "test"), files, strict=True):
        raw = train if name == "train" else pd.read_parquet(PUBLIC / f"{file}.parquet")
        raw = raw.set_index("TransactionID", drop=False)
        encoder.transform(raw).to_parquet(OUT / f"tabular_{name}.parquet")
        keep = ["TransactionDT", "TransactionAmt"] + ([] if name == "test" else ["isFraud"])
        raw[keep].to_parquet(OUT / f"meta_{name}.parquet")


def features(name: str, variant: str) -> pd.DataFrame:
    x = pd.read_parquet(OUT / f"tabular_{name}.parquet")
    if variant.endswith("_no_v") or variant in ("rules", "logistic"):
        x = x.drop(columns=[c for c in x.columns if c[0] == "V" and c[1:].isdigit()])
    if variant.startswith("graph") or variant == "rules":
        x = x.join(pd.read_parquet(OUT / "entity.parquet"))
    return x


def fit_predict(variant: str, x: dict, y: pd.Series, threads: int) -> tuple[dict, dict]:
    if variant == "rules":
        # Quick repeat use of a card, or an amount far above that card's average.
        def rule(f):
            return (f.card_addr_past_hour.fillna(0) + f.card_addr_amount_ratio.fillna(1)).to_numpy()

        return {k: rule(x[k]) for k in ("validation", "test")}, {}
    if variant == "logistic":
        model = make_pipeline(
            SimpleImputer(strategy="median", add_indicator=True),
            StandardScaler(),
            LogisticRegression(max_iter=300, C=0.1),
        )
        model.fit(x["train"], y)
        return {k: model.predict_proba(x[k])[:, 1] for k in ("validation", "test")}, {}
    cut = int(len(y) * 0.85)  # rows are in time order
    model = xgb.XGBClassifier(
        n_estimators=1500, max_depth=9, learning_rate=0.05, subsample=0.8, colsample_bytree=0.4,
        min_child_weight=3, tree_method="hist", max_bin=128, eval_metric="aucpr",
        early_stopping_rounds=60, random_state=SEED, n_jobs=threads,
    )  # fmt: skip
    model.fit(
        x["train"].iloc[:cut], y.iloc[:cut],
        eval_set=[(x["train"].iloc[cut:], y.iloc[cut:])], verbose=False,
    )  # fmt: skip
    model.save_model(OUT / f"model_{variant}.json")
    gain = model.get_booster().get_score(importance_type="gain")
    extra = {"trees": int(model.best_iteration + 1),
             "top_features_by_gain": sorted(gain, key=gain.get, reverse=True)[:10]}  # fmt: skip
    return {k: model.predict_proba(x[k])[:, 1] for k in ("validation", "test")}, extra


def load_meta() -> dict[str, pd.DataFrame]:
    meta = {n: pd.read_parquet(OUT / f"meta_{n}.parquet") for n in ("train", "validation", "test")}
    if not meta["train"].TransactionDT.is_monotonic_increasing:
        raise RuntimeError("training rows must be in time order")
    return meta


def save_result(variant: str, scores: dict, n_features: int, extra: dict, meta: dict) -> None:
    """Report on validation, and store test scores that nobody has compared with labels."""
    seen = pd.read_parquet(OUT / "seen.parquet").seen
    frames = {
        n: pd.DataFrame(
            {
                "t": meta[n].TransactionDT,
                "amount": meta[n].TransactionAmt,
                "seen": seen.loc[meta[n].index],
                "score": np.asarray(s, dtype="float64"),
            }
        )
        for n, s in scores.items()
    }
    frames["validation"]["y"] = meta["validation"].isFraud
    thresholds = {f"{b:.2f}": threshold_for_budget(scores["validation"], b) for b in BUDGETS}
    result = {
        "data": "Vesta / IEEE-CIS (real, anonymised)",
        "split": "validation",
        "variant": variant,
        "features": n_features,
        **extra,
        **report(frames["validation"], thresholds),
    }
    for n, f in frames.items():
        f.to_parquet(OUT / f"scores_{variant}_{n}.parquet")
    RESULTS.mkdir(exist_ok=True)
    (RESULTS / f"vesta_validation_{variant}.json").write_text(json.dumps(result, indent=2) + "\n")
    h, ci = result["budgets"]["0.05"], result["interval_95"]["average_precision"]
    print(
        f"{variant:14} AP {result['average_precision']:.4f} [{ci[0]:.3f}, {ci[1]:.3f}]"
        f" | at 5%: recall {h['recall']:.4f} precision {h['precision']:.4f}"
    )


def train(variant: str, threads: int) -> None:
    meta = load_meta()
    x = {n: features(n, variant).loc[meta[n].index] for n in meta}
    scores, extra = fit_predict(variant, x, meta["train"].isFraud, threads)
    save_result(variant, scores, x["train"].shape[1], extra, meta)


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("step", choices=("prepare", "train"))
    p.add_argument("variant", nargs="?", choices=VARIANTS)
    p.add_argument("--threads", type=int, default=4)
    a = p.parse_args()
    if a.step == "prepare":
        prepare()
    else:
        train(a.variant, a.threads)


if __name__ == "__main__":
    main()
