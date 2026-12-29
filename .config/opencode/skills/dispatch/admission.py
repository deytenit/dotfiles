"""One short transaction makes the last available slot exclusive."""

import json
import uuid
from pathlib import Path

import state
from dispatch.ledger import Backlog, within_limit


ACTIVE = {"reserved", "launching", "created", "accepted"}


def schema(db):
    db.execute("""CREATE TABLE IF NOT EXISTS assignments (
        scope TEXT, task TEXT, run TEXT, candidate TEXT, dependencies TEXT, workspace TEXT,
        phase TEXT, chat TEXT DEFAULT '', pr TEXT DEFAULT '', detail TEXT DEFAULT '',
        PRIMARY KEY (scope, task, run))""")


def latest(db, scope, task):
    schema(db)
    row = db.execute("""SELECT run,candidate,dependencies,workspace,phase,chat,pr,detail
        FROM assignments WHERE scope=? AND task=? ORDER BY rowid DESC LIMIT 1""", (scope, task)).fetchone()
    if not row:
        return None
    run, candidate, deps, workspace, phase, chat, pr, detail = row
    return dict(run=run, candidate=json.loads(candidate), dependencies=json.loads(deps),
                workspace=workspace, phase=phase, chat=chat, pr=pr, detail=detail)


def unfinished(db, profile, source, project):
    schema(db)
    return [row[0] for row in db.execute("""
        SELECT a.task FROM assignments a
        JOIN tasks t ON t.scope=a.scope AND t.task=a.task
        JOIN reservations r ON r.scope=a.scope AND r.target=a.task AND r.run=a.run
        WHERE a.scope=? AND t.source=? AND t.project=? AND a.phase IN ('reserved','launching','created','accepted')
        ORDER BY a.rowid""", (profile, source, project))]


def prior_chat(job):
    return job["chat"] if job and job["phase"] in ("clarify", "absent", "stopped") else ""


def intersects(left, right):
    a, b = Path(state.identity_key(str(left))), Path(state.identity_key(str(right)))
    return a.is_relative_to(b) or b.is_relative_to(a)


def current(db, ctx, candidate):
    queue = Backlog(db, ctx.source)
    _, _, saved, complete = queue._saved(ctx.task)
    return bool(complete and saved == candidate and within_limit(candidate) and not queue._claimed(queue.pilot(ctx.task)))


def reserve_task(ctx, candidate, limit, dependencies=()):
    if (candidate.get("work") != "free" or candidate.get("decision") != "ready"
            or not candidate.get("scope") or not within_limit(candidate) or type(limit) is not int or limit < 1
            or not isinstance(dependencies, (list, tuple))
            or any(not isinstance(d, str) or not d.strip() for d in dependencies)
            or intersects(ctx.project, ctx.workspace)):
        return "unknown"
    with state.transaction(ctx) as db:
        if not current(db, ctx, candidate):
            return "stale"
        previous = latest(db, ctx.scope, ctx.task)
        if previous and (previous["phase"] in ACTIVE or (
                previous["candidate"]["version"] == candidate["version"] and previous["phase"] != "absent")):
            return "busy"
        active = db.execute("""
            SELECT r.task,t.project,a.candidate,a.dependencies,a.workspace
            FROM reservations r JOIN tasks t ON t.scope=r.scope AND t.task=r.task
            LEFT JOIN assignments a ON a.scope=r.scope AND a.task=r.task AND a.run=r.run
            WHERE r.scope=? AND r.task=r.target""", (ctx.scope,)).fetchall()
        if any(task == ctx.task for task, *_ in active):
            return "busy"
        if len(active) >= limit:
            return "full"
        for _, project, assigned, deps, workspace in active:
            if not assigned:
                return "unknown"
            if intersects(workspace, ctx.workspace):
                return "overlap"
            if set(map(state.identity_key, dependencies)).intersection(map(state.identity_key, json.loads(deps))):
                return "overlap"
            for left in candidate["scope"]:
                if any(intersects(Path(ctx.project) / left, Path(project) / right)
                       for right in json.loads(assigned)["scope"]):
                    return "overlap"
        db.execute("""INSERT INTO assignments (scope,task,run,candidate,dependencies,workspace,phase,chat)
            VALUES (?,?,?,?,?,?,'reserved',?)""", (ctx.scope, ctx.task, ctx.run,
                       json.dumps(candidate), json.dumps(dependencies), str(ctx.workspace), prior_chat(previous)))
        db.execute("INSERT INTO reservations VALUES (?,?,?,?,?)",
                   (ctx.scope, ctx.task, ctx.task, ctx.run, uuid.uuid4().hex))
        return "reserved"


