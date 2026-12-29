"""Private assessments for one profile. No host capabilities or external writes."""

import hashlib
import json
import re
import sqlite3
import unicodedata
from contextlib import closing
from pathlib import Path


FIELDS = ("key", "summary", "requirements", "assignment", "work", "comments", "dependencies", "related")
IDENTITY = ("key", "version", "assignment", "work")
DECISION = {*IDENTITY, "decision", "scope", "reason", "next"}
MAX_DIFF_LINES = 500
TAKEOVER = re.compile(
    r"(?:забей[,!.: —–-]+)?(?:я )?"
    r"(?:сама? (?:это )?сделаю(?: (?:эту )?задачу)?|сделаю(?: (?:эту )?задачу)? сама?)[.!…]*"
)


def _text(value):
    if not isinstance(value, str) or not value.strip() or "\0" in value:
        raise ValueError("Expected a nonempty string")
    return value


def _component(value):
    if not re.fullmatch(r"[^\W_][\w.-]*", _text(value)):
        raise ValueError("Expected a safe identifier")
    return value


def _key(value):
    if _component(value).casefold() == "dispatch":
        raise ValueError("Reserved task identifier")
    return value


def _identity(key):
    return unicodedata.normalize("NFD", key.casefold())


def _rows(value):
    if not isinstance(value, list) or not all(isinstance(row, dict) for row in value):
        raise ValueError("Expected a list of objects")
    return value


def _strings(value):
    if not isinstance(value, list):
        raise ValueError("Expected a list of strings")
    return [_text(entry) for entry in value]


def _version(item):
    content = {field: item.get(field) for field in FIELDS}
    raw = json.dumps(content, sort_keys=True, ensure_ascii=False).encode()
    return hashlib.sha256(raw).hexdigest()


def _normalize(row):
    item = {field: _text(row.get(field)) for field in ("summary", "requirements", "assignment", "status", "work")}
    item["key"] = _key(row.get("key"))
    if item["work"] not in ("free", "busy", "unknown"):
        raise ValueError("Invalid ownership")
    item["comments"] = []
    for comment in _rows(row.get("comments")):
        actor = comment.get("actor")
        text = _text(comment.get("text"))
        if actor == "human":
            item["comments"].append({"actor": actor, "text": text})
            if (comment.get("author") == item["assignment"]
                    and comment.get("editor", comment["author"]) == comment["author"]
                    and isinstance(comment.get("id"), str) and comment["id"].strip()
                    and TAKEOVER.fullmatch(" ".join(text.casefold().split()))):
                item.setdefault("operator_comment", _text(comment["id"]))
        elif actor != "dispatch":
            raise ValueError("Unknown comment author")
    for field in ("dependencies", "related"):
        item[field] = _strings(row.get(field))
    item["version"] = _version(item)
    return item


def snapshot(path: Path, ticket: str = ""):
    data = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict) or data.get("complete") is not True:
        raise ValueError("Incomplete backlog")
    source = _component(data.get("source"))
    operator = _text(data.get("operator"))
    pages = _rows(data.get("pages"))
    seen = set()
    cursors = set()
    cursor = None
    items = {}
    for page in pages:
        if not {"cursor", "next"} <= page.keys() or page["cursor"] != cursor or cursor in cursors:
            raise ValueError("Broken page chain")
        cursors.add(cursor)
        cursor = page["next"]
        if cursor is not None:
            _text(cursor)
        for row in _rows(page.get("items")):
            item = _normalize(row)
            key = item["key"]
            if _identity(key) in seen:
                raise ValueError(f"Duplicate ticket: {key}")
            seen.add(_identity(key))
            if item["assignment"] == operator and item["status"] in ("open", "in_progress"):
                if not ticket or ticket == key:
                    items[key] = item
    if not pages or cursor is not None or (ticket and ticket not in items):
        raise ValueError("Incomplete backlog or requested ticket missing")
    return source, items


def _index(rows):
    items = {_key(row.get("key")): row for row in _rows(rows)}
    if len({_identity(key) for key in items}) != len(rows):
        raise ValueError("Duplicate ticket")
    return items


def within_limit(result):
    estimate = result.get("estimated_lines")
    return type(estimate) is int and 0 < estimate <= MAX_DIFF_LINES


def size_skip(result):
    estimate = result.get("estimated_lines")
    return (result.get("skip_reason") == "size" and result["decision"] == "skip"
            and result["work"] == "free" and bool(result.get("reply"))
            and "estimated_lines" in result
            and (estimate is None or (type(estimate) is int and estimate > MAX_DIFF_LINES)))


