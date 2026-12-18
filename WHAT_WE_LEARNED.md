# What we learned building on OpenMinion 0.1.27

What worked, what broke, and what should improve, from building a durable-jobs layer (Outlast) and a farm-ledger agent (Farmhand) on the OpenMinion Python SDK and its A2A module, for a network where about half of all requests fail.

Every claim below names the test or script that shows it. All of them run offline:

```bash
make canaries                                   # the upstream findings, as tests (a few minutes)
uv run python docs/upstream/repro/<file>.py     # one finding at a time, as a script with printed evidence
```

A canary asserts that a finding still reproduces on the pinned `openminion==0.1.27`. When a release fixes one, its canary fails and says which workaround can go.

What has **not** been measured yet: anything against a live provider. No Groq or Cortensor Portal key was available while this was built, so every number here comes from OpenMinion itself running against a local stand-in model. The commands for the live runs are in [docs/runbooks/live.md](docs/runbooks/live.md).

## What worked

| Building block | What we did with it | What we saw | Evidence |
| --- | --- | --- | --- |
| `Agent`, typed output | Every model step of both examples; three of the turn types are typed (`output_type=` a pydantic model: `Plan`, `Check`, `ReportDraft`) | Works. JSON wrapped in prose or a code fence is still read; a reply fails validation only when the shape is really wrong | `test_trivial_typed_turn_offline`, `test_an_ordinary_report_is_read_twice_and_recorded_once` |
| Isolated configuration | One `OPENMINION_HOME` per provider, built by `openminion setup --no-chat` | Works, makes no provider request, can be run again on the same folder, and leaves the user's own configuration untouched | `test_the_users_own_openminion_home_is_untouched`, `test_the_key_is_not_written_into_the_home` |
| Offline provider | A real `Agent` against a local OpenAI-compatible stub through the `custom-openai-compatible` preset | Works. The whole test suite and the demo need no key | [outlast/testing/stub_model.py](outlast/testing/stub_model.py) |
| Error types | `ProviderError`, `TurnTimeoutError`, `AgentOutputValidationError` used to decide between "try again", "ask differently" and "give up" | Distinct and dependable enough to drive a retry policy | `test_real_errors_classify`, `test_provider_502_retries_then_done` |
| Turn timeout | `Agent.run(timeout_seconds=...)` | Ends a hung turn on time | `test_the_timeout_given_to_run_is_what_ends_a_slow_turn`, `test_a_turn_that_hangs_is_ended_and_tried_again` |
| Sessions | A new `session_id` per attempt; `session_id`, `run_id` and `thread_id` of each turn stored beside its step | Works; a failed turn leaves nothing behind for the next | `test_turn_ok_records_ids_and_event` |
| A2A direct calls | Outlast's submit, status and cancel are A2A `call`s with idempotency keys, over HTTP with a bearer token, between two processes | Held up. Replays are bound to sender and arguments (the fix of upstream #662 and #670). 3,000 jobs under kills, freezes and link cuts: none lost, none duplicated | [docs/results/chaos-offline.md](docs/results/chaos-offline.md) |
| Tools | A `@tool(min_scope="READ_ONLY")` function given to an `Agent` | Runs without a confirmation, and the agent's own tools replace OpenMinion's eight built-in ones on the wire. It is costly, see below | `test_a_turn_that_calls_one_read_only_tool_costs_eight_model_requests` |
| Cortensor Portal preset | `openminion setup --provider cortensor-portal` | Exists, sets a 480 s request timeout that suits the Portal's slow tail, and tells the user at setup that requests are not retried | `test_each_preset_keeps_its_own_request_timeout` |

## What broke

### 1. A2A background jobs lose work

Five ways, each reproduced offline with a script and a canary. Direct A2A calls do not have these problems; jobs do.

