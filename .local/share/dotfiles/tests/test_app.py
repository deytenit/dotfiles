import contextlib
import io
import tempfile
import unittest
from pathlib import Path

from dotfiles.strap.app import run_bootstrap
from dotfiles.strap.models import SetupMode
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
            self.assertTrue((home / ".agents/skills/brainstorming/SKILL.md").is_file())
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
