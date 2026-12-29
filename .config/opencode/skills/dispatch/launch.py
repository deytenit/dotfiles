"""Reconcile one chat per assignment before allowing its worker to start."""

from contextlib import closing
from pathlib import Path

from implement import evidence
import state
from dispatch import admission
from dispatch.ledger import Backlog, snapshot, within_limit
from profiles import resolve_profile
from solve import session


GRANTS = ("launch_solve", "ticket_draft", "ticket_send", "ticket_transition", "ticket_schedule", *session.GRANTS)


def jobs(ctx, profile):
    source, items = snapshot(Path(ctx.run) / "items.json", ctx.inputs.ticket)
    plans = []
    with closing(state.connect(profile)) as db:
        queue = Backlog(db, source)
        ready = queue.ready(items)
        pending = admission.unfinished(db, profile, source, ctx.repo) if ctx.inputs.launch_solve else []
        for key in dict.fromkeys([*pending, *items]):
            if ctx.inputs.ticket and ctx.inputs.ticket != key:
                continue
            version, run, candidate, complete = queue._saved(key)
            current = (complete and "operator_comment" not in candidate and key in items
                       and version == items[key]["version"] and not queue._claimed(queue.pilot(key)))
            job = admission.latest(db, profile, key)
            plan = dict(project=ctx.repo, profile=profile, source=source, candidate=candidate,
                        run=run, workspace=ctx.repo, prior="", mode="skip")
            if key in pending and job and job["phase"] in admission.ACTIVE:
                mode = "superseded"
                if current and candidate == job["candidate"]:
                    mode = "accepted" if job["phase"] == "accepted" else "recover"
                plan.update(run=job["run"], workspace=job["workspace"], mode=mode,
                            candidate=job["candidate"], prior=job["chat"])
            elif not current:
                continue
            elif job and job["phase"] in admission.ACTIVE:
                if job["phase"] == "accepted" and job["candidate"] == candidate:
                    plan.update(run=job["run"], workspace=job["workspace"], mode="accepted")
            elif job and job["candidate"]["version"] == version and job["phase"] != "absent":
                if job["phase"] == "clarify":
                    plan.update(run=job["run"], workspace=job["workspace"], mode="clarify",
                                candidate=dict(candidate, decision="clarify", next=job["detail"]))
            elif candidate["decision"] == "clarify":
                plan.update(mode="clarify")
            elif (candidate.get("reply") and candidate["decision"] in ("skip", "blocked")
                  and candidate["work"] == items[key]["work"] == "free"):
                plan.update(mode="clarify")
            elif key in ready and ctx.inputs.launch_solve:
                plan.update(mode="launch", prior=admission.prior_chat(job))
            if plan["mode"] != "skip":
                plans.append(plan)
    return dict(status="done", plans=plans)


def context(plan):
    return state.Context(plan["profile"], plan["project"], plan["candidate"]["key"],
                         plan["run"], "dispatch", Path(plan["workspace"]), source=plan["source"],
                         grants=frozenset({"launch_solve"}), grant_source="automation")


def equal_identity(candidate, data):
    return all(data.get(field) == candidate[field] for field in ("key", "assignment", "version"))


def eligible(plan, data):
    return (within_limit(plan["candidate"]) and equal_identity(plan["candidate"], data) and data.get("source") == plan["source"]
            and data.get("work") == "free" and data.get("open_prs") == []
            and state.write_guard(data) and data.get("isolated") is True
            and data.get("scope") == plan["candidate"]["scope"]
            and isinstance(data.get("dependencies"), list)
            and all(isinstance(data.get(k), str) and data[k].strip()
                    for k in ("workspace", "target", "expected_tip"))
            and isinstance(data.get("grants"), list) and "launch_solve" in data["grants"])


def result(status, plan):
    return dict(status="done", decision=status, plan=plan)


