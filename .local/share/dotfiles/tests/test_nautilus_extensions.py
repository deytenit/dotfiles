"""Tests for Nautilus context menu extensions."""

import os
import tempfile
import unittest
from unittest.mock import MagicMock, patch

import pytest

# Ensure repo root is on sys.path
from pathlib import Path
import sys

REPO_ROOT = Path(__file__).resolve().parents[4]
EXT_DIR = REPO_ROOT / ".local/share/nautilus-python/extensions"
if str(EXT_DIR) not in sys.path:
    sys.path.insert(0, str(EXT_DIR))

import copy_path
import open_in_terminal


class MockFileInfo:
    def __init__(self, path: str, is_dir: bool = False, uri: str | None = None):
        self._path = path
        self._is_dir = is_dir
        self._uri = uri or f"file://{path}"
        self._parent_path = os.path.dirname(path) if not is_dir else None

    def is_directory(self) -> bool:
        return self._is_dir

    def get_uri(self) -> str:
        return self._uri

    def get_location(self):
        loc = MagicMock()
        loc.get_path.return_value = self._path
        return loc

    def get_parent_location(self):
        if self._parent_path:
            loc = MagicMock()
            loc.get_path.return_value = self._parent_path
            return loc
        return None


class TestCopyPathExtension(unittest.TestCase):
    def test_get_path_from_file_info(self):
        f = MockFileInfo("/home/user/doc.txt")
        self.assertEqual(copy_path.get_path_from_file_info(f), "/home/user/doc.txt")

    def test_get_path_fallback_uri(self):
        f = MockFileInfo("/home/user/foo%20bar.txt")
        f.get_location = lambda: None
        f._uri = "file:///home/user/foo%20bar.txt"
        self.assertEqual(copy_path.get_path_from_file_info(f), "/home/user/foo bar.txt")

    def test_get_file_items_single(self):
        ext = copy_path.CopyPathExtension()
        f = MockFileInfo("/home/user/file.txt")
        items = ext.get_file_items([f])
        self.assertEqual(len(items), 1)
        self.assertEqual(items[0].get_property("label"), "Copy Path")

    def test_get_file_items_multiple(self):
        ext = copy_path.CopyPathExtension()
        f1 = MockFileInfo("/home/user/file1.txt")
        f2 = MockFileInfo("/home/user/file2.txt")
        items = ext.get_file_items([f1, f2])
        self.assertEqual(len(items), 1)
        self.assertEqual(items[0].get_property("label"), "Copy Paths")

    def test_get_background_items(self):
        ext = copy_path.CopyPathExtension()
        folder = MockFileInfo("/home/user/docs", is_dir=True)
        items = ext.get_background_items(folder)
        self.assertEqual(len(items), 1)
        self.assertEqual(items[0].get_property("label"), "Copy Path")


class TestOpenInTerminalExtension(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.dir_path = self.temp_dir.name
        self.file_path = os.path.join(self.dir_path, "test.txt")
        with open(self.file_path, "w") as f:
            f.write("content")

    def tearDown(self):
        self.temp_dir.cleanup()

    def test_get_paths_to_open_directory(self):
        folder = MockFileInfo(self.dir_path, is_dir=True)
        paths = open_in_terminal.get_paths_to_open([folder])
        self.assertEqual(paths, [self.dir_path])

    def test_get_paths_to_open_file(self):
        file_info = MockFileInfo(self.file_path, is_dir=False)
        paths = open_in_terminal.get_paths_to_open([file_info])
        self.assertEqual(paths, [self.dir_path])

    def test_get_terminal_command_with_terminal_env(self):
        with patch.dict(os.environ, {"TERMINAL": "ghostty"}):
            cmd = open_in_terminal.get_terminal_command(self.dir_path)
            self.assertEqual(cmd, ["ghostty", f"--working-directory={self.dir_path}"])

    def test_get_terminal_command_with_other_terminal_env(self):
        with patch.dict(os.environ, {"TERMINAL": "alacritty"}):
            cmd = open_in_terminal.get_terminal_command(self.dir_path)
            self.assertEqual(cmd, ["alacritty", "--working-directory", self.dir_path])

    def test_get_terminal_command_fallback_without_env(self):
        with patch.dict(os.environ, {}, clear=True), patch("shutil.which", side_effect=lambda x: "/usr/bin/" + x if x == "foot" else None):
            cmd = open_in_terminal.get_terminal_command(self.dir_path)
            self.assertEqual(cmd, ["foot", "--working-directory", self.dir_path])

    def test_get_file_items_for_file(self):
        ext = open_in_terminal.OpenInTerminalExtension()
        file_info = MockFileInfo(self.file_path, is_dir=False)
        items = ext.get_file_items([file_info])
        self.assertEqual(len(items), 1)
        self.assertEqual(items[0].get_property("label"), "Open in Terminal")

    def test_get_file_items_for_directory(self):
        ext = open_in_terminal.OpenInTerminalExtension()
        folder = MockFileInfo(self.dir_path, is_dir=True)
        items = ext.get_file_items([folder])
        self.assertEqual(len(items), 1)
        self.assertEqual(items[0].get_property("label"), "Open in Terminal")

    def test_get_background_items(self):
        ext = open_in_terminal.OpenInTerminalExtension()
        folder = MockFileInfo(self.dir_path, is_dir=True)
        items = ext.get_background_items(folder)
        self.assertEqual(len(items), 1)
        self.assertEqual(items[0].get_property("label"), "Open in Terminal")


if __name__ == "__main__":
    unittest.main()
