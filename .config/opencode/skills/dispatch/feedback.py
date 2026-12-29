"""One task's ticket operations, independent of the solve reservation."""

import re
import sys
from pathlib import Path

from agent_runbooks import StepFailed

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parent / "_shared"), str(HERE.parent)]
import state
from dispatch.ledger import Backlog, size_skip, within_limit


GRANT = {
    "draft_question": "ticket_draft",
    "question": "ticket_send", "mention": "ticket_send",
    "transition": "ticket_transition",
    "schedule": "ticket_schedule",
}
IDENTITY = ("key", "source", "version", "assignment", "operation")
LOCAL_LINK = re.compile(r"file://|(?<![\w/])(?:~/|/(?:Users|home|tmp|private/tmp)/)", re.IGNORECASE)


def plan(ctx, data, candidate, accepted, grants):
    active = state.deserialize(data)
    state.resume_run(active)
    if active.task != candidate["key"] or not active.profile or active.origin != "dispatch":
        raise ValueError("Expected the registered dispatch task")
    result = dict(key=active.task, version=candidate["version"], text="", status="silent", receipts=[])
    deferred = (candidate["decision"] in ("skip", "blocked") and candidate["work"] == "free"
                and candidate.get("reply"))
    if candidate["decision"] != "clarify" and not deferred:
        transition = (candidate["decision"] == "ready" and accepted is True
                      and within_limit(candidate) and "ticket_transition" in grants)
        return dict(status="done", report=result, actions=["transition"] if transition else [])

    text = candidate["reply"] if deferred else candidate["next"]
    result.update(status="local", text=text.replace("🤖", "").strip())
    actions = []
    if "ticket_send" in grants:
        actions.extend(["question", "mention"])
        if "ticket_schedule" in grants and size_skip(candidate) and not accepted:
            actions.append("schedule")
    elif "ticket_draft" in grants:
        actions.append("draft_question")
    if actions and (not result["text"] or "@" in text or LOCAL_LINK.search(text)):
        return dict(status="done", report=dict(result, status="blocked"), actions=[])
    return dict(status="done", report=result, actions=actions)


def key_for(active, request):
    operation = request["operation"]
    return state.ActionKey(active.scope, active.task, GRANT[operation], request["version"], operation)


def saved(db, key):
    row = db.execute("""
        SELECT owner, outcome, proof FROM actions
        WHERE scope=? AND target=? AND operation=? AND version=? AND item=?
    """, key).fetchone()
    if not row:
        return dict(owner="", outcome="unseen", proof="")
    return dict(owner=row[0], outcome=row[1], proof=row[2])


def lookup(ctx, data, request):
    active = state.deserialize(data)
    with state.transaction(active) as db:
        previous = saved(db, key_for(active, request))
        if request["operation"].startswith("draft_"):
            public = dict(request, operation=request["operation"].removeprefix("draft_"))
            published = saved(db, key_for(active, public))
            if published["outcome"] in ("perform", "unknown", "confirmed"):
                previous = dict(owner="", outcome="local", proof=published["proof"])
    return dict(status="done", entry=previous)


