"""Read-only graph tools for the investigator.

Every query is fixed and parameterised, returns a bounded number of rows, and sees nothing
after the alert time. The model never writes SQL. The checker does not use this module.
"""

import hashlib
import json
import time
from datetime import datetime, timedelta

MAX_ROWS = 25
MAX_DEPTH = 4
BRANCHES = 4  # edges followed from each path at each hop
BEAM = 30  # paths kept at each hop
HOP_WINDOW = timedelta(hours=72)

PATTERNS = {
    "FAN-IN": "Many accounts send to one account in a short period.",
    "FAN-OUT": "One account sends to many accounts in a short period.",
    "CYCLE": "Money passes through several accounts and returns to where it started.",
    "GATHER-SCATTER": "One account collects from many accounts, then pays out to many others.",
    "SCATTER-GATHER": "One account pays many intermediaries, who all pay the same final account.",
    "BIPARTITE": "A group of source accounts pays a group of destination accounts.",
    "STACK": "Layers of accounts, each layer passing money on to the next.",
    "RANDOM": "Money moves through a chain of accounts with no regular shape.",
    "PAYROLL": "Innocent: one payer sends similar amounts to many accounts on a regular date.",
    "MERCHANT": "Innocent: many unrelated payers send varied amounts, with no quick onward transfer.",
    "BILLS": "Innocent: repeated payments of similar size to the same few accounts.",
}


class ToolError(ValueError):
    """Shown to the model, which may correct its arguments."""


