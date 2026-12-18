"""A brief in five agent turns: a plan, three sections, a check.

The same five turns are run two ways:

  - `run_one_shot`: a plain script. It runs the turns one after another and stops at the
    first one that fails. What it had written until then is gone with the process.
  - `register`: an Outlast workflow. Each turn is a step whose result is committed
    before the next one starts, so a failed or interrupted turn is tried again and the
    finished ones are never run again.

Both call `agent_for`, `message_for` and `result_of`, so the agents, the prompts and the
rules for reading a reply are the same. The only difference is what surrounds the turns.

Every attempt of a turn has a session of its own: a turn that is tried again starts
clean, and its message carries what it needs from the turns before it.
"""

from __future__ import annotations

import re
import secrets
import time
from collections.abc import Callable, Mapping
from typing import Annotated, Any, Literal

from openminion import Agent
from pydantic import BaseModel, Field, StringConstraints

from outlast.agent_turn import extract_json
from outlast.clock import Clock
from outlast.errors import OutputInvalid, Reject
from outlast.workflow import Registry, step, workflow

METHOD = "long_brief"
STEPS = ("plan", "section_1", "section_2", "section_3", "check")
MIN_SECTION_WORDS = 30  # a section is asked to be 80 to 120 words; less than this is no section
TURN_REQUESTS = 4       # the most model requests one turn sends when nothing is sent again

BRIEFS_SQL = """CREATE TABLE IF NOT EXISTS briefs (
    job_key  TEXT PRIMARY KEY,
    topic    TEXT NOT NULL,
    title    TEXT NOT NULL,
    body     TEXT NOT NULL,
    verdict  TEXT NOT NULL,
    notes    TEXT NOT NULL,
    saved_at REAL NOT NULL
)"""

Heading = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]


class Plan(BaseModel):
    title: Heading
    sections: list[Heading] = Field(min_length=3, max_length=3)


class Check(BaseModel):
    verdict: Literal["pass", "revise"]
    notes: str = ""


# OpenMinion does not send `output_type` to the model: it only validates the reply
# afterwards. So the instructions spell the JSON out.
_INSTRUCTIONS = {
    "plan": (
        "You plan short briefs for the owner of a small poultry farm.\n"
        "Reply with one JSON object and nothing else, in exactly this shape:\n"
        '{"title": "<title of the brief>", "sections": ["<heading 1>", "<heading 2>", "<heading 3>"]}\n'
        "Give exactly three section headings. Write no text before or after the JSON."
    ),
    "section": (
        "You write one section of a short brief for the owner of a small poultry farm.\n"
        "Write 80 to 120 words of plain prose for the heading you are given: practical and "
        "specific. Write only the section's text: no heading line, no list, no preamble."
    ),
    "check": (
        "You check a short brief before it goes to the owner of a small poultry farm.\n"
        "Reply with one JSON object and nothing else, in exactly this shape:\n"
        '{"verdict": "pass", "notes": "<one sentence>"}\n'
        'The verdict is "pass" when every section is on its heading and practical, and '
        '"revise" otherwise. Write no text before or after the JSON.'
    ),
}
_OUTPUT_TYPES: dict[str, type[BaseModel] | None] = {"plan": Plan, "section": None, "check": Check}

_SPEAKER = "openminion: "  # OpenMinion puts the agent's id before the text of a plain reply


def _kind(step_name: str) -> str:
    return "section" if step_name.startswith("section_") else step_name


def agent_for(step_name: str, *, session_id: str, fallback: bool = False) -> Callable[..., Agent]:
    """A factory for the agent that runs `step_name`.

    `fallback=True` gives the same agent without an output type: its reply comes back as
    text and `read_plan` or `read_check` reads it.

    Inside a job, Outlast builds the OpenMinion runtime and passes it in as `runtime`. The
    plain script calls the factory with nothing, and the agent builds its own at its first run.
    """
    kind = _kind(step_name)
    output_type = None if fallback else _OUTPUT_TYPES[kind]

    def make(runtime: Any = None) -> Agent:
        return Agent(
            instructions=_INSTRUCTIONS[kind], output_type=output_type, session_id=session_id, runtime=runtime
        )

    return make


def new_session(key: str, step_name: str, attempt: int) -> str:
    """A session id no earlier attempt has used, even one made under the same job key."""
    return f"{key}-{step_name}-{attempt}-{secrets.token_hex(4)}"


