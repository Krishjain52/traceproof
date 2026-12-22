import numpy as np
import pandas as pd
import torch

from traceproof.models.gnn import Sage, past_neighbours


def test_neighbours_are_the_latest_strictly_earlier_rows():
    rng = np.random.default_rng(0)
    t = np.sort(rng.integers(0, 60, 300))
    keys = pd.Series(rng.choice(["a", "b", "c", None], 300))
    got = past_neighbours(keys, t, k=4)
    for i in range(300):
        found = [j for j in got[i] if j >= 0]
        assert all(keys[j] == keys[i] and t[j] < t[i] for j in found)
        # Only same-second rows may be skipped, never an older one that is closer in line.
        same = [j for j in range(i) if keys[j] == keys[i]][-4:] if keys[i] else []
        assert sorted(found) == [j for j in same if t[j] < t[i]]


def test_the_future_cannot_change_a_past_score():
    torch.manual_seed(0)
    n = 40
    t = np.arange(n)
    keys = pd.Series(["a", "b"] * (n // 2))
    table = np.stack([past_neighbours(keys, t)] * 3, axis=1)
    table = torch.from_numpy(np.concatenate([table, np.full((1, 3, 5), -1)]))
    x = torch.cat([torch.randn(n, 6), torch.zeros(1, 6)])
    changed = x.clone()
    changed[21:n] = 99
    model = Sage(6, hidden=8).eval()
    rows = torch.arange(21)
    assert torch.equal(model(x, table, rows), model(changed, table, rows))
    assert not torch.equal(
        model(x, table, torch.tensor([30])), model(changed, table, torch.tensor([30]))
    )
