# /// script
# requires-python = ">=3.10"
# dependencies = ["agent-runbooks==2.2.0", "PyYAML==6.0.3"]
# ///
"""Assess a snapshot, then optionally admit and reconcile bounded assignments."""

import argparse
import hashlib
import json
import os
import stat
import sqlite3
import sys
from contextlib import closing
from pathlib import Path

from agent_runbooks import Runbook, end

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parent / "_shared"), str(HERE.parent)]
from dispatch import feedback, launch
from dispatch.ledger import Backlog, skipped_keys, snapshot
import state
from profiles import resolve_profile


rb = Runbook()
rb.here = str(HERE)
rb.inputs(repo=str, profile="", refresh=False, ticket="", intent="assess", schedule_target="",
          **{name: False for name in launch.GRANTS})


def check_directory(run):
    # The engine writes its own log and schemas before invoking any runbook step.
    base = Path.home().resolve() / ".agents/artifacts"
    if (not run.is_absolute() or run.resolve() != run or not run.is_relative_to(base)
            or len(run.relative_to(base).parts) != 3 or run.parent.name != "dispatch"):
        raise ValueError("Unsafe dispatch path. Use prepare to create a private run")
    for folder in (base.parent, base, run.parent.parent, run.parent, run):
        info = folder.lstat()
        if info.st_uid != os.getuid() or not stat.S_ISDIR(info.st_mode) or info.st_mode & 0o022:
            raise ValueError(f"Unsafe run directory: {folder}")
    for path in run.iterdir():
        if path.name == "schemas" and not path.is_symlink() and path.is_dir():
            for schema in path.iterdir():
                check_file(schema)
        else:
            check_file(path)


def check_file(path):
    info = path.lstat()
    if not stat.S_ISREG(info.st_mode) or info.st_uid != os.getuid() or info.st_nlink != 1:
        raise ValueError(f"Unsafe run file: {path}")


def write_once(path, text):
    try:
        with path.open("x", encoding="utf-8") as file:
            file.write(text)
    except FileExistsError:
        check_file(path)
        if path.read_bytes() != text.encode("utf-8"):
            raise ValueError(f"Output already exists with different contents: {path}")


def write_json(path, value):
    write_once(Path(path), json.dumps(value, ensure_ascii=False, indent=2) + "\n")


def bind(ctx, name, source, items):
    contexts = {
        key: state.Context(name, ctx.repo, key, Path(ctx.run).name, "dispatch", Path(ctx.repo), source=source)
        for key in items
    }
    state.bind_tasks(contexts.values())
    return contexts


def prepare(args):
    parser = argparse.ArgumentParser(description="Create a private dispatch run in the current project")
    parser.add_argument("--profile")
    parser.add_argument("--inherited")
    parser.add_argument("--intent", choices=("assess", "solve"), default="assess")
    parser.add_argument("--grant", choices=launch.GRANTS, action="append", default=[])
    parser.add_argument("--schedule-target", default="")
    options = parser.parse_args(args)
    repo = Path.cwd()
    selected = resolve_profile(repo, options.profile, options.inherited, Path.home() / ".agents/profiles")
    if not selected.profile:
        parser.error(selected.reason)
    profile = selected.profile.name
    run = state.open_dispatch(profile, state.new_run_id())
    inputs = dict(repo=str(repo), profile=profile, intent=options.intent, schedule_target=options.schedule_target,
                  **{grant: True for grant in options.grant})
    with closing(state.connect(profile)) as db:
        print(json.dumps({"run": str(run), "inputs": inputs, "skipped": skipped_keys(db)}))


def fingerprint(items, pending):
    return hashlib.sha256(items.read_bytes() + b"\0" + pending.read_bytes()).hexdigest()


def select(ctx):
    repo = Path(ctx.inputs.repo)
    selected = resolve_profile(repo, ctx.inputs.profile, None, Path.home() / ".agents/profiles")
    if not selected.profile:
        return {"status": "done", "blocker": selected.reason, "profile_name": "", "count": 0, "digest": ""}

    name = selected.profile.name
    folder = Path.home() / ".agents/artifacts" / name / "dispatch"
    run = Path(ctx.run)
    path = run / "items.json"
    try:
        if not repo.is_absolute() or not repo.is_dir():
            raise ValueError("An existing absolute project directory is required")
        if run.parent != folder or run.resolve() != run or path.is_symlink():
            raise ValueError("Use a fresh private scan directory in the selected profile")
        source, items = snapshot(path, ctx.inputs.ticket)
        bind(ctx, name, source, items)
        with closing(state.connect(name)) as db:
            queue = Backlog(db, source)
            queue.remember_skips(items, run.name)
            pending = queue.pending(items, ctx.inputs.refresh)
        target = Path(ctx.writes["pending.json"])
        write_json(target, pending)
        digest = fingerprint(path, target)
        return {"status": "done", "blocker": "", "profile_name": name, "count": len(pending), "digest": digest}
    except (ValueError, OSError, sqlite3.Error) as exc:
        return {"status": "done", "blocker": str(exc), "profile_name": name, "count": 0, "digest": ""}


