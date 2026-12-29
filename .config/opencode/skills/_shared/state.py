"""Private task files, recovery records and short SQLite transactions."""

import hashlib
import os
import re
import sqlite3
import stat
import tempfile
import unicodedata
import uuid
from contextlib import closing, contextmanager
from dataclasses import KW_ONLY, asdict, dataclass
from pathlib import Path
from typing import NamedTuple

from profiles import validate_name


class Conflict(RuntimeError):
    """Reread the record and reconcile before continuing."""


def write_guard(observation):
    """Validate host evidence. The caller still owns reservation, intent and readback."""
    if observation.get("guarded") is True:
        return True
    local = observation.get("local_guard")
    return (observation.get("guarded") is False and isinstance(local, dict)
            and local.get("recheck") is True and local.get("readback") is True
            and isinstance(local.get("proof"), str) and bool(local["proof"].strip()))


def _component(value):
    if not isinstance(value, str) or not re.fullmatch(r"[^\W_][\w.-]*", value):
        raise ValueError("Expected a single safe path component")
    return value


def identity_key(value: str) -> str:
    """Compare path identities across case and Unicode normalization variants."""
    return unicodedata.normalize("NFD", value.casefold())


def _root(path):
    path = Path(path)
    if not path.is_absolute() or not path.is_dir():
        raise ValueError("Expected an absolute project or workspace directory")
    return str(path.resolve(strict=True))


@dataclass(frozen=True)
class Context:
    profile: str | None
    project: str
    task: str
    run: str
    origin: str
    workspace: Path
    grants: frozenset[str] = frozenset()
    _: KW_ONLY
    source: str = "manual"
    home: Path | None = None
    grant_source: str = ""

    def __post_init__(self):
        if self.profile is not None:
            validate_name(self.profile)
        if _component(self.task).casefold() == "dispatch":
            raise ValueError("Reserved task name")
        _component(self.run)
        if not self.source.strip() or self.origin not in ("manual", "dispatch"):
            raise ValueError("Missing task source or invalid origin")
        object.__setattr__(self, "project", _root(self.project))
        object.__setattr__(self, "workspace", Path(_root(self.workspace)))
        object.__setattr__(self, "grants", frozenset(self.grants))

    @property
    def scope(self):
        return self.profile or f"local:{self.project}"


def serialize(ctx):
    """JSON representation for trusted controller steps, never a service grant."""
    return dict(asdict(ctx), workspace=str(ctx.workspace), grants=sorted(ctx.grants),
                home=str(ctx.home) if ctx.home is not None else None)


def deserialize(data):
    return Context(**{**data, "workspace": Path(data["workspace"]),
                      "home": Path(data["home"]) if data.get("home") else None})


def new_run_id():
    return uuid.uuid4().hex


def _slug(label):
    return re.sub(r"[\W_]+", "-", label.casefold())[:40].strip("-") or "task"


def new_local_task(title):
    return f"{_slug(title)}-{uuid.uuid4().hex}"


def _check_spelling(directory, name):
    # Reject aliases before opening another spelling of the same private path.
    key = identity_key(name)
    if any(entry != name and identity_key(entry) == key for entry in os.listdir(directory)):
        raise ValueError(f"Conflicting spelling of {name}")


def _directory(home, *parts, create=True):
    path = Path(home or Path.home()).resolve(strict=True)
    for index, name in enumerate((".agents", *parts)):
        if index == 2 and parts[0] == "artifacts":
            _check_spelling(path, name)
        path /= name
        if create:
            path.mkdir(mode=0o700, exist_ok=True)
        info = path.lstat()
        if not stat.S_ISDIR(info.st_mode) or info.st_uid != os.getuid() or info.st_mode & 0o022:
            raise ValueError(f"Unsafe directory: {path}")
        if name != ".agents" and info.st_mode & 0o077:
            path.chmod(0o700)
    return path


def _check_file(path):
    try:
        info = path.lstat()
    except FileNotFoundError:
        return
    if not stat.S_ISREG(info.st_mode) or info.st_uid != os.getuid() or info.st_nlink != 1:
        raise ValueError(f"Unsafe file: {path}")
    if info.st_mode & 0o077:
        path.chmod(0o600)


