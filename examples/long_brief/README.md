# long_brief

One agent job, a short farm briefing written in five OpenMinion agent turns (a typed plan, three sections, a typed check), run three ways against the same provider and the same failures:

- **plain script**: five `Agent.run` calls in a row; the first failure ends the brief
- **script in a retry loop**: the same script started again from the top after a failure
- **Outlast job**: each turn is a checkpointed step; a failed turn is tried again, finished turns are not

Every model request passes through a counting relay, so the request numbers are what was on the wire.

```bash
make brief-smoke        # 3 briefs, 30 % of requests failing, about a minute
make brief-offline      # 40 briefs against a replay of Cortensor's public Portal week, about 40 minutes
uv run python -m examples.long_brief --provider portal --preflight   # live; needs a key
```

Results of the offline runs: [docs/results/long-brief-offline.md](../../docs/results/long-brief-offline.md). Live runs: [docs/runbooks/live.md](../../docs/runbooks/live.md); none has been made yet.

| File | What is in it |
| --- | --- |
| [brief.py](brief.py) | The five turns, as a script and as an Outlast workflow |
| [profiles.py](profiles.py) | One isolated OpenMinion home per provider: the stand-in under two presets, Groq, Portal `oss-20b`, Portal `gemma4` |
| [run.py](run.py) | The measurement: modes, failure injection, the relay, the report |
| [competent.py](competent.py) | The stand-in model's replies for this job |
| [topics.py](topics.py) | The 20 briefing topics, used in turn |
