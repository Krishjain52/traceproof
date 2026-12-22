.PHONY: setup test seal-ibm seal-vesta draw-cases score-vesta score-detector score-agent
setup:
	uv sync
test:
	uv run pytest -q
# Run by a human in a separate terminal, once per dataset.
seal-ibm:
	uv run python -m traceproof.data.seal ibm
seal-vesta:
	uv run python -m traceproof.data.seal vesta
# After the freeze, also run by a human.
draw-cases:
	uv run python -m traceproof.eval.draw_test
score-vesta score-detector score-agent: score-%:
	uv run python -m traceproof.eval.score_test $*
