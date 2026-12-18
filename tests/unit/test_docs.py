"""The documents name tests, files and numbers as evidence. These checks keep them true:
a test named in a document exists, a link leads to a file, and no placeholder was left in."""

from __future__ import annotations

import json
import re
from pathlib import Path

import pytest

ROOT = Path(__file__).parents[2]
DOCUMENTS = sorted(
    path
    for pattern in (
        "*.md", "docs/results/*.md", "docs/upstream/*.md", "docs/runbooks/*.md", "examples/*/README.md",
    )
    for path in ROOT.glob(pattern)
)
TESTS_DEFINED = {
    name for path in (ROOT / "tests").rglob("test_*.py") for name in re.findall(r"def (test_\w+)", path.read_text())
}
LINK = re.compile(r"\]\(([^)\s]+)\)")


def named(path: Path) -> str:
    return str(path.relative_to(ROOT))


@pytest.mark.parametrize("document", DOCUMENTS, ids=named)
def test_every_test_a_document_names_exists(document):
    missing = sorted(set(re.findall(r"`(test_\w+)`", document.read_text())) - TESTS_DEFINED)
    assert not missing, f"{named(document)} names tests that do not exist: {missing}"


@pytest.mark.parametrize("document", DOCUMENTS, ids=named)
def test_every_link_in_a_document_leads_to_a_file(document):
    broken = []
    for target in LINK.findall(document.read_text()):
        if target.startswith(("http://", "https://", "mailto:", "#")):
            continue
        if not (document.parent / target.split("#")[0]).exists():
            broken.append(target)
    assert not broken, f"{named(document)} links to files that are not there: {broken}"


@pytest.mark.parametrize("document", DOCUMENTS, ids=named)
def test_no_document_carries_a_placeholder(document):
    text = document.read_text()
    left = [word for word in ("LONG_BRIEF_MEASURED", "TODO", "TBD", "FIXME", "XXX", "lorem ipsum") if word in text]
    assert not left, f"{named(document)} still has {left}"


def test_the_documents_a_judge_reads_first_are_there():
    for name in ("README.md", "WHAT_WE_LEARNED.md", "BUILDING_BLOCKS_TESTED.md", "SDK_WORKFLOW.md",
                 "STATUS.md", "RELEASE.md", "PROJECTS.yml", "LICENSE",
                 "docs/results/chaos-offline.md", "docs/results/long-brief-offline.md"):
        assert (ROOT / name).is_file(), name


def test_the_readme_points_at_the_notes_the_rules_ask_for():
    readme = (ROOT / "README.md").read_text()
    for name in ("WHAT_WE_LEARNED.md", "BUILDING_BLOCKS_TESTED.md", "SDK_WORKFLOW.md"):
        assert f"]({name})" in readme, f"README.md has no link to {name}"


def test_the_readme_quotes_the_numbers_that_are_in_the_result_files():
    readme = (ROOT / "README.md").read_text()
    seeds = [
        json.loads((ROOT / "docs/results/long-brief-offline" / f"offline-portal-s{n}.json").read_text())["modes"]
        for n in (1, 2, 3)
    ]

    def total(mode: str, field: str) -> int:
        return sum(seed[mode][field] for seed in seeds)

    briefs = total("one_shot", "briefs")
    for mode in ("one_shot", "restart", "durable"):
        assert f"{total(mode, 'completed')} of {briefs}" in readme, mode
    assert f"{total('restart', 'requests'):,}" in readme and f"{total('durable', 'requests'):,}" in readme

    arms = json.loads((ROOT / "docs/results/chaos-offline.json").read_text())["arms"]
    stock, by_hand, ours = arms["baseline1"], arms["baseline2"], arms["outlast"]
    assert f"{stock['counts']['completed']:,} of {stock['business_keys']:,}" in readme
    assert f"| {stock['counts']['wrong']} | {stock['counts']['failed']:,} | {stock['model_requests']:,} |" in readme
    for arm in (by_hand, ours):
        assert f"{arm['counts']['completed']:,} of {arm['business_keys']:,} | 0 | 0 | {arm['model_requests']:,} |" in readme
        assert f"{round(arm['time_to_record']['p95']):,} s" in readme


