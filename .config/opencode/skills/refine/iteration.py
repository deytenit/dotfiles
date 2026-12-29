"""Filter one snapshot and bind one combined correction to the same PR."""

import hashlib
import json
from pathlib import Path

from implement import evidence
import state
from refine import session


def digest(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def require(row, *names):
    if not isinstance(row, dict) or any(
        not isinstance(row.get(name), str) or not row[name].strip() for name in names
    ):
        raise ValueError(f"Missing signal or proof fields {names}")


def records(obj, name):
    rows = obj.get(name)
    if not isinstance(rows, list) or not all(isinstance(row, dict) for row in rows):
        raise ValueError(f"Missing {name}")
    return rows


def tables(db):
    db.execute("""CREATE TABLE IF NOT EXISTS refine_seen (
        scope, pr, signal, reason, PRIMARY KEY(scope, pr, signal))""")
    db.execute("""CREATE TABLE IF NOT EXISTS refine_attempts (
        scope, pr, issue, failures, reason, notified, last_run, PRIMARY KEY(scope, pr, issue))""")
    db.execute("""CREATE TABLE IF NOT EXISTS refine_pending (
        scope, pr, revision, request, PRIMARY KEY(scope, pr, revision, request))""")
    db.execute("""CREATE TABLE IF NOT EXISTS refine_delivery (
        scope, pr, run, revision, target, mode, fixes, ready, PRIMARY KEY(scope, pr))""")


def signal_key(row):
    return json.dumps([row["kind"], row["id"], row["version"], row.get("text")])


def has_thread(item):
    return item["kind"] == "thread" or (item["kind"] == "neuroreview" and item.get("open_thread") is True)


def cleanup_job(item):
    operation = "delete_own_draft" if item["kind"] == "draft" else "resolve_thread"
    return dict(operation=operation, item=item["id"], subject=item)


def rejected_push(active, args, owner, proof, run, revision):
    require(proof, "push_absent", "stopped")
    if (proof.get("run") != run or proof.get("head") != args.expected_tip or revision == args.expected_tip
            or any(name in proof for name in ("push", "pr_republish", "pr_draft"))):
        raise ValueError("Check the original stopped push, attempted revision and actual branch head")
    key = state.ActionKey(active.scope, args.pr, "push", revision, args.target)
    previous = state.receipt(active, key)
    if not previous or previous[0] == "confirmed":
        raise ValueError("Missing or conflicting push record")
    if previous[0] != "absent":
        if state.begin_action(active, key, owner) != "reconcile":
            raise ValueError("Cannot reconcile this push without current authority")
        state.finish_action(active, key, owner, "absent", proof["push_absent"])
    with state.transaction(active) as db:
        db.execute("""DELETE FROM refine_delivery
            WHERE scope=? AND pr=? AND run=? AND revision=? AND ready=0""",
            (active.scope, args.pr, run, revision))


def pending_delivery(active, args, owner, proof, published_revision):
    scope = (active.scope, args.pr)
    with state.transaction(active) as db:
        tables(db)
        pending = db.execute("""SELECT run, revision, target, mode, fixes, ready FROM refine_delivery
                              WHERE scope=? AND pr=? AND revision IS NOT NULL""", scope).fetchone()
    if not pending:
        return []
    run, revision, target, mode, fixes, ready = pending
    message = f"Reconcile delivery of {revision} from run {run} before continuing"
    if mode == "held":
        if target != args.target or args.mode != "publish" or revision != args.expected_tip:
            raise ValueError(message)
        if (published_revision != revision or not isinstance(proof, dict)
                or proof.get("human_published") is not True):
            return None
        mode = "publish"
    if (target, mode) != (args.target, args.mode):
        raise ValueError(message)
    if not ready:
        if (not isinstance(proof, dict) or proof.get("pr") != args.pr or proof.get("target") != target
                or proof.get("revision") != revision):
            raise ValueError(message)
        if "push_absent" in proof:
            rejected_push(active, args, owner, proof, run, revision)
            return []
    if revision != args.expected_tip:
        raise ValueError(message)
    if not ready:
        for operation in ("push", "pr_republish" if mode == "publish" else "pr_draft"):
            key = state.ActionKey(*scope, operation, revision, target)
            previous = state.receipt(active, key)
            if previous and previous[0] == "confirmed":
                continue
            require(proof, operation)
            if previous:
                if previous[0] not in ("unknown", "reconcile") or state.begin_action(active, key, owner) != "reconcile":
                    raise ValueError(message)
                state.finish_action(active, key, owner, "confirmed", proof[operation])
            elif operation == "push":
                raise ValueError(message)
            # A host may update the PR automatically on push or the user may publish.
            # Do not attribute either action to an agent that never attempted it.
        with state.transaction(active) as db:
            db.execute("UPDATE refine_delivery SET ready=1, mode=? WHERE scope=? AND pr=? AND run=?",
                       (mode, *scope, run))
    return json.loads(fixes)


def exhausted(db, scope, limit, issue=None):
    rows = db.execute("""SELECT issue, failures, reason FROM refine_attempts
        WHERE scope=? AND pr=? AND notified=0 AND failures>=? AND (? IS NULL OR issue=?)""",
        (*scope, limit, issue, issue)).fetchall()
    notices = []
    for name, count, reason in rows:
        db.execute("UPDATE refine_attempts SET notified=1 WHERE scope=? AND pr=? AND issue=?", (*scope, name))
        unit = "attempt" if count == 1 else "attempts"
        notices.append(f"{name} stopped after {count} failed {unit}. {reason}")
    return notices


def check_status(row):
    status = row.get("status")
    if status in ("passed", "failed", "skipped", "cancelled", "awaiting_review", "awaiting_manual"):
        return status
    if status not in ("queued", "running"):
        return "unknown"
    # A pending summary alone does not establish that an execution exists.
    if str(row.get("service_status", "")).lower() in ("pending", "not_started", "action_required"):
        proof = row.get("execution_proof")
        if not isinstance(proof, str) or not proof.strip():
            return "unknown"
    return status


def read_snapshot(ctx, owner):
    active = session.owned(ctx, owner)
    args = ctx.inputs
    obj = evidence.load(ctx.reads["snapshot.json"])
    if obj.get("pr") != args.pr or obj.get("target") != args.target:
        raise ValueError("Wrong PR or branch")
    if obj.get("status") in ("closed", "merged"):
        return dict(status="done", scan={"stop": True})
    if (obj.get("status") != "open" or obj.get("revision") != args.expected_tip
            or obj.get("published") is not (args.mode == "publish")):
        raise ValueError("Recheck the current open PR, publication history and head")
    require(obj, "user")
    checks = [dict(row, status=check_status(row)) for row in records(obj, "checks")
              if row.get("revision") == args.expected_tip]
    running = [row["id"] for row in checks if row["status"] in ("queued", "running")]
    unverified = [row["id"] for row in checks if row["status"] == "unknown"]
    waiting = obj["published"] and bool(running)
    events = []
    for row in records(obj, "signals"):
        if (row.get("revision") != args.expected_tip or row.get("pr") != args.pr
                or row.get("actionable") is not True):
            continue
        require(row, "author", "text")
        if row.get("kind") == "draft":
            if row["author"] != obj["user"]:
                continue
        elif row.get("kind") != "neuroreview" and (row.get("kind") != "thread" or not obj["published"]):
            continue
        events.append(row)
    if obj["published"] and not waiting:
        events.extend(dict(row, kind="ci") for row in checks if row["status"] == "failed")
    items, jobs = {}, []
    followup = pending_delivery(active, args, owner, obj.get("delivery"), obj.get("published_revision"))
    held = followup is None
    if held:
        followup = []
    with state.transaction(active) as db:
        scope = (active.scope, args.pr)
        notices = exhausted(db, scope, args.limit)
        for item in followup:
            db.execute("INSERT OR IGNORE INTO refine_seen VALUES (?,?,?,?)",
                       (*scope, signal_key(item), "Delivered"))
        for row in events:
            require(row, "id", "issue", "version")
            if db.execute("SELECT 1 FROM refine_seen WHERE scope=? AND pr=? AND signal=?",
                          (*scope, signal_key(row))).fetchone():
                continue
            prior = db.execute("SELECT failures, notified FROM refine_attempts WHERE scope=? AND pr=? AND issue=?",
                               (*scope, row["issue"])).fetchone()
            if prior and (prior[1] or prior[0] >= args.limit):
                continue
            if row["id"] in items:
                raise ValueError("Expected distinct canonical signal IDs")
            items[row["id"]] = row
        for request, in db.execute("SELECT request FROM refine_pending WHERE scope=? AND pr=? AND revision=?",
                                   (*scope, args.expected_tip)):
            job = json.loads(request)
            jobs.append(job)
            # Reconcile a possible previous append before assessing its contents as a new question.
            current = items.get(job["item"])
            if ("answer" in job and current and current["kind"] == "draft"
                    and current["text"] == job["text"]):
                del items[job["item"]]
    if not obj["published"] and obj.get("neuroreview") is True and args.neuroreview:
        job = dict(operation="neuroreview", item="draft", revision=args.expected_tip)
        key = state.ActionKey(active.scope, args.pr, job["operation"], job["revision"], job["item"])
        previous = state.receipt(active, key)
        if job not in jobs and (not previous or previous[0] != "confirmed"):
            jobs.append(job)
    evidence.save(ctx.writes["pending.json"], dict(pr=args.pr, revision=args.expected_tip, items=items))
    return dict(status="done", scan=dict(stop=False, items=items, jobs=jobs, user=obj["user"],
                                         waiting_checks=running if waiting else [], unverified_checks=unverified,
                                         followup=followup, held=held, waiting=waiting or held, notices=notices))


def assess(ctx, owner, items):
    active = session.owned(ctx, owner)
    obj = evidence.load(ctx.reads["decisions.json"])
    fixes, jobs, notes, done, unresolved = [], [], [], [], []
    outstanding = dict(items)
    for row in records(obj, "decisions"):
        require(row, "id", "decision", "reason")
        item = outstanding.pop(row["id"], None)
        if item is None:
            raise ValueError("Unknown or duplicate assessment")
        decision = row["decision"]
        ci = item["kind"] == "ci"
        if decision == "fix":
            fixes.append(dict(item, reason=row["reason"]))
        elif decision == "already_fixed" and (item["kind"] == "draft" or has_thread(item)):
            jobs.append(cleanup_job(item))
        elif decision in ("answer", "invalid", "uncertain") and (item["kind"] == "draft" or has_thread(item)):
            require(row, "reply")
            if "🤖" in row["reply"]:
                raise ValueError("Use an unsigned private draft")
            job = dict(operation="review_draft", item=item["id"], subject=item,
                       text=row["reply"], answer=row["reply"])
            if item["kind"] == "draft":
                job["text"] = item["text"] + "\n\n---\n\n" + row["reply"]
            jobs.append(job)
        elif decision == "transient" and ci:
            jobs.append(dict(operation="checks", item="retry:" + item["issue"], subject=item, checks=[item["id"]]))
        elif decision == "ignore" or (decision == "external" and ci) or (
                decision == "invalid" and item["kind"] == "neuroreview"):
            if decision != "ignore":
                notes.append(f'{item["id"]} — {row["reason"]}')
            done.append(dict(item, reason=row["reason"]))
        elif decision == "uncertain":
            unresolved.append(dict(item, reason=row["reason"], decision=decision))
            notes.append(f'{item["id"]} — {row["reason"]}')
        else:
            raise ValueError("Assessment does not match the signal type")
    if outstanding:
        raise ValueError("Missing signal assessment")
    plan = dict(fixes=fixes, jobs=jobs, notes=notes, done=done, unresolved=unresolved)
    if fixes:
        if active.workspace.is_relative_to(active.project) or Path(active.project).is_relative_to(active.workspace):
            raise ValueError("Use an isolated working copy")
        if type(obj.get("visual")) is not bool:
            raise ValueError("Identify any visual changes")
        before = evidence.fingerprint(ctx.repo, obj.get("scope"))
        scope = sorted(obj["scope"])
        details = [f'- {item["id"]} — {item["reason"]}' for item in fixes]
        evidence.write(ctx.writes["requirements.md"], "# Confirmed PR issues\n\n" + "\n".join(details) + "\n")
        evidence.write(ctx.writes["plan.md"], "Correct these issues together and verify the full change.\n\n" +
                       "\n".join(scope) + "\n")
        plan.update(before=before, scope=scope, visual=obj["visual"],
                    version=digest(ctx.writes["requirements.md"]), plan_id=digest(ctx.writes["plan.md"]))
    return dict(status="done", plan=plan)


def verify(ctx, owner, plan):
    session.owned(ctx, owner)
    if digest(ctx.reads["requirements.md"]) != plan["version"] or digest(ctx.reads["plan.md"]) != plan["plan_id"]:
        raise ValueError("Requirements or plan changed during implementation")
    changes = evidence.load(ctx.reads["candidate.json"])
    current = evidence.current(ctx.repo, changes)
    require(changes, "implementer")
    if (current["revision"] != ctx.inputs.expected_tip or current["requirements_id"] != plan["version"]
            or current["scope"] != plan["scope"]):
        raise ValueError("The change does not match the confirmed issues and scope")
    if current["diff_id"] == plan["before"]:
        return dict(status="done", stamp="")
    evidence.validate_checks(ctx.repo, changes)
    for check in changes["checks"]:
        if check.get("diff_id") != current["diff_id"] or not Path(check["proof"]).is_relative_to(ctx.run):
            raise ValueError("Expected fresh proofs for this change in the current run")
        check["proof_id"] = digest(check["proof"])
    if plan["visual"] and not any(check.get("kind") == "visual" for check in changes["checks"]):
        raise ValueError("Missing visual checks")
    evidence.save(ctx.writes["evidence.json"], changes)
    return dict(status="done", stamp=digest(ctx.writes["evidence.json"]))


def approve(ctx, owner, plan, stamp):
    active = session.owned(ctx, owner)
    if (digest(ctx.reads["evidence.json"]) != stamp or digest(ctx.reads["requirements.md"]) != plan["version"]
            or digest(ctx.reads["plan.md"]) != plan["plan_id"]):
        raise ValueError("The approved scope or checks changed during review")
    changes = evidence.load(ctx.reads["evidence.json"])
    evidence.validate_checks(ctx.repo, changes)
    if evidence.validate_review(evidence.load(ctx.reads["review.json"]), changes) != "pass":
        raise ValueError("Missing independent approval")
    state.record_check(active, changes["diff_id"], ctx.inputs.pr, digest(ctx.reads["review.json"]))
    with state.transaction(active) as db:
        db.execute("""INSERT INTO refine_delivery VALUES (?,?,?,NULL,?,?,?,0)
            ON CONFLICT DO UPDATE SET run=excluded.run, target=excluded.target,
            mode=excluded.mode, fixes=excluded.fixes WHERE revision IS NULL""",
            (active.scope, ctx.inputs.pr, active.run, ctx.inputs.target, ctx.inputs.mode, json.dumps(plan["fixes"])))
    return dict(status="done")


def progress(ctx, owner, done, failed, reason, single=False):
    active = session.owned(ctx, owner)
    notices = []
    with state.transaction(active) as db:
        scope = (active.scope, ctx.inputs.pr)
        for item in done:
            db.execute("INSERT OR IGNORE INTO refine_seen VALUES (?,?,?,?)",
                       (*scope, signal_key(item), item.get("reason", "Processed")))
        limit = 1 if single else ctx.inputs.limit
        for issue in sorted({item["issue"] for item in failed}):
            cause = next((item["reason"] for item in failed if item["issue"] == issue
                          and item.get("decision") == "uncertain"), reason)
            db.execute("""INSERT INTO refine_attempts VALUES (?,?,?,1,?,0,?)
                ON CONFLICT DO UPDATE SET failures=failures+1, reason=excluded.reason, last_run=excluded.last_run
                WHERE last_run!=excluded.last_run AND notified=0""", (*scope, issue, cause, active.run))
            notices.extend(exhausted(db, scope, limit, issue))
    return dict(status="done", notices=notices)