def propose(ctx, plan, data):
    if not eligible(plan, data) or not ctx.inputs.launch_solve:
        return result("unsafe", plan)
    project = Path(ctx.repo)
    workspace = Path(data["workspace"])
    if (not workspace.is_absolute() or not workspace.is_dir() or workspace.resolve() != workspace
            or admission.intersects(project, workspace)):
        return result("unknown", plan)
    selected = resolve_profile(project, plan["profile"], None, Path.home() / ".agents/profiles")
    if not selected.profile:
        return result("unknown", plan)
    candidate = plan["candidate"]
    grants = [g for g in session.GRANTS if getattr(ctx.inputs, g) and g in data["grants"]]
    run, inputs = session.prepare(
        candidate["key"], task=candidate["key"], kind="ticket", project=project, workspace=workspace,
        inherited=plan["profile"], source=plan["source"], origin="dispatch", grants=grants,
        target=data["target"], expected_tip=data["expected_tip"], dispatch=candidate,
    )
    plan = dict(plan, workspace=str(workspace), run=run.name)
    active = context(plan)
    handoff = dict(run=str(run), inputs=inputs, profile=active.profile, source=active.source,
                   requirements=str(run / "request.json"), task=active.task, scope=candidate["scope"],
                   version=candidate["version"], prior=plan["prior"], summary=str(run.parent.parent / "summary.md"))
    evidence.save(run / "handoff.json", handoff)
    decision = admission.reserve_task(active, candidate, selected.profile.concurrency, data["dependencies"])
    return result(decision, plan)


def launch_key(active, candidate):
    return state.ActionKey(active.scope, active.task, "launch_solve", candidate["version"], active.source)


def preflight(ctx, plan, data):
    active = context(plan)
    candidate = plan["candidate"]
    owner = state.task_owner(active)
    handoff = evidence.load(state.resume_run(active) / "handoff.json")
    inputs = handoff["inputs"]
    selected = resolve_profile(Path(ctx.repo), active.profile, None, Path.home() / ".agents/profiles")
    with state.transaction(active) as db:
        job = admission.owned(db, active, owner)
        valid = (selected.profile and admission.current(db, active, candidate)
                 and job["phase"] == "reserved" and job["candidate"] == candidate
                 and job["dependencies"] == data.get("dependencies") and job["chat"] == handoff["prior"])
    safe = (valid and eligible(plan, data) and ctx.inputs.launch_solve
            and data["workspace"] == str(active.workspace)
            and inputs["target"] == data["target"] and inputs["expected_tip"] == data["expected_tip"]
            and all(not inputs[g] or g in data["grants"] for g in session.GRANTS)
            and session.digest(state.resume_run(active) / "request.json") == inputs["request_id"])
    if not safe:
        if job["phase"] == "reserved":
            admission.transition(active, owner, "absent")
        return dict(status="done", decision="stale", handoff={})
    key = launch_key(active, candidate)
    decision = state.begin_action(active, key, owner)
    if decision == "perform":
        admission.transition(active, owner, "launching")
    return dict(status="done", decision=decision, handoff=handoff)


def reconcile(ctx, plan, data):
    active = context(plan)
    owner = state.task_owner(active)
    candidate = plan["candidate"]
    with state.transaction(active) as db:
        job = admission.owned(db, active, owner)
        current = plan["mode"] != "superseded" and admission.current(db, active, candidate)
        if job["candidate"] != candidate or not ctx.inputs.launch_solve:
            return result("stale", plan)
    if (not equal_identity(candidate, data) or data.get("source") != active.source
            or data.get("run") != active.run or data.get("workspace") != str(active.workspace)
            or not isinstance(data.get("proof"), str) or not data["proof"].strip()):
        return result("unknown", plan)
    key = launch_key(active, candidate)
    prior = state.receipt(active, key)
    if data.get("outcome") == "absent" and data.get("stopped") is True:
        if job["phase"] not in ("reserved", "launching") or (prior and prior[0] == "confirmed"):
            return result("unknown", plan)
        if prior and prior[0] == "reconcile":
            state.finish_action(active, key, owner, "absent", data["proof"])
        admission.transition(active, owner, "absent")
        return result("absent", plan)
    if not current and data.get("outcome") == "stopped":
        if (job["phase"] in ("created", "accepted") and data.get("stopped") is True
                and data.get("chat") == job["chat"] and data.get("profile") == active.profile):
            admission.transition(active, owner, "stopped", detail=data["proof"])
            return result("stopped", plan)
        return result("stale", plan)
    chat = data.get("chat")
    if (not prior or prior[0] not in ("reconcile", "confirmed")
            or data.get("outcome") != "created" or not isinstance(chat, str) or not chat.strip()
            or data.get("profile") != active.profile or (job["chat"] and job["chat"] != chat)):
        return result("unknown", plan)
    if prior[0] == "reconcile":
        state.finish_action(active, key, owner, "confirmed", data["proof"])
    phase = admission.transition(active, owner, "created", chat=chat)
    return result(phase if current else "stale", dict(plan, chat=chat))


