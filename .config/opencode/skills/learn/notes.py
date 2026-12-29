"""Guard one verified, reusable lesson. The host chooses the scoped note service."""

import hashlib
import os
import re
import stat
import uuid
from contextlib import ExitStack, contextmanager
from dataclasses import KW_ONLY, dataclass
from difflib import unified_diff
from pathlib import Path

import state
from profiles import validate_name


@dataclass(frozen=True)
class Lesson:
    source: str
    topic: str
    text: str
    evidence: str
    _: KW_ONLY
    verified: bool
    reusable: bool
    significant: bool
    quiet: bool = False
    repeat: bool = False


@dataclass(frozen=True)
class Note:
    text: str
    link: str
    version: str | None


@dataclass(frozen=True)
class Result:
    status: str
    reason: str = ""
    diff: str = ""
    link: str = ""


def _digest(text):
    return hashlib.sha256(text.encode()).hexdigest()


class _Markdown:
    """Exclusive creation only. A plain file has no whole-note update guard."""

    def __init__(self, ctx):
        self.home = Path(ctx.home or Path.home()).resolve(strict=True)

    def link(self, scope, topic):
        return (self.home / ".agents/knowledge" / scope / f"{topic}.md").as_uri()

    @contextmanager
    def _folder(self, scope, create=False):
        flags = os.O_DIRECTORY | os.O_NOFOLLOW | os.O_RDONLY
        with ExitStack() as stack:
            fd = os.open(self.home, flags)
            stack.callback(os.close, fd)
            for name in (".agents", "knowledge", *scope.split("/")):
                if create:
                    try:
                        os.mkdir(name, 0o700, dir_fd=fd)
                    except FileExistsError:
                        pass
                fd = os.open(name, flags, dir_fd=fd)
                stack.callback(os.close, fd)
                info = os.fstat(fd)
                if info.st_uid != os.getuid() or info.st_mode & 0o022:
                    raise PermissionError("Unsafe knowledge directory")
            yield fd

    def read(self, scope, topic):
        try:
            with self._folder(scope) as folder:
                fd = os.open(f"{topic}.md", os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=folder)
                with os.fdopen(fd, "rb") as file:
                    info = os.fstat(fd)
                    if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1 or info.st_uid != os.getuid():
                        raise PermissionError("Unsafe knowledge file")
                    return Note(file.read().decode(), self.link(scope, topic), None)
        except FileNotFoundError:
            return None

    def compare_and_swap(self, scope, topic, expected, text):
        if expected is not None:
            raise ValueError("Markdown only supports creation")
        with self._folder(scope, create=True) as folder:
            try:
                fd = os.open(f"{topic}.md", os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600, dir_fd=folder)
            except FileExistsError:
                return False
            with os.fdopen(fd, "wb") as file:
                file.write(text.encode())
            return True


def _proposal(reason, lesson, original="", status="proposal"):
    lines = unified_diff(original.splitlines(keepends=True), lesson.text.splitlines(keepends=True),
                         fromfile=lesson.topic, tofile=lesson.topic)
    diff = "".join(line if line.endswith("\n") else line + "\n\\ No newline at end of file\n" for line in lines)
    return Result(status, reason, diff)


def _feedback(ctx, lesson, *, reject=False):
    key = ctx.scope, lesson.topic, _digest(lesson.evidence.strip())
    with state.transaction(ctx) as db:
        db.execute("""CREATE TABLE IF NOT EXISTS learn_declined (
            scope TEXT, topic TEXT, evidence TEXT, PRIMARY KEY(scope, topic, evidence))""")
        if reject:
            db.execute("INSERT OR IGNORE INTO learn_declined VALUES (?, ?, ?)", key)
        return db.execute("SELECT 1 FROM learn_declined WHERE scope=? AND topic=? AND evidence=?", key).fetchone()


def decline(ctx, lesson):
    """Record an explicit refusal across tasks, including rewordings of the same evidence."""
    _feedback(ctx, lesson, reject=True)


def can_offer(ctx, lesson):
    if (lesson.source not in ("manual", "solve", "debug", "research", "refine")
            or lesson.verified is not True or lesson.reusable is not True
            or lesson.significant is not True or lesson.quiet is not False or lesson.repeat is not False
            or not lesson.text.strip() or not lesson.evidence.strip()):
        return False
    if not re.fullmatch(r"[a-z0-9]+(?:-[a-z0-9]+)*", lesson.topic) or "<!-- learn:" in lesson.text:
        raise ValueError("Use a stable topic slug and plain lesson text")
    return not _feedback(ctx, lesson)


