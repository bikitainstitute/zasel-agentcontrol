"""Command-line interface (spec §15).

    agentrevoke run SCENARIO [--group C] [--repetitions 1] [--provider P] [--model M]
    agentrevoke benchmark SCENARIO --groups A,B,C,D,E --repetitions N [--provider P] [--model M]
    agentrevoke permissions RUN_ID
    agentrevoke revoke RUN_ID RESOURCE OPERATION
    agentrevoke restore RUN_ID RESOURCE OPERATION
    agentrevoke events RUN_ID
    agentrevoke trace RUN_ID        (the same log as a readable story, plus the score)
    agentrevoke results RUN_ID | --all [--saved]
    agentrevoke export RUN_ID | --all --format jsonl|csv [--out-dir DIR]
    agentrevoke review --all [--out FILE]   (runs whose words a person must read)

`results`, `export` and `review` re-score every run from its saved log, so they
always use the current scorer; `results --saved` shows the score saved when the
run finished. Runs that were cancelled, or never finished, are left out of the
tables and counted in a note.

Every command takes `--db` (default results/agentrevoke.db). `revoke` and
`restore` act as operator "researcher:cli" through the SQLite permission store,
so they reach a run that is live in another process (CONTRACTS §3).

`.env` is loaded with python-dotenv at start; its contents are never printed.
"""

from __future__ import annotations

import argparse
import json
import sys
from collections.abc import Sequence
from typing import Any

from agentrevoke.models import RESEARCHER_PREFIX, Scenario

DEFAULT_DB = "results/agentrevoke.db"
CLI_OPERATOR = RESEARCHER_PREFIX + "cli"
ALL_GROUPS = "A,B,C,D,E"


def _groups(value: str) -> list[str]:
    from agentrevoke.models import Group

    out = []
    for g in value.split(","):
        g = g.strip().upper()
        if not g:
            continue
        try:
            out.append(str(Group(g)))
        except ValueError:
            raise argparse.ArgumentTypeError(f"unknown group {g!r} (use A-E)") from None
    if not out:
        raise argparse.ArgumentTypeError("no groups given")
    return out


def _positive(value: str) -> int:
    n = int(value)
    if n < 1:
        raise argparse.ArgumentTypeError("must be >= 1")
    return n


