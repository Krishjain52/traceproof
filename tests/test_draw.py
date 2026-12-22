import json

import numpy as np
import pandas as pd

from traceproof.eval import draw_test as module


def test_each_draw_is_unpredictable_balanced_and_unlabelled(tmp_path, monkeypatch):
    n = 400
    day = pd.Timestamp("2022-09-09")
    accounts = [f"1_{i}" for i in range(n)]
    scored = tmp_path / "scored.parquet"
    pd.DataFrame({"day": day, "account": accounts, "score": 0.9}).to_parquet(scored)
    public = tmp_path / "data/public"
    public.mkdir(parents=True)
    pd.DataFrame(
        {"txn_id": range(n), "ts": day, "from_account": accounts, "to_account": "9_X"}
    ).to_parquet(public / "ibm_test_unlabelled.parquet")
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(
        module,
        "with_explanations",
        lambda c, *_: [
            {"case_id": f"T{i}", "account": a, "score": 0.9} for i, a in enumerate(c.account)
        ],
    )
    rates = [{"from": 0, "to": 1, "rate": 0.3}]
    frozen = {"alert_threshold": 0.5, "cases_per_class": 10, "past_rates": rates}
    orders = []
    for run in ("a", "b"):
        sealed = tmp_path / run
        sealed.mkdir()
        labels = pd.DataFrame({"txn_id": range(n), "is_laundering": np.arange(n) % 4 == 0})
        labels.astype(int).to_parquet(sealed / "ibm_test_labels.parquet")
        out = tmp_path / f"{run}.json"
        assert module.draw_test(scored, None, sealed, out, frozen) == 20
        cases, key = json.loads(out.read_text()), json.loads((sealed / "case_key.json").read_text())
        assert sum(key.values()) == 10 and not any("label" in c or "y" in c for c in cases)
        assert all(key[c["case_id"]] == (int(c["account"][2:]) % 4 == 0) for c in cases)
        orders.append([c["account"] for c in cases])
    assert orders[0] != orders[1]
