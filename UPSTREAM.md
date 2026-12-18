# Upstream reports for openminion/openminion

Nothing has been filed yet. Every row below is a draft on disk; no issue, PR or comment has been posted.

All drafts were reproduced on openminion 0.1.27 (PyPI wheel, Python 3.12.16, macOS 26.2 arm64). For U1 to U7 the source files involved are byte-identical on `dev` at `fb0095b2`; the #777 measurement was made on the wheel only. Drafts are in `docs/upstream/`, repro scripts in `docs/upstream/repro/`. Run a repro from the project root with `uv run python docs/upstream/repro/<file>`.

| Id | Title | Type | Draft | Repro | Canary | Status |
| --- | --- | --- | --- | --- | --- | --- |
| U1 | a2a: `job_start` returns the existing task when an idempotency key is reused with different params or a different `from_agent` | bug | `U1-job-start-key-reuse.md` | `u1_job_key_reuse.py` | `test_b4_job_key_reuse_ignores_arguments_and_sender` | drafted, not filed |
| U2 | a2a: a running job gets no heartbeat, so a second runtime on the same store fails it as `STALE_JOB` and its result is discarded | bug | `U2-running-job-no-heartbeat.md` | `u2_no_heartbeat.py` | `test_b5_read_only_cli_fails_a_live_job_and_discards_its_result` | drafted, not filed |
| U3 | a2actl: read-only commands (`agents list`, `errors`, `trace`, `job status`) run stale-job recovery and fail another process's running job | bug | `U3-readonly-cli-runs-recovery.md` | `u3_readonly_cli_recovery.py` | `test_b5_read_only_cli_fails_a_live_job_and_discards_its_result` | drafted, not filed |
| U4 | a2a: a failed job is final for its idempotency key (handler error, or `STALE_JOB` after a crash); is that intended, and can the docs say so? | question | `U4-failed-job-key-is-final.md` | `u4_failed_job_key_is_final.py` | `test_b1_failed_job_is_permanent_for_its_key`, `test_b2_killed_job_is_never_resumed` | drafted, not filed |
| U5 | a2a: jobs accepted by `job_start` but still queued when the process dies are never run after a restart (the envelope is not persisted) | enhancement | `U5-queued-jobs-lost-on-restart.md` | `u5_queued_jobs_lost.py` | `test_b3_queued_jobs_lost_on_kill` | drafted, not filed |
| U6 | a2a: no read-only message type; reading state from another agent needs a `call` with a fresh idempotency key, and each read leaves a stored row | enhancement | `U6-no-read-only-message-type.md` | `u6_reads_leave_rows.py` | none yet | drafted, not filed |
| U7 | `Agent(output_type=Model)` sends no schema to the model. Duplicate of upstream #853; drafted as a comment there, not a new issue | question (comment) | `U7-output-type-schema-not-sent.md` | `u7_output_type_schema_not_sent.py` | `test_output_type_schema_is_never_sent_to_the_model` | drafted, not filed |
| #777 | Evidence for existing issue #777: model requests per plain-answer turn, counted on the wire | enhancement (comment) | `issue-777-evidence.md` | `issue777_requests_per_turn.py` | `test_requests_per_turn_is_four_for_a_real_message`, `test_requests_per_turn_is_three_for_a_two_word_message` | drafted, not filed |

Canaries for U1 to U5 are in `tests/canaries/test_a2a_jobs.py`. Canaries for U7 and #777 are in `tests/integration/test_stub_agent.py`.

## Before filing

- Upstream duplicates, searched 2026-12-18: none for U1 to U6. U7 is already reported as #853.
- Suggested order: U1 and U2 first, then U3 (it links to U2), then U4. U5 and U6 are design changes and wait for the answer to U4.
- The #777 numbers depend on how the stub model replies. Four requests for a one-line message and three for a two-word message happen only when the model ignores both the entry contract and the classifier schema. With conforming replies the counts are two and one. The draft explains this.
- Each draft separates the text to post from our own notes with two horizontal rules. Post only what is between them.
- Re-read the upstream thread before posting a comment on #853 or #777; both are active.
