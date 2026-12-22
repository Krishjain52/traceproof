"""GraphSAGE-style network on the graph of card transactions.

Each transaction is a node. It receives messages from the most recent earlier transactions that
share its card and address, its proxy customer, or its device. Edges only ever point from past
to present, no label is used as an input, and there is no per-node embedding, so the model works
on transactions and customers it has never seen.

Written in plain PyTorch: every node has at most K neighbours per relation, so a padded index
table is simpler than a general graph library.
"""

import argparse

import duckdb
import numpy as np
import pandas as pd
import torch
from torch import nn

from traceproof.eval.metrics import average_precision
from traceproof.features.vesta import KEYS
from traceproof.models.vesta import OUT, PUBLIC, SEED, features, load_meta, save_result

RELATIONS = ("card_addr", "proxy_customer", "device")
K = 5
SPLITS = ("train", "validation", "test")


def past_neighbours(keys: pd.Series, t: np.ndarray, k: int = K) -> np.ndarray:
    """Row numbers of the k latest strictly earlier rows with the same key, or -1.

    Rows must be in time order. Rows in the same second never see each other.
    """
    n = len(keys)
    out = np.full((n, k), -1, dtype=np.int64)
    known = np.flatnonzero(keys.notna().to_numpy())
    codes = pd.factorize(keys.iloc[known])[0]
    order = np.argsort(codes, kind="stable")  # stable keeps time order inside each group
    rows, codes = known[order], codes[order]
    for step in range(1, k + 1):
        same = codes[step:] == codes[:-step]
        later, earlier = rows[step:][same], rows[:-step][same]
        ok = t[earlier] < t[later]
        out[later[ok], step - 1] = earlier[ok]
    return out


class Sage(nn.Module):
    def __init__(self, inputs: int, hidden: int = 128, relations: int = len(RELATIONS)):
        super().__init__()
        self.own = nn.ModuleList([nn.Linear(inputs, hidden), nn.Linear(hidden, hidden)])
        self.other = nn.ModuleList(
            nn.ModuleList(nn.Linear(size, hidden, bias=False) for _ in range(relations))
            for size in (inputs, hidden)
        )
        self.norm = nn.ModuleList([nn.LayerNorm(hidden), nn.LayerNorm(hidden)])
        self.drop = nn.Dropout(0.2)
        self.out = nn.Sequential(nn.Linear(hidden * 2, 64), nn.ReLU(), nn.Linear(64, 1))

    def layer(self, i, own, neighbours, mask):
        """neighbours: [..., relations, K, size]; mask marks the real ones."""
        weight = mask.unsqueeze(-1).to(own.dtype)
        mean = (neighbours * weight).sum(-2) / weight.sum(-2).clamp(min=1)
        h = self.own[i](own) + sum(f(mean[..., r, :]) for r, f in enumerate(self.other[i]))
        return self.drop(torch.relu(self.norm[i](h)))

    def forward(self, x, table, rows):
        """x: all node features plus a final zero row, so index -1 reads as 'no neighbour'."""
        first = table[rows]  # [batch, relations, K]
        second = table[first]  # [batch, relations, K, relations, K]
        near = self.layer(0, x[first], x[second], second >= 0)
        me = self.layer(0, x[rows], x[first], first >= 0)
        top = self.layer(1, me, near, first >= 0)
        return self.out(torch.cat([me, top], -1)).squeeze(-1)


def scale(frame: pd.DataFrame, n_train: int) -> np.ndarray:
    """Squash long tails and standardise, using training rows only. Missing becomes zero."""
    x = frame.to_numpy(dtype="float32", copy=True)
    x = np.sign(x) * np.log1p(np.abs(x))
    mean, std = np.nanmean(x[:n_train], axis=0), np.nanstd(x[:n_train], axis=0)
    std[~(std > 1e-6)] = 1
    x = (x - np.nan_to_num(mean)) / std
    return np.clip(np.nan_to_num(x), -6, 6)