def _ownership(ctx, topic, record=None):
    key = ctx.scope, topic
    with state.transaction(ctx) as db:
        db.execute("""CREATE TABLE IF NOT EXISTS learn_fragments (
            scope TEXT, topic TEXT, link TEXT, fragment TEXT, digest TEXT, PRIMARY KEY(scope, topic))""")
        if record:
            db.execute("INSERT OR REPLACE INTO learn_fragments VALUES (?, ?, ?, ?, ?)", (*key, *record))
        return db.execute("SELECT link, fragment, digest FROM learn_fragments WHERE scope=? AND topic=?", key).fetchone()


def _save(ctx, owner, lesson, store, scope, inherited, before, link, body, record):
    topic = lesson.topic
    version = before.version if before else None
    guard = f"version:{version}" if before else "absent"
    key = state.ActionKey(ctx.scope, ctx.task, "knowledge_write", guard, link)
    try:
        current = store.read(scope, topic)
        duplicate = before is None and any(store.read(area, topic) is not None for area in inherited)
    except (OSError, UnicodeError):
        return _proposal("Cannot verify current note", lesson)
    if not can_offer(ctx, lesson):
        return Result("skipped")
    if current != before:
        return _proposal("Changed since lookup", lesson, status="conflict")
    if duplicate:
        return _proposal("Topic appeared in an inherited area", lesson, status="conflict")
    decision = state.begin_action(ctx, key, owner)
    if decision != "perform":
        return _proposal(f"Write withheld ({decision})", lesson)
    try:
        written = store.compare_and_swap(scope, topic, version, body)
        saved = store.read(scope, topic)
    except (OSError, UnicodeError):
        written = saved = None
    if written is False:
        state.finish_action(ctx, key, owner, "absent", link)
        return _proposal("Whole-note version changed", lesson, status="conflict")
    if written is not True or not saved or saved.link != link or saved.text != body:
        state.finish_action(ctx, key, owner, "unknown", link)
        return _proposal("Reconcile the uncertain write before retrying", lesson, status="unknown")
    state.finish_action(ctx, key, owner, "confirmed", link)
    _ownership(ctx, topic, record)
    return Result("saved", link=link)


def learn(ctx, lesson, *, parent=None, store=None):
    if not can_offer(ctx, lesson):
        return Result("skipped")
    if parent and (not ctx.profile or parent.casefold() == ctx.profile.casefold()):
        raise ValueError("Expected the selected profile's distinct parent")
    scope = f"profiles/{ctx.profile}" if ctx.profile else f"local/{_digest(ctx.project)[:16]}"
    inherited = ["common"]
    if parent:
        inherited.append(f"profiles/{validate_name(parent)}")
    if store is None:
        store = _Markdown(ctx)
    topic = lesson.topic
    link = store.link(scope, topic)
    try:
        matches = [store.read(area, topic) for area in inherited]
        before = store.read(scope, topic)
    except (OSError, UnicodeError):
        return _proposal("Cannot verify the scoped search", lesson)
    if not can_offer(ctx, lesson):
        return Result("skipped")
    if any(matches):
        return _proposal("Topic also found outside the active scope", lesson)
    known = _ownership(ctx, topic)
    if not link or (before and before.link != link) or (known and known[0] != link):
        return _proposal("Unverified destination", lesson)
    if bool(known) != bool(before):
        return _proposal("Unknown ownership or missing note", lesson)

    fragment = known[1] if known else uuid.uuid4().hex
    start, end = f"<!-- learn:{fragment} -->\n", f"\n<!-- learn:/{fragment} -->"
    body = start + lesson.text + end
    record = (link, fragment, _digest(body))
    if before:
        prefix, opening, tail = before.text.partition(start)
        previous, closing, suffix = tail.partition(end)
        if (before.text.count("<!-- learn:") != 2 or not opening or not closing
                or (prefix and not prefix.endswith("\n")) or (suffix and not suffix.startswith(("\r\n", "\n")))):
            return _proposal("Ambiguous fragment boundaries", lesson)
        if _digest(opening + previous + closing) != known[2]:
            return _proposal("Fragment edited by hand", lesson, status="conflict")
        if lesson.text == previous:
            return Result("skipped")
        if not before.version or not before.version.strip():
            return _proposal("No whole-note version guard", lesson, previous)
        body = prefix + body + suffix
    else:
        body += "\n"

    if not callable(getattr(store, "compare_and_swap", None)):
        return _proposal("No conditional write available", lesson)
    owner = state.acquire_task(ctx)
    if not owner:
        return _proposal("Task already claimed", lesson)
    try:
        return _save(ctx, owner, lesson, store, scope, inherited, before, link, body, record)
    finally:
        state.release_task(ctx, owner)
