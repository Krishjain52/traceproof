"""Typed claims an investigator may submit. Definitions here are the contract.

Shared conventions
- Windows include both ends. Times are naive, as in the data.
- Transfers from an account to itself are ignored in sums, counts and ratios.
- Money in uses the amount and currency received; money out uses the amount and currency paid.
"""

from datetime import datetime
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, TypeAdapter, model_validator


class _Claim(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)
    id: str
    account: str
    supports: Literal["suspicion", "innocence"]


class _Window(_Claim):
    start: datetime
    end: datetime

    @model_validator(mode="after")
    def _ordered(self):
        if self.start.tzinfo or self.end.tzinfo:
            raise ValueError("times must not carry a timezone")
        if self.end < self.start:
            raise ValueError("end is before start")
        return self


class Sum(_Window):
    type: Literal["SUM_IN", "SUM_OUT"]
    currency: str
    value: float


class Count(_Window):
    """Distinct counterparties, across all currencies."""

    type: Literal["COUNT_SOURCES", "COUNT_DESTINATIONS"]
    value: int


class PassThrough(_Window):
    """Money out divided by money in, same currency and window."""

    type: Literal["PASS_THROUGH_RATIO"]
    currency: str
    value: float


class TimeGap(_Claim):
    """Minutes from the first transaction to the second. Both must involve the account."""

    type: Literal["TIME_GAP"]
    txn_ids: list[int] = Field(min_length=2, max_length=2)
    value: float


class Path(_Claim):
    """Transactions that chain from account to target, never going back in time."""

    type: Literal["PATH_EXISTS"]
    target: str
    txn_ids: list[int] = Field(min_length=1, max_length=10)


class Cycle(_Claim):
    """A chain of at least two transactions that starts and ends at the account."""

    type: Literal["CYCLE_EXISTS"]
    txn_ids: list[int] = Field(min_length=2, max_length=10)


class PeerPercentile(_Window):
    """Percent of peers at or below the account. Peers are the accounts with a non-zero
    value of the same metric in the same currency and window, including the account."""

    type: Literal["PEER_PERCENTILE"]
    metric: Literal["SUM_IN", "SUM_OUT"]
    currency: str
    value: float


Claim = Annotated[
    Sum | Count | PassThrough | TimeGap | Path | Cycle | PeerPercentile,
    Field(discriminator="type"),
]
CLAIM = TypeAdapter(Claim)