def observe(ctx, data, request, before, observation, after, grants):
    """Compare the pre-read token inside the transaction. A competing attempt invalidates a stale read."""
    active = state.deserialize(data)
    key = key_for(active, request)

    def stop(outcome):
        return dict(status="done", entry=dict(owner="", outcome=outcome, proof=""))

    if request["operation"] == "schedule":
        if (not request.get("target") or observation.get("target") != request["target"]
                or not request["parent"] or observation.get("parent") != request["parent"]
                or observation.get("work") != "free"):
            return stop("unknown" if after else "blocked")
    if (not all(observation.get(name) == request[name] for name in IDENTITY)
            or not isinstance(observation.get("proof"), str) or not observation["proof"].strip()
            or observation.get("outcome") not in ("absent", "confirmed", "unknown")
            or type(observation.get("authorized")) is not bool):
        return stop("unknown" if after else "blocked")

    with state.transaction(active) as db:
        current = saved(db, key)
        if current["outcome"] == "confirmed":
            return dict(status="done", entry=current)
        if before != current:
            return stop("unknown")

        outcome = observation["outcome"]
        if not after and current["outcome"] == "perform" and outcome == "unknown":
            # A second reader cannot invalidate a writer that may still confirm its own call.
            return stop("unknown")
        if not after and outcome == "absent":
            backlog = Backlog(db, active.source)
            version, run, decision, complete = backlog._saved(active.task)
            if decision and "operator_comment" in decision:
                return stop("blocked")
            if request["operation"] == "schedule" and (
                    not complete or version != request["version"] or run != active.run
                    or not size_skip(decision) or backlog._claimed(backlog.pilot(active.task))):
                return stop("blocked")
            if not observation["authorized"] or key.operation not in grants or not state.write_guard(observation):
                return stop("local" if key.operation == "ticket_draft" else "blocked")
            if current["outcome"] in ("perform", "unknown") and observation.get("stopped") is not True:
                return stop("unknown")
            outcome = "perform"

        # Feedback must never acquire or release a worker's task reservation.
        entry = dict(owner=state.new_run_id(), outcome=outcome, proof=observation["proof"])
        db.execute("""
            INSERT INTO actions (scope, target, operation, version, item, owner, outcome, proof)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT DO UPDATE SET owner=excluded.owner, outcome=excluded.outcome, proof=excluded.proof
        """, (*key, entry["owner"], outcome, entry["proof"]))
        return dict(status="done", entry=entry)


def register(rb):
    host = rb.executor("feedback_host", "Trusted host with scoped access and independent service readback")
    prepare = rb.code("feedback_plan", run=plan, reply={"report": dict, "actions": list})
    previous = rb.code("feedback_lookup", run=lookup, reply={"entry": dict})
    record = rb.code("feedback_record", run=observe, reply={"entry": dict})
    prompt = "prompts/notify.md"
    fields = {name: {"type": "string"} for name in (*IDENTITY, "proof")}
    fields.update(authorized={"type": "boolean"},
                  outcome={"type": "string", "enum": ["absent", "confirmed", "unknown"]})
    schema = {"type": "object", "required": list(fields), "additionalProperties": False,
              "properties": dict(fields, target={"type": "string"}, parent={"type": "string"}, work={"type": "string"},
                                 stopped={"type": "boolean"}, guarded={"type": "boolean"},
                                 local_guard={"type": "object"})}
    read = rb.step("feedback_read", executor=host, prompt=prompt, reply={"observation": schema})
    writes = {name: rb.step("feedback_" + name, executor=host, prompt=prompt, side_effects=grant)
              for name, grant in GRANT.items()}

    def check(data, request, before, grants, after=False):
        try:
            reply = yield read(**request, phase="after" if after else "before",
                               previous=before["outcome"], proof=before["proof"])
            observation = reply.observation
        except StepFailed:
            observation = {}
        result = yield record(data=data, request=request, before=before, observation=observation,
                              after=after, grants=grants)
        return result.entry

    def notify(context_dict, candidate, accepted, grants, schedule_target=""):
        batch = yield prepare(data=context_dict, candidate=candidate, accepted=accepted, grants=grants)
        result = dict(batch.report, receipts=[])
        for operation in batch.actions:
            text = ""
            if operation == "question":
                text = "🤖 " + result["text"]
            elif operation.startswith("draft_"):
                text = result["text"]
            request = dict(source=context_dict["source"], key=result["key"], version=result["version"],
                           assignment=candidate["assignment"], operation=operation, text=text,
                           parent=result["receipts"][0]["proof"] if operation in ("mention", "schedule") else "")
            if operation == "schedule":
                request["target"] = schedule_target
            entry = (yield previous(data=context_dict, request=request)).entry
            if entry["outcome"] not in ("confirmed", "local"):
                entry = yield from check(context_dict, request, entry, grants)
            if entry["outcome"] == "perform":
                try:
                    yield writes[operation](**request, proof=entry["proof"])
                except StepFailed:
                    pass
                entry = yield from check(context_dict, request, entry, grants, after=True)
            result["status"] = entry["outcome"]
            result["receipts"].append(dict(operation=operation, outcome=entry["outcome"], proof=entry["proof"]))
            if entry["outcome"] not in ("confirmed", "local"):
                break
        return result

    return notify
