"""Drive registered ticket steps with real engine replays and a private fixture host."""

import importlib.util
import json
import sys
import unittest
from dataclasses import replace
from pathlib import Path


HERE = Path(__file__).resolve().parent
SKILLS = HERE.parent / "skills"
WITH_ENGINE = all(importlib.util.find_spec(name) for name in ("agent_runbooks", "yaml"))


def driver():
    sys.path[:0] = [str(SKILLS / "_shared"), str(SKILLS)]
    from agent_runbooks import Runbook, end
    from dispatch import feedback
    from implement import evidence
    import state

    rb = Runbook()
    rb.here = str(SKILLS / "dispatch")
    rb.inputs(repo=str, profile="storefront", source="store", decision="clarify", accepted=False,
              ticket_send=False, ticket_draft=False, ticket_transition=False, version="v1",
              question="Keep existing files?", task_run="analysis")
    notify = feedback.register(rb)

    def save(ctx, report):
        evidence.save(ctx.writes["feedback.json"], report)
        return {"status": "done"}

    record = rb.code("record", run=save, writes=["feedback.json"])

    @rb.flow
    def main(ctx):
        args = ctx.inputs
        active = state.Context(args.profile, args.repo, "A", args.task_run, "dispatch",
                               Path(args.repo), source=args.source)
        candidate = dict(key="A", version=args.version, assignment="operator", work="free", scope=["folder.py"],
                         decision=args.decision, reason="Retention policy", next=args.question, estimated_lines=35)
        grants = [name for name in ("ticket_draft", "ticket_send", "ticket_transition") if getattr(args, name)]
        report = yield from notify(state.serialize(active), candidate, args.accepted, grants)
        yield record(report=report)
        return end(report["status"])

    return evidence.run(rb)


if __name__ == "__main__":
    raise SystemExit(driver())


from support import sandbox


