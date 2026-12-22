.PHONY: setup test seal
setup:
	uv sync
test:
	uv run pytest -q
# Run by a human in a separate terminal, once.
seal:
	uv run python -m traceproof.data.seal
