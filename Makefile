.PHONY: test test-all canaries chaos chaos-smoke lint fmt

test:            ## fast tests (no subprocess suites)
	uv run pytest -m "not slow and not live"

test-all:        ## everything that needs no keys
	uv run pytest -m "not live"

canaries:        ## do the upstream bugs still reproduce on the pinned OpenMinion?
	uv run pytest -m canary

chaos:           ## the benchmark: 1,000 jobs x 3 seeds x 4 arms over a replayed week, on a simulated clock (offline, about 50 min)
	uv run python -m outlast.chaos --jobs 1000 --seeds 1,2,3 --steps 3 --provider replay --clock-speed 600 --parallel 4

chaos-smoke:     ## the same, small: 40 jobs, one seed (offline, about a minute)
	uv run python -m outlast.chaos --jobs 40 --seeds 1 --hours 2 --settle-hours 2 --provider fixed:0.5 --parallel 4

lint:
	uv run ruff check .

fmt:
	uv run ruff format .