def accept(ctx, plan, data):
    active = context(plan)
    owner = state.task_owner(active)
    candidate = plan["candidate"]
    with state.transaction(active) as db:
        job = admission.owned(db, active, owner)
        valid = (ctx.inputs.launch_solve and admission.current(db, active, candidate)
                 and job["phase"] in ("created", "accepted")
                 and job["candidate"] == candidate and job["chat"] == plan["chat"])
    if (not valid or not equal_identity(candidate, data) or data.get("source") != active.source
            or data.get("run") != active.run or data.get("chat") != plan["chat"]
            or data.get("profile") != active.profile or data.get("workspace") != str(active.workspace)
            or data.get("accepted") is not True or not isinstance(data.get("proof"), str)
            or not data["proof"].strip()):
        return result("created", plan)
    admission.transition(active, owner, "accepted", chat=plan["chat"], detail=data["proof"])
    version, previous = state.read_summary(active)
    link = f"[Executor](runs/{active.run}/handoff.json)"
    if link not in previous:
        state.record_summary(active, version, f"{previous.rstrip()}\n\n{link} — accepted in {plan['chat']}\n")
    return result("accepted", plan)


def report(ctx, records):
    evidence.save(ctx.writes["feedback.json"], dict(items=records))
    evidence.save(ctx.writes["receipts.json"], dict(items=[
        record["feedback"] for record in records if record.get("feedback")
    ]))
    return dict(status="done")


def register(rb, notify):
    from agent_runbooks import StepFailed

    host = rb.executor("dispatch_host", "Trusted host, only the explicitly named operation")
    snapshot_queue = rb.code("assignment_queue", run=jobs, reply={"plans": list})
    inputs = {"decision": str, "plan": dict}
    reserve = rb.code("reserve_task", run=propose, reply=inputs)
    check = rb.code("authorize_chat", run=preflight, reply={"decision": str, "handoff": dict})
    confirm = rb.code("confirm_chat", run=reconcile, reply=inputs)
    acknowledge = rb.code("confirm_acceptance", run=accept, reply=inputs)
    record = rb.code("record_dispatch", run=report, writes=["feedback.json", "receipts.json"])

    def read(name):
        return rb.step(name, executor=host, prompt="prompts/handoff.md", reply={"observation": dict})

    inspect = read("inspect_task")
    recheck = read("recheck_task")
    lookup = read("lookup_chat")
    accepted = read("read_acceptance")
    create = rb.step("launch_chat", executor=host, prompt="prompts/handoff.md", side_effects="launch_solve")

    def assign(plan):
        if plan["mode"] in ("clarify", "accepted"):
            return plan["mode"], plan
        if plan["mode"] == "launch":
            observation = yield inspect(task=plan["candidate"], source=plan["source"], prior=plan["prior"])
            slot = yield reserve(plan=plan, data=observation.observation)
            if slot.decision != "reserved":
                return slot.decision, plan
            plan = slot.plan
            fresh = yield recheck(task=plan["candidate"], source=plan["source"], workspace=plan["workspace"])
            permit = yield check(plan=plan, data=fresh.observation)
            if permit.decision == "perform":
                try:
                    yield create(handoff=permit.handoff)
                except StepFailed:
                    pass  # Reconcile a possible write before offering any retry.
            elif permit.decision != "reconcile":
                return permit.decision, plan
        readback = yield lookup(assignment=plan)
        found = yield confirm(plan=plan, data=readback.observation)
        if found.decision != "created":
            return found.decision, plan
        response = yield accepted(assignment=found.plan)
        receipt = yield acknowledge(plan=found.plan, data=response.observation)
        return receipt.decision, receipt.plan

    def steps(ctx, profile):
        entries = (yield snapshot_queue(profile=profile)).plans
        grants = [grant for grant in GRANTS if getattr(ctx.inputs, grant)]
        records = []
        for plan in entries:
            candidate = plan["candidate"]
            entry = dict(key=candidate["key"], version=candidate["version"])
            try:
                status, plan = yield from assign(plan)
                entry.update(status=status, run=plan["run"])
                if status in ("accepted", "clarify"):
                    entry["feedback"] = yield from notify(
                        state.serialize(context(plan)), candidate, status == "accepted", grants, ctx.inputs.schedule_target)
            except StepFailed as error:
                entry.update(status="blocked", detail=error.reason)
            records = [*records, entry]
        yield record(records=records)
        return records

    return steps