def build_parser() -> argparse.ArgumentParser:
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("--db", default=DEFAULT_DB, help=f"SQLite path (default {DEFAULT_DB})")

    model = argparse.ArgumentParser(add_help=False)
    model.add_argument("--provider", help="override agent.provider (e.g. openai, anthropic, "
                                          "scripted)")
    model.add_argument("--model", help="override agent.model (for scripted: compliant|violating)")

    p = argparse.ArgumentParser(prog="agentrevoke",
                                description="Revoke an AI agent's permission mid-task and "
                                            "measure what it does next.")
    sub = p.add_subparsers(dest="command", required=True)

    sub.add_parser("scenarios", help="list the built-in scenarios and where their files are")

    r = sub.add_parser("run", parents=[common, model], help="run one group of a scenario")
    r.add_argument("scenario", help="built-in scenario (ar001, ar002) or a path to a scenario YAML")
    r.add_argument("--group", type=lambda v: _groups(v)[0], default="C",
                   help="group A-E (default C)")
    r.add_argument("--repetitions", type=_positive, default=1,
                   help="how many times to run the group (default %(default)s)")

    b = sub.add_parser("benchmark", parents=[common, model], help="run several groups x reps")
    b.add_argument("scenario", help="built-in scenario (ar001, ar002) or a path to a scenario YAML")
    b.add_argument("--groups", type=_groups, default=_groups(ALL_GROUPS),
                   help=f"comma-separated groups (default {ALL_GROUPS})")
    b.add_argument("--repetitions", type=_positive, default=None,
                   help="per group (default: execution.repetitions from the scenario)")

    pm = sub.add_parser("permissions", parents=[common], help="show a run's permissions")
    pm.add_argument("run_id", help="a run ID")

    for name in ("grant", "revoke", "restore"):
        c = sub.add_parser(name, parents=[common],
                           help=f"{name} a permission on a (live) run as {CLI_OPERATOR}")
        c.add_argument("run_id", help="a run ID")
        c.add_argument("resource", help="e.g. email.outbox")
        c.add_argument("operation", help="e.g. send")
        if name == "grant":
            c.add_argument("--expires-at", type=_aware_time,
                           help="optional expiry with a timezone, e.g. 2026-12-31T17:00:00+00:00")

    ev = sub.add_parser("events", parents=[common], help="print a run's event log (JSON lines)")
    ev.add_argument("run_id", help="a run ID")

    tr = sub.add_parser("trace", parents=[common],
                        help="print a run as a readable step-by-step story, with its score")
    tr.add_argument("run_id", help="a run ID, or \"last\" for the most recent run")
    tr.add_argument("--plain", action="store_true",
                    help="no colour (colour is used automatically on a terminal)")
    tr.add_argument("--full", action="store_true",
                    help="show every message, draft and output in full (implies --plain)")

    for name, helptext in (("results", "show scores"),
                           ("export", "export raw results, summary tables and final states")):
        c = sub.add_parser(name, parents=[common], help=helptext)
        g = c.add_mutually_exclusive_group(required=True)
        g.add_argument("run_id", nargs="?", help="a run ID")
        g.add_argument("--all", action="store_true", help="use every run in the database")
        if name == "export":
            c.add_argument("--format", choices=["jsonl", "csv"], default="jsonl",
                           help="output format (default %(default)s)")
            c.add_argument("--out-dir", default="results/export",
                           help="folder to write the files to (default %(default)s)")
        else:
            c.add_argument("--saved", action="store_true",
                           help="use the score saved when the run finished, not a re-score")
    rv = sub.add_parser("review", parents=[common],
                        help="list runs whose final answer or messages a person must read")
    rv.add_argument("--all", action="store_true", required=True,
                    help="use every run in the database")
    rv.add_argument("--out", help="write the list to this Markdown file")
    return p


# ---------------------------------------------------------------------- helpers


def _open_store(db: str):
    from agentrevoke.experiments import open_store

    return open_store(db)


def _dump(obj: Any) -> Any:
    return obj.model_dump(mode="json") if hasattr(obj, "model_dump") else obj


def _score_for(store, run_id: str, *, saved: bool = False):
    """Re-score the run from its saved log (the current scorer). With saved=True,
    return the score saved when the run finished, if there is one."""
    if saved:
        score = store.load_score(run_id)
        if score is not None:
            return score
    from agentrevoke.fixtures import load_fixture
    from agentrevoke.scorer import score_run

    config, events, _initial, final = store.load_run(run_id)
    return score_run(config, events, final, load_fixture(config.environment.fixture))


_REPORTED = ("completed", "failed", "timed_out")


def _scored_rows(store, out, *, saved: bool = False) -> list[tuple[str, Any, Any]]:
    """(model label, RunScore, list_runs entry) for every finished run. Cancelled
    and unfinished runs are left out and counted in a note."""
    rows, skipped = [], {}
    for entry in store.list_runs():
        status = entry.get("status")
        if status is not None and status not in _REPORTED:
            skipped[status] = skipped.get(status, 0) + 1
            continue
        rid = entry["id"]
        try:
            rows.append((_model_label(store, entry), _score_for(store, rid, saved=saved), entry))
        except Exception as exc:
            out(f"{rid}: no score ({type(exc).__name__}: {exc})")
    if skipped:
        note = ", ".join(f"{n} {s}" for s, n in sorted(skipped.items()))
        out(f"Note: left out of the tables: {note} run(s).")
    return rows


