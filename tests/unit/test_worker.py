from __future__ import annotations

import threading
import time

import pytest

from outlast.errors import Reject, Transient, WorkerAlreadyRunning
from outlast.worker import Worker
from outlast.workflow import step, workflow
from tests.unit.helpers import Bench


@pytest.fixture
def bench(tmp_path):
    b = Bench(tmp_path)
    yield b
    b.close()


def test_runs_steps_in_order_and_stores_result(bench):
    order = []

    @workflow("wf", registry=bench.registry)
    class Flow:
        @step
        def a(ctx):
            order.append("a")
            return 1

        @step
        def b(ctx):
            order.append("b")
            return 2

        @step
        def c(ctx):
            order.append("c")
            return {"sum": ctx.outputs["a"] + ctx.outputs["b"]}

    bench.start()
    bench.submit()
    job = bench.wait("k1", "DONE")
    assert order == ["a", "b", "c"] and job.result == {"sum": 3} and job.cursor == 3
    assert [s.state for s in bench.store.steps("k1")] == ["DONE", "DONE", "DONE"]


def test_committed_step_not_rerun_after_restart(bench):
    calls = {"a": 0, "b": 0}
    gate = threading.Event()

    @workflow("wf", registry=bench.registry)
    class Flow:
        @step
        def a(ctx):
            calls["a"] += 1
            return "from-a"

        @step
        def b(ctx):
            calls["b"] += 1
            if not gate.is_set():
                time.sleep(30)  # the first worker is abandoned mid-step
            return ctx.outputs["a"]

    bench.start()
    bench.submit()
    while calls["b"] == 0:
        time.sleep(0.005)
    bench.stop(grace_seconds=0.05)  # step b still running: its worker is gone
    gate.set()
    bench.start()
    job = bench.wait("k1", "DONE")
    assert job.result == "from-a" and calls == {"a": 1, "b": 2}
    assert bench.store.steps("k1")[1].attempts == 2


def test_transient_retries_then_succeeds(bench):
    @workflow("wf", registry=bench.registry)
    class Flow:
        @step(kind="model")
        def read(ctx):
            if ctx.attempt < 3:
                raise Transient("provider 502")
            return {"attempt": ctx.attempt}

    bench.start()
    bench.submit()
    assert bench.wait("k1", "DONE").result == {"attempt": 3}
    kinds = [e.kind for e in bench.store.events(job_key="k1")]
    assert kinds.count("step_failed") == 2 and kinds.count("claimed") == 3


def test_exhausted_dead(bench):
    @workflow("wf", registry=bench.registry)
    class Flow:
        @step(max_attempts=2)
        def read(ctx):
            raise Transient("provider down")

    bench.start()
    bench.submit()
    job = bench.wait("k1", "DEAD")
    assert job.error["type"] == "Transient" and bench.store.steps("k1")[0].attempts == 2


def test_exhausted_skip_continues_with_marker(bench):
    @workflow("wf", registry=bench.registry)
    class Flow:
        @step(max_attempts=2, on_exhausted="skip")
        def second_read(ctx):
            raise Transient("provider down")

        @step
        def compare(ctx):
            return {"second": ctx.outputs["second_read"]}

    bench.start()
    bench.submit()
    assert bench.wait("k1", "DONE").result == {"second": {"skipped": True}}
    first = bench.store.steps("k1")[0]
    assert first.state == "SKIPPED" and first.attempts == 2 and first.last_error["type"] == "Transient"


def test_five_other_failures_go_dead_even_with_attempts_left(bench):
    @workflow("wf", registry=bench.registry)
    class Flow:
        @step(max_attempts=60, on_exhausted="skip")
        def buggy(ctx):
            raise KeyError("a bug, not the weather")

    bench.start()
    bench.submit()
    job = bench.wait("k1", "DEAD")
    row = bench.store.steps("k1")[0]
    assert (row.attempts, row.other_failures) == (5, 5) and job.error["type"] == "KeyError"


def test_reject_is_final(bench):
    @workflow("wf", registry=bench.registry)
    class Flow:
        @step
        def validate(ctx):
            raise Reject("pen 9 does not exist")

    bench.start()
    bench.submit()
    job = bench.wait("k1", "REJECTED")
    assert job.error["reason"] == "pen 9 does not exist"
    assert bench.store.steps("k1")[0].attempts == 1


