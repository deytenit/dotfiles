"""One recurring schedule per canonical PR, shared by solve, refine and handoff."""

import json
from contextlib import contextmanager

from implement import evidence
from profiles import DEFAULT_REFINE_MINUTES
import state


@contextmanager
def _binding(db, scope, pr):
    db.execute("""CREATE TABLE IF NOT EXISTS pr_timers (
        scope TEXT, pr TEXT, binding TEXT, PRIMARY KEY(scope, pr))""")
    row = db.execute("SELECT binding FROM pr_timers WHERE scope=? AND pr=?", (scope, pr)).fetchone()
    binding = json.loads(row[0]) if row else {}
    yield binding
    changed = json.dumps(binding)
    if binding and (not row or row[0] != changed):
        db.execute("INSERT OR REPLACE INTO pr_timers VALUES (?, ?, ?)", (scope, pr, changed))


@contextmanager
def locked(active, pr, owner):
    """Keep the owner check and the binding change in one short transaction."""
    with state.transaction(active) as db:
        if not owner or not db.execute("""
            SELECT 1 FROM reservations WHERE scope=? AND target=? AND task=? AND run=? AND owner=?
        """, (active.scope, pr, active.task, active.run, owner)).fetchone():
            raise state.Conflict("PR reservation changed")
        with _binding(db, active.scope, pr) as binding:
            yield binding, db


def _stop(binding):
    phase = binding.get("phase")
    if phase == "transfer":
        # Both chats must be reconciled before a pending transfer can be stopped.
        binding["transfer"]["stop"] = True
        return "blocked"
    if phase in (None, "manual", "stopped"):
        binding.update(phase="stopped")
        return "stopped"
    binding.update(phase="stopping")
    return ""


def request_stop(active, pr):
    """Latch an explicit stop without acquiring or changing another run's reservation."""
    if state.linked_task(pr, home=active.home) != (active.scope, active.project, active.source, active.task):
        raise state.Conflict("Stop request does not match the saved PR and task")
    with state.transaction(active) as db, _binding(db, active.scope, pr) as binding:
        _stop(binding)


def _open(binding):
    return binding.get("phase") in (None, "active", "manual")


def allowed(active, pr, owner):
    try:
        with locked(active, pr, owner) as (binding, _):
            return _open(binding)
    except state.Conflict:
        return False


def admit(active, pr, owner, chat="", tick="", timer_id=""):
    """Reserve each delivered tick exactly once, including across worker restarts."""
    try:
        with locked(active, pr, owner) as (binding, db):
            if not _open(binding):
                return False
            if not tick and not timer_id:
                return True
            if (not tick.strip() or not timer_id or binding.get("phase") != "active"
                    or binding["id"] != timer_id or binding["chat"] != chat):
                return False
            db.execute("""CREATE TABLE IF NOT EXISTS timer_ticks (
                scope TEXT, pr TEXT, timer TEXT, tick TEXT, PRIMARY KEY(scope, pr, timer, tick))""")
            return bool(db.execute("INSERT OR IGNORE INTO timer_ticks VALUES (?, ?, ?, ?)",
                                   (active.scope, pr, timer_id, tick)).rowcount)
    except state.Conflict:
        return False


def line(value):
    return isinstance(value, str) and value.strip() and value.splitlines() == [value] and "\0" not in value


def inspect_timers(snapshot, pr):
    """Absence requires a complete authoritative lookup across chats for this PR."""
    if (snapshot.get("pr") != pr or snapshot.get("complete") is not True
            or not line(snapshot.get("proof")) or snapshot.get("supported") is not True
            or not isinstance(snapshot.get("timers"), list)):
        raise ValueError("Incomplete timer lookup")
    result = {}
    for item in snapshot["timers"]:
        if (not isinstance(item, dict) or item.get("pr") != pr or not line(item.get("chat"))
                or not line(item.get("id")) or item["id"] in result
                or type(item.get("interval")) is not int or item["interval"] <= 0
                or item.get("recurring") is not True or type(item.get("active")) is not bool):
            raise ValueError("Inconsistent timer record")
        result[item["id"]] = item
    return result


def record_readback(active, key, owner, outcome, proof):
    """Adopt an interrupted receipt only from current, independent readback."""
    receipt = state.receipt(active, key)
    if not receipt:
        return
    if receipt[0] == "confirmed":
        if outcome != "confirmed":
            raise state.Conflict("Confirmed result changed")
        return
    if receipt[0] == "absent" and outcome == "absent":
        return
    if state.begin_action(active, key, owner) not in ("perform", "reconcile"):
        raise state.Conflict("Missing current grant or owner")
    state.finish_action(active, key, owner, outcome, proof)


