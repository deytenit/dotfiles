# /// script
# requires-python = ">=3.10"
# dependencies = ["agent-runbooks==2.2.0", "PyYAML==6.0.3"]
# ///
"""One event or manual pass, one owner, one reviewed revision at most."""

import sys
from pathlib import Path

from agent_runbooks import Runbook, StepFailed, end

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parent / "_shared"), str(HERE.parent)]
from implement import evidence
from deliver.flow import register as register_delivery
from refine import actions, iteration, publication, session, timer
from review.flow import register as register_review


rb = Runbook()
rb.here = str(HERE)
rb.inputs(repo=str, project=str, profile="", task=str, source=str, pr=str, mode=str, target=str,
          expected_tip=str, tick="", chat="", timer_id="", stop=False, limit=3,
          **{grant: False for grant in session.GRANTS})
host = rb.executor("refine_host", "Trusted controller with live service access and current scoped permissions")
writer = rb.executor("refine_writer", "Local isolated changes and checks only")
claim = rb.code("refine_claim", run=session.claim, reply={"owner": str, "data": dict, "pending": dict})
admit = rb.code("refine_admit", run=session.admit, reply={"allowed": bool})
inspect = rb.step("refine_inspect", executor=host, prompt="inspect.md",
                  inputs=["pr", "mode", "target", "expected_tip"], writes=["snapshot.json"])
scan = rb.code("refine_scan", run=iteration.read_snapshot, reads=["snapshot.json"],
               writes=["pending.json"], reply={"scan": dict})
classify = rb.step("refine_assess", executor=host, prompt="inspect.md", reads=["pending.json"],
                   writes=["decisions.json"])
SPEC = ["requirements.md", "plan.md"]
assess = rb.code("refine_plan", run=iteration.assess, reads=["decisions.json"], writes=SPEC, reply={"plan": dict})
implement = rb.step("refine_implement", executor=writer, prompt="../implement/SKILL.md",
                    reads=SPEC, writes=["candidate.json", "implementation.md"])
verify = rb.code("refine_verify", run=iteration.verify, reads=SPEC + ["candidate.json", "implementation.md"],
                 writes=["evidence.json"], reply={"stamp": str})
review = register_review(rb)
approve = rb.code("refine_approve", run=iteration.approve, reads=SPEC + ["evidence.json", "review.json"])
begin = rb.code("refine_begin", run=actions.delivery_begin, reads=["publication-gate.json"], reply={"key": list})
confirm = rb.code("refine_confirm", run=actions.delivery_confirm, reads=["receipt.json"])
deliver = register_delivery(rb, before_publish=publication.register(rb))
revision = rb.code("refine_revision", run=actions.delivery_revision, reads=["delivery.json"],
                   reply={"revision": str, "detail": str})
inventory = rb.step("refine_inventory", executor=host, prompt="inspect.md", reads=["delivery.json"],
                    inputs=["pr", "target"], writes=["inventory.json"])
new_jobs = rb.code("refine_jobs", run=actions.new_jobs, reads=["inventory.json"], reply={"jobs": list, "notes": list})
stage = rb.code("refine_stage", run=actions.stage, writes=["intent.json"], reply={"result": str})
probe = rb.step("refine_probe", executor=host, prompt="operation.md", reads=["intent.json"],
                writes=["observation.json"])
apply = rb.step("refine_apply", executor=host, prompt="operation.md", reads=["intent.json", "observation.json"],
                side_effects="Perform this single guarded operation once")
readback = rb.step("refine_readback", executor=host, prompt="operation.md", reads=["intent.json"],
                   writes=["observation.json"])
observe = rb.code("refine_check", run=actions.observe, reads=["intent.json", "observation.json"],
                  reply={"result": str})
progress = rb.code("refine_progress", run=iteration.progress, reply={"notices": list})
finish = rb.code("refine_finish", run=session.finish, reads=[
    "snapshot.json", "pending.json", "decisions.json", "implementation.md", "evidence.json", "review.json",
    "delivery.json", "publication.json", "publication-gate.json", "inventory.json", "timer-observation.json"
], writes=["refinement.json"])
ensure_timer, stop_timer = timer.register(rb)


def perform(owner, user, job):
    result = (yield stage(owner=owner, job=job)).result
    for after in (False, True):
        if result and result != "perform":
            break
        if after:
            try:
                yield apply(operation=job["operation"])
            except StepFailed:
                pass  # The host may have completed the operation before losing the response.
            yield readback()
        else:
            yield probe()
        result = (yield observe(owner=owner, job=job, user=user, after=after)).result
    return result


def process(owner, user, jobs, result, *, questions=()):
    for job in jobs:
        outcome = yield from perform(owner, user, job)
        operation = job["operation"]
        if job in questions:
            result["notify"].append(f'{job["item"]} — {outcome}\n{job["answer"]}')
        if outcome == "stopped":
            continue
        result["actions"].append(dict(operation=operation, item=job["item"], revision=job["revision"],
                                      checks=job.get("checks", []), outcome=outcome))
        if outcome == "absent":
            saved = yield progress(owner=owner, done=[], failed=[dict(issue=actions.action_issue(job))],
                                   reason=f"{operation} did not take effect",
                                   single=operation == "checks" and "subject" in job)
            result["notify"].extend(saved.notices)
        if outcome != "confirmed":
            message = f'{operation} {job["item"]} — {outcome}'
            if operation == "review_draft" and outcome == "missing permission":
                message += "\n" + job["text"]
            result["notes"].append(message)
            if operation in actions.CLEANUP and (result.get("delivery") or outcome == "unknown"):
                result["notify"].append(message)
            if operation in ("checks", "checks_on_demand", "neuroreview"):
                result["waiting"] = True


