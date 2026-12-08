"""Running without a command window (the Windows executable).

The Windows build has no console of its own, so double-clicking it shows only the
browser. Its output goes, in order of preference:

1. wherever it was redirected (a script or CI capturing it);
2. the command prompt it was started from, if any;
3. a log file, ``craft-conductor.log`` in craft-conductor's folder (the web UI shows the activity anyway).

Programs craft-conductor starts (Java, Minecraft, loader installers) are started without a
window too, via ``NO_WINDOW``, and without Craft Conductor's secrets, via ``child_env()``.
"""

from __future__ import annotations

import io
import os
import sys
from pathlib import Path

#: pass to subprocess calls: on Windows, don't open a console window for the child
NO_WINDOW: dict = {"creationflags": 0x08000000} if os.name == "nt" else {}  # CREATE_NO_WINDOW

#: Secrets Craft Conductor keeps in its own environment (the CurseForge key: yours, or the one
#: built into the downloads; the first password for Docker). Programs it starts never need them,
#: and some run code nobody here wrote (every mod on a server can read the server's environment).
SECRET_ENV = ("CRAFT_CONDUCTOR_CURSEFORGE_API_KEY", "CRAFT_CONDUCTOR_INITIAL_PASSWORD")


def windows_powershell() -> str:
    """Windows' own PowerShell, by its full path: never a powershell.exe in the current folder, the
    program's own folder or on PATH (someone could put one there, and some of it runs as administrator)."""
    return os.path.join(os.environ.get("SystemRoot", r"C:\Windows"), "System32", "WindowsPowerShell", "v1.0", "powershell.exe")


def child_env() -> dict[str, str]:
    """The environment for a program Craft Conductor starts: its own, without the secrets."""
    env = {k: v for k, v in os.environ.items() if k.upper() not in SECRET_ENV}
    if sys.platform.startswith("linux") and not _utf8_locale(env):
        # Started with no locale (cron, `runuser -l`, a minimal container): Java then can't use a folder
        # named outside ASCII ("Сервер サーバー": UnsatisfiedLinkError, it doesn't start, #292).
        # Craft Conductor's own service sets LANG=C.UTF-8 for the same reason.
        env["LC_ALL"] = "C.UTF-8"
    return env


def _utf8_locale(env: dict[str, str]) -> bool:
    """Whether programs started with ``env`` read and write file names as UTF-8 (the locale's
    character set: LC_ALL, else LC_CTYPE, else LANG, as the C library picks them)."""
    ctype = env.get("LC_ALL") or env.get("LC_CTYPE") or env.get("LANG") or ""
    return "utf-8" in ctype.lower() or "utf8" in ctype.lower()

_windowless = False
LOG_LIMIT = 5 << 20


def windowless() -> bool:
    """True when nobody can see a console (double-clicked, no command window)."""
    return _windowless


def _std_handle_stream(which: int, mode: str):
    """A Python stream for an inherited standard handle (a pipe or file), if there is one."""
    import ctypes
    import msvcrt
    kernel32 = ctypes.windll.kernel32
    kernel32.GetStdHandle.restype = ctypes.c_void_p
    handle = kernel32.GetStdHandle(which)
    if not handle or handle == ctypes.c_void_p(-1).value:
        return None
    try:
        fd = msvcrt.open_osfhandle(handle, os.O_RDONLY if "r" in mode else os.O_WRONLY)
        return open(fd, mode, encoding="utf-8", errors="replace", buffering=1, closefd=False)
    except OSError:
        return None


def log_path() -> Path:
    home = Path(os.environ.get("CRAFT_CONDUCTOR_HOME") or Path.home() / "craft-conductor")
    return home / ".craft-conductor" / "craft-conductor.log"


def _log_file():
    path = log_path()
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        if path.exists() and path.stat().st_size > LOG_LIMIT:
            os.replace(path, path.with_suffix(".log.1"))
        return open(path, "a", encoding="utf-8", errors="replace", buffering=1)
    except OSError:
        return io.StringIO()


def let_go_of_logs(folder: Path) -> int:
    """Close every log file this process holds open inside ``folder`` (the uninstall, before it
    deletes the state folder: Windows can't delete a file that's open, R7). What was written there
    goes nowhere from then on. Returns how many were closed."""
    import logging
    inside = os.path.normcase(os.path.abspath(folder)).rstrip("\\/") + os.sep

    def ours(stream) -> bool:
        name = getattr(stream, "name", None)
        return isinstance(name, str) and os.path.normcase(os.path.abspath(name)).startswith(inside)
    held = {}
    loggers = [logging.getLogger(), *(x for x in logging.Logger.manager.loggerDict.values() if isinstance(x, logging.Logger))]
    nowhere = open(os.devnull, "w", encoding="utf-8")  # (written to, never kept)
    for logger in loggers:
        for handler in list(logger.handlers):
            stream = getattr(handler, "stream", None)
            if isinstance(handler, logging.StreamHandler) and ours(stream):
                held[id(stream)] = stream
                handler.setStream(nowhere)
    for attr in ("stdout", "stderr"):
        stream = getattr(sys, attr)
        if ours(stream):
            held[id(stream)] = stream
            setattr(sys, attr, nowhere)
    for stream in held.values():
        try:
            stream.close()
        except OSError:
            pass
    return len(held)


def setup() -> None:
    """Give a console-less process somewhere to write. Call before anything prints."""
    global _windowless
    if os.name != "nt" or sys.stdout is not None:
        return
    out = _std_handle_stream(-11, "w")   # STD_OUTPUT_HANDLE
    err = _std_handle_stream(-12, "w") or out
    if out is None:
        import ctypes
        if ctypes.windll.kernel32.AttachConsole(-1):  # started from a command prompt
            try:
                out = open("CONOUT$", "w", encoding="utf-8", errors="replace", buffering=1)
                err = out
                sys.stdout, sys.stderr = out, err
                print(flush=True)  # start on a line of its own after the prompt
                return
            except OSError:
                out = None
    if out is None:
        _windowless = True
        out = err = _log_file()
    sys.stdout, sys.stderr = out, err
    if sys.stdin is None:
        sys.stdin = _std_handle_stream(-10, "r") or io.StringIO()


def show_error(message: str) -> None:
    """A message box, for errors nobody would otherwise see."""
    if not _windowless:
        print(message, file=sys.stderr)
        return
    try:
        import ctypes
        ctypes.windll.user32.MessageBoxW(None, message, "craft-conductor", 0x10)  # MB_ICONERROR
    except Exception:
        pass