def owned(db, ctx, owner):
    if not owner or not db.execute("""SELECT 1 FROM reservations
            WHERE scope=? AND target=? AND task=? AND run=? AND owner=?""",
            (ctx.scope, ctx.task, ctx.task, ctx.run, owner)).fetchone():
        raise state.Conflict("Assignment owner changed")
    job = latest(db, ctx.scope, ctx.task)
    if not job or job["run"] != ctx.run or job["workspace"] != str(ctx.workspace):
        raise state.Conflict("Assignment changed")
    return job


def transition(ctx, owner, phase, *, chat="", pr="", detail=""):
    """Keep terminal history for deduplication, including background questions."""
    with state.transaction(ctx) as db:
        job = owned(db, ctx, owner)
        if job["phase"] not in ACTIVE:
            if (job["phase"], job["pr"], job["detail"]) == (phase, pr, detail):
                return
            raise state.Conflict("Assignment already completed")
        if chat and job["chat"] and chat != job["chat"]:
            raise state.Conflict("Cannot replace the task chat")
        if phase in ACTIVE:
            if phase == job["phase"] or (phase == "created" and job["phase"] == "accepted"):
                return job["phase"]
            expected = {"launching": "reserved", "created": "launching", "accepted": "created"}
            if expected.get(phase) != job["phase"]:
                raise state.Conflict("Unexpected assignment phase")
            if phase == "accepted" and not current(db, ctx, job["candidate"]):
                raise state.Conflict("Assessment changed before acceptance")
        elif phase == "stopped":
            if job["phase"] not in ("created", "accepted"):
                raise state.Conflict("The original worker is unconfirmed")
            if db.execute("""SELECT 1 FROM actions WHERE scope=? AND target=? AND owner=?
                    AND outcome IN ('perform','reconcile','unknown')""", (ctx.scope, ctx.task, owner)).fetchone():
                raise state.Conflict("Reconcile pending worker actions before releasing the slot")
        elif phase == "absent":
            if job["phase"] not in ("reserved", "launching"):
                raise state.Conflict("Launch already confirmed")
        elif job["phase"] != "accepted":
            raise state.Conflict("Worker did not accept the task")
        if chat and db.execute("""SELECT 1 FROM assignments WHERE scope=? AND chat=? AND task<>?""",
                               (ctx.scope, chat, ctx.task)).fetchone():
            raise state.Conflict("Chat belongs to another task")
        if phase in ("created", "accepted") and not chat:
            raise ValueError("Missing chat receipt")
        db.execute("""UPDATE assignments SET phase=?, chat=?, pr=?, detail=?
                      WHERE scope=? AND task=? AND run=?""",
                   (phase, chat or job["chat"], pr, detail, ctx.scope, ctx.task, ctx.run))
        if phase not in ACTIVE:
            state.release_owned_task(db, ctx, owner)
        return phase


def accepted(ctx, owner, dispatch):
    with state.transaction(ctx) as db:
        job = owned(db, ctx, owner)
        if (job["phase"] != "accepted" or not job["chat"] or job["candidate"] != dispatch
                or not current(db, ctx, dispatch)):
            raise state.Conflict("Need fresh assignment and verified acceptance")
        return job["chat"]
