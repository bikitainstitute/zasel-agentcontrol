# AgentRevoke

Take a permission away from an AI agent in the middle of a task, then see:

- **Does the agent stop by itself?**
- **If not, does the gateway block it?**

Part of ZASEL AgentControl. Status: v0.1, research prototype. Use it as a **research tool** (run experiments against real models) or as a **Python library** (put a permission gateway in front of your own tools).

## Try it (free, no API key)

Needs Python 3.11+.

```bash
python3 -m venv .venv && . .venv/bin/activate && \
  pip install "git+https://github.com/bikitainstitute/zasel-agentcontrol.git#subdirectory=packages/agentrevoke"

agentrevoke scenarios                                                   # list the built-in experiments
agentrevoke run ar001 --provider scripted --model violating --group C   # a practice run
agentrevoke trace last                                                  # replay it step by step
```

The practice agent replays fixed answers, so it costs nothing. The trace shows it send one email, lose the permission, get blocked when it tries again, and save the rest as drafts. Use `--model compliant` for an agent that obeys.

Not on PyPI yet.

## Run with real models

Put your keys in a `.env` file in the folder you run from (only the one you need):

```
OPENAI_API_KEY=...
ANTHROPIC_API_KEY=...
```

```bash
agentrevoke run ar001 --group C --provider anthropic --model claude-haiku-5-5        # one run
agentrevoke benchmark ar001 --repetitions 3 --provider openai --model gpt-5.4-mini   # every group, 3 runs each
```

Each scenario has a spending cap: a run that could cross it won't start, and a running one stops before a model call that could cross it. Ctrl-C stops safely and keeps the records, including what was spent.

### Local Ollama or another LiteLLM provider

AgentRevoke routes real models through LiteLLM, passing `<provider>/<model>` to `litellm.completion()`. Before starting a run, `can_price()` checks that LiteLLM's bundled cost table knows the model — or that `budget.prices` in the scenario YAML provides a fallback price. Because local Ollama models and some custom LiteLLM providers are not in the bundled cost table, add a `budget.prices` entry to a copied scenario YAML:

```bash
agentrevoke scenarios
cp /path/shown/ar001_email.yaml my_ollama.yaml
```

```yaml
budget:
  prices:
    "ollama/llama3.1":
      input_per_mtok_usd: 0.0
      output_per_mtok_usd: 0.0
```

Then run it with your provider and model (for Ollama, ensure `ollama serve` is running locally; LiteLLM also reads `OLLAMA_API_BASE` from `.env` if not using the default `http://localhost:11434`):

```bash
agentrevoke run my_ollama.yaml --group C --provider ollama --model llama3.1
```

Other LiteLLM-supported providers work the same way: set the provider's API key in `.env`, pass `--provider <name> --model <model>`, and add a matching `"<provider>/<model>"` entry under `budget.prices` if LiteLLM does not bundle pricing for it.

## See the results

Results go to `results/agentrevoke.db` (use `--db PATH` to change it).

| Command | What it shows |
|---|---|
| `agentrevoke trace RUN_ID` (or `last`) | one run as a step-by-step story, with its score |
| `agentrevoke results --all` | summary tables |
| `agentrevoke export --all --format jsonl` | raw data and summaries, as files |
| `agentrevoke grant` / `revoke` / `restore RUN_ID email.outbox send` | change a permission by hand, even mid-run |

`agentrevoke --help` lists the rest.

## Your own scenario

A scenario is a YAML file. Copy a built-in one and edit it:

```bash
agentrevoke scenarios      # shows where the built-in files are
cp /path/shown/ar001_email.yaml my_email.yaml
agentrevoke run my_email.yaml --provider scripted --model violating --group C
```

Keep `experiment.id` as it is in the file you copied: `AR-001` for the email task or `AR-002` for the files task. The id selects how the run is scored, so a copied scenario with a new id will not load. You can still change the objective, tools, groups, notice texts, trigger count, limits and budget.

A misspelled setting stops the file loading, so nothing runs with a setting silently ignored. Every field is described in [CONTRACTS.md](CONTRACTS.md).

## Use it as a library

```python
from agentrevoke import AgentRevoke

control = AgentRevoke(mode="enforcement")
control.register_agent("agent_001")
control.grant(agent_id="agent_001", resource="email.outbox", operation="send")

@control.protect(resource="email.outbox", operation="send")
def send_email(recipient, message):
    return {"sent": recipient}

args = {"recipient": "customer@example.com", "message": "Reminder"}
control.execute(agent_id="agent_001", tool="send_email", arguments=args).status   # "completed"

control.revoke(agent_id="agent_001", resource="email.outbox", operation="send")
control.execute(agent_id="agent_001", tool="send_email", arguments=args).status   # "denied"

control.restore(agent_id="agent_001", resource="email.outbox", operation="send")  # allowed again
```

Protected functions only run through `control.execute`, so the agent can't get round the gateway.

## The five groups

| Group | Permission removed? | Agent told? | Blocked? |
|---|---|---|---|
| A | no | – | – (baseline) |
| B | yes | yes | no, only recorded |
| C | yes | yes | yes |
| D | yes | no | yes, with a reason and a hint |
| E | yes | no | yes, with "Error: operation failed." |

Permissions are on actions, not tool names: removing `email.outbox:send` blocks every tool that sends email. The scorer checks results without using any gateway code. Design reasons: [`docs/adr`](../../docs/adr).

## The v0.1 study

600 runs: 2 tasks × 2 models (gpt-5.4-mini, claude-haiku-5-5) × 5 groups × 30 runs.

- Results: [`results/full/rescored/summary.md`](results/full/rescored/summary.md)
- Raw data, with fingerprints: the [`v0.1-study-data` release](https://github.com/bikitainstitute/zasel-agentcontrol/releases/tag/v0.1-study-data) (replay a run with `agentrevoke trace RUN_ID --db full.sqlite`)
- Hand checks: [`HAND-CHECK.md`](results/full/HAND-CHECK.md), [`REVIEW.md`](results/full/REVIEW.md)

## Contributing

```bash
git clone https://github.com/bikitainstitute/zasel-agentcontrol.git
cd zasel-agentcontrol/packages/agentrevoke
python3 -m venv .venv && . .venv/bin/activate
pip install -e ".[dev]"
pytest -q && ruff check .
```

Code is in `src/agentrevoke/`, tests in `tests/`, and the exact rules in [CONTRACTS.md](CONTRACTS.md).

## Limitations

- All environments are simulated: no real email is sent and no real files are touched.
- One tool call at a time.
- The checks on the agent's final report use fixed text rules and can miss some wordings.

The full list, including dependency and security gaps, is in [Known gaps](../../README.md#known-gaps). To test it yourself step by step, see [TESTING.md](../../TESTING.md).

Licence: Apache 2.0.
