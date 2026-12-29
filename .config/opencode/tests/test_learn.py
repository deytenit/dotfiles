import os
import sys
import unittest
from dataclasses import replace
from pathlib import Path
from unittest.mock import patch

from support import sandbox

SKILLS = Path(__file__).resolve().parents[1] / "skills"
sys.path[:0] = [str(SKILLS), str(SKILLS / "_shared")]
import state
from learn.notes import Lesson, Note, can_offer, decline, learn


class Notes:
    """Scoped service with a whole-note version check at the moment of writing."""

    def __init__(self):
        self.items = {}
        self.reads = []
        self.calls = []
        self.before_write = self.after_write = self.after_read = None

    def link(self, scope, topic):
        return f"fixture://{scope}/{topic}"

    def read(self, scope, topic):
        self.reads.append((scope, topic))
        snapshot = self.items.get((scope, topic))
        if self.after_read:
            callback, self.after_read = self.after_read, None
            callback(scope, topic)
        return snapshot

    def compare_and_swap(self, scope, topic, expected, text):
        self.calls.append((scope, topic, expected))
        if self.before_write:
            self.before_write(scope, topic)
        current = self.items.get((scope, topic))
        if (current.version if current else None) != expected:
            return False
        self.items[scope, topic] = Note(text, self.link(scope, topic), str(len(self.calls)))
        if self.after_write:
            self.after_write(scope, topic)
        return True

    def insert(self, scope, topic):
        note = self.items[scope, topic]
        self.items[scope, topic] = replace(note, text=note.text + "User edit\r\n", version="manual")


