# Live runs: Groq and Cortensor Portal

Everything in this repository runs offline with no keys. This page is for the runs that need a real provider. As of 2026-12-18 **none of them has been run**: the results pages for them do not exist yet, and nothing in the repository stands in for them.

## Keys

```bash
cp .env.example .env        # .env is in .gitignore; never commit it
# fill in CORTENSOR_API_KEY and GROQ_API_KEY
set -a; . ./.env; set +a    # load them into this shell only
```

Each provider gets its own OpenMinion home inside the run folder. Your own OpenMinion configuration is never read or changed. OpenMinion reads the key from the environment; setup and a turn that answers do not write it to disk. One case can: if a provider repeats the key in an error message, OpenMinion keeps that message in its state files in the run's home (`state/openminion.db`, `state/brain/sessions.db`). Outlast's own files are cleaned of it. Treat a run folder that has seen authentication errors as holding the key, and do not share its `home/`.

| Profile | Preset | Model | Key | Longest turn |
| --- | --- | --- | --- | ---: |
| `groq` | `groq` | `openai/gpt-oss-20b` | `GROQ_API_KEY` | 180 s |
| `portal` | `cortensor-portal` | `oss-20b` | `CORTENSOR_API_KEY` | 900 s |
| `portal-gemma4` | `cortensor-portal` | `gemma4` | `CORTENSOR_API_KEY` | 900 s |

Groq serves the same open weights as the Portal's `oss-20b`. It is the control: what Groq gets right and the Portal does not is the network, not the model.

## 1. Does the provider answer? (one request, seconds)

```bash
uv run python -m examples.long_brief --provider groq --preflight
uv run python -m examples.long_brief --provider portal --preflight
uv run python -m examples.long_brief --provider portal-gemma4 --preflight
```

Exit 0 and `preflight: <model> is offered` means the key works and the model is there. Exit 2 names what is wrong: the key variable that is missing, or the models the provider does offer.

## 2. The five-turn brief, as a plain script and as an Outlast job

```bash
uv run python -m examples.long_brief --provider groq --runs 20 --out runs/long_brief/groq
uv run python -m examples.long_brief --provider portal --runs 20 --out runs/long_brief/portal
uv run python -m examples.long_brief --provider portal-gemma4 --runs 20 --out runs/long_brief/portal-gemma4
```

- Live, two ways are run by default: `one_shot` (five turns in a row, the first failure ends it) and `durable` (the same five turns as an Outlast job). Add `--modes one_shot,restart,durable` to also run the restart loop; on a failing provider it makes many requests.
- Every model request goes through a local counting relay, so the report's request counts, failure causes and request times are what was on the wire.
- A run can be stopped with Ctrl-C and continued: the commands above name their folder with `--out`, so the same command typed again carries on where it stopped. (Without `--out` every run gets a new folder named after the time, and the stop message says which `--out` to add.) A run folder refuses to continue under different settings.
- Requests: a brief is five turns of two requests each on the lean profile, so 20 briefs cost at least 200 requests per way, plus one turn for every failure in the durable way. On the Portal, whose public statistics show a median request time of about 18 s and a tail past 400 s, plan for hours, not minutes.
- Output: `report.md` and `report.json` in the run folder. `runs/` is not committed. To publish a result, copy `report.md` to `docs/results/long-brief-<provider>.md` and `report.json` beside it.

## 3. Reading accuracy on the 30 farm messages

```bash
uv run python -m examples.farmhand accuracy --provider groq
uv run python -m examples.farmhand accuracy --provider portal
```

One reading of each fixture message by the first reader. A turn that fails is tried again, up to four times with five seconds between, so the table measures the reader and not the provider's failures; it says how many messages needed more than one try. The table says how many were read exactly, how many differently, and of those how many code alone would have stopped. Thirty turns per provider, plus the tries that failed.

## 4. The office service against a real model

```bash
export OUTLAST_A2A_TOKEN="$(python -c 'import secrets; print(secrets.token_hex(24))')"
uv run python -m examples.farmhand office --dir runs/office --provider portal --port 18790
```

`--provider` builds an OpenMinion home for that provider under `runs/office/home`. The office listens on 127.0.0.1 only and refuses to start without a token. A sender reaches it with `outlast.a2a_adapter.A2AClient` and an `outlast.outbox.Outbox`, as [examples/farmhand/demo.py](../../examples/farmhand/demo.py) does. The Telegram bots and the two-machine deployment of the design (sections 8.2, 8.4 and M6 to M8) are not built: see [STATUS.md](../../STATUS.md).

## Disk

OpenMinion 0.1.27 leaves two database snapshots in its home at every agent's first run (139 KB together, upstream issue #1125) and its `telemetry.db` grows with every turn. Here a home grew by about 380 KB per agent turn: over 1 GB after 2,847 turns. Outlast does not delete OpenMinion's files. To remove snapshots older than a week from a home:

```bash
find runs/office/home/.openminion -path '*.bak/*.sqlite' -mtime +7 -delete
```

## What to check before quoting a number

- The report's first lines say which provider, model, preset and settings produced it. Quote them with the number.
- A live run measures one provider on one day. The Portal's own hourly failure share ranged from under 5% to over 70% in the week of public statistics kept in `research/`.
