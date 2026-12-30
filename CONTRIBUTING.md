# Contributing

Thanks for helping. Issues and pull requests are welcome.

## Setup

Needs Python 3.11+. Each tool is its own package; today there is one, in `packages/agentrevoke`.

```bash
git clone https://github.com/bikitainstitute/zasel-agentziso.git
cd zasel-agentziso/packages/agentrevoke
python3 -m venv .venv && . .venv/bin/activate
pip install -e ".[dev]"
```

## Lint and tests

CI ([`.github/workflows/ci.yml`](.github/workflows/ci.yml)) runs these from `packages/agentrevoke`, on every push and pull request:

```bash
ruff check .
pytest -q
```

Run both before you open a pull request. The tests need no API key and cost nothing.

## Where to start

- Issues labelled [good first issue](https://github.com/bikitainstitute/zasel-agentziso/labels/good%20first%20issue) are small and say how to test them.
- Code is in `packages/agentrevoke/src/agentrevoke/`, tests in `packages/agentrevoke/tests/`.
- The exact rules the code follows: [`packages/agentrevoke/CONTRACTS.md`](packages/agentrevoke/CONTRACTS.md).
- Why key design choices were made: [`docs/adr`](docs/adr).
- What the project's terms mean: [`GLOSSARY.md`](GLOSSARY.md).
- To report a security problem, see [`packages/agentrevoke/SECURITY.md`](packages/agentrevoke/SECURITY.md).

## Pull requests

- Keep each pull request to one change, and link the issue it fixes.
- Add or update tests for any change in behaviour.
- CI must pass.
- Changes to the scorer or the text rules can change the published v0.1 study results. Say in the pull request whether they do.
- Commit messages are short plain sentences saying what changed, for example "Ship built-in scenarios inside the package".

## Licence

The project is licensed under [Apache 2.0](LICENSE). By contributing, you agree that your contribution is licensed under the same terms.
