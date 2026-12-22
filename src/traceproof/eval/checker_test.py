"""How often does the checker accept a corrupted claim, or reject a correct one?

Correct claims come from the agent's tools, which share no query code with the checker. Each
corruption is kept only if the tools confirm that it is really false. Synthetic IBM data,
validation period.
"""

import argparse
import json
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, time, timedelta
from pathlib import Path

import numpy as np
import pandas as pd

from traceproof.agent.tools import Tools
from traceproof.checker.check import Checker
from traceproof.eval.cases import connect, queue, threshold

FLIP = {
    "SUM_IN": "SUM_OUT", "SUM_OUT": "SUM_IN",
    "COUNT_SOURCES": "COUNT_DESTINATIONS", "COUNT_DESTINATIONS": "COUNT_SOURCES",
}  # fmt: skip


def tool_value(tools: Tools, claim: dict):
    """The value the tools give for a windowed claim, or None when they give none."""
    kind = claim["type"]
    window = {"start": claim["start"], "end": claim["end"]}
    if kind == "PEER_PERCENTILE":
        args = {
            "account": claim["account"],
            "metric": claim["metric"],
            "currency": claim["currency"],
        }
        return tools.call("peer_comparison", args | window).get("percentile")
    s = tools.call("account_summary", {"account": claim["account"], **window})
    if kind.startswith("COUNT"):
        return s["sources" if kind == "COUNT_SOURCES" else "destinations"]
    row = next((c for c in s["by_currency"] if c["currency"] == claim["currency"]), None)
    if kind == "PASS_THROUGH_RATIO":
        return row["pass_through"] if row else None
    return row[kind.lower()] if row else 0.0


def correct_claims(tools: Tools, account: str, as_of: datetime) -> list[dict]:
    base = {"id": "x", "account": account, "supports": "suspicion"}
    window = {"start": datetime(2022, 9, 1).isoformat(), "end": as_of.isoformat()}
    s = tools.call("account_summary", {"account": account, **window})
    claims = [
        base | window | {"type": "COUNT_SOURCES", "value": s["sources"]},
        base | window | {"type": "COUNT_DESTINATIONS", "value": s["destinations"]},
    ]
    for c in s["by_currency"][:1]:
        money = base | window | {"currency": c["currency"]}
        claims += [money | {"type": k, "value": c[k.lower()]} for k in ("SUM_IN", "SUM_OUT")]
        if c["pass_through"] is not None:
            claims.append(money | {"type": "PASS_THROUGH_RATIO", "value": c["pass_through"]})
        for metric in ("SUM_IN", "SUM_OUT"):
            if c[metric.lower()] > 0:
                claim = money | {"type": "PEER_PERCENTILE", "metric": metric}
                claims.append(claim | {"value": tool_value(tools, claim)})
                break
    rows = tools.call("list_transactions", {"account": account})["transactions"]
    if len(rows) >= 2:
        a, b = rows[0], rows[-1]
        gap = datetime.fromisoformat(b["ts"]) - datetime.fromisoformat(a["ts"])
        ids = [a["txn_id"], b["txn_id"]]
        claims.append(
            base | {"type": "TIME_GAP", "txn_ids": ids, "value": gap.total_seconds() / 60}
        )
    for p in tools.call("trace_forward", {"account": account})["paths"][:1]:
        kind = {"type": "PATH_EXISTS", "target": p["accounts"][-1], "txn_ids": p["txn_ids"]}
        claims.append(base | kind)
    return claims


def corruptions(tools: Tools, claim: dict, stranger: str, rng):
    """Yield (kind, corrupted claim), each one false."""
    kind = claim["type"]
    if "value" in claim:
        if kind.startswith("COUNT"):
            yield "wrong amount", claim | {"value": claim["value"] + 1}
        elif kind in ("TIME_GAP", "PEER_PERCENTILE"):
            yield "wrong amount", claim | {"value": claim["value"] + float(rng.uniform(1, 60))}
        elif claim["value"] > 5:
            yield "wrong amount", claim | {"value": claim["value"] * float(rng.uniform(1.01, 1.5))}
    if kind in ("PATH_EXISTS", "TIME_GAP"):
        yield "wrong account", claim | {"account": stranger}
        ids = claim["txn_ids"]
        if kind == "TIME_GAP" and claim["value"] > 1 or kind == "PATH_EXISTS" and len(ids) > 1:
            yield "wrong direction", claim | {"txn_ids": ids[::-1]}
        return
    later = datetime.fromisoformat(claim["start"]) + timedelta(days=int(rng.integers(1, 6)))
    changed = {"wrong account": {"account": stranger}, "wrong date": {"start": later.isoformat()}}
    if kind in FLIP:
        changed["wrong direction"] = {"type": FLIP[kind]}
    for name, change in changed.items():
        bad = claim | change
        actual = tool_value(tools, bad)
        # Skip changes that leave the claim true, or too close to call at the stated tolerance.
        if actual is None or abs(actual - claim["value"]) > 1:
            yield name, bad


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--accounts", type=int, default=150)
    p.add_argument("--workers", type=int, default=4)
    a = p.parse_args()
    con = connect()
    alerts = queue(pd.read_parquet("data/ibm/validation_scored.parquet"), threshold())
    chosen = alerts.sample(a.accounts, random_state=7)
    accounts = list(chosen.account)
    as_of = datetime.combine(pd.Timestamp(chosen.day.iloc[0]).date(), time(23, 59, 59))

    def work(i: int) -> list[tuple]:
        cursor, rng = con.cursor(), np.random.default_rng(i)
        cursor.execute("SET threads = 8")
        tools, checker = Tools(cursor, as_of), Checker(cursor, as_of)
        out = []
        for claim in correct_claims(tools, accounts[i], as_of):
            out.append(("correct", claim["type"], checker.check(claim).status))
            for name, bad in corruptions(tools, claim, accounts[i - 1], rng):
                out.append((name, claim["type"], checker.check(bad).status))
        return out

    with ThreadPoolExecutor(a.workers) as pool:
        rows = [r for part in pool.map(work, range(len(accounts))) for r in part]
    tally: dict = defaultdict(lambda: defaultdict(int))
    for name, _, status in rows:
        tally[name][status] += 1
    bad = [r for r in rows if r[0] != "correct"]
    good = [r for r in rows if r[0] == "correct"]
    result = {
        "data": "IBM AMLworld HI-Small (synthetic), validation period",
        "accounts": len(accounts),
        "correct_claims": len(good),
        "correct_claims_rejected": sum(r[2] != "supported" for r in good),
        "corrupted_claims": len(bad),
        "corrupted_claims_caught": sum(r[2] != "supported" for r in bad),
        "by_corruption": {k: dict(v) for k, v in sorted(tally.items())},
        "missed": sorted({f"{r[0]} / {r[1]}" for r in bad if r[2] == "supported"}),
        "wrongly_rejected": sorted({r[1] for r in good if r[2] != "supported"}),
    }
    Path("results/checker_error_rates.json").write_text(json.dumps(result, indent=2) + "\n")
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
