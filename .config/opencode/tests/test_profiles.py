import importlib.util
import io
import json
import runpy
import sys
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch

from support import sandbox


SHARED = Path(__file__).resolve().parents[1] / "skills" / "_shared"
sys.path.insert(0, str(SHARED))
import profiles


class SelectionTest(unittest.TestCase):
    def test_missing_directory_and_unsafe_names(self):
        with sandbox() as env:
            missing = env.home / "missing"
            result = profiles.resolve_profile(env.project, None, None, missing)
            self.assertEqual(result.status, "local")
            self.assertIn("setup", result.reason)
            for name in ("local", "LOCAL", "dispatch", "..", "../shop", "/shop", "shop/sub"):
                with self.subTest(name=name):
                    with self.assertRaises(ValueError):
                        profiles.validate_name(name)
            self.assertFalse(missing.exists())


@unittest.skipUnless(importlib.util.find_spec("yaml"), "Requires isolated PyYAML==6.0.3")
class ProfileTest(unittest.TestCase):
    def setUp(self):
        fixture = sandbox()
        self.env = fixture.__enter__()
        self.addCleanup(fixture.__exit__, None, None, None)
        self.root = self.env.project
        self.profile = self.env.profile

    def select(self, cwd=None, explicit=None, inherited=None):
        return profiles.resolve_profile(cwd or self.root, explicit, inherited, self.env.profiles)

    def test_ambiguous_or_unknown(self):
        local = self.select()
        self.assertEqual(local.status, "local")
        self.assertIsNone(local.profile)
        self.assertIn("setup", local.reason)
        self.profile("shop")
        self.assertEqual(self.select(explicit="missing").status, "invalid")
        self.assertEqual(self.select(inherited="missing").status, "invalid")
        self.profile("other")
        conflict = self.select()
        self.assertEqual(conflict.status, "ambiguous")
        self.assertIsNone(conflict.profile)
        self.assertIn("shop", conflict.reason)
        self.assertIn("other", conflict.reason)
        self.assertEqual(self.select(explicit="shop", inherited="other").profile.name, "shop")

    def test_deepest_component_and_working_copy(self):
        self.profile("shop", [self.root, self.root / "other"])
        self.profile("cart", [self.root / "cart"])
        self.assertEqual(self.select(self.root / "tmp/../cart/ui").profile.name, "cart")
        self.assertEqual(self.select(self.root / "cartoon").profile.name, "shop")
        other = self.root.with_name("project-new")
        self.assertEqual(self.select(other).status, "local")
        self.assertEqual(self.select(other, inherited="cart").profile.name, "cart")
        self.assertEqual(self.select(self.root / "cart", explicit="", inherited="shop").profile.name, "shop")

    def test_normalize_roots_and_default_settings(self):
        alias = self.env.home / "shop"
        alias.symlink_to(self.root, target_is_directory=True)
        self.profile("shop", ["~/shop", "~/shop/sub/.."])
        result = self.select(alias / "sub")
        self.assertEqual(result.status, "selected")
        self.assertEqual(result.profile.roots[0], self.root)
        self.assertEqual((result.profile.concurrency, result.profile.interval_minutes), (2, 60))

    def test_inheritance_without_parent_roots_or_authority(self):
        base = self.profile("base", [self.env.home], "Base.", dispatch={"concurrency": 3}, refine={"interval": "2h", "attempts": 2})
        child = self.profile("shop", prompt="Child.", extends="base", dispatch={"concurrency": 1})
        for path in (base, child):
            (path.parent / "skills").mkdir()
        profile = self.select().profile
        self.assertEqual(profile.name, "shop")
        self.assertEqual(profile.parent, "base")
        self.assertEqual(profile.roots, [self.root])
        self.assertEqual((profile.concurrency, profile.interval_minutes, profile.attempts), (1, 120, 2))
        self.assertEqual(profile.prompt, "Base.\n\nChild.")
        self.assertEqual(profile.skill_dirs, [child.parent / "skills", base.parent / "skills"])
        self.assertEqual(self.select(self.env.home).profile.name, "base")
        self.profile("shop", extends="base", refine={"interval": "45m"})
        profile = self.select().profile
        self.assertEqual((profile.concurrency, profile.interval_minutes), (3, 45))
        self.profile("base", [], grants=["push"])
        self.assertEqual(self.select(explicit="shop").status, "invalid")

    def test_invalid_settings(self):
        for settings in [
            {"dispatch": 1}, {"dispatch": {"concurrency": True}}, {"dispatch": {"concurrency": 0}},
            {"refine": {"attempts": True}}, {"refine": {"attempts": 4}}, {"refine": {"attempts": 0}},
            {"refine": []}, {"refine": {"interval": 10}}, {"refine": {"interval": "1d"}},
            {"refine": {"interval": "0m"}}, {"refine": {"interval": "1.5h"}},
            {"extends": None}, {"extends": "missing"}, {"extends": "shop"}, {"extends": "../other"},
        ]:
            with self.subTest(settings=settings):
                self.profile("shop", **settings)
                result = self.select(explicit="shop")
                self.assertEqual(result.status, "invalid")
                self.assertIsNone(result.profile)
        self.profile("base", [])
        self.profile("middle", [], extends="base")
        self.profile("shop", extends="middle")
        self.assertEqual(self.select().status, "invalid")

    def test_invalid_yaml_and_header(self):
        path = self.profile("shop")
        for header in [
            "name: shop\nname: shop\nroots: []", "name: shop\nroots: []\ndispatch: {concurrency: 1, concurrency: 2}",
            "name: other\nroots: []", "name: shop", "name: shop\nroots: relative",
            "name: shop\nroots: [null]", "name: shop\nroots: [relative]",
            "name: shop\nroots: !!python/object/apply:builtins.list []", "name: [", "false",
            "name: shop\nroots: !!map [a]", "name: shop\nroots: !!bool invalid",
            "name: shop\nroots: !!timestamp invalid", "name: shop\nroots: !!int ''",
        ]:
            with self.subTest(header=header):
                path.write_text(f"---\n{header}\n---\n", encoding="utf-8")
                self.assertEqual(self.select(explicit="shop").status, "invalid")
        path.write_text("Missing header.", encoding="utf-8")
        self.assertEqual(self.select().status, "invalid")

    def test_path_escape(self):
        self.assertEqual(self.select(explicit="../shop").status, "invalid")
        path = self.profile("shop")
        outside = self.env.home / "outside"
        outside.mkdir()
        (path.parent / "skills").symlink_to(outside, target_is_directory=True)
        self.assertEqual(self.select().status, "invalid")
        elsewhere = outside / "PROFILE.md"
        self.profile("remote").rename(elsewhere)
        (self.env.profiles / "remote/PROFILE.md").symlink_to(elsewhere)
        self.assertEqual(self.select(explicit="remote").status, "invalid")
        (self.env.profiles / "linked").symlink_to(outside, target_is_directory=True)
        self.assertEqual(self.select(explicit="linked").status, "invalid")

    def cli(self, *args, data=b"", status=0):
        link = self.env.home / "profiles.py"
        if not link.exists():
            link.symlink_to(SHARED / "profiles.py")
        output = io.StringIO()
        with patch.object(sys, "argv", [str(link), *args]), redirect_stdout(output):
            with patch.object(sys, "stdin", io.TextIOWrapper(io.BytesIO(data))):
                with self.assertRaises(SystemExit) as exit_code:
                    runpy.run_path(str(link), run_name="__main__")
        self.assertEqual(exit_code.exception.code, status, output.getvalue())
        return json.loads(output.getvalue())

    def test_new_file_preview_from_installed_link(self):
        data = b"---\nname: shop\nroots: [~/shop]\n---\nCheck project instructions.\n"
        preview = self.cli("--preview", "shop", data=data)
        self.assertEqual(preview["diff"], data.decode())
        self.assertFalse((self.env.profiles / "shop").exists())
        self.profile("shop")
        self.assertEqual(self.cli("--profile", "shop")["profile"]["name"], "shop")

    def test_preserve_manual_text_and_detect_stale_approval(self):
        path = self.profile("shop", prompt="First line.\n---\nManual note.")
        before = path.read_bytes().replace(b"\n", b"\r\n")
        path.write_bytes(before)
        proposed = before.replace(b"First line.", b"Check accessibility.")
        preview = self.cli("--preview", "shop", data=proposed)
        self.assertIn("+Check accessibility.", preview["diff"])
        self.assertNotIn("-Manual note.", preview["diff"])
        self.assertEqual(path.read_bytes(), before)
        check = ("--preview", "shop", "--check", preview["fingerprint"])
        self.assertEqual(self.cli(*check, data=proposed)["status"], "unchanged")
        self.assertEqual(self.cli(*check, data=before, status=1)["status"], "conflict")
        later = before + b"New manual note.\r\n"
        path.write_bytes(later)
        stale = self.cli(*check, data=proposed, status=1)
        self.assertEqual(stale["status"], "conflict")
        self.assertIn("New manual note.", stale["diff"])
        self.assertEqual(path.read_bytes(), later)
        revised = later.replace(b"First line.", b"Check accessibility.")
        fresh = self.cli("--preview", "shop", data=revised)
        self.assertNotEqual(fresh["fingerprint"], preview["fingerprint"])
        self.assertNotIn("-New manual note.", fresh["diff"])
        self.assertEqual(path.read_bytes(), later)

    def test_preview_keeps_unterminated_diff_lines_separate(self):
        path = self.profile("shop", prompt="Old")
        original = path.read_bytes().rstrip(b"\n")
        path.write_bytes(original)
        preview = self.cli("--preview", "shop", data=original.replace(b"Old", b"New"))
        self.assertIn("-Old", preview["diff"].splitlines())
        self.assertIn("+New", preview["diff"].splitlines())
