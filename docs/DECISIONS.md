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
