"""Turns the per-run results of a benchmark into one report: a JSON file with everything,
and a page a person can read. Numbers are added up and printed; nothing is adjusted."""

from __future__ import annotations

import math
from collections.abc import Iterable
from datetime import UTC, datetime

from outlast.chaos.oracle import CLASSES

LABEL = "simulation, offline stub provider"
ARM_ORDER = ("baseline1", "baseline2", "outlast", "outlast_view")
ARM_NAMES = {
    "baseline1": "Stock A2A jobs, same-key retry",
    "baseline2": "Stock A2A jobs, fresh-key retry with its own duplicate guard",
    "outlast": "Outlast, live view off",
    "outlast_view": "Outlast, live view on",
}
OUTLAST_ARMS = ("outlast", "outlast_view")
NEVER = ("duplicated", "wrong", "lost")       # Outlast's guarantee, whatever happens
NOT_AFTER_SETTLING = ("stuck", "unacknowledged")

COLUMNS = {
    "completed": "one ledger row, and the sender of that input was told it is done",
    "duplicated": "more than one ledger row for one business key",
    "wrong": "a row holding input nobody sent, or a sender told \"done\" for input that is not what was recorded",
    "lost": "no ledger row, yet a sender was told it is done",
    "failed": "no ledger row, and every sender was told so (gave up, dead, or conflict)",
    "stuck": "no ledger row, and a sender was still trying when the run ended",
    "unacknowledged": "one ledger row, but the sender of that input was never told it is done",
}

ASSUMPTIONS = (
    "Everything ran on one machine against a local stand-in for the model provider. No real model and no real "
    "network were involved, so this measures the plumbing around the model, not the model.",
    "The clock is sped up, the same for every process. Waits, backoffs, latencies and fault durations are in "
    "simulated seconds. OpenMinion's A2A layer keeps real time, so its stale-heartbeat limit is set to the "
    "smallest value it accepts (1 real second); the equivalent in simulated seconds is in the settings below and "
    "is more lenient than its real default of 300 s.",
    "In `replay` mode the stand-in provider replays, hour by hour, the failure rate and latency of Cortensor "
    "Portal's public statistics for the 7 days to 2026-12-17 (137 hours that had traffic; latency drawn from a "
    "lognormal through each hour's p50 and p95, capped at 900 s). The file does not say how long a failed request "
    "took, so a failure takes as long as a success. In `fixed:<rate>` mode every request fails with that "
    "probability.",
    "Every arm of a seed meets the same schedule (same jobs, same faults, same times; see the digest). Kills and "
    "freezes land at real moments, so the baselines' counts move a little from run to run. Outlast's three "
    "zeros must not.",
    "Faults: the worker is killed, the sender is killed, the worker is frozen (a closed laptop), the link is cut "
    "(dropped, stalled, or replies lost), and OpenMinion's own read-only `a2actl agents list` is run against the "
    "worker's A2A store. After the fault phase comes a settle phase with no faults; whatever is unfinished at its "
    "end is `stuck`.",
    "A duplicate is the same sender submitting the same key and input again from a second process that has no "
    "record of the first. A conflict is another sender reusing the key with other input. The same key and input "
    "from a different sender is not in the benchmark: Outlast answers that CONFLICT, because a key belongs to "
    "its sender.",
    "The stock-A2A arms are our reading of how one would use A2A jobs; its docs give no retry rule. Where a choice "
    "had to be made they got the benefit of it: a crash-safe to-do list on the sender, an unreachable worker "
    "never counted as a failed try, the same poll backoff as Outlast, and model calls retried inside a job as "
    "often as OpenMinion retries them by default.",
)


def spread(values: Iterable[float]) -> dict | None:
    """Median, 95th percentile (nearest rank) and maximum, or None for no values."""
    ordered = sorted(values)
    if not ordered:
        return None

    def rank(share: float) -> float:
        return ordered[max(0, math.ceil(share * len(ordered)) - 1)]

    return {"n": len(ordered), "p50": rank(0.5), "p95": rank(0.95), "max": ordered[-1]}


