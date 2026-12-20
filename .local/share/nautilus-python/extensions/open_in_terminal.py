"""Nautilus extension to open terminal in directory of selected file/folder."""

import os
import shutil
import subprocess
from pathlib import Path
from urllib.parse import unquote

import gi

try:
    gi.require_version("Nautilus", "4.1")
except (ValueError, AttributeError):
    pass

from gi.repository import Gio, GObject, Nautilus


def get_paths_to_open(files: list[Nautilus.FileInfo]) -> list[str]:
    """Extract directories to open terminal in from selected files or folders."""
    paths: list[str] = []
    for file_info in files:
        if file_info.is_directory():
            location = file_info.get_location()
            path = location.get_path() if location else None
        else:
            parent_loc = file_info.get_parent_location()
            path = parent_loc.get_path() if parent_loc else None
            if not path:
                loc = file_info.get_location()
                if loc and loc.get_path():
                    path = os.path.dirname(loc.get_path())

        if not path:
            uri = file_info.get_uri()
            if uri and uri.startswith("file://"):
                decoded = unquote(uri[7:])
                path = decoded if file_info.is_directory() else os.path.dirname(decoded)

        if path and os.path.isdir(path) and path not in paths:
            paths.append(path)

    return paths


def _format_terminal_command(terminal_bin: str, working_dir: str) -> list[str]:
    """Format argument list for a given terminal executable and directory."""
    name = Path(terminal_bin).name.lower()
    if name == "ghostty":
        return [terminal_bin, f"--working-directory={working_dir}"]
    if name in ("alacritty", "foot"):
        return [terminal_bin, "--working-directory", working_dir]
    if name == "kitty":
        return [terminal_bin, "--directory", working_dir]
    if name == "wezterm":
        return [terminal_bin, "start", "--cwd", working_dir]
    if name in ("gnome-terminal", "xfce4-terminal"):
        return [terminal_bin, f"--working-directory={working_dir}"]
    if name == "ptyxis":
        return [terminal_bin, f"--working-dir={working_dir}"]
    if name == "konsole":
        return [terminal_bin, "--workdir", working_dir]
    return [terminal_bin, f"--working-directory={working_dir}"]


def get_terminal_command(working_dir: str) -> list[str]:
    """Determine terminal command line for launching in working_dir.

    Prioritizes $TERMINAL environment variable, followed by discovered emulators.
    """
    term_env = os.environ.get("TERMINAL", "").strip()
    if term_env:
        return _format_terminal_command(term_env, working_dir)

    # Fallback discovery if $TERMINAL is unset
    for candidate in [
        "ghostty",
        "alacritty",
        "foot",
        "kitty",
        "gnome-terminal",
        "x-terminal-emulator",
    ]:
        if shutil.which(candidate):
            return _format_terminal_command(candidate, working_dir)

    return ["x-terminal-emulator", f"--working-directory={working_dir}"]


def open_terminal_in_paths(paths: list[str]) -> None:
    """Launch terminal for the given paths."""
    for path in paths[:3]:  # limit to 3 to prevent window spam
        if not path or not os.path.isdir(path):
            continue
        cmd = get_terminal_command(path)
        try:
            subprocess.Popen(cmd, cwd=path, start_new_session=True)
        except Exception:
            try:
                Gio.Subprocess.new(cmd, Gio.SubprocessFlags.NONE)
            except Exception:
                pass


class OpenInTerminalExtension(GObject.GObject, Nautilus.MenuProvider):
    """Provides 'Open in Terminal' context menu items in Nautilus."""

    def __init__(self):
        super().__init__()

    def _open_terminal_callback(self, _menu, paths: list[str]) -> None:
        open_terminal_in_paths(paths)

    def get_file_items(self, files: list[Nautilus.FileInfo]) -> list[Nautilus.MenuItem]:
        """Context menu items when files or folders are selected."""
        if not files:
            return []

        paths = get_paths_to_open(files)
        if not paths:
            return []

        item = Nautilus.MenuItem(
            name="OpenInTerminalExtension::OpenTerminal",
            label="Open in Terminal",
            tip="Open terminal in this directory",
            icon="utilities-terminal",
        )
        item.connect("activate", self._open_terminal_callback, paths)
        return [item]

    def get_background_items(
        self, current_folder: Nautilus.FileInfo
    ) -> list[Nautilus.MenuItem]:
        """Context menu items when clicking on empty folder background."""
        paths = get_paths_to_open([current_folder])
        if not paths:
            return []

        item = Nautilus.MenuItem(
            name="OpenInTerminalExtension::OpenBackgroundTerminal",
            label="Open in Terminal",
            tip="Open terminal in current folder",
            icon="utilities-terminal",
        )
        item.connect("activate", self._open_terminal_callback, paths)
        return [item]
