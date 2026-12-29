"""One private run under the saved task and its canonical PR reservation."""

import argparse
import hashlib
import json
from pathlib import Path

from implement import evidence
import state
from profiles import resolve_profile
from refine import timer


GRANTS = ("commit", "push", "pr_draft", "pr_republish", "checks", "checks_on_demand",
          "review_draft", "resolve_thread", "delete_own_draft", "neuroreview", "timer")


def prepare(pr, *, project, workspace, target, expected_tip, published, profile=None, task=None,
            source=None, grants=(), chat="", tick="", timer_id="", stop=False, limit=3):
    project, workspace = Path(project).resolve(strict=True), Path(workspace).resolve(strict=True)
    if not all(s.strip() and s == s.strip() and len(s.splitlines()) == 1 for s in (pr, target, expected_tip)):
        raise ValueError("Identify a single PR, branch and head")
    if set(grants) - set(GRANTS) or type(limit) is not int or not 1 <= limit <= 3:
        raise ValueError("Invalid permission or attempt limit")
    if bool(timer_id) != bool(tick) or (tick and (not chat or stop)):
        raise ValueError("A scheduled pass requires its chat, event and timer")
    linked = state.linked_task(pr)
    if linked:
        scope, root, saved_source, saved_task = linked
        saved_profile = None if scope.startswith("local:") else scope
        if (str(project) != root or (profile and profile != saved_profile) or
                (task and task != saved_task) or (source and source != saved_source)):
            raise ValueError("Reconcile the existing task, project and profile before proceeding")
        profile, task, source = saved_profile, saved_task, saved_source
    if not linked or profile:
        selected = resolve_profile(project, profile, None, Path.home() / ".agents/profiles")
        if selected.status in ("ambiguous", "invalid"):
            raise ValueError(selected.reason)
        if selected.profile:
            profile = selected.profile.name
            limit = min(limit, selected.profile.attempts)
    task = task or "pr-" + hashlib.sha256(pr.encode()).hexdigest()[:20]
    active = state.Context(profile, str(project), task, state.new_run_id(), "dispatch" if tick else "manual",
                           workspace, source=source or "manual")
    inputs = dict(pr=pr, task=task, source=active.source, project=str(project), profile=profile or "",
                  repo=str(workspace), expected_tip=expected_tip, mode="publish" if published else "draft",
                  target=target, chat=chat, tick=tick, timer_id=timer_id, stop=stop, limit=limit,
                  **{grant: grant in grants for grant in GRANTS})
    return state.open_run(active), inputs


def context(ctx):
    args = ctx.inputs
    active = state.Context(args.profile or None, args.project, args.task, Path(ctx.run).name,
                           "dispatch" if args.tick else "manual", Path(ctx.repo), source=args.source,
                           grants=frozenset(name for name in GRANTS if getattr(args, name)),
                           grant_source="automation" if args.tick else "request")
    if (state.resume_run(active) != Path(ctx.run) or args.mode not in ("draft", "publish")
            or not 1 <= args.limit <= 3 or (args.stop and (args.tick or args.timer_id))):
        raise ValueError("Invalid run, mode or source")
    return active


def claim(ctx):
    active = context(ctx)
    args = ctx.inputs
    owner = state.acquire_pr(active, args.pr)
    if not owner and args.stop:
        timer.request_stop(active, args.pr)
    if owner:
        try:
            pending = {}
            if not args.stop:
                with timer.locked(active, args.pr, owner) as (binding, _):
                    if binding.get("phase") == "starting":
                        pending = dict(chat=binding["chat"], interval=binding["interval"])
            if args.stop or pending or admit(ctx, owner)["allowed"]:
                return dict(status="done", owner=owner, data=state.serialize(active), pending=pending)
        except Exception:
            state.release_pr(active, args.pr, owner)
            raise
        state.release_pr(active, args.pr, owner)
    return dict(status="done", owner="", data={}, pending={})


def admit(ctx, owner):
    args = ctx.inputs
    allowed = timer.admit(context(ctx), args.pr, owner, chat=args.chat, tick=args.tick, timer_id=args.timer_id)
    return dict(status="done", allowed=allowed)


def owned(ctx, owner):
    active = context(ctx)
    if not owner or state.pr_owner(active, ctx.inputs.pr) != owner or not timer.allowed(active, ctx.inputs.pr, owner):
        raise ValueError("PR ownership or timer authorization changed")
    return active


def finish(ctx, owner, result):
    active = context(ctx)
    result = dict(result, run=active.run, task=active.task, pr=ctx.inputs.pr,
                  files={key: path for key, path in ctx.reads.items() if path})
    evidence.save(ctx.writes["refinement.json"], result)
    if state.pr_owner(active, ctx.inputs.pr) == owner:
        state.release_pr(active, ctx.inputs.pr, owner)
    return dict(status="done")


def cli(args):
    parser = argparse.ArgumentParser(description="Prepare one pass for one canonical PR")
    for option in ("pr", "workspace", "target", "expected-tip"):
        parser.add_argument("--" + option, required=True)
    for option in ("profile", "task", "source", "chat", "tick", "timer-id"):
        parser.add_argument("--" + option, default=None if option in ("profile", "task", "source") else "")
    parser.add_argument("--published", action="store_true")
    parser.add_argument("--stop", action="store_true")
    parser.add_argument("--limit", default=3, type=int)
    parser.add_argument("--grant", choices=GRANTS, action="append", dest="grants", default=[])
    try:
        run, inputs = prepare(project=Path.cwd(), **vars(parser.parse_args(args)))
    except (OSError, ValueError) as error:
        parser.error(str(error))
    print(json.dumps({"run": str(run), "inputs": inputs}))