class Tools:
    def __init__(self, con, as_of: datetime, table: str = "tx", alert: dict | None = None):
        self.con, self.as_of, self.table, self.alert = con, as_of, table, alert
        self.log: list[dict] = []

    NAMES = (
        "account_summary", "list_transactions", "counterparties", "trace_forward",
        "trace_backward", "find_cycles", "peer_comparison", "score_explanation", "pattern_guide",
    )  # fmt: skip

    def call(self, name: str, args: dict):
        """Run one tool and log its input, output hash and duration."""
        began = time.perf_counter()
        try:
            if name not in self.NAMES:
                raise ToolError(f"unknown tool; choose from {', '.join(self.NAMES)}")
            result = getattr(self, name)(**args)
        except ToolError as e:
            result = {"error": str(e)}
        except (TypeError, ValueError):
            result = {"error": "bad arguments; check names, types and ISO times"}
        text = json.dumps(result, default=str, sort_keys=True)
        self.log.append(
            {
                "tool": name,
                "args": args,
                "output_sha256": hashlib.sha256(text.encode()).hexdigest(),
                "ms": round((time.perf_counter() - began) * 1000, 1),
                "error": "error" in result,
            }
        )
        return json.loads(text)

    def _rows(self, sql: str, params: list) -> list[dict]:
        cur = self.con.execute(sql.replace("{t}", self.table), params)
        names = [d[0] for d in cur.description]
        return [
            {
                n: float(v) if type(v).__name__ == "Decimal" else v
                for n, v in zip(names, row, strict=True)
            }
            for row in cur.fetchall()
        ]

    def _window(self, start, end) -> tuple[datetime, datetime]:
        a = datetime.fromisoformat(start) if start else datetime(1970, 1, 1)
        b = datetime.fromisoformat(end) if end else self.as_of
        b = min(b, self.as_of)
        if a.tzinfo or b.tzinfo or b < a:
            raise ToolError("use naive ISO times, with start before end and the alert time")
        return a, b

    def account_summary(self, account: str, start: str | None = None, end: str | None = None):
        a, b = self._window(start, end)
        by_currency = self._rows(
            """SELECT currency, sum(money_in) AS sum_in, sum(money_out) AS sum_out,
                      count(*) FILTER (money_in > 0) AS n_in, count(*) FILTER (money_out > 0) AS n_out
               FROM (SELECT receiving_currency AS currency, amount_received AS money_in, 0 AS money_out
                     FROM {t} WHERE to_account = $1 AND from_account <> $1 AND ts BETWEEN $2 AND $3
                     UNION ALL
                     SELECT payment_currency, 0, amount_paid
                     FROM {t} WHERE from_account = $1 AND to_account <> $1 AND ts BETWEEN $2 AND $3)
               GROUP BY 1 ORDER BY n_in + n_out DESC, 1 LIMIT 15""",
            [account, a, b],
        )
        for row in by_currency:
            row["pass_through"] = (
                round(row["sum_out"] / row["sum_in"], 4) if row["sum_in"] else None
            )
        overall = self._rows(
            """SELECT count(DISTINCT from_account) FILTER (from_account <> $1) AS sources,
                      count(DISTINCT to_account) FILTER (to_account <> $1) AS destinations,
                      count(*) FILTER (from_account = to_account) AS self_transfers,
                      min(ts) AS first_seen, max(ts) AS last_seen, count(*) AS transactions
               FROM {t} WHERE (from_account = $1 OR to_account = $1) AND ts BETWEEN $2 AND $3""",
            [account, a, b],
        )[0]
        return {"account": account, "start": a, "end": b, **overall, "by_currency": by_currency}

    def list_transactions(
        self, account: str, direction: str = "both", start: str | None = None,
        end: str | None = None, min_amount: float = 0, order: str = "time",
    ):  # fmt: skip
        a, b = self._window(start, end)
        sides = {
            "in": "to_account = $1",
            "out": "from_account = $1",
            "both": "(from_account = $1 OR to_account = $1)",
        }
        orders = {"time": "ts, txn_id", "amount": "amount_paid DESC, txn_id"}
        if direction not in sides or order not in orders:
            raise ToolError("direction is in, out or both; order is time or amount")
        rows = self._rows(
            f"""SELECT txn_id, ts, from_account, to_account, amount_paid, payment_currency,
                       amount_received, receiving_currency, payment_format,
                       count(*) OVER () AS total
                FROM {{t}} WHERE {sides[direction]} AND ts BETWEEN $2 AND $3 AND amount_paid >= $4
                ORDER BY {orders[order]} LIMIT {MAX_ROWS}""",
            [account, a, b, float(min_amount)],
        )
        total = rows[0]["total"] if rows else 0
        for r in rows:
            del r["total"]
        return {"total_matching": total, "shown": len(rows), "transactions": rows}

    def latest(self, account: str, limit: int) -> list[dict]:
        """Most recent transactions, for the one-shot baseline. Not offered to the agent."""
        return self._rows(
            """SELECT txn_id, ts, from_account, to_account, amount_paid, payment_currency,
                      amount_received, receiving_currency, payment_format
               FROM {t} WHERE (from_account = $1 OR to_account = $1) AND ts <= $2
               ORDER BY ts DESC, txn_id DESC LIMIT $3""",
            [account, self.as_of, limit],
        )

    def counterparties(
        self, account: str, direction: str, start: str | None = None, end: str | None = None
    ):
        a, b = self._window(start, end)
        if direction not in ("in", "out"):
            raise ToolError("direction is in or out")
        me, other, amount, currency = (
            ("to_account", "from_account", "amount_received", "receiving_currency")
            if direction == "in"
            else ("from_account", "to_account", "amount_paid", "payment_currency")
        )
        rows = self._rows(
            f"""SELECT {other} AS counterparty, {currency} AS currency, sum({amount}) AS total,
                       count(*) AS n, min(ts) AS first, max(ts) AS last
                FROM {{t}} WHERE {me} = $1 AND {other} <> $1 AND ts BETWEEN $2 AND $3
                GROUP BY 1, 2 ORDER BY n DESC, total DESC, 1 LIMIT {MAX_ROWS}""",
            [account, a, b],
        )
        return {"shown": len(rows), "limit": MAX_ROWS, "counterparties": rows}

    def _walk(self, account: str, a, b, depth: int, forward: bool) -> list[list[dict]]:
        """Time-respecting beam search. Size is relative to the currency's median payment,
        so amounts in different currencies are never added or compared directly."""
        depth = int(depth)
        if not 1 <= depth <= MAX_DEPTH:
            raise ToolError(f"max_depth is 1 to {MAX_DEPTH}")
        near, far = ("from_account", "to_account") if forward else ("to_account", "from_account")
        time_rule = (
            "t.ts >= f.since AND t.ts <= least(f.since + f.hop, $3)"
            if forward
            else "t.ts <= f.since AND t.ts >= greatest(f.since - f.hop, $2)"
        )
        paths = [[]]
        done = []
        for hop in range(depth):
            frontier = []
            for i, path in enumerate(paths):
                node = path[-1][far] if path else account
                at = path[-1]["ts"] if path else (a if forward else b)
                frontier.append((i, node, at, HOP_WINDOW if path else b - a))
            marks = ", ".join("(?::INT, ?::VARCHAR, ?::TIMESTAMP, ?::INTERVAL)" for _ in frontier)
            values = [v for row in frontier for v in row]
            rule = time_rule.replace("$3", "?::TIMESTAMP").replace("$2", "?::TIMESTAMP")
            rows = self._rows(
                f"""WITH f(i, node, since, hop) AS (VALUES {marks}),
                    med AS (SELECT payment_currency AS c, median(amount_paid) AS m FROM {{t}}
                            WHERE ts <= ?::TIMESTAMP AND payment_currency IN (SELECT DISTINCT payment_currency FROM {{t}}
                              WHERE {near} IN (SELECT node FROM f)) GROUP BY 1)
                    SELECT f.i, t.txn_id, t.ts, t.from_account, t.to_account, t.amount_paid,
                           t.payment_currency, t.payment_format, t.amount_paid / med.m AS size
                    FROM f JOIN {{t}} t ON t.{near} = f.node AND {rule}
                    JOIN med ON med.c = t.payment_currency
                    WHERE t.from_account <> t.to_account
                    QUALIFY row_number() OVER (PARTITION BY f.i ORDER BY size DESC, t.txn_id)
                            <= {BRANCHES if hop else BRANCHES * 3}
                    ORDER BY f.i, size DESC, t.txn_id""",
                [*values, self.as_of, b if forward else a],
            )
            grown, extended = [], set()
            for r in rows:
                i = r.pop("i")
                path = paths[i]
                if any(step["txn_id"] == r["txn_id"] for step in path):
                    continue
                visited = {account} | {step[far] for step in path[:-1]}
                if path and path[-1][far] == account:
                    continue
                if r[far] in visited and r[far] != account:
                    continue
                grown.append([*path, r])
                extended.add(i)
            done += [p for i, p in enumerate(paths) if p and i not in extended]
            paths = sorted(grown, key=lambda p: -min(s["size"] for s in p))[:BEAM]
            if not paths:
                break
        found = [p if forward else p[::-1] for p in done + paths]
        return sorted(found, key=lambda p: (-len(p), -min(s["size"] for s in p), p[0]["txn_id"]))

    def _trace(self, account, start, end, max_depth, forward):
        a, b = self._window(start, end)
        if a.year == 1970:
            a = b - timedelta(days=10)
        paths = self._walk(account, a, b, max_depth, forward)
        return {
            "found": len(paths),
            "shown": min(8, len(paths)),
            "paths": [_brief(p) for p in paths[:8]],
        }

    def trace_forward(
        self, account: str, start: str | None = None, end: str | None = None, max_depth: int = 3
    ):
        return self._trace(account, start, end, max_depth, True)

    def trace_backward(
        self, account: str, start: str | None = None, end: str | None = None, max_depth: int = 3
    ):
        return self._trace(account, start, end, max_depth, False)

    def find_cycles(self, account: str, start: str | None = None, end: str | None = None):
        a, b = self._window(start, end)
        if a.year == 1970:
            a = b - timedelta(days=10)
        cycles = [
            p for p in self._walk(account, a, b, MAX_DEPTH, True) if p[-1]["to_account"] == account
        ]
        return {
            "found": len(cycles),
            "searched_depth": MAX_DEPTH,
            "note": "bounded search: finding none does not prove there is none",
            "cycles": [_brief(p) for p in cycles[:5]],
        }

    def peer_comparison(
        self,
        account: str,
        metric: str,
        currency: str,
        start: str | None = None,
        end: str | None = None,
    ):
        a, b = self._window(start, end)
        if metric not in ("SUM_IN", "SUM_OUT"):
            raise ToolError("metric is SUM_IN or SUM_OUT")
        me, amount, cur = (
            ("to_account", "amount_received", "receiving_currency")
            if metric == "SUM_IN"
            else ("from_account", "amount_paid", "payment_currency")
        )
        row = self._rows(
            f"""SELECT * FROM (
                  SELECT account, total, 100 * cume_dist() OVER (ORDER BY total) AS percentile,
                         count(*) OVER () AS peers
                  FROM (SELECT {me} AS account, sum({amount}) AS total FROM {{t}}
                        WHERE {cur} = $1 AND ts BETWEEN $2 AND $3 AND from_account <> to_account
                        GROUP BY 1) WHERE total > 0)
                WHERE account = $4""",
            [currency, a, b, account],
        )
        if not row:
            raise ToolError("the account has no such activity in that currency and window")
        return {"metric": metric, "currency": currency, "start": a, "end": b, **row[0]}

    def score_explanation(self, account: str):
        if not self.alert or self.alert.get("account") != account:
            raise ToolError("only the alerted account has a detector score")
        return self.alert

    def pattern_guide(self, query: str):
        words = set(query.upper().replace("-", " ").split())
        scored = sorted(
            PATTERNS,
            key=lambda k: -len(words & set(f"{k} {PATTERNS[k]}".upper().replace("-", " ").split())),
        )
        return {"patterns": {k: PATTERNS[k] for k in scored[:3]}}


def _brief(path: list[dict]) -> dict:
    return {
        "txn_ids": [s["txn_id"] for s in path],
        "accounts": [path[0]["from_account"], *(s["to_account"] for s in path)],
        "times": [s["ts"] for s in path],
        "minutes_from_first": [(s["ts"] - path[0]["ts"]).total_seconds() / 60 for s in path],
        "amounts": [f"{s['amount_paid']:.2f} {s['payment_currency']}" for s in path],
    }
