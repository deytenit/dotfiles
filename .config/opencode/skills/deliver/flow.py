# /// script
# requires-python = ">=3.10"
# dependencies = ["agent-runbooks==2.2.0"]
# ///
"""Keep writes in scoped host steps. Only independent observations can advance delivery."""

import hashlib
import json
import sqlite3
import sys
from contextlib import closing
from pathlib import Path

from agent_runbooks import Runbook, StepFailed, end, files

SKILLS = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(SKILLS / "_shared"), str(SKILLS)]
import state
from implement import evidence


ROUTES = {"save": (), "push": ("commit", "push"), "draft": ("commit", "push", "draft"),
          "publish": ("commit", "push", "publish")}
GRANT = {"commit": "commit", "push": "push", "draft": "pr_draft", "publish": "pr_republish"}
OUTCOME = {"push": "pushed", "draft": "draft_confirmed", "publish": "republished"}
READ = {"inspect": "inspect", "commit": "read_commit", "push": "read_branch",
        "draft": "read_pr", "publish": "read_pr"}
PROOFS = ["evidence.json", "review.json"]


def line(value):
    return isinstance(value, str) and bool(value.strip()) and value.splitlines() == [value] and "\0" not in value


def verified(ctx):
    try:
        changes = evidence.load(ctx.reads["evidence.json"])
        identity = evidence.validate_checks(ctx.repo, changes)
    except (ValueError, OSError) as exc:
        raise ValueError(f"Return to implement for checks. {exc}") from exc
    try:
        review = evidence.load(ctx.reads["review.json"])
        if evidence.validate_review(review, changes) != "pass":
            raise ValueError("An independent pass is required")
    except (ValueError, OSError) as exc:
        raise ValueError(f"Return to review. {exc}") from exc
    proofs = [hashlib.sha256(Path(check["proof"]).read_bytes()).hexdigest() for check in changes["checks"]]
    digest = hashlib.sha256(json.dumps([changes, review, proofs], sort_keys=True).encode()).hexdigest()
    return identity, digest


def check_request(args):
    if args.mode not in ROUTES:
        raise ValueError("Expected save, push, draft or publish")
    if not Path(args.repo).is_absolute() or not Path(args.repo).is_dir():
        raise ValueError("Identify the working copy")
    if args.mode == "save":
        return
    if not line(args.expected_tip) or not line(args.target):
        raise ValueError("Supply the canonical target and expected remote tip")


def check_permissions(args, actions):
    for action in actions:
        if not getattr(args, GRANT[action]):
            raise ValueError(f"Missing permission for {GRANT[action]}")


def check_pr(pr, previous, phase, args, revision, title):
    if pr is not None:
        if (not isinstance(pr, dict) or not line(pr.get("id")) or not line(pr.get("revision"))
                or not line(pr.get("title")) or not isinstance(pr.get("description"), str)
                or any(not isinstance(pr.get(k), list) for k in ("reviewers", "assignees"))
                or any(type(pr.get(k)) is not bool for k in ("draft", "private", "human_published"))):
            raise ValueError("Missing or ambiguous PR state")
        if pr["draft"] != pr["private"] or (not pr["draft"] and not pr["human_published"]):
            raise ValueError("Cannot prove private draft or prior human publication")
    if args.mode == "publish" and (not pr or not pr["human_published"]):
        raise ValueError("First publication belongs to the user")
    if phase == "inspect":
        if pr and pr["revision"] != args.expected_tip:
            raise ValueError("Existing PR revision does not match the expected branch tip")
        if pr is None and args.mode == "draft" and (not line(title) or "🤖" in title):
            raise ValueError("Choose a single unsigned title")
        return
    if phase == "commit" and pr != previous:
        raise ValueError("PR changed before push")
    if phase == "push" and pr != previous:
        if not previous or pr != dict(previous, revision=revision, draft=True, private=True):
            raise ValueError("Unexpected PR change or automatic publication")
    if phase not in ("draft", "publish"):
        return
    if previous:
        wanted = dict(previous, revision=revision, draft=phase == "draft", private=phase == "draft")
    else:
        wanted = dict(id=pr and pr["id"], revision=revision, draft=True, private=True, reviewers=[],
                      assignees=[], title=title, description="", human_published=False)
    if pr != wanted:
        raise ValueError("Check PR identity, revision, privacy and preserved metadata")