def _draft(done: Mapping[str, Any], upto: int) -> str:
    parts = [f"## {done[f'section_{n}']['heading']}\n{done[f'section_{n}']['text']}" for n in range(1, upto + 1)]
    return "\n\n".join(parts)


def message_for(step_name: str, topic: str, done: Mapping[str, Any]) -> str:
    """What the turn is asked. `done` holds the results of the turns before it.

    The first line names the turn ("Task: section 2."); the offline stub reads it.
    """
    if step_name == "plan":
        return f"Task: plan.\nTopic: {topic}\nPlan a brief on this topic: a title and exactly three section headings."
    plan = done["plan"]
    if step_name == "check":
        return (
            f"Task: check.\nTopic: {topic}\n"
            "Check the brief below. Is every section on its heading, practical, and free of "
            f"contradictions with the others?\n\n# {plan['title']}\n\n{_draft(done, 3)}"
        )
    number = int(step_name.rsplit("_", 1)[1])
    headings = "; ".join(f"{n}. {heading}" for n, heading in enumerate(plan["sections"], start=1))
    message = (
        f"Task: section {number}.\nTopic: {topic}\nBrief: {plan['title']}\nAll headings: {headings}\n"
        f"Heading: {plan['sections'][number - 1]}\n"
        "Write the section that goes under this heading. Leave the other headings to their own sections."
    )
    if number > 1:
        message += f"\n\nAlready written:\n\n{_draft(done, number - 1)}"
    return message


def answer_text(text: str) -> str:
    """The model's answer without the speaker prefix OpenMinion puts before it."""
    text = text.strip()
    return text[len(_SPEAKER):].lstrip() if text.startswith(_SPEAKER) else text


def _plain(line: str) -> str:
    return re.sub(r"[^a-z0-9]+", " ", line.lower()).strip()


def clean_section(text: str, heading: str) -> str:
    """A section's text, without the heading line some models repeat above it."""
    text = answer_text(text)
    first, _, rest = text.partition("\n")
    if rest.strip() and _plain(first) == _plain(heading):
        return rest.strip()
    return text


def _first(data: dict, *names: str) -> Any:
    return next((data[name] for name in names if data.get(name) not in (None, "", [])), None)


def _json_object(text: str) -> dict:
    data = extract_json(text)
    if not isinstance(data, dict):
        raise ValueError("the reply holds no JSON object")
    return data


def read_plan(text: str, *, topic: str) -> Plan:
    """Read a plan from a reply that failed the strict shape: JSON inside other text, more
    than three headings (the first three are kept), other field names, no title (the topic
    is used). Raises ValueError when there are not three headings to be had."""
    data = _json_object(text)
    items = _first(data, "sections", "headings", "outline", "parts")
    if not isinstance(items, list):
        raise ValueError("the plan has no list of sections")
    headings = []
    for item in items:
        if isinstance(item, dict):
            item = _first(item, "heading", "title", "name")
        if isinstance(item, str) and item.strip():
            headings.append(item.strip())
    title = _first(data, "title", "heading", "name")
    return Plan(title=title if isinstance(title, str) else topic, sections=headings[:3])


def read_check(text: str) -> Check:
    """Read a check from a reply that failed the strict shape. Raises ValueError when it
    gives no verdict."""
    data = _json_object(text)
    said = str(_first(data, "verdict", "result", "decision", "status") or "").lower()
    if any(word in said for word in ("revis", "fail", "reject")):
        verdict = "revise"
    elif "pass" in said or said in ("ok", "approve", "approved"):
        verdict = "pass"
    else:
        raise ValueError("the check gives no verdict")
    notes = _first(data, "notes", "comments", "reason", "feedback") or ""
    if isinstance(notes, list):
        notes = "; ".join(str(note).strip() for note in notes)
    return Check(verdict=verdict, notes=str(notes).strip())


def result_of(step_name: str, topic: str, done: Mapping[str, Any], output: Any, text: str) -> dict:
    """What is kept of a finished turn, as plain data. Raises OutputInvalid when the reply
    is not usable; the durable job then tries the turn again."""
    kind = _kind(step_name)
    if kind == "section":
        heading = done["plan"]["sections"][int(step_name.rsplit("_", 1)[1]) - 1]
        body = clean_section(text, heading)
        if len(body.split()) < MIN_SECTION_WORDS:
            raise OutputInvalid(f"the section has {len(body.split())} words, fewer than {MIN_SECTION_WORDS}")
        return {"heading": heading, "text": body}
    model = _OUTPUT_TYPES[kind]
    return (output if isinstance(output, model) else model.model_validate(output)).model_dump()


