"""One real engine pass against fresh, offline host observations."""

import importlib.util
import json
import re
import sys
import unittest
from pathlib import Path

from support import sandbox


SKILLS = Path(__file__).resolve().parents[1] / "skills"
sys.path[:0] = [str(SKILLS / "_shared"), str(SKILLS)]
from implement import evidence
import state

FLOW = SKILLS / "refine/flow.py"
WITH_ENGINE = all(importlib.util.find_spec(name) for name in ("agent_runbooks", "yaml"))
LOCAL = dict(guarded=False, local_guard=dict(recheck=True, readback=True, proof="live/guard"))


class PublicationTest(unittest.TestCase):
    def test_measure_requires_complete_statistics_for_every_reviewed_file(self):
        from refine.publication import measure
        code = dict(path="code.py", added=200, deleted=140)
        tests = dict(path="test.py", added=160, deleted=0)
        delta = dict(base="before", revision="after", complete=True, proof="full diff", files=[code, tests])
        scope = ["code.py", "test.py"]
        self.assertEqual(measure(delta, scope), 500)
        for value in (None, True, 3.5, "12", -30):
            with self.subTest(value=value), self.assertRaises(ValueError):
                measure(dict(delta, files=[code, dict(tests, added=value)]), scope)
        for files in ([code], [code, tests, tests], [code, tests, dict(code, path="extra")]):
            with self.subTest(files=files), self.assertRaises(ValueError):
                measure(dict(delta, files=files), scope)

    def test_publication_requires_explicit_independent_verdict_and_verified_ids(self):
        from refine.publication import check_scope
        identity = dict(pr="P", target="branch", base="public", revision="reviewed", diff_id="diff")
        report = dict(identity, reviewer="peer", independent=True, verdict="allow",
                      architecture_changed=False, only_fixes=True, reason="Regression in CI",
                      coverage={"page.py": ["ci"]})
        for change in (dict(coverage={}), dict(coverage={"page.py": ["unknown"]}), dict(verdict="hold"),
                       dict(reviewer="writer"), dict(base="old"), dict(architecture_changed=None),
                       dict(only_fixes=None), dict(diff_id="another"), dict(independent=False)):
            with self.subTest(change=change), self.assertRaises(ValueError):
                check_scope(dict(report, **change), identity, "writer", [{"id": "ci"}], ["page.py"])


class DeletionTest(unittest.TestCase):
    def test_only_the_original_user_draft_with_a_verified_guard_is_eligible(self):
        from refine.actions import draft_safe
        original = dict(id="c", pr="P", author="me", text="fix this", version="v1", kind="draft")
        self.assertTrue(draft_safe(original, original, "me", True))
        self.assertFalse(draft_safe(original, original, "me", False))
        self.assertFalse(draft_safe(original, original, "peer", True))
        for field in original:
            with self.subTest(field=field):
                self.assertFalse(draft_safe(original, dict(original, **{field: "changed"}), "me", True))


@unittest.skipUnless(WITH_ENGINE, "Run with agent-runbooks==2.2.0 and PyYAML==6.0.3")
class TimerGuardTest(unittest.TestCase):
    def setUp(self):
        from test_handoff import HostTest
        self.driver = HostTest()
        self.addCleanup(self.driver.doCleanups)
        self.driver.setUp()
        self.driver.host.update(LOCAL)

    def test_create_and_remove_by_bound_id_with_lost_replies(self):
        host = self.driver
        host.create()
        host.launch_timer(stop=True)
        host.observe()
        self.assertIn("timer_id: " + host.old["id"], host.output)
        host.effect("delete")
        host.observe(complete=False)
        host.finish_timer("unknown")
        host.launch_timer(stop=True)
        host.observe(timers=[])
        host.finish_timer("stopped")
        self.assertEqual([x.operation for x in host.env.effects.writes], ["create", "delete"])

    def test_stop_never_claims_an_unbound_timer_with_matching_chat_and_interval(self):
        host = self.driver
        host.launch_timer()
        host.observe(complete=False)
        host.finish_timer("unknown")
        host.launch_timer(stop=True)
        host.observe(timers=[host.old])
        host.finish_timer("unknown")
        host.env.effects.assert_writes_allowed()

    def test_interrupted_creation_reconciles_without_a_second_write(self):
        host = self.driver
        host.launch_timer()
        host.observe()
        host.effect("create")
        host.observe(complete=False)
        host.finish_timer("unknown")
        host.launch_timer()
        host.observe(timers=[])
        host.finish_timer("blocked")
        self.assertEqual([x.operation for x in host.env.effects.writes], ["create"])


