"""One private manual task, pinned to its original project and a separate workspace."""

import argparse
from dataclasses import replace
import hashlib
import json
import sys
from pathlib import Path

from implement import evidence
import state
from profiles import DEFAULT_REFINE_MINUTES, resolve_profile


GRANTS = ("commit", "push", "pr_draft", "timer")


def digest(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def prepare(assignment, *, project, workspace, task=None, source="manual", profile=None,
            inherited=None, origin="manual", kind="text", mode="draft", target="", expected_tip="",
            grants=(), reuse_review=None, dispatch=None, chat="", monitor=False):
    project, workspace = Path(project).resolve(strict=True), Path(workspace).resolve(strict=True)
    if workspace.is_relative_to(project) or project.is_relative_to(workspace):
        raise ValueError("Provide a distinct dedicated task copy")
    if not assignment.strip() or kind not in ("text", "ticket", "saved"):
        raise ValueError("A task description, ticket or exact saved reference is required")
    if mode not in ("draft", "save", "push") or set(grants) - set(GRANTS):
        raise ValueError("Invalid solve mode or grants")
    selection = resolve_profile(project, profile, inherited, Path.home() / ".agents/profiles")
    if selection.status in ("invalid", "ambiguous"):
        raise ValueError(selection.reason)
    if origin == "dispatch" and not dispatch and grants:
        raise ValueError("Background grants require a registered assignment")
    if dispatch and (origin != "dispatch" or task != dispatch["key"] or not selection.profile):
        raise ValueError("A queue assignment must match its task and profile")
    if monitor and (not chat.strip() or origin != "manual"):
        raise ValueError("Supply the confirmed current chat for explicit manual monitoring")
    if not task:
        task = assignment.strip() if kind == "ticket" else state.new_local_task("solve")
    name = selection.profile.name if selection.profile else None
    ctx = state.Context(name, str(project), task, state.new_run_id(), origin, workspace, source=source)
    inputs = dict(repo=str(workspace), mode=mode, target=target, expected_tip=expected_tip,
                  **{grant: grant in grants for grant in GRANTS})
    request = dict(project=str(project), profile=name, task=task, kind=kind, source=source,
                   origin=origin, assignment=assignment.strip(), inputs=inputs, reuse_review=None,
                   dispatch=dispatch, chat=chat, monitor=monitor,
                   interval=selection.profile.interval_minutes if name else DEFAULT_REFINE_MINUTES)
    if reuse_review:
        path = Path(reuse_review)
        # Reuse only a final independent result for this task, never an arbitrary attachment.
        if (path.parent.parent != state.task_dir(ctx) / "runs" or not path.name.endswith("-review.json")
                or not path.name.split("-")[0].isdigit()):
            raise ValueError("A previous final review of this task is required")
        previous = replace(ctx, run=path.parent.name)
        record = evidence.load(path)
        if state.check_proof(previous, record["diff_id"], "") != digest(path):
            raise ValueError("No matching verified result for this task")
        request["reuse_review"] = dict(path=str(path), digest=digest(path))
    run = state.open_run(ctx)
    evidence.save(run / "request.json", request)
    return run, dict(inputs, request_id=digest(run / "request.json"))


def context(ctx):
    path = Path(ctx.run) / "request.json"
    request = evidence.load(path)
    if digest(path) != ctx.inputs.request_id or any(
            getattr(ctx.inputs, name) != value for name, value in request["inputs"].items()):
        raise ValueError("Changed task or authorization")
    if ctx.inputs.pr_republish or ctx.inputs.external or ctx.inputs.allow_drafts:
        raise ValueError("Solve uses internal review and never publishes")
    active = state.Context(
        request["profile"], request["project"], request["task"], path.parent.name,
        request["origin"], Path(ctx.repo), source=request["source"],
        grants=frozenset(grant for grant in GRANTS if getattr(ctx.inputs, grant)),
        grant_source="request" if request["origin"] == "manual" else "automation",
    )
    if state.resume_run(active) != path.parent:
        raise ValueError("Task directory changed")
    return active, request


def cli(args):
    parser = argparse.ArgumentParser(description="Prepare an isolated solve. Supply the assignment on stdin.")
    parser.add_argument("--workspace", required=True)
    parser.add_argument("--task")
    parser.add_argument("--source", default="manual")
    parser.add_argument("--kind", choices=("text", "ticket", "saved"), default="text")
    parser.add_argument("--origin", choices=("manual", "dispatch"), default="manual")
    parser.add_argument("--profile")
    parser.add_argument("--inherited")
    parser.add_argument("--mode", choices=("save", "push", "draft"), default="draft")
    parser.add_argument("--target", default="")
    parser.add_argument("--expected-tip", default="")
    parser.add_argument("--grant", choices=GRANTS, action="append", dest="grants", default=[])
    parser.add_argument("--reuse-review")
    parser.add_argument("--chat", default="")
    parser.add_argument("--monitor", action="store_true")
    options = parser.parse_args(args)
    try:
        run, inputs = prepare(sys.stdin.read(), project=Path.cwd(), **vars(options))
    except (OSError, ValueError) as error:
        parser.error(str(error))
    print(json.dumps({"run": str(run), "inputs": inputs}))
