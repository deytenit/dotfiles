import contextlib
import io
import tempfile
import unittest
from pathlib import Path

from dotfiles.strap.app import run_bootstrap
from dotfiles.strap.discovery import discover_straps
from dotfiles.strap.executor import execute_plan
from dotfiles.strap.models import OperationKind, SetupMode
from dotfiles.strap.planner import combine_plans, plan_strap
from dotfiles.tests.service_commands import FakeServiceCommands


ROOT = Path(__file__).resolve().parents[4]


class FakeCrontab:
    def __init__(self):
        self.content = "unmanaged entry\n"

    def read(self):
        return self.content

    def install(self, content):
        self.content = content


class BootstrapAppTest(unittest.TestCase):
    def test_all_uses_temporary_home_preserves_unmanaged_overlay_and_cron(self):
        with tempfile.TemporaryDirectory() as directory:
            home = Path(directory) / "home"
            home.mkdir()
            unmanaged = home / ".agents/skills/unmanaged"
            unmanaged.parent.mkdir(parents=True)
            unmanaged.write_text("keep")
            cron = FakeCrontab()

            with FakeServiceCommands(home):
                status = run_bootstrap(ROOT, install_all=True, home=home, platform_name="linux", cron_backend=cron)

            self.assertEqual(status, 0)
            self.assertEqual(unmanaged.read_text(), "keep")
            self.assertTrue((home / ".config/opencode/skills").is_dir())
            self.assertTrue((home / ".agents/skills/design/SKILL.md").is_file())
            for relative in (
                ".local/bin/paste",
                ".codex/hooks.json",
                ".config/zellij/agent-status.py",
                ".config/zellij/plugins/agent-status.wasm",
                ".config/zellij/layouts/agent-status.kdl",
            ):
                with self.subTest(installed=relative):
                    self.assertTrue((home / relative).is_file())
                    self.assertEqual((home / relative).resolve(), ROOT / relative)
            self.assertTrue(cron.content.startswith("unmanaged entry\n"))

    def test_harness_repeat_install_and_restore_only_unchanged_managed_targets(self):
        def snapshot(path):
            if path.is_symlink():
                return path.readlink()
            return path.read_bytes() if path.exists() else None

        def restore(before, installed):
            conflicts = []
            for path, old in before.items():
                if snapshot(path) != installed[path]:
                    conflicts.append(path)
                    continue
                path.unlink()
                if isinstance(old, Path):
                    path.symlink_to(old)
                elif old is not None:
                    path.write_bytes(old)
            return conflicts

        with tempfile.TemporaryDirectory() as directory:
            home = Path(directory) / "home"
            home.mkdir()
            cron = FakeCrontab()
            unrelated = home / "specialist"
            unrelated.mkdir()
            foreign_links = [home / client / "skills/grill-me" for client in (".agents", ".claude")]
            for link in foreign_links:
                link.parent.mkdir(parents=True)
                link.symlink_to(unrelated)
            previous = home / ".agents/skills/solve"
            previous.symlink_to("../../old-solve")
            instructions = home / ".codex/AGENTS.md"
            instructions.parent.mkdir()
            instructions.write_bytes(b"Personal instructions\r\n")
            straps = [s for s in discover_straps(ROOT, home=home, platform_name="darwin")
                      if s.name in {"Shared skills", "Shared instructions"}]

            def plan():
                return combine_plans(tuple(plan_strap(s, home=home) for s in straps),
                                     home=home, reconcile_all_cron=False)

            first = plan()
            before = {action.operation.target: snapshot(action.operation.target) for action in first.actions}
            self.assertEqual(len(before), 5 * (18 + 4) + 4)
            with FakeServiceCommands(home) as services:
                execute_plan(first, cron_backend=cron)
                installed = {path: snapshot(path) for path in before}
                for action in first.actions:
                    op = action.operation
                    if op.kind == OperationKind.LINK:
                        self.assertTrue(op.target.is_symlink())
                        self.assertEqual(op.target.resolve(strict=True), op.source.resolve(strict=True))
                    else:
                        self.assertFalse(op.target.is_symlink())
                        self.assertEqual(installed[op.target], op.source.read_bytes())
                again = execute_plan(plan(), cron_backend=cron)
                self.assertEqual(len(again.up_to_date), len(before))
                self.assertFalse(again.completed)
                self.assertFalse(services.log.exists())
                self.assertEqual(cron.content, "unmanaged entry\n")
            self.assertEqual({path: snapshot(path) for path in before}, installed)
            self.assertTrue(all(path.readlink() == unrelated for path in foreign_links))
            instructions.write_text("Personal edit after install")
            self.assertEqual(restore(before, installed), [instructions])
            self.assertEqual(instructions.read_text(), "Personal edit after install")
            self.assertEqual(before[instructions], b"Personal instructions\r\n")
            for path in before.keys() - {instructions}:
                self.assertEqual(snapshot(path), before[path], path)
            self.assertTrue(all(path.readlink() == unrelated for path in foreign_links))

    def test_only_confirmed_selected_hooks_run_and_review_lists_commands(self):
        class UI:
            def choose_mode(self): return SetupMode.CHOOSE
            def choose_straps(self, plans): return {"selected.strap.yaml"}
            def confirm(self, message): return confirmed

        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            home = root / "home"
            home.mkdir()
            for name in ("selected", "other"):
                (root / f"{name}.strap.yaml").write_text(f"""\
name: {name}
category: Test
description: Hook-only setup
platforms:
  generic:
    hooks:
      pre:
        - 'touch "$HOME/{name}-pre"'
      post:
        - 'touch "$HOME/{name}-post"'
""")
            for confirmed in (False, True):
                with self.subTest(confirmed=confirmed), contextlib.redirect_stdout(io.StringIO()) as output:
                    status = run_bootstrap(root, install_all=False, stdin_is_tty=True, stdout_is_tty=True,
                                           home=home, platform_name="linux", ui=UI(), cron_backend=FakeCrontab())
                    self.assertEqual(status, 0)
                    self.assertIn('touch "$HOME/selected-pre"', output.getvalue())
                    self.assertIn('touch "$HOME/selected-post"', output.getvalue())
                    for phase in ("pre", "post"):
                        self.assertEqual((home / f"selected-{phase}").exists(), confirmed)
                        self.assertFalse((home / f"other-{phase}").exists())


if __name__ == "__main__":
    unittest.main()
