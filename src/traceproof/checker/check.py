"""Recalculate every claim from the base transaction table. No LLM.

This module must not import anything from traceproof.agent. If it shared the tools' query
code, one bug would confirm itself. It proves facts are right, not that a conclusion is.
"""

import itertools
from dataclasses import dataclass
from datetime import datetime

from pydantic import ValidationError

from traceproof.checker.claims import (
    CLAIM,
    Claim,
    Count,
    Cycle,
    PassThrough,
    Path,
    PeerPercentile,
    Sum,
    TimeGap,
)  # fmt: skip

MONEY_TOLERANCE = 0.01
RATIO_TOLERANCE = 0.01
MINUTES_TOLERANCE = 0.5
PERCENTILE_TOLERANCE = 0.5


@dataclass(frozen=True)
class Verdict:
    claim_id: str
    status: str  # supported | contradicted | cannot_check
    reason: str
    actual: float | None = None
    claim: Claim | None = None


class Unknown(Exception):
    """The data cannot settle this claim."""


class Checker:
    """con must expose `table` with the columns written by traceproof.data.seal."""

    def __init__(self, con, as_of: datetime, table: str = "tx"):
        self.con, self.as_of, self.table = con, as_of, table

    def check(self, raw) -> Verdict:
        raw_id = str(raw.get("id", "?")) if isinstance(raw, dict) else getattr(raw, "id", "?")
        try:
            claim = CLAIM.validate_python(raw)
        except ValidationError as e:
            where = ".".join(map(str, e.errors()[0]["loc"]))
            return Verdict(raw_id, "cannot_check", f"malformed: {where}: {e.errors()[0]['msg']}")
        try:
            ok, reason, actual = self._evaluate(claim)
        except Unknown as e:
            return Verdict(claim.id, "cannot_check", str(e), claim=claim)
        return Verdict(claim.id, "supported" if ok else "contradicted", reason, actual, claim)

    def _evaluate(self, c):
        if isinstance(c, TimeGap):
            return self._time_gap(c)
        if isinstance(c, Path):
            return self._chain(c.txn_ids, c.account, c.target)
        if isinstance(c, Cycle):
            return self._chain(c.txn_ids, c.account, c.account)
        if c.end > self.as_of:
            raise Unknown("window ends after the alert time")
        self._require_known(c.account)
        if isinstance(c, Sum):
            return _compare(self._total(c.type, c), c.value, MONEY_TOLERANCE)
        if isinstance(c, Count):
            return _compare(self._parties(c), c.value, 0)
        if isinstance(c, PassThrough):
            money_in = self._total("SUM_IN", c)
            if money_in == 0:
                raise Unknown("no money in, so the ratio is undefined")
            return _compare(self._total("SUM_OUT", c) / money_in, c.value, RATIO_TOLERANCE)
        if isinstance(c, PeerPercentile):
            return _compare(self._percentile(c), c.value, PERCENTILE_TOLERANCE)
        raise Unknown("no rule for this claim type")

    def _one(self, sql: str, params: list):
        return self.con.execute(sql, params).fetchone()

    def _require_known(self, account: str) -> None:
        sql = f"""SELECT count(*) FROM {self.table}
                  WHERE (from_account = $1 OR to_account = $1) AND ts <= $2"""
        if not self._one(sql, [account, self.as_of])[0]:
            raise Unknown("account has no transactions up to the alert time")

    def _total(self, direction: str, c) -> float:
        me, amount, currency = _SIDES[direction]
        sql = f"""SELECT coalesce(sum({amount}), 0) FROM {self.table}
                  WHERE {me} = ? AND {currency} = ? AND ts BETWEEN ? AND ?
                    AND from_account <> to_account"""
        return float(self._one(sql, [c.account, c.currency, c.start, c.end])[0])

    def _parties(self, c: Count) -> int:
        me, other = "to_account", "from_account"
        if c.type == "COUNT_DESTINATIONS":
            me, other = other, me
        sql = f"""SELECT count(DISTINCT {other}) FROM {self.table}
                  WHERE {me} = ? AND ts BETWEEN ? AND ? AND {other} <> {me}"""
        return self._one(sql, [c.account, c.start, c.end])[0]

    def _percentile(self, c: PeerPercentile) -> float:
        me, amount, currency = _SIDES[c.metric]
        sql = f"""WITH totals AS (
                    SELECT {me} AS account, sum({amount}) AS total FROM {self.table}
                    WHERE {currency} = $2 AND ts BETWEEN $3 AND $4 AND from_account <> to_account
                    GROUP BY 1 HAVING sum({amount}) > 0)
                  SELECT 100.0 * avg((total <= (SELECT total FROM totals WHERE account = $1))::INT)
                  FROM totals"""
        value = self._one(sql, [c.account, c.currency, c.start, c.end])[0]
        if value is None:
            raise Unknown("account has no value for this metric in the window")
        return float(value)

    def _transactions(self, ids: list[int]) -> list[tuple]:
        marks = ", ".join("?" * len(ids))
        sql = f"""SELECT txn_id, ts, from_account, to_account FROM {self.table}
                  WHERE txn_id IN ({marks})"""
        found = {row[0]: row for row in self.con.execute(sql, ids).fetchall()}
        if any(i not in found for i in ids):
            raise Unknown("a cited transaction is not in the data up to the alert time")
        if any(row[1] > self.as_of for row in found.values()):
            raise Unknown("a cited transaction is not in the data up to the alert time")
        return [found[i] for i in ids]

    def _time_gap(self, c: TimeGap):
        first, second = self._transactions(c.txn_ids)
        if any(c.account not in row[2:] for row in (first, second)):
            return False, "a cited transaction does not involve the account", None
        minutes = (second[1] - first[1]).total_seconds() / 60
        return _compare(minutes, c.value, MINUTES_TOLERANCE)

    def _chain(self, ids: list[int], source: str, target: str):
        if len(set(ids)) != len(ids):
            return False, "a transaction is cited twice", None
        rows = self._transactions(ids)
        if rows[0][2] != source or rows[-1][3] != target:
            return False, "the chain does not join the two accounts named", None
        if any(row[2] == row[3] for row in rows):
            return False, "a step is a transfer from an account to itself", None
        for a, b in itertools.pairwise(rows):
            if a[3] != b[2]:
                return False, "the transactions do not connect", None
            if b[1] < a[1]:
                return False, "a step happens before the one that leads to it", None
        return True, "every step connects in time order", None


_SIDES = {
    "SUM_IN": ("to_account", "amount_received", "receiving_currency"),
    "SUM_OUT": ("from_account", "amount_paid", "payment_currency"),
}


def _compare(actual: float, stated: float, tolerance: float):
    ok = abs(actual - stated) <= tolerance + 1e-9
    return ok, "matches the data" if ok else "does not match the data", actual
