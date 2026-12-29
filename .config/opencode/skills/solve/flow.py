# /// script
# requires-python = ">=3.10"
# dependencies = ["agent-runbooks==2.2.0", "PyYAML==6.0.3"]
# ///
"""Drive a single isolated task through independent review and guarded delivery."""

import sys
from pathlib import Path

from agent_runbooks import Runbook, StepFailed, end

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parent / "_shared"), str(HERE.parent)]
from implement import evidence
from deliver.flow import register as register_delivery
from review.flow import register as register_review
from solve import gates, session
from refine import timer


rb = Runbook()
rb.here = str(HERE)
rb.inputs(repo=str, request_id=str, mode="draft", commit=False, push=False, pr_draft=False,
          expected_tip="", target="", pr_republish=False, external=False, allow_drafts=False,
          focus="", deep=False, timer=False)
controller = rb.executor("controller", "Trusted task controller, read-only project discovery")
worker = rb.executor("worker", "Isolated local implementation only, no service writes")
SPEC = ["requirements.md", "design.md"]
PLAN = SPEC + ["plan.md", "scope.json"]
PROOFS = ["evidence.json", "review.json"]

claim = rb.code("claim", run=gates.claim, reply={"owner": str, "background": bool})
intake = rb.step("intake", executor=controller, prompt="environment-discovery.md", reads=["request.json"],
                 writes=["requirements.md"], reply={"route": str, "isolated": bool, "provenance": str,
                                                     "revision": str, "question": str})
design = rb.step("design", executor=controller, prompt="../design/SKILL.md",
                 reads=["requirements.md"], writes=["design.md"])
pin = rb.code("pin", run=gates.pin, reads=SPEC, reply={"version": str})
approval = rb.human("approve_design", question="Approve this exact design <run>/design.md?",
                    choices=["approve", "decline"], writes="answer.md")
plan = rb.step("plan", executor=controller, prompt="../plan/SKILL.md", reads=SPEC,
               writes=["plan.md", "scope.json"])
check_plan = rb.code("check_plan", run=gates.plan, reads=PLAN, reply={"stamp": str})
implement = rb.step("implement", executor=worker, prompt="../implement/SKILL.md",
                    reads=PLAN + ["review.json"], writes=["implementation.md", "candidate.json"])
verify = rb.code("verify", run=gates.verify, reads=PLAN + ["implementation.md", "candidate.json"],
                 writes=["evidence.json"], reply={"retry": str, "digest": str, "diff": str, "proofs": list})
reuse = rb.code("reuse", run=gates.reuse, reads=["evidence.json"],
                writes=["review.json", "review.md"], reply={"matched": bool})
review = register_review(rb)
approve = rb.code("approve", run=gates.approve, reads=PLAN + PROOFS)
begin = rb.code("begin_write", run=gates.begin, reply={"key": list})
confirm = rb.code("confirm_write", run=gates.confirm, reads=["receipt.json"])
deliver = register_delivery(rb)
finish = rb.code("finish", run=gates.finish, reads=PLAN + PROOFS + [
    "request.json", "answer.md", "implementation.md", "review.md", "delivery.json"
], writes=["manifest.json"])


def execute(ctx, owner, background):
    task = yield intake()
    if not task.isolated or not task.provenance.strip() or not task.revision.strip():
        return "blocked", "Verify isolation, ownership and base revision"
    if task.route not in ("simple", "ordinary", "ambiguous"):
        return "blocked", "Unknown route"
    if task.route == "ambiguous":
        if not task.question.strip():
            return "blocked", "Missing material decision"
        if background:
            return "clarify", task.question
        yield design(question=task.question)
    version = (yield pin(owner=owner)).version
    if task.route == "ambiguous":
        if (yield approval()).choice != "approve":
            return "blocked", "Design not approved"
        if (yield pin(owner=owner)).version != version:
            return "blocked", "Design changed after approval"
    yield plan(route=task.route, requirements_id=version)
    stamp = (yield check_plan(owner=owner, version=version)).stamp
    retry = ""
    rejected = []
    used = []
    for attempt in range(3):
        if attempt:
            yield check_plan(owner=owner, version=version, previous=stamp)
        yield implement(revision=task.revision, requirements_id=version, retry=retry)
        checked = yield verify(owner=owner, version=version, stamp=stamp, revision=task.revision,
                               rejected=rejected, used=used)
        used = [*used, *checked.proofs]
        retry = checked.retry
        if retry:
            continue
        if not (yield reuse(owner=owner)).matched:
            verdict = yield from review(ctx)
            if verdict == "changes":
                rejected = [*rejected, checked.diff]
                retry = "Resolve confirmed review findings and repeat affected checks"
                continue
            if verdict != "pass":
                return "blocked", "Independent review " + verdict
        yield approve(owner=owner, version=version, stamp=stamp, digest=checked.digest)
        delivery = yield from deliver(ctx, owner=owner, begin=begin, confirm=confirm)
        if delivery in ("pushed", "saved"):
            return "verified", delivery
        if delivery == "draft_confirmed":
            return delivery, ""
        return "blocked", delivery
    return "blocked", retry


schedule = rb.code("monitoring", run=gates.monitoring, reads=["manifest.json"], reply={"schedule": dict})
record_timer = rb.code("record_timer", run=gates.record_timer, writes=["monitoring.json"])
ensure_timer, _ = timer.register(rb)


@rb.flow
def solve(ctx):
    try:
        reservation = yield claim()
        owner = reservation.owner
    except StepFailed:
        return end("blocked")
    try:
        outcome, detail = yield from execute(ctx, owner, reservation.background)
    except StepFailed as error:
        outcome, detail = "blocked", error.reason
    try:
        yield finish(owner=owner, outcome=outcome, detail=detail)
    except StepFailed:
        return end("blocked")
    if outcome == "draft_confirmed":
        follow = (yield schedule()).schedule
        if follow["requested"]:
            status = "blocked"
            if follow["owner"]:
                status = yield from ensure_timer(follow["active"], follow["pr"], follow["owner"],
                                                 ctx.inputs.timer, follow["chat"], follow["interval"])
            yield record_timer(schedule=follow, outcome=status)
            if status != "confirmed":
                return end(outcome, "Monitoring unconfirmed: " + status)
    return end(outcome)


if __name__ == "__main__":
    if sys.argv[1:2] == ["prepare"]:
        session.cli(sys.argv[2:])
    else:
        raise SystemExit(evidence.run(rb))
