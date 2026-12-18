.PHONY: test test-all canaries lint fmt

test:            ## fast tests (no subprocess suites)
	uv run pytest -m "not slow and not live"

test-all:        ## everything that needs no keys
	uv run pytest -m "not live"

canaries:        ## do the upstream bugs still reproduce on the pinned OpenMinion?
	uv run pytest -m canary

lint:
	uv run ruff check .

fmt:
	uv run ruff format .