| | What happens | Reproduce | Canary |
| --- | --- | --- | --- |
| U1 | `job_start` with a key already used returns the old job, even with different arguments or from a different sender | `u1_job_key_reuse.py` | `test_b4_job_key_reuse_ignores_arguments_and_sender` |
| U2 | A running job gets no heartbeat. A second runtime on the same store marks it `STALE_JOB` after 300 s and its finished result is thrown away | `u2_no_heartbeat.py` | `test_b5_read_only_cli_fails_a_live_job_and_discards_its_result` |
| U3 | Read-only `a2actl` commands (`agents list`, `errors`, `trace`, `job status`) run that recovery, so looking at a system can kill its work | `u3_readonly_cli_recovery.py` | same |
| U4 | A job that failed once, or was killed, is final for its key. Retrying returns the failed job and never runs the work again | `u4_failed_job_key_is_final.py` | `test_b1_failed_job_is_permanent_for_its_key`, `test_b2_killed_job_is_never_resumed` |
| U5 | Jobs accepted but still queued when the process dies are never run after a restart: the job's input is not stored | `u5_queued_jobs_lost.py` | `test_b3_queued_jobs_lost_on_kill` |

What it costs, measured: used the plain way (start a job, retry under the same key), stock A2A jobs finished 55.5 % of 3,000 pieces of work under simulated kills, freezes and link cuts; 92 ended wrong and 1,212 failed ([docs/results/chaos-offline.md](docs/results/chaos-offline.md), a simulation). A careful hand-built layer on top of stock jobs did finish all of it, so this is fixable above the SDK, and that is what Outlast is.

What we did: Outlast keeps its own job store and uses A2A only as transport. Submit, status and cancel are direct calls; an A2A job is used only for an optional live view, with a heartbeat thread to keep it from being marked stale.

### 2. On the Cortensor Portal preset the SDK does not retry, and a multi-turn agent pays for it

OpenMinion sends a failed or timed-out request again, up to nine sends in one turn, under the generic OpenAI-compatible and Groq presets. Under the `cortensor-portal` preset it sends it once: `max_retries = 0`, with the reason code `cortensor_portal_no_idempotency` in its source (`modules/llm/providers/bridge.py`, `modules/llm/providers/behavior/constants.py`). That is a deliberate and defensible choice, and `openminion setup` says so.

The consequence is not stated anywhere. Cortensor's public Portal statistics for the week to 2026-12-17 show 54.0 % of 3,076 requests failing. A turn's answer request is sent once, so a five-turn agent written as five `Agent.run` calls finishes about one run in eight on those hourly figures (12.7 %, arithmetic). Measured offline, with a stand-in model failing requests at those hourly rates: the plain script finished 11 of 120 briefs (9.2 %); the same script restarted from the top after each failure finished 113 of 120 and sent 13,576 requests; the same five turns as an Outlast job finished 120 of 120 with 1,790 requests, and no turn needed more than 9 tries. Behind the generic preset, where the SDK's own retries are on, the plain script finished 40 of 40.

Evidence: `test_requests_on_the_wire_when_every_request_is_refused` and `test_requests_on_the_wire_when_every_request_times_out` (nine sends against one), [docs/results/long-brief-offline.md](docs/results/long-brief-offline.md).

What we did: each turn is a checkpointed step of an Outlast job. A failed turn is tried again after a backoff, under a budget; turns that already answered are not run again.

### 3. Agents that start at the same moment break each other, and every agent start leaves two database copies

An agent builds its runtime at its first `run`. That build runs OpenMinion's storage migrations for two of its databases: a full snapshot of each, then Alembic, with no lock (`modules/storage/migrations/runner.py`, the same on `dev`).

- **Together.** When two agents first run at the same time in one process, some runs fail with `RuntimeError: Alembic upgrade failed for module 'policy': 'config'`, one module's migration can land in the other module's database, a home can be left unusable (`DbIdentityError: application_id mismatch` for every later agent, seen once), and the process can be killed by SIGBUS inside SQLite. A thread pool that runs one agent per job is enough. Our own demo's office process died this way in 5 of 85 runs before we knew why. Reproduce, offline, in about a minute: `uv run python docs/upstream/repro/u8_concurrent_agent_start.py`. In its recorded run 95 of 320 agent runs failed and one of four processes was killed. Not reported upstream before; our draft is U8.
- **Alone.** Every agent's first run leaves a copy of `policy.db` and of `authored_tools/store.sqlite` in `.bak` folders, 139,264 bytes together, and nothing removes them. This one is already upstream as #1125. Our three offline measurement runs made 2,847, 3,548 and 4,366 turn attempts and left 396, 494 and 608 MB of snapshots. The whole OpenMinion home grew to 1.08, 1.34 and 1.64 GB, with `telemetry/telemetry.db` the largest file (458 MB in the first).

