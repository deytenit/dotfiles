"""Recheck immutable inputs on both sides of each delegated change."""

import hashlib
import json
from pathlib import Path

from implement import evidence
import state
from solve import session
from dispatch import admission


def claim(ctx):
    active, request = session.context(ctx)
    owner = state.task_owner(active)
    if request["dispatch"]:
        admission.accepted(active, owner, request["dispatch"])
    else:
        owner = owner or state.acquire_task(active)
    if not owner:
        raise ValueError("Another run owns this task")
    return dict(status="done", owner=owner, background=active.origin == "dispatch")


def owned(ctx, owner):
    active, request = session.context(ctx)
    if owner != state.task_owner(active):
        raise ValueError("Task reservation changed")
    return active, request


def text_digest(path):
    if not path or not Path(path).read_text(encoding="utf-8").strip():
        raise ValueError("Missing or empty run document")
    return session.digest(path)


def requirements(ctx, owner):
    _, request = owned(ctx, owner)
    parts = [request["kind"], request["assignment"], text_digest(ctx.reads["requirements.md"])]
    if ctx.reads["design.md"]:
        parts.append(text_digest(ctx.reads["design.md"]))
    return hashlib.sha256(json.dumps(parts).encode()).hexdigest()


def pin(ctx, owner):
    return dict(status="done", version=requirements(ctx, owner))


def plan(ctx, owner, version, previous=""):
    if requirements(ctx, owner) != version:
        raise ValueError("The requirements or approved design changed")
    spec = evidence.load(ctx.reads["scope.json"])
    if type(spec.get("visual")) is not bool:
        raise ValueError("The plan must identify visual changes")
    evidence.fingerprint(ctx.repo, spec.get("scope"))
    active, request = owned(ctx, owner)
    if request["dispatch"]:
        admission.accepted(active, owner, request["dispatch"])
        permitted = request["dispatch"]["scope"]
        if any(not any(Path(path).is_relative_to(root) for root in permitted) for path in spec["scope"]):
            raise ValueError("The plan exceeds its reserved write scope")
    stamp = text_digest(ctx.reads["plan.md"]) + session.digest(ctx.reads["scope.json"])
    if previous and stamp != previous:
        raise ValueError("Plan changed during implementation")
    return dict(status="done", stamp=stamp)


def proof_keys(candidate):
    checks = candidate.get("checks")
    if not isinstance(checks, list):
        return []
    return [state.identity_key(str(Path(check["proof"]))) for check in checks
            if isinstance(check, dict) and isinstance(check.get("proof"), str)]


def verify(ctx, owner, version, stamp, revision, rejected, used):
    plan(ctx, owner, version, stamp)
    text_digest(ctx.reads["implementation.md"])
    spec = evidence.load(ctx.reads["scope.json"])
    candidate = evidence.load(ctx.reads["candidate.json"])
    identity = evidence.current(ctx.repo, candidate)
    if (identity["requirements_id"] != version or identity["revision"] != revision
            or identity["scope"] != sorted(spec["scope"]) or not isinstance(candidate.get("implementer"), str)
            or not candidate["implementer"].strip()):
        raise ValueError("Implementation does not match the authorized assignment")
    if identity["diff_id"] in rejected:
        raise ValueError("A rejected change requires an actual correction before review")
    proofs = proof_keys(candidate)
    try:
        evidence.validate_checks(ctx.repo, candidate)
        for check in candidate["checks"]:
            path = Path(check["proof"])
            if (not path.is_relative_to(ctx.run) or state.identity_key(str(path)) in used
                    or check.get("diff_id") != identity["diff_id"]):
                raise ValueError("Supply new proof for the current diff in this private run")
            check["proof_id"] = session.digest(path)
        if spec["visual"] and not any(check.get("kind") == "visual" for check in candidate["checks"]):
            raise ValueError("Compare the affected visual states")
    except ValueError as error:
        return dict(status="done", retry=str(error), digest="", diff="", proofs=proofs)
    evidence.save(ctx.writes["evidence.json"], candidate)
    return dict(status="done", retry="", digest=session.digest(ctx.writes["evidence.json"]),
                diff=identity["diff_id"], proofs=proofs)


def reuse(ctx, owner):
    _, request = owned(ctx, owner)
    prior = request["reuse_review"]
    if prior:
        try:
            record = evidence.load(prior["path"])
            candidate = evidence.load(ctx.reads["evidence.json"])
            if (session.digest(prior["path"]) == prior["digest"]
                    and evidence.validate_review(record, candidate) == "pass"):
                evidence.save(ctx.writes["review.json"], record)
                evidence.write(ctx.writes["review.md"], f'Independent pass reused from {prior["path"]}\n')
                return dict(status="done", matched=True)
        except (ValueError, OSError):
            pass
    return dict(status="done", matched=False)


