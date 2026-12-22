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
