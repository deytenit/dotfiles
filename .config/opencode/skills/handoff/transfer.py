"""Derive each permitted transition from the observed state of both chats."""

import hashlib
import json

from implement import evidence
import state
from handoff import session
from refine import timer


CHAT_WRITES = ("open", "send")
TIMER_WRITES = ("pause", "activate", "retire", "restore", "remove_new", "remove_old")


def claim(ctx):
    active = session.context(ctx)
    session.verify(ctx, active)
    args = ctx.inputs
    if not args.chat or not timer.line(args.current_chat):
        raise ValueError("Opening a chat requires an explicit request and a verified source")
    target = args.pr or active.task
    owner = state.pr_owner(active, target) if ctx.attempt > 1 else ""
    if not owner:
        owner = state.acquire_pr(active, target) if args.pr else state.acquire_task(active)
    if not owner:
        raise state.Conflict("Another pass owns this task or PR")
    try:
        with timer.locked(active, target, owner) as (binding, _):
            transfer = binding.get("transfer")
            if binding.get("phase") not in (None, "manual", "active", "transfer"):
                raise state.Conflict("Resolve outstanding timer changes first")
            if binding.get("chat", args.current_chat) != args.current_chat:
                raise state.Conflict("A different chat owns this task")
            if binding.get("id") and not args.timer:
                raise state.Conflict("Moving an active timer requires timer authority")
            if transfer and transfer["digest"] != args.digest:
                raise state.Conflict("Reconcile the previous transfer before changing its context")
            if not transfer:
                identity = [active.scope, active.source, active.task, args.pr, args.current_chat]
                transfer = dict(key=hashlib.sha256(json.dumps(identity).encode()).hexdigest(),
                                digest=args.digest, generation=active.run, destination="", new_timer="")
                binding.update(phase="transfer", chat=args.current_chat, transfer=transfer)
            request = dict(task=active.task, pr=args.pr, source_chat=args.current_chat,
                           key=transfer["key"], digest=args.digest, old_timer=binding.get("id", ""),
                           interval=binding.get("interval", 0))
        return dict(status="done", owner=owner, request=request)
    except Exception:
        release(active, args.pr, owner)
        raise


def release(active, pr, owner):
    if pr:
        state.release_pr(active, pr, owner)
    else:
        state.release_task(active, owner)


def _observe(snapshot, request, transfer):
    """Both the old chat and a deployment-wide lookup by destination key are required."""
    pr, task = request["pr"], request["task"]
    if (snapshot.get("complete") is not True or not timer.line(snapshot.get("proof"))
            or snapshot.get("source") != dict(id=request["source_chat"], task=task, pr=pr)
            or snapshot.get("key") != request["key"] or snapshot.get("pr") != pr):
        raise ValueError("Unable to verify the original chat and destination lookup")
    destination = snapshot["destination"]
    chat = ""
    if destination is not None:
        if (not isinstance(destination, dict) or not timer.line(destination.get("id"))
                or destination["id"] == request["source_chat"] or destination.get("task") != task
                or destination.get("pr") != pr or destination.get("digest") not in ("", request["digest"])):
            raise ValueError("Wrong destination or transferred context")
        chat = destination["id"]
    if transfer["destination"] and transfer["destination"] != chat:
        raise ValueError("Destination changed after confirmation")
    if not request["old_timer"]:
        if snapshot.get("timers") != []:
            raise ValueError("Unexpected timer on a manual task")
        return destination, None, None
    timers = timer.inspect_timers(snapshot, pr)
    previous = timers.pop(request["old_timer"], None)
    if previous and (previous["chat"] != request["source_chat"] or previous["interval"] != request["interval"]):
        raise ValueError("Original timer changed")
    new = next(iter(timers.values()), None)
    if new and not transfer["new_timer"]:
        pending = transfer.get("pending")
        if not pending or pending[-1] != "activate":
            raise ValueError("Replacement timer appeared without an activation attempt")
    if (len(timers) > 1 or (new and (new["chat"] != chat or new["interval"] != request["interval"]
                                    or (previous and previous["active"] and new["active"])))
            or (transfer["new_timer"] and new and transfer["new_timer"] != new["id"])
            or (transfer["new_timer"] and not new and not (transfer.get("stop") or transfer.get("rollback")))):
        raise ValueError("Inconsistent replacement timer")
    return destination, previous, new


