"""Write the website's data from saved runs and results files. Nothing is typed by hand.

Only IBM (synthetic) cases are exported. Vesta appears as aggregate metrics only.
"""

import json
from datetime import datetime
from pathlib import Path

from traceproof.eval.cases import connect

RESULTS, OUT = Path("results"), Path("web/data")
SIDE = 7  # counterparties drawn on each side, besides those cited in claims

FROM_TX = "SELECT txn_id, from_account, to_account FROM tx WHERE from_account <> to_account AND "


def claim_rows(con, claim: dict) -> list[tuple]:
    """Transactions behind a supported claim, so the page can highlight them."""
    if "txn_ids" in claim:
        marks = ", ".join("?" * len(claim["txn_ids"]))
        return con.execute(FROM_TX + f"txn_id IN ({marks})", claim["txn_ids"]).fetchall()
    kind = claim.get("metric") or claim["type"]
    sides = {
        "SUM_IN": ["to_account"], "COUNT_SOURCES": ["to_account"], "SUM_OUT": ["from_account"],
        "COUNT_DESTINATIONS": ["from_account"], "PASS_THROUGH_RATIO": ["to_account", "from_account"],
    }[kind]  # fmt: skip
    rows = []
    for side in sides:
        sql, args = FROM_TX + f"{side} = ? AND ts BETWEEN ? AND ?", [claim["account"]]
        args += [claim["start"], claim["end"]]
        if claim.get("currency"):
            column = "receiving_currency" if side == "to_account" else "payment_currency"
            sql, args = sql + f" AND {column} = ?", [*args, claim["currency"]]
        rows += con.execute(sql, args).fetchall()
    return rows


def graph(con, account: str, as_of: datetime, must_show: set[tuple]) -> tuple[list[dict], dict]:
    edges, hidden = {}, {}
    for side, other in (("to_account", "from_account"), ("from_account", "to_account")):
        pairs = con.execute(
            f"""SELECT from_account, to_account FROM tx WHERE {side} = ? AND ts <= ?
            AND from_account <> to_account GROUP BY 1, 2 ORDER BY count(*) DESC, max(ts) DESC, {other}""",
            [account, as_of],
        ).fetchall()
        shown = set(pairs[:SIDE]) | (set(pairs) & must_show)
        hidden["sources" if side == "to_account" else "destinations"] = len(pairs) - len(shown)
        edges |= dict.fromkeys(shown)
    edges |= dict.fromkeys(must_show)
    out = []
    for a, b in sorted(edges):
        rows = con.execute(
            """SELECT txn_id, ts, amount_paid, payment_currency, payment_format FROM tx
            WHERE from_account = ? AND to_account = ? AND ts <= ? ORDER BY ts, txn_id""",
            [a, b, as_of],
        ).fetchall()
        out.append(
            {
                "from": a,
                "to": b,
                "count": len(rows),
                "transactions": [
                    {"id": i, "time": t.isoformat(timespec="minutes"), "amount": float(m),
                     "currency": c, "format": f}
                    for i, t, m, c, f in rows[:12]
                ],
            }
        )  # fmt: skip
    return out, hidden


def export_case(con, case: dict, run: dict, truth: dict | None) -> dict:
    as_of = datetime.fromisoformat(case["as_of"])
    claims, must_show = [], set()
    for c in run["final"]["claims"]:
        if not isinstance(c["claim"], dict):
            continue
        rows = claim_rows(con, c["claim"]) if c["status"] == "supported" else []
        pairs = sorted({(a, b) for _, a, b in rows})[:SIDE]
        must_show |= set(pairs)
        claims.append({**c["claim"], "status": c["status"], "reason": c["reason"],
                       "edges": [f"{a}>{b}" for a, b in pairs],
                       "transaction_count": len({r[0] for r in rows})})  # fmt: skip
    edges, hidden = graph(con, case["account"], as_of, must_show)
    first = [c for c in run["first"]["claims"] if c["status"] != "supported"]
    return {
        "id": case["case_id"],
        "account": case["account"],
        "as_of": case["as_of"],
        "score": case["score"],
        "past_rate": case.get("past_rate"),
        "features": case["explanation"]["main_features"],
        "recommendation": run["final"]["recommendation"],
        "forced_abstention": run["forced_abstention"],
        "repaired": run["repaired"],
        "note": run["final"]["note"],
        "removed_sentences": run["first"]["removed_sentences"],
        "innocent_explanation": run["final"]["innocent_explanation"],
        "claims": claims,
        "rejected_first": [
            {"type": c["claim"].get("type"), "reason": c["reason"]}
            for c in first if isinstance(c["claim"], dict)
        ],
        "tools": [{k: t[k] for k in ("tool", "args", "ms", "error")} for t in run["tool_log"]],
        "model": (run["model_versions"] or [None])[0],
        "edges": edges,
        "hidden": hidden,
        "truth": truth,
    }  # fmt: skip


def main() -> None:
    results = {p.stem: json.loads(p.read_text()) for p in sorted(RESULTS.glob("*.json"))}
    ibm = Path("data/ibm")
    if "test_agent" in results:
        split, sources = "test", [("test_cases.json", "test_runs.jsonl")]
        truth = results["test_agent"]["per_case"]
    else:
        split, sources = "validation", [("validation2_cases.json", "pilot_v2.jsonl")]
        labels = json.loads((ibm / "validation2_labels.json").read_text())
        truth = {k: {"label": v} for k, v in labels.items()}
    con, cases = connect(), []
    for cases_file, runs_file in sources:
        runs = [json.loads(x) for x in (ibm / runs_file).open()]
        full = {r["case_id"]: r for r in runs if r["condition"] == "D"}
        for case in json.loads((ibm / cases_file).read_text()):
            if case["case_id"] in full:
                t = truth.get(case["case_id"])
                cases.append(export_case(con, case, full[case["case_id"]], t))
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "cases.json").write_text(json.dumps({"split": split, "cases": cases}, indent=1) + "\n")
    (OUT / "results.json").write_text(json.dumps(results, indent=1) + "\n")
    print(len(cases), split, "cases;", len(results), "results files")


if __name__ == "__main__":
    main()
