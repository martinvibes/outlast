# OpenMinion building blocks tested

Outlast and its two example agents are built on `openminion==0.1.27` (pinned in [pyproject.toml](pyproject.toml)). This page lists every OpenMinion building block the build touched: how it was exercised, what we saw, and the bug or rough edge it showed. Each row names the test or script that shows it. The account of what broke, with what should improve, is [WHAT_WE_LEARNED.md](WHAT_WE_LEARNED.md); how one piece of work passes through the SDK is [SDK_WORKFLOW.md](SDK_WORKFLOW.md).

Everything here was run offline: OpenMinion itself, against a local stand-in model. Nothing has been run against a live provider yet, because no key was available while this was built. That is the first line of "Not exercised" below.

```bash
make canaries                                   # every finding below that is a bug, as a test (a few minutes)
uv run python docs/upstream/repro/<file>.py     # one finding at a time, with printed evidence
```

## Exercised

| Building block | How it was exercised | What we saw | Bug or rough edge | Evidence |
| --- | --- | --- | --- | --- |
| `Agent`, `Agent.run`, `APIRuntime`, `Agent(runtime=...)` | Every model step of both examples; 120 turns from three threads at once, each on a runtime Outlast built with `APIRuntime.from_config_path` and passed in | Works for one agent at a time. An agent given a runtime uses it and leaves closing it to the caller | **New (U8):** agents whose first runs overlap in one process break each other: failed runs, a home left unusable (once), the process killed by SIGBUS. Every agent's first run also leaves two database snapshots that nothing removes (upstream #1125) | `test_trivial_typed_turn_offline`, `test_turns_started_from_three_threads_at_once_all_answer`, `test_u8_agents_first_running_at_the_same_moment_break_each_other`, `test_u8_every_agents_first_run_leaves_two_database_snapshots` |
| Typed output (`output_type=`) | Three typed turns: `Plan` and `Check` in the research brief, `ReportDraft` in Farmhand | Works. JSON wrapped in prose or a code fence is still read | The schema is never sent to the model (upstream #853), so the shape has to be written into the instructions by hand | `test_output_type_schema_is_never_sent_to_the_model`, `test_third_validation_failure_uses_fallback` |
| Turn timeout | `Agent.run(timeout_seconds=...)` on every turn | Ends a hung turn on time | `runtime.brain_turn_timeout_seconds` in the configuration did not end a slow turn | `test_the_timeout_given_to_run_is_what_ends_a_slow_turn`, `test_a_turn_that_hangs_is_ended_and_tried_again` |
| Error types | `ProviderError`, `TurnTimeoutError`, `AgentOutputValidationError` decide between "try again", "ask differently" and "give up" | Distinct and dependable enough to drive a retry policy | None | `test_real_errors_classify`, `test_provider_502_retries_then_done` |
| Sessions | A new `session_id` for every attempt; `session_id`, `run_id` and `thread_id` stored beside each step | Works. A failed turn leaves nothing behind for the next | None | `test_turn_ok_records_ids_and_event` |
| Tools and permissions | A `@tool(min_scope="READ_ONLY")` function given to an `Agent` | Runs without a confirmation; the agent's own tools replace OpenMinion's eight built-in ones on the wire | One tool call makes the turn eight model requests | `test_a_turn_that_calls_one_read_only_tool_costs_eight_model_requests` |
| Diagnostics (`result.metadata`) | Request counts in the result checked against requests counted on the wire | A plain answer is three model requests, an answer through `respond` two; with fact extraction off, two and one | No switch found for the freshness classifier (upstream #777 tracks requests per turn) | `test_requests_per_turn_depend_on_how_the_model_replies`, `test_requests_per_turn_default_against_lean`, `test_a_refused_classifier_request_does_not_fail_the_turn` |
| Provider presets and retries | `openminion setup --provider` with `cortensor-portal`, `groq` and `custom-openai-compatible`; every request refused, then every request timing out | Generic and Groq presets send a failed request up to nine times in a turn. The Portal preset sends it once, on purpose, and says so at setup | We did not find what that means for an agent of several turns in the preset's notes or the documentation we read: at the Portal's published hourly failure rates, a script of five turns finished 11 times in 120 offline (about one in eight by arithmetic over the whole week) | `test_requests_on_the_wire_when_every_request_is_refused`, `test_requests_on_the_wire_when_every_request_times_out`, `test_each_preset_keeps_its_own_request_timeout`, [docs/results/long-brief-offline.md](docs/results/long-brief-offline.md) |
| Configuration | One `OPENMINION_HOME` per provider, built by `openminion setup --no-chat` | Works, makes no provider request, can be run again on the same folder and leaves the user's own configuration alone. Setup and a turn that answers do not write the key into the home | A turn that fails can: a provider's error text is stored as it came. When a stand-in provider repeated the key in a 401, the key was in the `ProviderError` message and in `state/openminion.db` and `state/brain/sessions.db` in the home (same under the Portal and Groq presets; what the real providers put in a 401 is not known to us) | `test_the_users_own_openminion_home_is_untouched`, `test_the_key_is_not_written_into_the_home`, `test_the_key_stays_out_of_outlasts_files_and_openminion_keeps_it_in_its_own` |
| Offline provider | A real `Agent` against a local OpenAI-compatible stub, through the `custom-openai-compatible` preset | Works. The whole test suite and the demo need no key | None | [outlast/testing/stub_model.py](outlast/testing/stub_model.py) |
| A2A direct calls | Outlast's submit, status and cancel: `call`s with idempotency keys over HTTP with a bearer token, between two processes | Held up. 3,000 jobs under simulated kills, freezes and link cuts: none lost, none duplicated | **New (U6):** there is no read-only message type, so every read is a call with a fresh key and leaves a stored row that is never pruned | [docs/results/chaos-offline.md](docs/results/chaos-offline.md), `test_u6_every_read_leaves_a_stored_row_that_nothing_removes` |
| A2A background jobs | Started, killed, restarted, retried under the same key, and watched from a second runtime on the same store | Lose work in five ways | **New (U1, U2, U4, U5):** a reused key returns the old job whatever the arguments or sender; a running job gets no heartbeat; a failed or killed job is final for its key; queued jobs are lost on restart. The fifth way is the next row | `test_b1_failed_job_is_permanent_for_its_key`, `test_b2_killed_job_is_never_resumed`, `test_b3_queued_jobs_lost_on_kill`, `test_b4_job_key_reuse_ignores_arguments_and_sender` |
| `a2actl` | `a2actl agents list` on a store another process is working on | The command exits 0 | **New (U3):** its read-only commands run stale-job recovery and can fail another process's running job | `test_b5_read_only_cli_fails_a_live_job_and_discards_its_result` |
| Storage (the OpenMinion home) | Measured over three offline runs of 2,847, 3,548 and 4,366 turn attempts | Grew to 1.08, 1.34 and 1.64 GB, about 380 KB per turn: snapshots in `.bak` folders and `telemetry/telemetry.db` | Nothing prunes either | [docs/results/long-brief-offline/home-sizes.json](docs/results/long-brief-offline/home-sizes.json) |
| Reply text | Plain (untyped) replies in the research brief and the quickstart | Works | The text starts with the speaker prefix `openminion: `, which the application has to strip | `test_a_plain_answer_comes_back_with_a_speaker_prefix` |

"New" marks a finding we could not find reported upstream on 2026-12-18. The drafts and their reproductions are listed in [UPSTREAM.md](UPSTREAM.md). None has been filed yet.

## What we changed because of them

| Finding | What Outlast does about it |
| --- | --- |
| Agents starting together break each other (U8) | Builds one OpenMinion runtime at a time with the public `APIRuntime`, hands it to the agent, and runs the turn outside the lock ([outlast/agent_turn.py](outlast/agent_turn.py)). Three threads making 120 real turns all answer; the same pattern without the lock is the reproduction, where 95 of 320 runs failed |
| A provider's error text can carry the key | Removes the value of every environment variable named like a secret from an error text before storing it ([outlast/redact.py](outlast/redact.py)). OpenMinion's own files are not touched |
| A2A jobs lose work (U1 to U5) | Keeps its own job store and uses A2A only as transport: submit, status and cancel are direct calls ([outlast/a2a_adapter.py](outlast/a2a_adapter.py)) |
| No retries on the Portal preset | Each turn is a checkpointed step, tried again after a backoff under a budget. Turns that already answered are not run again |
| The schema is not sent to the model (#853) | The shape is written into the instructions; from the third validation failure of a step an untyped agent is asked and a lenient reader reads its reply |
| Eight requests for one tool call | Farmhand's two readers have no tools. What a reader would have looked up is checked by code after the reading |
| Reads leave rows that are never pruned (U6) | The A2A state file is replaced at start when it is larger than 64 MiB |

## Not exercised

| Building block | Why not |
| --- | --- |
| Live models: Cortensor Portal `oss-20b` and `gemma4`, Groq | No key was available. The profiles and the commands are ready ([docs/runbooks/live.md](docs/runbooks/live.md)); they stop with a message naming the missing variable |
| `subagent()` and handoffs | Delegation here is A2A between two processes |
| `approval_callback` on a write tool | The owner's approval in Farmhand is Outlast's own, because it has to wait for hours and survive a restart |
| Long-lived sessions per person | Every attempt gets a new session, so that a failed turn cannot colour the next |
| Memory, skills, scheduling | Out of scope. OpenMinion's automatic fact extraction is switched off in the lean profile |
| PostgreSQL storage, the A2A audit trace | Not needed by either example |
