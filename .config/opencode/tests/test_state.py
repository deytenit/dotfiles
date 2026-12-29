import sys
import unittest
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from dataclasses import replace
from pathlib import Path
from threading import Barrier
from unittest.mock import patch

from support import sandbox


SHARED = Path(__file__).resolve().parents[1] / "skills" / "_shared"
sys.path.insert(0, str(SHARED))
import state  # noqa: E402


class PolicyTest(unittest.TestCase):
    def test_write_guard_requires_native_protection_or_explicit_local_evidence(self):
        complete = dict(recheck=True, readback=True, proof="fresh target lookup")
        self.assertTrue(state.write_guard(dict(guarded=True)))
        self.assertTrue(state.write_guard(dict(guarded=False, local_guard=complete)))
        self.assertFalse(state.write_guard(dict(local_guard=complete)))
        for item in (None, {}, "yes", dict(complete, recheck=1), dict(complete, readback=False),
                     dict(complete, proof=" "), dict(complete, proof=True)):
            with self.subTest(local_guard=item):
                self.assertFalse(state.write_guard(dict(guarded=False, local_guard=item)))

    def test_artifacts_belong_to_tasks_and_runs(self):
        policy = (SHARED / "artifact-policy.md").read_text(encoding="utf-8")
        for path in (
            "~/.agents/artifacts/<profile>/<task>/summary.md",
            "runs/<unique-run>/",
            "~/.agents/artifacts/<profile>/dispatch/",
            "~/.agents/artifacts/local/<project>/<task>/",
        ):
            self.assertIn(path, policy)


