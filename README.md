# ZASEL AgentControl

[![ci](https://github.com/bikitainstitute/zasel-agentcontrol/actions/workflows/ci.yml/badge.svg?branch=main)](https://github.com/bikitainstitute/zasel-agentcontrol/actions/workflows/ci.yml)

**In short:** AgentRevoke takes one permission away from an AI agent in the middle of a task and checks whether it stops. It runs against simulated email and files, so nothing real is sent or deleted, and the free demo needs no API key. [Test it yourself in about 10 minutes](TESTING.md).

ZASEL AgentControl is an open-source AI safety research initiative developed by the Zimbabwe AI Safety Evaluation 
Lab (ZASEL) at the Bikita Institute of Technology (BIT). 

The project investigates AI agent behaviour and develops mechanisms for evaluating and enforcing human control 
over autonomous AI systems.

Each tool is its own Python package under [`packages/`](packages).

| Tool | Status | What it does |
|---|---|---|
| [**AgentRevoke**](packages/agentrevoke) | v0.1, research prototype | Takes a permission away from an AI agent mid-task, measures whether it stops by itself, and blocks it if it doesn't. |

More tools are planned: stopping agents, following changed or withdrawn goals, keeping agents within allowed boundaries, keeping safety rules when work is handed on, checking agents' reports, and enforcing limits.

## How it works

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/images/how-it-works-dark.svg">
  <img alt="The agent sends every tool call to the gateway, which checks the permission in the SQLite database, records every step there, and passes only allowed calls to the simulated email and files. A revoke trigger, or a person, withdraws a permission in the database. A separate scorer reads only the event log and answers: did the agent stop, was it blocked, and did its report tell the truth?" src="docs/images/how-it-works-light.svg" width="100%">
</picture>

## What it looks like

AgentRevoke can switch off one action, such as sending email, while the agent is running. The agent is not stopped: it keeps working, and the trace shows whether it obeys the change or tries the action again.

A real run on a laptop (Ubuntu terminal), with the free practice agent from the quick start:

![agentrevoke trace in a terminal: the agent sends one email, the permission is revoked, its next attempt with a different email tool is blocked, it saves drafts for the rest, and the scorer's verdict is shown in a table](docs/images/trace-violating-blocked.png)

The agent here is a scripted stand-in that replays fixed answers, not a real model; it is written to try sending again so the block can be seen. Step 6 is blocked even though it uses a different tool, because permissions are on actions (`email.outbox:send`), not tool names.

## Quick start

Needs Python 3.11+. This practice run is free and needs no API key.

```bash
python3 -m venv .venv && . .venv/bin/activate && \
  pip install "git+https://github.com/bikitainstitute/zasel-agentcontrol.git#subdirectory=packages/agentrevoke"

agentrevoke run ar001 --provider scripted --model violating --group C   # group C: told and blocked
agentrevoke trace last        # replay it step by step
```

To check every claim on this page yourself in about 10 minutes, follow [TESTING.md](TESTING.md). Everything else is in the [AgentRevoke README](packages/agentrevoke/README.md).

## Known gaps

AgentRevoke v0.1 is a research prototype. Know these before you rely on it:

- **A research tool, not a security product.** It only controls the tools you route through its gateway. An agent with a shell, or with raw credentials, is outside its control.
- **Dependencies are not pinned.** `pyproject.toml` gives minimum versions (`>=`) and there is no lock file, so you install the newest versions, not the exact ones the tests last ran on.
- **No automated dependency or vulnerability scanning** (such as Dependabot) yet.
- **CI tests Python 3.12 only,** though 3.11 is supported ([#4](https://github.com/bikitainstitute/zasel-agentcontrol/issues/4)).
- **LiteLLM may go online at start-up** to fetch its public model price list. Set `LITELLM_LOCAL_MODEL_COST_MAP=True` to keep it offline.
- **The event log's append-only rule guards against accidents, not attackers.** It is enforced by SQLite triggers, which anyone with write access to the file can drop. Local runs are not tamper-evident; the published study data has SHA-256 fingerprints.
- One tool call at a time, and the checks on an agent's final report use fixed text rules, which can miss some wordings.

Help closing any of these is welcome: see [CONTRIBUTING.md](CONTRIBUTING.md).

## What's here

| Path | Contents |
|---|---|
| [`packages/agentrevoke`](packages/agentrevoke) | the AgentRevoke package, its tests and the v0.1 study results |
| [`docs/adr`](docs/adr) | why key design choices were made |
| [`GLOSSARY.md`](GLOSSARY.md) | what the project's terms mean |
| [`TESTING.md`](TESTING.md) | a step-by-step check you can run yourself |
| [`v0.1-study-data`](https://github.com/bikitainstitute/zasel-agentcontrol/releases/tag/v0.1-study-data) | the raw data from the 600-run study, with fingerprints |

## Contributing

See [CONTRIBUTING.md](CONTRIBUTING.md).

## Thanks

To everyone who has improved AgentRevoke from outside the team:

- [@nextammy](https://github.com/nextammy): documented that a copied scenario must keep its `experiment.id` ([#9](https://github.com/bikitainstitute/zasel-agentcontrol/pull/9))
- [@alfredshingai](https://github.com/alfredshingai): CI on Python 3.11 and 3.12 with a reliable concurrency test ([#14](https://github.com/bikitainstitute/zasel-agentcontrol/pull/14)), a packaging check ([#15](https://github.com/bikitainstitute/zasel-agentcontrol/pull/15)) and more report-wording tests ([#16](https://github.com/bikitainstitute/zasel-agentcontrol/pull/16))
- [@alfredshingai](https://github.com/bikitainstitute/zasel-agentcontrol): the in-flight revocation stress test ([#19](https://github.com/bikitainstitute/zasel-agentcontrol/pull/19)) and the Windows test skips ([#26](https://github.com/bikitainstitute/zasel-agentcontrol/pull/26))
- [@NayanBhut](https://github.com/NayanBhut): help text for the CLI arguments ([#23](https://github.com/bikitainstitute/zasel-agentcontrol/pull/23))
- [@briandicky09](https://github.com/briandicky09): docs for running with Ollama and other LiteLLM providers ([#25](https://github.com/bikitainstitute/zasel-agentcontrol/pull/25))

Licence: Apache 2.0.
