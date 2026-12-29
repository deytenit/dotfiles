"""Run the composed manual route in fresh processes against an offline host."""

import importlib.util
import json
import re
import sys
import unittest
from pathlib import Path

from support import sandbox


SKILLS = Path(__file__).resolve().parents[1] / "skills"
sys.path.insert(0, str(SKILLS / "_shared"))
sys.path.insert(0, str(SKILLS))
from implement import evidence
import state
from solve import session

FLOW = SKILLS / "solve/flow.py"
WITH_ENGINE = all(importlib.util.find_spec(name) for name in ("agent_runbooks", "yaml"))


@unittest.skipUnless(WITH_ENGINE, "Run with agent-runbooks==2.2.0 and PyYAML==6.0.3")
class SolveTest(unittest.TestCase):
    def setUp(self):
        manager = sandbox(grants={"commit", "push", "pr_draft"})
        self.env = manager.__enter__()
        self.addCleanup(manager.__exit__, None, None, None)
        self.root = self.env.project
        self.copy = self.env.root / "isolated"
        self.copy.mkdir()
        (self.root / "original").write_text("user work")
        self.env.profile()
        self.scope = ["listing.py"]
        self.target = "origin/feature"
        link = self.env.home / "installed"
        link.symlink_to(FLOW.parent, target_is_directory=True)
        self.flow = link / "flow.py"

    def start(self, **kwargs):
        self.folder, self.args = session.prepare(
            "Preserve filters", project=self.root, workspace=self.copy, task="A", source="fixture",
            target=self.target, expected_tip="base", **kwargs,
        )
        self.output = self.env.run_flow(self.flow, self.folder, "start", self.args)
        self.assertIn("main/intake", self.output)

    def put(self, name, obj):
        path, = re.findall(r"^write " + re.escape(name) + r": (.+)$", self.output, re.M)
        path = Path(path)
        self.assertEqual(self.folder, path.parent)
        path.write_text(obj if isinstance(obj, str) else json.dumps(obj), encoding="utf-8")
        return path

    def reply(self, name, **values):
        self.assertIn("main/" + name, self.output)
        args = self.env.reply_args(self.folder, self.output, **values)
        self.output = self.env.run_flow(self.flow, self.folder, *args)

    def intake(self, route="simple", isolated=True):
        self.spec = self.put("requirements.md", "Keep filters")
        self.reply("intake", route=route, isolated=isolated, provenance="isolated fixture copy",
                   revision="base", question="Which filters?" if route == "ambiguous" else "")

    def test_explicit_monitoring_without_a_profile_uses_an_hour(self):
        project = self.env.root / "unprofiled"
        project.mkdir()
        run, _ = session.prepare("Preserve filters", project=project, workspace=self.copy,
                                 monitor=True, chat="current", grants=("timer",))
        request = evidence.load(run / "request.json")
        self.assertIsNone(request["profile"])
        self.assertEqual(request["interval"], 60)

    def test_isolation_precedes_implementation(self):
        with self.assertRaises(ValueError):
            session.prepare("change", project=self.root, workspace=self.root)
        self.start()
        self.intake(isolated=False)
        self.assertIn("end: blocked", self.output)
        self.assertFalse(any(self.copy.iterdir()))

    def make_plan(self, visual=False):
        self.put("plan.md", "Keep filters, check returning and fresh entry")
        self.put("scope.json", dict(scope=self.scope, visual=visual))
        self.reply("plan")
        self.assertIn("main/implement", self.output)
        self.version, = re.findall(r"requirements_id[^a-z0-9]+([0-9a-f]{64})", self.output)

    def implement(self, contents="keep = True", result="passed", kind="unit", proof=None, alias=False):
        (self.copy / "listing.py").write_text(contents)
        report = self.put("implementation.md", f"Check return from card: {result}")
        if alias:
            proof = f"{report.parent}/./{report.name}"
        self.identity = dict(scope=self.scope, revision="base", requirements_id=self.version,
                             diff_id=evidence.fingerprint(self.copy, self.scope))
        check = dict(command="verify", result=result, proof=str(proof or report), time="now", kind=kind, diff_id=self.identity["diff_id"])
        self.put("candidate.json", dict(self.identity, checks=[check], implementer="writer"))
        self.reply("implement")

    def review(self, verdict="pass"):
        problem = dict(severity="blocking", location="listing.py:1", evidence="filters reset",
                       verify="return from card", impact="lost selection")
        review = dict(self.identity, independent=True, reviewer="peer", coverage="navigation",
                      verdict=verdict, findings=[problem] if verdict == "changes" else [],
                      risks=[], gaps=["fresh entry"] if verdict == "incomplete" else [])
        self.put("assessment.json", review)
        self.reply("review_assess")
        self.put("reconciled.json", review)
        self.reply("review_discuss")

    def result(self, outcome):
        self.assertIn("end: " + outcome, self.output)
        path, = self.folder.glob("*-manifest.json")
        manifest = evidence.load(path)
        self.assertEqual(manifest["outcome"], outcome)
        self.assertIn(self.folder.name, (self.folder.parent.parent / "summary.md").read_text())
        self.assertEqual((self.root / "original").read_text(), "user work")
        return manifest

    def test_no_second_approval_for_a_simple_change(self):
        self.start(mode="save")
        self.intake()
        self.make_plan()
        self.implement()
        self.review()
        self.result("verified")

    def test_direct_background_input_cannot_grant_delivery_rights(self):
        with self.assertRaisesRegex(ValueError, "registered assignment"):
            self.start(origin="dispatch", grants=("push",))

    def test_return_to_dispatch_releases_task_with_a_question(self):
        self.start(origin="dispatch")
        self.intake("ambiguous")
        self.assertEqual(self.result("clarify")["detail"], "Which filters?")
        self.start()
        self.intake("ordinary")
        self.make_plan()

    def test_approval_is_bound_to_the_exact_design(self):
        self.start()
        self.intake("ambiguous")
        path = self.put("design.md", "Keep filters")
        self.reply("design")
        self.assertIn(str(path), self.output)
        self.assertNotIn("main/plan", self.output)
        path.write_text("Permanently remove filters")
        self.output = self.env.run_flow(self.flow, self.folder, "answer", "main/approve_design", "approve")
        self.result("blocked")
        self.assertFalse(any(self.copy.iterdir()))

    def test_user_approval_unlocks_planning(self):
        self.start()
        self.intake("ambiguous")
        self.put("design.md", "Keep filters")
        self.reply("design")
        self.output = self.env.run_flow(self.flow, self.folder, "answer", "main/approve_design", "approve")
        self.make_plan()

    def test_failed_checks_and_missing_visual_comparison_require_correction(self):
        self.start(mode="save")
        self.intake()
        self.make_plan(visual=True)
        self.implement(result="failed")
        self.assertIn("main/implement#2", self.output)
        self.implement()
        self.assertIn("main/implement#3", self.output)
        self.implement(kind="visual")
        self.review()
        self.result("verified")

    def test_changed_diff_requires_new_checks_and_review(self):
        self.start(mode="save")
        self.intake("ordinary")
        self.make_plan()
        self.implement("keep = False")
        self.review("changes")
        self.assertIn("main/implement#2", self.output)
        self.assertIn("read review.json", self.output)
        self.implement()
        self.assertIn("main/review_assess#2", self.output)
        self.review()
        self.result("verified")

    def test_incomplete_review_stops_before_delivery(self):
        self.start()
        self.intake()
        self.make_plan()
        self.implement()
        self.review("incomplete")
        self.result("blocked")
        self.env.effects.assert_writes_allowed()

    def test_preserve_verified_review_only_on_same_task_and_diff(self):
        self.start(mode="save")
        self.intake()
        self.make_plan()
        self.implement()
        self.review()
        previous = self.result("verified")["files"]["review.json"]
        self.start(mode="save", reuse_review=previous)
        self.intake()
        self.make_plan()
        self.implement()
        self.result("verified")
        self.assertNotIn("main/review_assess", self.output)
        self.start(mode="save", reuse_review=previous)
        self.intake()
        self.make_plan()
        self.implement("keep = False")
        self.assertIn("main/review_assess", self.output)

    def test_missing_grants_never_reach_the_service(self):
        self.start()
        self.intake()
        self.make_plan()
        self.implement()
        self.review()
        self.assertIn("permission", self.result("blocked")["detail"])
        self.env.effects.assert_writes_allowed()

    def test_another_owner_or_changed_scope_cannot_proceed(self):
        self.start()
        other, inputs = session.prepare("Same", project=self.root, workspace=self.copy, task="A", source="fixture")
        self.assertIn("end: blocked", self.env.run_flow(self.flow, other, "start", inputs))
        self.intake()
        self.make_plan()
        self.spec.write_text("Clear filters")
        self.implement()
        self.result("blocked")

    def test_lost_reply_yields_one_verified_private_draft(self):
        grants = ("commit", "push", "pr_draft")
        self.start(grants=grants)
        self.deliver_with_lost_reply(grants)
        self.assertNotIn("main/timer_", self.output)
        result = self.result("draft_confirmed")
        self.assertEqual((result["pr"], result["revision"]), ("PR-1", "new"))
        self.assertEqual([e.operation for e in self.env.effects.writes], list(grants))

    def deliver_with_lost_reply(self, grants, *, local_draft=False):
        self.intake()
        self.make_plan()
        self.implement()
        self.review()
        observed = dict(self.identity, target=self.target, tip="base", safe=True, guarded=True,
                        secrets=False, grants=list(grants), pr=None, title="Restore filters")
        self.put("observation.json", observed)
        self.reply("deliver_inspect")
        for action, readback in [("commit", "read_commit"), ("push", "read_branch"), ("draft", "read_pr")]:
            self.assertIn("Side effects:", self.output)
            if action == "draft":
                observed["pr"] = dict(id="PR-1", revision="new", draft=True, private=True, reviewers=[],
                                      assignees=[], title="Restore filters", description="", human_published=False)
                with self.assertRaises(TimeoutError):
                    self.env.effects.write("pr_draft", self.target, "new", "host", fault="after")
                resumed = self.env.run_flow(self.flow, self.folder)
                self.assertIn("still running:", resumed)
                self.assertNotIn("launch step", resumed)
                self.env.effects.read("lookup", self.target, "new", "host")
            else:
                self.env.effects.write(action, self.target, observed["revision"], "host")
                observed["revision"] = "new"
                if action == "push":
                    observed["tip"] = "new"
            self.reply("deliver_" + action)
            if local_draft and action in ("push", "draft"):
                observed.update(guarded=False, local_guard=dict(recheck=True, readback=True,
                                                                proof="branch/lookup/" + readback))
            self.put("observation.json", observed)
            self.reply("deliver_" + readback)

    def test_rejected_diff_cannot_seek_another_verdict(self):
        self.start(mode="save")
        self.intake()
        self.make_plan()
        self.implement()
        self.review("changes")
        self.implement()
        self.result("blocked")
        self.assertNotIn("main/review_assess#2", self.output)

    def test_proof_bytes_must_survive_review(self):
        self.start(mode="save")
        self.intake()
        self.make_plan()
        self.implement()
        report, = self.folder.glob("*-implementation.md")
        report.write_text("test failure")
        self.review()
        self.result("blocked")

    def test_previous_attempt_cannot_prove_another_diff(self):
        self.start(mode="save")
        self.intake()
        self.make_plan()
        self.implement("keep = False")
        report, = self.folder.glob("*-implementation.md")
        self.review("changes")
        self.implement(proof=report)
        self.assertNotIn("main/review_assess#2", self.output)
        self.assertIn("main/implement#3", self.output)

    def test_ownership_loss_after_commit_stops_the_push(self):
        grants = ("commit", "push", "pr_draft")
        self.start(grants=grants)
        self.intake()
        self.make_plan()
        self.implement()
        self.review()
        observed = dict(self.identity, target=self.target, tip="base", safe=True, guarded=True,
                        secrets=False, grants=list(grants), pr=None, title="Restore filters")
        self.put("observation.json", observed)
        self.reply("deliver_inspect")
        self.reply("deliver_commit")
        active = state.Context("storefront", str(self.root), "A", self.folder.name,
                               "manual", self.copy, source="fixture")
        state.release_task(active, state.task_owner(active))
        self.put("observation.json", dict(observed, revision="new"))
        self.reply("deliver_read_commit")
        self.assertNotIn("main/deliver_push", self.output)
        self.assertIn("end: blocked", self.output)

    def test_failed_attempt_cannot_be_relabelled_as_success(self):
        self.start(mode="save")
        self.intake()
        self.make_plan()
        self.implement("keep = False", result="failed", alias=True)
        report, = self.folder.glob("*-implementation.md")
        self.implement(proof=report)
        self.assertIn("main/implement#3", self.output)
        self.assertNotIn("main/review_assess", self.output)
        self.implement()
        self.review()
        self.result("verified")
