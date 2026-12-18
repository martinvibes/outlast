"""The brief's text handling: what each turn is asked, and how replies are read.

No model here. These are the rules both forms of the example share, so a difference
between the plain script and the durable job cannot come from them.
"""

from __future__ import annotations

import pytest

from examples.long_brief.brief import (
    MIN_SECTION_WORDS,
    STEPS,
    Check,
    Plan,
    answer_text,
    assemble,
    clean_section,
    message_for,
    read_check,
    read_plan,
    render,
    result_of,
)
from examples.long_brief.competent import step_of
from outlast.errors import OutputInvalid, classify

WORDS = "Birds drink about twice what they eat, so a dry drinker shows up in the egg count within two days. " * 2
DONE = {
    "plan": {"title": "Water for layers", "sections": ["Why it matters", "Daily routine", "Warning signs"]},
    "section_1": {"heading": "Why it matters", "text": "First section text. " + WORDS},
    "section_2": {"heading": "Daily routine", "text": "Second section text. " + WORDS},
    "section_3": {"heading": "Warning signs", "text": "Third section text. " + WORDS},
    "check": {"verdict": "pass", "notes": "Each section is on its heading."},
}


def as_request(message: str) -> dict:
    return {"tool_choice": "auto", "messages": [{"role": "system", "content": "x"}, {"role": "user", "content": message}]}


@pytest.mark.parametrize("step", STEPS)
def test_each_message_names_its_turn_and_the_stub_can_tell_which(step):
    message = message_for(step, "Clean water", DONE)
    assert "Topic: Clean water" in message
    assert step_of(as_request(message)) == step


def test_a_request_that_is_no_turn_of_the_brief_has_no_step():
    assert step_of(as_request("say hi")) is None
    assert step_of({"messages": [{"role": "user", "content": [{"type": "text", "text": "Task: check."}]}]}) == "check"


def test_a_section_is_given_its_heading_the_plan_and_what_is_already_written():
    message = message_for("section_2", "Clean water", DONE)
    assert "Heading: Daily routine" in message
    assert "Why it matters" in message and "Warning signs" in message  # the whole plan
    assert "First section text." in message                            # what came before it
    assert "Second section text." not in message and "Third section text." not in message


def test_the_check_is_given_the_whole_draft():
    message = message_for("check", "Clean water", DONE)
    for part in ("Water for layers", "Daily routine", "First section text.", "Third section text."):
        assert part in message


def test_answer_text_removes_only_the_speaker_prefix():
    assert answer_text("openminion: Layers need light.") == "Layers need light."
    assert answer_text("  openminion: Layers need light.\n") == "Layers need light."
    assert answer_text("Light: sixteen hours.") == "Light: sixteen hours."


def test_a_plan_is_read_out_of_a_reply_with_words_around_it():
    plan = read_plan('openminion: Here is the plan: {"title": "A", "sections": ["x", "y", "z"]} Hope it helps.',
                     topic="T")
    assert plan == Plan(title="A", sections=["x", "y", "z"])


def test_a_plan_with_more_than_three_headings_keeps_the_first_three():
    assert read_plan('{"title": "A", "sections": ["w", "x", "y", "z"]}', topic="T").sections == ["w", "x", "y"]


def test_a_plan_under_other_names_is_still_read():
    reply = '{"heading": "A", "outline": [{"heading": "x"}, {"title": "y"}, " z "]}'
    assert read_plan(reply, topic="T") == Plan(title="A", sections=["x", "y", "z"])


def test_a_plan_without_a_title_takes_the_topic():
    assert read_plan('{"sections": ["x", "y", "z"]}', topic="Clean water").title == "Clean water"


@pytest.mark.parametrize("reply", ['{"title": "A", "sections": ["x", "y"]}', "I cannot plan this.", '["x", "y", "z"]',
                                   '{"title": "A", "sections": "x, y, z"}'])
def test_a_plan_that_cannot_be_read_is_refused(reply):
    with pytest.raises(ValueError):
        read_plan(reply, topic="T")


def test_a_check_is_read_whatever_the_case_or_the_name_of_its_fields():
    assert read_check('openminion: {"verdict": "PASS", "notes": "fine"}') == Check(verdict="pass", notes="fine")
    assert read_check('{"result": "needs revision", "comments": ["too long", "no numbers"]}') == Check(
        verdict="revise", notes="too long; no numbers"
    )
    assert read_check('{"verdict": "pass"}') == Check(verdict="pass", notes="")


@pytest.mark.parametrize("reply", ['{"verdict": "maybe"}', "Looks good to me.", '{"notes": "fine"}'])
def test_a_check_that_gives_no_verdict_is_refused(reply):
    with pytest.raises(ValueError):
        read_check(reply)


def test_a_section_loses_a_repeated_heading_line_and_nothing_else():
    body = "Birds drink twice what they eat."
    assert clean_section(f"openminion: ## Daily routine\n\n{body}", "Daily routine") == body
    assert clean_section(f"**Daily routine:**\n{body}", "Daily routine") == body
    assert clean_section(f"Daily routine matters. {body}", "Daily routine") == f"Daily routine matters. {body}"
    assert clean_section(f"\n{body}\n", "Daily routine") == body


def test_a_section_that_is_too_short_is_a_failed_turn_that_may_be_tried_again():
    with pytest.raises(OutputInvalid) as caught:
        result_of("section_1", "Clean water", DONE, None, "openminion: Give them water.")
    assert classify(caught.value) == "validation"
    enough = " ".join(["word"] * MIN_SECTION_WORDS)
    assert result_of("section_1", "Clean water", DONE, None, enough) == {"heading": "Why it matters", "text": enough}


def test_typed_results_are_stored_as_plain_data():
    plan = Plan(title="A", sections=["x", "y", "z"])
    assert result_of("plan", "T", {}, plan, "") == {"title": "A", "sections": ["x", "y", "z"]}
    assert result_of("check", "T", DONE, Check(verdict="revise", notes="n"), "") == {"verdict": "revise", "notes": "n"}


def test_plan_and_check_accept_only_their_shape():
    with pytest.raises(ValueError):
        Plan(title="A", sections=["x", "y", "z", "w"])
    with pytest.raises(ValueError):
        Plan(title="", sections=["x", "y", "z"])
    with pytest.raises(ValueError):
        Plan(title="A", sections=["x", " ", "z"])
    with pytest.raises(ValueError):
        Check(verdict="fine")


def test_the_brief_is_put_together_from_the_five_results():
    brief = assemble("Clean water", DONE)
    assert brief["topic"] == "Clean water" and brief["title"] == "Water for layers"
    assert [heading for heading, _ in brief["sections"]] == DONE["plan"]["sections"]
    assert (brief["verdict"], brief["notes"]) == ("pass", "Each section is on its heading.")
    text = render(brief)
    assert text.startswith("# Water for layers\n")
    assert text.index("## Why it matters") < text.index("First section text.") < text.index("## Daily routine")
    assert text.rstrip().endswith(DONE["section_3"]["text"].strip())
