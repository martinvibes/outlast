# U8: draft issue for openminion/openminion

Status: drafted, not filed. Type: bug.
The issue text is everything between the two rules. The notes after the second rule are ours and stay here.

**Title:** storage: agents whose first run overlaps in one process fail with `Alembic upgrade failed`, and the process can be killed by SIGBUS

---

## Summary

`Agent.run` builds the runtime on first use (`Agent._ensure_runtime`), and building it runs the policy and authoring storage migrations (`PolicyCtl.with_sqlite` calls `run_migrations`, which calls `MigrationRunner.migrate`). Nothing on that path takes a lock. When two agents first run at the same time in one process, from two threads:

- some runs fail with `RuntimeError: Alembic upgrade failed for module 'policy': 'config'` (also `'script'`, and the same for `authoring`);
- one module's migration is sometimes applied to the other module's database (`duplicate column name: approval_id` raised for `authoring`, `Can't locate revision identified by '0002_blockchain_confirmations'`);
- sometimes the process is killed by SIGBUS inside SQLite, in `_update_sqlite_metadata_after_migration`.

Nothing unusual is needed to get here: a thread pool that runs one agent per job, or a server that handles two requests at once, is enough.

This is the same code path as #1125 (a migration and a snapshot at every agent's first run, also at schema head). #1125 is about the snapshots that pile up. This is about what happens when two of those migrations run together.

## Environment

- openminion 0.1.27 from PyPI, Python 3.12.16, macOS 26.2 (arm64). The same stall was seen once on ubuntu-latest (GitHub Actions) before we knew its cause.
- Also on `dev` at `fb0095b2`: `modules/storage/migrations/runner.py`, `alembic.py`, `backup.py` and `modules/policy/runtime/service.py` are byte-identical to the 0.1.27 wheel.

## Reproduction

Offline: a local stand-in model and a temporary `OPENMINION_HOME` for each trial. About a minute. Save as `u8_concurrent_agent_start.py` and run `python u8_concurrent_agent_start.py`.

```python
# Agents that first run at the same moment in one process break each other: the storage
# migrations run at every agent's first run, with a snapshot each time and no lock.
#
#   python docs/upstream/repro/u8_concurrent_agent_start.py
#
# Offline: a local stand-in model, a temporary OPENMINION_HOME per trial. About a minute.
import collections
import os
import subprocess
import sys
import tempfile
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from importlib.metadata import version
from pathlib import Path

TRIALS, THREADS, RUNS_EACH = 4, 2, 40

CHILD = r"""
import collections, sys, threading
from openminion import Agent

threads, each = int(sys.argv[1]), int(sys.argv[2])
seen, lock = collections.Counter(), threading.Lock()

def runs():
    for _ in range(each):
        try:
            with Agent(instructions="Be brief.") as agent:
                agent.run("say hi")
            outcome = "ok"
        except Exception as exc:
            outcome = f"{type(exc).__name__}: {str(exc).splitlines()[0][:110]}"
        with lock:
            seen[outcome] += 1

workers = [threading.Thread(target=runs) for _ in range(threads)]
for worker in workers: worker.start()
for worker in workers: worker.join()
for outcome, count in seen.most_common():
    print(f"{count}\t{outcome}", flush=True)
"""


class StubModel(BaseHTTPRequestHandler):  # offline OpenAI-compatible endpoint; always says "hello"
    def do_POST(self):
        self.rfile.read(int(self.headers["Content-Length"]))
        self.wfile.write(b'HTTP/1.0 200 OK\r\n\r\n{"choices": [{"message": {"content": "hello"}}]}')

    def log_message(self, *args):
        pass


def new_home(base_url: str) -> dict[str, str]:
    home = tempfile.mkdtemp(prefix="u8-")
    env = {**os.environ, "OPENMINION_HOME": home, "OPENAI_COMPATIBLE_API_KEY": "offline"}
    cli = [sys.executable, "-m", "openminion", "setup", "--provider", "custom-openai-compatible"]
    cli += ["--model", "stub", "--no-chat", "--base-url", base_url]
    subprocess.run(cli, env=env, capture_output=True, check=True)
    return env


def snapshots(env: dict[str, str]) -> list[Path]:
    return sorted(Path(env["OPENMINION_HOME"]).rglob("*.bak/*.sqlite"))


def agents(env: dict[str, str], threads: int, each: int) -> subprocess.CompletedProcess:
    command = [sys.executable, "-X", "faulthandler", "-c", CHILD, str(threads), str(each)]
    return subprocess.run(command, env=env, capture_output=True, text=True)


stub = ThreadingHTTPServer(("127.0.0.1", 0), StubModel)
threading.Thread(target=stub.serve_forever, daemon=True).start()
url = f"http://127.0.0.1:{stub.server_port}/v1"
print(f"openminion {version('openminion')}, {THREADS} threads")

# 1. One agent after another: what each first run leaves on disk.
env = new_home(url)
before = snapshots(env)
agents(env, 1, 3)
new = [path for path in snapshots(env) if path not in before]
print(f"3 agents, one after another: {len(new)} new snapshot files, {sum(p.stat().st_size for p in new)} bytes")
for folder in sorted({path.parent for path in new}):
    print(f"  {folder.relative_to(env['OPENMINION_HOME'])}")

# 2. Agents first running at the same time, from two threads of one process.
failed = total = killed = broken = 0
for trial in range(1, TRIALS + 1):
    env = new_home(url)
    done = agents(env, THREADS, RUNS_EACH)
    outcomes = collections.Counter()
    for line in done.stdout.splitlines():
        count, _, outcome = line.partition("\t")
        outcomes[outcome] += int(count)
    total += THREADS * RUNS_EACH
    failed += THREADS * RUNS_EACH - outcomes["ok"]
    print(f"trial {trial}: exit code {done.returncode}, {outcomes['ok']} of {THREADS * RUNS_EACH} runs answered")
    for outcome, count in outcomes.most_common():
        if outcome != "ok":
            print(f"  {count} x {outcome}")
    if done.returncode < 0:
        killed += 1
        fatal = [n for n, line in enumerate(done.stderr.splitlines()) if "Fatal Python error" in line]
        for line in done.stderr.splitlines()[fatal[0]:fatal[0] + 14] if fatal else []:
            print(f"  | {line}")
    after = agents(env, 1, 1).stdout.strip().replace("\t", " x ")  # is the home still usable?
    broken += "1 x ok" not in after
    print(f"  one more agent in the same home afterwards: {after or 'no answer'}")
print(f"runs that failed: {failed} of {total}; processes killed by a signal: {killed} of {TRIALS}; "
      f"homes unusable afterwards: {broken} of {TRIALS}")
```

