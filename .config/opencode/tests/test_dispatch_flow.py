"""Drive the real engine with private directories and no host integrations."""

import importlib.util
import json
import re
import unittest
from pathlib import Path

from support import sandbox


FLOW = Path(__file__).resolve().parents[1] / "skills/dispatch/flow.py"
WITH_ENGINE = all(importlib.util.find_spec(name) for name in ("agent_runbooks", "yaml"))


def snapshot():
    items = [
        dict(key=key, summary=summary, requirements=summary, assignment="me", status="open",
             work="busy" if key == "D" else "free", comments=[], related=[], dependencies=[])
        for key, summary in zip("ABCD", ["Restore filters", "Resolve deletion", "Wait for API", "Active PR"])
    ]
    return {"operator": "me", "source": "storefront", "complete": True, "pages": [
        {"cursor": None, "next": "two", "items": items[:2]},
        {"cursor": "two", "next": None, "items": items[2:]},
    ]}


@unittest.skipUnless(WITH_ENGINE, "Run with agent-runbooks==2.2.0 and PyYAML==6.0.3")
class DispatchFlowTest(unittest.TestCase):
    def setUp(self):
        manager = sandbox()
        self.env = manager.__enter__()
        self.addCleanup(manager.__exit__, None, None, None)
        self.env.profile()
        self.root = self.env.home / ".agents/artifacts/storefront"
        self.data = snapshot()

    def scan(self, name, **options):
        run = self.root / "dispatch" / name
        run.mkdir(parents=True)
        (run / "items.json").write_text(json.dumps(self.data), encoding="utf-8")
        args = {"repo": str(self.env.project), **options}
        output = self.env.run_flow(FLOW, run, "start", args)
        return run, output

    def assess(self, run, output, expect_success=True):
        path, = re.findall(r"^read pending.json: (.+)$", output, re.MULTILINE)
        pending = json.loads(Path(path).read_text(encoding="utf-8"))
        self.assertIn("medium", output)
        decisions = {"A": "ready", "B": "clarify", "C": "blocked", "D": "skip"}
        rows = [
            {**{field: item[field] for field in ("key", "version", "assignment", "work")},
             "decision": decisions[item["key"]], "reason": item["summary"], "next": "Check evidence",
             "scope": ["listing.py"] if item["key"] == "A" else [], "estimated_lines": 35}
            for item in pending
        ]
        target, = re.findall(r"^write decisions.json: (.+)$", output, re.MULTILINE)
        Path(target).write_text(json.dumps(rows), encoding="utf-8")
        result = self.env.run_flow(FLOW, run, *self.env.reply_args(run, output))
        if not expect_success:
            self.assertNotIn("end: assessed", result)
            self.assertNotIn("end: unchanged", result)
            return
        self.assertIn("end: assessed", result)
        return [row["key"] for row in rows]

    def test_schedule_needs_scoped_feedback_and_never_admits_work(self):
        opts = dict(intent="solve", ticket_send=True, ticket_schedule=True, ticket="A", schedule_target="planned")
        for index, change in enumerate((dict(ticket=""), dict(schedule_target=""), dict(ticket_send=False),
                                        dict(launch_solve=True), dict(ticket_transition=True), dict(push=True),
                                        dict(intent="assess"))):
            _, output = self.scan(f"blocked-{index}", **{**opts, **change})
            self.assertIn("end: blocked", output)
            self.assertNotIn("launch step", output)
        self.env.effects.assert_writes_allowed()

    def test_scoped_run_then_quiet_replay_then_one_changed_ticket(self):
        run, output = self.scan("first")
        self.assertEqual(self.assess(run, output), list("ABCD"))
        report, = run.glob("*-report.md")
        for decision in ("ready", "clarify", "blocked", "skip"):
            self.assertIn(decision, report.read_text(encoding="utf-8"))
        self.assertEqual(len(list(self.root.glob("*/summary.md"))), 4)
        self.assertEqual(len(list(self.root.glob("*/runs/*/analysis.md"))), 4)
        self.data["pages"][0]["items"][0]["comments"].append({"actor": "dispatch", "text": "Status"})
        repeat, output = self.scan("second")
        self.assertNotIn("launch step", output)
        self.assertIn("end: unchanged", output)
        waiting, = repeat.glob("*-ready.json")
        self.assertEqual(json.loads(waiting.read_text()), ["A"])
        self.data["pages"][0]["items"][1]["comments"].append({"actor": "human", "text": "Keep files"})
        self.assertEqual(self.assess(*self.scan("third")), ["B"])
        self.assertEqual(len(list(self.root.glob("*/runs/*/analysis.md"))), 5)
        self.env.effects.assert_writes_allowed()

    def test_takeover_clears_queued_work_and_survives_refresh_and_deleted_reply(self):
        self.assess(*self.scan("queued"))
        row = self.data["pages"][0]["items"][0]
        row["comments"] = [dict(actor="human", author="me", id="c-17", text="Забей, сделаю задачу сам")]
        run, output = self.scan("takeover", ticket="A", intent="solve", launch_solve=True,
                                ticket_send=True, ticket_transition=True)
        self.assertIn("end: assessed", output)
        self.assertEqual(json.loads(next(run.glob("*-pending.json")).read_text()), [])
        self.assertEqual(json.loads(next(run.glob("*-ready.json")).read_text()), [])
        self.assertIn("A · skip", next(run.glob("*-report.md")).read_text())
        self.assertIn("Permanently excluded", (self.root / "A/summary.md").read_text())
        row.update(requirements="Changed after reopening", comments=[])
        run, output = self.scan("targeted", ticket="A", refresh=True)
        self.assertIn("end: unchanged", output)
        self.assertNotIn("A · skip", next(run.glob("*-report.md")).read_text())
        self.assertEqual(self.assess(*self.scan("refresh", refresh=True)), ["B", "C", "D"])
        self.env.effects.assert_writes_allowed()

    def test_takeover_is_recorded_before_an_unrelated_assessment_completes(self):
        first, second = self.data["pages"][0]["items"]
        first["comments"] = [dict(actor="human", author="me", id="c-1", text="Сделаю сам")]
        second["comments"] = [dict(actor="human", author="other", id="c-2", text="Сделаю сам")]
        run, output = self.scan("interrupted")
        self.assertIn("main/assess", output)
        first.update(comments=[])
        self.assertIn("end: unchanged", self.scan("restart", ticket="A", refresh=True)[1])
        self.assertEqual(self.assess(run, output), ["B", "C", "D"])
        self.assertIn("A · skip", next(run.glob("*-report.md")).read_text())

    def test_assessment_cannot_replace_a_card_owned_by_another_workflow(self):
        import sys
        sys.path.insert(0, str(FLOW.parents[1] / "_shared"))
        self.addCleanup(sys.path.pop, 0)
        import state

        context = state.Context("storefront", str(self.env.project), "A", "other", "manual",
                                self.env.project, source="storefront")
        state.open_run(context)
        state.record_summary(context, "", "Existing signed-off design")
        self.assess(*self.scan("revisit", ticket="A"))
        self.assertEqual(state.read_summary(context)[1], "Existing signed-off design")
        self.assertTrue((self.root / "A/runs/revisit/analysis.md").is_file())

    def test_pending_snapshot_cannot_change_while_waiting_for_a_reply(self):
        run, output = self.scan("changed")
        pending, = run.glob("*-pending.json")
        pending.write_text("[]", encoding="utf-8")
        target, = re.findall(r"^write decisions.json: (.+)$", output, re.MULTILINE)
        Path(target).write_text("[]", encoding="utf-8")
        outcome = self.env.run_flow(FLOW, run, *self.env.reply_args(run, output))
        self.assertNotIn("end: assessed", outcome)
        self.assertFalse(any(self.root.glob("*/summary.md")))
        self.assertEqual(self.assess(*self.scan("retry")), list("ABCD"))

    def test_same_profile_does_not_reuse_another_projects_assessment(self):
        self.assess(*self.scan("original", ticket="A"))
        other = self.env.root / "other"
        other.mkdir()
        for run in ("second", "edited", "repeated"):
            if run == "edited":
                self.data["pages"][0]["items"][0]["summary"] = "New goal"
            folder, output = self.scan(run, repo=str(other), profile="storefront", ticket="A")
            self.assertIn("end: blocked", output)
            self.assertNotIn("launch step", output)
            self.assertFalse(any(folder.glob("*-ready.json")))

    def test_unfinished_save_is_reassessed_instead_of_silently_queued(self):
        run, output = self.scan("first", ticket="A")
        # A conflicting directory simulates an interruption between storing a decision and its card.
        (self.root / "A/runs/first").mkdir(parents=True)
        self.assess(run, output, expect_success=False)
        self.assertFalse((self.root / "A/summary.md").exists())
        self.assertEqual(self.assess(*self.scan("retry", ticket="A")), ["A"])
        self.assertTrue((self.root / "A/summary.md").exists())

    def test_existing_link_cannot_redirect_a_report_into_the_project(self):
        run, output = self.scan("first", ticket="A")
        target = self.env.project / "notes"
        target.write_text("manual", encoding="utf-8")
        (run / "02-report.md").symlink_to(target)
        with self.assertRaisesRegex(AssertionError, "Unsafe"):
            self.assess(run, output)
        self.assertEqual(target.read_text(encoding="utf-8"), "manual")

    def test_only_requested_issue_is_exposed(self):
        self.assertEqual(self.assess(*self.scan("single", ticket="C")), ["C"])

    def test_invalid_inputs_never_reach_the_analyst(self):
        for label, args in (("bad-profile", {"profile": "missing"}), ("not-read-only", {"intent": "solve"})):
            with self.subTest(label=label):
                _, output = self.scan(label, **args)
                self.assertNotIn("launch step", output)
                self.assertIn("end: blocked", output)
        self.data["complete"] = False
        _, output = self.scan("partial")
        self.assertIn("end: blocked", output)
        self.assertNotIn("launch step", output)
        self.assertFalse(any(self.root.glob("*/summary.md")))
