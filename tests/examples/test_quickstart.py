"""The README's smallest example, run for real against the stub model."""

from __future__ import annotations

import sqlite3

import pytest

from outlast.testing.stub_model import StubReply, request_kind

pytestmark = pytest.mark.slow


def test_the_quickstart_runs_one_turn_and_saves_its_line_once(stub, tmp_path):
    from examples import quickstart

    def script(body: dict) -> StubReply:
        if request_kind(body) == "entry":
            return StubReply(content="Pen 3 lost 12 birds; the vet was called.")
        return StubReply(tool_arguments={"items": []} if request_kind(body) == "fact_extraction" else {
            "domain": "general", "time_sensitive": False, "needs_live_data": False, "needs_sources": False,
            "needs_exact_date": False, "answer_mode": "local_only", "confidence": 0.9,
        })

    stub.script = script
    path = tmp_path / "quickstart.db"
    out = quickstart.main("Pen 3 lost 12 birds overnight and we called the vet.", path=path, key="note-1")
    assert out == {"state": "DONE", "result": {"line": "Pen 3 lost 12 birds; the vet was called."}, "error": None}
    again = quickstart.main("Pen 3 lost 12 birds overnight and we called the vet.", path=path, key="note-1")
    assert again == out  # the same key is the same job: nothing runs twice
    rows = sqlite3.connect(path).execute("SELECT job_key, line FROM notes").fetchall()
    assert rows == [("note-1", "Pen 3 lost 12 birds; the vet was called.")]
    assert [request_kind(b) for b in stub.requests].count("entry") == 1
