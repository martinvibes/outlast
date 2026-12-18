"""Run one OpenMinion Agent turn inside a step, record it, and let its failure be sorted.

The turn itself is at-least-once: it can repeat only if the process dies after the model
answered and before the step committed.
"""

from __future__ import annotations

import fcntl
import json
import os
import threading
import time
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from outlast.errors import OutputInvalid

# OpenMinion 0.1.27 builds an agent's runtime at its first run, and that build runs storage
# migrations (a snapshot, then Alembic) with no lock. Two builds at once fail, can leave the
# OpenMinion home unusable and can kill the process (docs/upstream/U8-concurrent-agent-start.md).
# So builds happen one at a time: this lock inside a process, a file lock in the OpenMinion
# home between processes. The turn itself, which is the slow part, is not held back.
STARTING = threading.Lock()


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


@contextmanager
def starting() -> Iterator[None]:
    """Hold the right to build an OpenMinion runtime: one thread of one process at a time
    for an OpenMinion home."""
    with STARTING:
        folder = Path(os.environ.get("OPENMINION_HOME") or Path.home()) / ".openminion"
        handle = open(folder / "outlast-start.lock", "a+") if folder.is_dir() else None  # noqa: SIM115
        try:
            if handle is not None:
                fcntl.flock(handle, fcntl.LOCK_EX)
            yield
        finally:
            if handle is not None:
                handle.close()  # closing gives the file lock back


def _run(agent: Any, message: str, options: dict[str, Any]) -> Any:
    build = getattr(agent, "_ensure_runtime", None)
    if build is None:  # not the OpenMinion we pinned: nothing to build apart, so run alone
        with starting():
            return agent.run(message, **options)
    with starting():
        build()
    return agent.run(message, **options)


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
            result = _run(agent, message, options)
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
