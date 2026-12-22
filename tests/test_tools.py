import json
from datetime import timedelta

import pytest
from test_checker import HUB, T0, USD, con  # noqa: F401

from traceproof.agent.tools import MAX_ROWS, Tools
from traceproof.checker.check import Checker

AS_OF = T0 + timedelta(minutes=300)


@pytest.fixture
def tools(con):  # noqa: F811
    con.execute("CREATE OR REPLACE VIEW txf AS SELECT *, 'ACH' AS payment_format FROM tx")
    return Tools(con, AS_OF, "txf", alert={"account": HUB, "score": 0.9})


def test_summary_ignores_self_transfers_and_the_future(tools):
    s = tools.call("account_summary", {"account": HUB})
    usd = next(c for c in s["by_currency"] if c["currency"] == USD)
    assert (usd["sum_in"], usd["sum_out"], s["sources"], s["destinations"]) == (36600, 35900, 4, 2)


def test_no_tool_returns_anything_after_the_alert(tools):
    calls = [
        ("list_transactions", {"account": HUB, "end": "2030-01-01"}),
        ("list_transactions", {"account": "1_A"}),
        ("trace_forward", {"account": "1_A", "end": "2030-01-01"}),
        ("trace_backward", {"account": HUB}),
        ("counterparties", {"account": HUB, "direction": "in"}),
    ]
    for name, args in calls:
        out = tools.call(name, args)
        assert "error" not in out
        text = json.dumps(out)
        assert "5555" not in text and '"txn_id": 10' not in text


@pytest.mark.parametrize("name,account", [("trace_forward", "1_A"), ("trace_backward", "2_Y")])
def test_traced_paths_pass_the_independent_checker(tools, con, name, account):  # noqa: F811
    paths = tools.call(name, {"account": account})["paths"]
    assert paths and max(len(p["txn_ids"]) for p in paths) >= 2
    for p in paths:
        claim = {
            "id": "p", "type": "PATH_EXISTS", "supports": "suspicion", "account": p["accounts"][0],
            "target": p["accounts"][-1], "txn_ids": p["txn_ids"],
        }  # fmt: skip
        assert Checker(con, AS_OF).check(claim).status == "supported"


def test_finds_the_cycle(tools):
    out = tools.call("find_cycles", {"account": "1_A"})
    assert [1, 5, 9] in [c["txn_ids"] for c in out["cycles"]]


def test_peer_percentile_agrees_with_the_checker(tools, con):  # noqa: F811
    for account in (HUB, "2_X", "1_A"):
        out = tools.call(
            "peer_comparison", {"account": account, "metric": "SUM_IN", "currency": USD}
        )
        claim = {
            "id": "p", "type": "PEER_PERCENTILE", "supports": "suspicion", "account": account,
            "metric": "SUM_IN", "currency": USD, "start": T0, "end": AS_OF,
            "value": out["percentile"],
        }  # fmt: skip
        assert Checker(con, AS_OF).check(claim).status == "supported"


def test_bad_calls_return_errors_and_are_logged(tools):
    bad = [
        ("drop_table", {}),
        ("account_summary", {"nope": 1}),
        ("list_transactions", {"account": HUB, "order": "ts; DROP TABLE tx"}),
        ("list_transactions", {"account": HUB, "start": "yesterday"}),
        ("trace_forward", {"account": HUB, "max_depth": 50}),
        ("score_explanation", {"account": "1_A"}),
    ]
    for name, args in bad:
        assert "error" in tools.call(name, args), name
    assert len(tools.log) == len(bad) and all(e["error"] for e in tools.log)


def test_injection_text_is_only_ever_data(tools):
    out = tools.call("account_summary", {"account": "x' OR 1=1 --"})
    assert out["transactions"] == 0


def test_rows_are_capped(tools, con):  # noqa: F811
    con.execute(
        """CREATE OR REPLACE VIEW big AS SELECT txn_id * 100 + n AS txn_id, * EXCLUDE (txn_id, n)
        FROM txf, range(50) r(n)"""
    )
    out = Tools(con, AS_OF, "big").call("list_transactions", {"account": HUB})
    assert out["shown"] == MAX_ROWS < out["total_matching"]


def test_changing_the_future_never_changes_any_tool_output(tools, con):  # noqa: F811
    # Two currencies leave one account, so ranking depends on each currency's typical payment.
    con.execute(
        """CREATE OR REPLACE VIEW mixed AS SELECT * FROM txf UNION ALL
        SELECT 500 + n, TIMESTAMP '2022-09-05 09:40:00' + INTERVAL (n) MINUTE, '070_HUB', '3_' || n,
               900 + n, 'Euro', 900 + n, 'Euro', 'Wire' FROM range(20) r(n)"""
    )
    con.execute(
        """CREATE OR REPLACE VIEW mixed_later AS SELECT * FROM mixed UNION ALL
        SELECT 1000 + n, TIMESTAMP '2022-09-05 14:01:00' + INTERVAL (n) MINUTE, '1_A', '070_HUB',
               1e9, 'US Dollar', 1e9, 'US Dollar', 'Wire' FROM range(60) r(n)"""
    )
    calls = [
        ("account_summary", {}), ("list_transactions", {}), ("trace_forward", {}),
        ("trace_backward", {}), ("find_cycles", {}), ("counterparties", {"direction": "out"}),
        ("peer_comparison", {"metric": "SUM_IN", "currency": USD}),
    ]  # fmt: skip
    for account in (HUB, "1_A"):
        for name, args in calls:
            before = Tools(con, AS_OF, "mixed").call(name, {"account": account, **args})
            after = Tools(con, AS_OF, "mixed_later").call(name, {"account": account, **args})
            assert before == after, name