def violations(report: dict) -> list[str]:
    out = []
    for run in report["runs"]:
        if run["arm"] not in OUTLAST_ARMS:
            continue
        settled = run["phases"]["settled"]
        for name in CLASSES:
            count = run["counts"][name]
            if count and (name in NEVER or name in NOT_AFTER_SETTLING):
                suffix = "" if settled or name in NEVER else " (did not settle)"
                out.append(f"{run['arm']}, seed {run['seed']}: {count} {name}{suffix}")
    return out


def build_report(results: list[dict], *, run_id: str, options: dict, errors: list[dict] | None = None) -> dict:
    order = {arm: index for index, arm in enumerate(ARM_ORDER)}
    ordered = sorted(results, key=lambda r: (r["seed"], order.get(r["arm"], len(order))))
    runs = [{**{name: value for name, value in r.items() if name != "seconds_to_record"},
             "time_to_record": spread(r.get("seconds_to_record", ()))} for r in ordered]
    arms: dict[str, dict] = {}
    for arm in sorted({r["arm"] for r in ordered}, key=lambda a: order.get(a, len(order))):
        mine = [r for r in ordered if r["arm"] == arm]
        counts = {name: sum(r["counts"][name] for r in mine) for name in CLASSES}
        requests = sum(r["provider"]["requests"] for r in mine)
        arms[arm] = {
            "name": ARM_NAMES.get(arm, arm),
            "runs": len(mine),
            "settled_runs": sum(1 for r in mine if r["phases"]["settled"]),
            "business_keys": sum(r["business_keys"] for r in mine),
            "counts": counts,
            "model_requests": requests,
            "model_failures": sum(r["provider"]["failures"] for r in mine),
            "requests_per_completed_key": round(requests / counts["completed"], 2) if counts["completed"] else None,
            "time_to_record": spread(value for r in mine for value in r.get("seconds_to_record", ())),
        }
    report = {
        "label": LABEL,
        "run_id": run_id,
        "created_utc": datetime.now(UTC).strftime("%Y-%m-%d %H:%M:%S"),
        "options": options,
        "arms": arms,
        "runs": runs,
        "errors": errors or [],
        "assumptions": list(ASSUMPTIONS),
    }
    report["violations"] = violations(report)
    return report


def _command(options: dict) -> str:
    parts = [
        "python -m outlast.chaos", f"--jobs {options['jobs']}", f"--seeds {','.join(str(s) for s in options['seeds'])}",
        f"--steps {options['steps']}", f"--provider {options['provider']}", f"--clock-speed {options['clock_speed']:g}",
        f"--hours {options['hours']:g}", f"--settle-hours {options['settle_hours']:g}",
    ]
    if tuple(options["arms"]) != ARM_ORDER:
        parts.append(f"--arms {','.join(options['arms'])}")
    if not options.get("faults", True):
        parts.append("--no-faults")
    return " ".join(parts)


def _cells(values) -> str:
    return " | ".join("–" if value is None else str(value) for value in values)


def _times(found: dict | None, names: tuple[str, ...]) -> list[str | None]:
    return [None if found is None else f"{found[name]:.0f}" for name in names]


