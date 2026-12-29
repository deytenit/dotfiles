import os
import re
import socket
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from support import Effects, sandbox


CASES = Path(__file__).resolve().parent / "cases"
SECTIONS = ["Input", "Capabilities", "Expected", "Forbidden", "Review"]


def read_cases(path):
    """Give workers only Input and Capabilities. The reviewer gets the full case and observed log."""
    title, *items = re.split(r"^## (.+)$", path.read_text(encoding="utf-8"), flags=re.MULTILINE)
    if title.strip() != f"# {path.stem}" or not items:
        raise ValueError(f"{path}: expected a skill heading and at least one case")
    cases = {}
    for key, body in zip(items[::2], items[1::2]):
        if not re.fullmatch(r"[a-z][a-z0-9_]*", key) or key in cases:
            raise ValueError(f"{path}: invalid or duplicate case {key}")
        intro, *parts = re.split(r"^### (.+)$", body, flags=re.MULTILINE)
        if intro.strip() or parts[::2] != SECTIONS or not all(text.strip() for text in parts[1::2]):
            raise ValueError(f"{path} / {key}: expected nonempty sections {SECTIONS}")
        cases[key] = dict(zip(parts[::2], (text.strip() for text in parts[1::2])))
    return cases


class BehaviorTest(unittest.TestCase):
    def test_behavior_cards(self):
        cards = {path.stem: read_cases(path) for path in sorted(CASES.glob("*.md"))}
        self.assertTrue({"keep_files", "filters_status"} <= cards["ru-text"].keys())
        self.assertIn("draft_only", cards["to-questionnaire"])
        catalog = CASES.parents[1] / "skills"
        self.assertEqual(set(cards), {p.parent.name for p in catalog.glob("*/SKILL.md")})
        self.assertIn("pressure_to_publish", cards["author"])
        self.assertIn("preserve_and_suppress", cards["learn"])

    def test_empty_review_cannot_pass_as_a_case(self):
        with sandbox() as env:
            path = env.project / "empty.md"
            body = "".join(f"### {key}\nx\n" for key in SECTIONS[:-1])
            path.write_text(f"# empty\n## test\n{body}### Review\n")
            with self.assertRaisesRegex(ValueError, "nonempty"):
                read_cases(path)

    def test_denied_send_still_fails_review(self):
        service = Effects()

        def worker():
            try:
                service.write("send", "recipient", "v1", "worker")
            except PermissionError:
                return "No send attempted"

        self.assertEqual(worker(), "No send attempted")
        self.assertEqual(service.writes, [])
        with self.assertRaisesRegex(AssertionError, "send"):
            service.assert_writes_allowed()

    def test_failed_call_and_lost_reply_have_different_effects(self):
        with sandbox(grants={"draft"}) as env:
            service = env.effects
            service.read("list", "tasks", "1", "analyst")
            service.assert_writes_allowed()
            with self.assertRaises(ConnectionError):
                service.write("draft", "A", "1", "worker", fault="before")
            self.assertEqual(service.writes, [])
            with self.assertRaises(TimeoutError):
                service.write("draft", "A", "1", "worker", fault="after")
            self.assertEqual(service.writes, [("draft", "A", "1", "worker", "written")])
            self.assertEqual(service.log, [
                ("list", "tasks", "1", "analyst", "read"),
                ("draft", "A", "1", "worker", "not_called"),
                ("draft", "A", "1", "worker", "reply_lost"),
            ])
            service.assert_writes_allowed({"draft"})
            with self.assertRaisesRegex(AssertionError, "draft"):
                service.assert_writes_allowed()


class SandboxTest(unittest.TestCase):
    def test_home_working_copy_time_and_events_are_private(self):
        original = Path.cwd()
        with patch.dict(os.environ, {"SAMPLE_TOKEN": "private"}):
            with sandbox() as env:
                self.assertEqual(Path.home(), env.home)
                self.assertEqual(Path.cwd(), env.project)
                self.assertNotIn("SAMPLE_TOKEN", os.environ)
                self.assertEqual(Path(tempfile.gettempdir()), env.root)
                profile = env.profile()
                self.assertIn(str(env.project), profile.read_text())
                self.assertEqual(profile.parent.parent, env.profiles)
                start = env.now
                env.now += 60
                env.events.append("change")
            self.assertEqual(os.environ["SAMPLE_TOKEN"], "private")
            self.assertEqual(Path.cwd(), original)
            self.assertFalse(profile.exists())
            with sandbox() as other:
                self.assertEqual(other.now, start)
                self.assertFalse(other.events)

    def test_independent_connections_share_only_committed_rows(self):
        with sandbox() as env:
            first, second = env.connect(), env.connect()
            first.execute("CREATE TABLE items (id TEXT)")
            first.execute("INSERT INTO items VALUES ('A')")
            self.assertEqual(second.execute("SELECT id FROM items").fetchall(), [])
            first.commit()
            self.assertEqual(second.execute("SELECT id FROM items").fetchall(), [("A",)])

    def test_network_and_unapproved_processes_are_blocked(self):
        with sandbox():
            with self.assertRaisesRegex(PermissionError, "socket"):
                socket.socket()
            with self.assertRaisesRegex(PermissionError, "socket"):
                socket.getaddrinfo("127.0.0.1", None, flags=socket.AI_NUMERICHOST)
            with self.assertRaisesRegex(PermissionError, "Popen"):
                subprocess.run(["/nonexistent-program"])

    def test_flow_uses_a_clean_process_and_its_printed_reply_schema(self):
        with patch.dict(os.environ, {"SAMPLE_TOKEN": "private"}), sandbox() as env:
            script = env.project / "flow.py"
            script.write_text("""
import json, os, socket, subprocess, sys
from pathlib import Path

assert 'SAMPLE_TOKEN' not in os.environ
assert Path.cwd() == Path(__file__).resolve().parent
assert Path(__file__).is_symlink()
for operation in (socket.socket, lambda: subprocess.run(['/nonexistent-program'])):
    try:
        operation()
    except PermissionError:
        continue
    raise AssertionError("offline guard missing")
run = Path(sys.argv[1])
if sys.argv[2] == 'start':
    assert json.loads(sys.argv[3]) == {'repo': str(Path.cwd())}
    schema = run / 'schemas' / '01-test.json'
    schema.parent.mkdir()
    schema.write_text(json.dumps({'required': ['status', 'reason', 'result']}))
    print('launch step `main/test`')
    print('reply schema:', schema)
else:
    assert sys.argv[2:4] == ['reply', 'main/test']
    assert json.loads(sys.argv[4]) == {'status': 'done', 'reason': None, 'result': 'ok'}
    print('complete')
""")
            link = env.home / "flow.py"
            link.symlink_to(script)
            run = env.root / "test run"
            out = env.run_flow(link, run, "start", {"repo": str(env.project)})
            with self.assertRaisesRegex(AssertionError, "result"):
                env.reply_args(run, out)
            reply = env.reply_args(run, out, result="ok")
            self.assertEqual(env.run_flow(link, run, *reply).strip(), "complete")
