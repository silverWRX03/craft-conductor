"""Opening files, folders and pages with this computer's own apps (Explorer, Finder, the file manager, the browser)."""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
import webbrowser
from pathlib import Path

from .desktop import child_env, outside_bundle


def _spawn(cmd: list[str]) -> bool:
    try:
        with outside_bundle():
            subprocess.Popen(cmd, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                             env=child_env())
        return True
    except OSError:
        return False


def open_path(path: Path) -> bool:
    """Open a folder in the file manager, or a file with the app registered for it."""
    path = Path(path)
    if not path.exists():
        return False
    if os.name == "nt":
        try:
            with outside_bundle():
                os.startfile(str(path))  # type: ignore[attr-defined]
            return True
        except OSError:
            return False
    if sys.platform == "darwin":
        return _spawn(["open", str(path)])
    opener = shutil.which("xdg-open") or shutil.which("gio")
    if not opener:
        return False
    return _spawn([opener, "open", str(path)] if opener.endswith("gio") else [opener, str(path)])


def reveal(path: Path) -> bool:
    """Show a file selected in its folder (or just open the folder where that isn't possible)."""
    path = Path(path)
    if path.is_file():
        if os.name == "nt":
            return _spawn(["explorer.exe", "/select,", str(path)])
        if sys.platform == "darwin":
            return _spawn(["open", "-R", str(path)])
        path = path.parent
    return open_path(path)


def open_url(url: str) -> bool:
    """Show a page in this computer's browser (or the one BROWSER names). One that wasn't open yet is started
    by Craft Conductor, and stays open after it. False when there's no browser to show it in."""
    with outside_bundle():
        return webbrowser.open(url)


def downloads_dir() -> Path:
    """Where to put files the person should find (a modpack to import...)."""
    d = Path.home() / "Downloads"
    return d if d.is_dir() else Path.home()
