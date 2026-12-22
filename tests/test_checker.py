import ast
import random
from datetime import datetime, timedelta
from pathlib import Path

import duckdb
import pytest

import traceproof.checker
from traceproof.checker.check import Checker
from traceproof.checker.note import filter_text

T0 = datetime(2022, 9, 5, 9)
USD, EUR = "US Dollar", "Euro"
HUB = "070_HUB"
# minutes after T0, from, to, amount, currency
ROWS = [
    (0, "1_A", HUB, 9000, USD),
    (10, "1_B", HUB, 9200, USD),
    (20, "1_C", HUB, 9100, USD),
    (30, "1_D", HUB, 9300, USD),
    (60, HUB, "2_X", 18000, USD),
    (170, HUB, "2_Y", 17900, USD),
    (180, HUB, HUB, 500, USD),
    (190, "1_A", HUB, 700, EUR),
    (200, "2_X", "1_A", 17000, USD),
    (900, "1_A", HUB, 5555, USD),  # after the alert
]


@pytest.fixture(scope="module")
def con():
    c = duckdb.connect()
    c.execute(
        """CREATE TABLE tx (txn_id BIGINT, ts TIMESTAMP, from_account VARCHAR, to_account VARCHAR,
        amount_received DECIMAL(24,6), receiving_currency VARCHAR, amount_paid DECIMAL(24,6),
        payment_currency VARCHAR)"""
    )
    for i, (m, a, b, amount, cur) in enumerate(ROWS, 1):
        c.execute(
            "INSERT INTO tx VALUES (?,?,?,?,?,?,?,?)",
            [i, T0 + timedelta(minutes=m), a, b, amount, cur, amount, cur],
        )
    return c


@pytest.fixture(scope="module")
def checker(con):
    return Checker(con, as_of=T0 + timedelta(minutes=300))


def claim(kind, **kw):
    base = {"id": "c1", "type": kind, "account": HUB, "supports": "suspicion"}
    if kind not in ("TIME_GAP", "PATH_EXISTS", "CYCLE_EXISTS"):
        base |= {"start": T0, "end": T0 + timedelta(minutes=300)}
    return base | kw


GOOD = [
    claim("SUM_IN", currency=USD, value=36600),
    claim("SUM_OUT", currency=USD, value=35900),
    claim("COUNT_SOURCES", value=4),
    claim("COUNT_DESTINATIONS", value=2),
    claim("PASS_THROUGH_RATIO", currency=USD, value=0.98),
    claim("TIME_GAP", txn_ids=[4, 6], value=140),
    claim("PATH_EXISTS", account="1_A", target="2_Y", txn_ids=[1, 6]),
    claim("CYCLE_EXISTS", account="1_A", txn_ids=[1, 5, 9]),
    claim("PEER_PERCENTILE", metric="SUM_IN", currency=USD, value=100),
]
BAD = [
    claim("SUM_IN", currency=USD, value=36700),
    claim("SUM_IN", currency=EUR, value=36600),
    claim("SUM_OUT", currency=USD, value=36600),
    claim("SUM_IN", currency=USD, value=36600, start=T0 + timedelta(minutes=5)),
    claim("COUNT_SOURCES", value=5),
    claim("COUNT_DESTINATIONS", value=4),
    claim("PASS_THROUGH_RATIO", currency=USD, value=0.9),
    claim("TIME_GAP", txn_ids=[6, 4], value=140),
    claim("TIME_GAP", account="1_B", txn_ids=[4, 6], value=140),
    claim("PATH_EXISTS", account="1_A", target="2_X", txn_ids=[1, 6]),
    claim("PATH_EXISTS", account="2_X", target=HUB, txn_ids=[9, 1]),  # backwards in time
    claim("PATH_EXISTS", account="1_A", target="1_A", txn_ids=[1, 9]),  # not connected
    claim("CYCLE_EXISTS", account="1_B", txn_ids=[2, 5, 9]),
    claim("PEER_PERCENTILE", metric="SUM_IN", currency=USD, value=50),
]
UNKNOWN = [
    claim("SUM_IN", currency=USD, value=1, account="9_NOBODY"),
    claim("SUM_IN", currency=USD, value=42155, end=T0 + timedelta(minutes=1000)),
    claim("PATH_EXISTS", account="1_A", target=HUB, txn_ids=[10]),
    claim("PATH_EXISTS", account="1_A", target=HUB, txn_ids=[999]),
    claim("PASS_THROUGH_RATIO", account="2_Y", currency=EUR, value=1),
    claim("SUM_IN", value=36600),
    claim("SUM_IN", currency=USD, value=float("nan")),
    claim("GUILTY"),
    "not a claim",
]


