"""One guarded effect per journal entry, independently reconciled by the host."""

import json

from implement import evidence
import state
from refine import session
from refine.iteration import cleanup_job, has_thread, progress, records, require


CLEANUP = ("resolve_thread", "delete_own_draft")


def draft_safe(original, current, user, guarded):
    return (guarded is True and original.get("kind") == "draft" and original.get("author") == user
            and bool(original.get("version")) and matches(current, original))


def delivery_begin(ctx, owner, operation, receipt):
    active = session.owned(ctx, owner)
    args = ctx.inputs
    pr = receipt.get("pr")
    if (not pr or pr["id"] != args.pr or pr["human_published"] is not (args.mode == "publish")
            or (args.mode == "draft" and not pr["draft"])):
        raise ValueError("Confirm the same open PR and its publication history before writing")
    version = receipt["identity"]["diff_id"] if operation == "commit" else receipt["revision"]
    if operation == "push" and args.mode == "publish":
        if evidence.load(receipt["observation"]).get("publish_on_push") is not False:
            raise ValueError("Cannot prove this push leaves the new iteration unpublished")
    if operation == "pr_republish":
        approval = evidence.load(ctx.reads["publication-gate.json"])
        if (approval != receipt.get("publication") or approval.get("allowed") is not True
                or approval.get("revision") != version or approval.get("pr") != args.pr
                or approval.get("target") != args.target or approval.get("run") != active.run):
            raise ValueError("Missing or stale republication approval")
    key = state.ActionKey(active.scope, args.pr, operation, version, args.target)
    if state.begin_action(active, key, owner) != "perform":
        raise ValueError("Reconcile prior delivery before continuing")
    if operation == "push":
        with state.transaction(active) as db:
            if not db.execute("""UPDATE refine_delivery SET revision=? WHERE scope=? AND pr=? AND run=?
                              AND (revision IS NULL OR revision=?)""",
                              (version, active.scope, args.pr, active.run, version)).rowcount:
                raise ValueError("Missing or changed approved delivery record")
    return dict(status="done", key=list(key))


def delivery_confirm(ctx, owner, key, receipt):
    active = session.owned(ctx, owner)
    key = state.ActionKey(*key)
    outcome = "unknown" if receipt["outcome"] in ("unknown", "blocked") else "confirmed"
    proof = ctx.reads["receipt.json"]
    if state.receipt(active, key) != (outcome, proof):
        state.finish_action(active, key, owner, outcome, proof)
    if receipt["outcome"] in ("republished", "draft_confirmed"):
        with state.transaction(active) as db:
            db.execute("UPDATE refine_delivery SET ready=1 WHERE scope=? AND pr=? AND run=? AND revision=?",
                       (active.scope, ctx.inputs.pr, active.run, receipt["revision"]))
    return dict(status="done")


def delivery_revision(ctx, owner):
    active = session.owned(ctx, owner)
    args = ctx.inputs
    record = evidence.load(ctx.reads["delivery.json"])
    revision = record["revision"]
    ops = ["push", "pr_republish"] if record["outcome"] == "republished" else ["push"]
    for operation in ops:
        receipt = state.receipt(active, state.ActionKey(active.scope, args.pr, operation, revision, args.target))
        if not receipt or receipt[0] != "confirmed":
            raise ValueError(f"Unconfirmed {operation}")
    if record["pr"] != args.pr or revision == args.expected_tip:
        raise ValueError("Unconfirmed PR or revision")
    return dict(status="done", revision=revision, detail=record["reason"])


def new_jobs(ctx, owner, revision, fixes, held=False):
    active = session.owned(ctx, owner)
    jobs, notes = [], []
    if ctx.inputs.mode == "publish" and not held:
        inv = evidence.load(ctx.reads["inventory.json"])
        if (inv.get("pr") != ctx.inputs.pr or inv.get("revision") != revision or inv.get("open") is not True
                or inv.get("complete") is not True):
            raise ValueError("Unconfirmed check inventory for the published revision")
        for group, operation in (("required", "checks"), ("on_demand", "checks_on_demand")):
            available = []
            for item in records(inv, group):
                require(item, "id")
                if item.get("available") is not True:
                    notes.append(f'{item["id"]} unavailable')
                elif group == "on_demand":
                    jobs.append(dict(operation=operation, item=item["id"], checks=[item["id"]]))
                else:
                    available.append(item["id"])
            if available:
                jobs.insert(0, dict(operation=operation, item="all", checks=available))
    for item in fixes:
        if has_thread(item) or item["kind"] == "draft":
            jobs.append(cleanup_job(item))
    jobs = [dict(job, revision=revision) for job in jobs]
    with state.transaction(active) as db:
        scope = (active.scope, ctx.inputs.pr, revision)
        db.executemany("INSERT OR IGNORE INTO refine_pending VALUES (?,?,?,?)",
                       [(*scope, json.dumps(job, sort_keys=True)) for job in jobs])
        db.execute("DELETE FROM refine_delivery WHERE scope=? AND pr=? AND revision=? AND ready=1", scope)
    return dict(status="done", jobs=jobs, notes=notes)


