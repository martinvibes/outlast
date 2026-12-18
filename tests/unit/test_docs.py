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
    for name in ("README.md", "WHAT_WE_LEARNED.md", "STATUS.md", "RELEASE.md", "PROJECTS.yml", "LICENSE",
                 "docs/results/chaos-offline.md", "docs/results/long-brief-offline.md"):
        assert (ROOT / name).is_file(), name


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
