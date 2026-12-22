import duckdb
import numpy as np
import pandas as pd
import pytest

from traceproof.eval.vesta_report import paired_difference, report
from traceproof.features.vesta import CATEGORICAL, FREQUENCY, TabularEncoder, entity_features


@pytest.fixture
def rows():
    rng = np.random.default_rng(5)
    n = 800
    return pd.DataFrame(
        {
            "TransactionID": np.arange(n),
            "TransactionDT": np.sort(rng.integers(0, 5 * 86400, n) // 60 * 60),  # many ties
            "TransactionAmt": rng.integers(1, 500, n).astype(float),
            "card1": rng.integers(0, 15, n),
            "addr1": rng.choice([1.0, 2.0, np.nan], n),
            "D1": rng.integers(0, 3, n).astype(float),
            "P_emaildomain": rng.choice(["a.com", "b.com", None], n),
            "DeviceInfo": rng.choice(["x", "y", "z", None], n),
            "id_30": "os", "id_31": "browser", "id_33": None,
        }
    )  # fmt: skip


def compute(rows):
    con = duckdb.connect()
    con.register("r", rows)
    return entity_features(con, "r")


def test_changing_the_future_never_changes_past_features(rows):
    cut = int(rows.TransactionDT.median())
    late = rows.TransactionDT >= cut
    changed = rows.copy()
    changed.loc[late, "TransactionAmt"] *= 100
    changed.loc[late, "card1"] = 3
    changed.loc[late, "DeviceInfo"] = "x"
    a, b = compute(rows)[~late.to_numpy()], compute(changed)[~late.to_numpy()]
    assert len(a) > 100
    np.testing.assert_allclose(a, b, rtol=1e-5, equal_nan=True)


def test_history_matches_a_plain_python_reference(rows):
    f = compute(rows)
    assert len(f) == len(rows)
    for r in rows.sample(60, random_state=1).itertuples():
        past = rows[(rows.TransactionDT < r.TransactionDT) & (rows.card1 == r.card1)]
        got = f.loc[r.TransactionID]
        assert got.card_past == len(past)
        assert got.card_past_day == (past.TransactionDT >= r.TransactionDT - 86400).sum()
        if len(past):
            assert got.card_since_last == r.TransactionDT - past.TransactionDT.max()
        if r.DeviceInfo is not None:
            shared = rows[
                (rows.TransactionDT < r.TransactionDT) & (rows.DeviceInfo == r.DeviceInfo)
            ]
            assert got.device_cards == shared.card1.nunique()


def test_encoder_learns_from_training_rows_only():
    base = {c: ["a"] * 30 for c in CATEGORICAL} | {c: [1] * 30 for c in FREQUENCY}
    train = pd.DataFrame(base | {"TransactionAmt": 1.0, "TransactionDT": range(30)})
    other = train.assign(ProductCD="new", card1=99)
    x = TabularEncoder().fit(train).transform(other)
    assert (x.ProductCD_code == -1).all() and (x.card1_freq == 0).all()


def test_report_on_a_perfect_model():
    n = 2000
    y = np.arange(n) % 20 == 0
    frame = pd.DataFrame(
        {"t": np.arange(n) * 600, "amount": 10.0, "seen": np.arange(n) % 2 == 0, "y": y.astype(int),
         "score": y * 0.9 + 0.05}
    )  # fmt: skip
    r = report(frame, {"0.05": 0.5})
    assert r["average_precision"] == 1 and r["budgets"]["0.05"]["recall"] == 1
    assert r["recall_by_value"] == 1 and r["interval_95"]["recall"] == [1, 1]


def test_paired_difference_is_zero_for_equal_models_and_positive_for_a_better_one():
    rng = np.random.default_rng(1)
    y = (rng.random(3000) < 0.1).astype(int)
    t, noise = np.arange(3000) * 600, rng.random(3000)
    assert paired_difference(t, y, noise, noise, rounds=20)["interval_95"] == [0, 0]
    better = paired_difference(t, y, noise + y, noise, rounds=50)
    assert better["interval_95"][0] > 0