def action_key(active, pr, job):
    operation = job["operation"]
    version = job["revision"]
    if "subject" in job:
        version = job["subject"]["version"]
        if operation == "checks":
            version = json.dumps([job["revision"], job["subject"]["id"], version])
    return state.ActionKey(active.scope, pr, operation, version, job["item"])


def queue(active, pr, job, *, remove=False):
    row = (active.scope, pr, job["revision"], json.dumps(job, sort_keys=True))
    with state.transaction(active) as db:
        if remove:
            db.execute("DELETE FROM refine_pending WHERE scope=? AND pr=? AND revision=? AND request=?", row)
        else:
            db.execute("INSERT OR IGNORE INTO refine_pending VALUES (?,?,?,?)", row)


def action_issue(job):
    return job["subject"]["issue"] if "subject" in job else f'{job["operation"]}/{job["item"]}'


def defer_or_drop(active, key, job, *, changed=False):
    keep = key.operation in ("checks", "checks_on_demand", "neuroreview") or (
        key.operation in CLEANUP and not changed)
    if key.operation == "review_draft":
        previous = state.receipt(active, key)
        keep = previous is not None and previous[0] in ("unknown", "reconcile")
    queue(active, key.target, job, remove=not keep)


def stage(ctx, owner, job):
    active = session.owned(ctx, owner)
    pr = ctx.inputs.pr
    key = action_key(active, pr, job)
    previous = state.receipt(active, key)
    if previous and previous[0] == "confirmed":
        queue(active, pr, job, remove=True)
        return dict(status="done", result="confirmed")
    with state.transaction(active) as db:
        stopped = db.execute("""SELECT 1 FROM refine_attempts WHERE scope=? AND pr=? AND issue=?
                              AND (notified=1 OR failures>=?)""",
                             (active.scope, pr, action_issue(job), ctx.inputs.limit)).fetchone()
        if key.operation == "checks" and "subject" in job:
            # One retry per problem, but each receipt belongs to a single check run and revision.
            stopped = stopped or db.execute("""SELECT 1 FROM actions WHERE scope=? AND target=?
                AND operation='checks' AND item=? AND version!=?""",
                (active.scope, pr, key.item, key.version)).fetchone()
    if stopped:
        queue(active, pr, job, remove=True)
        return dict(status="done", result="stopped")
    if key.operation not in active.grants:
        defer_or_drop(active, key, job)
        return dict(status="done", result="missing permission")
    queue(active, pr, job)
    evidence.save(ctx.writes["intent.json"], dict(job, pr=pr, target=ctx.inputs.target))
    return dict(status="done", result="")


def matches(message, subject):
    return isinstance(message, dict) and all(
        message.get(k) == subject[k] for k in ("kind", "pr", "author", "id", "text", "version"))


def answer_matches(job, obj, user):
    subject = job["subject"]
    version = obj.get("draft_version")
    if (obj.get("user") != user or not isinstance(version, str) or not version.strip()
            or not isinstance(obj["draft_id"], str) or not obj["draft_id"].strip()):
        return False
    if subject["kind"] == "draft":
        updated = dict(subject, text=job["text"], version=version)
        return (subject["author"] == user and obj["draft_id"] == subject["id"]
                and version != subject["version"] and matches(obj.get("message"), updated))
    return (obj["draft_id"] != subject["id"] and obj.get("draft_author") == user
            and obj.get("reply_to") == subject["id"]
            and matches(obj.get("message"), subject))


