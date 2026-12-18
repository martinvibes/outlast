"""Outlast builds each agent's OpenMinion runtime one at a time.

OpenMinion 0.1.27 runs its storage migrations when an agent first runs, with no lock. Two
agents doing that at once fail, can leave the OpenMinion home unusable and can kill the
process (docs/upstream/U8-concurrent-agent-start.md). The build is the short part of a
turn, so it is what Outlast serialises; the model calls still overlap.
"""

from __future__ import annotations

import subprocess
import sys

import pytest

from outlast import agent_turn

TRY_LOCK = (
    "import fcntl, sys\n"
    "handle = open(sys.argv[1], 'a+')\n"
    "try:\n"
    "    fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)\n"
    "except OSError:\n"
    "    sys.exit(7)\n"
)


class Ctx:
    """The little of a step context that a turn uses."""

    validation_failures = 0
    job_key, _seq = "job", 0

    def __init__(self) -> None:
        self.events: list[tuple[str, dict]] = []
        self._store = self

    def event(self, kind: str, **data) -> None:
        self.events.append((kind, data))

    def step_set_ids(self, *args, **ids) -> None:
        pass


class Result:
    output = None
    text = "hi"
    session_id = run_id = thread_id = None


class Agent:
    def __init__(self, seen: list) -> None:
        self.seen = seen

    def __enter__(self):
        return self

    def __exit__(self, *exc) -> bool:
        return False

    def _ensure_runtime(self) -> None:
        self.seen.append(("build", agent_turn.STARTING.locked()))

    def run(self, message: str, **options) -> Result:
        self.seen.append(("run", agent_turn.STARTING.locked()))
        return Result()


def test_the_runtime_is_built_alone_and_the_turn_itself_is_not_held_back():
    seen: list = []
    agent_turn.run_turn(Ctx(), lambda: Agent(seen), "hello")
    assert seen == [("build", True), ("run", False)]


def test_an_agent_with_no_separate_build_runs_its_whole_turn_alone():
    class Plain(Agent):
        _ensure_runtime = None  # an OpenMinion without the method 0.1.27 has

    seen: list = []
    agent_turn.run_turn(Ctx(), lambda: Plain(seen), "hello")
    assert seen == [("run", True)]


def test_a_build_that_fails_is_a_failed_turn_and_leaves_the_lock_free():
    class Broken(Agent):
        def _ensure_runtime(self) -> None:
            raise RuntimeError("Alembic upgrade failed for module 'policy': 'config'")

    ctx = Ctx()
    with pytest.raises(RuntimeError, match="Alembic upgrade failed"):
        agent_turn.run_turn(ctx, lambda: Broken([]), "hello")
    assert not agent_turn.STARTING.locked()
    kind, data = ctx.events[-1]
    assert kind == "agent_turn" and data["ok"] is False and data["error_type"] == "RuntimeError"


def test_another_process_cannot_build_in_the_same_openminion_home_meanwhile(tmp_path, monkeypatch):
    (tmp_path / ".openminion").mkdir()
    monkeypatch.setenv("OPENMINION_HOME", str(tmp_path))
    lock_file = tmp_path / ".openminion" / "outlast-start.lock"

    def other_process_gets_it() -> bool:
        return subprocess.run([sys.executable, "-c", TRY_LOCK, str(lock_file)]).returncode == 0

    with agent_turn.starting():
        assert not other_process_gets_it()
    assert other_process_gets_it()


def test_no_home_folder_means_no_lock_file_and_no_error(tmp_path, monkeypatch):
    monkeypatch.setenv("OPENMINION_HOME", str(tmp_path / "not-there"))
    with agent_turn.starting():
        assert agent_turn.STARTING.locked()
    assert not (tmp_path / "not-there").exists()