def _database(profile, home):
    name = "local" if profile is None else validate_name(profile)
    directory = _directory(home, "state")
    path = directory / f"{name}.sqlite"
    _check_spelling(directory, path.name)
    for suffix in ("", "-journal", "-wal", "-shm"):
        _check_file(directory / (path.name + suffix))
    os.close(os.open(path, os.O_CREAT | os.O_NOFOLLOW, 0o600))
    if path.name not in os.listdir(directory):
        raise ValueError("Profile spelling changed during creation")
    return path


def connect(profile, *, home=None):
    """Return a private connection without an active transaction. Caller closes it."""
    db = sqlite3.connect(_database(profile, home))
    try:
        db.executescript("""
            CREATE TABLE IF NOT EXISTS tasks (
                scope TEXT, task TEXT, task_key TEXT NOT NULL, source TEXT, project TEXT,
                version TEXT DEFAULT '', summary TEXT DEFAULT '', previous TEXT DEFAULT '',
                writer INTEGER DEFAULT 0, PRIMARY KEY (scope, task), UNIQUE (scope, task_key)
            );
            CREATE TABLE IF NOT EXISTS runs (
                id INTEGER PRIMARY KEY, scope TEXT, task TEXT, run TEXT, run_key TEXT NOT NULL,
                workspace TEXT, revision TEXT, pr TEXT, proof TEXT, released INTEGER DEFAULT 0,
                UNIQUE (scope, task, run_key)
            );
            CREATE TABLE IF NOT EXISTS reservations (
                scope TEXT, target TEXT, task TEXT, run TEXT, owner TEXT,
                PRIMARY KEY (scope, target)
            );
            CREATE TABLE IF NOT EXISTS actions (
                scope TEXT, target TEXT, operation TEXT, version TEXT, item TEXT,
                owner TEXT, outcome TEXT, proof TEXT,
                PRIMARY KEY (scope, target, operation, version, item)
            );
        """)
        return db
    except Exception:
        db.close()
        raise


@contextmanager
def _transaction(ctx, *, link_pr=False):
    with closing(connect(ctx.profile, home=ctx.home)) as db, db:
        if link_pr and ctx.profile:
            db.execute("ATTACH DATABASE ? AS registry", (str(_database(None, ctx.home)),))
        db.execute("BEGIN IMMEDIATE")
        if link_pr:
            registry = "registry" if ctx.profile else "main"
            db.execute(f"CREATE TABLE IF NOT EXISTS {registry}.pr_links (pr TEXT PRIMARY KEY, scope TEXT)")
            db.execute(f"""CREATE TABLE IF NOT EXISTS {registry}.pr_tasks (
                pr TEXT PRIMARY KEY, scope TEXT, project TEXT, source TEXT, task TEXT)""")
        yield db


@contextmanager
def transaction(ctx):
    """Serialize a short state transition for a registered task and run."""
    with _transaction(ctx) as db:
        _require_run(db, ctx)
        yield db


def _task_parts(ctx):
    if ctx.profile:
        return ("artifacts", ctx.profile, ctx.task)
    digest = hashlib.sha256(ctx.project.encode()).hexdigest()[:16]
    return ("artifacts", "local", f"{_slug(Path(ctx.project).name)}-{digest}", ctx.task)


def task_dir(ctx):
    with _transaction(ctx) as db:
        _require_task(db, ctx)
    return _directory(ctx.home, *_task_parts(ctx), create=False)


def open_dispatch(profile, run, *, home=None):
    directory = _directory(home, "artifacts", validate_name(profile), "dispatch")
    path = directory / _component(run)
    _check_spelling(directory, run)
    path.mkdir(mode=0o700)
    return path


def _identity(ctx):
    return ctx.scope, ctx.task, ctx.run


def _require_task(db, ctx):
    saved = db.execute("SELECT task, source, project FROM tasks WHERE scope=? AND task=?",
                       (ctx.scope, ctx.task)).fetchone()
    if saved != (ctx.task, ctx.source, ctx.project):
        raise ValueError("Task key belongs to a different source or project")


