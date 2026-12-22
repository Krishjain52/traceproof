"""Run one alert through the one-shot baseline (B) or the full system (D)."""

import json

from traceproof.agent import prompts
from traceproof.agent.tools import Tools
from traceproof.checker.check import Checker
from traceproof.checker.note import filter_text

MAX_TOOL_CALLS = 10
MAX_TOOL_TURNS = 3
RECOMMENDATIONS = ("escalate", "likely_legitimate", "needs_human")
FIELDS = {
    "SUM_IN": ("currency", "start", "end", "value"),
    "SUM_OUT": ("currency", "start", "end", "value"),
    "COUNT_SOURCES": ("start", "end", "value"),
    "COUNT_DESTINATIONS": ("start", "end", "value"),
    "PASS_THROUGH_RATIO": ("currency", "start", "end", "value"),
    "TIME_GAP": ("txn_ids", "value"),
    "PATH_EXISTS": ("target", "txn_ids"),
    "CYCLE_EXISTS": ("txn_ids",),
    "PEER_PERCENTILE": ("metric", "currency", "start", "end", "value"),
}


def _calls(reply: dict) -> list[dict]:
    parts = reply["content"].get("parts", [])
    return [p["functionCall"] for p in parts if "functionCall" in p]


def _answer(name: str, result, call: dict) -> dict:
    response = {"name": name, "response": {"result": result}}
    if "id" in call:
        response["id"] = call["id"]
    return {"functionResponse": response}


def _tidy(claim) -> dict:
    """Drop fields the claim type does not use. The model fills one flat schema for all types."""
    if not isinstance(claim, dict) or claim.get("type") not in FIELDS:
        return claim
    keep = ("id", "type", "supports", "account", *FIELDS[claim["type"]])
    return {k: v for k, v in claim.items() if k in keep and v is not None}


def _judge(report: dict, checker: Checker) -> dict:
    claims = [_tidy(c) for c in report.get("claims") or []]
    verdicts = [checker.check(c) for c in claims]
    note, removed = filter_text(str(report.get("note", "")), verdicts)
    recommendation = report.get("recommendation")
    return {
        "recommendation": recommendation if recommendation in RECOMMENDATIONS else "needs_human",
        "claims": [
            {"claim": c, "status": v.status, "reason": v.reason}
            for c, v in zip(claims, verdicts, strict=True)
        ],
        "innocent_explanation": report.get("innocent_explanation"),
        "raw_note": report.get("note"),
        "note": note,
        "removed_sentences": removed,
    }


class Run:
    def __init__(self, llm):
        self.llm, self.requests = llm, []

    def ask(self, system, contents, tools, allowed):
        reply = self.llm.generate(system, contents, tools, allowed)
        self.requests.append({k: reply.get(k) for k in ("usage", "seconds", "version", "finish")})
        contents.append(reply["content"])
        return _calls(reply)

    def totals(self) -> dict:
        return {
            "requests": len(self.requests),
            "input_tokens": sum(r["usage"]["input"] for r in self.requests),
            "output_tokens": sum(r["usage"]["output"] for r in self.requests),
            "model_seconds": round(sum(r["seconds"] for r in self.requests), 2),
            "model_versions": sorted({r["version"] for r in self.requests if r["version"]}),
        }


def _alert_text(alert: dict) -> str:
    shown = {k: alert[k] for k in ("account", "as_of", "score", "past_rate") if k in alert}
    return f"Alert: {json.dumps(shown, default=str)}. You can see data up to as_of only."


def _submission(calls: list[dict]) -> tuple[dict | None, dict | None]:
    for c in calls:
        if c["name"] == "submit_report":
            return c.get("args") or {}, c
    return None, None


def one_shot(llm, con, alert: dict) -> dict:
    """Condition B: the account's own transactions in the prompt, no graph tools, no repair."""
    tools, run = Tools(con, alert["as_of"]), Run(llm)
    data = {
        "summary": tools.call("account_summary", {"account": alert["account"]}),
        "latest": tools.latest(alert["account"], 60),
    }
    text = f"{_alert_text(alert)}\n\nTransactions:\n{json.dumps(data, default=str)}"
    contents = [{"role": "user", "parts": [{"text": text}]}]
    report, _ = _submission(
        run.ask(prompts.ONE_SHOT, contents, [prompts.SUBMIT], ["submit_report"])
    )
    first = _judge(report or {}, Checker(con, alert["as_of"]))
    return {"condition": "B", "first": first, "final": first, "tool_log": [], **run.totals()}


def full_system(llm, con, alert: dict) -> dict:
    """Condition D: graph tools, counter-evidence, independent checker, one repair, abstention."""
    tools, run = Tools(con, alert["as_of"], alert=alert.get("explanation")), Run(llm)
    checker = Checker(con, alert["as_of"])
    declared = [*prompts.TOOLS, prompts.SUBMIT]
    names = [t["name"] for t in prompts.TOOLS]
    # Every investigation starts with these two, so running them up front saves model requests.
    opening = {
        name: tools.call(name, {"account": alert["account"]})
        for name in ("account_summary", "score_explanation")
    }
    text = f"{_alert_text(alert)}\n\n{json.dumps(opening, default=str)}"
    contents = [{"role": "user", "parts": [{"text": text}]}]
    report = call = None
    for turn in range(MAX_TOOL_TURNS + 1):
        left = MAX_TOOL_CALLS - len(tools.log)
        must_submit = turn == MAX_TOOL_TURNS or left <= 0
        allowed = (
            ["submit_report"] if must_submit else names if turn == 0 else [*names, "submit_report"]
        )
        calls = run.ask(prompts.TOOL_AGENT, contents, declared, allowed)
        report, call = _submission(calls)
        if report is not None or not calls:
            break
        answers = []
        for c in calls:
            if len(tools.log) < MAX_TOOL_CALLS:
                result = tools.call(c["name"], c.get("args") or {})
            else:
                result = {"error": "tool limit reached; submit your report"}
            answers.append(_answer(c["name"], result, c))
        contents.append({"role": "user", "parts": answers})

    first = final = _judge(report or {}, checker)
    repaired = False
    rejected = [c for c in first["claims"] if c["status"] != "supported"]
    if report is not None and (rejected or first["removed_sentences"]):
        repaired = True
        problems = {
            "rejected_claims": [
                {"id": c["claim"].get("id"), "status": c["status"], "reason": c["reason"]}
                for c in rejected if isinstance(c["claim"], dict)
            ],
            "deleted_sentences": first["removed_sentences"],
            "instruction": prompts.REPAIR,
        }  # fmt: skip
        contents.append({"role": "user", "parts": [_answer("submit_report", problems, call)]})
        second, _ = _submission(run.ask(prompts.TOOL_AGENT, contents, declared, ["submit_report"]))
        final = _judge(second or {}, checker)
    supported = [c for c in final["claims"] if c["status"] == "supported"]
    forced = None
    if len(supported) < len(final["claims"]):
        forced = "a claim was still rejected after the repair"
    elif not supported:
        forced = "no supported claims"
    if forced:
        final = final | {"recommendation": "needs_human"}
    return {
        "condition": "D", "first": first, "final": final, "repaired": repaired,
        "forced_abstention": forced, "tool_log": tools.log, **run.totals(),
    }  # fmt: skip
