# Pull request to cortensor/community-projects

Not opened yet. Fill in the two marked lines, then paste. The folder `apps/outlast/` is this repository at the release commit:

```bash
git archive --prefix=apps/outlast/ HEAD | tar -x -C <path to your community-projects checkout>
```

**Title**

```text
[Hackathon #5] feat(apps): add outlast (v0.1.0, MIT, openminion==0.1.27)
```

**Body** (between the two rules)

---

Adds **Outlast** (`apps/outlast`): durable agent jobs for the OpenMinion 0.1 Python SDK, and **Farmhand**, a farm-ledger agent built on it. Entry for Cortensor Hackathon #5.

- Standalone repository: https://github.com/martinvibes/outlast
- DoraHacks: Cortensor Hackathon #5 (#2418), BUIDL "Outlast" <!-- add the link -->
- Demo video: `apps/outlast/docs/demo/outlast-demo.mp4` <!-- add once recorded -->
- SDK workflow: `apps/outlast/SDK_WORKFLOW.md`
- Building blocks tested: `apps/outlast/BUILDING_BLOCKS_TESTED.md`
- What we learned: `apps/outlast/WHAT_WE_LEARNED.md`

## What it does

Cortensor's public Portal statistics for the week to 2026-12-17 show 54.0 % of 3,076 requests failing, and OpenMinion's `cortensor-portal` preset sends each request once. By arithmetic on that week's hourly figures, a script that needs five answers in a row finishes about one run in eight; in our offline replay of those rates, 11 of 120 finished (not yet measured on the live Portal).

Outlast makes each OpenMinion agent turn a checkpointed step of a job in SQLite. The job survives failed requests, hung turns, a killed process, a restart, a cut link between two services, and a person who takes hours to approve something. A turn whose answer was saved is not asked again, and a result is written exactly once. Two services talk over OpenMinion A2A direct calls.

Farmhand is the application on top: staff of a poultry farm report in English or Nigerian Pidgin, two OpenMinion agents read each report independently, code checks every number against the message, the owner approves what code could not confirm, and the ledger is written once.

## Run it

```bash
cd apps/outlast
uv sync       # Python 3.12, everything pinned
make demo     # about 30 seconds; no key, no account, no network
```

The demo runs two services over A2A with real OpenMinion agent turns against a stand-in model that fails half its requests, kills the office with SIGKILL in the middle of the work, and ends with checks computed from the ledger and the job store: 7 reports should be recorded, 7 are, each exactly once; the owner's decisions are what was recorded; no saved turn ran again. The run fails if any is off.

## Measured (offline, stand-in model; no live run yet)

| A five-turn agent, 120 runs, `cortensor-portal` preset | Finished | Model requests |
| --- | ---: | ---: |
| Plain script | 11 | 393 |
| Script restarted from the top after each failure | 113 | 13,576 |
| Outlast job | 120 | 1,790 |

Restarting from the top is the simplest retry: a script that retries each turn itself would send about as many requests as the job, but would lose its answers when its process stops.

3,000 jobs between two services under kills, freezes and link cuts: stock A2A background jobs retried under the same key recorded 1,665 exactly once; Outlast recorded 3,000 of 3,000, none twice. A careful hand-built layer on stock jobs also reached 3,000; against it Outlast used 20 % fewer model requests.

## Findings worth maintainer eyes

Each has a standalone reproduction in `docs/upstream/repro/` and a canary test that fails once a release fixes it (`make canaries`). None has been filed upstream yet.

1. **Agents whose first runs overlap in one process break each other** (we found no report of it): OpenMinion runs its storage migrations at each agent's first run with no lock. Runs fail with `Alembic upgrade failed`, a home was left unusable once, and the process can die with SIGBUS inside SQLite. In the recorded run of the reproduction 95 of 320 agent runs failed and one of four processes was killed. We also tried the fix we propose (one lock around the migrations) and report what it cures and what remains. `docs/upstream/U8-concurrent-agent-start.md`
2. **A2A background jobs lose work in five ways** (we found no report of four of them): a reused key returns the old job whatever the arguments or sender; a running job gets no heartbeat; read-only `a2actl` commands can fail another process's job; a failed or killed job is final for its key; queued jobs are lost on restart. Direct calls do not have these problems.
3. **The Portal preset does not retry**, on purpose and with a stated reason. We did not find what that costs an agent of several turns in the preset's notes or the documentation we read; the table above is our offline measurement.
4. **One turn is two or three model requests, and eight after one tool call.**
5. **`output_type` validates the reply but never shows the model the schema** (already upstream as #853).
6. **A provider's error text is stored as it came.** When a stand-in provider repeated the key in a 401, the key was in the `ProviderError` message and in two of OpenMinion's state files in the home. Outlast removes secret values from the error text it stores.

## Honest scope

- Everything above ran offline against a stand-in model. No run against the live Portal, Gemma4 or Groq has been made: no key was available. The profiles, preflight and commands are ready (`docs/runbooks/live.md`).
- No chat front end: the demo scripts the staff messages.
- The two services ran as two processes on one machine.

## Checklist

- [x] OpenMinion 0.1 SDK as a meaningful part of the runtime (`Agent` turns with typed output, sessions and timeouts; A2A calls between two services)
- [x] One useful, repeatable workflow (a staff report becomes ledger rows, exactly once)
- [x] Public source repository, README with setup and run instructions
- [x] Working example, one command, runs in CI
- [ ] Demo video, 1 to 5 minutes
- [x] Building Blocks Tested and What We Learned notes
- [x] More than 600 tests, MIT licence, STATUS.md, RELEASE.md, PROJECTS.yml

AI disclosure: developed with AI assistance. All farm data in the demo is synthetic.

---