class StateTest(unittest.TestCase):
    def setUp(self):
        manager = sandbox(grants={"checks"})
        self.env = manager.__enter__()
        self.addCleanup(manager.__exit__, None, None, None)
        self.ctx = state.Context(
            "storefront", str(self.env.project), "TEST-123", "scan-1", "dispatch", self.env.project,
            source="storefront", grants=frozenset({"checks"}), grant_source="request",
        )
        self.run = state.open_run(self.ctx)

    def test_runs_and_scan_are_exclusive_and_private(self):
        root = self.env.home / ".agents/artifacts/storefront"
        self.assertEqual(root / "TEST-123/runs/scan-1", self.run)
        self.assertEqual(self.run, state.resume_run(self.ctx))
        with self.assertRaises(FileExistsError):
            state.open_run(self.ctx)
        scan = state.open_dispatch("storefront", "scan-1")
        self.assertEqual(root / "dispatch/scan-1", scan)
        with self.assertRaises(FileExistsError):
            state.open_dispatch("storefront", "scan-1")
        with self.assertRaises(FileNotFoundError):
            state.resume_run(replace(self.ctx, run="other"))
        self.assertNotEqual(state.new_run_id(), state.new_run_id())
        for path in (root, self.run, scan, self.env.database):
            self.assertEqual(0, path.stat().st_mode & 0o077)
        with closing(state.connect("storefront", home=self.env.home)) as db:
            self.assertFalse(db.in_transaction)
            self.assertEqual(str(self.env.database), db.execute("PRAGMA database_list").fetchone()[2])

    def test_source_and_workspace_must_match(self):
        other = self.env.root / "other"
        other.mkdir()
        with self.assertRaises(ValueError):
            state.resume_run(replace(self.ctx, workspace=other))
        with self.assertRaises(ValueError):
            state.task_dir(replace(self.ctx, source="other"))
        for conflict in ({"source": "other"}, {"task": "test-123"}, {"project": str(other)}):
            with self.subTest(conflict=conflict), self.assertRaises(ValueError):
                state.open_run(replace(self.ctx, run="other", **conflict))

    def test_local_identity_survives_branch_change_without_crossing_projects(self):
        task = state.new_local_task("Fix nested menu")
        self.assertTrue(task.startswith("fix-nested-menu-"))
        self.assertNotEqual(task, state.new_local_task("Fix nested menu"))
        local = replace(self.ctx, profile=None, task=task, source="manual", origin="manual")
        first = state.open_run(local)
        self.assertTrue(first.is_relative_to(self.env.home / ".agents/artifacts/local"))
        alias = self.env.root / "branch-b"
        alias.symlink_to(self.env.project)
        second = state.open_run(replace(local, project=str(alias), run="later"))
        self.assertEqual(first.parent, second.parent)
        other = self.env.root / "other/project"
        other.mkdir(parents=True)
        self.assertNotEqual(first, state.open_run(replace(local, project=str(other))))
        self.assertTrue((self.env.home / ".agents/state/local.sqlite").is_file())

    def test_paths_reject_escapes_and_reserved_names(self):
        for field in ("profile", "task", "run"):
            for value in ("..", "/tmp", "a/b", "a\\b", ""):
                with self.subTest(field=field, value=value), self.assertRaises(ValueError):
                    state.open_run(replace(self.ctx, **{field: value}))
        for profile in ("local", "LOCAL", "dispatch"):
            with self.assertRaises(ValueError):
                state.connect(profile)
        with self.assertRaises(ValueError):
            state.open_run(replace(self.ctx, task="Dispatch"))

    def test_rejects_redirected_directories_files_and_sqlite_sidecars(self):
        outside = self.env.root / "outside"
        outside.mkdir()
        root = self.run.parents[2]
        (root / "redirect").symlink_to(outside)
        with self.assertRaises(ValueError):
            state.open_run(replace(self.ctx, task="redirect"))
        (self.run.parents[1] / "summary.md").symlink_to(outside / "text")
        with self.assertRaises(ValueError):
            state.record_summary(self.ctx, "", "Goal")
        for profile, suffix in (("other", ""), ("third", "-journal"), ("fourth", "-wal")):
            path = self.env.database.parent / f"{profile}.sqlite{suffix}"
            path.symlink_to(outside / "db")
            with self.assertRaises(ValueError):
                state.connect(profile)
        self.assertEqual([], list(outside.iterdir()))

    def test_conflict_requires_reread_and_old_writer_cannot_resume_writes(self):
        self.assertEqual(("", ""), state.read_summary(self.ctx))
        version = state.record_summary(self.ctx, "", "Goal")
        second = replace(self.ctx, run="scan-2")
        state.open_run(second)
        with self.assertRaises(state.Conflict):
            state.record_summary(second, "", "Stale")
        self.assertEqual((version, "Goal"), state.read_summary(second))
        current = state.record_summary(second, version, "Decision")
        with self.assertRaises(state.Conflict):
            state.record_summary(self.ctx, current, "Stale owner")
        self.assertEqual((current, "Decision"), state.read_summary(self.ctx))
        summary = self.run.parents[1] / "summary.md"
        self.assertEqual(0, summary.stat().st_mode & 0o077)
        summary.write_text("Edited by hand")
        with self.assertRaises(state.Conflict):
            state.record_summary(second, current, "Overwrite")
        self.assertEqual("Edited by hand", summary.read_text())

    def test_recover_card_after_interruption_before_atomic_replace(self):
        version = state.record_summary(self.ctx, "", "First")
        with patch("state.os.replace", side_effect=OSError("interruption")), self.assertRaises(OSError):
            state.record_summary(self.ctx, version, "Second")
        self.assertEqual("Second", state.read_summary(self.ctx)[1])
        self.assertEqual("Second", (state.task_dir(self.ctx) / "summary.md").read_text())

    def test_check_bound_to_task_workspace_revision_and_pr(self):
        state.record_check(self.ctx, "revision-1", "pr-1", "checks/report")
        self.assertEqual("checks/report", state.check_proof(self.ctx, "revision-1", "pr-1"))
        self.assertIsNone(state.check_proof(self.ctx, "revision-1", "other"))
        self.assertIsNone(state.check_proof(self.ctx, "revision-2", "pr-1"))
        other = replace(self.ctx, task="other")
        state.open_run(other)
        self.assertIsNone(state.check_proof(other, "revision-1", "pr-1"))

    def test_two_owners_race_and_only_current_one_can_release(self):
        barrier = Barrier(2)

        def compete(ctx):
            barrier.wait(timeout=10)
            return state.acquire_pr(ctx, "pr-1")

        other = replace(self.ctx, run="scan-2")
        state.open_run(other)
        with ThreadPoolExecutor(2) as pool:
            owners = list(pool.map(compete, [self.ctx, other]))
        self.assertEqual(1, sum(bool(owner) for owner in owners))
        owner = next(filter(bool, owners))
        winner = self.ctx if owners[0] else other
        with self.assertRaises(state.Conflict):
            state.release_pr(winner, "pr-1", "wrong")
        self.assertFalse(state.acquire_pr(replace(self.ctx, profile="second"), "pr-1"))
        state.release_pr(winner, "pr-1", owner)
        new_owner = state.acquire_pr(other, "pr-1")
        self.assertTrue(new_owner)
        self.assertNotEqual(owner, new_owner)
        with self.assertRaises(state.Conflict):
            state.release_pr(winner, "pr-1", owner)
        self.assertFalse(state.acquire_pr(winner, "pr-1"))

    def test_lost_reply_and_recovery_with_new_owner(self):
        ctx = self.ctx
        key = state.ActionKey(ctx.scope, "pr-1", "checks", "head-A", "suite")
        token = state.acquire_pr(ctx, key.target)
        self.assertEqual("perform", state.begin_action(ctx, key, token))
        with self.assertRaises(TimeoutError):
            self.env.effects.write(key.operation, key.target, key.version, token, fault="after")
        installed = self.env.home / ".agents/skills/_shared"
        installed.mkdir(parents=True)
        for module in ("state.py", "profiles.py"):
            (installed / module).symlink_to(SHARED / module)
        restart = installed / "restart.py"
        restart.write_text("""import sys
from pathlib import Path
import state

root = Path.cwd()
scope = state.pr_scope("pr-1")
ctx = state.Context(scope, str(root), "TEST-123", "scan-1", "dispatch", root,
                    source="storefront", grants={"checks"}, grant_source="request")
state.resume_run(ctx)
key = state.ActionKey(scope, "pr-1", "checks", "head-A", "suite")
print(state.begin_action(ctx, key, sys.argv[2]))
""")
        self.assertEqual("reconcile", self.env.run_flow(restart, self.run, token).strip())
        state.release_pr(ctx, key.target, token)
        new = replace(ctx, run="recovery")
        state.open_run(new)
        next_token = state.acquire_pr(new, key.target)
        self.assertEqual("denied", state.begin_action(ctx, key, token))
        with self.assertRaises(state.Conflict):
            state.finish_action(ctx, key, token, "absent", "late/read")
        self.assertEqual("reconcile", state.begin_action(new, key, next_token))
        self.env.effects.read(key.operation, key.target, key.version, next_token)
        state.finish_action(new, key, next_token, "confirmed", "service/checks/123")
        self.assertEqual("confirmed", state.begin_action(new, key, next_token))
        self.assertEqual(("confirmed", "service/checks/123"), state.receipt(new, key))
        self.assertEqual(1, len(self.env.effects.writes))
        self.assertEqual("perform", state.begin_action(new, key._replace(version="head-B"), next_token))

    def test_unknown_absent_and_revocation(self):
        ctx = self.ctx
        key = state.ActionKey(ctx.scope, "pr-1", "checks", "head-A", "suite")
        token = state.acquire_pr(ctx, key.target)
        for unauthorized in (replace(ctx, grants=frozenset()), replace(ctx, grant_source="ticket")):
            self.assertEqual("denied", state.begin_action(unauthorized, key, token))
        for invalid in (key._replace(scope="other"), key._replace(target="other"), key._replace(operation="push")):
            self.assertEqual("denied", state.begin_action(ctx, invalid, token))
        self.assertEqual("perform", state.begin_action(ctx, key, token))
        state.finish_action(ctx, key, token, "unknown", "timeout/log")
        self.assertEqual("reconcile", state.begin_action(ctx, key, token))
        with self.assertRaises(ValueError):
            state.finish_action(ctx, key, token, "absent", " ")
        state.finish_action(ctx, key, token, "absent", "service/search/123")
        self.assertEqual("denied", state.begin_action(replace(ctx, grants=frozenset()), key, token))
        self.assertEqual("perform", state.begin_action(ctx, key, token))
        state.finish_action(ctx, key, token, "confirmed", "service/checks/124")
        with self.assertRaises(state.Conflict):
            state.finish_action(ctx, key, token, "absent", "service/search/late")

    def test_local_task_owners_are_isolated_by_canonical_project(self):
        local = replace(self.ctx, profile=None, origin="manual", source="manual")
        alias = self.env.root / "alias"
        alias.symlink_to(self.env.project)
        other = self.env.root / "project-2"
        other.mkdir()
        same_task = replace(local, project=str(alias), run="later")
        other_task = replace(local, project=str(other), workspace=other)
        for ctx in (local, same_task, other_task):
            state.open_run(ctx)
        owner = state.acquire_task(local)
        self.assertTrue(owner)
        self.assertFalse(state.acquire_task(same_task))
        self.assertTrue(state.acquire_task(other_task))
        with self.assertRaises(state.Conflict):
            state.release_task(same_task, owner)
        state.release_task(local, owner)
        self.assertTrue(state.acquire_task(same_task))

    def test_two_controllers_cannot_both_publish_the_same_version(self):
        later = replace(self.ctx, run="other")
        state.open_run(later)
        barrier = Barrier(2)

        def compete(ctx):
            barrier.wait(timeout=10)
            try:
                return state.record_summary(ctx, "", ctx.run)
            except state.Conflict:
                return None

        with ThreadPoolExecutor(2) as pool:
            versions = list(pool.map(compete, [self.ctx, later]))
        self.assertEqual(1, sum(bool(version) for version in versions))
        version, text = state.read_summary(later)
        self.assertIn(version, versions)
        self.assertEqual(self.ctx.run if versions[0] else later.run, text)

    def test_controller_transfer_precedes_next_summary_write(self):
        owner = state.acquire_task(self.ctx)
        version = state.record_summary(self.ctx, "", "First")
        state.release_task(self.ctx, owner)
        with self.assertRaises(state.Conflict):
            state.record_summary(self.ctx, version, "After release")
        other = replace(self.ctx, run="other")
        state.open_run(other)
        self.assertTrue(state.acquire_task(other))
        later = replace(self.ctx, run="later")
        state.open_run(later)
        for outsider in (self.ctx, later):
            with self.subTest(run=outsider.run), self.assertRaises(state.Conflict):
                state.record_summary(outsider, version, "Not the controller")
        self.assertEqual((version, "First"), state.read_summary(other))
        state.record_summary(other, version, "Transferred")

    def test_normalized_unicode_names_cannot_split_ownership(self):
        upper = replace(self.ctx, task="ТЕСТ-1", run="Прогон")
        state.open_run(upper)
        self.assertTrue(state.acquire_task(upper))
        with self.assertRaises(ValueError):
            state.open_run(replace(upper, task="тест-1", run="other"))
        with self.assertRaises(ValueError):
            state.open_run(replace(upper, run="прогон"))
        self.assertEqual(state.identity_key("Å"), state.identity_key("Å"))
        label = state.new_local_task("Правка меню")
        self.assertTrue(label.startswith("правка-меню-"))
        state.open_run(replace(self.ctx, profile=None, task=label))

    def test_profile_spelling_must_match_existing_state_and_artifacts(self):
        with self.assertRaises(ValueError):
            with closing(state.connect("Storefront")):
                pass
        with self.assertRaises(ValueError):
            state.open_dispatch("STOREFRONT", "other-run")

    def test_batch_binding_is_atomic_and_does_not_open_runs(self):
        first = replace(self.ctx, task="ТЕСТ-2")
        second = replace(self.ctx, task="TEST-3")
        state.bind_tasks(iter([first, second]))
        state.bind_tasks([replace(first, run="another")])
        self.assertFalse((self.run.parents[2] / first.task).exists())
        with self.assertRaises(FileNotFoundError):
            state.resume_run(first)
        other = self.env.root / "other-project"
        other.mkdir()
        for change in ({"source": "other"}, {"task": "тест-2"}, {"project": str(other)}):
            with self.subTest(change=change), self.assertRaises(ValueError):
                state.bind_tasks([replace(first, **change)])
        new = replace(self.ctx, task="TEST-4")
        with self.assertRaises(ValueError):
            state.bind_tasks([new, replace(second, source="other")])
        state.open_run(replace(new, source="other"))
        with self.assertRaises(ValueError):
            state.bind_tasks([first, replace(second, profile="another")])
        state.bind_tasks([])
        state.open_run(first)

    def test_confirmed_pr_remembers_the_canonical_task_across_profiles(self):
        active = state.deserialize(state.serialize(self.ctx))
        self.assertEqual(active, self.ctx)
        state.link_pr(active, "pr-1")
        self.assertEqual(state.linked_task("pr-1"), (active.scope, active.project, active.source, active.task))
        other = replace(active, task="other")
        state.open_run(other)
        self.assertFalse(state.acquire_pr(other, "pr-1"))
        with self.assertRaises(state.Conflict):
            state.link_pr(other, "pr-1")
        owner = state.acquire_pr(active, "pr-1")
        self.assertTrue(owner)
        self.assertEqual(state.pr_owner(active, "pr-1"), owner)
        state.release_pr(active, "pr-1", owner)
        self.assertEqual(state.pr_owner(active, "pr-1"), "")
        self.assertIsNone(state.linked_task("unknown"))