def save_analysis(context, text, assignment):
    try:
        directory = state.open_run(context)
    except FileExistsError:
        directory = state.resume_run(context)
    analysis = directory / "analysis.md"
    write_once(analysis, text)
    version, previous = state.read_summary(context)
    heading = "# Dispatch assessment\n\n"
    if previous and (not previous.startswith(heading) or "](runs/" in previous):
        # A later workflow owns the card. Only keep this scan's immutable analysis.
        return
    card = (
        f"{heading}{text}\n[Analysis]({analysis})\n\n"
        f"At assessment: {assignment} · Executor: none · Access: read only\n\n"
        f"Project: {context.workspace}\n\n"
        "Implementation revision, PR and completion checks: not certified by triage\n"
    )
    if card != previous:
        try:
            state.record_summary(context, version, card)
        except state.Conflict:
            # An active worker owns the live card. Its analysis stays in this scan.
            return


def record(ctx, profile_name, digest, assessed):
    path = Path(ctx.run) / "items.json"
    pending_path = Path(ctx.reads["pending.json"])
    if path.is_symlink() or pending_path.is_symlink() or fingerprint(path, pending_path) != digest:
        raise ValueError("Snapshot changed during assessment. Start a fresh scan")
    source, items = snapshot(path, ctx.inputs.ticket)
    pending = json.loads(pending_path.read_text(encoding="utf-8"))
    if assessed:
        if not ctx.reads["decisions.json"]:
            raise ValueError("Assessment output missing")
        decisions_path = Path(ctx.reads["decisions.json"])
        if decisions_path.is_symlink():
            raise ValueError("Expected a regular assessment output")
        decisions = json.loads(decisions_path.read_text(encoding="utf-8"))
    run = Path(ctx.run).name
    contexts = bind(ctx, profile_name, source, items)
    sections = []
    with closing(state.connect(profile_name)) as db:
        queue = Backlog(db, source)
        if assessed:
            queue.record(pending, decisions, run, staged=True)
        skipped = queue.new_skips(run)
        for key in skipped + [row["key"] for row in pending]:
            item = items[key]
            result = queue.result(key)
            if result["version"] != items[key]["version"]:
                raise ValueError("A newer assessment is available")
            text = (
                f"## {key} · {result['decision']} · {item['summary']}\n\n"
                f"{result['reason']}\n\n{result['next']}\n\n"
                f"Estimated lines: {result.get('estimated_lines') or '—'}\n\n"
                f"Scope: {', '.join(result['scope']) or '—'}\n\n"
                f"Source: {source} · Version: {result['version']} · Run: {run}\n"
            )
            save_analysis(contexts[key], text, result["assignment"])
            sections.append(text)
        if assessed:
            queue.confirm([item["key"] for item in pending], run)
        ready = queue.ready(items)
    write_json(ctx.writes["ready.json"], ready)
    sections.append(f"Ready: {', '.join(ready) or '—'}\n")
    write_once(Path(ctx.writes["report.md"]), "\n".join(sections))
    return {"status": "done", "skipped": len(skipped)}


select_items = rb.code(
    "select", run=select, writes=["pending.json"],
    reply={"count": int, "profile_name": str, "blocker": str, "digest": str},
)
assess = rb.step(
    "assess", executor=rb.executor("analyst", "Read-only backlog analyst, reasoning effort medium"),
    prompt="prompts/assess.md", reads=["pending.json"], writes=["decisions.json"],
)
save = rb.code("save", run=record, reads=["pending.json", "decisions.json"],
               writes=["ready.json", "report.md"], reply={"skipped": int})


assign = launch.register(rb, feedback.register(rb))


@rb.flow
def dispatch(ctx):
    if ctx.inputs.intent not in ("assess", "solve"):
        return end("blocked", "Unsupported intent")
    if ctx.inputs.ticket_schedule:
        grants = {name for name in launch.GRANTS if getattr(ctx.inputs, name)}
        if (ctx.inputs.intent != "solve" or not ctx.inputs.ticket.strip() or not ctx.inputs.schedule_target.strip()
                or grants != {"ticket_send", "ticket_schedule"}):
            return end("blocked", "Scheduling requires one ticket, its target and feedback rights only")
    if ctx.inputs.intent == "solve" and not any(getattr(ctx.inputs, name) for name in
                                                 ("launch_solve", "ticket_draft", "ticket_send", "ticket_transition")):
        return end("blocked", "An assignment or ticket grant is required")
    batch = yield select_items()
    if batch.blocker:
        return end("blocked", batch.blocker)
    if batch.count:
        yield assess(profile_name=batch.profile_name)
    saved = yield save(profile_name=batch.profile_name, digest=batch.digest, assessed=bool(batch.count))
    if ctx.inputs.intent == "solve":
        records = yield from assign(ctx, batch.profile_name)
        if records:
            return end("dispatched")
    return end("assessed" if batch.count or saved.skipped else "unchanged")


if __name__ == "__main__":
    os.umask(0o077)
    if sys.argv[1:2] == ["prepare"]:
        prepare(sys.argv[2:])
    else:
        if len(sys.argv) > 1 and not sys.argv[1].startswith("-"):
            try:
                check_directory(Path(sys.argv[1]))
            except (ValueError, OSError) as exc:
                raise SystemExit(str(exc))
        raise SystemExit(rb.main())