def draft_creation(target, phase, receipt, attempt):
    """Keep a single intent per destination across standalone and embedded runs."""
    path = receipt["observation"]
    with closing(state.connect(None)) as db, db:
        db.execute("""CREATE TABLE IF NOT EXISTS draft_creations (
            target TEXT PRIMARY KEY, revision TEXT, intent TEXT, digest TEXT, pr TEXT, readback TEXT)""")
        if phase in ("inspect", "commit"):
            previous = db.execute("SELECT intent FROM draft_creations WHERE target=?", (target,)).fetchone()
            if previous:
                raise ValueError(f"Reconcile the previous draft creation before writing. See {previous[0]}")
        elif phase == "push":
            digest = hashlib.sha256(json.dumps(receipt, sort_keys=True).encode()).hexdigest()
            owner = (receipt["revision"], path, digest)
            changed = db.execute("""INSERT OR IGNORE INTO draft_creations (target, revision, intent, digest)
                                    VALUES (?, ?, ?, ?)""", (target, *owner))
            if not changed.rowcount:
                previous = db.execute("""SELECT revision, intent, digest FROM draft_creations
                                         WHERE target=? AND readback IS NULL""", (target,)).fetchone()
                if attempt <= 1 or previous != owner:
                    raise ValueError("Reconcile the previous draft creation before writing")
            receipt["draft_intent"] = path
        elif phase == "draft":
            pr = receipt["pr"]["id"]
            changed = db.execute("""UPDATE draft_creations SET pr=?, readback=?
                                    WHERE target=? AND revision=? AND intent=?
                                    AND (readback IS NULL OR (readback=? AND pr=?))""",
                                 (pr, path, target, receipt["revision"], receipt.get("draft_intent"), path, pr))
            if not changed.rowcount:
                raise ValueError("Reconcile changed draft ownership")


def observe(args, before, phase, path):
    observed = evidence.load(path)
    identity = evidence.identity(observed)
    revision = identity["revision"]
    if phase == "commit":
        if revision in (before["revision"], args.expected_tip):
            raise ValueError("New local revision unconfirmed")
    elif revision != before["revision"]:
        raise ValueError("Unexpected revision")
    if identity != dict(before["identity"], revision=revision):
        raise ValueError("Return to implement and review the actual changed paths and contents")
    tip = args.expected_tip if phase in ("inspect", "commit") else revision
    if observed.get("target") != args.target or observed.get("tip") != tip:
        raise ValueError("Remote branch or expected tip changed")
    if observed.get("safe") is not True or observed.get("secrets") is not False:
        raise ValueError("Cannot prove safe scope, secret scan and draft protection")
    if "pr" not in observed:
        raise ValueError("Missing PR lookup")
    pr = observed["pr"]
    title = observed.get("title") if phase == "inspect" else before["title"]
    check_pr(pr, before.get("pr"), phase, args, revision, title)
    result = dict(before, revision=revision, pr=pr, title=title, observation=path)
    if args.mode == "publish" and phase == "push":
        result["publication_delta"] = observed.get("publication_delta")
    if observed.get("guarded") is not True:
        creating = args.mode == "draft" and phase in ("push", "draft") and before["pr"] is None
        if not creating or not state.write_guard(observed):
            raise ValueError("Missing conditional protection or proof for private draft creation")
        proof = observed["local_guard"]["proof"].strip()
        if phase == "push":
            result["creation_proof"] = proof
        elif proof == before.get("creation_proof"):
            raise ValueError("Draft readback reused the preflight proof")
    if phase == args.mode or (phase == "push" and args.mode == "draft" and pr and pr["draft"]
                              and pr["revision"] == revision):
        return dict(result, outcome=OUTCOME[args.mode], reason=f"Confirmed by {path}")
    route = ROUTES[args.mode]
    remaining = route if phase == "inspect" else route[route.index(phase) + 1:]
    if phase == "inspect" and "committed_tree" in observed:
        tree = observed["committed_tree"]
        if (evidence.identity(tree) != identity or revision == args.expected_tip
                or tree.get("clean") is not True or tree.get("ahead") is not True):
            raise ValueError("Cannot verify a clean committed tree ahead of the expected branch tip")
        result["already_committed"] = True
        remaining = route[1:]
    check_permissions(args, remaining)
    grants = observed.get("grants")
    if not isinstance(grants, list) or any(GRANT[action] not in grants for action in remaining):
        raise ValueError("Recheck current permissions with the user")
    return result