def test_park_uses_no_attempt_and_resumes_on_approve(bench):
    @workflow("wf", registry=bench.registry)
    class Flow:
        @step(max_attempts=1)
        def approve(ctx):
            ctx.wait_for_approval("d1", {"ask": "ok?"})
            return {"went": "through"}

    bench.start()
    bench.submit()
    bench.wait("k1", "WAITING_APPROVAL")
    assert bench.store.steps("k1")[0].attempts == 0
    time.sleep(0.05)
    assert bench.store.get("k1").state == "WAITING_APPROVAL"  # stays parked; nothing times out
    bench.store.decide("k1#d1", True, "owner")
    assert bench.wait("k1", "DONE").result == {"went": "through"}
    assert bench.store.steps("k1")[0].attempts == 1


def test_deny_rejects(bench):
    @workflow("wf", registry=bench.registry)
    class Flow:
        @step
        def approve(ctx):
            ctx.wait_for_approval("d1", {"ask": "ok?"})
            return {"went": "through"}

    bench.start()
    bench.submit()
    bench.wait("k1", "WAITING_APPROVAL")
    bench.store.decide("k1#d1", False, "owner")
    assert bench.wait("k1", "REJECTED").error["reason"] == "denied"


def test_cancel_during_step_discards_output_and_local_effect(bench):
    entered, leave = threading.Event(), threading.Event()

    @workflow("wf", registry=bench.registry)
    class Flow:
        @step
        def commit(ctx):
            entered.set()
            leave.wait(5)
            ctx.effect("e1", lambda conn: conn.execute("INSERT INTO ledger (job_key, note) VALUES ('k1', 'x')").rowcount)
            return {"written": True}

    bench.start()
    bench.submit()
    entered.wait(5)
    bench.store.cancel("k1")
    leave.set()
    time.sleep(0.1)
    job = bench.store.get("k1")
    assert job.state == "CANCELLED" and job.result is None
    assert bench.ledger() == []


def test_unknown_method_dead_then_requeue_runs(bench):
    bench.start()
    bench.submit(method="ledger.ingest")
    job = bench.wait("k1", "DEAD")
    assert job.error == {"type": "UnknownMethod", "message": "no workflow registered for method 'ledger.ingest'"}

    @workflow("ledger.ingest", registry=bench.registry)
    class Flow:
        @step
        def read(ctx):
            return {"read": ctx.input["text"]}

    bench.store.requeue("k1")
    assert bench.wait("k1", "DONE").result == {"read": "hello"}


def test_second_worker_refused_and_lock_released_on_stop(bench):
    bench.start()
    with pytest.raises(WorkerAlreadyRunning):
        Worker(bench.store, bench.registry).start()
    bench.stop()
    other = Worker(bench.store, bench.registry, poll_interval=0.01)
    other.start()
    other.stop()


def test_foreign_lease_requeued_on_start(bench):
    @workflow("wf", registry=bench.registry)
    class Flow:
        @step(max_attempts=3)
        def read(ctx):
            return {"attempt": ctx.attempt}

    bench.submit()
    bench.store.claim_due("a-dead-worker", 1, 60)
    bench.store.step_begin("k1", "a-dead-worker", 0, "read")
    bench.start()
    assert bench.wait("k1", "DONE").result == {"attempt": 2}
    assert "lease_voided" in [e.kind for e in bench.store.events(job_key="k1")]


def test_lost_worker_on_last_attempt_applies_exhaustion_rule(bench):
    @workflow("wf", registry=bench.registry)
    class Flow:
        @step(max_attempts=1)
        def read(ctx):
            return {"never": "runs again"}

    bench.submit()
    bench.store.claim_due("a-dead-worker", 1, 60)
    bench.store.step_begin("k1", "a-dead-worker", 0, "read")
    bench.start()
    assert bench.wait("k1", "DEAD").error["type"] == "WorkerLost"


