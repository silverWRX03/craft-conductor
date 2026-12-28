"""Running without a command window (the Windows executable).

The Windows build has no console of its own, so double-clicking it shows only the
browser. Its output goes, in order of preference:

1. wherever it was redirected (a script or CI capturing it);
2. the command prompt it was started from, if any;
3. a log file, ``craft-conductor.log`` in craft-conductor's folder (the web UI shows the activity anyway).

Programs craft-conductor starts (Java, Minecraft, loader installers) are started without a
window too, via ``NO_WINDOW``, and without Craft Conductor's secrets, via ``child_env()``.

The standalone download unpacks itself into a temporary folder (PyInstaller's ``_MEI…``) and looks for its
libraries there. Programs it starts mustn't: ``leave_bundle()`` takes that folder out of the environment they
get, and the ones that can stay open after Craft Conductor closes are started inside ``outside_bundle()``.
"""

from __future__ import annotations

import contextlib
import io
import os
import re
import sys
import threading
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


def running_programs() -> list[str] | None:
    """The names of all programs running on this Windows computer, in lower case ("java.exe"); None when that
    can't be told."""
    programs = _programs()
    return None if programs is None else [name for name, _, _ in programs]


def _programs() -> list[tuple[str, int, int]] | None:
    """The programs running on this Windows computer: (name, its number, the number of the one that started it). Windows is
    asked directly: its ``tasklist`` says the same, but it takes seconds on a busy computer, up to a minute (#629)."""
    if os.name != "nt":
        return None
    import ctypes
    from ctypes import wintypes

    class Entry(ctypes.Structure):  # (PROCESSENTRY32W)
        _fields_ = [("dwSize", wintypes.DWORD), ("cntUsage", wintypes.DWORD), ("th32ProcessID", wintypes.DWORD),
                    ("th32DefaultHeapID", ctypes.c_size_t), ("th32ModuleID", wintypes.DWORD), ("cntThreads", wintypes.DWORD),
                    ("th32ParentProcessID", wintypes.DWORD), ("pcPriClassBase", wintypes.LONG), ("dwFlags", wintypes.DWORD),
                    ("szExeFile", wintypes.WCHAR * 260)]
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel32.CreateToolhelp32Snapshot.argtypes = [wintypes.DWORD, wintypes.DWORD]
    kernel32.CreateToolhelp32Snapshot.restype = wintypes.HANDLE
    kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
    for step in (kernel32.Process32FirstW, kernel32.Process32NextW):
        step.argtypes, step.restype = [wintypes.HANDLE, ctypes.c_void_p], wintypes.BOOL
    snapshot = kernel32.CreateToolhelp32Snapshot(0x2, 0)  # TH32CS_SNAPPROCESS
    if snapshot in (None, ctypes.c_void_p(-1).value):  # INVALID_HANDLE_VALUE
        return None
    try:
        found, entry = [], Entry(dwSize=ctypes.sizeof(Entry))
        more = kernel32.Process32FirstW(snapshot, ctypes.byref(entry))
        while more:
            found.append((entry.szExeFile.lower(), entry.th32ProcessID, entry.th32ParentProcessID))
            more = kernel32.Process32NextW(snapshot, ctypes.byref(entry))
        return found if ctypes.get_last_error() == 18 else None  # ERROR_NO_MORE_FILES: that was all of them
    finally:
        kernel32.CloseHandle(snapshot)


WINDOWS = os.name == "nt"
_BUNDLE_FOLDER = re.compile(r"(^|[\\/])_MEI\w+([\\/]|$)")


def bundled() -> bool:
    """Whether this is the standalone download, running from the folder it unpacked itself into."""
    return bool(getattr(sys, "frozen", False) and getattr(sys, "_MEIPASS", ""))


def leave_bundle() -> None:
    """Take the standalone download's own folder out of this process's environment, before it starts anything:
    another program (Java, the browser, xdg-open) would load Craft Conductor's libraries instead of its own.
    On Linux PyInstaller's starter puts it in LD_LIBRARY_PATH, and keeps what was there in LD_LIBRARY_PATH_ORIG
    (which can name the copy before an update's restart: also out). Craft Conductor's own libraries are still
    found: Linux reads that variable when a program starts, and not again."""
    if not bundled():
        return
    env = os.environ
    if "LD_LIBRARY_PATH_ORIG" in env:
        env["LD_LIBRARY_PATH"] = env.pop("LD_LIBRARY_PATH_ORIG")
    for name in ("PATH", "LD_LIBRARY_PATH"):
        folders = env.get(name, "").split(os.pathsep)
        kept = [f for f in folders if not _BUNDLE_FOLDER.search(f)]
        if len(kept) < len(folders):
            env[name] = os.pathsep.join(kept)
            if not env[name]:
                del env[name]