What we did: Outlast builds one agent runtime at a time (`outlast.agent_turn.starting()`: a lock inside the process, a file lock in the OpenMinion home between processes) and then runs the turn outside the lock, so model calls still overlap. Three threads making 120 turns: 8 failed before, none after. The demo then ran 100 times in a row without a failure. Outlast does not delete the snapshots, because they are OpenMinion's files; [the runbook](docs/runbooks/live.md) has the command.

Evidence: `test_u8_agents_first_running_at_the_same_moment_break_each_other`, `test_u8_every_agents_first_run_leaves_two_database_snapshots`, `test_turns_started_from_three_threads_at_once_all_answer`, `test_the_runtime_is_built_alone_and_the_turn_itself_is_not_held_back`, [docs/upstream/U8-concurrent-agent-start.md](docs/upstream/U8-concurrent-agent-start.md).

### 4. One turn is several model requests, and one tool call makes it eight

Counted on the wire with a relay, lean settings in brackets:

| Turn | Model requests |
| --- | ---: |
| answer in plain text | 3 (2) |
| answer through OpenMinion's `respond` call | 2 (1) |
| answer after one call to a READ_ONLY tool | 8 |

The extra requests are OpenMinion's own: fact extraction for messages of 8 characters or more, a freshness classifier when the answer does not come through `respond`, and after a tool call two more answer requests, a finalization status, a satisfaction verdict and a final-answer request. Fact extraction can be switched off (`brain.auto_fact_extraction.enabled = false`, our "lean" profile). We found no switch for the freshness classifier. Only the answer request decides whether a turn fails: a refused classifier request does not.

On a provider where half the requests fail and none is retried, request count is success probability. A tool-using turn would almost never finish, so Farmhand's two readers have no tools, and what a reader would have looked up (pens, usual prices, known customers) is checked by code after the reading.

