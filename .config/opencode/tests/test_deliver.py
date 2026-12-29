"""Private host observations and dropped replies against the real runbook engine."""

import importlib.util
import json
import re
import sys
import unittest
from pathlib import Path

from support import sandbox


SKILLS = Path(__file__).resolve().parents[1] / "skills"
FLOW = SKILLS / "deliver/flow.py"
GRANTS = ("commit", "push", "pr_draft", "pr_republish")
LOCAL = dict(guarded=False, local_guard=dict(recheck=True, readback=True, proof="branch lookup"))
READBACK = dict(guarded=False, local_guard=dict(recheck=True, readback=True, proof="draft lookup"))


@unittest.skipUnless(importlib.util.find_spec("agent_runbooks"), "Run with agent-runbooks==2.2.0")
class DeliverTest(unittest.TestCase):
    def setUp(self):
        manager = sandbox(grants=GRANTS)
        self.env = manager.__enter__()
        self.addCleanup(manager.__exit__, None, None, None)
        sys.path.insert(0, str(SKILLS))
        self.addCleanup(sys.path.pop, 0)
        from implement import evidence

        self.project = self.env.project
        self.source = self.project / "filters.py"
        self.source.write_text("keep = True\n")
        self.proof = self.env.root / "check.log"
        self.proof.write_text("passed\n")
        scope = ["filters.py"]
        self.identity = dict(revision="base", requirements_id="spec", scope=scope,
                             diff_id=evidence.fingerprint(self.project, scope))
        check = dict(command="check", result="passed", diff_id=self.identity["diff_id"],
                     time="2026-03-01T10:00:00Z", proof=str(self.proof))
        self.evidence = dict(self.identity, implementer="writer", checks=[check])
        self.review = dict(self.identity, reviewer="peer", independent=True, verdict="pass",
                           findings=[], risks=[], gaps=[], coverage="filters")
        self.args = dict(repo=str(self.project), target="origin/feature", expected_tip="base",
                         commit=True, push=True, pr_draft=True)
        self.snapshot = dict(self.identity, target=self.args["target"], tip="base", safe=True, guarded=True,
                             secrets=False, grants=list(GRANTS), pr=None, title="Restore filters")
        self.draft = dict(id="PR-1", revision="new", draft=True, private=True, reviewers=[], assignees=[],
                          title="Restore filters", description="", human_published=False)
        self.flow = self.env.home / "installed"
        self.flow.symlink_to(FLOW.parent, target_is_directory=True)
        self.flow /= "flow.py"
        self.counter = 0

    def start(self, *, files=True, **options):
        self.counter += 1
        self.run_dir = self.env.root / f"run-{self.counter}"
        self.run_dir.mkdir()
        if files:
            for name, value in (("evidence", self.evidence), ("review", self.review)):
                (self.run_dir / f"{name}.json").write_text(json.dumps(value))
        self.output = self.env.run_flow(self.flow, self.run_dir, "start", {**self.args, **options})

    def read(self, step, **changes):
        self.assertIn(f"/deliver_{step}`", self.output)
        self.assertNotIn("Side effects:", self.output)
        path, = re.findall(r"^write observation.json: (.+)$", self.output, re.MULTILINE)
        Path(path).write_text(json.dumps({**self.snapshot, **changes}))
        self.env.effects.read(step, self.snapshot["target"], self.snapshot["revision"], "host")
        self.output = self.env.run_flow(self.flow, self.run_dir, *self.env.reply_args(self.run_dir, self.output))

    def effect(self, step, *, drop=False):
        self.assertIn(f"/deliver_{step}`", self.output)
        self.assertIn("Side effects:", self.output)
        reply = self.env.reply_args(self.run_dir, self.output)
        op = dict(draft="pr_draft", publish="pr_republish").get(step, step)
        args = (op, self.snapshot["target"], self.snapshot["revision"], "host")
        if drop:
            with self.assertRaises(TimeoutError):
                self.env.effects.write(*args, fault="after")
            resumed = self.env.run_flow(self.flow, self.run_dir)
            self.assertIn("still running:", resumed)
            self.assertNotIn("launch step", resumed)
        else:
            self.env.effects.write(*args)
        self.output = self.env.run_flow(self.flow, self.run_dir, *reply)

    def finish(self, outcome):
        self.assertIn(f"end: {outcome}", self.output)
        self.assertNotIn("launch step", self.output)
        result, = self.run_dir.glob("*-delivery.json")
        data = json.loads(result.read_text())
        self.assertEqual(set(data), {"outcome", "revision", "pr", "reason"})
        self.assertTrue(all(isinstance(value, str) for value in data.values()))
        self.assertEqual(data["outcome"], outcome)
        return data

    def test_default_draft_never_silently_saves_or_expands_grants(self):
        for option in ("commit", "push", "pr_draft"):
            with self.subTest(missing=option):
                self.start(**{option: False})
                self.assertIn(option, self.finish("blocked")["reason"])
        self.env.effects.assert_writes_allowed()

    def test_save_without_proof_keeps_incomplete_work_local(self):
        self.start(files=False, mode="save", commit=False, push=False, pr_draft=False)
        self.assertIn("incomplete", self.finish("saved")["reason"].lower())
        self.assertEqual(self.source.read_text(), "keep = True\n")
        self.env.effects.assert_writes_allowed()

    def test_stale_or_unsafe_push(self):
        for changed in (dict(tip="other"), dict(guarded=False), dict(safe=False), dict(secrets=True),
                        dict(scope=["unrelated"]), dict(target="other"), dict(revision="other"),
                        dict(grants=["commit", "push"]), dict(title="🤖 Restore filters")):
            with self.subTest(changed=changed):
                self.start()
                self.read("inspect", **changed)
                self.finish("blocked")
        self.env.effects.assert_writes_allowed()

    def test_insufficient_evidence_never_starts_delivery(self):
        self.review["verdict"] = "incomplete"
        self.start()
        self.assertIn("review", self.finish("blocked")["reason"].lower())
        self.review["verdict"] = "pass"
        self.proof.write_text("")
        self.start()
        self.assertIn("implement", self.finish("blocked")["reason"].lower())

    def test_missing_check_identity_or_author_never_starts_delivery(self):
        for record, field in ((self.evidence["checks"][0], "diff_id"), (self.evidence, "implementer")):
            with self.subTest(missing=field):
                value = record.pop(field)
                try:
                    self.start()
                    self.assertIn("implement", self.finish("blocked")["reason"].lower())
                finally:
                    record[field] = value
        self.assertEqual(self.env.effects.log, [])

    def test_author_cannot_supply_the_passing_review(self):
        self.review["reviewer"] = self.evidence["implementer"]
        self.start()
        self.assertIn("review", self.finish("blocked")["reason"].lower())
        self.assertEqual(self.env.effects.log, [])

    def test_check_gaps_block_push_and_mark_local_save_incomplete(self):
        self.evidence["gaps"] = ["visual comparison missing"]
        self.start(mode="push")
        self.assertIn("implement", self.finish("blocked")["reason"].lower())
        self.start(mode="save")
        self.assertIn("incomplete", self.finish("saved")["reason"].lower())
        self.env.effects.assert_writes_allowed()

    def test_no_push_after_commit_drift_or_withdrawal(self):
        for changed in (dict(tip="moved"), dict(guarded=False), LOCAL, dict(grants=["commit"]),
                        dict(diff_id="unproven"), dict(revision="base")):
            with self.subTest(changed=changed):
                self.start()
                self.read("inspect")
                self.effect("commit")
                self.read("read_commit", **{"revision": "new", **changed})
                self.finish("blocked")
        self.env.effects.assert_writes_allowed({"commit"})

    def test_change_during_inspection_invalidates_proof(self):
        self.start()
        self.source.write_text("changed")
        self.read("inspect")
        self.finish("blocked")
        self.env.effects.assert_writes_allowed()

    def through_push(self, **args):
        self.start(**args)
        self.read("inspect")
        self.effect("commit")
        self.snapshot.update(revision="new")
        self.read("read_commit")
        self.effect("push")
        self.snapshot.update(tip="new")

    def test_push_only_confirms_the_branch(self):
        self.through_push(mode="push", pr_draft=False)
        self.read("read_branch")
        result = self.finish("pushed")
        self.assertEqual((result["revision"], result["pr"]), ("new", ""))
        self.env.effects.assert_writes_allowed({"commit", "push"})

    def committed_tree(self):
        for item in (self.evidence, self.review, self.snapshot):
            item["revision"] = "new"
        self.snapshot["grants"] = ["push", "pr_draft"]
        return dict(self.identity, revision="new", clean=True, ahead=True)

    def test_committed_tree_without_commit_grant_goes_directly_to_push(self):
        tree = self.committed_tree()
        self.start(commit=False)
        self.read("inspect", committed_tree=tree)
        self.effect("push")
        self.snapshot.update(tip="new")
        self.read("read_branch")
        self.effect("draft")
        self.read("read_pr", pr=self.draft)
        self.assertEqual(self.finish("draft_confirmed")["revision"], "new")
        self.env.effects.assert_writes_allowed({"push", "pr_draft"})

    def test_committed_tree_never_causes_an_empty_commit_even_with_grant(self):
        tree = self.committed_tree()
        self.start(mode="push", pr_draft=False)
        self.read("inspect", committed_tree=tree, grants=["commit", "push"])
        self.effect("push")
        self.read("read_branch", tip="new")
        self.finish("pushed")
        self.env.effects.assert_writes_allowed({"push"})

    def test_committed_tree_requires_exact_clean_history(self):
        tree = self.committed_tree()
        for change in (dict(revision="other"), dict(diff_id="unproven"), dict(scope=["unrelated"]),
                       dict(clean=False), dict(ahead=False)):
            with self.subTest(change=change):
                self.start()
                self.read("inspect", committed_tree={**tree, **change}, grants=list(GRANTS))
                self.finish("blocked")
        self.env.effects.assert_writes_allowed()

    def test_committed_tree_cannot_expand_permissions(self):
        tree = self.committed_tree()
        self.start(commit=False)
        self.read("inspect", grants=list(GRANTS))
        self.assertIn("commit", self.finish("blocked")["reason"])
        for grant in ("push", "pr_draft"):
            with self.subTest(grant=grant):
                self.start(commit=False, **{grant: False})
                self.assertIn(grant, self.finish("blocked")["reason"])
                self.start(commit=False)
                self.read("inspect", committed_tree=tree, grants=[g for g in GRANTS if g != grant])
                self.finish("blocked")
        self.env.effects.assert_writes_allowed()

    def test_mismatched_branch_never_requests_draft(self):
        self.through_push()
        self.read("read_branch", tip="other")
        self.finish("unknown")
        self.env.effects.assert_writes_allowed({"commit", "push"})

    def test_lost_draft_reply(self):
        self.through_push()
        self.read("read_branch")
        self.effect("draft", drop=True)
        self.read("read_pr", pr=self.draft)
        result = self.finish("draft_confirmed")
        self.assertEqual((result["revision"], result["pr"]), ("new", "PR-1"))
        self.assertEqual([operation.operation for operation in self.env.effects.writes],
                         ["commit", "push", "pr_draft"])
        self.assertNotIn("launch step", self.env.run_flow(self.flow, self.run_dir))

    def test_local_creation_reserves_the_destination_before_a_lost_reply(self):
        self.through_push()
        self.read("read_branch", **LOCAL)
        first = self.run_dir, self.output
        self.snapshot.update(tip="base", revision="base")
        self.start()
        self.read("inspect")
        self.assertIn("reconcile", self.finish("blocked")["reason"].lower())
        self.run_dir, self.output = first
        self.snapshot.update(tip="new", revision="new")
        self.effect("draft", drop=True)
        self.read("read_pr", pr=self.draft, **READBACK)
        self.assertEqual(self.finish("draft_confirmed")["pr"], "PR-1")
        self.assertEqual([event.operation for event in self.env.effects.log],
                         ["inspect", "commit", "read_commit", "push", "read_branch",
                          "inspect", "pr_draft", "read_pr"])

    def test_interrupted_local_gates_replay_without_repeating_creation(self):
        self.flow = self.env.home / "interrupted.py"
        self.flow.write_text(f"""
import os
import sys
from pathlib import Path
sys.path.insert(0, {str(SKILLS)!r})
from deliver import flow

save = flow.evidence.save
def interrupt_gate(path, value):
    phase = value.get("phase")
    if phase in ("push", "draft"):
        marker = Path(path).parent / (phase + ".interrupted")
        if not marker.exists():
            marker.touch()
            os._exit(0)
    save(path, value)

flow.evidence.save = interrupt_gate
raise SystemExit(flow.evidence.run(flow.rb))
""")
        self.through_push()
        self.read("read_branch", **LOCAL)
        self.assertTrue((self.run_dir / "push.interrupted").exists())
        self.output = self.env.run_flow(self.flow, self.run_dir)
        self.effect("draft", drop=True)
        self.read("read_pr", pr=self.draft, **READBACK)
        self.assertTrue((self.run_dir / "draft.interrupted").exists())
        self.output = self.env.run_flow(self.flow, self.run_dir)
        self.assertEqual(self.finish("draft_confirmed")["pr"], "PR-1")
        self.assertEqual([event.operation for event in self.env.effects.writes], ["commit", "push", "pr_draft"])

    def test_prior_creation_does_not_block_branch_only_delivery_after_closure(self):
        self.through_push()
        self.read("read_branch", **LOCAL)
        self.effect("draft")
        self.read("read_pr", pr=self.draft, **READBACK)
        self.finish("draft_confirmed")
        self.snapshot.update(tip="base", revision="base")
        self.through_push(mode="push", pr_draft=False)
        self.read("read_branch")
        self.finish("pushed")

    def test_local_creation_requires_complete_current_proof(self):
        for change in (dict(recheck=False), dict(readback=1), dict(proof=" ")):
            with self.subTest(change=change):
                self.snapshot.update(tip="base", revision="base")
                self.through_push()
                self.read("read_branch", guarded=False, local_guard={**LOCAL["local_guard"], **change})
                self.finish("unknown")
        self.env.effects.assert_writes_allowed({"commit", "push"})

    def test_local_creation_cannot_replace_conditional_updates(self):
        for mode in ("draft", "publish"):
            with self.subTest(mode=mode):
                prior = dict(self.draft, revision="base", description="Manual", human_published=mode == "publish")
                self.snapshot.update(pr=prior, tip="base", revision="base")
                self.through_push(mode=mode, pr_republish=True)
                self.read("read_branch", **LOCAL)
                self.finish("unknown")
        self.env.effects.assert_writes_allowed({"commit", "push"})

    def test_ambiguous_local_creation_blocks_even_a_new_run(self):
        for index, read in enumerate((LOCAL, dict(**READBACK, tip="other"), dict(**READBACK, safe=False),
                                      dict(**READBACK, pr=None))):
            with self.subTest(read=read):
                target = f"origin/feature-{index}"
                self.snapshot.update(tip="base", revision="base", target=target)
                self.through_push(target=target)
                self.read("read_branch", **LOCAL)
                self.effect("draft")
                self.read("read_pr", **{"pr": self.draft, **read})
                self.finish("unknown")
                self.snapshot.update(tip="base", revision="base")
                self.start(target=target)
                self.read("inspect")
                self.assertIn("reconcile", self.finish("blocked")["reason"].lower())

    def test_unproved_draft_is_unknown(self):
        for change in (dict(draft=False), dict(private=False), dict(reviewers=["peer"]),
                       dict(description="auto"), dict(revision="other"), dict(assignees=["self"])):
            with self.subTest(change=change):
                target = f"origin/feature-{self.counter}"
                self.snapshot.update(tip="base", revision="base", target=target)
                self.through_push(target=target)
                self.read("read_branch")
                self.effect("draft")
                self.read("read_pr", pr={**self.draft, **change})
                self.finish("unknown")

    def test_missing_readback_does_not_reuse_prior_snapshot(self):
        self.through_push()
        self.read("read_branch")
        self.effect("draft")
        self.output = self.env.run_flow(self.flow, self.run_dir, *self.env.reply_args(self.run_dir, self.output))
        self.finish("unknown")

    def test_existing_draft_keeps_human_metadata(self):
        previous = dict(self.draft, revision="base", title="Edited", description="Manual text", reviewers=["peer"])
        self.snapshot.update(pr=previous)
        self.through_push()
        self.read("read_branch")
        self.effect("draft")
        self.read("read_pr", pr=dict(previous, revision="new"))
        self.assertEqual(self.finish("draft_confirmed")["pr"], "PR-1")

    def test_first_publication_is_unavailable_even_with_grant(self):
        self.start(mode="publish", pr_republish=True)
        self.read("inspect", pr=dict(self.draft, revision="base"))
        self.finish("blocked")
        self.env.effects.assert_writes_allowed()

    def test_republish_is_bound_to_the_same_human_published_pr(self):
        previous = dict(self.draft, revision="base", human_published=True, draft=False, private=False)
        self.snapshot.update(pr=previous)
        self.through_push(mode="publish", pr_draft=False, pr_republish=True)
        self.read("read_branch")
        self.effect("publish")
        self.read("read_pr", pr=dict(previous, revision="new"))
        self.assertEqual(self.finish("republished")["pr"], "PR-1")
        self.env.effects.assert_writes_allowed({"commit", "push", "pr_republish"})

    def test_existing_pr_must_match_expected_tip_before_writing(self):
        self.start()
        self.read("inspect", pr=dict(self.draft, revision="unrelated"))
        self.finish("blocked")
        self.env.effects.assert_writes_allowed()

    def test_existing_pr_edits_block_push_and_changed_metadata_blocks_confirmation(self):
        self.snapshot.update(pr=dict(self.draft, revision="base"))
        self.start()
        self.read("inspect")
        self.effect("commit")
        self.read("read_commit", revision="new", pr=dict(self.snapshot["pr"], description="edited"))
        self.finish("blocked")
        self.env.effects.assert_writes_allowed({"commit"})
        self.through_push()
        self.read("read_branch")
        self.effect("draft")
        self.read("read_pr", pr=dict(self.draft, id="PR-2"))
        self.finish("unknown")

    def test_existing_draft_already_advanced_by_push_is_reused(self):
        self.snapshot.update(pr=dict(self.draft, revision="base"))
        self.through_push()
        self.read("read_branch", pr=self.draft)
        self.finish("draft_confirmed")
        self.env.effects.assert_writes_allowed({"commit", "push"})

    def test_changed_proof_is_rejected_even_when_nonempty(self):
        self.start()
        self.proof.write_text("different results")
        self.read("inspect")
        self.finish("blocked")
        self.env.effects.assert_writes_allowed()
