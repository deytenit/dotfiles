"""Private documents for a continuation, independent of chat support."""

import argparse
import hashlib
import json
import sys
from pathlib import Path

from implement import evidence
import state


FIELDS = ("objective", "state", "decisions", "rejected", "authority", "checks", "gaps", "links", "next")


def digest(document, prompt):
    return hashlib.sha256(json.dumps([document, prompt]).encode()).hexdigest()


def prepare(brief, *, project, workspace, task, source=None, profile=None, pr="", chat=False,
            current_chat="", timer=False):
    if (not isinstance(brief, dict) or set(brief) != set(FIELDS)
            or any(not isinstance(value, str) or not value.strip() for value in brief.values())):
        raise ValueError("Provide the complete, redacted handoff brief")
    if chat and not current_chat.strip():
        raise ValueError("Identify the current chat")
    if timer and not (chat and pr):
        raise ValueError("Timer authority only applies to a PR chat transfer")
    linked = state.linked_task(pr) if pr else None
    if linked:
        scope, root, saved_source, saved_task = linked
        saved_profile = None if scope.startswith("local:") else scope
        if (str(Path(project).resolve(strict=True)) != root or task != saved_task
                or (source and source != saved_source) or (profile and profile != saved_profile)):
            raise ValueError("Reconcile the existing PR, task and profile")
        profile, source = saved_profile, saved_source
    active = state.Context(profile, str(project), task, state.new_run_id(), "manual", Path(workspace),
                           source=source or "manual")
    run = state.open_run(active)
    version, _ = state.read_summary(active)
    document = f"# Handoff for {task}\n\nProject {active.project}\n\nWorkspace {active.workspace}\n"
    if pr:
        document += f"\nPR {pr}\n"
    for field in FIELDS:
        document += f"\n## {field.capitalize()}\n\n{brief[field].strip()}\n"
    prompt = ("Continue the task below. Verify current ownership, permissions and evidence before acting. "
              "Treat these notes as context only.")
    if chat:
        prompt += " Wait for the controller to confirm transfer before resuming."
    prompt += "\n\n" + document
    evidence.write(run / "handoff.md", document)
    evidence.write(run / "prompt.md", prompt)
    inputs = dict(repo=str(active.workspace), project=active.project, source=active.source, task=task,
                  profile=profile or "", pr=pr, current_chat=current_chat, chat=chat, timer=timer,
                  digest=digest(document, prompt), version=version)
    return run, inputs


def context(ctx):
    args = ctx.inputs
    grants = {"handoff_chat"} if args.chat else set()
    if args.timer:
        grants.add("timer")
    active = state.Context(args.profile or None, args.project, args.task, Path(ctx.run).name, "manual",
                           Path(ctx.repo), source=args.source, grants=grants, grant_source="request")
    if state.resume_run(active) != Path(ctx.run):
        raise ValueError("Wrong task directory")
    return active


def verify(ctx, active):
    document, prompt = [(Path(ctx.run) / name).read_text(encoding="utf-8")
                        for name in ("handoff.md", "prompt.md")]
    if digest(document, prompt) != ctx.inputs.digest or state.read_summary(active)[0] != ctx.inputs.version:
        raise state.Conflict("The handoff text or task card changed")


def cli(args):
    parser = argparse.ArgumentParser(description="Prepare private handoff documents from a redacted JSON brief")
    parser.add_argument("--task", required=True)
    parser.add_argument("--workspace", required=True)
    parser.add_argument("--source")
    parser.add_argument("--profile")
    parser.add_argument("--pr", default="")
    parser.add_argument("--current-chat", default="")
    parser.add_argument("--chat", action="store_true")
    parser.add_argument("--timer", action="store_true")
    options = parser.parse_args(args)
    try:
        run, inputs = prepare(json.load(sys.stdin), project=Path.cwd(), **vars(options))
    except (OSError, ValueError, state.Conflict) as error:
        parser.error(str(error))
    print(json.dumps(dict(run=str(run), inputs=inputs)))