def _validate(item, result):
    if set(result) - {"estimated_lines", "reply", "skip_reason"} != DECISION or any(
            _text(result[field]) != item.get(field) for field in IDENTITY):
        raise ValueError("Assessment does not match the ticket")
    if (item.get("status") not in ("open", "in_progress") or _version(item) != item["version"]
            or result["decision"] not in ("ready", "clarify", "blocked", "skip")):
        raise ValueError("Changed ticket or invalid decision")
    _text(result["reason"])
    _text(result["next"])
    if "skip_reason" in result and not size_skip(result):
        raise ValueError("A size skip needs free work, a public reply and an oversized or unbounded estimate")
    if "reply" in result:
        _text(result["reply"])
        if result["decision"] not in ("skip", "blocked") or result["work"] != "free":
            raise ValueError("A result reply requires unclaimed, deferred work")
    scope = _strings(result["scope"])
    for path in scope:
        if (path != path.strip() or path.startswith("~") or re.search(r"[\\:*?\[\]\x00-\x1f]", path)
                or any(part in ("", ".", "..") for part in path.split("/"))):
            raise ValueError("Expected a repository-relative scope")
    if result["decision"] == "ready" and within_limit(result) and (result["work"] != "free" or not scope):
        raise ValueError("Ready requires unclaimed work and a known scope")


def limit_decision(result):
    estimate = result.get("estimated_lines")
    known = type(estimate) is int and estimate > 0
    if result["decision"] == "skip" or within_limit(result):
        return result
    if not known and result["decision"] != "ready":
        return result
    if result["decision"] == "clarify" and result["work"] == "free":
        result = dict(result, reply=result["next"])
    size = f"up to {estimate} lines" if known else "no reliable upper bound"
    return dict(result, decision="skip", estimated_lines=estimate if known else None,
                reason=f"Estimated diff: {size} (limit {MAX_DIFF_LINES}). {result['reason']}",
                next="Reassess after narrowing the scope or establishing a reliable upper bound.")


def ensure_skips(db):
    db.execute("""CREATE TABLE IF NOT EXISTS dispatch_skips (
        source TEXT, identity TEXT, key TEXT, version TEXT, run TEXT, result TEXT,
        PRIMARY KEY (source, identity))""")


def skipped_keys(db):
    ensure_skips(db)
    return [dict(source=source, key=key) for source, key in
            db.execute("SELECT source, key FROM dispatch_skips ORDER BY source, key")]


