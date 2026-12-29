"""Local-only content checks for the sync command."""

import os
import re
import subprocess
import tempfile
from io import BytesIO
from pathlib import Path


class SyncBlocked(Exception):
    """A safe diagnostic that never includes matched text."""


def load_terms():
    path = Path.home() / ".config/deytefiles/blocked-terms.txt"
    try:
        lines = path.read_text(encoding="utf-8-sig").splitlines()
    except FileNotFoundError:
        if path.is_symlink():
            raise SyncBlocked("Broken local blocked-terms link.") from None
        return None
    except (OSError, UnicodeError):
        raise SyncBlocked("Cannot read the local blocked-terms file.") from None

    terms = []
    for number, line in enumerate(lines, 1):
        term = line.strip()
        if not term or term.startswith("#"):
            continue
        if term.startswith("="):
            word = term[1:].strip()
            if not word:
                raise SyncBlocked(f"Empty word on blocked-terms line {number}.")
            terms.append(r"(?<![\w-])" + re.escape(word) + r"(?![\w-])")
        else:
            terms.append(re.escape(term))
    if not terms:
        raise SyncBlocked("The local blocked-terms file contains no rules.")
    return re.compile("|".join(terms), re.IGNORECASE)


class SyncGuard:
    def __init__(self, root, terms):
        self.root = root
        self.terms = terms
        self.checked = set()

    def git(self, *args, env=None, data=None):
        return subprocess.run(
            ["git", *args], cwd=self.root, env=env, input=data,
            check=True, capture_output=True, timeout=300,
        ).stdout

    def check_text(self, text, location):
        match = self.terms.search(text)
        if match:
            line = text.count("\n", 0, match.start()) + 1
            raise SyncBlocked(f"Blocked term in {location}, line {line}.")

    def check_tree(self, tree, label):
        files = {}
        for record in self.git("ls-tree", "-r", "-z", tree).split(b"\0"):
            if not record:
                continue
            meta, name = record.split(b"\t", 1)
            _, kind, oid = meta.split()
            path = os.fsdecode(name)
            self.check_text(path, f"{label} filename")
            if kind == b"blob" and oid not in self.checked:
                files[oid] = path

        if not files:
            return
        output = BytesIO(self.git("cat-file", "--batch", data=b"\n".join(files) + b"\n"))
        for oid, path in files.items():
            header, kind, size = output.readline().split()
            if header != oid or kind != b"blob":
                raise SyncBlocked("Unexpected Git object while checking sync.")
            content = output.read(int(size))
            if output.read(1) != b"\n":
                raise SyncBlocked("Incomplete Git object while checking sync.")
            if b"\0" not in content[:8000]:
                self.check_text(content.decode("utf-8", "replace"), f"{label} {path!r}")
            self.checked.add(oid)

    def preview(self, message):
        self.check_text(message, "commit message")
        with tempfile.TemporaryDirectory() as directory:
            env = dict(os.environ, GIT_INDEX_FILE=str(Path(directory) / "index"))
            self.git("read-tree", "HEAD", env=env)
            self.git("add", "-A", env=env)
            tree = self.git("write-tree", env=env).strip().decode("ascii")
        self.check_tree(tree, "pending")
        return tree

    def verify_index(self, expected):
        if self.git("write-tree").strip().decode("ascii") != expected:
            raise SyncBlocked("Files changed during sync. Review the index and retry.")

    def outgoing(self):
        head = self.git("rev-parse", "HEAD").strip().decode("ascii")
        revisions = self.git("rev-list", head, "--not", "--remotes=origin")
        for revision in revisions.decode("ascii").splitlines():
            label = revision[:10]
            message = self.git("show", "-s", "--format=%B", revision)
            self.check_text(message.decode("utf-8", "replace"), f"{label} message")
            self.check_tree(revision, label)
        return head