## Output

```
openminion 0.1.27, 2 threads
3 agents, one after another: 6 new snapshot files, 417792 bytes
  .openminion/authored_tools/store.sqlite.bak
  .openminion/policy/policy.db.bak
trial 1: exit code 0, 76 of 80 runs answered
  3 x RuntimeError: Alembic upgrade failed for module 'policy': 'config'
  1 x RuntimeError: Alembic upgrade failed for module 'authoring': 'config'
  one more agent in the same home afterwards: 1 x ok
trial 2: exit code -10, 0 of 80 runs answered
  | Fatal Python error: Bus error
  | 
  | Current thread 0x0000000170f67000 (most recent call first):
  |   File ".../site-packages/openminion/modules/storage/migrations/runner.py", line 522 in _update_sqlite_metadata_after_migration
  |   File ".../site-packages/openminion/modules/storage/migrations/runner.py", line 426 in _update_metadata_after_migration
  |   File ".../site-packages/openminion/modules/storage/migrations/runner.py", line 282 in _migrate_impl
  |   File ".../site-packages/openminion/modules/storage/migrations/runner.py", line 224 in migrate
  |   File ".../site-packages/openminion/modules/storage/migrations/alembic.py", line 80 in run_module_alembic_migrations
  |   File ".../site-packages/openminion/modules/policy/storage/migrations/__init__.py", line 17 in run_migrations
  |   File ".../site-packages/openminion/modules/policy/runtime/service.py", line 160 in with_sqlite
  |   File ".../site-packages/openminion/modules/policy/runtime/action_policy.py", line 104 in build_action_policy_service
  |   File ".../site-packages/openminion/api/core/infrastructure.py", line 300 in _build_ops_services
  |   File ".../site-packages/openminion/api/core/infrastructure.py", line 234 in _build_agent_infrastructure
  |   File ".../site-packages/openminion/api/core/infrastructure.py", line 189 in build_runtime_infrastructure
  one more agent in the same home afterwards: 1 x ok
trial 3: exit code 0, 74 of 80 runs answered
  4 x RuntimeError: Alembic upgrade failed for module 'authoring': 'config'
  1 x RuntimeError: Alembic upgrade failed for module 'policy': 'config'
  1 x RuntimeError: Alembic upgrade failed for module 'policy': Can't locate revision identified by '0002_blockchain_confirmations
  one more agent in the same home afterwards: 1 x ok
trial 4: exit code 0, 75 of 80 runs answered
  3 x RuntimeError: Alembic upgrade failed for module 'policy': 'script'
  2 x RuntimeError: Alembic upgrade failed for module 'authoring': 'script'
  one more agent in the same home afterwards: 1 x ok
runs that failed: 95 of 320; processes killed by a signal: 1 of 4; homes unusable afterwards: 0 of 4
```