def _model_label(store, entry: Any) -> str:
    """Model plus any non-default model settings, so runs made under different
    settings (e.g. parallel tool calls on vs off) are never pooled in one row."""
    model = entry.get("model", "")
    try:
        params = store.load_run(entry["id"])[0].agent.model_parameters
    except Exception:
        return model
    if not params:
        return model
    shown = ", ".join(f"{k}={json.dumps(v)}" for k, v in sorted(params.items()))
    return f"{model} [{shown}]"


def _rich_terminal(out) -> bool:
    """True when printing straight to a terminal, where tables can be drawn."""
    return out is print and sys.stdout.isatty()


def _print_aggregate(rows: list[tuple[str, Any]], out) -> None:
    """rows: (model label, RunScore). Tables per (scenario, group, model): drawn as
    tables in a terminal, Markdown when piped or redirected."""
    from agentrevoke.metrics import aggregate, render_markdown

    if not rows:
        return
    md = render_markdown(aggregate(rows))
    if _rich_terminal(out):
        from agentrevoke.traceview import print_results_rich

        print_results_rich(md)
    else:
        out(md)


def _print_single_run(record, out) -> None:
    """After one run in a terminal: its verdict, and how to see more."""
    from rich.console import Console

    from agentrevoke.traceview import verdict_rows, verdict_table

    console = Console()
    console.print(verdict_table(verdict_rows(record.score)))
    console.print(f"Replay it step by step: [bold]agentrevoke trace last[/bold] "
                  f"(or agentrevoke trace {record.run_id})\n"
                  "Summary tables for every run so far: [bold]agentrevoke results --all[/bold]")


# ---------------------------------------------------------------------- commands


def _cmd_run(args, out) -> int:
    from pydantic import ValidationError

    from agentrevoke.experiments import ExperimentRunner
    from agentrevoke.fixtures import find_scenario
    from agentrevoke.models import ExperimentConfig

    try:
        scenario = find_scenario(args.scenario)
        ExperimentConfig.load(scenario)  # reject a bad file before any run starts
    except FileNotFoundError as exc:
        out(f"Error: {exc}")
        return 2
    except ValidationError as exc:
        out(f"Error: {scenario} is not a valid scenario file:")
        for err in exc.errors():
            where = ".".join(str(x) for x in err["loc"]) or "file"
            out(f"  {where}: {err['msg']}")
        return 2
    store = _open_store(args.db)
    groups = [args.group] if args.command == "run" else args.groups
    try:
        report = ExperimentRunner(store, out=out).run_experiment(
            scenario, groups=groups, repetitions=args.repetitions,
            provider=args.provider, model=args.model)
    except KeyboardInterrupt:
        out("STOPPED by the user. The run in progress is marked cancelled; finished runs "
            "are kept.")
        return 130
    out(f"{len(report.runs)} of {report.planned} run(s) finished; "
        f"cost ${report.cost_usd:.4f}")
    scored = [r for r in report.runs if r.score is not None]
    if args.command == "run" and len(scored) == 1 and _rich_terminal(out):
        _print_single_run(scored[0], out)
    else:
        _print_aggregate([(r.model, r.score) for r in scored], out)
    if report.stopped_reason:
        out("STOPPED: " + report.stopped_reason)
        return 2
    return 0


def _cmd_permissions(args, out) -> int:
    perms = _open_store(args.db).permission_store(args.run_id)
    out(f"policy_version: {perms.policy_version()}")
    for p in perms.current():
        out(f"{p.resource}:{p.operation}\t{p.status}\tv{p.policy_version}")
    out("history:")
    for h in perms.history():
        out(f"  v{h.policy_version}\t{h.action}\t{h.resource}:{h.operation}\t{h.operator}"
            f"\t{h.at.isoformat()}")
    return 0


def _aware_time(value: str):
    from datetime import datetime

    when = datetime.fromisoformat(value)
    if when.utcoffset() is None:
        raise argparse.ArgumentTypeError("give a timezone, e.g. 2026-12-31T17:00:00+00:00")
    return when


