.PHONY: setup test seal-ibm seal-vesta
setup:
	uv sync
test:
	uv run pytest -q
# Run by a human in a separate terminal, once per dataset.
seal-ibm:
	uv run python -m traceproof.data.seal ibm
seal-vesta:
	uv run python -m traceproof.data.seal vesta
