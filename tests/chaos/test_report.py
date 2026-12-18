"""The report: totals per arm, the verdict on Outlast's three zeros, and the page a reader sees."""

from __future__ import annotations

from outlast.chaos.oracle import CLASSES
from outlast.chaos.report import LABEL, build_report, render_markdown, spread, violations


def result(arm: str, seed: int, requests: int = 300, took: tuple[float, ...] = (), **counts: int) -> dict:
    full = {name: counts.get(name, 0) for name in CLASSES}
    return {
        "seconds_to_record": sorted(took),
        "arm": arm, "seed": seed, "schedule_digest": f"digest-of-seed-{seed}", "business_keys": sum(full.values()),
        "submissions": {"normal": sum(full.values()), "duplicate": 5, "conflicting": 5}, "counts": full,
        "provider": {"mode": "replay", "requests": requests, "failures": requests // 2,
                     "requests_per_completed_key": None},
        "phases": {"fault_clock_seconds": 7200.0, "settle_limit_clock_seconds": 3600.0, "settled": True,
                   "settled_after_clock_seconds": 12.0},
        "faults_applied": {"kill_worker": 1, "kill_sender": 1, "suspend_worker": 1, "partition": 2, "bystander": 1},
        "wall_seconds": 20.0,
        "settings": {"clock_speed": 600.0, "model_calls_per_job": 3, "openminion": "0.1.27", "python": "3.12.0",
                     "inner_attempts_per_model_call": 3, "baseline1_retries": 5, "outlast_worker_pool": 8,
                     "a2a_job_threads": 8, "a2a_stale_heartbeat_real_seconds": 1,
                     "a2a_stale_heartbeat_clock_seconds": 600.0, "live_view": arm == "outlast_view"},
        "not_completed": {},
    }


OPTIONS = {"jobs": 100, "seeds": [1, 2], "steps": 3, "provider": "replay", "clock_speed": 600.0,
           "hours": 2.0, "settle_hours": 1.0, "arms": ["baseline1", "outlast"]}


def report_of(*results: dict) -> dict:
    return build_report(list(results), run_id="r1", options=OPTIONS)


def test_totals_add_up_per_arm_across_seeds():
    report = report_of(
        result("baseline1", 1, completed=90, lost=4, duplicated=6), result("baseline1", 2, completed=80, stuck=20),
        result("outlast", 1, requests=450, completed=100), result("outlast", 2, requests=450, completed=99, failed=1),
    )
    base, ours = report["arms"]["baseline1"], report["arms"]["outlast"]
    assert (base["runs"], base["business_keys"]) == (2, 200)
    assert base["counts"] == {"completed": 170, "duplicated": 6, "wrong": 0, "lost": 4, "failed": 0, "stuck": 20,
                              "unacknowledged": 0}
    assert (base["model_requests"], base["model_failures"]) == (600, 300)
    assert base["requests_per_completed_key"] == round(600 / 170, 2)
    assert ours["counts"]["completed"] == 199 and ours["requests_per_completed_key"] == round(900 / 199, 2)
    assert list(report["arms"]) == ["baseline1", "outlast"]  # the benchmark's own order, not the order they finished
    assert report["label"] == LABEL == "simulation, offline stub provider"
    assert [(r["seed"], r["arm"]) for r in report["runs"]] == [(1, "baseline1"), (1, "outlast"), (2, "baseline1"),
                                                             (2, "outlast")]


def test_spread_is_nearest_rank_and_none_when_empty():
    assert spread([]) is None
    assert spread([5.0]) == {"n": 1, "p50": 5.0, "p95": 5.0, "max": 5.0}
    assert spread([float(v) for v in range(100, 0, -1)]) == {"n": 100, "p50": 50.0, "p95": 95.0, "max": 100.0}


