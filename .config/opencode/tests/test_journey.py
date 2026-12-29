"""One real engine journey, simulated services and a fresh interpreter at every step."""

import json
import unittest
from dataclasses import replace

import test_refine
import test_solve
from dispatch_host import Host, SKILLS, WITH_ENGINE
from support import sandbox
from implement import evidence
import state
from handoff import session as transfer
from refine import session as iteration, timer


GRANTS = ("launch_solve", "commit", "push", "pr_draft", "timer")
UPDATE = ("commit", "push", "pr_republish", "checks", "checks_on_demand", "resolve_thread")
TRANSFER = ("pause", "open", "send", "activate", "retire")


@unittest.skipUnless(WITH_ENGINE, "Run with pinned execution dependencies")
class JourneyTest(unittest.TestCase):
    def setUp(self):
        manager = sandbox(grants=GRANTS)
        self.env = manager.__enter__()
        self.addCleanup(manager.__exit__, None, None, None)
        self.env.profile(refine={"interval": "45m"})
        self.host = Host(self.env)
        self.timers = []

    def start_worker(self, name="first", grants=GRANTS, *, local_chat=False):
        h = self.host
        h.scan(name, grants=grants)
        if local_chat:
            h.facts.update(guarded=False, local_guard=dict(recheck=True, readback=True, proof="chats/1"))
            h.authorize(local_guard=dict(recheck=True, readback=True, proof="chats/2"))
        else:
            h.authorize()
        h.create(lost=True)
        h.confirm(True)
        self.assertEqual(h.records()[0]["status"], "accepted")
        worker = test_solve.SolveTest()
        worker.env = self.env
        worker.flow = SKILLS / "solve/flow.py"
        worker.folder = h.worker
        worker.args = h.handoff["inputs"]
        worker.root, worker.copy, worker.target = h.project, h.copy, h.facts["target"]
        worker.head, worker.chat = "new", h.chat
        worker.scope = h.handoff["scope"]
        worker.output = self.env.run_flow(worker.flow, worker.folder, "start", worker.args)
        self.assertIn("main/intake", worker.output)
        return worker

    def observe_timers(self, worker, **updates):
        snapshot = dict(pr="PR-1", supported=True, complete=True, granted=True, guarded=True,
                        proof="schedules/read", timers=self.timers)
        worker.put("timer-observation.json", {**snapshot, **updates})
        self.env.effects.read("lookup_timer", "PR-1", worker.head, worker.chat)
        worker.reply("timer_inspect")

    def wake(self, worker, event, *, published=True, schedule=None):
        worker.chat = schedule["chat"] if schedule else self.host.chat
        timer_id = schedule["id"] if schedule else "heartbeat"
        worker.flow = SKILLS / "refine/flow.py"
        worker.folder, inputs = iteration.prepare(
            "PR-1", project=self.host.project, workspace=self.host.copy, target=self.host.facts["target"],
            expected_tip=worker.head, published=published, chat=worker.chat, timer_id=timer_id, tick=event,
            grants=("timer",),
        )
        self.assertEqual((inputs["profile"], inputs["task"], inputs["source"]), ("storefront", "A", "fixture"))
        worker.output = self.env.run_flow(worker.flow, worker.folder, "start", inputs)

    def inspect(self, worker, status, *, published=True):
        worker.put("snapshot.json", dict(pr="PR-1", target=worker.target, revision=worker.head, status=status,
                                         published=published, user="me", checks=[], signals=[], neuroreview=False))
        self.env.effects.read("inspect_pr", "PR-1", worker.head, worker.chat)
        worker.reply("refine_inspect")

    def fix_after_publication(self, pr):
        self.assertTrue(pr["draft"] and pr["private"])
        self.assertFalse(pr["human_published"])
        self.env.effects.read("first_publication", pr["id"], pr["revision"], "human")
        pr.update(draft=False, private=False, human_published=True, description="Keep the selection")

        self.env.effects.grants = frozenset(UPDATE)
        follow = test_refine.RefineTest()
        follow.env, follow.session, follow.flow = self.env, iteration, SKILLS / "refine/flow.py"
        follow.pr, follow.head, follow.copy = pr["id"], pr["revision"], self.host.copy
        follow.target, follow.grants = self.host.facts["target"], UPDATE
        old, = self.timers
        issue = dict(kind="thread", pr=follow.pr, author="peer", id="thread", text="Missing focus",
                     version="v1", revision=follow.head, issue="focus", actionable=True)
        follow.start([issue], published=pr["human_published"], chat=old["chat"], timer_id=old["id"], tick="feedback")
        self.env.effects.read("inspect_pr", follow.pr, follow.head, old["chat"])
        self.assertEqual(follow.folder.parent, self.host.worker.parent)
        follow.decide(thread="fix")
        follow.implement()
        follow.review()
        observed = dict(follow.identity, target=follow.target, tip=follow.head, safe=True, guarded=True,
                        secrets=False, grants=list(UPDATE), pr=pr, publish_on_push=False)
        follow.put("observation.json", observed)
        follow.reply("deliver_inspect")
        follow.write("deliver_commit", "commit")
        follow.head = "fixed"
        observed.update(revision=follow.head)
        follow.put("observation.json", observed)
        follow.reply("deliver_read_commit")
        follow.write("deliver_push", "push")
        observed.update(tip=follow.head, publication_delta=follow.branch_delta())
        follow.put("observation.json", observed)
        follow.reply("deliver_read_branch")
        follow.publication()
        follow.write("deliver_publish", "pr_republish", fault="after")
        pr.update(revision=follow.head)
        follow.put("observation.json", observed)
        follow.reply("deliver_read_pr")
        follow.inventory()
        for operation in ("checks", "checks_on_demand", "resolve_thread"):
            follow.probe(operation)
            self.assertEqual((follow.obs["pr"], follow.obs["revision"]), (follow.pr, follow.head))
            follow.apply()
        result = follow.outcome("updated")
        self.assertEqual((result["delivery"], result["task"], result["revision"]), ("republished", "A", "fixed"))
        self.assertEqual([(a["operation"], a["revision"], a["outcome"]) for a in result["actions"]],
                         [(operation, "fixed", "confirmed") for operation in UPDATE[3:]])
        return follow

    def transfer_after_lost_activation(self, follow, worker):
        self.env.effects.grants = frozenset(TRANSFER)
        old, = self.timers
        brief = dict(objective="Restore filters", state=f"{follow.pr} at {follow.head}", decisions="Keep filters",
                     rejected="Reset loses selection", authority="Monitor this PR only", checks="CI started",
                     gaps="Device unavailable", links=str(follow.folder), next="Check the published revision")
        snapshot = dict(pr=follow.pr, supported=True, complete=True, granted=True, guarded=True,
                        proof="schedules/read", timers=self.timers, chat_granted=True, destination=None,
                        source=dict(id=old["chat"], task="A", pr=follow.pr))

        def resume():
            follow.folder, inputs = transfer.prepare(
                brief, project=self.host.project, workspace=follow.copy, task="A", pr=follow.pr,
                chat=True, current_chat=old["chat"], timer=True)
            self.assertEqual((inputs["profile"], inputs["source"]), ("storefront", "fixture"))
            self.assertEqual(follow.folder.parent, self.host.worker.parent)
            follow.flow = SKILLS / "handoff/flow.py"
            follow.output = self.env.run_flow(follow.flow, follow.folder, "start", inputs)
            follow.active = replace(follow.active, run=follow.folder.name)
            follow.owner = state.pr_owner(follow.active, follow.pr)
            self.assertTrue(follow.owner, follow.output)
            with timer.locked(follow.active, follow.pr, follow.owner) as (binding, _):
                key = binding["transfer"]["key"]
                self.assertEqual(snapshot.setdefault("key", key), key)
            return inputs["digest"]

        def observe(complete=True):
            self.assertLessEqual(sum(t["active"] for t in self.timers), 1)
            follow.put("handoff-observation.json", dict(snapshot, complete=complete))
            follow.reply("handoff_inspect")

        digest = resume()
        observe()
        follow.write("handoff_pause", "pause")
        old["active"] = False
        observe()
        follow.write("handoff_open", "open")
        snapshot["destination"] = dict(id="next-chat", task="A", pr=follow.pr, digest="")
        observe()
        follow.write("handoff_send", "send")
        snapshot["destination"]["digest"] = digest
        observe()
        follow.write("handoff_activate", "activate", fault="after")
        new = dict(old, id="heartbeat-2", chat="next-chat", active=True)
        self.timers.append(new)
        observe(complete=False)
        self.assertIn("end: unknown", follow.output)
        self.assertFalse(state.pr_owner(follow.active, follow.pr))
        self.wake(worker, "premature", schedule=new)
        self.assertIn("end: quiet", worker.output)
        self.assertNotIn("launch step", worker.output)
        self.assertEqual(resume(), digest)
        observe()
        follow.write("handoff_retire", "retire")
        self.timers.remove(old)
        observe()
        self.assertIn("end: confirmed", follow.output)
        self.assertEqual(self.timers, [new])
        return new

    def test_lost_draft_reply(self):
        worker = self.start_worker()
        worker.deliver_with_lost_reply(GRANTS[1:4])
        db = self.env.connect()
        self.assertEqual(db.execute("SELECT COUNT(*) FROM reservations WHERE target=task").fetchone()[0], 0)
        self.assertEqual(db.execute("SELECT phase,pr,chat FROM assignments").fetchone(),
                         ("draft_confirmed", "PR-1", self.host.chat))
        self.assertEqual(db.execute("SELECT released FROM runs WHERE run=?", (worker.folder.name,)).fetchone(), (1,))
        self.observe_timers(worker)
        self.assertIn("main/timer_create", worker.output)
        self.assertIn("45", worker.output)
        self.timers.append(dict(id="heartbeat", chat=self.host.chat, pr="PR-1", interval=45, active=True, recurring=True))
        self.env.effects.write("timer", "PR-1", "create", self.host.chat)
        self.assertIn("still running:", self.env.run_flow(worker.flow, worker.folder))
        worker.reply("timer_create")
        self.observe_timers(worker)
        manifest = worker.result("draft_confirmed")
        self.assertEqual((manifest["pr"], manifest["revision"]), ("PR-1", worker.head))
        proof, = db.execute("SELECT proof FROM actions WHERE operation='pr_draft' AND outcome='confirmed'").fetchone()
        pr = evidence.load(proof)["pr"]
        monitoring = evidence.load(next(worker.folder.glob("*-monitoring.json")))
        self.assertEqual(monitoring["outcome"], "confirmed")
        self.host.scan("unchanged", grants=GRANTS)
        self.assertNotIn("launch step", self.host.output)
        self.wake(worker, "wake-1", published=False)
        self.inspect(worker, "open", published=False)
        self.assertIn("end: quiet", worker.output)
        self.wake(worker, "wake-1", published=False)
        self.assertNotIn("launch step", worker.output)
        self.assertEqual([x.operation for x in self.env.effects.writes], list(GRANTS))
        follow = self.fix_after_publication(pr)
        worker.head = follow.head
        replacement = self.transfer_after_lost_activation(follow, worker)
        self.env.effects.grants = frozenset({"timer"})
        self.wake(worker, "stale")
        self.assertNotIn("launch step", worker.output)
        self.wake(worker, "wake-2", schedule=replacement)
        self.inspect(worker, "merged")
        self.observe_timers(worker)
        self.assertIn("main/timer_delete", worker.output)
        self.assertIn(replacement["id"], worker.output)
        self.timers.clear()
        self.env.effects.write("timer", "PR-1", "delete", replacement["chat"])
        worker.reply("timer_delete")
        self.observe_timers(worker)
        self.assertIn("end: stopped", worker.output)
        self.wake(worker, "wake-3", schedule=replacement)
        self.assertNotIn("launch step", worker.output)
        self.assertEqual([x.operation for x in self.env.effects.writes], [*GRANTS, *UPDATE, *TRANSFER, "timer"])
        self.assertEqual([x.operation for x in self.env.effects.log if x.outcome == "reply_lost"],
                         ["pr_draft", "pr_republish", "activate"])
        self.assertEqual([(x.operation, x.version, x.owner) for x in self.env.effects.log
                          if x.operation in ("inspect_pr", "first_publication")],
                         [("inspect_pr", "new", self.host.chat), ("first_publication", "new", "human"),
                          ("inspect_pr", "new", self.host.chat), ("inspect_pr", "fixed", replacement["chat"])])
        self.assertEqual(state.linked_task("PR-1"), ("storefront", str(self.host.project), "fixture", "A"))
        self.assertEqual(self.timers, [])
        binding, = db.execute("SELECT binding FROM pr_timers WHERE pr='PR-1'").fetchone()
        self.assertEqual(json.loads(binding)["phase"], "stopped")
        self.assertFalse(db.execute("SELECT * FROM reservations").fetchall())

    def test_local_guards_across_assignment_private_draft_and_timer(self):
        worker = self.start_worker(local_chat=True)
        worker.deliver_with_lost_reply(GRANTS[1:4], local_draft=True)
        self.observe_timers(worker, guarded=False, local_guard=dict(recheck=True, readback=True, proof="timers/1"))
        self.assertIn("main/timer_create", worker.output)
        self.timers.append(dict(id="heartbeat", chat=self.host.chat, pr="PR-1", interval=45, active=True, recurring=True))
        with self.assertRaises(TimeoutError):
            self.env.effects.write("timer", "PR-1", "create", self.host.chat, fault="after")
        worker.reply("timer_create")
        self.observe_timers(worker, guarded=False, local_guard=dict(recheck=True, readback=True, proof="timers/2"))
        self.assertEqual(worker.result("draft_confirmed")["pr"], "PR-1")
        self.assertEqual(evidence.load(next(worker.folder.glob("*-monitoring.json")))["outcome"], "confirmed")
        self.host.scan("repeated", grants=GRANTS)
        self.assertNotIn("launch step", self.host.output)
        self.wake(worker, "wake-1", published=False)
        self.inspect(worker, "open", published=False)
        self.assertIn("end: quiet", worker.output)
        self.assertEqual([x.operation for x in self.env.effects.writes], list(GRANTS))

    def test_worker_clarification_is_not_relaunched_before_a_human_reply(self):
        worker = self.start_worker()
        worker.intake("ambiguous")
        worker.result("clarify")
        self.host.scan("repeat", grants=GRANTS)
        self.assertEqual(self.host.records()[0]["feedback"]["text"], "Which filters?")
        self.assertNotIn("launch step", self.host.output)
        self.host.comments.append(dict(actor="human", text="Keep the color"))
        following = self.start_worker("answer")
        self.assertNotEqual(worker.folder, following.folder)
        self.assertEqual(self.host.handoff["prior"], self.host.chat)
        self.assertEqual(worker.folder.parent, following.folder.parent)
        following.intake()
        following.make_plan()

    def test_scope_expansion_is_blocked_before_editing(self):
        worker = self.start_worker()
        worker.intake()
        worker.put("plan.md", "Change an unrelated module")
        worker.put("scope.json", dict(scope=["unrelated.py"], visual=False))
        worker.reply("plan")
        worker.result("blocked")
        self.assertFalse(any(self.host.copy.iterdir()))

    def incomplete_timer_confirmation(self):
        worker = self.start_worker()
        worker.deliver_with_lost_reply(GRANTS[1:4])
        self.observe_timers(worker)
        self.timers.append(dict(id="heartbeat", chat=self.host.chat, pr="PR-1", interval=45, active=True, recurring=True))
        self.env.effects.write("timer", "PR-1", "create", self.host.chat)
        worker.reply("timer_create")
        self.observe_timers(worker, complete=False)
        self.assertIn("Monitoring unconfirmed", worker.output)
        self.assertEqual(worker.result("draft_confirmed")["pr"], "PR-1")
        return worker

    def test_tick_reconciles_pending_timer_before_admission(self):
        worker = self.incomplete_timer_confirmation()
        self.wake(worker, "wake-1")
        self.observe_timers(worker)
        self.inspect(worker, "open")
        self.assertIn("end: quiet", worker.output)
        self.wake(worker, "wake-1")
        self.assertNotIn("launch step", worker.output)
        self.assertEqual([x.operation for x in self.env.effects.writes], list(GRANTS))

    def test_manual_recovery_never_creates_a_missing_timer(self):
        worker = self.incomplete_timer_confirmation()
        self.timers.clear()
        worker.flow = SKILLS / "refine/flow.py"
        worker.folder, inputs = iteration.prepare(
            "PR-1", project=self.host.project, workspace=self.host.copy, target=self.host.facts["target"],
            expected_tip="new", published=True, grants=("timer",),
        )
        worker.output = self.env.run_flow(worker.flow, worker.folder, "start", inputs)
        self.observe_timers(worker)
        self.assertIn("end: blocked", worker.output)
        self.assertNotIn("main/timer_create", worker.output)
        self.assertEqual([x.operation for x in self.env.effects.writes], list(GRANTS))

    def test_unavailable_timer_does_not_invalidate_the_confirmed_pr(self):
        worker = self.start_worker()
        worker.deliver_with_lost_reply(GRANTS[1:4])
        self.observe_timers(worker, supported=False)
        self.assertIn("unsupported", worker.output)
        self.assertEqual(worker.result("draft_confirmed")["pr"], "PR-1")
        self.assertNotIn("timer", [event.operation for event in self.env.effects.writes])

    def test_resume_rejects_a_replacement_chat_even_after_absence(self):
        worker = self.start_worker()
        worker.intake("ambiguous")
        worker.result("clarify")
        h = self.host
        original = h.chat
        h.comments.append(dict(actor="human", text="Keep the color"))
        h.scan("answer", grants=GRANTS)
        h.authorize()
        h.create()
        h.reply("lookup_chat", observation=dict(h.receipt, outcome="absent", stopped=True))
        h.scan("retry", grants=GRANTS)
        h.authorize()
        h.chat = "replacement"
        h.create()
        self.assertEqual(h.handoff["prior"], original)
        h.reply("lookup_chat", observation=h.receipt)
        self.assertEqual(h.records()[0]["status"], "unknown")
        self.assertNotIn("main/read_acceptance", h.output)


@unittest.skipUnless(WITH_ENGINE, "Run with pinned execution dependencies")
class TransferTest(unittest.TestCase):
    def test_one_pr_owner(self):
        import test_handoff
        host = test_handoff.HostTest()
        self.addCleanup(host.doCleanups)
        host.setUp()
        host.create()
        host.handoff()
        host.observe("handoff")
        for operation, tick in (("pause", ""), ("open", "event"), ("send", ""), ("activate", "event")):
            host.move(operation)
            run, inputs = iteration.prepare(
                "pr", project=host.env.project, workspace=host.env.project, target="topic",
                expected_tip="base", published=True, chat="source", timer_id="old" if tick else "", tick=tick,
                grants=("timer",),
            )
            output = host.env.run_flow(SKILLS / "refine/flow.py", run, "start", inputs)
            self.assertIn("end: quiet", output)
            self.assertNotIn("launch step", output)
        host.move("retire")
        self.assertIn("end: confirmed", host.output)
        self.assertEqual([x.operation for x in host.env.effects.writes],
                         ["create", "pause", "open", "send", "activate", "retire"])
        self.assertEqual([(t["chat"], t["active"]) for t in host.host["timers"]], [("dest", True)])