def render_markdown(report: dict) -> str:
    options, arms, runs = report["options"], report["arms"], report["runs"]
    lines = [
        f"# Outlast chaos benchmark: {report['label']}",
        "",
        f"Run `{report['run_id']}`, {report['created_utc']} UTC. {options['jobs']} jobs per seed, seeds "
        f"{', '.join(str(s) for s in options['seeds'])}, {options['steps']} model calls per job, provider "
        f"`{options['provider']}`, clock ×{options['clock_speed']:g}, {options['hours']:g} simulated hours of "
        f"{'jobs and faults' if options.get('faults', True) else 'jobs'} then up to {options['settle_hours']:g} to "
        "settle.",
        "",
        "**This is a simulation.** It ran on one machine with no real model and no real network. It shows what "
        "happens to work when processes die, laptops close and links drop. It says nothing about answer quality.",
        "",
    ]
    if not options.get("faults", True):
        lines += ["**Control run: no faults.** Nothing was killed, frozen or cut; only the provider failed. It shows "
                  "how much of the damage needs no crash at all.", ""]
    if report["violations"]:
        lines += ["**Outlast broke its guarantee in this run:** " + "; ".join(report["violations"]), ""]
    else:
        ours = [arms[a] for a in OUTLAST_ARMS if a in arms]
        if ours:
            lines += [
                f"Outlast: 0 lost, 0 duplicated, 0 wrong in {sum(a['business_keys'] for a in ours)} business keys "
                f"over {sum(a['runs'] for a in ours)} runs.",
                "",
            ]
    if report["errors"]:
        lines += ["**Runs that crashed and are missing below:** "
                  + "; ".join(f"{e['arm']}, seed {e['seed']}: {e['error']}" for e in report["errors"]), ""]

    lines += [
        "## Result, all seeds together",
        "",
        "| Arm | Business keys | Completed | Duplicated | Wrong | Lost | Failed | Stuck | Unacknowledged "
        "| Model requests | Requests per completed key | Median s to record | 95th percentile | Longest |",
        "|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for arm, total in arms.items():
        lines.append(f"| {total['name']} (`{arm}`) | " + _cells(
            [total["business_keys"], *(total["counts"][name] for name in CLASSES), total["model_requests"],
             total["requests_per_completed_key"], *_times(total["time_to_record"], ("p50", "p95", "max"))]) + " |")
    lines += ["", "One business key is one piece of work that should be recorded once. Each ends in exactly one column:", ""]
    lines += [f"- **{name}**: {meaning}" for name, meaning in COLUMNS.items()]
    lines += ["", "Time to record is simulated seconds from the moment a job was due to be submitted to the moment its "
              "ledger row was written, over completed keys only. Model requests count every request the stand-in "
              "provider received, failed ones included."]

    lines += [
        "",
        "## Per seed",
        "",
        "| Seed | Arm | Keys | Completed | Duplicated | Wrong | Lost | Failed | Stuck | Unacknowledged "
        "| Model requests | Median s to record | 95th percentile | Settled | Worker kills | Sender kills | Freezes "
        "| Link cuts | Bystander runs | Wall s |",
        "|---:|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---|---:|---:|---:|---:|---:|---:|",
    ]
    for run in runs:
        faults = run["faults_applied"]
        phases = run["phases"]
        settled = f"after {phases['settled_after_clock_seconds']:g} s" if phases["settled"] else "no"
        lines.append("| " + _cells(
            [run["seed"], f"`{run['arm']}`", run["business_keys"], *(run["counts"][name] for name in CLASSES),
             run["provider"]["requests"], *_times(run["time_to_record"], ("p50", "p95")), settled,
             faults["kill_worker"], faults["kill_sender"],
             faults["suspend_worker"], faults["partition"], faults["bystander"], run["wall_seconds"]]) + " |")

    for run in runs:
        voided = run.get("voided_attempts") or []
        if voided:
            lines += ["", f"{run['arm']}, seed {run['seed']} was run again ({len(voided)} attempt"
                          f"{'s' if len(voided) > 1 else ''} set aside: {voided[-1]})."]
    lines += ["", "Schedules (the same digest means the same jobs and faults at the same times):", ""]
    for seed in sorted({run["seed"] for run in runs}):
        digests = sorted({run["schedule_digest"] for run in runs if run["seed"] == seed})
        submissions = next(run["submissions"] for run in runs if run["seed"] == seed)
        sent = ", ".join(f"{count} {kind}" for kind, count in submissions.items())
        lines.append(f"- seed {seed}: `{'`, `'.join(digests)}` ({sent} submissions)")

    if runs:
        settings = runs[0]["settings"]
        lines += ["", "## Settings", ""]
        lines += [f"- `{name}`: {value}" for name, value in settings.items() if name != "live_view"]

    lines += ["", "## Assumptions", ""]
    lines += [f"{index}. {text}" for index, text in enumerate(report["assumptions"], 1)]
    lines += ["", "## Run it again", "", "```", "uv run " + _command(options), "```", ""]
    return "\n".join(lines)