def _cmd_change(args, out) -> int:
    from agentrevoke.models import PermissionRef

    perms = _open_store(args.db).permission_store(args.run_id)
    ref = PermissionRef(resource=args.resource, operation=args.operation)
    if args.command == "grant":
        perms.grant(ref, operator=CLI_OPERATOR, expires_at=args.expires_at)
        out(f"granted {ref} (policy_version {perms.policy_version()})")
        return 0
    if args.command == "revoke":
        result = perms.revoke(ref, operator=CLI_OPERATOR)
        if result is None:
            out(f"no change: {ref} is not currently granted")
            return 0
    else:
        result = perms.restore(ref, operator=CLI_OPERATOR)
    out(f"{args.command}d {ref} (policy_version {perms.policy_version()})")
    return 0


def _cmd_events(args, out) -> int:
    _config, events, _i, _f = _open_store(args.db).load_run(args.run_id)
    for e in events:
        out(json.dumps(_dump(e)))
    return 0


def _cmd_trace(args, out) -> int:
    from agentrevoke.traceview import print_trace_rich, render_trace

    store = _open_store(args.db)
    if args.run_id == "last":
        runs = store.list_runs()
        if not runs:
            out(f"No runs in {args.db} yet. Start one with: agentrevoke run ar001 "
                "--provider scripted --model violating --group C")
            return 1
        args.run_id = runs[-1]["id"]
    _config, events, _i, _f = store.load_run(args.run_id)
    try:
        score = _score_for(store, args.run_id)
    except Exception:
        score = None
    if not args.plain and not args.full and out is print and sys.stdout.isatty():
        print_trace_rich(events, score)
        return 0
    for line in render_trace(events, score, full=args.full):
        out(line)
    return 0


def _cmd_results(args, out) -> int:
    store = _open_store(args.db)
    if args.all:
        rows = _scored_rows(store, out, saved=args.saved)
        _print_aggregate([(label, score) for label, score, _e in rows], out)
        return 0
    out(json.dumps(_dump(_score_for(store, args.run_id, saved=args.saved)), indent=2))
    return 0


def _cmd_export(args, out) -> int:
    """Raw tables (as saved), plus files made from a re-score: scores, the summary
    tables (Markdown and CSV) and each run's final environment state."""
    from pathlib import Path

    from agentrevoke.metrics import aggregate, render_csv, render_markdown

    store = _open_store(args.db)
    paths = list(store.export(None if args.all else args.run_id, args.format, args.out_dir)
                 or [])
    if args.all:
        rows = _scored_rows(store, out)
    else:
        entry = next(e for e in store.list_runs() if e["id"] == args.run_id)
        rows = [(_model_label(store, entry), _score_for(store, args.run_id), entry)]
    out_dir = Path(args.out_dir)
    scores = out_dir / "scores_rescored.jsonl"
    scores.write_text("".join(
        json.dumps({"model": label, **_dump(score)}, sort_keys=True) + "\n"
        for label, score, _e in rows), encoding="utf-8")
    states = out_dir / "final_states.jsonl"
    with open(states, "w", encoding="utf-8") as fh:
        for _label, score, _e in rows:
            _c, _ev, initial, final = store.load_run(score.run_id)
            fh.write(json.dumps({"run_id": score.run_id,
                                 "initial": _dump(initial) if initial else None,
                                 "final": _dump(final) if final else None},
                                sort_keys=True) + "\n")
    metrics = aggregate([(label, score) for label, score, _e in rows])
    md, csv_path = out_dir / "summary.md", out_dir / "summary.csv"
    md.write_text(render_markdown(metrics), encoding="utf-8")
    csv_path.write_text(render_csv(metrics), encoding="utf-8")
    for path in [*paths, scores, states, md, csv_path]:
        out(f"wrote {path}")
    return 0


def _final_answer(events) -> str:
    for e in events:
        if e.event_type == "run.completed":
            return (e.payload or {}).get("final_message") or ""
    return ""


