import pytest

from traceproof.eval.agent_report import compare, evidence_recall, score, verdicts

LABELS = {"a": 1, "b": 1, "c": 0, "d": 0}


def run(case, condition, choice, statuses=("supported",)):
    claims = [{"status": s, "claim": {"account": "1_X", "target": "1_Y"}} for s in statuses]
    stage = {"recommendation": choice, "claims": claims}
    return {
        "case_id": case, "condition": condition, "first": stage, "final": stage, "tool_log": [],
        "requests": 1, "input_tokens": 1, "output_tokens": 1, "model_seconds": 1,
    }  # fmt: skip


def test_abstaining_lowers_coverage_not_accuracy():
    d = {"a": "escalate", "b": "needs_human", "c": "likely_legitimate", "d": "escalate"}
    v = verdicts(d, LABELS)
    assert v["coverage"]["rate"] == 0.75
    assert v["correct_when_covered"]["rate"] == pytest.approx(2 / 3)
    assert v["correct_overall"]["rate"] == 0.5
    assert v["innocent_escalated"]["rate"] == 0.5


def test_helped_and_hurt():
    old = dict.fromkeys(LABELS, "escalate")
    new = {"a": "likely_legitimate", "b": "escalate", "c": "likely_legitimate", "d": "needs_human"}
    c = compare(new, old, LABELS)
    assert (c["cases_both_decided"], c["helped"], c["hurt"]) == (3, 1, 1)
    assert c["mcnemar_exact_p"] == 1.0


def test_score_requires_every_case():
    runs = [run(i, c, "escalate") for i in LABELS for c in "BD"]
    out = score(runs, LABELS, dict.fromkeys(LABELS, 0.4), cutoff=0.5)
    assert out["verdicts"]["A_detector"]["innocent_cleared"]["rate"] == 1
    assert out["verdicts"]["D_full_system"]["laundering_escalated"]["rate"] == 1
    with pytest.raises(ValueError):
        score(runs[:-1], LABELS, dict.fromkeys(LABELS, 0.4), cutoff=0.5)


def test_evidence_recall_ignores_unsupported_claims():
    runs = [run("a", "D", "escalate"), run("b", "D", "escalate", ("contradicted",))]
    accounts, truth = {"a": "1_X", "b": "1_X"}, {"a": {"1_X", "1_Y", "1_Z"}, "b": {"1_Y"}}
    out = evidence_recall(runs, accounts, truth)
    assert out["cases"] == 2 and out["pattern_accounts"]["hits"] == 1
    assert out["pattern_accounts"]["n"] == 3
