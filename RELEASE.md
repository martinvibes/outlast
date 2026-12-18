# Release notes: Outlast

## v0.1.0 (2026-12-18)

First release. Built for Cortensor Hackathon #5 on `openminion==0.1.27`, Python 3.12. MIT.

- **Outlast library.** Durable jobs in SQLite: workflows of checkpointed steps, a worker with retry budgets and backoff, exactly-once effects, approvals that survive restarts, one worker per store.
- **Agent turns as steps.** `ctx.agent_turn(...)` runs an OpenMinion `Agent` turn, records it, sorts its failure into "try again", "ask differently" or "give up", and builds one OpenMinion runtime at a time through the public `APIRuntime` (a workaround for an OpenMinion bug found on the way, U8).
- **Two services over OpenMinion A2A.** Submit, status and cancel as direct A2A calls with idempotency keys and a bearer token; an outbox and a deliverer on the sending side.
- **Offline benchmark** of 3,000 jobs under kills, freezes and link cuts, against two ways of using stock A2A background jobs.
- **`long_brief`**: a five-turn agent run as a plain script, a script in a retry loop and an Outlast job, behind the Cortensor Portal preset, offline.
- **Farmhand**: a farm ledger from staff reports in English and Pidgin, with two readings, code checks, owner approval and a one-command demo that kills the office in the middle.
- **Findings about OpenMinion 0.1.27**: what worked, what broke and what should improve, with eight drafted upstream reports, their reproductions and canary tests.
- **Secrets stay out of the job store.** Error text is cleaned of secret values before it is stored.
- Not in this release: runs against a live provider, a chat front end, deployment on two machines.
