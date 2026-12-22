"""Independent rescoring of the Vesta predictions, written from the metric definitions alone.

python scripts/rescore.py --split validation
python scripts/rescore.py --split test [--labels PATH]
"""

import argparse
import json
from decimal import Decimal
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data" / "vesta"
VARIANTS = ["rules", "logistic", "tabular", "tabular_no_v", "graph", "graph_no_v", "gnn"]
BUDGETS = ["0.01", "0.02", "0.05", "0.10"]
VALUE_BUDGET = "0.05"


def ratio(a, b):
    return float(a / b) if b else None


def average_precision(y, score):
    """Sum of (recall step * precision) over distinct scores, highest first."""
    groups = pd.DataFrame({"y": y, "s": score}).groupby("s")["y"].agg(["sum", "size"])[::-1]
    fraud = groups["sum"].sum()
    if fraud == 0:
        return None
    precision = groups["sum"].cumsum() / groups["size"].cumsum()
    return float((groups["sum"] / fraud * precision).sum())


def budget_threshold(score, budget):
    """Lowest score whose whole tied group still fits in floor(budget * n) rows."""
    limit = int(Decimal(budget) * len(score))  # exact decimal arithmetic, then floor
    values, counts = np.unique(score, return_counts=True)
    fits = np.cumsum(counts[::-1]) <= limit
    return float(values[::-1][fits][-1]) if fits.any() else float("inf")  # inf flags nothing


def evaluate(df, validation_score):
    y, score, amount = (df[c].to_numpy() for c in ("y", "score", "amount"))
    seen = df["seen"].to_numpy(dtype=bool)
    fraud = y == 1
    out = {
        "rows": len(df),
        "fraud": int(fraud.sum()),
        "average_precision": average_precision(y, score),
        "average_precision_seen": average_precision(y[seen], score[seen]),
        "average_precision_unseen": average_precision(y[~seen], score[~seen]),
        "recall_by_value": None,
        "budgets": {},
    }
    for budget in BUDGETS:
        threshold = budget_threshold(validation_score, budget)
        flagged = score >= threshold
        caught = flagged & fraud
        out["budgets"][budget] = {
            "threshold": threshold if np.isfinite(threshold) else None,
            "flag_rate": ratio(flagged.sum(), len(df)),
            "precision": ratio(caught.sum(), flagged.sum()),
            "recall": ratio(caught.sum(), fraud.sum()),
        }
        if budget == VALUE_BUDGET:
            out["recall_by_value"] = ratio(amount[caught].sum(), amount[fraud].sum())
    return out


def check(df, name):
    if not df.index.is_unique:
        raise SystemExit(f"{name}: duplicate TransactionID")
    if df.isna().any().any():
        raise SystemExit(f"{name}: missing values")
    if "y" in df and not df["y"].isin([0, 1]).all():
        raise SystemExit(f"{name}: labels must be 0 or 1")
    return df


def load_scores(variant, split):
    path = DATA / f"scores_{variant}_{split}.parquet"
    return check(pd.read_parquet(path, use_threads=False), path.name)


def load_labels(path):
    df = pd.read_parquet(path, use_threads=False)
    if "TransactionID" in df.columns:
        df = df.set_index("TransactionID")
    if df.index.name != "TransactionID":
        raise SystemExit("labels: no TransactionID column")
    return check(df[["isFraud"]].rename(columns={"isFraud": "y"}), "labels")


def join_labels(df, labels, name):
    if len(df) != len(labels) or not df.index.isin(labels.index).all():
        raise SystemExit(f"{name}: TransactionIDs do not match the labels one to one")
    return df.assign(y=labels["y"].reindex(df.index).astype(int))


def fmt(value):
    return "-" if value is None else f"{value:.4f}"


def show(models):
    print(f"{'variant':<13}{'AP':>8}{'seen':>8}{'unseen':>8}{'val@5%':>8}", end="")
    print("".join(f" |{'flag@' + b:>10}{'prec':>8}{'recall':>8}" for b in BUDGETS))
    keys = (
        "average_precision",
        "average_precision_seen",
        "average_precision_unseen",
        "recall_by_value",
    )
    for name, m in models.items():
        print(f"{name:<13}" + "".join(f"{fmt(m[k]):>8}" for k in keys), end="")
        print(
            "".join(
                f" |{fmt(b['flag_rate']):>10}{fmt(b['precision']):>8}{fmt(b['recall']):>8}"
                for b in m["budgets"].values()
            )
        )


def main():
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("--split", choices=["validation", "test"], required=True)
    parser.add_argument(
        "--labels", type=Path, default=Path("~/traceproof-sealed/vesta/vesta_test_labels.parquet")
    )
    parser.add_argument("--out", type=Path)
    args = parser.parse_args()
    out = args.out or ROOT / "results" / f"rescore_{args.split}.json"

    labels = load_labels(args.labels.expanduser()) if args.split == "test" else None
    models = {}
    for variant in VARIANTS:
        validation = load_scores(variant, "validation")
        df = (
            validation
            if labels is None
            else join_labels(load_scores(variant, "test"), labels, variant)
        )
        models[variant] = evaluate(df, validation["score"].to_numpy())

    first = next(iter(models.values()))
    print(f"{args.split}: {first['rows']} rows, {first['fraud']} fraud")
    show(models)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(
        json.dumps({"split": args.split, "models": models}, indent=2, allow_nan=False) + "\n"
    )
    print(f"wrote {out}")


if __name__ == "__main__":
    main()