@unittest.skipUnless(WITH_ENGINE, "Run with agent-runbooks==2.2.0 and PyYAML==6.0.3")
class RefineTest(unittest.TestCase):
    def setUp(self):
        from refine import session
        self.session = session
        manager = sandbox(grants=set(session.GRANTS))
        self.env = manager.__enter__()
        self.addCleanup(manager.__exit__, None, None, None)
        self.env.profile()
        self.copy = self.env.root / "copy"
        self.copy.mkdir()
        self.link = self.env.home / "installed"
        self.link.symlink_to(FLOW.parent, target_is_directory=True)
        self.flow = self.link / "flow.py"
        self.target = "origin/topic"
        self.pr = "PR-1"
        self.head = "base"
        self.grants = set(session.GRANTS)
        self.thread = dict(kind="thread", pr=self.pr, author="peer", id="thread", text="Missing focus",
                           version="v1", revision=self.head, issue="focus", actionable=True)
        self.draft = dict(self.thread, kind="draft", id="draft", author="me", text="Wrong color", issue="color")
        self.ci = dict(id="lint", status="failed", version="run-1", revision=self.head, issue="lint")

    def prepare(self, published=True, **options):
        self.published = published
        self.folder, self.args = self.session.prepare(
            self.pr, project=self.env.project, workspace=self.copy, target=self.target, expected_tip=self.head,
            published=published, grants=self.grants, **options)
        self.active = state.Context("storefront", str(self.env.project), self.args["task"], self.folder.name,
                                    "manual", self.copy, source=self.args["source"])
        self.output = self.env.run_flow(self.flow, self.folder, "start", self.args)

    def put(self, name, obj):
        matches = re.findall(r"^write " + re.escape(name) + r": (.+)$", self.output, re.M)
        self.assertEqual(len(matches), 1, self.output)
        path = Path(matches[0])
        self.assertEqual(self.folder, path.parent)
        path.write_text(obj if isinstance(obj, str) else json.dumps(obj))
        return path

    def reply(self, name, **values):
        self.assertIn("main/" + name, self.output)
        args = self.env.reply_args(self.folder, self.output, **values)
        self.output = self.env.run_flow(self.flow, self.folder, *args)

    def start(self, signals=(), checks=(), published=True, status="open", neuroreview=False, delivery=None,
              published_revision=None, **options):
        self.prepare(published, **options)
        self.public_base = published_revision or self.head
        self.owner = state.pr_owner(self.active, self.pr)
        self.assertTrue(self.owner, self.output)
        self.put("snapshot.json", dict(pr=self.pr, target=self.target, revision=self.head, status=status,
                                       published=published, user="me", checks=checks, signals=signals,
                                       neuroreview=neuroreview, delivery=delivery,
                                       published_revision=self.public_base if published else None))
        self.reply("refine_inspect")

    def outcome(self, expected):
        self.assertIn("end: " + expected, self.output)
        path, = self.folder.glob("*-refinement.json")
        result = evidence.load(path)
        self.assertEqual(result["outcome"], expected)
        self.assertFalse(state.pr_owner(self.active, self.pr))
        return result

    def test_review_and_manual_gates_allow_both_failures_through(self):
        approval = dict(id="approval", revision=self.head, service_status="pending",
                        status="awaiting_review", required=True)
        manual = dict(approval, status="awaiting_manual", required=False,
                      execution_proof="launch 7 awaiting manual start")
        failed = [dict(self.ci, id=name, issue=name) for name in ("fast", "heavy")]
        self.start(checks=[approval, dict(manual, id="preview"), dict(manual, id="optional"),
                           dict(manual, id="deploy"), dict(manual, id="old", revision="old", status="running"),
                           *failed])
        path, = self.folder.glob("*-pending.json")
        self.assertEqual(set(evidence.load(path)["items"]), {"fast", "heavy"})
        self.decide(fast="external", heavy="external")
        result = self.outcome("quiet")
        self.assertEqual(result["waiting_checks"], [])
        self.assertEqual(result["unverified_checks"], [])
        self.env.effects.assert_writes_allowed()

    def test_only_confirmed_optional_execution_delays_failures(self):
        for status in ("queued", "running"):
            with self.subTest(status=status):
                job = dict(id="optional", revision=self.head, status=status, required=False,
                           service_status="pending", execution_proof=f"launch 11 {status}")
                self.start(checks=[self.ci, job])
                self.assertEqual(self.outcome("waiting")["waiting_checks"], ["optional"])
        self.start(checks=[self.ci, dict(job, status="passed", service_status="success")])
        self.decide(lint="external")
        self.assertFalse(self.outcome("quiet")["waiting"])
        self.env.effects.assert_writes_allowed()

    def test_unverified_pending_is_reported_without_hiding_known_failures(self):
        ambiguous = dict(id="unverified", revision=self.head, status="running", service_status="pending")
        self.start(checks=[self.ci, ambiguous, dict(ambiguous, id="other", status="unknown")])
        self.decide(lint="external")
        result = self.outcome("quiet")
        self.assertFalse(result["waiting"])
        self.assertEqual(result["unverified_checks"], ["unverified", "other"])
        self.env.effects.assert_writes_allowed()

    def test_wait_for_other_checks_but_assess_new_feedback_immediately(self):
        checks = [self.ci, dict(self.ci, id="unit", status="running")]
        ignored = [dict(self.thread, revision="stale"), dict(self.thread, actionable=False),
                   dict(self.draft, author="another")]
        self.start(ignored, checks)
        self.outcome("waiting")
        self.start([self.thread], checks)
        path, = self.folder.glob("*-pending.json")
        self.assertEqual(list(evidence.load(path)["items"]), ["thread"])
        self.decide(thread="ignore")
        self.outcome("waiting")
        self.start([self.thread])
        self.outcome("quiet")
        self.env.effects.assert_writes_allowed()

    def decide(self, **decisions):
        self.fix_ids = [key for key, value in decisions.items() if value == "fix"]
        rows = [dict(id=key, decision=value, reason="Verified from local reproduction", reply="See check A")
                for key, value in decisions.items()]
        self.put("decisions.json", dict(decisions=rows, scope=["page.py"], visual=False))
        self.reply("refine_assess")

    def test_busy_or_unbound_timer_pass_does_nothing(self):
        self.prepare()
        original = self.active
        owner = state.pr_owner(original, self.pr)
        self.prepare()
        self.assertIn("end: quiet", self.output)
        self.assertEqual(state.pr_owner(original, self.pr), owner)
        state.release_pr(original, self.pr, owner)
        self.prepare(chat="wrong", tick="a", timer_id="b")
        self.assertIn("end: quiet", self.output)
        self.assertFalse(state.pr_owner(self.active, self.pr))
        self.env.effects.assert_writes_allowed()

    def test_stop_and_closed_or_merged_pr_never_enter_work(self):
        for status in ("closed", "merged", "stop"):
            with self.subTest(status=status):
                self.pr = "P-" + status
                if status == "stop":
                    self.prepare(stop=True)
                else:
                    self.start(status=status)
                self.assertEqual(self.outcome("stopped")["timer"], "stopped")
        self.env.effects.assert_writes_allowed()

    def implement(self, *, change=True, result="passed"):
        self.assertIn("main/refine_implement", self.output)
        if change:
            (self.copy / "page.py").write_text("correct color and focus")
        report = self.put("implementation.md", "Run regression for both confirmed defects")
        version, = re.findall(r"requirements_id[^a-z0-9]+([0-9a-f]{64})", self.output)
        self.identity = dict(revision=self.head, requirements_id=version, scope=["page.py"],
                             diff_id=evidence.fingerprint(self.copy, ["page.py"]))
        check = dict(command="verify", result=result, diff_id=self.identity["diff_id"], time="now", proof=str(report))
        self.put("candidate.json", dict(self.identity, checks=[check], implementer="writer"))
        self.reply("refine_implement")

    def review(self, verdict="pass"):
        result = dict(self.identity, independent=True, reviewer="peer", coverage="page", verdict=verdict,
                      findings=[], risks=[], gaps=["focus"] if verdict == "incomplete" else [])
        self.put("assessment.json", result)
        self.reply("review_assess")
        self.put("reconciled.json", result)
        self.reply("review_discuss")

    def write(self, name, operation, *, fault=None):
        self.assertIn("main/" + name, self.output)
        self.assertIn("Side effects:", self.output)
        self.assertEqual(self.owner, state.pr_owner(self.active, self.pr))
        try:
            self.env.effects.write(operation, self.pr, self.head, self.owner, fault=fault)
        except TimeoutError:
            self.assertIn("still running:", self.env.run_flow(self.flow, self.folder))
        self.reply(name)

    def branch_delta(self, **changes):
        delta = dict(base=self.public_base, revision=self.head, complete=True, proof="service/full-diff",
                     files=[dict(path="page.py", added=2, deleted=1)])
        return dict(delta, **changes)

    def publication(self, **changes):
        report = dict(pr=self.pr, target=self.target, revision=self.head, base=self.public_base,
                      diff_id=self.identity["diff_id"], reviewer="independent", independent=True,
                      verdict="allow", architecture_changed=False, only_fixes=True,
                      coverage={"page.py": self.fix_ids}, reason="Direct correction of the verified regression")
        self.put("publication.json", dict(report, **changes))
        self.reply("refine_publication")

    def delivery(self, published_readback=True, push_rejected=False, delta=None, report=None,
                 publish_on_push=False, **overrides):
        pr = dict(id=self.pr, revision=self.head, draft=not self.published, private=not self.published,
                  human_published=self.published, reviewers=["peer"], assignees=[], title="Page", description="Manual")
        pr.update(overrides)
        obs = dict(self.identity, target=self.target, tip=self.head, safe=True, guarded=True,
                   secrets=False, grants=list(self.grants), pr=pr, publish_on_push=publish_on_push)
        self.put("observation.json", obs)
        self.reply("deliver_inspect")
        if overrides:
            return
        self.write("deliver_commit", "commit")
        self.put("observation.json", dict(obs, revision="new"))
        self.reply("deliver_read_commit")
        if publish_on_push is not False:
            return
        if push_rejected:
            self.reply("deliver_push")
            self.put("observation.json", dict(obs, revision="new"))
            self.reply("deliver_read_branch")
            return
        self.head = "new"
        self.write("deliver_push", "push", fault="after")
        obs.update(revision=self.head, tip=self.head)
        if self.published:
            obs["publication_delta"] = self.branch_delta(**(delta or {}))
        self.put("observation.json", obs)
        self.reply("deliver_read_branch")
        if self.published:
            self.publication(**(report or {}))
            if "main/deliver_publish" not in self.output:
                return
        self.write("deliver_publish" if self.published else "deliver_draft",
                   "pr_republish" if self.published else "pr_draft")
        if published_readback:
            pr["revision"] = self.head
        self.put("observation.json", obs)
        self.reply("deliver_read_pr")

    def inventory(self):
        self.put("inventory.json", dict(pr=self.pr, revision=self.head, open=True, complete=True,
                                        required=[dict(id="unit", available=True), dict(id="lint", available=True)],
                                        on_demand=[dict(id="visual", available=True), dict(id="device", available=False)]))
        self.reply("refine_inventory")

    def intent(self):
        path, = re.findall(r"^read intent.json: (.+)$", self.output, re.M)
        return evidence.load(path)

    def probe(self, operation, **overrides):
        self.assertIn("main/refine_probe", self.output)
        job = self.intent()
        self.assertEqual(job["operation"], operation)
        self.obs = dict(job, open=True, published=self.published, proof="service/1", outcome="absent",
                        granted=True, guarded=True, message=job.get("subject"), user="me", conditional=True,
                        fixed=True, open_thread=True, silent=True, private=True)
        self.obs.update(overrides)
        self.put("observation.json", self.obs)
        self.reply("refine_probe")

    def apply(self, fault=None, **overrides):
        self.write("refine_apply", self.obs["operation"], fault=fault)
        after = dict(self.obs, outcome="confirmed", started=True, draft_id="reply", deleted_version="v1",
                     resolved=True, proof="service/2")
        after.update(overrides)
        self.put("observation.json", after)
        self.reply("refine_readback")

    def prepare_public_fix(self, **options):
        self.start([self.thread], **options)
        self.decide(thread="fix")
        self.implement()
        self.review()

    def held_outcome(self):
        self.probe("resolve_thread", **LOCAL)
        self.apply()
        result = self.outcome("waiting")
        self.assertEqual([x.operation for x in self.env.effects.log], ["commit", "push", "resolve_thread"])
        return result

    def test_small_redesign_waits_for_exact_human_publication_without_retry(self):
        self.prepare_public_fix()
        self.delivery(report=dict(architecture_changed=True, reason="Ownership moved into a new service"))
        result = self.held_outcome()
        self.assertIn("new service", result["notify"][0])
        self.assertEqual(result["delivery"], "awaiting_publication")
        self.assertEqual(result["revision"], "new")
        self.assertFalse(evidence.load(result["files"]["publication-gate.json"])["allowed"])
        self.start([dict(self.thread, revision=self.head)], published_revision="base")
        self.assertFalse(self.outcome("waiting")["notify"])
        published = dict(pr=self.pr, target=self.target, revision=self.head, pr_republish="service/new")
        self.start(delivery=published)
        self.outcome("waiting")
        self.assertEqual([x.operation for x in self.env.effects.log], ["commit", "push", "resolve_thread"])
        self.start(delivery=dict(published, human_published=True))
        self.inventory()
        self.probe("checks")
        self.apply()
        self.probe("checks_on_demand")
        self.apply()
        self.outcome("updated")
        self.assertEqual([x.operation for x in self.env.effects.writes],
                         ["commit", "push", "resolve_thread", "checks", "checks_on_demand"])

    def test_limit_counts_deletions_since_last_publication_even_if_latest_push_is_small(self):
        self.prepare_public_fix(published_revision="previous-public")
        self.delivery(delta=dict(files=[dict(path="page.py", added=300, deleted=201)]))
        result = self.held_outcome()
        gate = evidence.load(result["files"]["publication-gate.json"])
        self.assertEqual((gate["base"], gate["lines"]), ("previous-public", 501))
        self.assertIn("501", result["notify"][0])

    def test_issue_plus_unrelated_cleanup_stays_unpublished(self):
        self.prepare_public_fix()
        self.delivery(report=dict(only_fixes=False, reason="Extra feature in the same file"))
        self.assertIn("Extra feature", self.held_outcome()["notify"][0])

    def test_incomplete_diff_cannot_publish(self):
        self.prepare_public_fix()
        self.delivery(delta=dict(complete=False))
        self.assertIn("Incomplete diff", self.held_outcome()["notify"][0])

    def test_publication_review_cannot_use_an_old_head(self):
        self.prepare_public_fix()
        self.delivery(report=dict(revision="old"))
        self.assertIn("exact publication diff", self.held_outcome()["notify"][0])

    def test_last_commit_cannot_replace_the_actual_public_base(self):
        self.prepare_public_fix(published_revision="previous-public")
        self.delivery(delta=dict(base="base"), report=dict(base="base"))
        self.assertIn("base", self.held_outcome()["notify"][0])

    def test_push_that_can_publish_is_blocked_before_the_network_write(self):
        self.prepare_public_fix()
        self.delivery(publish_on_push=True)
        self.outcome("blocked")
        self.assertEqual([x.operation for x in self.env.effects.log], ["commit"])

    def test_two_fixes_one_public_iteration_separate_checks_and_preserved_draft(self):
        self.start([self.thread, self.draft], [self.ci])
        self.decide(thread="fix", draft="fix", lint="external")
        self.implement()
        self.review()
        self.delivery(delta=dict(files=[dict(path="page.py", added=300, deleted=200)]))
        self.inventory()
        self.probe("checks")
        self.assertEqual(self.obs["checks"], ["unit", "lint"])
        self.apply()
        self.probe("checks_on_demand", **LOCAL)
        self.apply(started=False)
        self.probe("resolve_thread")
        self.apply()
        self.probe("delete_own_draft", message=dict(self.draft, text="changed", version="v2"))
        result = self.outcome("updated")
        self.assertEqual([e.operation for e in self.env.effects.writes],
                         ["commit", "push", "pr_republish", "checks", "checks_on_demand", "resolve_thread"])
        self.assertIn("device unavailable", result["notes"])
        self.assertTrue(result["waiting"])
        self.assertIn("draft preserved", " ".join(result["notes"]))
        self.assertEqual(result["delivery"], "republished")
        self.assertEqual(evidence.load(result["files"]["publication-gate.json"])["lines"], 500)
        self.assertEqual(result["revision"], "new")
        self.assertTrue(all(action["revision"] == "new" for action in result["actions"]))

    def test_private_before_first_publication_and_conditional_deletion(self):
        self.start([self.draft, self.thread], published=False, neuroreview=True)
        self.decide(draft="fix")
        self.probe("neuroreview")
        self.apply()
        self.implement()
        self.review()
        self.delivery()
        self.probe("delete_own_draft")
        self.apply()
        self.assertEqual(self.outcome("updated")["delivery"], "draft_confirmed")
        self.assertEqual([e.operation for e in self.env.effects.writes],
                         ["neuroreview", "commit", "push", "pr_draft", "delete_own_draft"])

    def test_pr_identity_and_review_gate(self):
        self.start([self.thread])
        self.decide(thread="fix")
        self.implement()
        self.review()
        self.delivery(id="other")
        self.outcome("blocked")
        self.start([self.thread])
        self.decide(thread="fix")
        (self.copy / "page.py").write_text("second correction")
        self.implement(change=False)
        self.review("incomplete")
        self.outcome("blocked")
        self.env.effects.assert_writes_allowed()

    def test_unjustified_feedback_stays_open_with_one_private_reply(self):
        self.start([self.thread])
        self.decide(thread="invalid")
        self.probe("review_draft")
        self.apply(fault="after", reply_to="thread", draft_version="r1", draft_author="me")
        self.outcome("answered")
        self.start([self.thread])
        self.outcome("quiet")
        self.assertEqual([e.operation for e in self.env.effects.writes], ["review_draft"])

    def test_answer_private_question_once_without_treating_the_reply_as_feedback(self):
        question = dict(self.draft, text="Can we do this through the existing API?")
        self.grants = {"review_draft"}
        self.start([question], published=False)
        self.decide(draft="answer")
        self.assertEqual(self.intent()["subject"], question)
        self.assertEqual(self.intent()["text"], question["text"] + "\n\n---\n\nSee check A")
        self.probe("review_draft", append_allowed=True, **LOCAL)
        answer = dict(question, text=self.obs["text"], version="a1")
        self.apply(draft_id=question["id"], draft_version="a1", message=answer)
        result = self.outcome("answered")
        self.assertEqual([action["outcome"] for action in result["actions"]], ["confirmed"])
        self.assertIn("See check A", result["notify"][0])
        self.start([answer], published=False)
        self.assertFalse(self.outcome("quiet")["notify"])
        self.assertEqual([event.operation for event in self.env.effects.writes], ["review_draft"])
        self.start([dict(answer, text="What if we add an option?", version="a2")], published=False)
        self.decide(draft="answer")
        self.probe("review_draft", append_allowed=False)
        self.assertIn("See check A", self.outcome("blocked")["notify"][0])
        self.assertEqual(len(self.env.effects.writes), 1)

    def test_question_does_not_wait_for_ci_and_never_uses_a_public_reply(self):
        self.start([dict(self.thread, text="Why not use the shared default?")],
                   [dict(self.ci, status="running")])
        self.decide(thread="answer")
        self.assertEqual(self.intent()["text"], "See check A")
        self.probe("review_draft")
        self.apply(draft_version="a1", reply_to="thread", draft_author="me")
        self.assertTrue(self.outcome("answered")["waiting"])
        self.start([dict(self.draft, id="reply", text="See check A", version="a1")])
        self.outcome("quiet")
        self.assertEqual([event.operation for event in self.env.effects.writes], ["review_draft"])

    def test_private_question_with_no_draft_grant_surfaces_the_text_only_once(self):
        self.grants.clear()
        question = dict(self.draft, text="Can this be simplified?")
        self.start([question], published=False)
        self.decide(draft="answer")
        self.assertIn("See check A", self.outcome("blocked")["notify"][0])
        self.start([question], published=False)
        self.assertFalse(self.outcome("quiet")["notify"])
        self.env.effects.assert_writes_allowed()

    def test_a_reply_under_another_parent_or_account_cannot_prove_an_answer(self):
        for index, change in enumerate((dict(reply_to="other"), dict(draft_author="peer"), dict(private=False))):
            with self.subTest(change=change):
                self.pr = f"answer-{index}"
                self.start([dict(self.thread, pr=self.pr, text="Why not use the shared default?")])
                self.decide(thread="answer")
                self.probe("review_draft")
                self.apply(**{"reply_to": "thread", "draft_author": "me", "draft_version": "v2", **change})
                self.assertEqual(self.outcome("blocked")["actions"][0]["outcome"], "unknown")

    def test_no_append_without_unchanged_private_question_and_permission(self):
        for index, change in enumerate((dict(message=self.draft), dict(append_allowed=False),
                                        dict(private=False), dict(silent=False), dict(user="another"))):
            with self.subTest(change=change):
                self.start([dict(self.draft, text="Why?", version=str(index))], published=False)
                self.decide(draft="answer")
                self.probe("review_draft", **{"append_allowed": True, **change})
                self.assertTrue(self.outcome("blocked")["notify"])
        self.env.effects.assert_writes_allowed()

    def test_uncertain_answer_is_reconciled_without_a_second_write_or_notification(self):
        question = dict(self.draft, text="Could we do this without a local style?")
        self.start([question], published=False)
        self.decide(draft="answer")
        self.probe("review_draft", append_allowed=True)
        answer = dict(question, text=self.obs["text"], version="a1")
        self.apply(fault="after", message=answer, draft_id="wrong", draft_version="a1")
        result = self.outcome("blocked")
        self.assertEqual(result["actions"][0]["outcome"], "unknown")
        self.assertIn("See check A", result["notify"][0])
        self.start([answer], published=False)
        self.probe("review_draft", outcome="confirmed", message=answer, draft_id="draft", draft_version="a1")
        self.assertFalse(self.outcome("quiet")["notify"])
        self.assertEqual(len(self.env.effects.writes), 1)

    def test_local_guard_reconciles_private_reply_and_check_without_repeating_either(self):
        self.start([self.thread], [self.ci])
        self.decide(thread="invalid", lint="transient")
        self.probe("review_draft", **LOCAL)
        self.apply(fault="after", outcome="unknown")
        self.probe("checks", **LOCAL)
        self.apply(fault="after", started=False)
        self.assertEqual([action["outcome"] for action in self.outcome("blocked")["actions"]], ["unknown"] * 2)
        self.grants.remove("review_draft")
        self.start([self.thread], [self.ci])
        self.probe("checks", **LOCAL, outcome="unknown")
        self.outcome("waiting")
        self.grants.add("review_draft")
        self.start([self.thread], [self.ci])
        for _ in range(2):
            self.probe(self.intent()["operation"], **LOCAL, outcome="confirmed", started=True,
                       draft_id="reply", reply_to="thread", draft_version="r1", draft_author="me")
        self.assertEqual([action["outcome"] for action in self.outcome("quiet")["actions"]], ["confirmed"] * 2)
        self.assertEqual([event.operation for event in self.env.effects.writes], ["review_draft", "checks"])

    def test_neuroreview_resolves_only_the_fixed_issue_after_a_confirmed_push(self):
        comment = dict(self.thread, kind="neuroreview", open_thread=True)
        finding = dict(comment, id="report-only", open_thread=False)
        self.start([comment, finding], published=False)
        self.decide(thread="fix", **{"report-only": "fix"})
        self.implement()
        self.review()
        self.delivery()
        self.probe("resolve_thread", **LOCAL)
        self.assertEqual(self.obs["item"], comment["id"])
        self.apply()
        self.assertEqual(self.outcome("updated")["actions"][0]["outcome"], "confirmed")
        self.start([dict(comment, revision=self.head)], published=False)
        self.outcome("quiet")
        self.assertEqual([x.operation for x in self.env.effects.writes],
                         ["commit", "push", "pr_draft", "resolve_thread"])

    def test_fixed_items_survive_missing_grants_and_resume_without_another_push(self):
        self.grants.difference_update({"delete_own_draft", "resolve_thread"})
        issue = dict(self.thread, kind="neuroreview", open_thread=True)
        self.start([issue, self.draft], published=False)
        self.decide(thread="fix", draft="fix")
        self.implement()
        self.review()
        self.delivery()
        self.assertEqual(len(self.outcome("updated")["notify"]), 2)
        self.grants.update({"delete_own_draft", "resolve_thread"})
        self.start(published=False)
        for _ in range(2):
            job = self.intent()
            if job["operation"] == "resolve_thread":
                self.probe("resolve_thread", **LOCAL)
                self.apply()
            else:
                self.assertEqual(job["subject"]["text"], self.draft["text"])
                self.probe("delete_own_draft", conditional=False, **LOCAL)
                self.apply(deleted_version=None, draft_absent=True, checked_version="v1", delete_ack="draft")
        self.assertEqual([a["outcome"] for a in self.outcome("updated")["actions"]], ["confirmed"] * 2)
        self.start(published=False)
        self.outcome("quiet")
        writes = [x.operation for x in self.env.effects.writes]
        self.assertEqual(writes[:3], ["commit", "push", "pr_draft"])
        self.assertCountEqual(writes[3:], ["resolve_thread", "delete_own_draft"])

    def test_a_missing_draft_without_a_delete_receipt_cannot_prove_deletion(self):
        self.start([self.draft], published=False)
        self.decide(draft="fix")
        self.implement()
        self.review()
        self.delivery()
        self.probe("delete_own_draft", conditional=False, **LOCAL)
        self.apply(fault="after", deleted_version=None, draft_absent=True, checked_version="v1")
        self.assertEqual(self.outcome("updated")["actions"][0]["outcome"], "unknown")
        self.start(published=False)
        self.probe("delete_own_draft", outcome="unknown", **LOCAL)
        self.outcome("quiet")
        self.assertEqual(sum(event.operation == "delete_own_draft" for event in self.env.effects.log), 1)

    def test_unresolved_or_disputed_feedback_gets_a_draft_and_no_resolution(self):
        comment = dict(self.thread, kind="neuroreview", open_thread=True)
        self.start([comment, self.draft], published=False)
        self.decide(thread="invalid", draft="uncertain")
        self.probe("review_draft", **LOCAL)
        self.apply(draft_author="me", reply_to="thread", draft_version="r1")
        self.probe("review_draft", append_allowed=True, **LOCAL)
        self.apply(draft_id="draft", draft_version="v2", message=dict(self.draft, text=self.obs["text"], version="v2"))
        self.outcome("answered")
        self.assertEqual([e.operation for e in self.env.effects.writes], ["review_draft", "review_draft"])

    def test_delete_by_id_uses_one_grant_and_verifies_original_and_absence(self):
        self.start([self.draft], published=False, neuroreview=True)
        self.decide(draft="fix")
        self.probe("neuroreview", **LOCAL)
        self.apply()
        self.implement()
        self.review()
        self.delivery()
        self.assertEqual(self.intent()["subject"]["text"], self.draft["text"])
        self.probe("delete_own_draft", conditional=False, **LOCAL)
        self.apply(deleted_version=None, draft_absent=True, checked_version="v1", delete_ack="draft")
        self.assertEqual(self.outcome("updated")["actions"][-1]["outcome"], "confirmed")
        self.assertEqual([event.operation for event in self.env.effects.writes],
                         ["neuroreview", "commit", "push", "pr_draft", "delete_own_draft"])

    def test_already_fixed_feedback_uses_existing_push_once(self):
        self.start([dict(self.thread, kind="neuroreview", open_thread=True)], published=False)
        self.decide(thread="fix")
        self.implement()
        self.review()
        self.delivery()
        self.probe("resolve_thread", **LOCAL)
        self.apply()
        self.outcome("updated")

        draft = dict(self.draft, revision=self.head)
        issue = dict(self.thread, id="automatic", kind="neuroreview", open_thread=True, revision=self.head)
        self.start([draft, issue], published=False)
        self.decide(draft="already_fixed", automatic="already_fixed")
        self.probe("delete_own_draft", conditional=False, **LOCAL)
        self.apply(deleted_version=None, draft_absent=True, checked_version="v1", delete_ack="draft")
        self.probe("resolve_thread", **LOCAL)
        self.apply()
        self.outcome("updated")
        self.start([draft, issue], published=False)
        self.outcome("quiet")
        self.assertEqual([e.operation for e in self.env.effects.writes],
                         ["commit", "push", "pr_draft", "resolve_thread", "delete_own_draft", "resolve_thread"])

    def test_already_fixed_needs_verified_push_and_deletion_guard(self):
        self.start([self.draft, dict(self.draft, id="other")], published=False)
        self.decide(draft="already_fixed", other="already_fixed")
        self.probe("delete_own_draft", conditional=False, **LOCAL)
        self.probe("delete_own_draft", conditional=False, guarded=False, local_guard={})
        notes = " ".join(self.outcome("quiet")["notes"])
        self.assertIn("fix unconfirmed", notes)
        self.assertIn("guard", notes)
        self.env.effects.assert_writes_allowed()

    def test_local_guard_needs_live_permission_proof_and_unchanged_private_target(self):
        for index, change in enumerate((dict(granted=False), dict(local_guard={}), dict(private=False),
                                        dict(silent=False), dict(message=self.thread))):
            with self.subTest(change=change):
                self.start([dict(self.thread, version=f"item-{index}")])
                self.decide(thread="invalid")
                self.probe("review_draft", **{**LOCAL, **change})
                self.assertTrue(self.outcome("blocked")["notes"])
        self.env.effects.assert_writes_allowed()

    def test_limit_survives_changed_signal_and_head_and_only_notifies_once(self):
        for limit in (3, 1):
            self.pr = f"P-{limit}"
            self.env.profile(refine={"attempts": limit})
            for index in range(limit + 1):
                self.head = f"revision-{index}"
                row = dict(self.thread, pr=self.pr, revision=self.head, version=f"v{index}", id=f"thread{index}")
                self.start([row])
                if index == limit:
                    self.assertFalse(self.outcome("quiet")["notify"])
                else:
                    self.decide(**{row["id"]: "fix"})
                    self.implement(change=False)
                    result = self.outcome("blocked")
                    self.assertEqual(len(result["notify"]), int(index + 1 == limit))
            db = self.env.connect()
            self.assertEqual(db.execute("SELECT failures,reason,notified FROM refine_attempts WHERE pr=?",
                                        (self.pr,)).fetchone(), (limit, "No change to deliver", 1))
        self.env.effects.assert_writes_allowed()

    def test_transient_once_even_if_the_check_id_changes_and_no_ci_comment(self):
        self.start(checks=[self.ci])
        self.decide(lint="transient")
        self.probe("checks")
        self.assertEqual(self.obs["checks"], ["lint"])
        self.apply()
        self.outcome("quiet")
        self.head = "replacementRevision"
        self.start(checks=[dict(self.ci, id="replacement", version="run-2", revision=self.head)])
        self.decide(replacement="transient")
        self.assertEqual(self.outcome("quiet")["actions"], [])
        self.assertEqual([e.operation for e in self.env.effects.writes], ["checks"])

    def test_unknown_launch_reconciles_without_repeating_the_request(self):
        self.start(checks=[self.ci])
        self.decide(lint="transient")
        self.probe("checks")
        self.apply(fault="after", started=False)
        self.assertEqual(self.outcome("waiting")["actions"][0]["outcome"], "unknown")
        self.start(checks=[self.ci])
        self.probe("checks", outcome="confirmed", started=True)
        self.assertEqual(self.outcome("quiet")["actions"][0]["outcome"], "confirmed")
        self.assertEqual(len(self.env.effects.writes), 1)

    def test_wrong_launch_revision_never_becomes_a_receipt(self):
        self.start(checks=[self.ci])
        self.decide(lint="transient")
        self.probe("checks")
        self.apply(revision="wrong")
        self.outcome("blocked")
        from refine.actions import action_key
        self.assertEqual(state.receipt(self.active, action_key(self.active, self.pr, self.obs))[0], "reconcile")
        self.start(checks=[self.ci])
        self.decide(lint="transient")
        self.probe("checks", outcome="confirmed", started=True)
        self.outcome("quiet")
        self.assertEqual(len(self.env.effects.writes), 1)

    def test_no_privilege_escalation_or_first_publication(self):
        self.grants.clear()
        self.start([self.thread])
        self.decide(thread="invalid")
        self.assertIn("See check A", " ".join(self.outcome("blocked")["notes"]))
        self.start([self.draft], published=False, neuroreview=True)
        self.decide(draft="fix")
        self.implement()
        self.review()
        self.outcome("blocked")
        self.env.effects.assert_writes_allowed()

    def test_grant_or_token_revocation_prevents_writes(self):
        self.start([self.thread])
        self.decide(thread="invalid")
        self.probe("review_draft", granted=False)
        self.assertIn("grant", " ".join(self.outcome("blocked")["notes"]))
        self.start([dict(self.thread, version="v2")])
        self.decide(thread="invalid")
        state.release_pr(self.active, self.pr, self.owner)
        self.probe("review_draft")
        self.outcome("blocked")
        self.env.effects.assert_writes_allowed()

    def test_original_profile_and_task_follow_the_pr(self):
        self.start(task="T", source="fixture")
        self.outcome("quiet")
        self.env.profile("second")
        self.start()
        self.assertEqual((self.args["profile"], self.args["task"], self.args["source"]), ("storefront", "T", "fixture"))
        self.outcome("quiet")
        for changed in (dict(profile="second"), dict(task="T2"), dict(source="other")):
            with self.assertRaises(ValueError):
                self.prepare(**changed)

    def test_inventory_interruption_preserves_follow_up_for_new_head(self):
        self.start([self.thread])
        self.decide(thread="fix")
        self.implement()
        self.review()
        self.delivery()
        self.put("inventory.json", dict(pr=self.pr, revision="stale", open=True, complete=False))
        self.reply("refine_inventory")
        self.outcome("blocked")
        self.start()
        self.inventory()
        self.probe("checks")
        self.apply()
        self.probe("checks_on_demand")
        self.apply()
        self.probe("resolve_thread")
        self.apply()
        self.outcome("updated")
        self.start()
        self.outcome("quiet")
        self.assertEqual([e.operation for e in self.env.effects.writes],
                         ["commit", "push", "pr_republish", "checks", "checks_on_demand", "resolve_thread"])

    def test_transient_retry_has_one_attempt_even_when_it_fails(self):
        self.start(checks=[self.ci])
        self.decide(lint="transient")
        self.probe("checks")
        self.apply(outcome="absent", started=False)
        self.assertEqual(len(self.outcome("waiting")["notify"]), 1)
        self.start(checks=[self.ci])
        self.assertFalse(self.outcome("quiet")["notify"])
        self.assertEqual(len(self.env.effects.writes), 1)

    def test_user_edit_during_delete_survives_and_is_assessed_again(self):
        self.start([self.draft], published=False)
        self.decide(draft="fix")
        self.implement()
        self.review()
        self.delivery()
        self.probe("delete_own_draft")
        changed = dict(self.draft, revision=self.head, version="v2", text="The title is still clipped")
        self.apply(outcome="absent", message=changed, deleted_version=None)
        result = self.outcome("updated")
        self.assertIn("draft preserved", " ".join(result["notes"]))
        self.start([changed], published=False)
        self.decide(draft="invalid")
        self.probe("review_draft", append_allowed=True)
        self.apply(draft_id=changed["id"], draft_version="v3", message=dict(changed, version="v3", text=self.obs["text"]))
        self.outcome("answered")
        self.assertEqual(sum(event.operation == "delete_own_draft" for event in self.env.effects.log), 1)

    def test_lost_publication_readback_requires_proof_for_the_exact_pr_and_revision(self):
        self.start([self.thread])
        self.decide(thread="fix")
        self.implement()
        self.review()
        self.delivery(published_readback=False)
        self.outcome("blocked")
        proof = dict(pr=self.pr, target=self.target, revision=self.head, pr_republish="service/published/new")
        self.start(delivery=dict(proof, revision="old"))
        self.outcome("blocked")
        self.start(delivery=proof)
        self.put("inventory.json", dict(pr=self.pr, revision=self.head, open=True, complete=True,
                                        required=[], on_demand=[]))
        self.reply("refine_inventory")
        self.probe("resolve_thread")
        self.apply()
        self.outcome("updated")
        self.assertEqual([e.operation for e in self.env.effects.writes],
                         ["commit", "push", "pr_republish", "resolve_thread"])

    def test_unknown_launch_survives_revoked_grants_and_recovers_by_readback(self):
        self.start(checks=[self.ci])
        self.decide(lint="transient")
        self.probe("checks")
        self.apply(fault="after", started=False)
        self.outcome("waiting")
        self.grants.remove("checks")
        self.start(checks=[self.ci])
        self.outcome("waiting")
        self.grants.add("checks")
        self.start(checks=[self.ci])
        self.probe("checks", granted=False)
        self.outcome("waiting")
        self.start(checks=[self.ci])
        self.probe("checks", started=True, outcome="confirmed")
        self.assertEqual(self.outcome("quiet")["actions"][0]["outcome"], "confirmed")
        self.assertEqual([e.operation for e in self.env.effects.writes], ["checks"])
        self.assertEqual(self.env.connect().execute("SELECT COUNT(*) FROM refine_pending").fetchone(), (0,))

    def test_absent_rejected_push_needs_stopped_attempt_and_current_head_before_new_work(self):
        self.start([self.thread])
        self.decide(thread="fix")
        self.implement()
        self.review()
        self.delivery(push_rejected=True)
        self.outcome("blocked")
        proof = dict(run=self.folder.name, pr=self.pr, target=self.target, revision="new", head=self.head,
                     push_absent="service/never-accepted", stopped="host/original-write-terminated")
        for changed in (dict(stopped=""), dict(head="elsewhere"), dict(revision="other"),
                        dict(run="another"), dict(push_absent="")):
            with self.subTest(changed=changed):
                self.start([self.draft], delivery=dict(proof, **changed))
                self.outcome("blocked")
        self.start([self.draft], delivery=proof)
        self.decide(draft="ignore")
        self.outcome("quiet")
        key = state.ActionKey(self.active.scope, self.pr, "push", "new", self.target)
        self.assertEqual(state.receipt(self.active, key), ("absent", proof["push_absent"]))
        self.start([self.thread])
        self.decide(thread="fix")
        (self.copy / "page.py").write_text("revised fix")
        self.implement(change=False)
        self.review("incomplete")
        self.outcome("blocked")
        self.assertEqual([e.operation for e in self.env.effects.writes], ["commit"])

    def test_lowering_limit_stops_previously_failed_problem_and_notifies_once(self):
        self.start([self.thread])
        self.decide(thread="fix")
        self.implement(change=False)
        self.assertFalse(self.outcome("blocked")["notify"])
        self.env.profile(refine={"attempts": 1})
        self.start([self.thread])
        notices = self.outcome("quiet")["notify"]
        self.assertEqual(len(notices), 1)
        self.assertIn("focus", notices[0])
        self.assertIn("No change to deliver", notices[0])
        self.start([self.thread])
        self.assertFalse(self.outcome("quiet")["notify"])
        self.assertEqual(self.env.connect().execute("SELECT failures,notified FROM refine_attempts").fetchone(), (1, 1))
