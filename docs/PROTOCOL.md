# Test protocol

Written before any test result was seen, and frozen at the git tag `freeze-v1`. The chosen
numbers are in `results/frozen.json`.

## Fraud models: Vesta data (real, anonymised)

- **Split:** 60% train, 15% validation, 25% test, by time. Tuning and thresholds use train and
  validation only.
- **Primary metric:** average precision.
- **Headline:** recall and precision at the threshold that flags 5% of validation transactions.
  The flag rate on test is reported too, because it can drift.
- **Also reported:** 1%, 2% and 10% budgets, recall by money value, seen and unseen proxy
  customers, results by week, and calibration.
- **Intervals:** 95%, from resampling whole days.
- **Headline model:** the variant with the best validation average precision, named in
  `results/frozen.json`.
- **What each part adds:** paired differences in average precision for graph features, the `V`
  columns and the graph network, resampling the same days for both models.
- All model variants are scored, including the ones that lose.

## Investigation agent: IBM AMLworld data (synthetic)

- **Queue:** account-days on 9 and 10 September scoring above the alert threshold, one alert per
  account.
- **Agent model:** Gemini 3.1 Flash-Lite through the free API, temperature 0, fixed seed. The
  provider can change a hosted model, so the reported version is stored with every reply.
- **Cases:** 60 from that one queue, 30 laundering and 30 innocent. This is balanced on purpose
  and is not the real-world rate.
- **Label:** laundering means the account took part in a labelled laundering transaction that day.
- **Conditions:** always escalate; A, the detector with a cutoff chosen on validation alerts;
  B, a one-shot model given the account's own transactions; D, the full system. D's answer before
  the checker is reported as well.
- **Correct:** `escalate` for laundering, `likely_legitimate` for innocent.
- **Abstention:** `needs_human` lowers coverage. It counts as not correct in the overall rate.
  Coverage and accuracy are always shown together.
- **Main comparison:** D against A, by cases helped and hurt among those both decide, with an
  exact McNemar test. 60 cases can only show a large difference.
- **Also reported:** unsupported claims before and after the checker, evidence recall, tokens,
  time and tool calls.
- **Exclusions:** none. A failed run is retried from the cache. If it still fails, it counts as
  `needs_human`.

## Rules

- A person draws the cases and runs the scoring. The labels stay outside the repo.
- Each part is scored once. A rerun needs a written reason, and both results are published.
- Nothing is tuned on test results.
- Code, models, predictions and this file are hashed in `results/frozen.json`. Drawing, running and
  scoring all stop if any of them has changed.