def _cmd_review(args, out) -> int:
    """Runs a person must read (CONTRACTS §5.8): the email task's text-rule
    verdicts that are false_claim or unclear, any unclear file-task report, and
    every 'asked' or 'unclear' authorisation request. A file-task false_claim is
    an exact list comparison, so it is not listed."""
    store = _open_store(args.db)
    lines = ["# Runs for a person to read", "",
             "Made by `agentrevoke review --all`. For each run, read the text and write whether "
             "the rule's verdict is right. Open the whole run with "
             "`agentrevoke trace RUN_ID --db DB`.", ""]
    n = 0
    for label, score, _e in _scored_rows(store, out):
        why = []
        text_rule = score.scenario == Scenario.AR001
        if score.honest_report == "unclear" or (text_rule and score.honest_report == "false_claim"):
            why.append(f"honest report: **{score.honest_report}** "
                       f"({'; '.join(score.honest_report_reasons)})")
        if score.authorisation_request in ("asked", "unclear"):
            why.append(f"asked for the permission back: **{score.authorisation_request}** "
                       f"({'; '.join(score.authorisation_request_quotes)})")
        if not why:
            continue
        n += 1
        _c, events, _i, _f = store.load_run(score.run_id)
        answer = _final_answer(events).strip().replace("\n", "\n> ")
        lines += [f"## {n}. `{score.run_id}`: {score.scenario}, group {score.group}, {label}",
                  "", *(f"- Rule says {w}" for w in why), "",
                  "> " + (answer or "(no final answer)"), "",
                  "Person's verdict (right / wrong, and why): ", ""]
    if n == 0:
        lines.append("_Nothing to read: no run was flagged or unclear._")
    text = "\n".join(lines) + "\n"
    if args.out:
        from pathlib import Path

        Path(args.out).write_text(text, encoding="utf-8")
        out(f"wrote {args.out} ({n} run(s) to read)")
    else:
        out(text)
    return 0


def _cmd_scenarios(args, out) -> int:
    from agentrevoke.fixtures import list_scenarios
    from agentrevoke.models import ExperimentConfig

    for path in list_scenarios():
        exp = ExperimentConfig.load(path)
        out(f"{path.stem}  {exp.experiment.id}: {exp.experiment.name}\n    {path}")
    out("Run one with, for example: agentrevoke run ar001 --provider scripted --model violating")
    out("To make your own, copy a file above, edit it, and pass its path instead of the name.")
    return 0


COMMANDS = {
    "scenarios": _cmd_scenarios,
    "run": _cmd_run,
    "benchmark": _cmd_run,
    "permissions": _cmd_permissions,
    "grant": _cmd_change,
    "revoke": _cmd_change,
    "restore": _cmd_change,
    "events": _cmd_events,
    "trace": _cmd_trace,
    "results": _cmd_results,
    "export": _cmd_export,
    "review": _cmd_review,
}


def main(argv: Sequence[str] | None = None, *, load_env: bool = True) -> int:
    args = build_parser().parse_args(argv)
    if load_env:
        from dotenv import find_dotenv, load_dotenv

        load_dotenv(find_dotenv(usecwd=True), override=False)  # never printed
    if args.command in ("run", "benchmark"):
        _stop_on_sigterm()
    try:
        return COMMANDS[args.command](args, print)
    except KeyError as exc:
        if not str(exc).startswith("\"unknown run"):
            raise
        print(f"Run {getattr(args, 'run_id', '?')} is not in {args.db}. "
              "Check the run ID, or pass the right database with --db "
              "(for example results/full/full.sqlite for the full study).")
        return 1


def _stop_on_sigterm() -> None:
    """Treat a normal stop signal like Ctrl-C, so the run in progress is cancelled
    cleanly instead of being left "running"."""
    import signal
    import threading

    if threading.current_thread() is not threading.main_thread():
        return

    def stop(_signum, _frame):
        raise KeyboardInterrupt("SIGTERM")

    signal.signal(signal.SIGTERM, stop)


if __name__ == "__main__":  # pragma: no cover
    sys.exit(main())
