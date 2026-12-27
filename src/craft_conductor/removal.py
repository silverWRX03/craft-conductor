"""Deleting folders, including read-only ones.

Windows won't delete a file or folder marked read-only, and some are: files a program set that way,
and every folder OneDrive syncs (#216). ``shutil.rmtree`` then fails (or, told to ignore errors,
silently leaves the folder behind). This clears the mark and tries again.
"""

from __future__ import annotations

import contextlib
import os
import shutil
import stat
import sys
import time
from collections.abc import Iterable
from pathlib import Path


def rmtree(path: str | os.PathLike, ignore_errors: bool = False) -> None:
    """``shutil.rmtree``, for read-only files and folders too."""
    top = os.path.abspath(path)

    def again(func, p, exc):
        exc = exc[1] if isinstance(exc, tuple) else exc  # (onerror gets sys.exc_info())
        if isinstance(exc, PermissionError):
            try:
                os.chmod(p, stat.S_IWRITE | stat.S_IREAD | (stat.S_IEXEC if os.path.isdir(p) else 0))
                parent = os.path.dirname(os.path.abspath(p))
                # (elsewhere a folder's own mark says no; here its parent's, and only one inside what's deleted is changed)
                if os.name != "nt" and (parent == top or parent.startswith(top + os.sep)) and not os.access(parent, os.W_OK):
                    os.chmod(parent, stat.S_IRWXU)
                func(p)
                return
            except OSError as e:
                exc = e
        if isinstance(exc, FileNotFoundError):
            return  # (gone already: what was wanted)
        if not ignore_errors:
            raise exc
    if ignore_errors and not os.path.lexists(path):
        return
    if sys.version_info >= (3, 12):
        shutil.rmtree(path, onexc=again)
    else:
        shutil.rmtree(path, onerror=again)


def rename(src: str | os.PathLike, dst: str | os.PathLike, wait: float = 60.0) -> None:
    """``Path.rename``, tried again for up to ``wait`` seconds while Windows says "Access is denied":
    OneDrive (or an antivirus) holds a file in a folder for a moment while it syncs (or scans) it,
    and the folder can't be renamed until it lets go (#290). Windows Defender scanning a folder just
    unpacked can take well over 5 seconds (#382). Other errors are raised at once."""
    deadline = time.monotonic() + wait
    while True:
        try:
            Path(src).rename(dst)
            return
        except PermissionError:
            if time.monotonic() >= deadline:
                raise
            time.sleep(0.25)


def _held(path: str) -> bool:
    """Whether another program has this file or folder open in a way that Windows won't delete it. Asked by opening it
    for deleting, which changes nothing."""
    import ctypes
    from ctypes import wintypes
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel32.CreateFileW.restype = wintypes.HANDLE
    kernel32.CreateFileW.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD, wintypes.LPVOID, wintypes.DWORD,
                                     wintypes.DWORD, wintypes.HANDLE]
    kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
    # (DELETE, shared with everybody, OPEN_EXISTING; a folder too, a link itself, and nothing fetched from the cloud)
    handle = kernel32.CreateFileW(path, 0x00010000, 7, None, 3, 0x02000000 | 0x00200000 | 0x00100000, None)
    if handle == wintypes.HANDLE(-1).value:
        return ctypes.get_last_error() in (32, 33)  # ERROR_SHARING_VIOLATION, ERROR_LOCK_VIOLATION
    kernel32.CloseHandle(handle)
    return False


def held(paths: Iterable[Path], wait: float = 0.0) -> Path | None:
    """The first file or folder in ``paths`` (with all that's in them) that can't be deleted, as another program has it
    open: None when there's none, and off Windows, where that stops nothing. ``wait``: seconds to wait for it."""
    if os.name != "nt":
        return None
    from .safearchive import is_link
    deadline, todo = None, [os.fspath(p) for p in paths if os.path.lexists(p)]
    while todo:
        path = todo.pop()
        while _held(path):
            deadline = deadline or time.monotonic() + wait
            if time.monotonic() >= deadline:
                return Path(path)
            time.sleep(0.1)
        if os.path.isdir(path) and not is_link(Path(path)):
            try:
                with os.scandir(path) as entries:
                    todo += [e.path for e in entries]
            except OSError:  # (gone meanwhile, or not ours to look at: deleting it says so)
                continue
    return None


def delete(path: Path, wait: float = 5.0) -> None:
    """Delete a file, a folder or a link, trying for up to ``wait`` seconds while something in it can't be."""
    from .safearchive import is_link
    deadline = time.monotonic() + wait
    while os.path.lexists(path):
        try:
            if path.is_dir() and not is_link(path):
                rmtree(path)
            else:
                path.unlink(missing_ok=True)
        except OSError as e:
            if time.monotonic() >= deadline:
                raise
            if isinstance(e, PermissionError) and path.is_file() and not is_link(path):
                with contextlib.suppress(OSError):  # (marked read-only)
                    os.chmod(path, stat.S_IWRITE | stat.S_IREAD)
            time.sleep(0.25)


def gone(path: Path) -> bool:
    """Delete a folder if it can be; whether it's gone."""
    rmtree(path, ignore_errors=True)
    return not os.path.lexists(path)