class Backlog:
    def __init__(self, db: sqlite3.Connection, source: str):
        self.db = db
        self.source = _component(source)
        ensure_skips(db)
        db.execute("""CREATE TABLE IF NOT EXISTS dispatch_assessments (
            source TEXT, identity TEXT, key TEXT, version TEXT, run TEXT, result TEXT, complete INTEGER NOT NULL,
            PRIMARY KEY (source, identity))""")
        db.execute("""CREATE TABLE IF NOT EXISTS dispatch_pilot (
            source TEXT, identity TEXT, item TEXT, PRIMARY KEY (source, identity))""")
        db.execute("""CREATE TABLE IF NOT EXISTS dispatch_notices (
            source TEXT, identity TEXT, version TEXT, kind TEXT, key TEXT, run TEXT, recovery TEXT,
            PRIMARY KEY (source, identity, version, kind))""")

    def remember_skips(self, items, run):
        """Only verified source comments can take a ticket out of the queue permanently."""
        with self.db:
            self.db.execute("BEGIN IMMEDIATE")
            for key, item in items.items():
                if "operator_comment" not in item:
                    continue
                result = {field: item[field] for field in IDENTITY}
                result.update(decision="skip", scope=[], operator_comment=item["operator_comment"],
                              reason="The operator took over this ticket.", next="Permanently excluded from dispatch.")
                self.db.execute("INSERT OR IGNORE INTO dispatch_skips VALUES (?, ?, ?, ?, ?, ?)",
                                (self.source, _identity(key), key, item["version"], _text(run), json.dumps(result)))

    def new_skips(self, run):
        return [row[0] for row in self.db.execute(
            "SELECT key FROM dispatch_skips WHERE source=? AND run=? ORDER BY key", (self.source, run))]

    def _saved(self, key):
        row = self.db.execute(
            "SELECT version, run, result, 1 FROM dispatch_skips WHERE source=? AND identity=?",
            (self.source, _identity(key)),
        ).fetchone()
        if not row:
            row = self.db.execute(
                "SELECT version, run, result, complete FROM dispatch_assessments WHERE source=? AND identity=?",
                (self.source, _identity(key)),
            ).fetchone()
        if not row:
            return None, None, None, None
        version, run, raw, complete = row
        result = json.loads(raw)
        if result["key"] != key:
            raise ValueError("Ticket spelling conflicts with an existing assessment")
        return version, run, result, complete

    def result(self, key):
        return self._saved(key)[2]

    def pilot(self, key):
        row = self.db.execute(
            "SELECT item FROM dispatch_pilot WHERE source=? AND identity=?", (self.source, _identity(key))
        ).fetchone()
        return json.loads(row[0]) if row else None

    @staticmethod
    def _claimed(legacy):
        return legacy and (legacy["claim"] or legacy["thread"])

    def pending(self, items, refresh=False):
        batch = []
        for key, item in items.items():
            previous, run, saved, complete = self._saved(key)
            if saved and "operator_comment" in saved:
                continue
            legacy = self.pilot(key)
            unchanged = complete and all(item[field] == saved[field] for field in IDENTITY)
            if unchanged and saved["decision"] == "ready" and not within_limit(saved):
                unchanged = False
            if (unchanged and not refresh) or self._claimed(legacy):
                continue
            row = dict(item, previous_version=previous, previous_run=run, previous_complete=complete)
            if previous is None and legacy:
                row["pilot"] = legacy
            batch.append(row)
        return batch

    def record(self, pending, decisions, run, *, staged=False):
        _text(run)
        batch, answers = _index(pending), _index(decisions)
        if batch.keys() != answers.keys():
            raise ValueError("Decisions must match the pending batch")
        with self.db:
            self.db.execute("BEGIN IMMEDIATE")
            for key, item in batch.items():
                answer = answers[key]
                _validate(item, answer)
                answer = limit_decision(answer)
                version, owner, saved, complete = self._saved(key)
                if saved and "operator_comment" in saved:
                    raise ValueError("Operator took over the ticket")
                if self._claimed(self.pilot(key)):
                    raise ValueError("Reconcile the existing claim first")
                if owner == run and saved == answer:
                    continue
                previous = (item.get("previous_version"), item.get("previous_run"), item.get("previous_complete"))
                if owner == run or (version, owner, complete) != previous:
                    raise ValueError("Stale assessment")
                self.db.execute(
                    "INSERT OR REPLACE INTO dispatch_assessments VALUES (?, ?, ?, ?, ?, ?, ?)",
                    (self.source, _identity(key), key, item["version"], run, json.dumps(answer), not staged),
                )

    def confirm(self, keys: list[str], run: str):
        """Mark this batch complete only after all of its task artifacts were saved."""
        expected = {_key(key) for key in _strings(keys)}
        with self.db:
            self.db.execute("BEGIN IMMEDIATE")
            current = self.db.execute(
                "SELECT key FROM dispatch_assessments WHERE source=? AND run=?", (self.source, _text(run)),
            )
            if len(expected) != len(keys) or expected != {row[0] for row in current}:
                raise ValueError("Stale or partial assessment confirmation")
            if any(self._claimed(self.pilot(key)) for key in keys):
                raise ValueError("Reconcile the existing claim first")
            self.db.execute(
                "UPDATE dispatch_assessments SET complete=1 WHERE source=? AND run=?", (self.source, run),
            )

    def ready(self, items):
        ready = []
        for key, item in items.items():
            _, _, result, complete = self._saved(key)
            if (complete and result["decision"] == "ready" and within_limit(result) and item["work"] == "free"
                    and all(item[field] == result[field] for field in IDENTITY) and not self._claimed(self.pilot(key))):
                ready.append(key)
        return sorted(ready)

    def import_pilot(self, profile: Path, project: Path):
        """Read an explicit offline copy. Pilot versions lack assignment and verified scope."""
        if profile.is_symlink() or profile.with_suffix(".sqlite").is_symlink():
            raise ValueError("Expected a pilot copy")
        settings = json.loads(profile.read_text(encoding="utf-8"))
        if not isinstance(settings, dict) or settings.get("source") != self.source:
            raise ValueError("Pilot source mismatch")
        repo = Path(_text(settings.get("repo"))).expanduser()
        if not repo.is_absolute() or not project.is_dir() or repo.resolve() != project.resolve():
            raise ValueError("Pilot project mismatch")
        uri = profile.with_suffix(".sqlite").resolve().as_uri() + "?mode=ro"
        with closing(sqlite3.connect(uri, uri=True)) as old, self.db:
            old.row_factory = sqlite3.Row
            old.execute("BEGIN")
            self.db.execute("BEGIN IMMEDIATE")
            for row in old.execute("SELECT key, version, work, summary, decision, reason, next_step, claim, thread FROM items"):
                item = dict(row)
                key = _key(item["key"])
                for field in ("version", "summary", "reason", "next_step"):
                    _text(item[field])
                for field in ("thread", "claim"):
                    if item[field] is not None:
                        _text(item[field])
                if item["decision"] not in ("ready", "defer", "skip") or item["work"] not in ("free", "busy", "unknown"):
                    raise ValueError("Invalid pilot decision")
                item["recovery"] = "linked" if item["thread"] else "reconcile" if item["claim"] else "reassess"
                self.db.execute("INSERT OR IGNORE INTO dispatch_pilot VALUES (?, ?, ?)",
                                (self.source, _identity(key), json.dumps(item)))
                if self.pilot(key) != item:
                    raise ValueError("Conflicting pilot item")
            for row in old.execute("SELECT key, version, kind, run FROM notices"):
                key, version, kind, run = row
                identity = (self.source, _identity(_key(key)), _text(version), kind)
                if kind not in ("start", "summon"):
                    raise ValueError("Invalid pilot notice")
                self.db.execute("INSERT OR IGNORE INTO dispatch_notices VALUES (?, ?, ?, ?, ?, ?, 'reconcile')",
                                (*identity, key, _text(run)))
                saved = self.db.execute(
                    "SELECT key, run FROM dispatch_notices WHERE source=? AND identity=? AND version=? AND kind=?", identity,
                ).fetchone()
                if saved != (key, run):
                    raise ValueError("Conflicting pilot notice")
