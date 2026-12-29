import contextlib
import io
import os
import subprocess
import sys
import tempfile
import unittest
from argparse import Namespace
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from cli.commands.sync import SyncCommand
from cli.sync_guard import SyncBlocked, SyncGuard, load_terms


class SyncGuardTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        home = Path(temp.name)
        env = patch.dict(os.environ, HOME=str(home), GIT_CONFIG_NOSYSTEM="1",
                         GIT_CONFIG_GLOBAL=os.devnull, GIT_ALLOW_PROTOCOL="file")
        env.start()
        self.addCleanup(env.stop)
        self.addCleanup(os.chdir, Path.cwd())
        self.rules = home / ".config/deytefiles/blocked-terms.txt"
        self.rules.parent.mkdir(parents=True)
        self.rules.write_text("# local only\n\nprivate.example\n=team\n", encoding="utf-8")
        self.repo = home / "repo"
        self.repo.mkdir()
        self.git("init", "-b", "main")
        self.git("config", "user.name", "Test")
        self.git("config", "user.email", "test@example.com")
        self.git("init", "--bare", "-b", "main", "../origin")
        self.git("remote", "add", "origin", "../origin")
        (self.repo / "file").write_text("initial")
        self.git("add", "file")
        self.git("commit", "-m", "initial")
        self.git("push", "origin", "main")
        self.initial = self.git("rev-parse", "HEAD")

    def git(self, *args):
        return subprocess.check_output(["git", *args], cwd=self.repo, stderr=subprocess.PIPE, timeout=15)

    def sync(self, expected, message=None):
        command = SyncCommand(Namespace(repo_root=self.repo, quiet=True, force=True, message=message))
        log = io.StringIO()
        with patch("cli.commands.sync.sync_packages", return_value=None), \
                contextlib.redirect_stderr(log), contextlib.redirect_stdout(log):
            self.assertEqual(command.execute(), expected, log.getvalue())
        if expected:
            self.assertEqual(self.git("ls-remote", "origin", "refs/heads/main").split()[0],
                             self.initial.strip())
        self.assertNotIn("private.example", log.getvalue().lower())
        return log.getvalue()

    def test_denial_preserves_index_and_hides_content(self):
        (self.repo / "file").write_text("staged")
        self.git("add", "file")
        before = self.git("write-tree")
        (self.repo / "file").write_text("not staged")
        (self.repo / "new file").write_text("first\nhttps://PRIVATE.example/doc")
        log = self.sync(1)
        self.assertIn("new file", log)
        self.assertIn("line 2", log)
        self.assertEqual(self.git("write-tree"), before)
        self.assertEqual(self.git("rev-parse", "HEAD"), self.initial)

    def test_blocked_filename_and_custom_message_are_not_logged(self):
        path = self.repo / "private.example.md"
        path.write_text("safe")
        self.assertIn("filename", self.sync(1))
        path.rename(self.repo / "safe")
        self.assertIn("commit message", self.sync(1, message="private.example"))
        self.assertEqual(self.git("rev-parse", "HEAD"), self.initial)

    def test_branch_and_symlink_targets_are_checked_without_following_links(self):
        (self.repo / "link").symlink_to("private.example")
        self.git("switch", "-c", "private.example")
        self.assertIn("branch name", self.sync(1))
        self.git("switch", "main")
        self.assertIn("link", self.sync(1))
        self.assertEqual(self.git("rev-parse", "HEAD"), self.initial)

    def test_removed_content_in_intermediate_commit_still_blocks_push(self):
        (self.repo / "file").write_text("old TeAm is private")
        self.git("commit", "-am", "intermediate")
        (self.repo / "file").write_text("fixed")
        self.assertIn("Blocked term", self.sync(1))

    def test_outgoing_commit_message_checked_even_after_new_commit(self):
        self.git("commit", "--allow-empty", "-m", "private.example")
        (self.repo / "file").write_text("updated")
        self.assertIn("message", self.sync(1))

    def test_clean_sync_ignores_local_files_and_uses_literal_terms(self):
        (self.repo / ".gitignore").write_text("ignored\n")
        (self.repo / "ignored").write_text("private.example")
        (self.repo / "file").write_text("team-app team2 privateXexample")
        self.sync(0)
        self.assertEqual(self.git("ls-remote", "origin", "refs/heads/main").split()[0],
                         self.git("rev-parse", "HEAD").strip())

    def test_changed_index_cannot_be_committed_under_an_old_check(self):
        guard = SyncGuard(self.repo, load_terms())
        preview = guard.preview("message")
        (self.repo / "file").write_text("changed")
        self.git("add", "file")
        with self.assertRaises(SyncBlocked):
            guard.verify_index(preview)

    def test_unavailable_or_invalid_rules(self):
        for value in (b"\xff", b"\n# only comments\n", b"=\n"):
            self.rules.write_bytes(value)
            with self.assertRaises(SyncBlocked):
                load_terms()
        self.rules.rename(self.rules.with_suffix(".disabled"))
        self.assertIsNone(load_terms())
