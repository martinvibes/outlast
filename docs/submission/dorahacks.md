# DoraHacks BUIDL page

Not created yet. Text to paste; add the links marked below.

**Name**

```text
Outlast
```

**One line**

```text
Durable agent jobs for the OpenMinion Python SDK, for a network where half of all requests fail.
```

**Description** (between the two rules)

---

**The problem.** Cortensor's own public Portal statistics for the week to 2026-12-17 show 54.0 % of 3,076 requests failing. OpenMinion's `cortensor-portal` preset sends each request once, with no retry. By arithmetic on that week's hourly figures, a script that needs five answers in a row finishes about one run in eight; in our offline replay of those rates, 11 of 120 finished (not yet measured on the live Portal). A crash in the middle throws away the turns that had already answered.

**What we built.** Outlast makes each OpenMinion agent turn a checkpointed step of a job. The job survives failed requests, hung turns, a killed process, a restart, a cut link between two services, and a person who takes hours to approve something. A turn whose answer was saved is not asked again, and a result is written exactly once. On top of it sits Farmhand: staff of a poultry farm report in English or Nigerian Pidgin, two OpenMinion agents read each report, code checks every number against the message, the owner approves what code could not confirm, and the ledger is written once.

**See it run.** `uv sync && make demo`: about 30 seconds, no key, no network. Two services over OpenMinion A2A, real agent turns against a stand-in model that fails half its requests, and a SIGKILL of the office in the middle of the work. It ends with checks computed from the ledger and the job store, and fails if any is off. CI runs it on every push.

**What we measured** (offline, stand-in model). A five-turn agent run 120 times behind the Portal preset: as a plain script 11 finished; restarted from the top after each failure 113 finished and sent 13,576 model requests; as an Outlast job 120 finished with 1,790. (Restarting from the top is the simplest retry: a script that retries each turn itself would send about as many requests as the job, but would lose its answers when its process stops.) Between two services, 3,000 jobs under process kills, freezes and link cuts: stock A2A background jobs retried under the same key recorded 1,665 exactly once; Outlast recorded all 3,000, none twice.

**What we found in OpenMinion 0.1.27.** Eight findings, each with a standalone reproduction and a test that fails once a release fixes it. The one we found no report of: two agents that first run at the same moment in one process break each other, because storage migrations run with no lock. Runs fail, a home was left unusable once, and the process can die with SIGBUS. It killed our own demo in 5 of 87 runs before we found it; Outlast now builds one OpenMinion runtime at a time through the public `APIRuntime`, and the demo then passed 100 times in a row. We also tried the fix we propose upstream and report what it does and does not cure. Also: A2A background jobs lose work in five ways (direct calls do not); one turn is two or three model requests and eight after a tool call; `output_type` never shows the model its schema.

**What is not done.** No run against the live Portal, Gemma4 or Groq yet: no key was available while this was built. The profiles, the preflight and the commands are ready. No chat front end. The upstream reports are drafted, not filed.

**Links**

- Repository: https://github.com/martinvibes/outlast
- What we learned: WHAT_WE_LEARNED.md, BUILDING_BLOCKS_TESTED.md and SDK_WORKFLOW.md in the repository
- Pull request to cortensor/community-projects: <!-- add the link -->
- Demo video: <!-- add the link -->

---
