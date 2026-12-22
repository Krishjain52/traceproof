# Decisions

**Time split.** 60% train, 15% validation, 25% test, by timestamp. Rows sharing a timestamp stay
in the same split.

**IBM tail cut by volume, not by label.** Trailing days with under 10% of the median daily volume
are removed. The rule never looks at labels, so it reveals nothing about the test period.

**Patterns that cross a split boundary are dropped as cases.** A laundering pattern belongs to a
split only if all its transactions fall inside it. The transactions themselves stay in the data.

**IBM transaction ids follow time, then a content hash.** Raw file order could hint at the label,
so it is not used. The IBM data is synthetic.

**Test answers are kept outside the repo.** A human runs the sealing script. This is a procedural
safeguard on one computer, not proof against cheating.

**The checker shares no query code with the agent.** It recalculates claims from the base table,
and a test fails if it ever imports the agent package. It shows that facts are correct, not that
the conclusion is right.

**Agent test cases come from one alert queue.** Choosing innocent cases because the detector
scored them highly would make the detector fail half the test by design. Both classes are drawn
from the same alerts, and an "always escalate" baseline is reported.

**Path search is a bounded beam search.** Tracing follows at most 4 hops, moves only forward in
time, and keeps the largest payments relative to the typical payment in the same currency. It can
miss a path, so "no cycle found" is never treated as proof that there is none.

**The IBM alert detector scores whole account-days.** Days that contain a split boundary
(6 and 8 September) are left out of every split. ACH payments are its strongest signal, which is
probably an artefact of how the synthetic data was generated, not a fact about real banks.

**Graph features did not help on the Vesta data.** On validation they changed average precision by
-0.003 (95% interval -0.009 to 0.004). The table-only XGBoost is the headline model.

**The graph network lost to XGBoost, and blending did not help.** Validation average precision was
0.515 against 0.613. Mixing the network in at 10%, 20% or 30% made the result worse, so no blend is
used. The network was not tuned further.

**The agent's first version did worse than the detector alone.** It treated unbalanced money flows as
suspicious, although the data covers only a few days. All validation versions, including the bad one,
are kept in `results/agent_validation.json`.

**The agent model was changed for quota, not for score.** Gemini 3.1 Flash-Lite had enough free daily
requests for 60 cases. Gemini 3.5 Flash-Lite did not.

**An independent leakage audit found three problems, fixed before the freeze.** (1) Test cases were
drawn with a fixed seed, so the labels could be rebuilt from project files. The seed is now random and
sealed. (2) Tracing ranked payments using a median that included later dates. It now stops at the
alert time, and a test covers it. (3) The checker revealed whether a future transaction id existed.

**Known limits the audit raised.** The IBM data is public, so the language model may have seen it. In
real use fraud labels arrive weeks late, but here training uses labels right up to the split.

**Independent rescoring first failed our check, then was explained.** On test, 82 of 119 numbers were
identical and the largest difference was 0.0009, above the 0.0005 limit we had guessed in advance.
The two scorers place a cutoff at different points between the same two validation scores, so ours
flags 1 to 6 more of the 147,635 payments at 15 cutoffs. The guessed limit was replaced by an exact
rule: every difference must come from those particular rows. All 37 differences pass it, and altered
numbers fail it. Average precision matched exactly. Neither set of published numbers was changed.

**The agent lost the final test, and nothing was changed afterwards.** The small validation runs had
looked level with the detector. With 12 to 14 cases each they were too small to rely on, which the
60-case test showed. The system stays as frozen, and the result is published as the main finding.

**Blind judging exposed a gap in the checker.** It removes unsupported numbers and accounts, but not
opinions. A next version should reject any sentence that no checked claim supports.
