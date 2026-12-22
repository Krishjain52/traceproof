.PHONY: setup test demo train seal-ibm seal-vesta draw-cases score-vesta score-detector score-agent rescore site
setup:
	uv sync
demo:
	uv run python -m traceproof.demo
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
site:
	uv run python -m traceproof.eval.export_site
	cd web && npm ci && npm run build
train:
	uv run python -m traceproof.models.ibm_detector
	uv run python -m traceproof.models.vesta prepare
	for v in rules logistic tabular tabular_no_v graph graph_no_v; do uv run python -m traceproof.models.vesta train $$v || exit 1; done
	uv run python -m traceproof.models.gnn
# Independent scorer, written without seeing ours. The test run needs the sealed labels.
rescore:
	uv run python scripts/rescore.py --split test
	uv run python scripts/compare_rescore.py test results/rescore_test.json
