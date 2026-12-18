"""A real OpenMinion Agent runs fully offline against the stub model."""

from __future__ import annotations

import json
import os
import time
from pathlib import Path

import pytest
from openminion import Agent, ProviderError
from pydantic import BaseModel

from outlast.testing.stub_model import StubReply


class Echo(BaseModel):
    word: str


def _turn(session: str, message: str = "say hi"):
    with Agent(
        instructions="Return JSON with one field, word.",
        output_type=Echo,
        session_id=f"{session}-{time.time_ns()}",
    ) as agent:
        return agent.run(message, timeout_seconds=60)


def test_trivial_typed_turn_offline(stub):
    stub.script = lambda body: StubReply(content='{"word": "hi"}')
    result = _turn("typed")
    assert result.output == Echo(word="hi")
    assert len(stub.requests) >= 1
    assert all(r["model"] == "stub-1" for r in stub.requests)


FARM_MESSAGE = "12 birds die for pen 3, we use 4 bag feed, sell 20 crate 4800 each"


def _purposes(result) -> dict[str, int]:
    raw = result.metadata.get("llm_call_counts_by_purpose")
    counts = json.loads(raw) if isinstance(raw, str) else dict(raw)
    return {k: v for k, v in counts.items() if v}


@pytest.mark.canary
def test_requests_per_turn_is_four_for_a_real_message(stub):
    """Finding B6. One turn with a one-line farm report costs four model requests:
    the answer, a memory-candidate pass and two freshness checks.
    If this fails, OpenMinion changed what a turn costs: re-measure and update
    WHAT_WE_LEARNED.md and docs/upstream/issue-777-evidence.md."""
    stub.script = lambda body: StubReply(content='{"word": "hi"}')
    result = _turn("count", FARM_MESSAGE)
    assert len(stub.requests) == 4
    assert _purposes(result) == {"entry": 1, "reflect": 1, "freshness_classify": 2}


@pytest.mark.canary
def test_requests_per_turn_is_three_for_a_two_word_message(stub):
    stub.script = lambda body: StubReply(content='{"word": "hi"}')
    result = _turn("count3", "say hi")
    assert len(stub.requests) == 3
    assert _purposes(result) == {"entry": 1, "freshness_classify": 2}


class Unusual(BaseModel):
    zzfield: str


@pytest.mark.canary
def test_output_type_schema_is_never_sent_to_the_model(stub):
    """Finding B7. `output_type` only validates the reply afterwards. The answer request
    carries no response_format, no tool for the schema, and the field names appear nowhere
    in the prompt, so the instructions must spell out the JSON shape themselves.
    If this fails, OpenMinion started sending the schema: the fallback prompts can shrink."""
    stub.script = lambda body: StubReply(content='{"zzfield": "hi"}')
    with Agent(
        instructions="Be brief.", output_type=Unusual, session_id=f"schema-{time.time_ns()}"
    ) as agent:
        result = agent.run("say hi", timeout_seconds=60)
    assert result.output == Unusual(zzfield="hi")
    entry = [r for r in stub.requests if r.get("tool_choice") == "auto"]
    assert len(entry) == 1
    assert entry[0].get("response_format") is None
    assert "zzfield" not in json.dumps(entry[0])


def test_scripted_failure_raises_provider_error(stub):
    stub.script = lambda body: StubReply(status=502, content="bad gateway")
    with pytest.raises(ProviderError):
        _turn("fail")
    assert len(stub.requests) >= 1


def test_user_global_config_untouched(stub):
    home = Path.home() / ".openminion"
    before = home.stat().st_mtime_ns if home.exists() else None
    stub.script = lambda body: StubReply(content='{"word": "hi"}')
    _turn("global")
    after = home.stat().st_mtime_ns if home.exists() else None
    assert before == after
    assert Path(os.environ["OPENMINION_HOME"]) != Path.home()
