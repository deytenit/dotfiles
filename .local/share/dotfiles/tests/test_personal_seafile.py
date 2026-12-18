import configparser
import json
import os
import plistlib
import shlex
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[4]
sys.path.insert(0, str(ROOT / ".local/share"))
from dotfiles.strap.discovery import discover_straps
from dotfiles.strap.executor import execute_plan
from dotfiles.strap.planner import combine_plans, plan_strap
from dotfiles.tests.service_commands import FakeServiceCommands


class NoCron:
    def read(self):
        return "\n"

    def install(self, content):
        if content != "\n":
            raise AssertionError("Seafile must not change cron")


class PersonalSeafileTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.home = Path(self.temp.name).resolve() / "home with spaces"
        self.home.mkdir()
        self.services = FakeServiceCommands(self.home)
        self.services.__enter__()
        self.addCleanup(self.services.__exit__, None, None, None)
        self.calls = self.home / "rclone-calls.json"
        self.config = self.home / ".config/rclone/conf.d/sf.conf"
        binary = self.home / ".local/bin/rclone"
        binary.parent.mkdir(parents=True)
        binary.write_text(
            f"#!{sys.executable}\n"
            "import json, os, sys\n"
            "from pathlib import Path\n"
            "Path(os.environ['TEST_CALLS']).write_text(json.dumps(sys.argv[1:]))\n"
            "print('fake mount started')\n"
        )
        binary.chmod(0o755)
        self.env = dict(os.environ, HOME=str(self.home), TEST_CALLS=str(self.calls))

    def deploy(self, platform):
        strap = next(s for s in discover_straps(ROOT, home=self.home, platform_name=platform) if s.name == "Personal Seafile")
        plan = combine_plans((plan_strap(strap, home=self.home),), home=self.home, reconcile_all_cron=False)
        execute_plan(plan, cron_backend=NoCron())
        return plan.actions[0].operation.target

    def test_strap_deploys_only_platform_service_and_preserves_local_config(self):
        self.config.parent.mkdir(parents=True, exist_ok=True)
        local = "[sf]\ntype = seafile\nurl = https://private.invalid\n"
        self.config.write_text(local)
        other = self.home / ".config/rclone/rclone.conf"
        other.write_text("[work]\ntype = memory\n")
        for platform, relative in (
            ("linux", ".config/systemd/user/rclone-sf.service"),
            ("darwin", "Library/LaunchAgents/local.rclone.sf.plist"),
        ):
            with self.subTest(platform=platform):
                target = self.deploy(platform)
                self.assertEqual(target, self.home / relative)
                self.assertTrue(target.is_symlink())
                self.assertTrue(target.is_file())
                self.deploy(platform)
                self.assertEqual(self.config.read_text(), local)
                self.assertEqual(other.read_text(), "[work]\ntype = memory\n")
                self.assertFalse(self.config.is_symlink())
                self.assertFalse((other.parent / "mounts.json").exists())
                self.assertFalse((self.home / ".local/bin/rclone-mount").exists())

    def assert_mount(self, cache):
        args = json.loads(self.calls.read_text())
        self.assertEqual(args[:3], ["mount", "sf:", str(self.home / "Seafile")])
        self.assertEqual(args[args.index("--config") + 1], str(self.config))
        self.assertEqual(args[args.index("--cache-dir") + 1], str(cache))
        self.assertTrue((self.home / "Seafile").is_dir())

    def test_launchagent_runs_native_rclone_with_home_expansion_and_logging(self):
        target = self.deploy("darwin")
        agent = plistlib.loads(target.read_bytes())
        self.env.update(agent.get("EnvironmentVariables", {}))
        self.env["PATH"] = str(self.home / ".local/bin") + os.pathsep + self.env.get("PATH", "")
        skipped = subprocess.run(agent["ProgramArguments"], env=self.env, capture_output=True, text=True, timeout=10, umask=agent["Umask"])
        self.assertEqual(skipped.returncode, 0, skipped.stderr)
        self.assertFalse(self.calls.exists())
        self.assertFalse((self.home / "Seafile").exists())
        self.assertFalse((self.home / "Library/Logs").exists())
        self.config.parent.mkdir(parents=True, exist_ok=True)
        self.config.write_text("[sf]\ntype = memory\n")
        result = subprocess.run(agent["ProgramArguments"], env=self.env, capture_output=True, text=True, timeout=10, umask=agent["Umask"])
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assert_mount(self.home / "Library/Caches/rclone-personal-seafile")
        log = self.home / "Library/Logs/rclone-personal-seafile.log"
        self.assertIn("fake mount started", log.read_text())
        self.assertEqual(log.stat().st_mode & 0o777, 0o600)

    def test_systemd_commands_run_native_rclone_with_home_expansion_and_path(self):
        target = self.deploy("linux")
        unit = configparser.ConfigParser(interpolation=None)
        unit.read_string(target.read_text().replace("\\\n", " "))
        assignment = shlex.split(unit["Service"]["Environment"].replace("%h", str(self.home)))[0]
        key, value = assignment.split("=", 1)
        self.env[key] = value
        condition = shlex.split(unit["Service"]["ExecCondition"].replace("%h", str(self.home)))
        skipped = subprocess.run(condition, env=self.env, capture_output=True, text=True, timeout=10)
        self.assertEqual(skipped.returncode, 1, skipped.stderr)
        self.assertFalse(self.calls.exists())
        self.assertFalse((self.home / "Seafile").exists())
        self.config.parent.mkdir(parents=True, exist_ok=True)
        self.config.write_text("[sf]\ntype = memory\n")
        ready = subprocess.run(condition, env=self.env, capture_output=True, text=True, timeout=10)
        self.assertEqual(ready.returncode, 0, ready.stderr)
        for setting in ("ExecStartPre", "ExecStart"):
            command = shlex.split(unit["Service"][setting].replace("%h", str(self.home)))
            result = subprocess.run(command, env=self.env, capture_output=True, text=True, timeout=10)
            self.assertEqual(result.returncode, 0, result.stderr)
        self.assert_mount(self.home / ".cache/rclone-personal-seafile")

    def test_hooks_prepare_config_directory_and_install_services_on_repeat_bootstrap(self):
        for platform in ("linux", "darwin"):
            with self.subTest(platform=platform):
                self.deploy(platform)
                self.assertTrue(self.config.parent.is_dir())
                self.assertFalse(self.config.exists())
                self.deploy(platform)
        calls = self.services.calls()
        self.assertEqual(calls.count(["systemctl", "--user", "daemon-reload"]), 2)
        self.assertEqual(calls.count(["systemctl", "--user", "enable", "--now", "rclone-sf.service"]), 2)
        self.assertEqual(sum(call[:2] == ["launchctl", "enable"] for call in calls), 2)
        self.assertEqual(sum(call[:2] == ["launchctl", "bootstrap"] for call in calls), 1)


if __name__ == "__main__":
    unittest.main()
