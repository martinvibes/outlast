# Demo video: shot list

About three minutes. Everything on screen runs offline, so it can be recorded anywhere. Say plainly at the end that the live runs have not been made.

| Time | On screen | Say |
| --- | --- | --- |
| 0:00 | The first paragraph of [README.md](README.md) | Cortensor's own public statistics show about half of all Portal requests failing in a week. OpenMinion's Portal preset sends each request once. By arithmetic on those figures a script that needs five answers in a row finishes about one run in eight; in our offline replay, 11 of 120 did. |
| 0:20 | Terminal: `make demo` | This is the whole application on one machine: two services over OpenMinion A2A, real agent turns, and a stand-in model that fails half its requests on purpose. |
| 0:35 | Act 1, the line `office killed with SIGKILL` | Four reports are in flight and I kill the office process. No clean-up code runs. |
| 0:50 | Act 2, `already received, not sent twice` and the `recorded:` lines | Staff keep reporting while it is down. It comes back, picks up where it stopped, and the message that was delivered twice is recorded once. |
| 1:10 | Act 3, the owner lines | The first reader misread a price. Code notices that 4,800 is not in the message and that the second reading disagrees, so the owner is asked, and denies it. |
| 1:30 | `What happened` and `PASS` | Seven reports should be in the ledger. Seven are, each exactly once. The owner's two decisions are what was recorded. The saved turn was not run again after the kill. These lines are counted from the ledger and the job store, and the run fails if any is off. |
| 1:45 | [docs/results/long-brief-offline.md](docs/results/long-brief-offline.md), the first table | The same five-turn job run three ways, 120 times. Plain script: 11 finish. Restarted from the top, the simplest retry: 113, with 13,576 requests. As an Outlast job: all 120, with 1,790. A script that retries each turn itself would send about as many as the job; it would lose its answers when the process stops. |
| 2:10 | [docs/results/chaos-offline.md](docs/results/chaos-offline.md), the first table | 3,000 jobs under kills, freezes and cut links. Stock A2A jobs retried the plain way record 55 %. Outlast records all of them once. A careful hand-built layer does too; Outlast needs 20 % fewer requests. |
| 2:30 | Terminal: `uv run python docs/upstream/repro/u8_concurrent_agent_start.py` (start it before recording; it takes a minute) | Building this turned up eight things to report about OpenMinion, each with a reproduction. We found no report of this one: two agents that start at the same moment can kill the process. |
| 2:50 | The `Not done` section of [README.md](README.md) | What is missing: runs against the live Portal and Groq. The commands are ready and need a key. |
