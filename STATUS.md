# Project status: Outlast

**Maintainer:** @martinvibes
**Current version:** v0.1.0 (2026-12-18)
**Status:** Active. Built and tested offline. Not yet run against a live provider.

## Current state

| Part | State | Evidence |
| --- | --- | --- |
| Outlast library: job store, workflows with checkpointed steps, worker, retry budgets and backoff, exactly-once effects, approvals that survive restarts | Built, tested | `make test`, [tests/unit](tests/unit), [tests/integration](tests/integration) |
| Two services over OpenMinion A2A: endpoint, outbox, deliverer, cancel, live view | Built, tested with real processes, kills and cut links | [tests/integration/test_crash.py](tests/integration/test_crash.py), [tests/integration/test_resilience.py](tests/integration/test_resilience.py) |
| Offline benchmark: 3,000 jobs, three seeds, four arms | Run once, published | [docs/results/chaos-offline.md](docs/results/chaos-offline.md) |
| `long_brief`: a five-turn agent measured three ways | Run offline on three seeds, published | [docs/results/long-brief-offline.md](docs/results/long-brief-offline.md) |
| Farmhand: office workflow, ledger, demo with a kill | Built, tested; the demo runs in CI | `make demo`, [tests/examples](tests/examples) |
| Findings about OpenMinion 0.1.27 | Eight reports and one evidence comment drafted, each with a reproduction and a canary | [WHAT_WE_LEARNED.md](WHAT_WE_LEARNED.md), [UPSTREAM.md](UPSTREAM.md) |
| Live runs: Cortensor Portal `oss-20b` and `gemma4`, Groq | **Not run.** Profiles, preflight and commands are ready | [docs/runbooks/live.md](docs/runbooks/live.md) |

Tests: more than 500, all offline. The fast set and the demo run on Linux in CI for every push; the slow set (real processes, SIGKILL, two services) runs with `make test-all`.

## Next steps

1. Run the live measurements once keys exist: preflight, 20 briefs per provider, reading accuracy on the 30 fixture messages. Publish them beside the offline results, labelled live.
2. File the upstream reports, U8 first.
3. A chat front end for Farmhand (Telegram), and the two services on two machines.
4. An owner assistant that answers questions from the ledger with read-only tools, once a tool-using turn costs fewer requests.

## Known issues and limits

- **No live numbers.** Every result here comes from a stand-in model that always answers well and fails each request independently. Real failures cluster and real replies can be wrong.
- **One worker process per job store.** A second worker on the same store refuses to start. Steps of different jobs run on a thread pool inside it.
- **A model turn can repeat once** if the process dies after the model answered and before the step was saved. Effects (`ctx.effect`) cannot: they commit with their receipt.
- **OpenMinion is pinned to 0.1.27.** The A2A Python module is not on OpenMinion's list of supported imports, so every use of it is in one file, [outlast/a2a_adapter.py](outlast/a2a_adapter.py). The start lock uses the private `Agent._ensure_runtime`; without it Outlast runs the whole turn under the lock.
- **Two processes that share one OpenMinion home** are covered by a file lock only when both use Outlast. Give each service its own home, as the examples do.
- **The OpenMinion home grows** by about 380 KB per agent turn (snapshots and telemetry). Outlast does not delete OpenMinion's files; the runbook has a cleanup command.
- **POSIX only.** File locks use `fcntl`; tested on macOS and Linux.
- **Farmhand reads with a stand-in in the demo.** The stand-in answers from the fixtures. How well a real model reads Pidgin reports is not known yet.
- **The demo shortens waits.** A failed turn is tried again after 0.3 to 2 seconds instead of 5 seconds to 5 minutes, and a job waiting for the owner is asked about every half second instead of every 10 minutes.
- Decisions made while building, each with what it costs if wrong, and the smaller points left open: [docs/decisions/m0-m3.md](docs/decisions/m0-m3.md).