def _bind_task(db, ctx):
    db.execute("""
        INSERT OR IGNORE INTO tasks (scope, task, task_key, source, project) VALUES (?, ?, ?, ?, ?)
    """, (ctx.scope, ctx.task, identity_key(ctx.task), ctx.source, ctx.project))
    _require_task(db, ctx)


def bind_tasks(contexts):
    """Check all ticket bindings in one transaction before consulting cached decisions."""
    contexts = tuple(contexts)
    if not contexts:
        return
    first = contexts[0]
    with _transaction(first) as db:
        for ctx in contexts:
            if ctx.profile != first.profile or ctx.home != first.home:
                raise ValueError("Expected one profile database for the batch")
            _bind_task(db, ctx)


def _require_run(db, ctx, *, writing=False):
    _require_task(db, ctx)
    row = db.execute("SELECT id, workspace, released FROM runs WHERE scope=? AND task=? AND run=?",
                     _identity(ctx)).fetchone()
    if not row:
        raise FileNotFoundError(ctx.run)
    if row[1] != str(ctx.workspace):
        raise ValueError("Workspace changed. Recheck the task in a new run.")
    if writing and row[2]:
        raise Conflict("This run released the task")
    return row[0]


def open_run(ctx):
    with _transaction(ctx) as db:
        _bind_task(db, ctx)
        result = db.execute("""
            INSERT OR IGNORE INTO runs (scope, task, run, run_key, workspace) VALUES (?, ?, ?, ?, ?)
        """, (*_identity(ctx), identity_key(ctx.run), str(ctx.workspace)))
        if not result.rowcount:
            saved = db.execute("SELECT run FROM runs WHERE scope=? AND task=? AND run_key=?",
                               (ctx.scope, ctx.task, identity_key(ctx.run))).fetchone()
            if saved != (ctx.run,):
                raise ValueError("Conflicting spelling of the run ID")
            raise FileExistsError(ctx.run)
        directory = _directory(ctx.home, *_task_parts(ctx), "runs") / ctx.run
        directory.mkdir(mode=0o700)
        return directory


def resume_run(ctx):
    with _transaction(ctx) as db:
        _require_run(db, ctx)
    return _directory(ctx.home, *_task_parts(ctx), "runs", ctx.run, create=False)


def _sync_summary(db, ctx):
    """Repair a missing or interrupted copy, preserving unexpected file edits."""
    version, text, previous, writer = db.execute(
        "SELECT version, summary, previous, writer FROM tasks WHERE scope=? AND task=?",
        (ctx.scope, ctx.task),
    ).fetchone()
    path = _directory(ctx.home, *_task_parts(ctx), create=False) / "summary.md"
    _check_file(path)
    current = path.read_bytes() if path.exists() else None
    if current is not None and (not version or current != text.encode()):
        if not previous or hashlib.sha256(current).hexdigest() != previous:
            raise Conflict("Edited summary. Reconcile with the saved task before writing.")
    if version and current != text.encode():
        with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as copy:
            copy.write(text.encode())
        try:
            os.replace(copy.name, path)
        finally:
            Path(copy.name).unlink(missing_ok=True)
    if previous:
        db.execute("UPDATE tasks SET previous='' WHERE scope=? AND task=?", (ctx.scope, ctx.task))
    return version, text, writer


def read_summary(ctx):
    with _transaction(ctx) as db:
        _require_run(db, ctx)
        version, text, _ = _sync_summary(db, ctx)
        return version, text


