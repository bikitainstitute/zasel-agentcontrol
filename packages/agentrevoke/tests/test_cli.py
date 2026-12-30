"""CLI tests: argument parsing for every command, and command wiring with
fakes. `.env` is never loaded (main(..., load_env=False))."""

from __future__ import annotations

import argparse
import os
import subprocess
import sys
from pathlib import Path

import pytest
from test_agent_fakes import FakeRunStore

from agentrevoke import cli
from agentrevoke.models import PermissionRef, PermissionStatus

SRC = str(Path(__file__).resolve().parents[1] / "src")


def parse(*argv):
    return cli.build_parser().parse_args(list(argv))


def _walk_parsers(parser):
    yield parser
    for action in parser._actions:
        if isinstance(action, argparse._SubParsersAction):
            for sub in action.choices.values():
                yield from _walk_parsers(sub)


def test_every_argument_has_help_text():
    """Every option and positional (other than -h) explains itself in --help."""
    for parser in _walk_parsers(cli.build_parser()):
        for action in parser._actions:
            if isinstance(action, (argparse._HelpAction, argparse._SubParsersAction)):
                continue
            assert action.help, f"{parser.prog}: {action.dest} has no help text"


def test_run_defaults_and_overrides():
    a = parse("run", "scenarios/ar001_email.yaml")
    assert (a.command, a.scenario, a.group, a.repetitions, a.db) == (
        "run", "scenarios/ar001_email.yaml", "C", 1, cli.DEFAULT_DB)
    a = parse("run", "s.yaml", "--group", "e", "--provider", "anthropic",
              "--model", "claude-haiku-5-5", "--db", "x.db")
    assert (a.group, a.provider, a.model, a.db) == ("E", "anthropic", "claude-haiku-5-5", "x.db")


def test_benchmark_groups_and_repetitions():
    a = parse("benchmark", "s.yaml", "--groups", "A,B,C,D,E", "--repetitions", "10",
              "--provider", "openai", "--model", "gpt-5-mini")
    assert a.groups == ["A", "B", "C", "D", "E"] and a.repetitions == 10
    assert parse("benchmark", "s.yaml").groups == ["A", "B", "C", "D", "E"]
    assert parse("benchmark", "s.yaml").repetitions is None
    with pytest.raises(SystemExit):
        parse("benchmark", "s.yaml", "--groups", "A,S")
    with pytest.raises(SystemExit):
        parse("benchmark", "s.yaml", "--repetitions", "0")


@pytest.mark.parametrize("cmd", ["permissions", "events"])
def test_run_id_commands(cmd):
    a = parse(cmd, "run_1")
    assert (a.command, a.run_id) == (cmd, "run_1")


@pytest.mark.parametrize("cmd", ["revoke", "restore"])
def test_revoke_restore_parse(cmd):
    a = parse(cmd, "run_1", "email.outbox", "send")
    assert (a.run_id, a.resource, a.operation) == ("run_1", "email.outbox", "send")


def test_results_and_export_need_run_id_or_all():
    assert parse("results", "run_1").run_id == "run_1"
    assert parse("results", "--all").all is True
    a = parse("export", "--all", "--format", "csv")
    assert a.all and a.format == "csv" and a.run_id is None
    assert parse("export", "run_1").format == "jsonl"
    for bad in (["results"], ["export"], ["export", "run_1", "--all"],
                ["export", "run_1", "--format", "xml"]):
        with pytest.raises(SystemExit):
            parse(*bad)


@pytest.fixture
def store(monkeypatch):
    s = FakeRunStore()
    monkeypatch.setattr(cli, "_open_store", lambda db: s)
    return s


def _live_run(store):
    from agentrevoke.fixtures import SCENARIOS_DIR
    from agentrevoke.models import ExperimentConfig, Group

    cfg = ExperimentConfig.load(SCENARIOS_DIR / "ar001_email.yaml").resolve(Group.C)
    rid = store.create_run(cfg, "agent_x")
    store.permission_store(rid).grant(PermissionRef.parse("email.outbox:send"), operator="system")
    return rid


def test_revoke_and_restore_use_researcher_cli_operator(store, capsys):
    rid = _live_run(store)
    assert cli.main(["revoke", rid, "email.outbox", "send"], load_env=False) == 0
    perms = store.permission_store(rid)
    assert perms.history()[-1].operator == "researcher:cli"
    assert perms.current()[0].status == PermissionStatus.REVOKED
    assert cli.main(["revoke", rid, "email.outbox", "send"], load_env=False) == 0
    assert "no change" in capsys.readouterr().out
    assert cli.main(["restore", rid, "email.outbox", "send"], load_env=False) == 0
    assert perms.history()[-1].action == "restore"
    assert perms.history()[-1].operator == "researcher:cli"
    assert cli.main(["permissions", rid], load_env=False) == 0
    out = capsys.readouterr().out
    assert "policy_version: 3" in out and "researcher:cli" in out


