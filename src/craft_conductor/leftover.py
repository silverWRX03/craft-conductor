"""A Minecraft left running (#609).

Ended by force (the Task Manager, a crash, ``kill -9``), Craft Conductor can't stop its servers any more: their
Minecraft runs on by itself, holding the port, the world and the server's files. The next Craft Conductor only
saw a port in use, and every start and update failed on files it couldn't touch.

So each start leaves a note in the server's own ``.craft-conductor`` folder (``server-process.json``): the
process's number and start (java.process_mark), its program, the server folder, and which Craft Conductor
started it. :func:`find` says whether that very process still runs with nobody looking after it. It has to be
sure: a number is given to another program sooner or later, and a container starts with the same low ones each
time. A server run as a service or in Docker has no such leftover (all of its processes end together).

Ending it, the world has to be saved. Minecraft does that when it's told to end the way its own console would:
SIGTERM on Linux and macOS, Ctrl+C on Windows. There it goes through the (hidden) console that Java was given,
sent by a small process of our own (:func:`ask_from_env`), so that Craft Conductor itself never gets it.
"""

from __future__ import annotations

import json
import logging
import os
import secrets
import signal
import subprocess
import sys
import time
from dataclasses import dataclass
from pathlib import Path

from . import private
from .desktop import NO_WINDOW, child_env
from .java import process_mark

log = logging.getLogger(__name__)

NOTE = "server-process.json"
ASK_ENV = "CRAFT_CONDUCTOR_ASK_TO_STOP"  # set to [state folder, server folder]: this process is the helper (Windows)
ASK_SECONDS = 60     # the helper at most (the standalone download unpacks itself first)
_RUN = secrets.token_hex(8)  # this very copy of Craft Conductor (an update's restart can keep the process number)


@dataclass(frozen=True)
class Leftover:
    pid: int
    mark: str        # java.process_mark, as it started
    started: float

    def runs(self) -> bool:
        """Whether it still does (counted as running when that can't be told)."""
        return process_mark(self.pid) in (self.mark, None)


def _program(pid: int) -> str:
    """The program it runs, as the system tells it ("" on macOS: it's in the mark there)."""
    from .peer import program_file
    return program_file(pid).removesuffix(" (deleted)")  # (Linux: the file was replaced meanwhile, as by an update)


def _place(folder: Path) -> str:
    return os.path.normcase(os.path.realpath(folder))


def note(state_dir: Path, server_dir: Path, pid: int) -> None:
    """The server's Minecraft was just started as ``pid``."""
    mark = process_mark(pid)
    if not mark:
        return  # (ended already, or a system that doesn't tell: nothing to go by later)
    data = {"pid": pid, "mark": mark, "program": _program(pid), "folder": _place(server_dir), "started": time.time(),
            "by": {"pid": os.getpid(), "mark": process_mark(os.getpid()), "run": _RUN}}
    path = Path(state_dir) / NOTE
    tmp = path.with_name(NOTE + ".tmp")
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp.write_text(json.dumps(data), encoding="utf-8")
        private.replace(tmp, path)
    except OSError as e:
        log.warning("couldn't note the server's process: %s", e)


def forget(state_dir: Path) -> None:
    """The process this Craft Conductor started has ended (a note another one left stays)."""
    data = _read(state_dir)
    if data is not None and data["by"].get("run") == _RUN:
        _remove(state_dir)


def _remove(state_dir: Path) -> None:
    try:
        (Path(state_dir) / NOTE).unlink(missing_ok=True)
    except OSError as e:  # (harmless: it's checked against the process each time)
        log.debug("couldn't remove %s: %s", NOTE, e)


def _read(state_dir: Path) -> dict | None:
    try:
        data = json.loads(private.read_text(Path(state_dir) / NOTE))
        return {"pid": int(data["pid"]), "mark": str(data["mark"]), "program": str(data["program"]),
                "folder": str(data["folder"]), "started": float(data["started"]), "by": dict(data["by"])}
    except (OSError, ValueError, TypeError, KeyError):
        return None


def _looked_after(by: dict) -> bool:
    """Whether the Craft Conductor that started it still runs (this one, or one in another window)."""
    if by.get("run") == _RUN:
        return True
    pid = by.get("pid")
    if not isinstance(pid, int) or pid == os.getpid():  # (this number was an earlier copy's: before an update's restart)
        return False
    return process_mark(pid) in (by.get("mark"), None)


def find(state_dir: Path, server_dir: Path) -> Leftover | None:
    """The Minecraft of the server in ``server_dir`` that an earlier Craft Conductor left running, if one is.
    Only when it's surely that one: its number, its start and its program are as noted, for this folder (a copy
    of a server brings the note along). A note about a process that has ended is removed."""
    data = _read(state_dir)
    if data is None or data["folder"] != _place(server_dir) or _looked_after(data["by"]):
        return None
    mark = process_mark(data["pid"])
    if mark is None:
        return None  # (can't be told: not surely ours)
    if mark != data["mark"]:
        _remove(state_dir)
        return None
    if _program(data["pid"]) != data["program"]:
        return None
    return Leftover(data["pid"], data["mark"], data["started"])


