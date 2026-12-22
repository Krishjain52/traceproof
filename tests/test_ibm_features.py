import random
from datetime import datetime, timedelta

import duckdb
import numpy as np
import pytest

from traceproof.eval.metrics import at_threshold, threshold_for_budget
from traceproof.features.ibm_alerts import build, fit_medians

START = datetime(2022, 9, 1)


@pytest.fixture
def con():
    rng = random.Random(3)
    c = duckdb.connect()
    c.execute(
        """CREATE TABLE tx (txn_id BIGINT, ts TIMESTAMP, from_account VARCHAR, to_account VARCHAR,
        amount_received DECIMAL(24,6), receiving_currency VARCHAR, amount_paid DECIMAL(24,6),
        payment_currency VARCHAR, payment_format VARCHAR)"""
    )
    for i in range(600):
        amount, cur = rng.randrange(1, 9999), rng.choice(["Euro", "Yen"])
        c.execute(
            "INSERT INTO tx VALUES (?,?,?,?,?,?,?,?,?)",
            [i, START + timedelta(minutes=rng.randrange(5 * 1440)), f"a{rng.randrange(12)}",
             f"a{rng.randrange(12)}", amount, cur, amount, cur, rng.choice(["ACH", "Wire"])],
        )  # fmt: skip
    fit_medians(c, "tx", "medians")
    return c


def rows(con, table):
    return con.execute(
        f"SELECT * FROM {table} WHERE day < DATE '2022-09-04' ORDER BY account, day"
    ).df()


def test_changing_the_future_never_changes_past_features(con):
    build(con, "tx", "medians", "before")
    con.execute(
        """CREATE TABLE changed AS SELECT * REPLACE (
             CASE WHEN ts >= DATE '2022-09-04' THEN amount_paid * 1000 ELSE amount_paid END AS amount_paid,
             CASE WHEN ts >= DATE '2022-09-04' THEN 'a0' ELSE to_account END AS to_account) FROM tx"""
    )
    build(con, "changed", "medians", "after")
    before, after = rows(con, "before"), rows(con, "after")
    assert len(before) > 20
    numeric = before.columns.drop(["day", "account"])
    assert list(before.account) == list(after.account)
    # Sums of floats can differ in the last bit between runs, hence the tiny tolerance.
    np.testing.assert_allclose(
        before[numeric].astype(float), after[numeric].astype(float), rtol=1e-9, equal_nan=True
    )


def test_counts_match_a_plain_python_reference(con):
    build(con, "tx", "medians", "f")
    tx = con.execute("SELECT ts::DATE d, from_account a, to_account b FROM tx").fetchall()
    for account, day, sources, n_out, past in con.execute(
        "SELECT account, day, sources, n_out, past_txns FROM f"
    ).fetchall():
        assert sources == len({a for d, a, b in tx if d == day and b == account and a != b})
        assert n_out == sum(d == day and a == account and a != b for d, a, b in tx)
        assert past == sum(d < day and a != b and account in (a, b) for d, a, b in tx)


def test_budget_threshold_never_exceeds_the_budget():
    scores = np.array([0.9, 0.8, 0.8, 0.8, 0.1, 0.1, 0.1, 0.1, 0.1, 0.1])
    out = at_threshold([1, 0, 0, 0, 0, 0, 0, 0, 0, 1], scores, threshold_for_budget(scores, 0.2))
    assert out == {"flag_rate": 0.1, "precision": 1.0, "recall": 0.5}
