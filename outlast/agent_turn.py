"""Run one OpenMinion Agent turn inside a step, record it, and let its failure be sorted.

The turn itself is at-least-once: it can repeat only if the process dies after the model
answered and before the step committed.
"""

from __future__ import annotations

import json
import time
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from outlast.errors import OutputInvalid


@dataclass
class TurnResult:
    output: Any
    text: str
    session_id: str | None
    run_id: str | None
    thread_id: str | None
    seconds: float
    used_fallback: bool


def extract_json(text: str) -> Any:
    """The first JSON object or array found in `text`.

    Model replies often wrap JSON in a sentence, a code fence or a speaker prefix.
    """
    decoder = json.JSONDecoder()
    for index, char in enumerate(text):
        if char in "{[":
            try:
                value, _ = decoder.raw_decode(text, index)
            except ValueError:
                continue
            return value
    raise ValueError("no JSON object or array in the reply")


def run_turn(
    ctx: Any,
    agent_factory: Callable[[], Any],
    message: str,
    *,
    fallback_factory: Callable[[], Any] | None = None,
    parse_fallback: Callable[[str], Any] | None = None,
    timeout_seconds: float | None = None,
    session_id: str | None = None,
) -> TurnResult:
    """Run `agent_factory()` as a context manager and call its `run(message)`.

    From the third output-validation failure of this step, when `fallback_factory` is
    given, that agent runs instead and `parse_fallback(reply_text)` (default:
    `extract_json`) produces the output. A reply the parser refuses is one more
    validation failure.
    """
    use_fallback = fallback_factory is not None and ctx.validation_failures >= 2
    factory = fallback_factory if use_fallback else agent_factory
    options: dict[str, Any] = {}
    if timeout_seconds is not None:
        options["timeout_seconds"] = timeout_seconds
    if session_id is not None:
        options["session_id"] = session_id
    began = time.monotonic()
    try:
        with factory() as agent:
            result = agent.run(message, **options)
        output = result.output
        if use_fallback:
            try:
                output = (parse_fallback or extract_json)(result.text)
            except Exception as exc:
                raise OutputInvalid(f"fallback reply could not be read: {exc}") from exc
    except Exception as exc:
        ctx.event(
            "agent_turn", ok=False, error_type=type(exc).__name__[:120],
            seconds=round(time.monotonic() - began, 3), used_fallback=use_fallback,
        )
        raise
    seconds = round(time.monotonic() - began, 3)
    ids = {
        "session_id": _short(getattr(result, "session_id", None)),
        "run_id": _short(getattr(result, "run_id", None)),
        "thread_id": _short(getattr(result, "thread_id", None)),
    }
    ctx._store.step_set_ids(ctx.job_key, ctx._seq, **ids)
    ctx.event("agent_turn", ok=True, seconds=seconds, used_fallback=use_fallback, **ids)
    return TurnResult(
        output=output, text=result.text, seconds=seconds, used_fallback=use_fallback, **ids
    )


def _short(value: Any) -> str | None:
    return None if value is None else str(value)[:120]