def update(ctx, owner, plan, result):
    yield implement(revision=ctx.inputs.expected_tip, requirements_id=plan["version"])
    checked = yield verify(owner=owner, plan=plan)
    if not checked.stamp:
        return "No change to deliver"
    verdict = yield from review(ctx)
    if verdict != "pass":
        return "Independent review " + verdict
    yield approve(owner=owner, plan=plan, stamp=checked.stamp)
    delivered = yield from deliver(ctx, owner=owner, begin=begin, confirm=confirm)
    if delivered not in ("draft_confirmed", "republished", "awaiting_publication"):
        return "Delivery " + delivered
    verified = yield revision(owner=owner)
    result["revision"] = verified.revision
    result["delivery"] = delivered
    if delivered == "awaiting_publication":
        result["waiting"] = True
        result["notify"].append(f"Manual publication required for {verified.revision}. {verified.detail}")
    return ""


def follow_up(ctx, owner, user, fixes, result):
    held = result.get("delivery") == "awaiting_publication"
    if ctx.inputs.mode == "publish" and not held:
        yield inventory(revision=result["revision"])
    batch = yield new_jobs(owner=owner, revision=result["revision"], fixes=fixes, held=held)
    result["notes"].extend(batch.notes)
    yield from process(owner, user, batch.jobs, result)


def execute(ctx, reservation, result):
    owner = reservation.owner
    args = ctx.inputs
    if reservation.pending:
        status = yield from ensure_timer(reservation.data, args.pr, owner, args.timer,
                                         **reservation.pending, read_only=True)
        result["timer"] = status
        if status != "confirmed":
            result["notes"].append("Schedule unconfirmed. Verify the original creation attempt.")
            return "blocked"
        if not (yield admit(owner=owner)).allowed:
            return "quiet"
    if not args.stop:
        yield inspect()
        snapshot = (yield scan(owner=owner)).scan
    if args.stop or snapshot["stop"]:
        status = yield from stop_timer(reservation.data, args.pr, owner, args.timer)
        result["timer"] = status
        return "stopped" if status == "stopped" else "blocked"
    result["waiting"] = snapshot["waiting"]
    result["waiting_checks"] = snapshot.get("waiting_checks", [])
    result["unverified_checks"] = snapshot.get("unverified_checks", [])
    result["notify"].extend(snapshot["notices"])
    jobs = snapshot["jobs"]
    if snapshot["followup"]:
        yield from follow_up(ctx, owner, snapshot["user"], snapshot["followup"], result)
    if not snapshot["items"]:
        yield from process(owner, snapshot["user"], jobs, result)
        if snapshot["followup"] or any(a["operation"] in actions.CLEANUP and a["outcome"] == "confirmed"
                                       for a in result["actions"]):
            return "updated"
        return "waiting" if result["waiting"] else "quiet"
    yield classify()
    plan = (yield assess(owner=owner, items=snapshot["items"])).plan
    result["notes"].extend(plan["notes"])
    questions = []
    for job in plan["jobs"]:
        request = dict(job, revision=args.expected_tip)
        if "answer" in job:
            questions.append(request)
        if request not in jobs:
            jobs.append(request)
    yield from process(owner, snapshot["user"], jobs, result, questions=questions)
    done = plan["done"] + [job["subject"] for job in plan["jobs"]]
    failed = plan["unresolved"]
    reason = "Unresolved signal"
    fixes = plan["fixes"]
    if fixes and snapshot.get("held"):
        result["notes"].append("Waiting for human publication before another delivery")
    elif fixes:
        try:
            reason = yield from update(ctx, owner, plan, result)
        except StepFailed as error:
            reason = error.reason
        if reason:
            failed.extend(fixes)
            result["notes"].append(reason)
        else:
            done.extend(fixes)
    saved = yield progress(owner=owner, done=done, failed=failed, reason=reason or "Processed")
    result["notify"].extend(saved.notices)
    if fixes and result.get("delivery"):
        yield from follow_up(ctx, owner, snapshot["user"], fixes, result)
        return "waiting" if result["delivery"] == "awaiting_publication" else "updated"
    if failed:
        return "blocked"
    if questions:
        answers = [a for a in result["actions"] if a["operation"] == "review_draft"]
        return "answered" if answers and all(a["outcome"] == "confirmed" for a in answers) else "blocked"
    if any(a["operation"] in actions.CLEANUP and a["outcome"] == "confirmed" for a in result["actions"]):
        return "updated"
    return "waiting" if result["waiting"] else "quiet"


@rb.flow
def refine(ctx):
    try:
        reservation = yield claim()
    except StepFailed:
        return end("blocked")
    if not reservation.owner:
        if ctx.inputs.stop:
            return end("blocked", "Stop requested. Verify timer cleanup with the current PR owner.")
        return end("quiet")
    result = dict(revision=ctx.inputs.expected_tip, actions=[], notes=[], notify=[], waiting=False)
    try:
        outcome = yield from execute(ctx, reservation, result)
    except StepFailed as error:
        result["notes"].append(error.reason)
        outcome = "blocked"
    try:
        yield finish(owner=reservation.owner, result=dict(result, outcome=outcome))
    except StepFailed:
        return end("blocked")
    return end(outcome)


if __name__ == "__main__":
    if sys.argv[1:2] == ["prepare"]:
        session.cli(sys.argv[2:])
    else:
        raise SystemExit(evidence.run(rb))