@unittest.skipUnless(WITH_ENGINE, "Run with agent-runbooks==2.2.0 and PyYAML==6.0.3")
class FeedbackTest(unittest.TestCase):
    def setUp(self):
        manager = sandbox(grants={"ticket_draft", "ticket_send", "ticket_transition"})
        self.env = manager.__enter__()
        self.addCleanup(manager.__exit__, None, None, None)
        for directory in (SKILLS, SKILLS / "_shared"):
            sys.path.insert(0, str(directory))
            self.addCleanup(sys.path.pop, 0)
        import state

        self.active = state.Context("storefront", str(self.env.project), "A", "analysis", "dispatch",
                                    self.env.project, source="store")
        state.open_run(self.active)
        self.flow = self.env.home / "driver.py"
        self.flow.symlink_to(Path(__file__).resolve())
        self.run_id = 0

    def start(self, **args):
        self.run_id += 1
        self.run = self.env.root / f"round-{self.run_id}"
        self.version = args.get("version", "v1")
        self.source = args.get("source", "store")
        self.output = self.env.run_flow(self.flow, self.run, "start", dict(repo=str(self.env.project), **args))

    def reply(self, **fields):
        args = self.env.reply_args(self.run, self.output, **fields)
        self.output = self.env.run_flow(self.flow, self.run, *args)

    def read(self, expected, outcome, **fields):
        self.assertIn("feedback_read", self.output)
        self.assertIn(str(SKILLS / "dispatch/prompts/notify.md"), self.output)
        self.assertIn("operation: " + expected, self.output)
        self.env.effects.read(expected, "A", self.version, "host")
        observation = dict(source=self.source, key="A", version=self.version, assignment="operator",
                           operation=expected, authorized=True, guarded=True, outcome=outcome, proof=f"service/{expected}")
        self.reply(observation={**observation, **fields})

    def write(self, operation, grant="ticket_send"):
        self.assertIn("feedback_" + operation, self.output)
        self.env.effects.write(grant, "A", self.version, "host")
        self.reply()

    def confirm(self, operation, grant="ticket_send"):
        self.read(operation, "absent")
        self.write(operation, grant)
        self.read(operation, "confirmed")

    def report(self, status):
        self.assertIn("end: " + status, self.output)
        self.assertNotIn("launch step", self.output)
        path, = self.run.glob("*-feedback.json")
        result = json.loads(path.read_text())
        self.assertEqual(result["status"], status)
        return result

    def test_ticket_permissions_do_not_mix_receipts_across_sources(self):
        import state

        self.start(ticket_send=True)
        self.confirm("question")
        self.confirm("mention")
        self.report("confirmed")

        other = replace(self.active, profile="support", source="helpdesk")
        state.open_run(other)
        self.start(profile=other.profile, source=other.source, ticket_send=True)
        self.assertIn("source: helpdesk", self.output)
        self.confirm("question")
        self.confirm("mention")
        self.report("confirmed")

        self.start(ticket_send=True)
        self.report("confirmed")
        self.assertEqual(len(self.env.effects.writes), 4)

    def test_one_question_and_one_mention_per_content_version(self):
        import state

        self.start(ticket_send=True, ticket_transition=True)
        self.confirm("question")
        self.confirm("mention")
        self.assertEqual([r["operation"] for r in self.report("confirmed")["receipts"]], ["question", "mention"])
        state.open_run(replace(self.active, run="refresh"))
        self.start(ticket_send=True, question="Still keep these files?", task_run="refresh")
        self.report("confirmed")
        self.start(ticket_send=True, version="v2")
        self.confirm("question")
        self.confirm("mention")
        self.report("confirmed")
        self.assertEqual([entry.version for entry in self.env.effects.writes], ["v1", "v1", "v2", "v2"])

    def test_ordinary_comment_service_recovers_one_question_then_one_mention(self):
        guard = dict(guarded=False, local_guard=dict(recheck=True, readback=True, proof="all comments/1"))
        self.start(ticket_send=True)
        self.read("question", "absent", **guard)
        self.assertIn("feedback_question", self.output)
        with self.assertRaises(TimeoutError):
            self.env.effects.write("ticket_send", "A", self.version, "host", fault="after")
        self.start(ticket_send=True)
        self.read("question", "absent", **guard)
        self.report("unknown")
        self.start(ticket_send=True)
        self.read("question", "confirmed", proof="comments/42", **guard)
        self.assertIn("comments/42", self.output)
        self.read("mention", "absent", **guard)
        self.write("mention")
        self.read("mention", "confirmed", proof="comments/42/recipients", **guard)
        self.report("confirmed")
        self.start(ticket_send=True)
        self.report("confirmed")
        self.assertEqual([e.outcome for e in self.env.effects.writes], ["written", "written"])

    def test_authority_alone_cannot_replace_a_guard_or_fresh_identity(self):
        local = dict(recheck=True, readback=True, proof="all comments/2")
        for fields in ({}, dict(local_guard=dict(local, recheck=False)),
                       dict(local_guard=local, version="someone-else"), dict(local_guard=local, authorized=False)):
            self.start(ticket_send=True)
            self.read("question", "absent", guarded=False, **fields)
            self.report("blocked")
        self.env.effects.assert_writes_allowed()

    def test_silent_routes_and_unsigned_local_proposals_need_no_service(self):
        for decision in ("blocked", "skip", "ready"):
            with self.subTest(decision=decision):
                self.start(decision=decision, ticket_send=True, ticket_draft=True, ticket_transition=True)
                self.assertEqual(self.report("silent")["receipts"], [])
        self.start()
        self.assertEqual(self.report("local")["text"], "Keep existing files?")
        self.start(question="Which address should receive updates?\nhelp@example.com?")
        self.assertIn("help@example.com", self.report("local")["text"])
        self.start(ticket_transition=True)
        self.report("local")
        self.start(decision="ready", accepted=True)
        self.assertEqual(self.report("silent")["text"], "")
        self.assertEqual(self.env.effects.log, [])

    def test_ready_task_never_posts_or_drafts_a_start_comment(self):
        self.start(decision="ready", accepted=True, ticket_send=True, ticket_draft=True)
        self.assertEqual(self.report("silent")["text"], "")
        self.assertEqual(self.env.effects.log, [])

    def test_private_drafts_are_unsigned_and_never_mention(self):
        self.start(ticket_draft=True, question="🤖 Keep files?")
        self.read("draft_question", "absent")
        self.assertNotIn("🤖", self.output)
        self.write("draft_question", "ticket_draft")
        self.read("draft_question", "confirmed")
        self.assertNotIn("🤖", self.report("confirmed")["text"])
        self.start(ticket_draft=True)
        self.report("confirmed")
        self.env.effects.assert_writes_allowed({"ticket_draft"})
        self.assertEqual(len(self.env.effects.writes), 1)

    def test_unsupported_draft_keeps_text_without_sending(self):
        self.start(ticket_draft=True)
        self.read("draft_question", "absent", authorized=False)
        self.assertEqual(self.report("local")["text"], "Keep existing files?")
        self.env.effects.assert_writes_allowed()

    def test_recovery_of_lost_question_reply_only_mentions_its_verified_parent(self):
        self.start(ticket_send=True)
        self.read("question", "absent")
        self.assertIn("feedback_question", self.output)
        self.assertIn("🤖 Keep existing files?", self.output)
        with self.assertRaises(TimeoutError):
            self.env.effects.write("ticket_send", "A", self.version, "host", fault="after")
        # No reply to the write. A fresh sweep must read before a new attempt.
        self.start(ticket_send=True)
        self.read("question", "confirmed", proof="ticket/A/comment/71")
        self.assertIn("ticket/A/comment/71", self.output)
        self.read("mention", "absent", authorized=False)
        self.report("blocked")
        self.start(ticket_send=True)
        self.assertIn("ticket/A/comment/71", self.output)
        self.confirm("mention")
        self.report("confirmed")
        self.start(ticket_draft=True)
        self.report("local")
        self.assertEqual(len(self.env.effects.writes), 2)

    def test_unknown_stays_unconfirmed_until_absence_and_new_grant(self):
        self.start(ticket_send=True)
        self.read("question", "absent")
        self.write("question")
        self.read("question", "unknown", proof="read-timeout")
        self.report("unknown")
        self.start()
        self.report("local")
        self.start(ticket_send=True)
        self.assertIn("read-timeout", self.output)
        self.read("question", "unknown")
        self.report("unknown")
        self.start(ticket_send=True)
        self.read("question", "absent", authorized=False)
        self.report("blocked")
        self.assertEqual(len(self.env.effects.writes), 1)
        self.start(ticket_send=True)
        self.read("question", "absent", stopped=True)
        self.write("question")
        self.read("question", "confirmed")
        self.read("mention", "confirmed")
        self.report("confirmed")
        self.assertEqual(len(self.env.effects.writes), 2)

    def test_retry_only_the_failed_transition_and_preserve_the_task_claim(self):
        import state

        owner = state.acquire_task(self.active)
        options = dict(ticket_send=True, ticket_transition=True, accepted=True, decision="ready")
        self.start(**options)
        self.read("transition", "absent")
        self.write("transition", "ticket_transition")
        self.read("transition", "absent")
        receipts = self.report("absent")["receipts"]
        self.assertEqual([r["outcome"] for r in receipts], ["absent"])
        self.start(**options)
        self.confirm("transition", "ticket_transition")
        self.report("confirmed")
        self.start(**options)
        self.report("confirmed")
        self.assertEqual([e.operation for e in self.env.effects.writes],
                         ["ticket_transition", "ticket_transition"])
        self.assertEqual(state.task_owner(self.active), owner)
        key = state.ActionKey(self.active.scope, self.active.task, "ticket_transition", self.version, "transition")
        self.assertEqual(state.receipt(self.active, key), ("confirmed", "service/transition"))

    def test_transition_grant_does_not_authorize_publication(self):
        self.start(decision="ready", accepted=True, ticket_transition=True)
        self.confirm("transition", "ticket_transition")
        self.assertEqual(self.report("confirmed")["text"], "")
        self.env.effects.assert_writes_allowed({"ticket_transition"})

    def test_untrusted_or_changed_observation_never_reaches_a_write(self):
        for fields in (dict(version="v0"), dict(assignment="someone"), dict(key="B"), dict(source="other"),
                       dict(operation="comment"), dict(authorized=False), dict(authorized="false"), dict(proof="")):
            with self.subTest(fields=fields):
                self.start(ticket_send=True)
                self.read("question", "absent", **fields)
                self.report("blocked")
        self.start(ticket_send=True, question="@someone keep existing files?")
        self.report("blocked")
        self.start(ticket_send=True, question="See [results](~/.agents/artifacts/report.md)")
        self.report("blocked")
        self.env.effects.assert_writes_allowed()

    def test_changed_task_after_send_cannot_trigger_mention(self):
        self.start(ticket_send=True)
        self.read("question", "absent")
        self.write("question")
        self.read("question", "confirmed", version="new")
        self.report("unknown")
        self.assertEqual(len(self.env.effects.writes), 1)

    def test_takeover_after_question_blocks_pending_mention(self):
        from dispatch.ledger import Backlog

        self.start(ticket_send=True)
        self.confirm("question")
        item = dict(key="A", assignment="operator", work="free", version="new", operator_comment="c-17")
        Backlog(self.env.connect(), "store").remember_skips({"A": item}, "new-scan")
        self.read("mention", "absent")
        self.report("blocked")
        self.assertEqual(len(self.env.effects.writes), 1)

    def test_competing_preflight_cannot_reuse_an_old_absence(self):
        self.start(ticket_send=True)
        first = self.run, self.output
        self.start(ticket_send=True)
        second = self.run, self.output
        self.run, self.output = first
        self.read("question", "absent")
        self.write("question")
        pending = self.run, self.output
        self.run, self.output = second
        self.read("question", "absent")
        self.report("unknown")
        self.run, self.output = pending
        self.read("question", "confirmed")
        self.read("mention", "confirmed")
        self.report("confirmed")
        self.assertEqual(len(self.env.effects.writes), 1)

    def test_in_flight_write_is_not_absent_while_first_host_can_still_act(self):
        self.start(ticket_send=True)
        self.read("question", "absent")
        self.assertIn("feedback_question", self.output)
        interrupted = self.run, self.output
        for outcome in ("absent", "unknown"):
            self.start(ticket_send=True)
            self.read("question", outcome)
            self.report("unknown")
        self.run, self.output = interrupted
        self.write("question")
        self.read("question", "confirmed")
        self.read("mention", "confirmed")
        self.report("confirmed")
        self.assertEqual(len(self.env.effects.writes), 1)

    def test_transition_ignores_start_draft_permission(self):
        self.start(decision="ready", accepted=True, ticket_draft=True, ticket_transition=True)
        self.confirm("transition", "ticket_transition")
        result = self.report("confirmed")
        self.assertEqual([r["outcome"] for r in result["receipts"]], ["confirmed"])
        self.env.effects.assert_writes_allowed({"ticket_transition"})
