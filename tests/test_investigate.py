from datetime import timedelta

import pytest
from test_checker import GOOD, HUB, T0, USD, claim, con  # noqa: F401

from traceproof.agent.investigate import MAX_TOOL_CALLS, full_system, one_shot

ALERT = {"account": HUB, "as_of": T0 + timedelta(minutes=300), "score": 0.9}


class FakeLLM:
    """Replays scripted replies and records what it was sent."""

    def __init__(self, *turns):
        self.turns, self.allowed, self.seen = list(turns), [], []

    def generate(self, system, contents, tools, allowed):
        self.allowed.append(allowed)
        self.seen.append([dict(c) for c in contents])
        parts = [{"functionCall": {"name": n, "args": a}} for n, a in self.turns.pop(0)]
        return {
            "content": {"role": "model", "parts": parts},
            "usage": {"input": 10, "output": 5}, "seconds": 0.1, "version": "fake", "finish": "STOP",
        }  # fmt: skip


def report(*claims, note="Account 070_HUB received 36,600.", recommendation="escalate"):
    claims = [{k: str(v) if k in ("start", "end") else v for k, v in c.items()} for c in claims]
    args = {"claims": claims, "innocent_explanation": "payroll", "note": note}
    return [("submit_report", args | {"recommendation": recommendation})]


LOOK = [("account_summary", {"account": HUB})]
WRONG = claim("SUM_IN", currency=USD, value=99)


@pytest.fixture(autouse=True)
def base(con):  # noqa: F811
    con.execute("ALTER TABLE tx ADD COLUMN IF NOT EXISTS payment_format VARCHAR DEFAULT 'ACH'")
    return con


def test_clean_report_needs_no_repair(base):
    out = full_system(FakeLLM(LOOK, report(*GOOD)), base, ALERT)
    assert out["final"]["recommendation"] == "escalate" and not out["repaired"]
    assert out["requests"] == 2 and len(out["tool_log"]) == 3


def test_one_repair_can_fix_a_wrong_claim(base):
    llm = FakeLLM(LOOK, report(WRONG), report(GOOD[0]))
    out = full_system(llm, base, ALERT)
    assert out["repaired"] and out["final"]["recommendation"] == "escalate"
    assert out["first"]["claims"][0]["status"] == "contradicted"
    # The correct value must not be handed to the model.
    assert "36600" not in str(llm.seen[-1][-1])


def test_a_second_failure_goes_to_a_human(base):
    out = full_system(FakeLLM(LOOK, report(WRONG), report(GOOD[0], WRONG)), base, ALERT)
    assert out["final"]["recommendation"] == "needs_human" and out["forced_abstention"]


def test_no_claims_goes_to_a_human(base):
    out = full_system(FakeLLM(LOOK, report(note="Looks bad.")), base, ALERT)
    assert out["final"]["recommendation"] == "needs_human"


def test_tool_calls_are_capped_and_submission_forced(base):
    llm = FakeLLM(LOOK * 7, LOOK * 7, report(GOOD[0]))
    out = full_system(llm, base, ALERT)
    assert len(out["tool_log"]) == MAX_TOOL_CALLS
    assert llm.allowed[-1] == ["submit_report"] and "submit_report" not in llm.allowed[0]


def test_an_empty_reply_goes_to_a_human(base):
    assert full_system(FakeLLM([]), base, ALERT)["final"]["recommendation"] == "needs_human"


def test_one_shot_sees_nothing_after_the_alert(base):
    llm = FakeLLM(report(GOOD[0]))
    out = one_shot(llm, base, ALERT)
    assert "5555" not in str(llm.seen[0]) and "36600" in str(llm.seen[0])
    assert out["final"]["recommendation"] == "escalate"