def test_the_storage_figures_are_the_ones_in_the_results_file():
    runs = json.loads((ROOT / "docs/results/long-brief-offline/home-sizes.json").read_text())["runs"]
    for name in ("WHAT_WE_LEARNED.md", "BUILDING_BLOCKS_TESTED.md"):
        text = (ROOT / name).read_text()
        for run in runs.values():
            assert f"{run['turn_attempts']:,}" in text, name
            assert f"{run['home_bytes'] / 1e9:.2f}" in text, name
    learned = (ROOT / "WHAT_WE_LEARNED.md").read_text()
    for run in runs.values():
        assert run["snapshot_files"] == 2 * (run["turn_attempts"] + 1)  # one pair per first run, and setup's
        assert f"{run['snapshot_bytes'] / 1e6:.0f}" in learned
    first = runs["offline-portal-s1"]
    assert f"{first['telemetry_db_bytes'] / 1e6:.0f} MB" in learned



def _tally(name: str) -> tuple[int, int]:
    """Runs and failed runs in one saved summary of repeated demo runs."""
    codes = re.findall(r"exit (\d+)", (ROOT / "docs/results/demo-repeats" / name).read_text())
    return len(codes), sum(code != "0" for code in codes)


def test_the_repeated_demo_figures_are_the_ones_in_the_saved_summaries():
    before, with_lock, public = (
        _tally("before-start-lock.txt"), _tally("with-start-lock.txt"), _tally("public-runtime-route.txt")
    )
    assert before == (87, 5) and with_lock == (100, 0) and public[1] == 0 and public[0] >= 20
    page = (ROOT / "docs/results/demo-repeats.md").read_text()
    for runs, failed in (before, with_lock, public):
        assert f"| {runs} | {runs - failed} | {failed} |" in page
    for name in ("README.md", "WHAT_WE_LEARNED.md"):
        assert "5 of 87" in (ROOT / name).read_text(), name
    for name in ("README.md", "WHAT_WE_LEARNED.md", "STATUS.md", "docs/upstream/U8-concurrent-agent-start.md"):
        text = (ROOT / name).read_text()
        assert "5 of 85" not in text and "_ensure_runtime()" not in text, name


def test_the_u8_draft_shows_the_script_and_the_output_it_was_written_from():
    draft = (ROOT / "docs/upstream/U8-concurrent-agent-start.md").read_text()
    script = (ROOT / "docs/upstream/repro/u8_concurrent_agent_start.py").read_text().rstrip()
    assert script in draft
    for name in ("u8-output.txt", "u8-output-with-lock.txt"):
        saved = (ROOT / "docs/upstream/repro" / name).read_text().rstrip()
        assert saved in draft, name


def test_the_groq_page_quotes_what_its_record_and_the_size_script_show():
    page = (ROOT / "docs/results/live-groq.md").read_text()
    requests = [json.loads(line) for line in (ROOT / "docs/results/live-groq/relay.jsonl").read_text().splitlines()]
    assert {request["status"] for request in requests} == {413} and {request["kind"] for request in requests} == {"entry"}
    by_way = {way: sum(request["label"].startswith(way) for request in requests) for way in ("one_shot", "durable")}
    assert f"| Plain script | {by_way['one_shot']} | 0 | {by_way['one_shot']} |" in page
    assert f"| {by_way['durable']} | 0 | {by_way['durable']} |" in page
    sizes = sorted(request["bytes_in"] for request in requests)
    assert f"{sizes[0]:,} to {sizes[-1]:,} bytes" in page
    printed = (ROOT / "docs/upstream/repro/request-size-output.txt").read_text()
    first = printed.split("preset custom-openai-compatible")[1].splitlines()[1]
    total, system, tools = re.search(r"(\d+) bytes: system text\s+(\d+) chars.*8 tool definitions\s+(\d+) bytes", first).groups()
    for number in (total, system, tools):
        assert f"{int(number):,}" in page, number