def _prepare(ctx, data, pr, owner, granted, operation, chat, interval):
    active = state.deserialize(data)
    outcome = ""
    with locked(active, pr, owner) as (binding, _):
        phase = binding.get("phase")
        if operation == "delete":
            outcome = _stop(binding)
        elif (not line(chat) or type(interval) is not int or interval <= 0
              or phase in ("stopping", "stopped", "transfer")
              or (binding and (binding.get("chat") != chat or binding.get("interval", interval) != interval))):
            outcome = "blocked"
        if not outcome and (granted is not True or "timer" not in active.grants
                            or active.grant_source not in ("request", "automation")):
            outcome = "blocked"
        if not outcome and operation == "create":
            binding.update(phase="starting", chat=chat, interval=interval)
        target = dict(pr=pr, chat=binding.get("chat", ""), interval=binding.get("interval", interval),
                      timer_id=binding.get("id", ""))
    return dict(status="done", outcome=outcome, target=target)


def _observe(ctx, data, owner, target, operation, after, path):
    active = state.deserialize(data)
    pr = target["pr"]
    snapshot = evidence.load(path)
    if snapshot.get("supported") is False and snapshot.get("pr") == pr:
        with locked(active, pr, owner) as (binding, _):
            if binding.get("phase") == "starting" and not binding.get("id") and not binding.get("pending"):
                binding.update(phase="manual")
        return dict(status="done", outcome="unsupported", target=target)
    timers = inspect_timers(snapshot, pr)
    with locked(active, pr, owner) as (binding, _):
        if len(timers) > 1 or binding.get("phase") != {"create": "starting", "delete": "stopping"}[operation]:
            raise state.Conflict("Timer state changed")
        timer = next(iter(timers.values()), None)
        if timer and operation == "delete" and not binding.get("id"):
            raise state.Conflict("Cannot delete an unbound timer")
        if timer and (timer["chat"] != binding["chat"] or timer["interval"] != binding["interval"]
                      or timer["id"] != binding.get("id", timer["id"])
                      or (operation == "create" and not timer["active"])):
            raise state.Conflict("Unexpected timer binding")
        pending = binding.get("pending")
        if timer:
            target = dict(target, timer_id=timer["id"])
            binding["id"] = timer["id"]
    if pending:
        observed = bool(timer) == (pending[4] == "create")
        outcome = "confirmed" if observed else "absent"
        record_readback(active, state.ActionKey(*pending), owner, outcome, snapshot["proof"])
    complete = bool(timer) == (operation == "create")
    with locked(active, pr, owner) as (binding, _):
        if operation == "create" and binding.get("phase") != "starting":
            raise state.Conflict("Stop requested during timer setup")
        binding.pop("pending", None)
        if complete:
            binding.pop("replaces", None)
            binding["phase"] = "active" if timer else "stopped"
            return dict(status="done", outcome="confirmed" if timer else "stopped", target=target)
        if operation == "create" and binding.get("id"):
            # A complete empty read retires the missing ID. Keep it as the retry key for its successor.
            binding["replaces"] = binding.pop("id")
            target = dict(target, timer_id="")
        if after or pending or not state.write_guard(snapshot) or snapshot.get("granted") is not True:
            if operation == "create":
                binding["phase"] = "manual"
            return dict(status="done", outcome="blocked", target=target)
        version = json.dumps([target["chat"], target["interval"], binding.get("replaces", target["timer_id"])])
        key = state.ActionKey(active.scope, pr, "timer", version, operation)
        binding["pending"] = list(key)
    if state.begin_action(active, key, owner) != "perform":
        raise state.Conflict("Reconcile pending timer operation")
    return dict(status="done", outcome="", target=target)


def register(rb):
    from agent_runbooks import StepFailed, files

    reply = {"outcome": str, "target": dict}
    prepare = rb.code("timer_prepare", run=_prepare, reply=reply)
    observe = rb.code("timer_check", run=_observe, reply=reply)
    host = rb.executor("timer_host", "Trusted schedule host. Check the current owner and grants before writes")
    inspect = rb.step("timer_inspect", executor=host, prompt="../refine/timer.md",
                      writes=["timer-observation.json"])
    writes = {name: rb.step("timer_" + name, executor=host, prompt="../refine/timer.md",
                            reads=["timer-observation.json"], side_effects="timer")
              for name in ("create", "delete")}

    def change(data, pr, owner, granted, operation, chat="", interval=DEFAULT_REFINE_MINUTES, read_only=False):
        try:
            result = yield prepare(data=data, pr=pr, owner=owner, granted=granted, operation=operation,
                                   chat=chat, interval=interval)
            for after in (False, True):
                if result.outcome:
                    return result.outcome
                if after:
                    yield writes[operation](**result.target)
                reply = yield inspect(**result.target)
                result = yield observe(data=data, owner=owner, target=result.target, operation=operation,
                                       after=after or read_only, path=files(reply)["timer-observation.json"])
                if read_only:
                    return result.outcome or "blocked"
            return result.outcome
        except StepFailed:
            return "unknown"

    def ensure_timer(context_dict, pr, owner, granted, chat, interval=DEFAULT_REFINE_MINUTES, *, read_only=False):
        return (yield from change(context_dict, pr, owner, granted, "create", chat, interval, read_only))

    def stop_timer(context_dict, pr, owner, granted):
        return (yield from change(context_dict, pr, owner, granted, "delete"))

    return ensure_timer, stop_timer
