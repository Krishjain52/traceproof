"""A small made-up example that needs no data and no key:  make demo

Four accounts pay one account, which quickly passes the money on. A scripted "agent" makes five
claims, two of them wrong, and the real checker recalculates them.
"""

from datetime import datetime, timedelta

import duckdb

from traceproof.agent.tools import Tools
from traceproof.checker.check import Checker
from traceproof.checker.note import filter_text

START = datetime(2022, 9, 5, 9)
HUB, USD = "070_HUB", "US Dollar"
PAYMENTS = [
    (0, "010_A", HUB, 9000), (10, "011_B", HUB, 9200), (20, "012_C", HUB, 9100),
    (30, "013_D", HUB, 9300), (60, HUB, "020_X", 18000), (170, HUB, "021_Y", 17900),
]  # fmt: skip


def main() -> None:
    con = duckdb.connect()
    con.execute(
        """CREATE TABLE tx (txn_id BIGINT, ts TIMESTAMP, from_account VARCHAR, to_account VARCHAR,
        amount_received DECIMAL(24,6), receiving_currency VARCHAR, amount_paid DECIMAL(24,6),
        payment_currency VARCHAR, payment_format VARCHAR)"""
    )
    for i, (minute, a, b, amount) in enumerate(PAYMENTS, 1):
        row = [i, START + timedelta(minutes=minute), a, b, amount, USD, amount, USD, "Wire"]
        con.execute("INSERT INTO tx VALUES (?,?,?,?,?,?,?,?,?)", row)
    end = START + timedelta(hours=3)
    print("Made-up data. Tracing money that left 010_A:")
    for p in Tools(con, end).call("trace_forward", {"account": "010_A"})["paths"]:
        print("  ", " -> ".join(p["accounts"]), "|", ", ".join(p["amounts"]))
    base = {"account": HUB, "supports": "suspicion", "start": START, "end": end}
    claims = [
        base | {"id": "1", "type": "SUM_IN", "currency": USD, "value": 36600},
        base | {"id": "2", "type": "SUM_OUT", "currency": USD, "value": 35900},
        base | {"id": "3", "type": "COUNT_SOURCES", "value": 4},
        base | {"id": "4", "type": "SUM_IN", "currency": USD, "value": 63600},
        base | {"id": "5", "type": "COUNT_DESTINATIONS", "value": 5},
    ]
    verdicts = [Checker(con, end).check(c) for c in claims]
    print("\nChecking each claim against the transactions:")
    for c, v in zip(claims, verdicts, strict=True):
        print(f"  {c['type']:20} {c['value']:>6}  {v.status}")
    draft = (
        f"Account {HUB} received 36,600 from four sources. It sent out 35,900 within hours. "
        f"Account {HUB} received 63,600 in total."
    )
    note, removed = filter_text(draft, verdicts)
    print("\nCase note:", note, "\nRemoved:  ", " ".join(removed))


if __name__ == "__main__":
    main()