def record_summary(ctx, expected_version, text):
    if not text.strip():
        raise ValueError("Empty summary")
    version = uuid.uuid4().hex
    with _transaction(ctx) as db:
        run = _require_run(db, ctx, writing=True)
        controller = db.execute("SELECT run FROM reservations WHERE scope=? AND target=? AND task=?",
                                (ctx.scope, ctx.task, ctx.task)).fetchone()
        if controller and controller != (ctx.run,):
            raise Conflict("Another run owns the task")
        saved, old, writer = _sync_summary(db, ctx)
        if saved != expected_version or (not controller and writer > run):
            raise Conflict("Summary version or writer has changed")
        db.execute("""
            UPDATE tasks SET version=?, summary=?, previous=?, writer=? WHERE scope=? AND task=?
        """, (version, text, hashlib.sha256(old.encode()).hexdigest() if saved else "",
              run, ctx.scope, ctx.task))
    # Commit the recovery record before replacing the visible file. A newer
    # controller may already own the next version when we take the lock again.
    read_summary(ctx)
    return version


def record_check(ctx, revision, pr, proof):
    if not revision.strip() or not proof.strip():
        raise ValueError("Check requires a revision and evidence")
    with _transaction(ctx) as db:
        run = _require_run(db, ctx)
        db.execute("UPDATE runs SET revision=?, pr=?, proof=? WHERE id=?", (revision, pr, proof, run))


def check_proof(ctx, revision, pr):
    with _transaction(ctx) as db:
        run = _require_run(db, ctx)
        row = db.execute("SELECT proof FROM runs WHERE id=? AND revision=? AND pr=?",
                         (run, revision, pr)).fetchone()
        return row[0] if row else None


def _bind_pr(db, ctx, pr):
    registry = "registry" if ctx.profile else "main"
    identity = (ctx.scope, ctx.project, ctx.source, ctx.task)
    saved = db.execute(f"SELECT scope FROM {registry}.pr_links WHERE pr=?", (pr,)).fetchone()
    linked = db.execute(f"SELECT scope,project,source,task FROM {registry}.pr_tasks WHERE pr=?",
                        (pr,)).fetchone()
    if (saved and saved != (ctx.scope,)) or (linked and linked != identity):
        return False
    _require_run(db, ctx)
    db.execute(f"INSERT OR IGNORE INTO {registry}.pr_links VALUES (?,?)", (pr, ctx.scope))
    db.execute(f"INSERT OR IGNORE INTO {registry}.pr_tasks VALUES (?,?,?,?,?)", (pr, *identity))
    return True


def link_pr(ctx, pr):
    if not pr.strip():
        raise ValueError("Missing canonical PR")
    with _transaction(ctx, link_pr=True) as db:
        if not _bind_pr(db, ctx, pr):
            raise Conflict("The PR is already bound to another task or profile")


def linked_task(pr, *, home=None):
    with closing(connect(None, home=home)) as db:
        if not db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='pr_tasks'").fetchone():
            return None
        return db.execute("SELECT scope,project,source,task FROM pr_tasks WHERE pr=?", (pr,)).fetchone()


def _reserve(ctx, target, *, pr=False):
    if not target.strip():
        raise ValueError("Missing canonical target ID")
    with _transaction(ctx, link_pr=pr) as db:
        if pr and not _bind_pr(db, ctx, target):
            return ""
        run = _require_run(db, ctx)
        owner = uuid.uuid4().hex
        result = db.execute("INSERT OR IGNORE INTO reservations VALUES (?, ?, ?, ?, ?)",
                            (ctx.scope, target, ctx.task, ctx.run, owner))
        if not result.rowcount:
            return ""
        if not pr:
            db.execute("UPDATE runs SET released=0 WHERE id=?", (run,))
        return owner


def pr_scope(pr, *, home=None):
    """Look up the previously verified scope before choosing a profile."""
    with closing(connect(None, home=home)) as db:
        if not db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='pr_links'").fetchone():
            return None
        row = db.execute("SELECT scope FROM pr_links WHERE pr=?", (pr,)).fetchone()
        return row[0] if row else None


def acquire_pr(ctx, pr):
    return _reserve(ctx, pr, pr=True)


def pr_owner(ctx, pr):
    with transaction(ctx) as db:
        row = db.execute("SELECT owner FROM reservations WHERE scope=? AND target=? AND task=? AND run=?",
                         (ctx.scope, pr, ctx.task, ctx.run)).fetchone()
        return row[0] if row else ""


def acquire_task(ctx):
    """Claim the task for local work. Queue admission is checked by dispatch."""
    return _reserve(ctx, ctx.task)