def _next(request, transfer, destination, old, new):
    """Never revive the old timer while the replacement could still be active."""
    if transfer.get("stop"):
        if new:
            return "remove_new"
        return "remove_old" if old else "stopped"
    if transfer.get("rollback"):
        if new and new["active"]:
            raise ValueError("Replacement is active")
        if new:
            return "remove_new"
        if not request["old_timer"] or (old and old["active"]):
            return "restored"
        if not old:
            raise ValueError("Original timer missing")
        return "restore"
    sent = destination and destination["digest"] == request["digest"]
    if new and new["active"]:
        if not sent:
            raise ValueError("Active replacement without a verified context")
        return "retire" if old else "confirmed"
    if request["old_timer"] and not old:
        raise ValueError("Neither chat has a confirmed owner")
    if old and old["active"]:
        return "pause"
    if not destination:
        return "open"
    if not sent:
        return "send"
    if not request["old_timer"]:
        return "confirmed"
    if new:
        raise ValueError("Unexpected inactive replacement")
    return "activate"


def check(ctx, owner, request, path):
    args = ctx.inputs
    active = session.context(ctx)
    session.verify(ctx, active)
    target = args.pr or active.task
    snapshot = evidence.load(path)
    with timer.locked(active, target, owner) as (binding, _):
        transfer = binding["transfer"]
        destination, old, new = _observe(snapshot, request, transfer)
        if destination:
            transfer["destination"] = destination["id"]
        if new:
            transfer["new_timer"] = new["id"]
    pending = transfer.get("pending")
    unconfirmed = ""
    if pending:
        action = pending[-1]
        applied = dict(pause=old and not old["active"], open=destination,
                       send=destination and destination["digest"] == args.digest,
                       activate=new and new["active"], retire=not old, restore=old and old["active"],
                       remove_new=not new, remove_old=not old)
        success = bool(applied[action])
        outcome = "confirmed" if success else "absent"
        timer.record_readback(active, state.ActionKey(*pending), owner, outcome, snapshot["proof"])
        if not success:
            if action in ("restore", "retire", "remove_new", "remove_old"):
                if transfer["attempt_run"] == active.run:
                    unconfirmed = action
            else:
                transfer["rollback"] = True
        transfer.pop("pending")
    guarded = state.write_guard(snapshot)
    if not new and (snapshot.get("chat_granted") is not True or not guarded
                    or (old and snapshot.get("granted") is not True)):
        transfer["rollback"] = True
    chat = transfer["destination"]
    with timer.locked(active, target, owner) as (binding, _):
        # A concurrent stop may have arrived while recording the preceding host receipt.
        if binding["transfer"].get("stop"):
            transfer["stop"] = True
        if unconfirmed and not (transfer.get("stop") and unconfirmed in ("retire", "restore")):
            raise state.Conflict("Final timer change remains unconfirmed")
        op = _next(request, transfer, destination, old, new)
        if op == "stopped":
            binding.clear()
            binding["phase"] = "stopped"
            return dict(status="done", operation=op, chat="", replacement_timer="")
        if op in ("confirmed", "restored"):
            binding.pop("transfer")
            binding["phase"] = "active" if request["old_timer"] else "manual"
            if op == "confirmed":
                binding["chat"] = chat
                if new:
                    binding["id"] = new["id"]
            return dict(status="done", operation=op, chat=binding["chat"], replacement_timer=transfer["new_timer"])
        is_chat = op in CHAT_WRITES
        if not guarded or snapshot.get("chat_granted" if is_chat else "granted") is not True:
            raise state.Conflict("Missing current grant or verified write guard")
        version = transfer["key"] if is_chat else transfer["generation"]
        key = state.ActionKey(active.scope, target, "handoff_chat" if is_chat else "timer", version, op)
        binding["transfer"] = dict(transfer, pending=list(key), attempt_run=active.run)
    if state.begin_action(active, key, owner) != "perform":
        raise state.Conflict("Operation needs reconciliation")
    return dict(status="done", operation=op, chat=chat, replacement_timer=transfer["new_timer"])


def finish(ctx, owner, result, chat, detail):
    active = session.context(ctx)
    evidence.save(ctx.writes["transfer.json"], dict(result=result, chat=chat, detail=detail))
    if state.pr_owner(active, ctx.inputs.pr or active.task) == owner:
        release(active, ctx.inputs.pr, owner)
    return dict(status="done")
