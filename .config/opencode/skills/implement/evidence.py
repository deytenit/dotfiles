"""Small common contract between implementation, independent review and delivery."""

import hashlib
import json
import os
import stat
import sys
from pathlib import Path


def _text(value):
    if not isinstance(value, str) or not value.strip() or "\0" in value:
        raise ValueError("Expected nonempty text")
    return value


def _strings(values):
    if not isinstance(values, list):
        raise ValueError("Expected a list")
    return [_text(value) for value in values]


def _scope(paths):
    paths = _strings(paths)
    if not paths or len(paths) != len(set(paths)):
        raise ValueError("Expected a nonempty scope without duplicate paths")
    for path in paths:
        if (path.startswith("~") or "\\" in path or ":" in path
                or any(c in path for c in "\n\r") or any(p in ("", ".", "..") for p in path.split("/"))):
            raise ValueError("Expected a repository-relative file")
    return sorted(paths)


def identity(obj):
    if not isinstance(obj, dict):
        raise ValueError("Expected a versioned object")
    result = {key: _text(obj.get(key)) for key in ("revision", "requirements_id", "diff_id")}
    return dict(result, scope=_scope(obj.get("scope")))


def fingerprint(repo, scope):
    """Cover new, changed and deleted paths, including executable mode."""
    root = Path(repo).resolve(strict=True)
    records = []
    for name in _scope(scope):
        path = root / name
        if path.resolve() != path or path.is_symlink():
            raise ValueError("Scope contains a redirected path")
        try:
            info = path.stat()
        except FileNotFoundError:
            records.append([name, "absent"])
            continue
        if not stat.S_ISREG(info.st_mode):
            raise ValueError("Scope must enumerate individual files")
        content = hashlib.sha256()
        with path.open("rb") as file:
            for chunk in iter(lambda: file.read(65536), b""):
                content.update(chunk)
        records.append([name, stat.S_IMODE(info.st_mode), content.hexdigest()])
    return hashlib.sha256(json.dumps(records, separators=(",", ":")).encode()).hexdigest()


def current(repo, obj):
    expected = identity(obj)
    if fingerprint(repo, expected["scope"]) != expected["diff_id"]:
        raise ValueError("Changed contents. Check and review the current scope again")
    return expected


def _file(path):
    if not path:
        raise ValueError("Missing evidence path")
    path = Path(path)
    try:
        info = path.lstat()
    except OSError as exc:
        raise ValueError("Evidence file missing") from exc
    if (path.resolve() != path or not stat.S_ISREG(info.st_mode) or info.st_nlink != 1
            or info.st_uid != os.getuid() or info.st_mode & 0o022):
        raise ValueError(f"Unsafe evidence file: {path}")
    return path


def validate_checks(repo, obj):
    expected = current(repo, obj)
    _text(obj.get("implementer"))
    if _strings(obj.get("gaps", [])):
        raise ValueError("Missing coverage for required checks")
    checks = obj.get("checks")
    if not isinstance(checks, list) or not checks:
        raise ValueError("No project checks")
    for check in checks:
        if not isinstance(check, dict) or check.get("result") != "passed":
            raise ValueError("A required check is missing or failed")
        for field in ("command", "time", "proof"):
            _text(check.get(field))
        if not _file(check["proof"]).stat().st_size:
            raise ValueError("Empty verification evidence")
        if check.get("diff_id") != expected["diff_id"]:
            raise ValueError("The check covers a different change")
        if "proof_id" in check and check["proof_id"] != hashlib.sha256(Path(check["proof"]).read_bytes()).hexdigest():
            raise ValueError("Verification output changed")
    return expected


def validate_review(obj, expected):
    if identity(obj) != identity(expected) or obj.get("independent") is not True:
        raise ValueError("Review does not independently cover this exact version and scope")
    reviewer = _text(obj.get("reviewer")).strip()
    if "implementer" in expected and reviewer == _text(expected["implementer"]).strip():
        raise ValueError("A worker cannot approve their own change")
    _text(obj.get("coverage"))
    _strings(obj.get("risks"))
    gaps = _strings(obj.get("gaps"))
    verdict = obj.get("verdict")
    findings = obj.get("findings")
    if verdict not in ("pass", "changes", "incomplete") or not isinstance(findings, list):
        raise ValueError("Invalid review")
    for finding in findings:
        if not isinstance(finding, dict) or finding.get("severity") not in ("blocking", "comment"):
            raise ValueError("Invalid finding")
        for field in ("location", "evidence", "impact", "verify"):
            _text(finding.get(field))
    if verdict == "pass" and (gaps or any(f["severity"] == "blocking" for f in findings)):
        raise ValueError("Unresolved blockers or coverage gaps")
    if verdict == "changes" and not findings:
        raise ValueError("A request for changes must identify the defect")
    return verdict


def load(path):
    obj = json.loads(_file(path).read_text(encoding="utf-8"))
    if not isinstance(obj, dict):
        raise ValueError("Expected a JSON object")
    return obj


def write(path, text):
    """Allow byte-identical engine replay, never replace a different artifact."""
    path = Path(path)
    if not path.is_absolute() or path.parent.resolve() != path.parent:
        raise ValueError("Expected a private absolute destination")
    try:
        fd = os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
    except FileExistsError:
        if _file(path).read_bytes() != text.encode("utf-8"):
            raise ValueError(f"Artifact already exists: {path}")
    else:
        with os.fdopen(fd, "wb") as file:
            file.write(text.encode("utf-8"))


def save(path, data):
    write(path, json.dumps(data, ensure_ascii=False, indent=2, sort_keys=True) + "\n")


def run(rb):
    """Check engine-owned outputs before start, reply and recovery."""
    os.umask(0o077)
    if len(sys.argv) > 1 and not sys.argv[1].startswith("-"):
        root = Path(sys.argv[1])
        try:
            info = root.lstat()
            if (not root.is_absolute() or root.resolve() != root or not root.is_dir()
                    or info.st_uid != os.getuid() or info.st_mode & 0o022):
                raise ValueError("Expected an existing private run directory")
            for path in root.iterdir():
                if path.name == "schemas" and path.is_dir() and not path.is_symlink():
                    if path.stat().st_uid != os.getuid() or path.stat().st_mode & 0o022:
                        raise ValueError("Unsafe schema directory")
                    for child in path.iterdir():
                        _file(child)
                elif path.is_dir() and not path.is_symlink():
                    # The engine stores its control files at the root and in schemas/.
                    continue
                else:
                    _file(path)
        except (OSError, ValueError) as error:
            raise SystemExit(str(error))
    return rb.main()
