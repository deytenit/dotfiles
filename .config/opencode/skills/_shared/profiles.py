# /// script
# requires-python = ">=3.10"
# dependencies = ["PyYAML==6.0.3"]
# ///
import argparse
import difflib
import hashlib
import json
import re
import sys
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Literal


DEFAULT_REFINE_MINUTES = 60


@dataclass(frozen=True)
class Profile:
    name: str
    roots: list[Path]
    parent: str | None
    concurrency: int
    interval_minutes: int
    prompt: str
    skill_dirs: list[Path]
    attempts: int = 3


@dataclass(frozen=True)
class Selection:
    status: Literal["selected", "local", "ambiguous", "invalid"]
    profile: Profile | None
    reason: str


def validate_name(name: str) -> str:
    if not isinstance(name, str) or not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9._-]*", name):
        raise ValueError("Invalid profile name")
    if name.casefold() in {"local", "dispatch"}:
        raise ValueError("Reserved profile name")
    return name


def _profile_path(profiles_dir: Path, name: str) -> Path:
    path = profiles_dir / validate_name(name) / "PROFILE.md"
    if path.parent.is_symlink() or path.is_symlink():
        raise ValueError(f"{name}: linked profile or profile file")
    if path.exists() and not path.is_file():
        raise ValueError(f"{name}: expected a regular PROFILE.md")
    return path


def _header(text: str) -> tuple[dict, str]:
    import yaml

    class UniqueLoader(yaml.SafeLoader):
        def compose_node(self, parent, index):
            if getattr(self.peek_event(), "tag", None) is not None:
                raise ValueError("Explicit YAML tags are unsupported")
            return super().compose_node(parent, index)

        def construct_mapping(self, node, deep=False):
            seen = set()
            for key, _ in node.value:
                if key.tag != "tag:yaml.org,2002:str" or key.value in seen:
                    raise ValueError("Expected distinct string keys")
                seen.add(key.value)
            return super().construct_mapping(node, deep=deep)

    match = re.match(r"\A---\r?\n(.*?)^---(?:\r?\n|\Z)", text, re.MULTILINE | re.DOTALL)
    if not match:
        raise ValueError("Expected YAML frontmatter between two --- lines")
    try:
        fields = yaml.load(match[1], Loader=UniqueLoader)
    except (yaml.YAMLError, RecursionError) as error:
        raise ValueError("Invalid YAML frontmatter") from error
    if not isinstance(fields, dict) or fields.keys() - {"name", "roots", "extends", "dispatch", "refine"}:
        raise ValueError("Unexpected profile fields")
    return fields, text[match.end():].strip("\r\n")


def _root(value: str) -> Path:
    if not isinstance(value, str) or not (Path(value).is_absolute() or value.startswith("~/") or value == "~"):
        raise ValueError("Expected an absolute root or a path under ~/")
    return Path(value).expanduser().resolve()


def _load(profiles_dir: Path, name: str, *, candidate: bytes | None = None, parent=False) -> Profile:
    path = _profile_path(profiles_dir, name)
    if candidate is None:
        if not path.exists():
            raise ValueError(f"Unknown profile: {name}")
        candidate = path.read_bytes()
    fields, prompt = _header(candidate.decode("utf-8"))
    if fields.get("name") != name or not isinstance(fields.get("roots"), list):
        raise ValueError(f"{name}: expected a matching name and a list of roots")
    roots = [_root(value) for value in fields["roots"]]
    base = None
    if "extends" in fields:
        if parent or fields["extends"] == name:
            raise ValueError("Only one distinct parent is allowed")
        base = _load(profiles_dir, fields["extends"], parent=True)

    dispatch = fields.get("dispatch", {})
    refine = fields.get("refine", {})
    if not isinstance(dispatch, dict) or dispatch.keys() - {"concurrency"}:
        raise ValueError("Expected dispatch.concurrency")
    if not isinstance(refine, dict) or refine.keys() - {"interval", "attempts"}:
        raise ValueError("Expected refine.interval and refine.attempts")
    attempts = refine.get("attempts", base.attempts if base else 3)
    if type(attempts) is not int or not 1 <= attempts <= 3:
        raise ValueError("Expected one to three attempts")
    concurrency = dispatch.get("concurrency", base.concurrency if base else 2)
    if type(concurrency) is not int or concurrency < 1:
        raise ValueError("Expected positive integer concurrency")
    minutes = base.interval_minutes if base else DEFAULT_REFINE_MINUTES
    if "interval" in refine:
        interval = refine["interval"]
        if not isinstance(interval, str) or not re.fullmatch(r"[1-9][0-9]*[mh]", interval):
            raise ValueError("Expected a positive interval such as 45m or 1h")
        minutes = int(interval[:-1]) * (60 if interval.endswith("h") else 1)

    skills = path.parent / "skills"
    if skills.is_symlink() or (skills.exists() and not skills.is_dir()):
        raise ValueError(f"{name}: expected a local skills directory")
    skill_dirs = [skills] if skills.is_dir() else []
    if base:
        prompt = "\n\n".join(filter(None, (base.prompt, prompt)))
        skill_dirs.extend(base.skill_dirs)
    return Profile(name, roots, fields.get("extends"), concurrency, minutes, prompt, skill_dirs, attempts)


