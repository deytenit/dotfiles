"""Nautilus extension to copy file/folder paths to the clipboard."""

import os
import shutil
import subprocess
from urllib.parse import unquote

import gi

try:
    gi.require_version("Nautilus", "4.1")
except (ValueError, AttributeError):
    pass

try:
    gi.require_version("Gdk", "4.0")
except (ValueError, AttributeError):
    pass

from gi.repository import GObject, Nautilus

try:
    from gi.repository import Gdk
except ImportError:
    Gdk = None


def get_path_from_file_info(file_info: Nautilus.FileInfo) -> str:
    """Extract local filesystem path or URI from a Nautilus FileInfo."""
    location = file_info.get_location()
    if location is not None:
        path = location.get_path()
        if path:
            return path
    uri = file_info.get_uri()
    if uri:
        if uri.startswith("file://"):
            return unquote(uri[7:])
        return unquote(uri)
    return ""


def copy_to_clipboard(text: str) -> None:
    """Copy text to clipboard using GTK/Gdk and CLI utilities."""
    if not text:
        return

    # 1. Try GTK4 / Gdk clipboard
    if Gdk is not None:
        try:
            display = Gdk.Display.get_default()
            if display is not None:
                clipboard = display.get_clipboard()
                if clipboard is not None:
                    clipboard.set(text)
        except Exception:
            pass

    # 2. Try wl-copy (Wayland)
    if shutil.which("wl-copy"):
        try:
            subprocess.run(["wl-copy"], input=text.encode("utf-8"), check=False)
            return
        except Exception:
            pass

    # 3. Try xclip (X11)
    if shutil.which("xclip"):
        try:
            subprocess.run(
                ["xclip", "-selection", "clipboard"],
                input=text.encode("utf-8"),
                check=False,
            )
            return
        except Exception:
            pass


class CopyPathExtension(GObject.GObject, Nautilus.MenuProvider):
    """Provides 'Copy Path' context menu items in Nautilus."""

    def __init__(self):
        super().__init__()

    def _copy_callback(self, _menu, paths: list[str]) -> None:
        copy_to_clipboard("\n".join(paths))

    def get_file_items(self, files: list[Nautilus.FileInfo]) -> list[Nautilus.MenuItem]:
        """Context menu items when files or folders are selected."""
        if not files:
            return []

        paths = [get_path_from_file_info(f) for f in files]
        paths = [p for p in paths if p]
        if not paths:
            return []

        label = "Copy Path" if len(paths) == 1 else "Copy Paths"
        tip = (
            "Copy selected path to clipboard"
            if len(paths) == 1
            else "Copy selected paths to clipboard"
        )

        item = Nautilus.MenuItem(
            name="CopyPathExtension::CopyPath",
            label=label,
            tip=tip,
            icon="edit-copy",
        )
        item.connect("activate", self._copy_callback, paths)
        return [item]

    def get_background_items(
        self, current_folder: Nautilus.FileInfo
    ) -> list[Nautilus.MenuItem]:
        """Context menu items when clicking on empty folder background."""
        path = get_path_from_file_info(current_folder)
        if not path:
            return []

        item = Nautilus.MenuItem(
            name="CopyPathExtension::CopyCurrentPath",
            label="Copy Path",
            tip="Copy current folder path to clipboard",
            icon="edit-copy",
        )
        item.connect("activate", self._copy_callback, [path])
        return [item]