Evidence: `test_requests_per_turn_default_against_lean`, `test_a_refused_classifier_request_does_not_fail_the_turn`, `test_a_turn_that_calls_one_read_only_tool_costs_eight_model_requests`, [docs/upstream/issue-777-evidence.md](docs/upstream/issue-777-evidence.md) (upstream issue #777 already tracks requests per turn).

### 5. `output_type` does not send its schema to the model

`Agent(output_type=Model)` validates the reply against the model but never shows the model the schema, so the instructions must describe the shape by hand, and a model can keep returning a shape that fails. Already reported upstream as #853.

Evidence: `test_output_type_schema_is_never_sent_to_the_model`. What we did: the shape is written into the instructions; from the third validation failure of a step, an untyped agent is asked and a lenient reader reads its reply (`test_third_validation_failure_uses_fallback`).

### 6. Smaller things

- `runtime.brain_turn_timeout_seconds` in the configuration did not end a slow turn in our test; the `timeout_seconds` argument of `Agent.run` did (`test_the_timeout_given_to_run_is_what_ends_a_slow_turn`).
- A plain reply's text starts with the speaker prefix `openminion: `, which an application has to strip (`test_a_plain_answer_comes_back_with_a_speaker_prefix`).
- A2A has no read-only message type. Reading another agent's state is a `call` with a fresh idempotency key, each read leaves a stored row, and the rows are never pruned. Outlast replaces the A2A state file at start when it is larger than 64 MiB (`u6_reads_leave_rows.py`).
- The A2A Python module is not on OpenMinion's list of supported imports. Outlast keeps every use of it in one file, [outlast/a2a_adapter.py](outlast/a2a_adapter.py).

## What should improve

For OpenMinion:

1. **A2A jobs**, in this order: bind job replays to sender and arguments as #670 did for calls (U1); heartbeat a running job (U2); run stale-job recovery only in `serve`, never in a read-only command (U3); say in the docs what a failed key means and whether a retry may run the work again (U4); store the job's input so that queued jobs survive a restart (U5); add a read-only message type (U6). Drafts with reproductions are in [docs/upstream/](docs/upstream), listed in [UPSTREAM.md](UPSTREAM.md). None has been filed yet.
2. **Say what the Portal preset means for multi-turn agents**, next to where it says retries are off: at a 50 % request failure rate, five turns in a row finish about one time in eight, and the retrying has to be done by the application.
3. **A retry that does not repeat a turn.** The SDK cannot safely resend a Portal request, and the application can only repeat the whole turn. A per-turn checkpoint in the SDK, or a way to resume a turn from its last completed request, would close that gap for everyone.
4. **Fewer requests per turn, and a way to see and set them.** A documented switch for the freshness classifier, and the cost of a tool call (eight requests) in the docs. Sending the `output_type` schema to the model (#853) would also remove a class of validation retries.
5. **One place for the turn timeout**, or a note that the configuration value does not bound `Agent.run`.
6. **Storage at agent start.** A lock around the migrations so that two agents can start together (U8); no snapshot when the schema is already at head (#1125); and a size limit or a pruning command for `telemetry.db` and the `.bak` folders, which here grew by about 380 KB per agent turn.

For the Cortensor Portal:

7. **Idempotency keys on the Portal API.** The SDK's stated reason for not retrying is that the Portal has none. With them, the SDK's ordinary retries could be turned on, and the offline run behind the generic preset shows what that would be worth: every five-turn script finished ([docs/results/long-brief-offline.md](docs/results/long-brief-offline.md)).
8. **Failure causes in the public statistics.** The summary says how many requests failed in an hour, not why. A builder choosing a backoff needs to know whether a failure is a refusal that clears in seconds or an outage that lasts an hour.

## Building blocks, one by one

| Building block | Exercised | Where | Not exercised, and why |
| --- | --- | --- | --- |
| Agent execution | Yes | every model step of both examples; three threads at once in `tests/integration/test_agent_start.py` | |
| Models | Offline stand-in under two presets | [examples/long_brief/profiles.py](examples/long_brief/profiles.py) | Portal `oss-20b`, Portal `gemma4` and Groq: profiles and commands are ready, no key yet |
| Typed output | Yes | `Plan`, `Check`, `ReportDraft` | |
| Sessions | Yes | one per attempt, ids stored per step | Long-lived sessions per person |
| Tools | Measured, then left out on purpose | `tests/integration/test_stub_tools.py` | Not used in a workflow: eight requests per tool-using turn |
| Permissions | A READ_ONLY tool needs no confirmation | same test | `approval_callback` on a write tool. Owner approval in Farmhand is Outlast's own, because it must wait for hours and survive a restart |
| Delegation | A2A between two processes | [outlast/a2a_adapter.py](outlast/a2a_adapter.py), the demo | `subagent()`, handoffs |
| Diagnostics | `result.metadata` request counts checked against the wire | `test_requests_per_turn_depend_on_how_the_model_replies` | A2A audit trace |
| Configuration and CLI | `openminion setup` presets, per-provider homes, `a2actl` | profiles, canaries | |
| Storage (the OpenMinion home) | Measured | [docs/upstream/U8-concurrent-agent-start.md](docs/upstream/U8-concurrent-agent-start.md), the homes of the offline runs | PostgreSQL storage |
| Memory, skills, scheduling | No | | Out of scope for this build. OpenMinion's automatic fact extraction is switched off in the lean profile |

## Mistakes of ours worth knowing

- The first full benchmark ran at 600 times real time. OpenMinion's stale-job limit is counted in real seconds, so the stock arms were given twice their real allowance and looked slower than they are. The published run uses 300 times, which makes the limit the shipped 300 seconds.
- An early version of the benchmark compared Outlast only with the plain use of stock jobs. That flattered Outlast. The published one adds a careful hand-built layer on stock jobs, which matches Outlast on correctness; against it, Outlast's measured edge is 20 % fewer model requests and a 38 % shorter 95th-percentile time to record.
- The demo's office ran two agents at once from its first version, and it passed every time we ran it. The first CI run on Linux stalled, with a dead office process and no traceback. The demo now starts the office with fault tracebacks on and says what each part was doing when a wait gives up; that is how finding 3 was found.
- We first assumed every request of a turn had to succeed for the turn to succeed, and predicted that almost no five-turn script would finish. Measuring showed that only the answer request decides, which is where "one in eight" comes from.
