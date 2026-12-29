"""Authorize only a bounded, independently verified correction on the pushed head."""

import json

from agent_runbooks import StepFailed

from deliver.flow import verified
from implement import evidence
from refine import session
from refine.iteration import records, require
import state


MAX_LINES = 500


def measure(delta, scope):
    if not isinstance(delta, dict) or delta.get("complete") is not True:
        raise ValueError("Incomplete diff since the last publication")
    require(delta, "base", "revision", "proof")
    paths = set()
    total = 0
    for row in records(delta, "files"):
        require(row, "path")
        if row["path"] in paths:
            raise ValueError("Duplicate diff path")
        paths.add(row["path"])
        for field in ("added", "deleted"):
            count = row.get(field)
            if type(count) is not int or count < 0:
                raise ValueError("Unknown line count in the publication diff")
            total += count
    if not paths or paths != set(scope):
        raise ValueError("Publication diff does not match the reviewed files")
    return total


def check_scope(report, decision, implementer, fixes, paths):
    require(report, "reviewer", "reason")
    if (report.get("independent") is not True or report["reviewer"].strip() == implementer.strip()
            or any(report.get(k) != decision[k] for k in ("pr", "target", "base", "revision", "diff_id"))):
        raise ValueError("Missing independent assessment for this exact publication diff")
    if (report.get("verdict") != "allow" or report.get("architecture_changed") is not False
            or report.get("only_fixes") is not True):
        raise ValueError("Scope requires human review. " + report["reason"])
    coverage = report.get("coverage")
    if not isinstance(coverage, dict) or set(coverage) != set(paths):
        raise ValueError("Missing issue or CI coverage for a changed file")
    mapped = set()
    for ids in coverage.values():
        if not isinstance(ids, list) or not ids or not all(isinstance(i, str) for i in ids):
            raise ValueError("Missing correction IDs")
        mapped.update(ids)
    if not fixes or mapped != {item["id"] for item in fixes}:
        raise ValueError("Publication scope differs from the verified corrections")


def gate(ctx, owner, receipt, assessed):
    active = session.owned(ctx, owner)
    args = ctx.inputs
    revision = receipt["revision"]
    key = state.ActionKey(active.scope, args.pr, "push", revision, args.target)
    push = state.receipt(active, key)
    if not push or push[0] != "confirmed" or push[1] != ctx.reads["receipt.json"]:
        raise ValueError("Unconfirmed push for this publication")
    where = (active.scope, args.pr, active.run, args.target, revision)
    with state.transaction(active) as db:
        row = db.execute("""SELECT fixes FROM refine_delivery WHERE scope=? AND pr=? AND run=?
                            AND target=? AND revision=? AND mode='publish' AND ready=0""", where).fetchone()
    if not row:
        raise ValueError("Missing pending delivery for this publication")
    decision = dict(pr=args.pr, target=args.target, run=active.run, revision=revision,
                    diff_id=receipt["identity"]["diff_id"], allowed=False)
    try:
        identity, digest = verified(ctx)
        if digest != receipt["digest"] or identity != receipt["identity"]:
            raise ValueError("Review or implementation evidence changed")
        snapshot = evidence.load(ctx.reads["snapshot.json"])
        require(snapshot, "published_revision")
        decision["base"] = snapshot["published_revision"]
        branch = evidence.load(receipt["observation"])
        delta = receipt.get("publication_delta")
        decision["lines"] = measure(delta, identity["scope"])
        if (branch.get("publication_delta") != delta or delta["base"] != decision["base"]
                or delta["revision"] != revision or revision == delta["base"]
                or branch.get("tip") != revision or branch.get("target") != args.target
                or branch.get("pr") != receipt["pr"] or receipt["pr"]["id"] != args.pr):
            raise ValueError("Publication base, PR or pushed head changed")
        if not 0 < decision["lines"] <= MAX_LINES:
            raise ValueError(f"Publication diff has {decision['lines']} lines. Allowed range is 1–{MAX_LINES}")
        if not assessed:
            raise ValueError("Publication assessment unavailable")
        report = evidence.load(ctx.reads["publication.json"])
        implementer = evidence.load(ctx.reads["evidence.json"])["implementer"]
        check_scope(report, decision, implementer, json.loads(row[0]), identity["scope"])
        decision.update(allowed=True, reason=report["reason"])
    except (ValueError, OSError) as exc:
        decision["reason"] = str(exc)
        with state.transaction(active) as db:
            if not db.execute("""UPDATE refine_delivery SET mode='held' WHERE scope=? AND pr=? AND run=?
                                 AND target=? AND revision=? AND mode IN ('publish','held') AND ready=0""",
                              where).rowcount:
                raise ValueError("Delivery changed during the publication check")
    evidence.save(ctx.writes["publication-gate.json"], decision)
    return dict(status="done", decision=decision)


def register(rb):
    checker = rb.executor("publication_checker", "Fresh independent scope reviewer, read-only")
    sources = ["snapshot.json", "receipt.json", "evidence.json", "review.json"]
    inspect = rb.step("refine_publication", executor=checker, prompt="publication.md",
                      inputs=["pr", "target"], reads=[*sources, "requirements.md", "pending.json", "observation.json"],
                      writes=["publication.json"])
    decide = rb.code("refine_publication_gate", run=gate, reads=[*sources, "publication.json"],
                     writes=["publication-gate.json"], reply={"decision": dict})

    def before_publish(owner, receipt):
        try:
            yield inspect()
            assessed = True
        except StepFailed:
            assessed = False
        return (yield decide(owner=owner, receipt=receipt, assessed=assessed)).decision

    return before_publish