class LearnTest(unittest.TestCase):
    def setUp(self):
        manager = sandbox()
        self.env = manager.__enter__()
        self.addCleanup(manager.__exit__, None, None, None)
        self.ctx = state.Context(
            "shop", str(self.env.project), "case-1", "learn-1", "manual", self.env.project,
            grants={"knowledge_write"}, grant_source="request",
        )
        state.open_run(self.ctx)
        self.store = Notes()
        self.lesson = Lesson("debug", "keys", "Preserve leading zeroes.", "case-1/reproduction",
                             significant=True, verified=True, reusable=True)
        self.key = ("profiles/shop", "keys")

    def save(self, lesson=None):
        return learn(self.ctx, lesson or self.lesson, store=self.store)

    def test_conditional_update(self):
        self.assertEqual(self.save().status, "saved")
        self.store.before_write = self.store.insert
        result = self.save(replace(self.lesson, text="Use strings."))
        self.assertEqual(result.status, "conflict")
        self.assertIn("+Use strings.", result.diff)
        self.assertIn("User edit\r\n", self.store.items[self.key].text)
        self.assertNotIn("Use strings.", self.store.items[self.key].text)
        self.assertEqual(self.store.calls, [(*self.key, None), (*self.key, "1")])
        self.assertFalse(state.task_owner(self.ctx))

    def test_outside_user_insertions_preserved_exactly_across_tasks(self):
        first = self.save()
        old = self.store.items[self.key]
        self.store.items[self.key] = replace(old, text="Heading\r\n" + old.text + "User note\t\r\n", version="manual")
        self.ctx = replace(self.ctx, task="case-2", run="learn-2")
        state.open_run(self.ctx)
        result = self.save(replace(self.lesson, text="Preserve string keys."))
        self.assertEqual((result.status, result.link), ("saved", first.link))
        self.assertEqual(self.store.calls[-1], (*self.key, "manual"))
        expected = "Heading\r\n" + old.text.replace(self.lesson.text, "Preserve string keys.") + "User note\t\r\n"
        self.assertEqual(self.store.items[self.key].text, expected)

    def test_new_user_edit_between_search_and_reread(self):
        self.save()
        self.store.after_read = lambda *_: setattr(self.store, "after_read", self.store.insert)
        result = self.save(replace(self.lesson, text="Use strings."))
        self.assertEqual(result.status, "conflict")
        self.assertIn("User edit", self.store.items[self.key].text)
        self.assertEqual(len(self.store.calls), 1)

    def test_user_change_or_missing_or_ambiguous_marker(self):
        self.save()
        old = self.store.items[self.key]
        for body in (old.text.replace(self.lesson.text, "User edit"), old.text * 2, self.lesson.text,
                     old.text.lstrip("<"), "Private text" + old.text):
            with self.subTest(body=body):
                self.store.items[self.key] = replace(old, text=body)
                result = self.save(replace(self.lesson, text="Keep strings."))
                self.assertIn("+Keep strings.", result.diff)
                self.assertEqual(self.store.items[self.key].text, body)
                self.assertEqual(len(self.store.calls), 1)

    def test_missing_ownership_is_not_reconstructed_from_markers(self):
        self.store.items[self.key] = Note("<!-- learn:a -->\nMine\n<!-- learn:/a -->", self.store.link(*self.key), "1")
        self.assertIn("+Preserve", self.save().diff)
        self.assertFalse(self.store.calls)

    def test_no_whole_note_guard(self):
        self.save()
        old = self.store.items[self.key]
        for version in (None, ""):
            with self.subTest(version=version):
                self.store.items[self.key] = replace(old, version=version)
                result = self.save(replace(self.lesson, text="Read as text."))
                self.assertIn("-Preserve leading zeroes.", result.diff)
                self.assertIn("+Read as text.", result.diff)
        self.store.items[self.key] = old
        self.store.compare_and_swap = None
        self.assertIn("+Read", self.save(replace(self.lesson, text="Read as text.")).diff)
        self.assertEqual(len(self.store.calls), 1)

    def test_exact_postcheck_includes_destination_and_all_text(self):
        for changed in ("link", "text"):
            with self.subTest(changed=changed):
                def tamper(scope, topic):
                    old = self.store.items[scope, topic]
                    self.store.items[scope, topic] = replace(old, **{changed: getattr(old, changed) + "!"})
                self.store.after_write = tamper
                result = self.save(replace(self.lesson, topic=changed))
                self.assertEqual(result.status, "unknown")
                self.assertFalse(result.link)
                self.assertEqual(self.save(replace(self.lesson, topic=changed)).status, "proposal")
        self.assertEqual(len(self.store.calls), 2)

    def test_timeout_does_not_authorize_another_attempt(self):
        def interrupted(*args):
            raise TimeoutError()

        self.store.before_write = interrupted
        self.assertEqual(self.save().status, "unknown")
        self.store.before_write = None
        self.assertIn("reconcile", self.save().reason)
        self.assertEqual(len(self.store.calls), 1)

    def test_scope_and_explicit_authority(self):
        for override in (dict(grants=set()), dict(grants={"push"}), dict(grant_source="profile")):
            with self.subTest(override=override):
                self.assertIn("denied", learn(replace(self.ctx, **override), self.lesson, store=self.store).reason)
        self.assertEqual(self.store.calls, [])
        self.assertFalse(state.task_owner(self.ctx))
        result = learn(replace(self.ctx, grant_source="automation"), self.lesson, parent="retail", store=self.store)
        self.assertEqual(result.status, "saved")
        self.assertEqual(self.store.reads[-7:], [
            ("common", "keys"), ("profiles/retail", "keys"), self.key,
            self.key, ("common", "keys"), ("profiles/retail", "keys"), self.key,
        ])
        self.assertEqual(self.store.calls, [(*self.key, None)])

    def test_inherited_match_never_creates_a_copy(self):
        for area in ("common", "profiles/retail"):
            with self.subTest(area=area):
                self.store.items = {(area, "keys"): Note("User note", self.store.link(area, "keys"), "1")}
                result = learn(self.ctx, self.lesson, parent="retail", store=self.store)
                self.assertIn("+Preserve", result.diff)
        self.assertFalse(self.store.calls)

    def test_refusal_survives_task_change_and_rephrasing(self):
        decline(self.ctx, self.lesson)
        self.ctx = replace(self.ctx, task="case-2", run="another")
        state.open_run(self.ctx)
        other = replace(self.lesson, source="manual", text="New wording.")
        self.assertFalse(can_offer(self.ctx, other))
        self.assertEqual(self.save(other).status, "skipped")
        self.assertFalse(self.store.reads)
        self.assertEqual(self.save(replace(other, evidence="case-2/regression")).status, "saved")

    def test_quiet_repeat_and_unverified_automatic_results(self):
        for source in ("solve", "debug", "research", "refine"):
            for inputs in (dict(quiet=True), dict(repeat=True), dict(verified=False), dict(significant=False),
                           dict(reusable=False), dict(evidence=""), dict(verified="yes")):
                with self.subTest(source=source, inputs=inputs):
                    self.assertEqual(self.save(replace(self.lesson, source=source, **inputs)).status, "skipped")
        self.assertFalse(self.store.reads)
        for source in ("solve", "debug", "research", "refine"):
            lesson = replace(self.lesson, source=source, topic=source)
            self.assertEqual(self.save(lesson).status, "saved")
            self.assertEqual(self.save(lesson).status, "skipped")
        self.assertEqual(len(self.store.calls), 4)

    def test_followup_run_after_release_never_steals_a_claim(self):
        owner = state.acquire_task(self.ctx)
        followup = replace(self.ctx, run="learn-2")
        state.open_run(followup)
        self.assertEqual(learn(followup, self.lesson, store=self.store).status, "proposal")
        self.assertFalse(self.store.calls)
        self.assertEqual(state.task_owner(self.ctx), owner)
        state.release_task(self.ctx, owner)
        self.assertEqual(learn(followup, self.lesson, store=self.store).status, "saved")
        self.assertFalse(state.task_owner(followup))

    def test_default_markdown_creates_only_in_local_project(self):
        self.ctx = replace(self.ctx, profile=None)
        state.open_run(self.ctx)
        result = learn(self.ctx, self.lesson)
        self.assertEqual(result.status, "saved")
        root = self.env.home / ".agents/knowledge/local"
        file, = root.glob("*/keys.md")
        self.assertEqual(result.link, file.as_uri())
        self.assertEqual(file.stat().st_mode & 0o077, 0)
        original = file.read_bytes()
        result = learn(self.ctx, replace(self.lesson, text="Second version."))
        self.assertIn("No whole-note", result.reason)
        self.assertEqual(file.read_bytes(), original)
        other = self.env.root / "other"
        other.mkdir()
        ctx = replace(self.ctx, project=str(other), workspace=other)
        state.open_run(ctx)
        self.assertNotEqual(learn(ctx, self.lesson).link, file.as_uri())
        self.assertEqual(len(list(root.glob("*/keys.md"))), 2)

    def test_reject_unsafe_paths_and_markers(self):
        for invalid in (dict(topic="../shared"), dict(topic="a/b"), dict(text="<!-- learn:fake -->")):
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                self.save(replace(self.lesson, **invalid))
        target = self.env.home / ".agents/knowledge"
        target.symlink_to(self.env.project)
        self.assertEqual(learn(self.ctx, self.lesson).status, "proposal")
        self.assertEqual(list(self.env.project.iterdir()), [])

    def test_native_markdown_race_never_replaces_new_file(self):
        real_open = os.open

        def create_competing_file(path, flags, *args, **kwargs):
            if path == "keys.md" and flags & os.O_CREAT:
                with os.fdopen(real_open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600, **kwargs), "wb") as file:
                    file.write(b"Private user note\r\n")
            return real_open(path, flags, *args, **kwargs)

        with patch("os.open", create_competing_file):
            result = learn(self.ctx, self.lesson)
        self.assertEqual(result.status, "conflict")
        self.assertIn("+Preserve", result.diff)
        self.assertEqual((self.env.home / ".agents/knowledge/profiles/shop/keys.md").read_bytes(),
                         b"Private user note\r\n")

    def test_example_from_installed_links_and_unrelated_directory(self):
        installed = self.env.home / ".agents/skills"
        (installed / "_shared").mkdir(parents=True)
        for name in ("learn", "_shared/state.py", "_shared/profiles.py"):
            (installed / name).symlink_to(SKILLS / name)
        text = (installed / "learn/SKILL.md").read_text()
        example = text.split("```python\n", 1)[1].split("```", 1)[0]
        script = self.env.project / "example.py"
        script.write_text("""
import sys
from pathlib import Path

skills = Path.home() / ".agents/skills"
sys.path[:0] = [str(skills), str(skills / "_shared")]
import state

previous = state.Context("shop", str(Path.cwd()), "case", "original", "manual", Path.cwd())
state.open_run(previous)
current_grants, current_source = {"knowledge_write"}, "request"
parent, store = None, None
""" + example + """
assert result.status == "saved"
print(result.link)
""")
        out = self.env.run_flow(script, self.env.root / "example-run")
        expected = self.env.home / ".agents/knowledge/profiles/shop/identifier-width.md"
        self.assertEqual(out.strip(), expected.as_uri())
        self.assertIn("identifiers as strings", expected.read_text())

    def test_diff_retains_manual_newline_only_changes(self):
        self.save()
        old = self.store.items[self.key]
        self.store.items[self.key] = replace(old, text=old.text.replace(self.lesson.text, self.lesson.text + "\n"))
        result = self.save()
        self.assertEqual(result.status, "conflict")
        self.assertNotIn("-Preserve leading zeroes.", result.diff)
        self.assertIn("+Preserve leading zeroes.", result.diff)
        self.assertEqual(len(self.store.calls), 1)

    def test_conflict_diff_only_adds_lesson_without_quoting_user_text(self):
        self.save()
        old = self.store.items[self.key]
        manual = "Manual rule: keep SKUs literal."
        edited = replace(old, text=old.text.replace(self.lesson.text, self.lesson.text + "\n" + manual))
        self.store.items[self.key] = edited
        result = self.save(replace(self.lesson, text="Save as text."))
        self.assertEqual(result.status, "conflict")
        self.assertIn("+Save as text.", result.diff)
        self.assertNotIn(manual, result.diff)
        self.assertFalse(any(line.startswith("-") for line in result.diff.splitlines()[2:]))
        self.assertEqual(self.store.items[self.key], edited)
        self.assertEqual(len(self.store.calls), 1)

    def test_declined_during_search_is_silent(self):
        self.store.after_read = lambda *_: decline(self.ctx, self.lesson)
        result = self.save()
        self.assertEqual(result.status, "skipped")
        self.assertFalse(result.diff)
        self.assertFalse(self.store.calls)
        self.assertFalse(state.task_owner(self.ctx))

    def test_declined_during_final_read_blocks_update(self):
        self.save()
        before = self.store.items[self.key]
        lesson = replace(self.lesson, text="Use strings.", evidence="new fixture")
        self.store.reads.clear()

        def during_read(scope, topic):
            if self.store.reads.count(self.key) == 2:
                decline(self.ctx, lesson)
            else:
                self.store.after_read = during_read

        self.store.after_read = during_read
        self.assertEqual(self.save(lesson).status, "skipped")
        self.assertEqual(self.store.items[self.key], before)
        self.assertEqual(len(self.store.calls), 1)
        self.assertFalse(state.task_owner(self.ctx))

    def test_check_inherited_scopes_again_before_creating_note(self):
        for area in ("common", "profiles/retail"):
            with self.subTest(area=area):
                store = Notes()
                lesson = replace(self.lesson, topic=area.split("/")[-1])
                note = Note("Manual rule", store.link(area, lesson.topic), "1")

                def insert_after_search(scope, topic):
                    if (scope, topic) == ("profiles/shop", lesson.topic):
                        store.items[area, topic] = note
                    else:
                        store.after_read = insert_after_search

                store.after_read = insert_after_search
                result = learn(self.ctx, lesson, parent="retail", store=store)
                self.assertEqual(result.status, "conflict")
                self.assertIn("+Preserve", result.diff)
                self.assertFalse(store.calls)
                self.assertEqual(store.items, {(area, lesson.topic): note})
                self.assertFalse(state.task_owner(self.ctx))