def approve(ctx, owner, version, stamp, digest):
    active, _ = owned(ctx, owner)
    plan(ctx, owner, version, stamp)
    if session.digest(ctx.reads["evidence.json"]) != digest:
        raise ValueError("Check results changed during review")
    candidate = evidence.load(ctx.reads["evidence.json"])
    evidence.validate_checks(ctx.repo, candidate)
    record = evidence.load(ctx.reads["review.json"])
    if evidence.validate_review(record, candidate) != "pass":
        raise ValueError("Review did not pass")
    state.record_check(active, candidate["diff_id"], "", session.digest(ctx.reads["review.json"]))
    return dict(status="done")


def begin(ctx, owner, operation, receipt):
    active, request = owned(ctx, owner)
    if request["dispatch"]:
        admission.accepted(active, owner, request["dispatch"])
    version = receipt["identity"]["diff_id"] if operation == "commit" else receipt["revision"]
    key = state.ActionKey(active.scope, active.task, operation, version, ctx.inputs.target)
    if state.begin_action(active, key, owner) != "perform":
        raise ValueError("Reconcile the previous operation before any further write")
    return dict(status="done", key=list(key))


def confirm(ctx, owner, key, receipt):
    active, _ = owned(ctx, owner)
    action = state.ActionKey(*key)
    outcome = "unknown" if receipt["outcome"] in ("unknown", "blocked") else "confirmed"
    proof = ctx.reads["receipt.json"]
    if state.receipt(active, action) != (outcome, proof):
        state.finish_action(active, action, owner, outcome, proof)
    return dict(status="done")


def finish(ctx, owner, outcome, detail):
    active, request = session.context(ctx)
    result = dict(task=active.task, run=active.run, profile=active.profile, origin=active.origin,
                  outcome=outcome, detail=detail, workspace=str(active.workspace),
                  request_id=ctx.inputs.request_id, grants=sorted(active.grants),
                  files={name: path for name, path in ctx.reads.items() if path})
    if ctx.reads["delivery.json"]:
        delivery = evidence.load(ctx.reads["delivery.json"])
        result.update(pr=delivery["pr"], revision=delivery["revision"],
                      delivery=delivery["outcome"], detail=delivery["reason"])
    if outcome == "draft_confirmed":
        state.link_pr(active, result["pr"])
    path = Path(ctx.writes["manifest.json"])
    if not state.task_owner(active) and path.exists() and evidence.load(path) == result:
        return dict(status="done")
    owned(ctx, owner)
    evidence.save(path, result)
    version, previous = state.read_summary(active)
    entry = f'[{active.run}](runs/{active.run}/{path.name}) — {outcome}'
    if entry not in previous:
        state.record_summary(active, version, f"{previous.rstrip()}\n\n{entry}\n".lstrip())
    if request["dispatch"]:
        admission.transition(active, owner, outcome, pr=result.get("pr", ""), detail=result["detail"])
    else:
        state.release_task(active, owner)
    return dict(status="done")


def monitoring(ctx):
    active, request = session.context(ctx)
    result = evidence.load(ctx.reads["manifest.json"])
    pr = result["pr"]
    if result["outcome"] != "draft_confirmed" or result["request_id"] != ctx.inputs.request_id:
        raise ValueError("No matching verified draft")
    chat = request["chat"]
    if request["dispatch"]:
        with state.transaction(active) as db:
            job = admission.latest(db, active.scope, active.task)
            if job["run"] != active.run or job["pr"] != pr or job["phase"] != "draft_confirmed":
                raise ValueError("The assignment changed before timer setup")
            chat = job["chat"]
    monitor = bool(request["dispatch"] or request["monitor"])
    owner = ""
    if monitor and chat and "timer" in active.grants:
        owner = state.pr_owner(active, pr) or state.acquire_pr(active, pr)
    return dict(status="done", schedule=dict(active=state.serialize(active), pr=pr, owner=owner, chat=chat,
                                              interval=request["interval"], requested=monitor))


def record_timer(ctx, schedule, outcome):
    active, _ = session.context(ctx)
    owner, pr = schedule["owner"], schedule["pr"]
    evidence.save(ctx.writes["monitoring.json"], dict(pr=pr, chat=schedule["chat"],
                  interval=schedule["interval"], outcome=outcome))
    if owner and state.pr_owner(active, pr) == owner:
        state.release_pr(active, pr, owner)
    return dict(status="done")
