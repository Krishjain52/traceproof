"""Run conditions B and D over a case file. Resumable: finished cases are skipped."""

import argparse
import json
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime
from pathlib import Path

from traceproof.agent.investigate import full_system, one_shot
from traceproof.agent.llm import Gemini, QuotaExhausted
from traceproof.eval.cases import connect
from traceproof.eval.freeze import MODEL, verify

RUNNERS = {"B": one_shot, "D": full_system}


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("cases", type=Path)
    p.add_argument("out", type=Path)
    p.add_argument("--model", default=MODEL)
    p.add_argument("--conditions", default="BD")
    p.add_argument("--limit", type=int)
    p.add_argument("--rpm", type=float, default=10)
    p.add_argument("--workers", type=int, default=4)
    a = p.parse_args()
    if a.cases.name == "test_cases.json":
        verify(json.loads(Path("results/frozen.json").read_text()))
    done = set()
    if a.out.exists():
        done = {(r["case_id"], r["condition"]) for r in map(json.loads, a.out.open())}
    con, llm = connect(), Gemini(a.model, rpm=a.rpm)
    a.out.parent.mkdir(parents=True, exist_ok=True)
    jobs = [
        (case, condition)
        for case in json.loads(a.cases.read_text())[: a.limit]
        for condition in a.conditions
        if (case["case_id"], condition) not in done
    ]

    def work(job):
        case, condition = job
        alert = case | {"as_of": datetime.fromisoformat(case["as_of"])}
        return case["case_id"], RUNNERS[condition](llm, con.cursor(), alert)

    with a.out.open("a") as f, ThreadPoolExecutor(a.workers) as pool:
        for future in as_completed([pool.submit(work, job) for job in jobs]):
            try:
                case_id, result = future.result()
            except QuotaExhausted as e:
                pool.shutdown(wait=False, cancel_futures=True)
                raise SystemExit(f"Daily quota used up; rerun later to resume.\n{e}") from None
            f.write(json.dumps({"case_id": case_id, **result}, default=str) + "\n")
            f.flush()
            print(case_id, result["condition"], result["final"]["recommendation"],
                  f"{result['requests']} requests", flush=True)  # fmt: skip


if __name__ == "__main__":
    main()