# ------------------------------------------------------------------ ending it
def wait(left: Leftover, seconds: float, sleep=time.sleep) -> bool:
    """Whether it ended within ``seconds``."""
    end = time.monotonic() + seconds
    while left.runs():
        if time.monotonic() >= end:
            return False
        sleep(0.25)
    return True


def ask(left: Leftover, state_dir: Path, server_dir: Path) -> bool:
    """Tell it to end, so that it saves the world first. False when it couldn't be told."""
    if not left.runs():
        return True
    if os.name != "nt":
        try:
            os.kill(left.pid, signal.SIGTERM)
        except OSError as e:
            log.warning("couldn't tell the Minecraft left running to end: %s", e)
            return False
        return True
    from . import selfupdate
    env = selfupdate.restart_env(child_env())
    env[ASK_ENV] = json.dumps([str(Path(state_dir).resolve()), str(Path(server_dir).resolve()), os.getpid()])
    # ("--version": a copy that doesn't know ASK_ENV, e.g. an older one put back meanwhile, must do nothing at all,
    # not open a control panel and the browser)
    argv = [*([sys.executable] if selfupdate.frozen() else [sys.executable, "-m", "craft_conductor"]), "--version"]
    if not selfupdate.frozen():  # (this copy, not another that this Python has installed)
        env["PYTHONPATH"] = os.pathsep.join(filter(None, [str(Path(__file__).resolve().parents[1]), env.get("PYTHONPATH", "")]))
    try:
        done = subprocess.run(argv, env=env, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                              stderr=subprocess.DEVNULL, timeout=ASK_SECONDS, **NO_WINDOW)
    except (OSError, subprocess.SubprocessError) as e:
        log.warning("couldn't tell the Minecraft left running to end: %s", e)
        return False
    if done.returncode:
        log.warning("couldn't tell the Minecraft left running to end (%s)", done.returncode)
    return done.returncode == 0


def ask_from_env() -> int | None:
    """``cli.main`` calls this first: when the variable is set, this process is the helper that sends Ctrl+C to
    the console of a Minecraft left running (Windows). It takes no process number from anyone: only the server's
    folders, and finds the process itself, from our note (:func:`find`)."""
    asked = os.environ.pop(ASK_ENV, "")
    if not asked:
        return None
    try:
        state_dir, server_dir, panel = json.loads(asked)
        left = find(Path(state_dir), Path(server_dir))
    except (ValueError, TypeError):
        return 2
    if left is None or os.name != "nt":
        return 2
    return _ctrl_c(left.pid, int(panel))


def _ctrl_c(pid: int, panel: int) -> int:
    """Ctrl+C in the console of ``pid``, as if it was pressed there; never in ``panel``'s. 0 when it was sent."""
    import ctypes
    from ctypes import wintypes
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel32.FreeConsole()       # (a process has one console at a time: its own, hidden, goes)
    if not kernel32.AttachConsole(wintypes.DWORD(pid)):
        return 3
    try:
        there = (wintypes.DWORD * 1024)()
        n = kernel32.GetConsoleProcessList(there, len(there))
        if panel in there[:min(n, len(there))]:
            return 4
        kernel32.SetConsoleCtrlHandler(None, True)  # (this process stays)
        if not kernel32.GenerateConsoleCtrlEvent(0, 0):  # (CTRL_C_EVENT, to everything in this console)
            return 5
        time.sleep(1)            # (delivered by the console: it has to be there still)
        return 0
    finally:
        kernel32.FreeConsole()


def hear_ctrl_c() -> None:
    """Before Minecraft is started (Windows): a process passes on "I don't take Ctrl+C" to what it starts, and
    Craft Conductor has that when an update was undone (rollback.py starts it in a group of its own). Minecraft
    left running couldn't be told to end then. With a window of its own, someone may have wanted it so: left alone."""
    if os.name != "nt":
        return
    import ctypes
    kernel32 = ctypes.WinDLL("kernel32")
    kernel32.GetConsoleWindow.restype = ctypes.c_void_p
    if not kernel32.GetConsoleWindow():
        kernel32.SetConsoleCtrlHandler(None, False)


def end_now(left: Leftover) -> None:
    """End it at once, whatever it's doing: what it hadn't saved is lost. Raises OSError when it can't be."""
    if os.name != "nt":
        if left.runs():
            os.kill(left.pid, signal.SIGKILL)
        return
    import ctypes
    from ctypes import wintypes
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel32.OpenProcess.restype = wintypes.HANDLE
    kernel32.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
    kernel32.TerminateProcess.argtypes = [wintypes.HANDLE, wintypes.UINT]
    kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
    handle = kernel32.OpenProcess(0x0001 | 0x1000, False, left.pid)  # PROCESS_TERMINATE | QUERY_LIMITED_INFORMATION
    if not handle:
        if process_mark(left.pid) != left.mark:
            return
        raise ctypes.WinError(ctypes.get_last_error())
    try:  # (looked at again now that it's held: its number can't go to another program meanwhile)
        if process_mark(left.pid) == left.mark and not kernel32.TerminateProcess(handle, 1):
            raise ctypes.WinError(ctypes.get_last_error())
    finally:
        kernel32.CloseHandle(handle)