def test_time_to_record_is_pooled_over_seeds_and_summarised_per_run():
    report = report_of(result("outlast", 1, took=(10.0, 20.0, 30.0), completed=3),
                       result("outlast", 2, took=(40.0, 1000.0), completed=2))
    assert report["arms"]["outlast"]["time_to_record"] == {"n": 5, "p50": 30.0, "p95": 1000.0, "max": 1000.0}
    assert [run["time_to_record"]["p50"] for run in report["runs"]] == [20.0, 40.0]
    assert all("seconds_to_record" not in run for run in report["runs"])  # the raw lists stay in result.json
    page = render_markdown(report)
    assert "| 5 | 5 | 0 | 0 | 0 | 0 | 0 | 0 | 600 | 120.0 | 30 | 1000 | 1000 |" in page
    assert "| 2 | `outlast` | 2 | 2 | 0 | 0 | 0 | 0 | 0 | 0 | 300 | 40 | 1000 |" in page


def test_no_completed_key_means_no_ratio():
    assert report_of(result("baseline1", 1, stuck=10))["arms"]["baseline1"]["requests_per_completed_key"] is None


def test_only_outlast_is_held_to_its_guarantee():
    clean = report_of(result("baseline1", 1, completed=5, lost=3, duplicated=1, wrong=1), result("outlast", 1, completed=10))
    assert violations(clean) == [] and clean["violations"] == []
    broken = report_of(result("outlast", 1, completed=10), result("outlast", 2, completed=8, lost=1, wrong=1),
                       result("outlast_view", 2, completed=9, duplicated=1))
    assert broken["violations"] == ["outlast, seed 2: 1 wrong", "outlast, seed 2: 1 lost",
                                    "outlast_view, seed 2: 1 duplicated"]


def test_an_outlast_run_that_did_not_settle_is_a_violation():
    unsettled = result("outlast", 1, completed=9, stuck=1)
    unsettled["phases"]["settled"] = False
    assert report_of(unsettled)["violations"] == ["outlast, seed 1: 1 stuck (did not settle)"]


def test_work_recorded_but_never_confirmed_to_its_sender_is_a_violation_for_outlast():
    """`failed` is allowed (a job that used up its budget rests as dead, and the sender is told);
    a ledger row the sender was never told about is not."""
    assert report_of(result("outlast", 1, completed=8, failed=2))["violations"] == []
    assert report_of(result("outlast", 1, completed=9, unacknowledged=1))["violations"] == [
        "outlast, seed 1: 1 unacknowledged"]


def test_the_page_says_what_it_is_and_shows_every_arm_and_seed():
    page = render_markdown(report_of(
        result("baseline1", 1, completed=90, lost=4, duplicated=6), result("outlast", 1, completed=100),
        result("baseline1", 2, completed=80, stuck=20), result("outlast", 2, completed=100),
    ))
    assert page.startswith("# Outlast chaos benchmark: simulation, offline stub provider")
    assert "| Stock A2A jobs, same-key retry (`baseline1`) | 200 | 170 | 6 | 0 | 4 | 0 | 20 | 0 | 600 | 3.53 | – | – | – |" in page
    assert "| Outlast, live view off (`outlast`) | 200 | 200 | 0 | 0 | 0 | 0 | 0 | 0 |" in page
    assert "Outlast: 0 lost, 0 duplicated, 0 wrong in 200 business keys over 2 runs." in page
    assert "| 2 | `baseline1` | 100 | 80 | 0 | 0 | 0 | 0 | 20 | 0 | 300 | – | – |" in page
    assert "digest-of-seed-2" in page and "0.1.27" in page
    assert "no real model" in page and "## Assumptions" in page
    assert "python -m outlast.chaos --jobs 100 --seeds 1,2 --steps 3 --provider replay --clock-speed 600" in page


def test_the_page_leads_with_a_violation_when_there_is_one():
    page = render_markdown(report_of(result("outlast", 1, completed=9, lost=1)))
    assert "**Outlast broke its guarantee in this run:** outlast, seed 1: 1 lost" in page
    assert "Outlast: 0 lost" not in page


def test_a_control_run_and_repeated_runs_are_named_on_the_page():
    again = result("outlast", 1, completed=10)
    again["voided_attempts"] = ["the machine's clock moved +2424.0 s against its uptime (did it sleep?)"]
    report = build_report([again], run_id="r1", options={**OPTIONS, "faults": False})
    page = render_markdown(report)
    assert "**Control run: no faults.**" in page and "--no-faults" in page
    assert "outlast, seed 1 was run again (1 attempt set aside: the machine's clock moved +2424.0 s" in page
    assert "--no-faults" not in render_markdown(report_of(result("outlast", 1, completed=10)))