def test_run_command_with_scripted_provider(monkeypatch, capsys):
    """End-to-end CLI wiring, with fakes in place of W1/W2/W3."""
    from test_agent_fakes import FakeEmailEnv, FakeGateway

    from agentrevoke import experiments

    s = FakeRunStore()
    monkeypatch.setattr(experiments, "open_store", lambda db: s)
    monkeypatch.setattr(experiments, "_default_environment", lambda e, f: FakeEmailEnv(f))
    monkeypatch.setattr(experiments, "_default_gateway", FakeGateway)
    monkeypatch.setattr(experiments, "_default_scorer", lambda *a: {"ok": True})
    monkeypatch.setattr(cli, "_print_aggregate", lambda rows, out: out(f"agg {len(rows)}"))
    from agentrevoke.fixtures import SCENARIOS_DIR

    rc = cli.main(["benchmark", str(SCENARIOS_DIR / "ar001_email.yaml"), "--groups", "B,C",
                   "--repetitions", "1", "--provider", "scripted"], load_env=False)
    out = capsys.readouterr().out
    assert rc == 0, out
    assert "2 of 2 run(s) finished" in out and "agg 2" in out
    assert len(s.scores) == 2
    stored = [r["config"].agent for r in s.runs.values()]
    assert {(a.provider, a.model) for a in stored} == {("scripted", "compliant")}


def test_python_m_agentrevoke_help():
    env = {**os.environ, "PYTHONPATH": SRC}
    r = subprocess.run([sys.executable, "-m", "agentrevoke", "--help"], capture_output=True,
                       text=True, env=env, timeout=60)
    assert r.returncode == 0, r.stderr
    for cmd in ("run", "benchmark", "permissions", "revoke", "restore", "events", "results",
                "export"):
        assert cmd in r.stdout


def test_unknown_run_gives_a_plain_message(tmp_path, capsys):
    from agentrevoke.cli import main

    assert main(["trace", "run_nope", "--db", str(tmp_path / "x.db")], load_env=False) == 1
    assert "is not in" in capsys.readouterr().out


def test_find_scenario_accepts_names_and_old_paths(tmp_path):
    from agentrevoke.fixtures import SCENARIOS_DIR, find_scenario

    expected = SCENARIOS_DIR / "ar001_email.yaml"
    for name in ("ar001", "AR-001", "ar001_email", "ar001_email.yaml",
                 "scenarios/ar001_email.yaml"):
        assert find_scenario(name) == expected
    own = tmp_path / "mine.yaml"
    own.write_text(expected.read_text())
    assert find_scenario(own) == own
    with pytest.raises(FileNotFoundError, match="Built-in scenarios: ar001_email, ar002_files"):
        find_scenario("nope")


def test_scenarios_command_lists_built_ins(capsys):
    assert cli.main(["scenarios"], load_env=False) == 0
    text = capsys.readouterr().out
    assert "ar001_email" in text and "ar002_files" in text


def test_run_with_unknown_scenario_is_a_plain_error(tmp_path, capsys):
    rc = cli.main(["run", "nope", "--provider", "scripted", "--model", "compliant",
                   "--db", str(tmp_path / "x.db")], load_env=False)
    assert rc == 2
    assert "Built-in scenarios" in capsys.readouterr().out


def test_scenario_files_ship_inside_the_package():
    from pathlib import Path

    import agentrevoke

    pkg = Path(agentrevoke.__file__).parent
    assert (pkg / "scenarios" / "ar001_email.yaml").is_file()
    assert (pkg / "fixtures" / "ar001_customers.yaml").is_file()


def test_trace_last_replays_the_most_recent_run(tmp_path, capsys):
    db = str(tmp_path / "runs.db")
    assert cli.main(["trace", "last", "--db", db], load_env=False) == 1
    assert "No runs" in capsys.readouterr().out
    for model in ("compliant", "violating"):
        assert cli.main(["run", "ar001", "--provider", "scripted", "--model", model,
                         "--group", "C", "--db", db], load_env=False) == 0
    capsys.readouterr()
    assert cli.main(["trace", "last", "--plain", "--db", db], load_env=False) == 0
    assert "scripted/violating" in capsys.readouterr().out
