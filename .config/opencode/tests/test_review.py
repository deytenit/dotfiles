"""Review real local fingerprints with the engine and a private, offline host."""

import importlib.util
import json
import re
import sys
import unittest
from pathlib import Path

from support import sandbox


SKILLS = Path(__file__).resolve().parents[1] / "skills"
FLOW = SKILLS / "review/flow.py"
WITH_ENGINE = importlib.util.find_spec("agent_runbooks")
FINDING = dict(severity="blocking", location="limit.py:1", evidence="0 or 10 returns 10",
               impact="A zero limit still returns ten items", verify="Request zero and check the count")


@unittest.skipUnless(WITH_ENGINE, "Run with agent-runbooks==2.2.0")
class ReviewTest(unittest.TestCase):
    def setUp(self):
        manager = sandbox(grants={"review_draft"})
        self.env = manager.__enter__()
        self.addCleanup(manager.__exit__, None, None, None)
        sys.path.insert(0, str(SKILLS))
        self.addCleanup(sys.path.pop, 0)
        from implement import evidence

        self.run_dir = self.env.root / "run"
        self.run_dir.mkdir(mode=0o700)
        self.file = self.env.project / "limit.py"
        self.file.write_text("limit = count or 10\n")
        self.subject = dict(revision="v1", requirements_id="keep-zero", scope=["limit.py"],
                            diff_id=evidence.fingerprint(self.env.project, ["limit.py"]))
        self.remote = dict(self.subject, target="review-4")
        self.review = dict(self.subject, reviewer="checker", independent=True, verdict="changes",
                           findings=[FINDING], coverage="Limit fallback", risks=[], gaps=[])
        self.flow = self.env.home / "review.py"
        self.flow.symlink_to(FLOW)

    def start(self, **args):
        data = self.remote if args.get("external") else self.subject
        (self.run_dir / "evidence.json").write_text(json.dumps(dict(data, implementer="writer")))
        output = self.env.run_flow(self.flow, self.run_dir, "start", dict(repo=str(self.env.project), **args))
        self.assertIn(str(FLOW.parent / "prompts/common.md"), output)
        self.assertIn("review_assess", output)
        self.assertNotIn("review_discuss", output)
        return output

    def reply(self, output, name=None, data=None, **fields):
        if name:
            path, = re.findall(r"^write " + re.escape(name) + r": (.+)$", output, re.MULTILINE)
            Path(path).write_text(json.dumps(data))
        return self.env.run_flow(self.flow, self.run_dir, *self.env.reply_args(self.run_dir, output, **fields))

    def discuss(self, **args):
        output = self.reply(self.start(**args), "assessment.json", self.review)
        self.assertIn("review_discuss", output)
        self.assertIn("read assessment.json", output)
        return output

    def external(self, allow=True, **extra):
        output = self.discuss(external=True, allow_drafts=allow)
        output = self.reply(output, "reconciled.json", dict(self.review, **extra))
        self.assertIn("review_refresh", output)
        return self.reply(output, "remote.json", self.remote)

    def preflight(self, **extra):
        output = self.external()
        self.assertIn("review_prepare", output)
        self.draft = dict(self.remote, location=FINDING["location"], severity="blocking",
                          text="A zero limit currently returns ten items. Can we preserve zero here?",
                          private=True, silent=True)
        checks = dict(self.draft, granted=True, distinct=True, readback=True)
        return self.reply(output, "preflight.json", dict(checks, **extra))

    def test_internal_changes_return_to_implementation_without_writing(self):
        output = self.discuss(allow_drafts=True)
        output = self.reply(output, "reconciled.json", self.review)
        self.assertIn("end: changes", output)
        self.assertNotIn("launch step", output)
        report, = self.run_dir.glob("*-review.md")
        self.assertIn(FINDING["impact"], report.read_text())
        record, = self.run_dir.glob("*-review.json")
        self.assertEqual(json.loads(record.read_text())["findings"], [FINDING])
        self.env.effects.assert_writes_allowed()

    def test_focus_and_depth_are_visible_to_the_fresh_reviewer(self):
        output = self.start(focus="zero-count", deep=True)
        self.assertIn("zero-count", output)
        self.assertIn("deep", output)
        self.assertNotIn("read reconciled.json", output)
        self.assertNotIn("read review.json", output)

    def test_independent_pass(self):
        self.review.update(verdict="pass", findings=[])
        self.assertIn("end: pass", self.reply(self.discuss(), "reconciled.json", self.review))

    def test_incomplete_is_never_an_approval(self):
        self.review.update(verdict="incomplete", findings=[], gaps=["Unknown supported range"])
        self.assertIn("end: incomplete", self.reply(self.discuss(), "reconciled.json", self.review))

    def test_cannot_approve_with_gaps(self):
        self.review.update(verdict="pass", findings=[], gaps=["Unknown supported range"])
        self.assertIn("end: blocked", self.reply(self.start(), "assessment.json", self.review))

    def test_implementer_cannot_supply_the_independent_verdict(self):
        self.review["reviewer"] = "writer"
        self.assertIn("end: blocked", self.reply(self.start(), "assessment.json", self.review))

    def test_changed_diff_after_assessment(self):
        output = self.discuss()
        self.file.write_text("limit = count\n")
        self.assertIn("end: blocked", self.reply(output, "reconciled.json", self.review))
        self.assertFalse(list(self.run_dir.glob("*-review.json")))

    def test_discussion_cannot_silently_discard_blockers(self):
        output = self.discuss()
        passed = dict(self.review, verdict="pass", findings=[])
        self.assertIn("end: blocked", self.reply(output, "reconciled.json", passed))

    def test_independent_assessment_cannot_be_replaced_during_discussion(self):
        output = self.discuss()
        path, = self.run_dir.glob("*-assessment.json")
        path.write_text(json.dumps(dict(self.review, coverage="Something else")))
        self.assertIn("end: blocked", self.reply(output, "reconciled.json", self.review))

    def test_duplicate_is_reported_once_and_never_redrafted(self):
        output = self.external(duplicates=[0])
        self.assertIn("end: changes", output)
        self.assertNotIn("launch step", output)
        self.env.effects.assert_writes_allowed()

    def test_remote_without_grant_stays_in_chat(self):
        self.assertIn("end: changes", self.external(allow=False))
        self.env.effects.assert_writes_allowed()

    def test_stale_remote_cannot_be_reviewed(self):
        output = self.discuss(external=True, allow_drafts=True)
        output = self.reply(output, "reconciled.json", self.review)
        outcome = self.reply(output, "remote.json", dict(self.remote, revision="v2"))
        self.assertIn("end: blocked", outcome)
        self.assertFalse(list(self.run_dir.glob("*-review.json")))

    def test_nonprivate_channel_stays_in_chat(self):
        output = self.preflight(private=False)
        self.assertIn("end: changes", output)
        self.assertNotIn("review_draft", output)
        self.env.effects.assert_writes_allowed()

    def test_revocation_before_write_keeps_text_local(self):
        self.assertIn("end: changes", self.preflight(granted=False))
        self.env.effects.assert_writes_allowed()

    def readback(self, lost=False, **extra):
        output = self.preflight()
        self.assertIn("review_draft", output)
        self.assertIn("private", output)
        try:
            self.env.effects.write("review_draft", "review-4", "v1", "host", fault="after" if lost else None)
            outcome = "submitted"
        except TimeoutError:
            outcome = "unknown"
        output = self.reply(output, outcome=outcome)
        self.assertIn("review_readback", output)
        self.env.effects.read("readback", "review-4", "v1", "host")
        observed = dict(self.draft, id="d11", **extra)
        return self.reply(output, "observed.json", observed)

    def test_only_one_private_draft_even_on_lost_reply(self):
        self.assertIn("end: changes", self.readback(lost=True))
        self.assertEqual(len(self.env.effects.writes), 1)
        self.env.effects.assert_writes_allowed({"review_draft"})

    def test_readback_content_must_match(self):
        self.assertIn("end: blocked", self.readback(text="Manually edited"))

    def test_readback_visibility_must_match(self):
        self.assertIn("end: blocked", self.readback(private=False))

    def test_readback_revision_must_match(self):
        self.assertIn("end: blocked", self.readback(revision="v2"))