def confirmed(job, obj, user):
    op = job["operation"]
    if op in ("checks", "checks_on_demand"):
        return (obj.get("checks") == job["checks"] and obj.get("started") is True
                and all(isinstance(s, str) and s.strip() for s in obj["checks"]))
    if op == "neuroreview":
        return obj.get("started") is True
    if op == "review_draft":
        return (obj.get("private") is True and obj.get("silent") is True and obj.get("text") == job["text"]
                and obj.get("open_thread") is True and bool(obj.get("draft_id"))
                and ("answer" not in job or answer_matches(job, obj, user)))
    if op == "resolve_thread":
        return obj.get("resolved") is True and obj.get("silent") is True and obj.get("fixed") is True
    if op != "delete_own_draft" or obj.get("fixed") is not True:
        return False
    subject = job["subject"]
    if subject["kind"] != "draft" or subject["author"] != user or obj.get("user") != user:
        return False
    if obj.get("deleted_version") == subject["version"]:
        return True
    return (obj.get("delete_ack") == subject["id"] and obj.get("draft_absent") is True
            and obj.get("checked_version") == subject["version"])


def observe(ctx, owner, job, user, after):
    active = session.owned(ctx, owner)
    args = ctx.inputs
    key = action_key(active, args.pr, job)
    proof = ctx.reads["observation.json"]
    obj = evidence.load(proof)
    require(obj, "proof")
    if (obj.get("pr") != args.pr or obj.get("target") != args.target or obj.get("open") is not True
            or obj.get("published") is not (args.mode == "publish")
            or any(obj.get(k) != job[k] for k in ("operation", "item", "revision"))
            or evidence.load(ctx.reads["intent.json"]) != dict(job, pr=args.pr, target=args.target)):
        raise ValueError("Target, head, operation or publication changed. Reconcile before continuing")
    outcome = obj.get("outcome")
    if outcome not in ("absent", "confirmed") or (outcome == "confirmed" and not confirmed(job, obj, user)):
        outcome = "unknown"
    if outcome == "absent" and not after:
        safety = preconditions(active, args, job, obj, user)
        if safety:
            message = obj.get("message")
            changed = key.operation in CLEANUP and message is not None and not matches(message, job["subject"])
            defer_or_drop(active, key, job, changed=changed)
            return dict(status="done", result=safety)
    if not after:
        started = state.begin_action(active, key, owner)
        if started == "denied":
            raise ValueError("Authority changed")
        if started == "confirmed":
            return dict(status="done", result="confirmed")
        if started == "perform" and outcome == "absent":
            return dict(status="done", result="perform")
    if outcome == "confirmed" and "answer" in job:
        # A saved answer is visible in the next snapshot as the user's own draft.
        saved = dict(kind="draft", id=obj["draft_id"], version=obj["draft_version"], text=job["text"])
        progress(ctx, owner, [saved], [], "Answered")
    if state.receipt(active, key) != (outcome, proof):
        state.finish_action(active, key, owner, outcome, proof)
    if outcome == "confirmed":
        queue(active, args.pr, job, remove=True)
    if (after and outcome == "absent" and key.operation == "delete_own_draft"
            and not matches(obj.get("message"), job["subject"])):
        queue(active, args.pr, job, remove=True)
        return dict(status="done", result="draft preserved, reassess the latest version")
    return dict(status="done", result=outcome)


def preconditions(active, args, job, obj, user):
    op = job["operation"]
    guarded = state.write_guard(obj)
    if obj.get("granted") is not True or not guarded:
        return "missing current grant or guard"
    if op in CLEANUP:
        pushed = state.receipt(active, state.ActionKey(active.scope, args.pr, "push", job["revision"], args.target))
        if not pushed or pushed[0] != "confirmed" or obj.get("fixed") is not True:
            return "fix unconfirmed"
    if op == "delete_own_draft":
        # The operation grant covers deletion by ID under the validated local guard.
        if obj["guarded"] is True and obj.get("conditional") is not True:
            return "missing conditional version check"
        if (obj.get("user") != user or obj.get("private") is not True or obj.get("silent") is not True
                or not draft_safe(job["subject"], obj.get("message"), user, guarded)):
            return "draft preserved, reassess the latest version"
    if op in ("resolve_thread", "review_draft"):
        if (not matches(obj.get("message"), job["subject"]) or obj.get("open_thread") is not True
                or obj.get("silent") is not True or (op == "review_draft" and obj.get("private") is not True)):
            return "thread changed or silent operation unavailable"
        if op == "review_draft" and job["subject"]["kind"] == "draft":
            if (obj.get("user") != user or job["subject"]["author"] != user
                    or obj.get("append_allowed") is not True):
                return "draft preserved, no permission to append"
    if op in ("checks", "checks_on_demand") and obj.get("checks") != job["checks"]:
        return "check list changed"
    return ""