@pytest.mark.parametrize(
    "raw,status",
    [(c, "supported") for c in GOOD]
    + [(c, "contradicted") for c in BAD]
    + [(c, "cannot_check") for c in UNKNOWN],
)
def test_verdicts(checker, raw, status):
    verdict = checker.check(raw)
    assert verdict.status == status, verdict


def test_agrees_with_a_plain_python_reference():
    """Random data and windows, compared with sums written without SQL."""
    rng = random.Random(7)
    names = [f"1_{i}" for i in range(8)]
    rows = [
        (i, T0 + timedelta(minutes=rng.randrange(500)), rng.choice(names), rng.choice(names),
         rng.randrange(1, 10**6) / 100, rng.choice([USD, EUR]))
        for i in range(400)
    ]  # fmt: skip
    c = duckdb.connect()
    c.execute(
        """CREATE TABLE tx (txn_id BIGINT, ts TIMESTAMP, from_account VARCHAR, to_account VARCHAR,
        amount_received DECIMAL(24,6), receiving_currency VARCHAR, amount_paid DECIMAL(24,6),
        payment_currency VARCHAR)"""
    )
    c.executemany(
        "INSERT INTO tx VALUES (?,?,?,?,?,?,?,?)", [(*r[:4], r[4], r[5], r[4], r[5]) for r in rows]
    )
    check = Checker(c, T0 + timedelta(minutes=500))
    for _ in range(100):
        me, cur = rng.choice(names), rng.choice([USD, EUR])
        a, b = sorted(rng.sample(range(500), 2))
        window = {"start": T0 + timedelta(minutes=a), "end": T0 + timedelta(minutes=b)}
        hits = [r for r in rows if window["start"] <= r[1] <= window["end"] and r[2] != r[3]]
        total = sum(r[4] for r in hits if r[3] == me and r[5] == cur)
        sources = len({r[2] for r in hits if r[3] == me})
        sum_in = claim("SUM_IN", account=me, currency=cur, value=total, **window)
        count = claim("COUNT_SOURCES", account=me, value=sources, **window)
        assert check.check(sum_in).status == "supported"
        assert check.check(count).status == "supported"
        assert check.check(sum_in | {"value": total + 1}).status == "contradicted"
        assert check.check(count | {"value": sources + 1}).status == "contradicted"


def test_checker_never_imports_the_agent():
    for path in Path(traceproof.checker.__file__).parent.glob("*.py"):
        for node in ast.walk(ast.parse(path.read_text())):
            names = [a.name for a in node.names] if isinstance(node, ast.Import) else []
            if isinstance(node, ast.ImportFrom):
                names = [f"{node.module}.{a.name}" for a in node.names]
            assert not any("agent" in n for n in names), path


@pytest.mark.parametrize(
    "sentence,kept",
    [
        ("Account 070_HUB received $36,600.00 from other accounts.", True),
        ("It had four sources between 2022-09-05 and 2022-09-05 14:00.", True),
        ("The timing deserves a closer look.", True),
        ("The SUM_IN of account 070_HUB is 36600 (c1).", True),
        ("Account 070_HUB received $99,000.", False),
        ("Account 1_A received $36,600.", False),
        ("Account 5_ZZ is involved.", False),
        ("It had seven sources.", False),
        ("This began on 2021-01-01.", False),
    ],
)
def test_note_keeps_only_backed_sentences(checker, sentence, kept):
    text, removed = filter_text(sentence, [checker.check(c) for c in GOOD])
    assert (text, removed) == ((sentence, []) if kept else ("", [sentence]))


def test_rejected_claims_do_not_back_a_sentence(checker):
    verdicts = [checker.check(claim("SUM_IN", currency=USD, value=99000))]
    assert filter_text("It received 99,000.", verdicts) == ("", ["It received 99,000."])