def assemble(topic: str, done: Mapping[str, Any]) -> dict:
    """The finished brief, from the results of its five turns."""
    return {
        "topic": topic,
        "title": done["plan"]["title"],
        "sections": [[done[f"section_{n}"]["heading"], done[f"section_{n}"]["text"]] for n in (1, 2, 3)],
        "verdict": done["check"]["verdict"],
        "notes": done["check"]["notes"],
    }


def render(brief: Mapping[str, Any]) -> str:
    parts = [f"# {brief['title']}"] + [f"## {heading}\n\n{text}" for heading, text in brief["sections"]]
    return "\n\n".join(parts) + "\n"


def run_one_shot(topic: str, *, key: str, timeout: float) -> dict:
    """The five turns as a plain script: no checkpoint, and no retry of its own.

    A provider error, a turn that takes longer than `timeout` seconds or a reply that
    cannot be used ends the run; `error_type` names the exception. Returns
    {"ok", "turns_done", "error_type", "seconds", "brief"}.
    """
    began = time.monotonic()
    done: dict[str, Any] = {}
    error_type = None
    for name in STEPS:
        try:
            with agent_for(name, session_id=new_session(key, name, 1))() as agent:
                result = agent.run(message_for(name, topic, done), timeout_seconds=timeout)
            done[name] = result_of(name, topic, done, result.output, result.text)
        except Exception as exc:
            error_type = type(exc).__name__
            break
    return {
        "ok": error_type is None,
        "turns_done": len(done),
        "error_type": error_type,
        "seconds": round(time.monotonic() - began, 3),
        "brief": assemble(topic, done) if error_type is None else None,
    }


def _turn(ctx: Any, timeout: float, before_turn: Callable[[], object] | None = None) -> dict:
    """One turn as a step of the durable job."""
    topic = ctx.input.get("topic")
    if not isinstance(topic, str) or not topic.strip():
        raise Reject("the input needs a topic")
    name = ctx.step
    if before_turn is not None:
        before_turn()
    readers = {"plan": lambda text: read_plan(text, topic=topic), "check": read_check}
    turn = ctx.agent_turn(
        agent_for(name, session_id=new_session(ctx.job_key, name, ctx.attempt)),
        message_for(name, topic, ctx.outputs),
        # From the third reply that fails validation, an untyped agent and a lenient reader.
        fallback_factory=(
            agent_for(name, session_id=new_session(ctx.job_key, name, ctx.attempt), fallback=True)
            if name in readers else None
        ),
        parse_fallback=readers.get(name),
        timeout_seconds=timeout,
    )
    return result_of(name, topic, ctx.outputs, turn.output, turn.text)


def register(
    registry: Registry, *, timeout: float, clock: Clock | None = None, budget: int | None = None,
    before_turn: Callable[[], object] | None = None,
) -> None:
    """Register the brief as the workflow METHOD: the five turns, then `save`.

    `timeout` is the longest one turn may take, in seconds. `budget` is how many times a
    turn may be tried before the job rests as dead (Outlast's default for a model step
    when None). `before_turn` is called before every attempt of a turn; a run uses it to
    wait for room in the provider's request allowance.
    The briefs table (BRIEFS_SQL) must exist in the job store's own SQLite
    file: `save` writes the brief there in the same transaction as its receipt, so a
    brief is saved exactly once.
    """
    clock = clock or Clock()
    turn = step(kind="model", max_attempts=budget)

    @workflow(METHOD, registry=registry)
    class LongBrief:
        @turn
        def plan(ctx):
            return _turn(ctx, timeout, before_turn)

        @turn
        def section_1(ctx):
            return _turn(ctx, timeout, before_turn)

        @turn
        def section_2(ctx):
            return _turn(ctx, timeout, before_turn)

        @turn
        def section_3(ctx):
            return _turn(ctx, timeout, before_turn)

        @turn
        def check(ctx):
            return _turn(ctx, timeout, before_turn)

        @step
        def save(ctx):
            brief = assemble(ctx.input["topic"], ctx.outputs)
            body = render(brief)
            row = (ctx.job_key, brief["topic"], brief["title"], body, brief["verdict"], brief["notes"], clock.now())
            ctx.effect(
                f"brief:{ctx.job_key}",
                lambda conn: conn.execute("INSERT INTO briefs VALUES (?, ?, ?, ?, ?, ?, ?)", row),
            )
            return {"title": brief["title"], "verdict": brief["verdict"], "words": len(body.split())}