def resolve_profile(cwd: Path, explicit: str | None, inherited: str | None, profiles_dir: Path) -> Selection:
    name = explicit or inherited
    try:
        profiles_dir = profiles_dir.resolve()
        if name:
            source = "explicit" if explicit else "inherited"
            return Selection("selected", _load(profiles_dir, name), source)

        cwd = cwd.resolve()
        matches = {}
        folders = sorted(profiles_dir.iterdir()) if profiles_dir.exists() else []
        for folder in folders:
            name = folder.name
            if folder.is_symlink():
                raise ValueError("Linked profile directory")
            path = folder / "PROFILE.md"
            if not path.is_symlink() and not path.exists():
                continue
            profile = _load(profiles_dir, name)
            for root in profile.roots:
                if cwd.is_relative_to(root):
                    matches.setdefault(len(root.parts), {})[profile.name] = profile
        if not matches:
            return Selection("local", None, "No matching profile. Offer setup.")
        deepest = matches[max(matches)]
        if len(deepest) > 1:
            return Selection("ambiguous", None, "Matching profiles: " + ", ".join(deepest))
        return Selection("selected", next(iter(deepest.values())), "deepest matching root")
    except (ValueError, OSError, RuntimeError) as error:
        return Selection("invalid", None, f"{name}: {error}" if name else str(error))


def preview(profiles_dir: Path, name: str, candidate: bytes, check: str | None = None) -> dict:
    """Bind the preview to the target, original and proposed bytes without writing."""
    profiles_dir = profiles_dir.resolve()
    path = _profile_path(profiles_dir, name)
    _load(profiles_dir, name, candidate=candidate)
    original = path.read_bytes() if path.exists() else None
    before = hashlib.sha256(original).hexdigest() if original is not None else "absent"
    digest = hashlib.sha256(candidate).hexdigest()
    fingerprint = hashlib.sha256(f"{path}\0{before}\0{digest}".encode()).hexdigest()
    diff = candidate.decode("utf-8")
    if original is not None:
        lines = difflib.unified_diff(
            original.decode("utf-8").splitlines(keepends=True), diff.splitlines(keepends=True),
            fromfile=str(path), tofile=str(path), n=2,
        )
        diff = "".join(line if line.endswith("\n") else line + "\n\\ No newline at end of file\n" for line in lines)
    status = "preview"
    if check is not None:
        status = "unchanged" if check == fingerprint else "conflict"
    return {"status": status, "path": str(path), "fingerprint": fingerprint, "diff": diff}


def main() -> int:
    parser = argparse.ArgumentParser(description="Inspect local profiles or preview a proposed PROFILE.md on stdin")
    parser.add_argument("--profile")
    parser.add_argument("--inherited")
    parser.add_argument("--preview", metavar="NAME")
    parser.add_argument("--check", metavar="FINGERPRINT")
    args = parser.parse_args()
    profiles_dir = Path.home() / ".agents" / "profiles"
    if args.preview is not None:
        if args.profile is not None or args.inherited is not None:
            parser.error("--preview takes its own profile name")
        try:
            result = preview(profiles_dir, args.preview, sys.stdin.buffer.read(), args.check)
        except (ValueError, OSError, RuntimeError) as error:
            result = {"status": "invalid", "reason": str(error)}
    else:
        if args.check is not None:
            parser.error("--check requires --preview")
        result = asdict(resolve_profile(Path.cwd(), args.profile, args.inherited, profiles_dir))
    print(json.dumps(result, default=str, ensure_ascii=False))
    return int(result["status"] in {"conflict", "invalid", "ambiguous"})


if __name__ == "__main__":
    sys.exit(main())
