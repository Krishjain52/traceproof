"""Build blind packets from the agent's test notes, or score the finished judgements.

  python scripts/judge/packets.py build
  python scripts/judge/packets.py score

A packet holds a random id, a note and the transactions. It never holds the condition, detector
score, label or checker result. Judges run without tools, so they cannot open the key.
"""

import json
import random
import re
import secrets
import sys
from collections import Counter, defaultdict
from pathlib import Path

from traceproof.eval.cases import connect

HOME = Path("data/judge")
MAX_ROWS = 40  # judges work by hand, so only short histories are fair to them
PER_CONDITION, CONTROLS_EACH = 14, 2
WORDS = {"escalate": "escalate", "likely_legitimate": "likely legitimate", "needs_human": "unclear"}


def sentences(note: str) -> list[str]:
    return [s for s in re.split(r"(?<=[.!?])\s+|\n+", (note or "").strip()) if s]


def rows_for(con, run: dict, case: dict) -> list[tuple]:
    """The account's own history plus every transaction the note's claims cite."""
    ids = [i for c in run["final"]["claims"] if isinstance(c["claim"], dict)
           for i in c["claim"].get("txn_ids") or [] if isinstance(i, int)]  # fmt: skip
    return con.execute(
        """SELECT ts, from_account, to_account, amount_paid, payment_currency, amount_received,
        receiving_currency, payment_format FROM tx WHERE ts <= ?::TIMESTAMP AND
        (from_account = ? OR to_account = ? OR txn_id IN (SELECT unnest(?::BIGINT[]))) ORDER BY ts, txn_id""",
        [case["as_of"], case["account"], case["account"], ids],
    ).fetchall()


def render(pid: str, note: list[str], conclusion: str, rows: list[tuple]) -> str:
    lines = [f"Packet {pid}", "", "Case note", *(f"{i}. {s}" for i, s in enumerate(note, 1)),
             f"Conclusion: {conclusion}", "", "Transactions",
             "time | from | to | paid | currency | received | currency | type"]  # fmt: skip
    for t, a, b, paid, c1, got, c2, kind in rows:
        lines.append(
            f"{t:%Y-%m-%d %H:%M} | {a} | {b} | {paid:.2f} | {c1} | {got:.2f} | {c2} | {kind}"
        )
    return "\n".join(lines) + "\n"


def control(rows: list[tuple], account: str, wrong: bool) -> tuple[list[str], int | None]:
    """A note of simple facts. When wrong, one statement is false and its number is returned."""
    payers = {r[1] for r in rows if r[2] == account and r[1] != account}
    payees = {r[2] for r in rows if r[1] == account and r[2] != account}
    first = rows[0]
    amount = float(first[3]) * (1.6 if wrong else 1)
    return [
        f"{len(payers)} other accounts paid account {account}.",
        f"Account {account} paid {len(payees)} other accounts.",
        f"The first transaction in the table was a payment of {amount:.2f} {first[4]}.",
    ], 3 if wrong else None


def build() -> None:
    folder = HOME / "packets"
    if folder.exists():
        raise SystemExit("Packets already exist.")
    cases = {c["case_id"]: c for c in json.loads(Path("data/ibm/test_cases.json").read_text())}
    runs = [json.loads(x) for x in Path("data/ibm/test_runs.jsonl").read_text().splitlines()]
    con, rng = connect(), random.Random(secrets.randbits(64))
    rng.shuffle(runs)
    usable = defaultdict(list)
    for r in runs:
        # B publishes its raw note, because it has no checker. D publishes the checked note.
        note = sentences(r["final"]["raw_note"] if r["condition"] == "B" else r["final"]["note"])
        rows = rows_for(con, r, cases[r["case_id"]])
        if note and 2 <= len(rows) <= MAX_ROWS:
            usable[r["condition"]].append((r, note, rows))
    packets = []
    for condition in "BD":
        for r, note, rows in usable[condition][:PER_CONDITION]:
            packets.append(({"kind": condition, "case": r["case_id"], "statements": len(note)},
                            note, WORDS[r["final"]["recommendation"]], rows))  # fmt: skip
    for i, (r, _, rows) in enumerate(usable["B"][-2 * CONTROLS_EACH :]):
        note, bad = control(rows, cases[r["case_id"]]["account"], wrong=i % 2 == 0)
        info = {"kind": "control_wrong" if bad else "control_right", "case": r["case_id"],
                "statements": len(note), "false_statement": bad}  # fmt: skip
        packets.append((info, note, "unclear", rows))
    rng.shuffle(packets)
    folder.mkdir(parents=True)
    key = {}
    for info, note, conclusion, rows in packets:
        pid = secrets.token_hex(4)
        key[pid] = info
        (folder / f"{pid}.txt").write_text(render(pid, note, conclusion, rows))
    (HOME / "key.json").write_text(json.dumps(key, indent=1))
    size = sum(p.stat().st_size for p in folder.iterdir())
    print({c: len(v) for c, v in usable.items()}, "usable;", dict(Counter(i["kind"] for i in key.values())),
          f"packets, about {size // 3:,} input tokens per round")  # fmt: skip


def kappa(pairs: list[tuple[str, str]]) -> float | None:
    n = len(pairs)
    same = sum(a == b for a, b in pairs) / n
    left, right = Counter(a for a, _ in pairs), Counter(b for _, b in pairs)
    chance = sum(left[k] * right[k] for k in left) / n**2
    return None if chance == 1 else (same - chance) / (1 - chance)


def score() -> None:
    key = json.loads((HOME / "key.json").read_text())
    answers, ratings, pairs, models = defaultdict(Counter), defaultdict(list), [], set()
    caught = planted = false_alarms = true_statements = invalid = 0
    for pid, info in key.items():
        rounds = []
        for n in (1, 2):
            reply = json.loads((HOME / f"round{n}" / f"{pid}.json").read_text())
            models |= set(reply.get("modelUsage") or {})
            out = reply.get("structured_output") or {}
            by = {s["number"]: s["answer"] for s in out.get("statements", [])}
            if set(by) != set(range(1, info["statements"] + 1)):
                invalid += 1
                continue
            rounds.append(by)
            answers[info["kind"]].update(by.values())
            ratings[info["kind"]].append(out["conclusion_rating"])
            if info["kind"].startswith("control"):
                bad = info["false_statement"]
                planted += bad is not None
                caught += bad is not None and by[bad] == "contradicted"
                right = [a for i, a in by.items() if i != bad]
                true_statements += len(right)
                false_alarms += sum(a == "contradicted" for a in right)
        if len(rounds) == 2:
            pairs += [(rounds[0][i], rounds[1][i]) for i in rounds[0]]
    names = {"B": "one_shot", "D": "full_system"}
    result = {
        "data": "IBM AMLworld HI-Small (synthetic), test cases with at most 40 transactions",
        "judge_models": sorted(models),
        "packets": dict(Counter(i["kind"] for i in key.values())),
        "judgements_per_packet": 2,
        "unusable_judgements": invalid,
        "planted_errors_caught": f"{caught} of {planted}",
        "true_control_statements_called_false": f"{false_alarms} of {true_statements}",
        "agreement_kappa": kappa(pairs),
        "agreement_share": sum(a == b for a, b in pairs) / len(pairs),
        "statements": {names[k]: dict(answers[k]) for k in "BD"},
        "mean_conclusion_rating": {names[k]: sum(ratings[k]) / len(ratings[k]) for k in "BD"},
    }
    Path("results/judging.json").write_text(json.dumps(result, indent=2) + "\n")
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    {"build": build, "score": score}[sys.argv[1]]()
