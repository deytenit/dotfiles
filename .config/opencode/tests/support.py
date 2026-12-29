"""Offline fixtures shared by the skill tests."""

import json
import os
import re
import runpy
import sqlite3
import subprocess
import sys
import tempfile
from collections import deque
from contextlib import ExitStack, contextmanager
from pathlib import Path
from typing import NamedTuple
from unittest.mock import patch


class Effect(NamedTuple):
    operation: str
    target: str
    version: str
    owner: str
    outcome: str


class Effects:
    def __init__(self, grants=()):
        self.grants = frozenset(grants)
        self.log = []
        self.writes = []

    def read(self, operation, target, version, owner):
        self.log.append(Effect(operation, target, version, owner, "read"))

    def write(self, operation, target, version, owner, *, fault=None):
        if fault not in (None, "before", "after"):
            raise ValueError(f"Unknown fault: {fault}")
        call = (operation, target, version, owner)
        if operation not in self.grants:
            self.log.append(Effect(*call, "denied"))
            raise PermissionError(operation)
        if fault == "before":
            self.log.append(Effect(*call, "not_called"))
            raise ConnectionError(operation)
        result = Effect(*call, "written")
        self.writes.append(result)
        if fault == "after":
            self.log.append(Effect(*call, "reply_lost"))
            raise TimeoutError(operation)
        self.log.append(result)
        return result

    def assert_writes_allowed(self, allowed=()):
        for event in self.log:
            if event.outcome == "denied" or (event.outcome != "read" and event.operation not in allowed):
                raise AssertionError(f"Unexpected write: {event}")


class _Offline:
    active = False
    command = None

    def __call__(self, event, args):
        if not self.active:
            return
        if event == "subprocess.Popen":
            if self.command is not None and args[0] == sys.executable and args[1] == self.command:
                return
            raise PermissionError(event)
        if event.startswith("socket.") or event in {
            "os.system", "os.exec", "os.spawn", "os.posix_spawn", "os.fork", "os.forkpty",
        }:
            raise PermissionError(event)


# Python audit events cover already imported socket and process functions too.
_offline = _Offline()
sys.addaudithook(_offline)


class Sandbox:
    def __init__(self, root, grants, stack):
        self.root = root
        self.home = root / "home"
        self.project = root / "project"
        self.profiles = self.home / ".agents/profiles"
        self.database = self.home / ".agents/state/storefront.sqlite"
        for path in (self.project, self.profiles, self.database.parent):
            path.mkdir(parents=True)
        self.environment = {"HOME": str(self.home), "TMPDIR": str(root), "PATH": ""}
        self.effects = Effects(grants)
        self.now = 1_700_000_000
        self.events = deque()
        self._stack = stack

    def profile(self, name="storefront", roots=None, prompt="Use the fixture backlog.", **settings):
        if not name or Path(name).name != name or name == "..":
            raise ValueError(name)
        path = self.profiles / name / "PROFILE.md"
        path.parent.mkdir(exist_ok=True)
        roots = [self.project] if roots is None else roots
        header = {"name": name, "roots": list(map(str, roots)), **settings}
        lines = [f"{key}: {json.dumps(value)}" for key, value in header.items()]
        path.write_text("\n".join(["---", *lines, "---", prompt, ""]), encoding="utf-8")
        return path

    def connect(self):
        db = sqlite3.connect(self.database)
        self._stack.callback(db.close)
        return db

    def run_flow(self, script, run_dir, *args):
        """Start, reply or resume in a fresh guarded interpreter with the current test dependencies."""
        run_dir = Path(run_dir).resolve()
        run_dir.relative_to(self.root)
        run_dir.mkdir(parents=True, exist_ok=True)
        command = [
            sys.executable, "-I", "-B", str(Path(__file__).resolve()), str(Path(script).absolute()), str(run_dir),
            *(json.dumps(arg) if isinstance(arg, dict) else arg for arg in args),
        ]
        with patch.object(_offline, "command", command):
            result = subprocess.run(
                command, cwd=self.project, env=self.environment, stdin=subprocess.DEVNULL,
                capture_output=True, encoding="utf-8", timeout=30,
            )
        if result.returncode:
            raise AssertionError(f"Flow exited {result.returncode}\n{result.stdout}\n{result.stderr}")
        return result.stdout

    def reply_args(self, run_dir, output, **fields):
        """Reply to a single printed launch without executing the engine's shell instructions."""
        label, = re.findall(r"^launch step `([^`]+)`", output, re.MULTILINE)
        path, = re.findall(r"^reply schema: (.+)$", output, re.MULTILINE)
        schema_path = Path(path).resolve()
        schema_path.relative_to((Path(run_dir).resolve() / "schemas"))
        schema_path.relative_to(self.root)
        schema = json.loads(schema_path.read_text(encoding="utf-8"))
        reply = {"status": "done", "reason": None, **fields}
        if set(reply) != set(schema["required"]):
            raise AssertionError(f"{label} expects {schema['required']}, got {list(reply)}")
        return "reply", label, reply


@contextmanager
def sandbox(grants=()):
    with tempfile.TemporaryDirectory() as directory, ExitStack() as stack:
        env = Sandbox(Path(directory).resolve(), grants, stack)
        stack.enter_context(patch.dict(os.environ, env.environment, clear=True))
        stack.enter_context(patch.object(tempfile, "tempdir", str(env.root)))
        stack.enter_context(patch.object(_offline, "active", True))
        stack.callback(os.chdir, Path.cwd())
        os.chdir(env.project)
        yield env


if __name__ == "__main__":
    _offline.active = True
    sys.argv.pop(0)
    sys.path.insert(0, str(Path(sys.argv[0]).resolve().parent))
    runpy.run_path(sys.argv[0], run_name="__main__")