def _dll_folder() -> str:
    """The extra folder Windows looks for this process's DLLs in ("" when none is set)."""
    import ctypes
    text = ctypes.create_unicode_buffer(32768)
    return text.value if ctypes.WinDLL("kernel32").GetDllDirectoryW(len(text), text) else ""


def _set_dll_folder(folder: str | None) -> None:
    import ctypes
    ctypes.WinDLL("kernel32").SetDllDirectoryW(ctypes.c_wchar_p(folder))


_dll_lock = threading.Lock()
_dll_starts = 0      # how many programs are being started right now (more than one thread can)
_dll_before = ""     # what the first of them found, put back by the last


@contextlib.contextmanager
def outside_bundle():
    """Around starting a program that can stay open after Craft Conductor closes (a launcher, the browser).
    On Windows the standalone download's starter makes its temporary folder the place to look for DLLs, and
    every program started inherits that: one that loaded a DLL from there kept the folder from being deleted, and
    closing Craft Conductor ended in a "Warning" window (#580). Craft Conductor's own libraries are found without
    it too, however long the start takes. Nothing changes when it isn't that download."""
    global _dll_starts, _dll_before
    if not WINDOWS or not bundled():
        yield
        return
    with _dll_lock:
        if not _dll_starts:
            _dll_before = _dll_folder()
            if _dll_before:
                _set_dll_folder(None)
        _dll_starts += 1
    try:
        yield
    finally:
        with _dll_lock:
            _dll_starts -= 1
            if not _dll_starts and _dll_before:
                _set_dll_folder(_dll_before)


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


def _one_command(argv: list[str]) -> bool:
    """Whether this was started for one answer (``--version``, ``backup``), and not to stay open: the control panel, a
    friend's setup and ``run`` never belong to a command window, as closing it would end them."""
    return bool(argv) and argv[0] not in ("start", "join", "run") and (argv[0] in ("--version", "--help", "-h") or not argv[0].startswith("-"))


def _asks(argv: list[str]) -> bool:
    """Whether the command is one that asks something and can't do without the answer."""
    return argv[0] == "setup" or (argv[0] == "web-password" and any(x in ("--set", "--pin") for x in argv)) \
        or (argv[:2] == ["firewall", "remove"] and not any(x in ("-y", "--yes") for x in argv))


def _command_window() -> bool:
    """Write to the command window this was typed in, if there is one. The standalone download runs as two programs, a
    starter without a window and this one: the window belongs to what started the starter (#809). A command that asks
    something gets a window of its own: the other one goes on reading the keys for its own next command."""
    global _own_window
    import ctypes
    kernel32, argv = ctypes.windll.kernel32, sys.argv[1:]
    if not bundled():
        return bool(kernel32.AttachConsole(-1))
    if not _one_command(argv):
        return False
    if _asks(argv):
        _own_window = bool(kernel32.AllocConsole())
        return _own_window
    started_by = {pid: parent for _, pid, parent in _programs() or []}
    window = started_by.get(os.getppid())
    return bool(window and kernel32.AttachConsole(window))


_own_window = False


def before_closing() -> None:
    """A window of its own closes with the program: what it says can be read first."""
    if _own_window:
        try:
            input("\nPress Enter to close this window...")
        except EOFError:
            pass


def setup() -> None:
    """Give a console-less process somewhere to write. Call before anything prints."""
    global _windowless
    if os.name != "nt" or sys.stdout is not None:
        return
    out = _std_handle_stream(-11, "w")   # STD_OUTPUT_HANDLE
    err = _std_handle_stream(-12, "w") or out
    if out is None:
        if _command_window():  # started from a command prompt
            try:
                out = open("CONOUT$", "w", encoding="utf-8", errors="replace", buffering=1)
                err = out
                sys.stdout, sys.stderr = out, err
                if _own_window:
                    sys.stdin = sys.__stdin__ = open("CONIN$", encoding="utf-8")  # (__stdin__: getpass hides what's typed then)
                else:
                    sys.stdin = sys.stdin or io.StringIO()  # (nobody can answer here: the window's own program reads the keys)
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
