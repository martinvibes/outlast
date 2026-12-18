"""Reading accuracy against the 30 fixture messages, measured through real agent turns."""

from __future__ import annotations

import pytest

from examples.farmhand.accuracy import measure, render
from examples.farmhand.reading import load_fixtures
from examples.farmhand.standin import reader, task_of
from examples.long_brief.profiles import PROFILES
from outlast.testing.stub_model import StubReply, request_kind

pytestmark = pytest.mark.slow

FIXTURES = load_fixtures()
TEXT = {f["id"]: f["text"] for f in FIXTURES}


def test_a_reader_that_reads_every_message_right_scores_thirty_of_thirty(stub):
    stub.script = reader(FIXTURES)
    report = measure(PROFILES["stub"])
    assert (report["messages"], report["exact"], report["different"], report["no_answer"]) == (30, 30, 0, 0)
    assert report["by_language"] == {"english": {"messages": 14, "exact": 14}, "pidgin": {"messages": 16, "exact": 16}}
    assert "| 30 | 30 | 0 | 0 |" in render(report)


def test_wrong_readings_are_counted_and_split_by_whether_code_alone_would_stop_them(stub):
    """A price that is not in the message is stopped by grounding. A pen and a count
    swapped are both in the message: only a second reading or the owner can stop that."""
    wrong_price = [{"kind": "sale", "crates": 18, "unit_price": 4800, "paid": True}]
    swapped = [
        {"kind": "collection", "crates": 49, "pen": 1},
        {"kind": "mortality", "pen": 2, "count": 1},
        {"kind": "feed", "bags": 5, "pen": 1},
    ]
    base = reader(FIXTURES, first={TEXT["m26"]: wrong_price, TEXT["m21"]: swapped})

    def script(body: dict) -> StubReply:
        task = task_of(body)
        if request_kind(body) == "entry" and task and task[1] == TEXT["m03"]:
            return StubReply(status=502, content="bad gateway")
        return base(body)

    stub.script = script
    report = measure(PROFILES["stub"])
    assert (report["exact"], report["different"], report["no_answer"]) == (27, 2, 1)
    assert (report["stopped_by_code"], report["not_stopped_by_code"]) == (1, 1)
    rows = {row["id"]: row for row in report["rows"]}
    assert rows["m26"]["outcome"] == "different" and rows["m26"]["stopped_by_code"] is True
    assert rows["m26"]["ungrounded"] == ["sale unit_price 4800 is not in the message"]
    assert rows["m21"]["outcome"] == "different" and rows["m21"]["stopped_by_code"] is False
    assert rows["m03"]["outcome"] == "no_answer" and rows["m03"]["error_type"] == "ProviderError"


def test_a_limit_reads_only_the_first_messages(stub):
    stub.script = reader(FIXTURES)
    report = measure(PROFILES["stub"], limit=3)
    assert report["messages"] == 3 and [row["id"] for row in report["rows"]] == ["m01", "m02", "m03"]