The numbers change from run to run, because it is a race. In every run of the script so far at least one of the four trials had failed runs. In an earlier run of the same loop one home was left unusable: 76 of the 80 runs, and every agent started in that home afterwards, failed with `DbIdentityError: application_id mismatch for module 'policy': expected 1330446341, found 1330446352`.

## Expected and actual

Expected: agents that first run at the same time in one process each build their runtime and answer.

Actual: some raise `RuntimeError`, a module's database can end up with another module's migration or identity, and the process can die.

## Cause, as far as we can tell from the code

- `run_module_alembic_migrations` (`modules/storage/migrations/alembic.py`) runs `MigrationRunner.migrate(target="head")` on every call, and `_apply_alembic_upgrade` runs Alembic's `command.upgrade`. Alembic's `context` is one proxy for the whole process, so two upgrades at once, for two modules or two threads, replace it under each other. That fits the `'config'` and `'script'` errors and one module's revision being looked up among another module's scripts.
- On any exception `_migrate_impl` restores the snapshot: `restore_snapshot` (`backup.py`) copies it and calls `replace()` on the live database file. Other connections are still open on the old file, and its `-wal` and `-shm` files stay in place for the new one. The macOS crash reports show the killed thread in SQLite's `walIndexAppend` with `FS pagein error`, and a second thread of the same process inside `unixShmMap` extending the `-shm` file for a connection it had just opened: the shared-memory index was cut short under a connection that was writing to it.

The second point is our reading of the crash reports and the code, not something we traced step by step.

## Impact

An application cannot run two agents at once in one process without an intermittent failure. In our application (a job worker with two threads) the process was killed by SIGBUS in 5 of 85 runs of a 20-second demo. The failures that raise can be retried; the kill and the home left with the wrong `application_id` cannot.

## Suggested fix

- Hold one process-wide lock around `run_module_alembic_migrations`, and a file lock beside each database for other processes that use the same home.
- Do not replace a live database file on rollback while connections may be open on it.
- Skipping the migration when the database is already at head (#1125) would make this rare, but a real migration would still race.

---

## Our notes (not part of the issue)

- Reproduction: [repro/u8_concurrent_agent_start.py](repro/u8_concurrent_agent_start.py). Canaries: `test_u8_agents_first_running_at_the_same_moment_break_each_other` and `test_u8_every_agents_first_run_leaves_two_database_snapshots` in `tests/canaries/test_agent_start.py`.
- What Outlast does about it: `outlast.agent_turn.starting()` builds one agent runtime at a time (a lock inside the process, a file lock in the OpenMinion home between processes) before the turn, and the turn itself runs outside the lock. Tests: `tests/unit/test_turn_start.py`, `test_turns_started_from_three_threads_at_once_all_answer`. Before it, 8 of 120 turns from three threads failed; after it, none, and the demo ran 100 times without the office dying.
- It uses the private `Agent._ensure_runtime`. If that method goes away, Outlast runs the whole turn under the lock instead, and the canary says so.
- How we found it: CI on ubuntu-latest timed out once in the demo. The office child process had died with no traceback. macOS crash reports for five such deaths all show SIGBUS in `walIndexAppend`.
- Evidence for #1125, if a comment there is wanted: our three offline measurement runs made 2,847, 3,548 and 4,366 agent turn attempts and left exactly that many snapshot pairs plus the one from setup: 396 MB, 494 MB and 608 MB (139,264 bytes per first run). The whole home grew to 1.08, 1.34 and 1.64 GB; `telemetry/telemetry.db` was 458 MB of the first.
- Search before filing: "Alembic upgrade failed", "application_id mismatch", "Bus error", "concurrent" in openminion/openminion on 2026-12-18 found #1125 (snapshots, open) and nothing about two agents starting together.