def gate(ctx, phase, before=None, path=None):
    args = ctx.inputs
    result = before or dict(revision="", pr=None, outcome="", reason="")
    try:
        check_request(args)
        identity, digest = verified(ctx)
        if phase == "start":
            # A different local head may already contain the entire reviewed change.
            route = ROUTES[args.mode]
            check_permissions(args, route if identity["revision"] == args.expected_tip else route[1:])
            result.update(identity=identity, digest=digest, revision=identity["revision"])
        elif digest != before["digest"]:
            raise ValueError("Evidence changed. Repeat affected checks and review")
        else:
            current = observe(args, before, phase, path)
            if args.mode == "draft" and (current["pr"] is None or before.get("draft_intent")):
                draft_creation(args.target, phase, current, ctx.attempt)
            result = current
        if args.mode == "save":
            result.update(outcome="saved", reason=f"Checked files retained locally in {ctx.repo}. No commit or push")
    except (OSError, ValueError, sqlite3.Error) as exc:
        outcome = "unknown" if phase in ("push", "draft", "publish") else "blocked"
        result = dict(result, outcome=outcome, reason=str(exc))
        if args.mode == "save" and Path(args.repo).is_absolute() and Path(args.repo).is_dir():
            result.update(outcome="saved", reason=f"Incomplete work retained locally in {ctx.repo}. {exc}")
    evidence.save(ctx.writes["receipt.json"], dict(result, phase=phase, target=args.target))
    return {"status": "done", "receipt": result}


def finish(ctx, receipt):
    report = {name: receipt[name] for name in ("revision", "outcome", "reason")}
    report["pr"] = (receipt["pr"] or {}).get("id", "")
    evidence.save(ctx.writes["delivery.json"], report)
    return {"status": "done"}


def register(rb, *, before_publish=None):
    check = rb.code("deliver_check", run=gate, reads=PROOFS, writes=["receipt.json"], reply={"receipt": dict})
    record = rb.code("deliver_record", run=finish, writes=["delivery.json"])
    host = rb.executor("delivery_host", "Trusted host with current scoped access. Follow only the named operation")

    def step(name, write=False):
        approval = ["publication-gate.json"] if before_publish and name == "publish" else []
        return rb.step("deliver_" + name, executor=host, prompt="../deliver/SKILL.md",
                       inputs=["target", "expected_tip", "mode", ("operation", name)],
                       reads=[*PROOFS, "receipt.json", *approval], writes=[] if write else ["observation.json"],
                       side_effects=GRANT[name] if write else None)

    reads = {name: step(name) for name in sorted(set(READ.values()))}
    writes = {name: step(name, True) for name in GRANT}

    def steps(ctx, *, owner=None, begin=None, confirm=None):
        receipt = (yield check(phase="start")).receipt
        for phase in ("inspect", *ROUTES.get(ctx.inputs.mode, ())):
            if receipt["outcome"]:
                break
            if phase == "commit" and receipt.get("already_committed"):
                continue
            if phase == "publish" and before_publish:
                approval = yield from before_publish(owner, receipt)
                if approval["allowed"] is not True:
                    receipt = dict(receipt, outcome="awaiting_publication", reason=approval["reason"])
                    break
                receipt = dict(receipt, publication=approval)
            if phase != "inspect":
                if begin:
                    action = yield begin(owner=owner, operation=GRANT[phase], receipt=receipt)
                yield writes[phase]()
            try:
                reply = yield reads[READ[phase]]()
                path = files(reply).get("observation.json")
            except StepFailed:
                path = None
            receipt = (yield check(phase=phase, path=path, before=receipt)).receipt
            if phase != "inspect" and confirm:
                yield confirm(owner=owner, key=action.key, receipt=receipt)
        yield record(receipt=receipt)
        return receipt["outcome"]

    return steps


rb = Runbook()
rb.here = str(Path(__file__).resolve().parent)
rb.inputs(repo=str, mode="draft", commit=False, push=False, pr_draft=False, pr_republish=False,
          expected_tip="", target="")
steps = register(rb)


@rb.flow
def main(ctx):
    return end((yield from steps(ctx)))


if __name__ == "__main__":
    raise SystemExit(evidence.run(rb))
