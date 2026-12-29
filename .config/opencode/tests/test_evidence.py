import sys
import unittest
from pathlib import Path

from support import sandbox

SKILLS = Path(__file__).resolve().parents[1] / "skills"
sys.path.insert(0, str(SKILLS))
from implement import evidence


class EvidenceTest(unittest.TestCase):
    def setUp(self):
        manager = sandbox()
        self.env = manager.__enter__()
        self.addCleanup(manager.__exit__, None, None, None)
        self.repo = self.env.project
        self.one = self.repo / "one"
        self.one.write_text("before")
        self.proof = self.env.root / "check.log"
        self.proof.write_text("OK")
        scope = ["one", "two"]
        self.target = dict(revision="R", requirements_id="Q", scope=scope,
                           diff_id=evidence.fingerprint(self.repo, scope))
        self.check = dict(command="verify", result="passed", time="now", proof=str(self.proof),
                          diff_id=self.target["diff_id"])

    def test_creation_content_modes_and_deletion_invalidate_checks(self):
        item = dict(self.target, implementer="writer", checks=[self.check])
        self.assertEqual(evidence.validate_checks(self.repo, item), self.target)
        two = self.repo / "two"
        two.touch()
        with self.assertRaises(ValueError):
            evidence.current(self.repo, item)
        two.unlink()
        self.one.chmod(0o755)
        with self.assertRaises(ValueError):
            evidence.current(self.repo, item)
        self.one.chmod(0o644)
        self.one.write_text("after")
        with self.assertRaises(ValueError):
            evidence.current(self.repo, item)
        self.one.unlink()
        with self.assertRaises(ValueError):
            evidence.current(self.repo, item)

    def test_unknown_or_redirected_scope(self):
        (self.repo / "alias").symlink_to(self.env.root)
        for scope in ([], ["one", "one"], ["../check.log"], ["alias/check.log"],
                      ["one/../two"], [str(self.proof)], ["."], [None]):
            with self.subTest(scope=scope), self.assertRaises(ValueError):
                evidence.fingerprint(self.repo, scope)

    def test_missing_or_failed_proof(self):
        for checks in ([], [{}], [dict(self.check, result="failed")], [dict(self.check, proof="check.log")]):
            with self.subTest(checks=checks), self.assertRaises(ValueError):
                evidence.validate_checks(self.repo, dict(self.target, implementer="writer", checks=checks))
        self.proof.write_text("")
        with self.assertRaises(ValueError):
            evidence.validate_checks(self.repo, dict(self.target, implementer="writer", checks=[self.check]))

    def test_review_binds_all_inputs(self):
        good = dict(self.target, reviewer="independent", independent=True, verdict="pass", findings=[],
                    coverage="verified complete", risks=[], gaps=[])
        self.assertEqual(evidence.validate_review(good, self.target), "pass")
        for change in (dict(revision="other"), dict(diff_id="old"), dict(requirements_id="other"),
                       dict(scope=["two"]), dict(independent=1), dict(gaps=["not checked"]),
                       dict(verdict="changes"), dict(findings=[{}])):
            with self.subTest(change=change), self.assertRaises(ValueError):
                evidence.validate_review(dict(good, **change), self.target)

    def test_private_artifacts_are_immutable(self):
        path = self.env.root / "result.json"
        evidence.save(path, self.target)
        evidence.save(path, self.target)
        with self.assertRaises(ValueError):
            evidence.save(path, {})
        linked = self.env.root / "shadow"
        linked.symlink_to(path)
        with self.assertRaises(ValueError):
            evidence.write(linked, "overwrite")
        with self.assertRaises(ValueError):
            evidence.load(linked)
        self.assertEqual(evidence.load(path), self.target)

    def test_incomplete_coverage_cannot_be_delivered(self):
        for gaps in (["visual comparison missing"], "unknown", None):
            with self.subTest(gaps=gaps), self.assertRaises(ValueError):
                evidence.validate_checks(self.repo, dict(self.target, implementer="writer", checks=[self.check], gaps=gaps))
