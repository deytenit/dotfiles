"""Isolated service-manager commands for bootstrap integration tests."""

import json
import os
import sys
from pathlib import Path
from unittest.mock import patch


class FakeServiceCommands:
    def __init__(self, home):
        self.home = home
        self.log = home / "service-calls.jsonl"
        binary_dir = home / "fake-services"
        binary_dir.mkdir()
        for name in ("launchctl", "systemctl"):
            binary = binary_dir / name
            binary.write_text(
                f"#!{sys.executable}\n"
                "import json, os, sys\n"
                "from pathlib import Path\n"
                "home = Path(os.environ['HOME'])\n"
                "assert (home / '.config/rclone/conf.d').is_dir()\n"
                "name, args = Path(sys.argv[0]).name, sys.argv[1:]\n"
                "unit = home / ('Library/LaunchAgents/local.rclone.sf.plist' if name == 'launchctl' else '.config/systemd/user/rclone-sf.service')\n"
                "assert unit.is_file(), unit\n"
                "with (home / 'service-calls.jsonl').open('a') as log: log.write(json.dumps([name, *args]) + '\\n')\n"
                "loaded = home / 'launchagent-loaded'\n"
                "if name == 'launchctl' and args[0] == 'print': sys.exit(0 if loaded.exists() else 1)\n"
                "if name == 'launchctl' and args[0] == 'bootstrap':\n"
                "    assert not loaded.exists()\n"
                "    assert Path(args[2]) == unit\n"
                "    loaded.touch()\n"
            )
            binary.chmod(0o755)
        self.environment = patch.dict(os.environ, PATH=str(binary_dir) + os.pathsep + os.environ.get("PATH", ""))

    def __enter__(self):
        self.environment.__enter__()
        return self

    def __exit__(self, *args):
        return self.environment.__exit__(*args)

    def calls(self):
        return [json.loads(line) for line in self.log.read_text().splitlines()]