def task_owner(ctx):
    """Recover a claim only for the same registered run and workspace."""
    with _transaction(ctx) as db:
        _require_run(db, ctx)
        row = db.execute("SELECT owner FROM reservations WHERE scope=? AND target=? AND task=? AND run=?",
                         (ctx.scope, ctx.task, ctx.task, ctx.run)).fetchone()
        return row[0] if row else ""


def _release(db, ctx, target, owner):
    result = db.execute("""
        DELETE FROM reservations WHERE scope=? AND target=? AND task=? AND run=? AND owner=?
    """, (ctx.scope, target, ctx.task, ctx.run, owner))
    if not result.rowcount:
        raise Conflict("Reservation changed")


def release_pr(ctx, pr, owner):
    with transaction(ctx) as db:
        _release(db, ctx, pr, owner)


def release_owned_task(db, ctx, owner):
    """Release a slot atomically with the assignment's terminal outcome."""
    run = _require_run(db, ctx)
    _release(db, ctx, ctx.task, owner)
    db.execute("UPDATE runs SET released=1 WHERE id=?", (run,))


def release_task(ctx, owner):
    with _transaction(ctx) as db:
        release_owned_task(db, ctx, owner)


class ActionKey(NamedTuple):
    scope: str
    target: str
    operation: str
    version: str
    item: str


_ACTIONS = {
    "launch_solve", "handoff_chat", "ticket_draft", "ticket_send", "ticket_transition", "commit", "push",
    "pr_draft", "pr_republish", "checks", "checks_on_demand", "review_draft", "resolve_thread",
    "delete_own_draft", "neuroreview", "timer", "knowledge_write",
}


def _owns(db, ctx, key, owner):
    if key.scope != ctx.scope or not owner or not all(part.strip() for part in key):
        return False
    _require_run(db, ctx)
    return db.execute("""
        SELECT 1 FROM reservations WHERE scope=? AND target=? AND task=? AND run=? AND owner=?
    """, (ctx.scope, key.target, ctx.task, ctx.run, owner)).fetchone() is not None


def _receipt(db, key):
    return db.execute("""
        SELECT outcome, proof FROM actions
        WHERE scope=? AND target=? AND operation=? AND version=? AND item=?
    """, key).fetchone()


def receipt(ctx, key):
    """Report persisted evidence without reauthorizing an interrupted action."""
    with _transaction(ctx) as db:
        _require_run(db, ctx)
        saved = _receipt(db, key) if ctx.scope == key.scope else None
        if saved and saved[0] == "perform":
            return "reconcile", saved[1]
        return saved


def begin_action(ctx, key, owner):
    """The host supplies current, scoped grants before every attempt."""
    if (ctx.grant_source not in ("request", "automation")
            or key.operation not in _ACTIONS or key.operation not in ctx.grants):
        return "denied"
    with _transaction(ctx) as db:
        if not _owns(db, ctx, key, owner):
            return "denied"
        previous = _receipt(db, key)
        if previous and previous[0] == "confirmed":
            return "confirmed"
        outcome = "perform" if not previous or previous[0] == "absent" else "reconcile"
        db.execute("""
            INSERT INTO actions VALUES (?, ?, ?, ?, ?, ?, ?, '')
            ON CONFLICT DO UPDATE SET owner=excluded.owner, outcome=excluded.outcome
        """, (*key, owner, outcome))
        return outcome


def finish_action(ctx, key, owner, outcome, proof):
    if outcome not in ("confirmed", "absent", "unknown") or not proof.strip():
        raise ValueError("Expected an outcome with a response or readback reference")
    with _transaction(ctx) as db:
        if not _owns(db, ctx, key, owner):
            raise Conflict("Reservation changed")
        result = db.execute("""
            UPDATE actions SET outcome=?, proof=?
            WHERE scope=? AND target=? AND operation=? AND version=? AND item=?
                AND owner=? AND outcome IN ('perform', 'reconcile')
        """, (outcome, proof, *key, owner))
        if not result.rowcount:
            raise Conflict("Action was never started or already completed")