def test_pool_runs_two_jobs_at_once_not_three(bench):
    running, peak, release = [0], [0], threading.Event()
    lock = threading.Lock()

    @workflow("wf", registry=bench.registry)
    class Flow:
        @step
        def work(ctx):
            with lock:
                running[0] += 1
                peak[0] = max(peak[0], running[0])
            release.wait(5)
            with lock:
                running[0] -= 1
            return {}

    bench.start()
    for i in range(5):
        bench.submit(f"k{i}")
    time.sleep(0.2)
    assert peak[0] == 2
    release.set()
    for i in range(5):
        bench.wait(f"k{i}", "DONE")
    assert peak[0] == 2


def test_job_with_far_future_due_time_still_runs(bench):
    """A wall clock that jumped backwards must not strand a job behind a due time that
    no backoff could have produced."""
    @workflow("wf", registry=bench.registry)
    class Flow:
        @step
        def read(ctx):
            if ctx.attempt == 1:
                raise Transient("once")
            return {"ok": True}

    bench.submit()
    bench.store.claim_due("w0", 1, 60)
    bench.store.step_begin("k1", "w0", 0, "read")
    bench.store.step_failed("k1", "w0", 0, kind="transient", error={"type": "Transient"},
                            to_state="RETRY_WAIT", next_run_at=bench.clock.now() + 10_000_000)
    bench.start()
    assert bench.wait("k1", "DONE").result == {"ok": True}


def test_stop_between_steps_releases_the_job(bench):
    reached = threading.Event()

    @workflow("wf", registry=bench.registry)
    class Flow:
        @step
        def a(ctx):
            reached.set()
            time.sleep(0.15)
            return 1

        @step
        def b(ctx):
            return 2

    bench.start()
    bench.submit()
    reached.wait(5)
    bench.stop(grace_seconds=2.0)
    job = bench.store.get("k1")
    assert job.state == "RETRY_WAIT" and job.cursor == 1 and job.lease_owner is None
    bench.start()
    assert bench.wait("k1", "DONE").result == 2


def test_backoff_due_while_stopped_runs_on_start(bench):
    @workflow("wf", registry=bench.registry)
    class Flow:
        @step
        def read(ctx):
            return {"attempt": ctx.attempt}

    bench.submit()
    bench.store.claim_due("w0", 1, 60)
    bench.store.step_begin("k1", "w0", 0, "read")
    bench.store.step_failed("k1", "w0", 0, kind="transient", error={"type": "Transient"},
                            to_state="RETRY_WAIT", next_run_at=bench.clock.now() - 100)
    bench.start()
    assert bench.wait("k1", "DONE", timeout=2).result == {"attempt": 2}


def test_closing_the_store_under_a_running_worker_is_quiet_and_loses_nothing(tmp_path, caplog):
    """Shutdown order goes wrong in real programs. Closing the store while a step is running
    must not crash, must not log errors for ever, and the job must finish after a restart."""
    import logging
    import threading

    from outlast.store import JobStore
    from outlast.worker import Worker

    bench = Bench(tmp_path)
    started, release = threading.Event(), threading.Event()
    mine: list[threading.Thread] = []

    @workflow("wf", registry=bench.registry)
    class Flow:
        @step
        def slow(ctx):
            mine.append(threading.current_thread())
            started.set()
            release.wait(5)
            return {"ok": True}

    bench.submit("k1")
    worker = bench.start()
    assert started.wait(5)
    with caplog.at_level(logging.WARNING, logger="outlast"):
        bench.store.close()  # the wrong order: the worker is still running
        release.set()
        mine[0].join(5)  # the job thread meets the closed store and ends
        assert not mine[0].is_alive()
        time.sleep(0.1)  # a few loop ticks against the closed store
        worker.stop(0.5)
    assert [r.getMessage() for r in caplog.records if r.levelno >= logging.ERROR] == []

    again = JobStore(bench.path, clock=bench.clock)
    second = Worker(again, bench.registry, poll_interval=0.01, seed=1)
    second.start()
    deadline = time.monotonic() + 8
    while again.get("k1").state != "DONE":
        assert time.monotonic() < deadline, again.get("k1")
        time.sleep(0.01)
    second.stop(0.5)
    again.close()
