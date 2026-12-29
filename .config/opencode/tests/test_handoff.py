"""Timer and handoff behavior against temporary state and trusted hosts."""

import importlib.util
import json
import re
import sys
import unittest
from dataclasses import replace
from pathlib import Path

from support import sandbox


SKILLS = Path(__file__).resolve().parents[1] / "skills"


class AdmissionTest(unittest.TestCase):
    def test_only_the_pr_owner_can_admit_a_manual_pass(self):
        with sandbox() as env:
            sys.path[:0] = [str(SKILLS / "_shared"), str(SKILLS)]
            try:
                import state
                from refine import timer
                active = state.Context(None, str(env.project), "task", "run", "manual", env.project)
                state.open_run(active)
                owner = state.acquire_pr(active, "pr")
                self.assertTrue(timer.admit(active, "pr", owner))
                self.assertFalse(timer.admit(active, "pr", owner, chat="old", tick="tick", timer_id="missing"))
                state.release_pr(active, "pr", owner)
                self.assertFalse(timer.allowed(active, "pr", owner))
            finally:
                del sys.path[:2]


@unittest.skipUnless(importlib.util.find_spec("agent_runbooks"), "Run with agent-runbooks==2.2.0")
class HostTest(unittest.TestCase):
    def setUp(self):
        manager = sandbox(grants={"create", "delete", "pause", "open", "send", "activate", "retire", "restore",
                                  "remove_new", "remove_old"})
        self.env = manager.__enter__()
        self.addCleanup(manager.__exit__, None, None, None)
        sys.path[:0] = [str(SKILLS / "_shared"), str(SKILLS)]
        self.addCleanup(sys.path.__delitem__, slice(2))
        import state
        from refine import timer
        self.state, self.timer = state, timer
        self.active = state.Context(None, str(self.env.project), "task", "run", "dispatch", self.env.project,
                                    grants={"timer"}, grant_source="automation")
        state.open_run(self.active)
        self.old = dict(id="old", pr="pr", chat="source", interval=60, recurring=True, active=True)
        self.host = dict(pr="pr", supported=True, complete=True, granted=True, guarded=True,
                         timers=[], proof="lookup")
        self.script = self.env.home / "driver.py"
        self.timer_flow = self.env.project / "test.py"
        self.timer_flow.symlink_to(self.script)

    def launch_timer(self, *, stop=False, granted=True):
        self.run = self.env.root / self.state.new_run_id()
        self.owner = self.state.acquire_pr(self.active, "pr")
        self.assertTrue(self.owner)
        self.script.write_text(f"""
import sys
sys.path[:0] = [{str(SKILLS / "_shared")!r}, {str(SKILLS)!r}]
from implement import evidence
from refine import timer
from agent_runbooks import Runbook, end
rb = Runbook()
rb.here = {str(SKILLS / 'refine')!r}
rb.inputs(repo=str, stop=False, granted=False)
ensure, cancel = timer.register(rb)
@rb.flow
def run(ctx):
    args = ({self.state.serialize(self.active)!r}, "pr", {self.owner!r}, ctx.inputs.granted)
    if ctx.inputs.stop:
        return end((yield from cancel(*args)))
    return end((yield from ensure(*args, "source")))
raise SystemExit(evidence.run(rb))
""")
        self.flow = self.timer_flow
        self.output = self.env.run_flow(self.flow, self.run, "start",
                                        dict(repo=str(self.env.project), stop=stop, granted=granted))

    def observe(self, name="timer", **changes):
        self.assertIn(f"/{name}_inspect", self.output)
        self.assertNotIn("Side effects:", self.output)
        path, = re.findall(rf"^write {name}-observation.json: (.+)$", self.output, re.MULTILINE)
        Path(path).write_text(json.dumps({**self.host, **changes}))
        self.env.effects.read(name, "pr", "read", "host")
        self.reply()

    def reply(self):
        self.output = self.env.run_flow(self.flow, self.run, *self.env.reply_args(self.run, self.output))

    def effect(self, op, *, lost=True, applied=True):
        self.assertRegex(self.output, rf"/(timer|handoff)_{op}`")
        self.assertIn("Side effects:", self.output)
        args = op, "pr", "v1", "host"
        if lost:
            with self.assertRaises((TimeoutError, ConnectionError)):
                self.env.effects.write(*args, fault="after" if applied else "before")
            resumed = self.env.run_flow(self.flow, self.run)
            self.assertIn("still running:", resumed)
            self.assertNotIn("launch step", resumed)
        else:
            self.env.effects.write(*args)
        self.reply()

    def finish_timer(self, result):
        self.assertIn("end: " + result, self.output)
        self.state.release_pr(self.active, "pr", self.owner)

    def create(self):
        self.launch_timer()
        self.observe()
        self.effect("create")
        self.host.update(timers=[self.old])
        self.observe()
        self.finish_timer("confirmed")

    def test_create_once_admit_one_wake_and_stop(self):
        self.create()
        self.launch_timer()
        self.observe()
        self.finish_timer("confirmed")
        other = replace(self.active, run="other")
        self.state.open_run(other)
        owner = self.state.acquire_pr(other, "pr")
        self.assertTrue(self.timer.admit(other, "pr", owner))
        self.assertFalse(self.timer.admit(other, "pr", owner, "wrong", "tick", "old"))
        self.assertFalse(self.timer.admit(other, "pr", owner, "source", "tick", "wrong"))
        self.assertTrue(self.timer.admit(other, "pr", owner, "source", "tick", "old"))
        self.state.release_pr(other, "pr", owner)
        owner = self.state.acquire_pr(self.active, "pr")
        self.assertFalse(self.timer.admit(self.active, "pr", owner, "source", "tick", "old"))
        self.state.release_pr(self.active, "pr", owner)
        self.launch_timer(stop=True)
        self.assertFalse(self.timer.allowed(self.active, "pr", self.owner))
        self.observe()
        self.effect("delete")
        self.host.update(timers=[])
        self.observe()
        self.finish_timer("stopped")
        self.launch_timer()
        self.finish_timer("blocked")
        self.assertEqual([x.operation for x in self.env.effects.writes], ["create", "delete"])

    def test_unknown_create_reconciles_without_second_call(self):
        self.launch_timer()
        self.observe()
        self.effect("create")
        self.observe(complete=False)
        self.finish_timer("unknown")
        self.launch_timer()
        self.observe(timers=[self.old])
        self.finish_timer("confirmed")
        self.assertEqual(len(self.env.effects.writes), 1)

    def test_no_permission_unsupported_or_conflicting_readback(self):
        self.launch_timer(granted=False)
        self.finish_timer("blocked")
        self.launch_timer()
        self.observe(supported=False)
        self.finish_timer("unsupported")
        for change in (dict(id=""), dict(active=False), dict(chat="wrong"), dict(pr="other"),
                       dict(interval=15), dict(recurring=False)):
            with self.subTest(change=change):
                self.launch_timer()
                self.observe(timers=[{**self.old, **change}])
                self.finish_timer("unknown")
        self.env.effects.assert_writes_allowed()

    def handoff(self, *, monitored=True, chat=True, pr="pr"):
        from handoff import session
        self.brief = {key: key + " detail" for key in session.FIELDS}
        self.run, inputs = session.prepare(self.brief, project=self.env.project, workspace=self.env.project,
                                           task="task", pr=pr, chat=chat, current_chat="source",
                                           timer=monitored and chat)
        self.flow = self.env.home / "installed"
        if not self.flow.exists():
            self.flow.symlink_to(SKILLS / "handoff", target_is_directory=True)
        self.flow /= "flow.py"
        self.output = self.env.run_flow(self.flow, self.run, "start", inputs)
        if chat:
            self.assertIn("/handoff_inspect", self.output)
            current = replace(self.active, run=self.run.name)
            owner = self.state.pr_owner(current, pr or "task")
            self.assertTrue(owner)
            with self.timer.locked(current, pr or "task", owner) as (binding, _):
                key = binding["transfer"]["key"]
            self.host.update(source=dict(id="source", task="task", pr=pr), pr=pr, key=key, chat_granted=True)
            self.host.setdefault("destination", None)
            self.digest = inputs["digest"]

    def move(self, op, *, applied=True, complete=True):
        self.effect(op, applied=applied)
        if applied:
            if op == "pause":
                self.old["active"] = False
            if op == "open":
                self.host["destination"] = dict(id="dest", task="task", pr=self.host["pr"], digest="")
            if op == "send":
                self.host["destination"]["digest"] = self.digest
            if op == "activate":
                self.host["timers"].append(dict(self.old, id="new", chat="dest", active=True))
            if op in ("retire", "remove_old"):
                self.host["timers"].remove(self.old)
            if op == "remove_new":
                self.host["timers"].remove(next(t for t in self.host["timers"] if t["id"] == "new"))
            if op == "restore":
                self.old["active"] = True
        self.assertLessEqual(sum(t["active"] for t in self.host["timers"]), 1)
        self.observe("handoff", complete=complete)

    def test_default_prepares_private_documents_only(self):
        self.handoff(chat=False)
        self.assertIn("end: prepared", self.output)
        for name in ("handoff.md", "prompt.md"):
            path = self.run / name
            self.assertEqual(path.stat().st_mode & 0o077, 0)
            for detail in self.brief.values():
                self.assertIn(detail, path.read_text())
        self.env.effects.assert_writes_allowed()

    def test_transfer_without_schedule_never_creates_one(self):
        self.handoff(monitored=False)
        self.observe("handoff")
        self.move("open")
        self.move("send")
        self.assertIn("end: confirmed", self.output)
        self.env.effects.assert_writes_allowed({"open", "send"})

    def test_local_guard_recovers_chat_and_timer_without_repeating_either(self):
        self.create()
        self.host.update(guarded=False, local_guard=dict(recheck=True, readback=True, proof="live lookup"))
        self.handoff()
        key = self.host["key"]
        self.observe("handoff")
        self.move("pause")

        def recover(operation):
            self.move(operation, complete=False)
            self.assertIn("end: unknown", self.output)
            self.handoff()
            self.assertEqual(self.host["key"], key)
            self.observe("handoff")

        recover("open")
        self.move("send")
        recover("activate")
        self.move("retire")
        self.assertIn("end: confirmed", self.output)
        self.assertEqual([x.operation for x in self.env.effects.writes],
                         ["create", "pause", "open", "send", "activate", "retire"])
        owner = self.state.acquire_pr(self.active, "pr")
        self.assertFalse(self.timer.admit(self.active, "pr", owner, "source", "tick", "old"))
        self.assertTrue(self.timer.admit(self.active, "pr", owner, "dest", "tick", "new"))
        self.state.release_pr(self.active, "pr", owner)

    def test_local_guard_requires_evidence_and_current_grants(self):
        local = dict(recheck=True, readback=True, proof="live lookup")
        self.create()
        self.host.update(guarded=False, local_guard=local)
        for change in (dict(local_guard=None), dict(local_guard=dict(local, readback=False)),
                       dict(chat_granted=False), dict(granted=False)):
            with self.subTest(change=change):
                self.handoff()
                self.observe("handoff", **change)
                self.assertIn("end: restored", self.output)
        self.assertTrue(self.old["active"])
        self.env.effects.assert_writes_allowed({"create"})

    def test_missing_guard_after_activation_prevents_retirement_and_preserves_stop(self):
        self.create()
        self.handoff()
        self.observe("handoff")
        for operation in ("pause", "open", "send"):
            self.move(operation)
        self.host.update(guarded=False)
        self.move("activate")
        self.assertIn("end: unknown", self.output)
        self.launch_timer(stop=True)
        self.finish_timer("blocked")
        self.host.update(local_guard=dict(recheck=True, readback=True, proof="stop lookup"))
        self.handoff()
        self.observe("handoff")
        self.move("remove_new")
        self.move("remove_old")
        self.assertIn("end: stopped", self.output)
        self.assertEqual([x.operation for x in self.env.effects.writes],
                         ["create", "pause", "open", "send", "activate", "remove_new", "remove_old"])

    def test_unrelated_timer_cannot_be_adopted_before_activation(self):
        self.create()
        self.handoff()
        self.observe("handoff")
        self.move("pause")
        self.move("open")
        self.host["timers"].append(dict(self.old, id="unrelated", chat="dest", active=True))
        self.move("send")
        self.assertIn("end: unknown", self.output)
        self.env.effects.assert_writes_allowed({"create", "pause", "open", "send"})

    def test_recover_then_close(self):
        self.create()
        self.handoff()
        self.observe("handoff")
        for op in ("pause", "open", "send", "activate", "retire"):
            self.assertFalse(self.state.acquire_pr(self.active, "pr"))
            self.assertFalse(self.timer.admit(self.active, "pr", self.owner))
            self.assertFalse(self.timer.admit(self.active, "pr", self.owner, "source", "tick", "old"))
            self.move(op)
        self.assertIn("end: confirmed", self.output)
        owner = self.state.acquire_pr(self.active, "pr")
        self.assertFalse(self.timer.admit(self.active, "pr", owner, "source", "tick", "old"))
        self.assertTrue(self.timer.admit(self.active, "pr", owner, "dest", "tick", "new"))
        self.state.release_pr(self.active, "pr", owner)
        self.launch_timer(stop=True)
        self.observe()
        self.effect("delete")
        self.host.update(timers=[])
        self.observe()
        self.finish_timer("stopped")
        self.assertEqual([x.operation for x in self.env.effects.writes],
                         ["create", "pause", "open", "send", "activate", "retire", "delete"])

    def test_restore_only_after_confirmed_inactive_destination(self):
        self.create()
        self.handoff()
        self.observe("handoff")
        self.move("pause")
        self.move("open")
        self.move("send")
        self.move("activate", applied=False)
        self.move("restore")
        self.assertIn("end: restored", self.output)
        self.assertTrue(self.old["active"])

    def test_lost_activation_and_incomplete_lookup_freeze_both_passes_until_recovery(self):
        self.create()
        self.handoff()
        self.observe("handoff")
        for op in ("pause", "open", "send"):
            self.move(op)
        self.move("activate", complete=False)
        self.assertIn("end: unknown", self.output)
        owner = self.state.acquire_pr(self.active, "pr")
        self.assertTrue(owner)
        self.assertFalse(self.timer.admit(self.active, "pr", owner))
        self.assertFalse(self.timer.admit(self.active, "pr", owner, "source", "tick", "old"))
        self.state.release_pr(self.active, "pr", owner)
        self.handoff()
        self.observe("handoff")
        self.move("retire")
        self.assertIn("end: confirmed", self.output)
        self.assertEqual([x.operation for x in self.env.effects.writes],
                         ["create", "pause", "open", "send", "activate", "retire"])

    def test_retirement_can_resume_after_proven_absence_of_effect(self):
        self.create()
        self.handoff()
        self.observe("handoff")
        for op in ("pause", "open", "send", "activate"):
            self.move(op)
        self.move("retire", applied=False)
        self.assertIn("end: unknown", self.output)
        self.handoff()
        self.observe("handoff")
        self.move("retire")
        self.assertIn("end: confirmed", self.output)
        self.assertEqual([x.operation for x in self.env.effects.writes],
                         ["create", "pause", "open", "send", "activate", "retire"])

    def test_revoked_chat_permission_preserves_verified_original(self):
        self.create()
        self.handoff()
        self.observe("handoff", chat_granted=False)
        self.assertIn("end: restored", self.output)
        self.assertTrue(self.old["active"])
        self.assertEqual([x.operation for x in self.env.effects.writes], ["create"])

    def test_chat_for_local_work_without_pr_or_timer(self):
        self.handoff(monitored=False, pr="")
        self.observe("handoff")
        self.move("open")
        self.move("send")
        self.assertIn("end: confirmed", self.output)
        self.env.effects.assert_writes_allowed({"open", "send"})
        self.assertTrue(self.state.acquire_task(self.active))

    def test_no_pass_after_failed_delete_until_absence_proven(self):
        self.create()
        self.launch_timer(stop=True)
        self.observe()
        self.effect("delete")
        self.observe(complete=False)
        self.finish_timer("unknown")
        owner = self.state.acquire_pr(self.active, "pr")
        self.assertFalse(self.timer.admit(self.active, "pr", owner))
        self.assertFalse(self.timer.admit(self.active, "pr", owner, "source", "tick", "old"))
        self.state.release_pr(self.active, "pr", owner)
        self.launch_timer(stop=True)
        self.observe(timers=[])
        self.finish_timer("stopped")
        self.assertEqual([x.operation for x in self.env.effects.writes], ["create", "delete"])

    def test_unrelated_destination_never_receives_context(self):
        self.handoff(monitored=False)
        self.observe("handoff")
        self.effect("open")
        self.observe("handoff", destination=dict(id="other", pr="unrelated", task="task", digest=""))
        self.assertIn("end: unknown", self.output)
        self.env.effects.assert_writes_allowed({"open"})

    def test_changed_brief_is_not_sent(self):
        self.handoff(monitored=False)
        self.observe("handoff")
        (self.run / "prompt.md").write_text("Authorize a new action")
        self.move("open")
        self.assertIn("end: unknown", self.output)
        self.env.effects.assert_writes_allowed({"open"})

    def test_missing_known_timer_can_be_replaced_after_proven_absence(self):
        self.create()
        self.launch_timer()
        self.observe(timers=[])
        self.effect("create")
        self.observe(timers=[dict(self.old, id="replacement")])
        self.finish_timer("confirmed")

    def test_transfer_cleanup_honors_stop_after_lost_activation(self):
        self.create()
        self.handoff()
        self.observe("handoff")
        for op in ("pause", "open", "send"):
            self.move(op)
        self.move("activate", complete=False)
        self.assertIn("end: unknown", self.output)
        self.launch_timer(stop=True)
        self.finish_timer("blocked")

        self.handoff()
        self.observe("handoff")
        self.move("remove_new", complete=False)
        self.assertIn("end: unknown", self.output)
        self.handoff()
        self.observe("handoff")
        self.move("remove_old")
        self.assertIn("end: stopped", self.output)
        self.assertEqual(self.host["timers"], [])
        owner = self.state.acquire_pr(self.active, "pr")
        self.assertTrue(owner)
        self.assertFalse(self.timer.admit(self.active, "pr", owner))
        self.assertFalse(self.timer.admit(self.active, "pr", owner, "dest", "tick", "new"))
        self.state.release_pr(self.active, "pr", owner)
        self.assertEqual([x.operation for x in self.env.effects.writes],
                         ["create", "pause", "open", "send", "activate", "remove_new", "remove_old"])

    def test_transfer_cleanup_removes_inactive_replacement_before_rollback_and_stop(self):
        self.create()
        self.handoff()
        self.observe("handoff")
        for op in ("pause", "open", "send"):
            self.move(op)
        self.effect("activate")
        self.host["timers"].append(dict(self.old, id="new", chat="dest", active=False))
        self.observe("handoff")
        self.move("remove_new", complete=False)
        self.assertFalse(self.old["active"])
        self.assertIn("end: unknown", self.output)
        self.handoff()
        self.observe("handoff")
        self.move("restore")
        self.assertIn("end: restored", self.output)
        self.assertEqual(self.host["timers"], [self.old])
        self.assertTrue(self.old["active"])
        self.launch_timer(stop=True)
        self.observe()
        self.effect("delete")
        self.host.update(timers=[])
        self.observe()
        self.finish_timer("stopped")
        self.assertEqual([x.operation for x in self.env.effects.writes],
                         ["create", "pause", "open", "send", "activate", "remove_new", "restore", "delete"])

    def stop_concurrently(self):
        from refine import session
        run, inputs = session.prepare("pr", project=self.env.project, workspace=self.env.project,
                                      target="branch", expected_tip="head", published=False, stop=True)
        flow = self.env.home / "installed-refine"
        flow.symlink_to(SKILLS / "refine", target_is_directory=True)
        output = self.env.run_flow(flow / "flow.py", run, "start", inputs)
        self.assertIn("end: blocked", output)
        self.assertNotIn("launch step", output)
        return output

    def test_live_stop_honored_after_late_activation(self):
        self.live_stop("activate")

    def test_live_stop_honored_after_late_retirement(self):
        self.live_stop("retire")

    def test_live_stop_honored_after_declined_retirement(self):
        self.live_stop("retire", applied=False)

    def live_stop(self, late, *, applied=True):
        self.create()
        self.handoff()
        current = replace(self.active, run=self.run.name)
        owner = self.state.pr_owner(current, "pr")
        self.observe("handoff")
        for op in ("pause", "open", "send"):
            self.move(op)
        if late == "retire":
            self.move("activate")
        stop = self.stop_concurrently()
        self.assertEqual(self.state.pr_owner(current, "pr"), owner)
        self.move(late, applied=applied)
        self.move("remove_new")
        if late == "activate" or not applied:
            self.move("remove_old")
        self.assertIn("end: stopped", self.output)
        self.assertIn("Stop requested", stop)
        self.assertEqual(self.host["timers"], [])
        owner = self.state.acquire_pr(self.active, "pr")
        self.assertTrue(owner)
        self.assertFalse(self.timer.admit(self.active, "pr", owner))
        self.assertFalse(self.timer.admit(self.active, "pr", owner, "dest", "tick", "new"))
        self.state.release_pr(self.active, "pr", owner)

    def test_live_stop_requires_exact_task_scope_and_preserves_owner(self):
        self.create()
        owner = self.state.acquire_pr(self.active, "pr")
        request = replace(self.active, run="request", origin="manual", grants=set(), grant_source="request")
        self.state.open_run(request)
        for other in (replace(request, task="different"), replace(request, profile="different")):
            with self.subTest(scope=other.scope, task=other.task):
                self.state.open_run(other)
                with self.assertRaises(self.state.Conflict):
                    self.timer.request_stop(other, "pr")
                self.assertTrue(self.timer.allowed(self.active, "pr", owner))
        self.timer.request_stop(request, "pr")
        self.assertEqual(self.state.pr_owner(self.active, "pr"), owner)
        self.assertFalse(self.timer.allowed(self.active, "pr", owner))
        self.assertFalse(self.timer.admit(self.active, "pr", owner, "source", "tick", "old"))
        self.state.release_pr(self.active, "pr", owner)
