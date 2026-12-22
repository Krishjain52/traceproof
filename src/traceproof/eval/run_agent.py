"""Run conditions B and D over a case file. Resumable: finished cases are skipped."""

import argparse
import json
from datetime import datetime
from pathlib import Path

from traceproof.agent.investigate import full_system, one_shot
from traceproof.agent.llm import Gemini, QuotaExhausted
from traceproof.eval.cases import connect

RUNNERS = {"B": one_shot, "D": full_system}


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("cases", type=Path)
    p.add_argument("out", type=Path)
    p.add_argument("--model", default="gemini-3.5-flash-lite")
    p.add_argument("--conditions", default="BD")
    p.add_argument("--limit", type=int)
    p.add_argument("--rpm", type=float, default=10)
    a = p.parse_args()
    done = set()
    if a.out.exists():
        done = {(r["case_id"], r["condition"]) for r in map(json.loads, a.out.open())}
    con, llm = connect(), Gemini(a.model, rpm=a.rpm)
    a.out.parent.mkdir(parents=True, exist_ok=True)
    with a.out.open("a") as f:
        for case in json.loads(a.cases.read_text())[: a.limit]:
            alert = case | {"as_of": datetime.fromisoformat(case["as_of"])}
            for condition in a.conditions:
                if (case["case_id"], condition) in done:
                    continue
                try:
                    result = RUNNERS[condition](llm, con, alert)
                except QuotaExhausted as e:
                    raise SystemExit(f"Daily quota used up; rerun later to resume.\n{e}") from None
                f.write(json.dumps({"case_id": case["case_id"], **result}, default=str) + "\n")
                f.flush()
                print(case["case_id"], condition, result["final"]["recommendation"],
                      f"{result['requests']} requests", flush=True)  # fmt: skip


if __name__ == "__main__":
    main()