def predict(model, x, table, rows, batch: int = 4096) -> np.ndarray:
    model.eval()
    with torch.no_grad():
        parts = [
            model(x, table, rows[i : i + batch]).float().cpu() for i in range(0, len(rows), batch)
        ]
    return torch.sigmoid(torch.cat(parts)).numpy().astype("float64")


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--epochs", type=int, default=12)
    p.add_argument("--batch", type=int, default=1024)
    a = p.parse_args()
    torch.manual_seed(SEED)
    rng = np.random.default_rng(SEED)
    device = "mps" if torch.backends.mps.is_available() else "cpu"

    meta = load_meta()
    ids = np.concatenate([meta[s].index for s in SPLITS])
    t = np.concatenate([meta[s].TransactionDT for s in SPLITS])
    if (np.diff(t) < 0).any():
        raise RuntimeError("rows must be in time order")
    files = ("vesta_train", "vesta_validation", "vesta_test_unlabelled")
    union = " UNION ALL BY NAME ".join(
        f"SELECT * FROM '{PUBLIC}/{f}.parquet'" if "test" in f
        else f"SELECT * EXCLUDE (isFraud) FROM '{PUBLIC}/{f}.parquet'" for f in files
    )  # fmt: skip
    keys = duckdb.sql(KEYS.format(rows=f"({union})")).df().set_index("id").loc[ids]
    table = np.stack([past_neighbours(keys[r], t) for r in RELATIONS], axis=1)

    frame = pd.concat([features(s, "graph_no_v").loc[meta[s].index] for s in SPLITS])
    size = {s: len(meta[s]) for s in SPLITS}
    x = scale(frame, size["train"])
    zero = np.zeros((1, x.shape[1]), dtype="float32")
    x = torch.from_numpy(np.concatenate([x, zero])).to(device)
    empty = np.full((1, *table.shape[1:]), -1)
    table = torch.from_numpy(np.concatenate([table, empty])).to(device)

    y = meta["train"].isFraud.to_numpy()
    cut = int(len(y) * 0.85)  # the same early-stopping slice as the XGBoost models
    target = torch.from_numpy(y.astype("float32")).to(device)
    stop_rows = torch.arange(cut, len(y), device=device)
    model = Sage(x.shape[1]).to(device)
    optimiser = torch.optim.AdamW(model.parameters(), lr=2e-3, weight_decay=1e-3)
    schedule = torch.optim.lr_scheduler.CosineAnnealingLR(optimiser, a.epochs)
    loss_fn = nn.BCEWithLogitsLoss(pos_weight=torch.tensor(4.0, device=device))
    best, best_epoch, state = -1.0, 0, None
    for epoch in range(1, a.epochs + 1):
        model.train()
        order = torch.from_numpy(rng.permutation(cut)).to(device)
        for i in range(0, cut, a.batch):
            rows = order[i : i + a.batch]
            optimiser.zero_grad()
            loss_fn(model(x, table, rows), target[rows]).backward()
            optimiser.step()
        schedule.step()
        score = average_precision(y[cut:], predict(model, x, table, stop_rows))
        print(f"epoch {epoch} early-stopping AP {score:.4f}", flush=True)
        if score > best:
            best, best_epoch = score, epoch
            state = {k: v.detach().cpu().clone() for k, v in model.state_dict().items()}
    model.load_state_dict(state)
    torch.save(state, OUT / "model_gnn.pt")
    start = {"validation": size["train"], "test": size["train"] + size["validation"]}
    scores = {
        s: predict(model, x, table, torch.arange(b, b + size[s], device=device))
        for s, b in start.items()
    }
    linked = float((table[: len(ids)] >= 0).any(-1).any(-1).float().mean())
    extra = {"best_epoch": best_epoch, "nodes_with_a_past_neighbour": linked, "neighbours": K}
    save_result("gnn", scores, x.shape[1], extra, meta)


if __name__ == "__main__":
    main()
