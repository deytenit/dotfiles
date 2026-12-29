# /// script
# requires-python = ">=3.10"
# dependencies = ["agent-runbooks==2.2.0"]
# ///
"""Independent assessment followed by reconciliation and optional private drafts."""

import hashlib
import sys
from pathlib import Path

from agent_runbooks import Runbook, StepFailed, end

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from implement import evidence


SOURCES = ["evidence.json", "plan.md", "requirements.md", "design.md"]


def file_hash(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def source_digest(ctx):
    result = hashlib.sha256()
    for name in SOURCES:
        path = ctx.reads[name]
        if path and Path(path).is_file():
            result.update(name.encode())
            result.update(hashlib.sha256(Path(path).read_bytes()).digest())
    return result.hexdigest()


def inspect_subject(ctx, pinned=None):
    subject = evidence.load(ctx.reads["evidence.json"])
    if getattr(ctx.inputs, "external", False):
        evidence.identity(subject)
        require_text(subject, ["target"])
    else:
        evidence.current(ctx.repo, subject)
    if pinned and pinned != source_digest(ctx):
        raise ValueError("Review instructions or evidence changed")
    return subject


def pin(ctx):
    inspect_subject(ctx)
    return dict(status="done", pinned=source_digest(ctx))


def lock(ctx, pinned):
    subject = inspect_subject(ctx, pinned)
    assessment = evidence.load(ctx.reads["assessment.json"])
    evidence.validate_review(assessment, subject)
    return dict(status="done", initial=file_hash(ctx.reads["assessment.json"]))


def require_text(obj, fields):
    if not isinstance(obj, dict) or any(
        not isinstance(obj.get(k), str) or not obj[k].strip() for k in fields
    ):
        raise ValueError(f"Expected nonempty fields {fields}")


def check_target(snapshot, subject):
    if snapshot.get("target") != subject["target"] or evidence.identity(snapshot) != evidence.identity(subject):
        raise ValueError("Remote review target or version changed")


def summary(review):
    lines = [f'# Review — {review["verdict"]}', "", f'Version: {review["revision"]}',
             f'Reviewer: {review["reviewer"]}', f'Coverage: {review["coverage"]}']
    for finding in review["findings"]:
        lines += ["", f'## {finding["severity"]} — {finding["location"]}', finding["evidence"],
                  finding["impact"], f'Verify: {finding["verify"]}']
    if not review["findings"]:
        lines.append("No findings.")
    for key in ("risks", "gaps"):
        lines += ["", f"## {key.title()}", *[f"- {line}" for line in review[key] or ["None reported"]]]
    return "\n".join(lines) + "\n"


def record(ctx, pinned, initial):
    subject = inspect_subject(ctx, pinned)
    if file_hash(ctx.reads["assessment.json"]) != initial:
        raise ValueError("The original review was replaced")
    assessed = evidence.load(ctx.reads["assessment.json"])
    review = evidence.load(ctx.reads["reconciled.json"])
    verdict = evidence.validate_review(review, subject)
    if review["reviewer"] != assessed["reviewer"]:
        raise ValueError("Reviewer changed during reconciliation")
    removed = any(f["severity"] == "blocking" and f not in review["findings"] for f in assessed["findings"])
    if removed or set(assessed["gaps"]) - set(review["gaps"]) or (
        verdict == "pass" and assessed["verdict"] != "pass"
    ):
        require_text(review.get("resolution"), ["location", "evidence", "reason"])
    if getattr(ctx.inputs, "external", False):
        check_target(evidence.load(ctx.reads["remote.json"]), subject)
    indices = range(len(review["findings"]))
    duplicates = review.get("duplicates", [])
    if not isinstance(duplicates, list) or any(type(i) is not int or i not in indices for i in duplicates):
        raise ValueError("Unknown duplicate finding")
    pending = [i for i in indices if i not in duplicates]
    evidence.write(ctx.writes["review.md"], summary(review))
    evidence.save(ctx.writes["review.json"], review)
    return dict(status="done", verdict=verdict, pending=pending, saved=file_hash(ctx.writes["review.json"]))


def permit(ctx, pinned, saved, index):
    subject = inspect_subject(ctx, pinned)
    review = evidence.load(ctx.reads["review.json"])
    if file_hash(ctx.reads["review.json"]) != saved:
        raise ValueError("Verdict changed before drafting")
    draft = evidence.load(ctx.reads["preflight.json"])
    checks = ("granted", "private", "silent", "readback", "distinct")
    if not all(draft.get(key) is True for key in checks):
        return dict(status="done", approved="")
    check_target(draft, subject)
    finding = review["findings"][index]
    require_text(draft, ["text"])
    if draft["text"].lstrip().startswith("🤖") or any(
        draft.get(k) != finding[k] for k in ("severity", "location")
    ):
        raise ValueError("Draft does not match the reviewed finding")
    return dict(status="done", approved=file_hash(ctx.reads["preflight.json"]))


def confirm(ctx, approved):
    draft = evidence.load(ctx.reads["preflight.json"])
    observed = evidence.load(ctx.reads["observed.json"])
    if file_hash(ctx.reads["preflight.json"]) != approved:
        raise ValueError("Draft plan changed during writing")
    check_target(observed, draft)
    require_text(observed, ["id"])
    if (observed.get("private") is not True or observed.get("silent") is not True
            or any(observed.get(k) != draft[k] for k in ("location", "severity", "text"))):
        raise ValueError("Draft readback mismatch. Stop writing and alert the user")
    return dict(status="done")


def register(rb):
    checker = rb.executor("review_checker", "Fresh independent checker, read-only, no prior discussion")
    choose = rb.code("review_pin", run=pin, reads=SOURCES, reply={"pinned": str})
    assess = rb.step("review_assess", executor=checker, prompt="../review/code-reviewer.md",
                     reads=SOURCES, writes=["assessment.json"])
    freeze = rb.code("review_lock", run=lock, reads=SOURCES + ["assessment.json"], reply={"initial": str})
    discuss = rb.step("review_discuss", executor=checker, prompt="../review/review.md",
                      reads=SOURCES + ["assessment.json"], writes=["reconciled.json"])
    host = rb.executor("review_host", "Trusted host controller with current service readback")
    refresh = rb.step("review_refresh", executor=host, prompt="../review/environment.md",
                      reads=["evidence.json"], writes=["remote.json"])
    finish = rb.code("review_record", run=record, reads=SOURCES + ["assessment.json", "reconciled.json", "remote.json"],
                     writes=["review.json", "review.md"], reply={"verdict": str, "pending": list, "saved": str})
    prepare = rb.step("review_prepare", executor=host, prompt="../review/comments.md",
                      reads=["evidence.json", "review.json"], writes=["preflight.json"])
    check = rb.code("review_permit", run=permit, reads=SOURCES + ["review.json", "preflight.json"],
                    reply={"approved": str})
    draft = rb.step("review_draft", executor=host, prompt="../review/comments.md", reads=["preflight.json"],
                    reply={"outcome": str}, side_effects="Create exactly one authorized private draft without notification")
    readback = rb.step("review_readback", executor=host, prompt="../review/comments.md",
                       reads=["preflight.json"], writes=["observed.json"])
    verify = rb.code("review_confirm", run=confirm, reads=["preflight.json", "observed.json"])

    def steps(ctx):
        try:
            subject = yield choose()
            yield assess(focus=getattr(ctx.inputs, "focus", ""), deep=getattr(ctx.inputs, "deep", False))
            first = yield freeze(pinned=subject.pinned)
            yield discuss()
            remote = getattr(ctx.inputs, "external", False)
            if remote:
                yield refresh()
            result = yield finish(pinned=subject.pinned, initial=first.initial)
            if remote and ctx.inputs.allow_drafts and result.verdict != "incomplete":
                for index in result.pending:
                    yield prepare(action="prepare", index=index)
                    gate = yield check(pinned=subject.pinned, saved=result.saved, index=index)
                    if not gate.approved:
                        continue
                    attempt = yield draft(action="draft", approved=gate.approved)
                    if attempt.outcome not in ("submitted", "unknown"):
                        return "blocked"
                    yield readback(action="readback", outcome=attempt.outcome)
                    yield verify(approved=gate.approved)
            return result.verdict
        except StepFailed:
            return "blocked"

    return steps


rb = Runbook()
rb.here = str(Path(__file__).resolve().parent)
rb.inputs(repo=str, external=False, focus="", deep=False, allow_drafts=False)
steps = register(rb)


@rb.flow
def main(ctx):
    return end((yield from steps(ctx)))


if __name__ == "__main__":
    raise SystemExit(evidence.run(rb))
