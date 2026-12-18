import tempfile
import unittest
from dataclasses import replace
from pathlib import Path

from dotfiles.strap.executor import ExecutionFailure, StalePlanError, execute_plan
from dotfiles.strap.models import CronOperation, FileOperation, OperationKind, StrapDefinition
from dotfiles.strap.planner import combine_plans, plan_strap


class NoCron:
    def read(self): return ""
    def install(self, content): pass


class ExecutorTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(); self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name); self.home = self.root / "home"; self.home.mkdir(); self.source = self.root / "source"; self.source.mkdir()

    def deployment(self, source, target, force=False):
        operation = FileOperation("strap.yaml", OperationKind.COPY, source, target, force)
        strap = StrapDefinition("strap.yaml", self.source / "strap.yaml", "Test", "Test", (operation,), ())
        return combine_plans((plan_strap(strap, home=self.home),), home=self.home, reconcile_all_cron=False)

    def test_installs_create_and_never_writes_up_to_date(self):
        source = self.source / "item"; source.write_text("value")
        target = self.home / "item"; result = execute_plan(self.deployment(source, target), cron_backend=NoCron())
        self.assertEqual(target.read_text(), "value"); self.assertEqual(len(result.completed), 1)
        result = execute_plan(self.deployment(source, target), cron_backend=NoCron())
        self.assertEqual(len(result.up_to_date), 1)

    def test_rejects_stale_target_before_mutation(self):
        source = self.source / "item"; source.write_text("wanted")
        target = self.home / "item"; plan = self.deployment(source, target); target.write_text("new")
        with self.assertRaises(StalePlanError): execute_plan(plan, cron_backend=NoCron())
        self.assertEqual(target.read_text(), "new")

    def with_hooks(self, pre=(), post=()):
        source = self.source / "item"
        source.write_text("value")
        plan = self.deployment(source, self.home / "item")
        strap = replace(plan.straps[0].strap, pre_commands=pre, post_commands=post)
        return combine_plans((plan_strap(strap, home=self.home),), home=self.home, reconcile_all_cron=False)

    def test_hooks_bracket_file_and_cron_deployment_with_cwd_and_home(self):
        class RecordingCron:
            def read(backend): return ""
            def install(backend, content): (self.home / "cron").write_text(content)

        plan = self.with_hooks(
            pre=('test -f item; test ! -e "$HOME/item"; mkdir -p ~/prepared; echo pre >> "$HOME/order"',),
            post=('test -f "$HOME/item"; grep -q "managed-command" "$HOME/cron"; echo post >> "$HOME/order"',),
        )
        strap = replace(plan.straps[0].strap, cron_operations=(CronOperation("strap.yaml", "* * * * *", "managed-command"),))
        plan = combine_plans((plan_strap(strap, home=self.home),), home=self.home, reconcile_all_cron=False)
        self.assertFalse((self.home / "prepared").exists())
        execute_plan(plan, cron_backend=RecordingCron())
        self.assertTrue((self.home / "prepared").is_dir())
        self.assertEqual((self.home / "order").read_text(), "pre\npost\n")

    def test_hooks_run_again_for_current_files(self):
        plan = self.with_hooks(pre=('echo pre >> "$HOME/order"',), post=('echo post >> "$HOME/order"',))
        execute_plan(plan, cron_backend=NoCron())
        strap = plan.straps[0].strap
        second = combine_plans((plan_strap(strap, home=self.home),), home=self.home, reconcile_all_cron=False)
        result = execute_plan(second, cron_backend=NoCron())
        self.assertEqual(len(result.up_to_date), 1)
        self.assertEqual((self.home / "order").read_text(), "pre\npost\npre\npost\n")

    def test_hook_only_straps_finish_before_the_next_selected_strap(self):
        straps = tuple(StrapDefinition(
            name, self.source / name, name, "Test", (), (),
            pre_commands=(f'echo {name}-pre >> "$HOME/order"',),
            post_commands=(f'echo {name}-post >> "$HOME/order"',),
        ) for name in ("one", "two"))
        plan = combine_plans(tuple(plan_strap(s, home=self.home) for s in straps), home=self.home, reconcile_all_cron=False)
        execute_plan(plan, cron_backend=NoCron())
        self.assertEqual((self.home / "order").read_text(), "one-pre\none-post\ntwo-pre\ntwo-post\n")

    def test_pre_failure_stops_files_post_and_remaining_commands(self):
        plan = self.with_hooks(pre=('exit 7', 'touch "$HOME/late-pre"'), post=('touch "$HOME/post"',))
        with self.assertRaises(ExecutionFailure) as raised:
            execute_plan(plan, cron_backend=NoCron())
        self.assertIn("pre hook failed", str(raised.exception))
        self.assertEqual(raised.exception.result.completed, ())
        for name in ("item", "late-pre", "post"):
            self.assertFalse((self.home / name).exists())

    def test_post_failure_reports_completed_files_and_stops_later_straps(self):
        plan = self.with_hooks(post=('false; touch "$HOME/late-post"',))
        later = StrapDefinition("later", self.source / "later", "Later", "Test", (), (), pre_commands=('touch "$HOME/later"',))
        plan = combine_plans((*plan.straps, plan_strap(later, home=self.home)), home=self.home, reconcile_all_cron=False)
        with self.assertRaises(ExecutionFailure) as raised:
            execute_plan(plan, cron_backend=NoCron())
        self.assertIn("post hook failed", str(raised.exception))
        self.assertEqual(len(raised.exception.result.completed), 1)
        self.assertEqual((self.home / "item").read_text(), "value")
        self.assertFalse((self.home / "late-post").exists())
        self.assertFalse((self.home / "later").exists())

    def test_pre_changes_to_reviewed_target_are_rejected(self):
        plan = self.with_hooks(pre=('echo changed > "$HOME/item"',), post=('touch "$HOME/post"',))
        with self.assertRaises(StalePlanError):
            execute_plan(plan, cron_backend=NoCron())
        self.assertEqual((self.home / "item").read_text(), "changed\n")
        self.assertFalse((self.home / "post").exists())

    def test_cron_failure_prevents_post_hook(self):
        class FailingCron:
            def read(self): return ""
            def install(self, content): raise RuntimeError("installation failed")

        plan = self.with_hooks(post=('touch "$HOME/post"',))
        with self.assertRaises(ExecutionFailure) as raised:
            execute_plan(plan, cron_backend=FailingCron())
        self.assertIn("cron installation failed", str(raised.exception))
        self.assertTrue((self.home / "item").is_file())
        self.assertFalse((self.home / "post").exists())


if __name__ == "__main__": unittest.main()
