"""How well a provider's model reads the 30 fixture messages.

Each message is read once by the first reader, through a real OpenMinion agent turn, and
the reading is compared with the events the message states. A reading that differs is
split by whether code alone would have stopped it (a missing field, or a number or a
customer that is not in the message) or whether only a second reading or the owner could.

    python -m examples.farmhand accuracy --provider groq
"""

from __future__ import annotations

import time
import uuid
from typing import Any

from examples.farmhand.office import agent_for, message_for
from examples.farmhand.reading import (
    Event,
    ReportDraft,
    differences,
    load_fixtures,
    problems,
    read_draft,
    tidy,
    ungrounded,
)


def _read(text: str, fixture_id: str, timeout: float) -> ReportDraft:
    session = f"accuracy-{fixture_id}-{uuid.uuid4().hex[:8]}"
    with agent_for("read", session_id=session)() as agent:
        result = agent.run(message_for("read", text), timeout_seconds=timeout)
    output = result.output
    if isinstance(output, ReportDraft):
        return tidy(output)
    return read_draft(result.text) if output is None else tidy(ReportDraft.model_validate(output))


def measure(profile: Any, *, limit: int | None = None) -> dict:
    """Read the fixtures (the first `limit` of them) with the OpenMinion home the
    environment points at, and return the counts and one row per message."""
    rows = []
    for fixture in load_fixtures()[:limit]:
        expected = ReportDraft(events=[Event(**e) for e in fixture["events"]])
        row: dict[str, Any] = {"id": fixture["id"], "language": fixture["language"], "text": fixture["text"]}
        began = time.monotonic()
        try:
            draft = _read(fixture["text"], fixture["id"], profile.turn_timeout)
        except Exception as exc:  # a failed turn is a result here, not an error of the measurement
            row.update(outcome="no_answer", error_type=type(exc).__name__, error=str(exc)[:200])
        else:
            differ = differences(draft, expected)
            stops = problems(draft) + ungrounded(draft, fixture["text"])
            row.update(
                outcome="different" if differ else "exact",
                reading=draft.model_dump(exclude_none=True)["events"],
                differences=differ,
                ungrounded=ungrounded(draft, fixture["text"]),
                stopped_by_code=bool(stops) if differ else None,
            )
        row["seconds"] = round(time.monotonic() - began, 3)
        rows.append(row)
    languages: dict[str, dict[str, int]] = {}
    for row in rows:
        counts = languages.setdefault(row["language"], {"messages": 0, "exact": 0})
        counts["messages"] += 1
        counts["exact"] += row["outcome"] == "exact"
    different = [row for row in rows if row["outcome"] == "different"]
    return {
        "provider": profile.name,
        "label": profile.label,
        "model": profile.model,
        "messages": len(rows),
        "exact": sum(1 for row in rows if row["outcome"] == "exact"),
        "different": len(different),
        "no_answer": sum(1 for row in rows if row["outcome"] == "no_answer"),
        "stopped_by_code": sum(1 for row in different if row["stopped_by_code"]),
        "not_stopped_by_code": sum(1 for row in different if not row["stopped_by_code"]),
        "by_language": dict(sorted(languages.items())),
        "rows": rows,
    }


def render(report: dict) -> str:
    lines = [
        f"Reading accuracy: {report['label']}, model `{report['model']}`",
        "",
        "One reading of each fixture message by the first reader, compared with the events the message states.",
        "",
        "| Messages | Read exactly | Read differently | No answer |",
        "| ---: | ---: | ---: | ---: |",
        f"| {report['messages']} | {report['exact']} | {report['different']} | {report['no_answer']} |",
        "",
        f"Of the {report['different']} read differently: {report['stopped_by_code']} would be stopped by code alone "
        f"(a missing field, or a number or customer that is not in the message); {report['not_stopped_by_code']} "
        "would need the second reading or the owner.",
        "",
        "| Language | Messages | Read exactly |",
        "| --- | ---: | ---: |",
    ]
    lines += [f"| {name} | {c['messages']} | {c['exact']} |" for name, c in report["by_language"].items()]
    wrong = [row for row in report["rows"] if row["outcome"] != "exact"]
    if wrong:
        lines += ["", "| Message | Outcome | What differed |", "| --- | --- | --- |"]
        for row in wrong:
            what = "; ".join(row.get("differences") or []) or row.get("error_type", "")
            lines.append(f"| {row['id']}: {row['text']} | {row['outcome']} | {what} |")
    return "\n".join(lines)
