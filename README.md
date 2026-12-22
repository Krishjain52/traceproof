# TraceProof

TraceProof takes a flagged account, follows its money through the transaction graph, and drafts a
case note for a human analyst. Separate code recalculates every factual claim before it reaches the
note. The project also tests, on cases held back for the purpose, whether the AI agent decides
better than the fraud detector alone.

<!-- results -->
## Results

### Fraud detection (real, anonymised card payments)

On 147,635 later transactions, the chosen model caught **51.7% of fraud at 39.8% precision** while flagging 4.5% of payments. The fraud rate is 3.5%.

| Model | Average precision | 95% interval | Fraud caught | Precision |
|---|---|---|---|---|
| Simple rules | 0.042 | 0.039 to 0.046 | 6.1% | 3.5% |
| Logistic regression | 0.258 | 0.233 to 0.286 | 34.2% | 26.3% |
| Graph neural network | 0.388 | 0.359 to 0.418 | 47.1% | 34.4% |
| XGBoost, graph features, no `V` columns | 0.468 | 0.439 to 0.496 | 51.5% | 39.0% |
| XGBoost, table features, no `V` columns | 0.471 | 0.443 to 0.498 | 51.6% | 39.4% |
| XGBoost, graph features | 0.479 | 0.450 to 0.508 | 51.4% | 39.8% |
| **XGBoost, table features** (chosen on validation) | 0.483 | 0.454 to 0.513 | 51.7% | 39.8% |

Graph features did not measurably help: they changed average precision by -0.004 (95% interval -0.011 to +0.002). The graph network lost to XGBoost.

A second scorer, written without seeing the first, checked 119 numbers. 82 were identical. The rest differ by at most 0.0009, because the two place a cutoff slightly differently between the same two scores.

### Checker (synthetic data)

It caught 1,172 of 1,172 deliberately corrupted claims and wrongly rejected 0 of 461 correct ones.
<!-- /results -->

## How it works

1. **Detect.** A model scores account activity and raises alerts.
2. **Investigate.** An LLM agent uses nine read-only graph tools. It has at most ten tool calls and
   must test an innocent explanation.
3. **Claim.** It submits typed facts, such as `SUM_IN`, `PATH_EXISTS` or `CYCLE_EXISTS`.
4. **Check.** Plain code recalculates each claim from the base table. It shares no query code with
   the agent, and a test enforces that. The agent gets one chance to fix a rejected claim. If any
   claim still fails, the case goes to a human.
5. **Decide.** A person decides. The agent cannot change a score, close a case or block an account.

The checker shows that the facts are right. It does not show that the conclusion is right.

## Data

| Dataset | Used for | Kind |
|---|---|---|
| [Vesta / IEEE-CIS](https://www.kaggle.com/competitions/ieee-fraud-detection) | Fraud detection | Real, anonymised card payments |
| [IBM AMLworld, HI-Small](https://github.com/IBM/AML-Data) | Investigations | **Synthetic** bank transfers |

No Vesta row is stored or shown in this repo, only totals. The IBM data is licensed under
CDLA-Sharing-1.0.

## How the test is kept honest

- Data is split by time. A test changes future rows and confirms that past features do not move.
- Test labels are moved outside the repo before any modelling. A person runs that step and the
  scoring. This is a safeguard on one computer, not proof against cheating.
- [The protocol](docs/PROTOCOL.md) was frozen at tag `freeze-v1` before the test.
- Every scoring run is logged in `results/ledger.jsonl`, with hashes of the predictions.
- Decisions and their reasons are in [docs/DECISIONS.md](docs/DECISIONS.md).

## Run it

You need Python 3.11 and [uv](https://docs.astral.sh/uv/).

```
uv sync
make demo    # investigates a small made-up example, no key or download needed
make test
```

To rebuild everything, download both datasets into `data/raw`, put a Gemini key in `.env` (see
`.env.example`), then run the `seal`, `train` and `score` targets in the `Makefile`.

## Limits

- Agent results come from synthetic data and may not carry over to a real bank.
- The Vesta data has no customer id. "Customer" means a guess built from card and address fields.
- Vesta built the `V` columns, and their method can't be fully checked, so results without them are
  reported too.
- Money tracing is a bounded search and can miss a path.
- No working analyst has tested this, so it makes no claim about time saved.
