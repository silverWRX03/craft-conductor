"""``craft-conductor run``: keep the server up and keep it updated.

The daemon owns the server process. It restarts it after crashes, checks for
updates on a schedule (or when ``craft-conductor update`` drops a request file), and applies
them with an in-game countdown. Anything slow (starting, updating, backups, Java
installs) runs as a *job*: one at a time, in the background, so the optional web
UI stays responsive while it happens.
"""

from __future__ import annotations

import contextlib
import faulthandler
import json
import logging
import os
import re
import signal
import subprocess
import sys
import threading
import time
from collections import deque
from pathlib import Path
from typing import Any, Callable

from . import __version__, notice, packfiles, rollback, selfupdate, setup as setupmod, worldtools
from .http import HttpError, sha1_file
from .java import process_mark, same_process
from .manager import ClosingDown, LeftRunning, Manager, ManualDownloadRequired, Result, still_there
from .process import JOINED, LEFT, READY, ServerProcess, TypedStop, check_command, exit_words
from .properties import read_properties

log = logging.getLogger(__name__)

CRASH_WINDOW = 600      # seconds
MAX_CRASHES = 3         # within CRASH_WINDOW before giving up
EMPTY_RETRY = 300       # seconds between "is anyone online?" checks when waiting for an empty server
SELF_CHECK_INTERVAL = 24 * 3600
MANUAL_WAIT = 12 * 3600  # how long setup waits for mods to be downloaded by hand
MANUAL_POLL = 10         # seconds between looks in the manual-downloads folder while it waits
RESTART_WARNING = 60     # seconds players are given when Restart is pressed with them on (and the owner agrees)
CLOSE_WAIT = 30          # seconds a start cut short by closing gets to put things right (an update's files)
STOP_WARNING = 60        # seconds players are given when a stop request asks for a warning (the uninstall)
STOP_REQUEST = "stop-requested"
PID_FILE = "daemon.pid"
STILL_RUNNING = "still running"  # Daemon.state: its Minecraft was left running by an earlier Craft Conductor (leftover.py)


# Which server the current thread is working for, so that with several servers in one
# process (the hub) each one's activity feed only shows its own messages.
_context = threading.local()


def register_dump_signal() -> None:
    """On Unix, let SIGUSR1 dump every thread's Python stack without needing gdb/py-spy (#469)."""
    sig = getattr(signal, "SIGUSR1", None)
    if sig is None:
        return
    try:
        faulthandler.register(sig, all_threads=True)
    except (OSError, ValueError, RuntimeError, AttributeError):
        pass


def current_server() -> str | None:
    return getattr(_context, "server", None)


def set_current_server(server_id: str | None) -> None:
    _context.server = server_id


def pid_path(manager: Manager) -> Path:
    return manager.config.state_dir / PID_FILE


def request_path(manager: Manager) -> Path:
    return manager.config.state_dir / "update-requested"


def self_update_request_path(manager: Manager) -> Path:
    return manager.config.state_dir / "self-update-requested"


def stop_request_path(manager: Manager) -> Path:
    return manager.config.state_dir / STOP_REQUEST


def pid_alive(pid: int) -> bool:
    if os.name == "nt":
        # os.kill(pid, 0) would send Ctrl+C on Windows, so ask the kernel instead.
        import ctypes
        kernel32 = ctypes.windll.kernel32
        handle = kernel32.OpenProcess(0x1000, False, pid)  # PROCESS_QUERY_LIMITED_INFORMATION
        if not handle:
            return False
        try:
            code = ctypes.c_ulong()
            return bool(kernel32.GetExitCodeProcess(handle, ctypes.byref(code))) and code.value == 259  # STILL_ACTIVE
        finally:
            kernel32.CloseHandle(handle)
    try:
        os.kill(pid, 0)
        return True
    except ProcessLookupError:
        return False
    except PermissionError:  # alive, owned by someone else
        return True


def note_pid(path: Path, pid: int | None = None) -> None:
    """Note in ``path`` which process this Craft Conductor is (or ``pid``, one it started): its number, and in a file
    beside it when it started (its own file: earlier versions read a number and nothing else)."""
    pid = pid or os.getpid()
    mark = process_mark(pid)
    if mark:
        _mark_path(path).write_text(json.dumps({"pid": pid, "mark": mark}))
    else:
        _mark_path(path).unlink(missing_ok=True)
    path.write_text(str(pid))


def drop_pid(path: Path) -> None:
    path.unlink(missing_ok=True)
    _mark_path(path).unlink(missing_ok=True)


def is_noted(pid: int, mark: str | None, noted: float | None, unsure: bool = True) -> bool:
    """Whether ``pid`` runs and is the very process that was noted at ``noted`` with ``mark`` (its process_mark): its
    number can be another program's by now (#611). ``unsure``: the answer when that can't be told."""
    if not pid_alive(pid):
        return False
    if not mark:  # (an earlier version's note, without its start: a program that started after it was written isn't it)
        return same_process(pid, noted, unsure)
    now = process_mark(pid)
    # (its start alone: on macOS the program's name follows, and restarting into a new version changes that)
    return unsure if now is None else now.split()[:6] == str(mark).split()[:6]


def noted_pid(path: Path, unsure: bool = True) -> int | None:
    """The process noted in ``path`` (:func:`note_pid`), while it runs. A note stays behind when the computer goes
    off, and its number can be another program's by then: that one isn't ours (:func:`is_noted`). Raises OSError when
    the note is there but can't be read."""
    try:
        pid = int(path.read_text().strip())
    except (FileNotFoundError, ValueError):
        return None
    try:
        said = json.loads(_mark_path(path).read_text())
        mark = said["mark"] if said["pid"] == pid else None
    except (OSError, ValueError, KeyError, TypeError):
        mark = None
    try:
        noted = path.stat().st_mtime
    except OSError:
        noted = None
    return pid if is_noted(pid, mark, noted, unsure) else None


def _mark_path(path: Path) -> Path:
    return path.with_name(path.name + ".started")


def running_pid(manager: Manager) -> int | None:
    return running_pid_in(manager.config.state_dir)


def running_pid_in(state_dir: Path) -> int | None:
    """The `craft-conductor run` looking after the server whose state folder this is, if one runs
    (read without loading its craft-conductor.toml: the uninstall). Raises OSError when the pid file
    is there but can't be read (in use, no permission): that isn't "not running"."""
    return noted_pid(state_dir / PID_FILE)


def request_stop(manager: Manager, warning: str = "") -> None:
    """Ask a running daemon to stop the server cleanly and exit (works on every OS)."""
    request_stop_in(manager.config.state_dir, warning)


def request_stop_in(state_dir: Path, warning: str = "") -> None:
    """``request_stop`` by the server's state folder. ``warning``: why, told in game to the players on
    it, who are given a minute first (STOP_WARNING); without one it stops straight away."""
    state_dir.mkdir(parents=True, exist_ok=True)
    (state_dir / STOP_REQUEST).write_text("stop" + (f"\n{warning}" if warning else ""), encoding="utf-8")


class LogBuffer:
    """A bounded, thread-safe list of entries with increasing sequence numbers."""

    ROUTINE = 50   # of the entries that come once per mod, only the newest are kept: a big modpack's pushed all others out (#857)

    def __init__(self, maxlen: int):
        self._items: deque[dict] = deque(maxlen=maxlen)
        self._routine: deque[dict] = deque()
        self._seq = 0
        self._lock = threading.Lock()

    def append(self, routine: bool = False, **item: Any) -> None:
        with self._lock:
            self._seq += 1
            entry = {"seq": self._seq, "time": time.time(), **item}
            self._items.append(entry)
            if routine:
                self._routine.append(entry)
                if len(self._routine) > self.ROUTINE:
                    old = self._routine.popleft()
                    if old["seq"] >= self._items[0]["seq"]:  # (still there)
                        self._items.remove(old)

    def since(self, seq: int, limit: int = 1000) -> tuple[list[dict], int]:
        with self._lock:
            items = [i for i in self._items if i["seq"] > seq]
            return items[-limit:], self._seq


class _EventHandler(logging.Handler):
    def __init__(self, buffer: LogBuffer, server_id: str | None = None):
        super().__init__(logging.INFO)
        self.buffer = buffer
        self.server_id = server_id

    def emit(self, record: logging.LogRecord) -> None:
        if self.server_id is not None and current_server() != self.server_id:
            return  # another server's message
        try:
            self.buffer.append(getattr(record, "routine", False), level=record.levelname.lower(), message=record.getMessage())
        except Exception:
            pass


def decision_to_dict(m: Manager, decision, changes) -> dict:
    from . import reminders
    plan = decision.plan
    try:
        lagging = reminders.lagging(m, decision)
    except Exception as e:  # never let this break the update check
        log.debug("couldn't work out which mods are behind: %s", e)
        lagging = None
    return {
        "checked_at": time.time(),
        "installed": m.lock.minecraft,
        "latest": decision.latest,
        "target": plan.minecraft if plan else None,
        "fingerprint": plan.fingerprint if plan else None,
        "loader_version": plan.loader_version if plan else None,
        "up_to_date": bool(plan and (changes is None or changes.empty)),
        "changes": changes.summary() if changes else [],
        "dropped": [{"name": b.name, "reason": b.reason} for b in plan.dropped] if plan else [],
        "manual": [{"name": x.name, "filename": x.filename, "url": x.manual_url, "sha1": x.sha1}
                   for x in m.missing_manual(plan)] if plan else [],
        "blocked": [{
            "minecraft": p.minecraft,
            "loader_missing": p.loader_version is None,
            "loader_reason": p.loader_reason,  # (only when it says more than "no build yet")
            "blockers": [{"name": b.name, "reason": b.reason, "waiting": b.waiting, "chain": b.chain or [b.name],
                          "checked": b.checked, "explain": b.explain(p.minecraft, p.loader),
                          "dependency": b.dependency_of is not None} for b in p.blockers],
        } for p in decision.blocked],
        "lagging": lagging,
    }


class Daemon:
    def __init__(self, manager: Manager, tick: float = 2.0, autostart: bool = True,
                 server_id: str | None = None, hub_managed: bool = False):
        self.m = manager
        self.tick = tick
        #: start the server when craft-conductor starts (``craft-conductor run``); the hub waits for a click instead
        self.autostart = autostart
        self.server_id = server_id
        #: one of several servers run by the hub, which handles the terminal and self-updates
        self.hub_managed = hub_managed
        self.proc: ServerProcess | None = None
        self.stop_requested = threading.Event()
        self._stop_signal = False
        #: set while a restart gives players their minute (#205): Stop sets it, and the server stops instead
        self.restart_warning: threading.Event | None = None
        self.exit_code = 0
        self.crashes: deque[float] = deque()
        self.next_check = 0.0
        self.announced: set[str] = set()

        self.want_running = autostart   # False after a deliberate stop (no crash restarts)
        self._stays = ""  # what the last update said of removed mods that are still there, as a line of its own
        self._aside = ""  # and what's still to be said of your own files that were kept, switched off, as mods were taken off (#804)
        self.gave_up = False  # it's off because it wouldn't run, not because someone stopped it: an update may start it (#660)
        self.web_enabled = False
        self.ui = None
        self.open_browser = False
        self.console = LogBuffer(3000)
        self.events = LogBuffer(500)
        self.players: set[str] = set()
        from .activity import Activity
        self.activity = Activity(getattr(getattr(manager, "config", None), "state_dir", None))  # who played when (Players page)
        self._sched_last = None  # the last time schedules were looked at
        self._backup_owed = False  # a scheduled backup that came due while another job ran
        self._skip_said = ""     # the backup that was said to be still good (scheduled_backup)
        self._restart_owed: float | None = None  # when a scheduled restart came due that hasn't happened yet
        # The server's hours (roadmap 45, schedule.py): whether they were on at the last look (None: not looked
        # yet, so Craft Conductor opening during them starts the server), when they ended with the server still
        # to stop, and a start outside them: kept on until a time, or "stop" (until Stop is pressed).
        self._hours_was_on: bool | None = None
        self._hours_stop_owed: float | None = None
        self._hours_waiting_said = False
        self._stopped = None  # the process that someone stopped last (one that an update only tries isn't one, #697)
        self.keep_on: float | str | None = None
        self.meter = None        # recent TPS samples (perf.Meter), made when first asked for
        self.crashed_at = None   # when the server last stopped unexpectedly
        self.problem: dict | None = None  # what went wrong last (explain.py), until it starts fine
        self._left_stuck: str | None = None  # the Minecraft left running that didn't end when it was asked to
        self.add_missing = False     # the Dashboard's Add was pressed: the next start installs what it added
        self.put_back: set[str] = set()  # installed mods (keys) whose file is gone: put back with the next start
        self.tunnel_status = None  # the last playit.gg tunnel check (tunnel.check)
        self.started_at: float | None = None
        self.last_check: dict | None = None
        self.waiting_for_manual = False       # setup is paused for mods downloaded by hand
        self._manual_arrived = threading.Event()  # a mod downloaded by hand came in (or stop was pressed)
        self._manual_stop = False
        self._manual_wrong: dict[str, tuple[int, int]] = {}  # files there that aren't the one wanted (not hashed again)
        self.rehearsal = None      # the last update rehearsal (rehearsal.Rehearsal), if any
        self.lag = None            # the last lag finder look (lagfinder.LagFinder), if any
        self._slow = 0             # readings in a row below lagfinder.LAGGY_TPS
        self._next_lag_watch = 0.0
        self._last_lag_look = -1e9
        self.ops = threading.Lock()     # one job at a time
        self.job: dict | None = None
        self.last_job: dict | None = None
        self.kept_own = ""  # (what the last update that worked said about your own mod files it kept, switched off)
        #: what's wrong with a craft-conductor.toml edited by hand while this runs (its earlier settings are
        #: still used): shown on the Servers page until the file is put right (#283)
        self.config_problem: str | None = None
        self.updater = selfupdate.Updater()     # a newer craft-conductor release, if any, and how its update stands
        self.next_self_check = time.monotonic() + 30
        self.restart_requested = False           # re-exec craft-conductor after exiting (self-update)
        manager.on_line = self._on_line
        manager.on_process = self._on_process

    # ------------------------------------------------------------ state
    @property
    def state(self) -> str:
        if self.proc and self.proc.running:
            return "running" if self.proc.ready.is_set() else "starting"
        return STILL_RUNNING if self.left_running() else "stopped"

    def left_running(self):
        """The server's Minecraft that an earlier Craft Conductor, ended by force, left running (#609): it can't be
        seen or controlled from here, only ended. None while this one runs the server."""
        if self.proc and self.proc.running:
            return None
        look = getattr(self.m, "left_running", None)
        return look() if look else None

    @property
    def shown_problem(self) -> dict | None:
        """What the Dashboard says is wrong: a Minecraft left running comes before what went wrong last."""
        left = self.left_running()
        if left is None:
            return self._still_so(self.problem)
        from .explain import left_running
        return left_running(left.started, stuck=self._left_stuck == left.mark)

    def _still_so(self, problem: dict | None) -> dict | None:
        """``problem``, without what's over: the mod it's about was taken off the server elsewhere (the Mods page), so there's
        nothing left to choose; of several to blame, the ones that are gone have no button (#620)."""
        if not problem or problem.get("fixed"):
            return problem

        def there(filename: str) -> bool:
            mod = next((m for m in self.m.lock.mods if m.filename == filename), None)
            return (self.m.mod_path(mod) if mod else self.m.mods_dir / filename).is_file()
        gone = [a for a in problem["actions"] if a.get("filename") and not there(a["filename"])]
        if not gone:
            return problem
        return None if gone[0] is problem["actions"][0] else {**problem, "actions": [a for a in problem["actions"] if a not in gone]}

    def _on_process(self, proc: ServerProcess) -> None:
        self.proc = proc
        self.players.clear()
        self.activity.all_left()  # (anyone still counted from before was gone by now)
        self.started_at = None

    def _on_line(self, line: str) -> None:
        self.console.append(text=line)
        if m := JOINED.search(line):
            self.players.add(m.group(1))
            self.activity.joined(m.group(1))
        elif m := LEFT.search(line):
            self.players.discard(m.group(1))
            self.activity.left(m.group(1))
        elif READY.search(line):
            self.started_at = time.time()
            hub = getattr(self, "hub", None)
            if hub is not None:
                threading.Thread(target=hub.after_ready, args=(self,), daemon=True, name="after-ready").start()
            if self.proc and worldtools.first_waiting(self.m.config.state_dir):  # (what was chosen for it: a new server, #725, or a new Minecraft, #759)
                threading.Thread(target=self._first_rules, args=(self.proc,), daemon=True, name="first-rules").start()

    def _first_rules(self, proc: ServerProcess) -> None:
        set_current_server(self.server_id)
        worldtools.first_rules(proc, self.m)

    def send_command(self, command: str) -> None:
        if not self.proc or not self.proc.running:
            raise RuntimeError("the server is not running")
        check_command(command)  # (before it's shown in the console as if it ran)
        self.console.append(text=f"> {command}", source="user")
        self.proc.send(command)

    def ask_command(self, command: str, parse, timeout: float = 3):
        """Like :meth:`send_command`, and returns what the server answered (``parse(lines)``; None when it
        didn't, in time)."""
        if not self.proc or not self.proc.running:
            raise RuntimeError("the server is not running")
        check_command(command)
        self.console.append(text=f"> {command}", source="user")
        return self.proc.ask(command, parse, timeout=timeout)

    # ------------------------------------------------------------- jobs
    def submit(self, name: str, fn: Callable[..., Any], *args: Any) -> bool:
        """Run ``fn`` in the background unless another job is running."""
        if not self.ops.acquire(blocking=False):
            return False
        self.job = {"name": name, "started": time.time()}

        def runner():
            set_current_server(self.server_id)
            ok, message = True, ""
            try:
                message = fn(*args) or "done"
            except (ClosingDown, LeftRunning) as e:  # (nothing was touched, and the Dashboard says what to do: no report)
                ok, message = False, str(e)
                log.warning("%s: %s", name, message)
            except Exception as e:
                ok, message = False, str(e)
                report = self.failure_report(name, e)
                log.error("%s failed: %s", name, message)
                if report:
                    message += f"\nThe details are in {report}"
                    log.error("the details are in %s", report)
            finally:
                self.last_job = {"name": name, "ok": ok, "message": message, "finished": time.time()}
                self.job = None
                self.ops.release()
        threading.Thread(target=runner, daemon=True, name=f"job:{name}").start()
        return True

    def start_server(self, after_crash: bool = False) -> str:
        if self.proc and self.proc.running:
            self.want_running = True
            return "already running"
        self._forget_failed_start()  # (this one gives its own reason, or none: #625)
        self._check_left_running()  # (first: its port in use, its files held, aren't what went wrong)
        # An update, restore or world swap cut off half-way (the computer turned off) is put
        # right before the server runs on half-changed files. (Before its port is refused: until then, its Settings can't change it, #747.)
        self.m.recover()
        hub = getattr(self, "hub", None)
        if hub is not None:
            hub.check_port(self)
            hub.check_memory(self)
            hub.before_start(self)
        self.want_running, self.gave_up = True, False
        self._asked_after(self.proc)
        before = self.proc
        if not self.m.lock.installed:
            log.info("no server installed yet; installing")
            self.check_for_updates(force=True)
            if not self.m.lock.installed:
                raise RuntimeError("no server could be installed yet; see the Updates page")
            if self._is_up(before):  # the install left it running
                self._forget_failed_start()
                return "installed and started"
            if self._stopped_since(before):
                return self._stays_stopped()
            why = ""
        else:
            why = self._before_start()
            if self._is_up(before):
                self._forget_failed_start()
                if why:  # (it's the version from before that runs)
                    return f"started\n{why + self._stays + self._say_aside()}"
                kept = "\n".join(line for line in dict.fromkeys(f"{self.kept_own}{self._say_aside()}".split("\n")) if line)
                return f"updated and started\n{kept}" if kept else "updated and started"
            if self._stopped_since(before):  # (what was asked for last counts, #785)
                return self._stays_stopped(why + self._stays + self._say_aside() if why else self.kept_own)
        try:
            self.m.start_server()
        except ClosingDown:
            raise
        except Exception as e:
            self._explain(self.m.last_start_lines, "start", since=self.m.last_start_since, refused=str(e))
            if self.problem and self.problem["cause"] == "players-only" and self.m.last_start_ended and not after_crash:
                name = self.problem["actions"][0]["name"]  # (never taken off by itself: the world may need its blocks, #620)
                self.m.notifier.send(f"The server didn't start: {name} stopped it. Nothing has been changed: the Dashboard "
                                     "explains why, and has buttons to choose what to do.")
            if why and self.problem:  # (what was to go in first didn't: said, or the same message came back unexplained)
                self.problem = {**self.problem, "update": why}
            raise
        self._forget_failed_start()
        self.m.notifier.send(f"Server is up (Minecraft {self.m.lock.minecraft})")
        return "started" + (f"\n{why + self._stays}" if why and (self._stays or self._aside) else "") + self._say_aside()

    def _say_aside(self) -> str:
        """Lines on your own files that were kept, switched off, for the message of the first start that works after it."""
        said, self._aside = self._aside.strip("\n"), ""
        return f"\n{said}" if said else ""

    def _is_up(self, before) -> bool:
        """Whether the server runs that an update or an install may have started, in place of ``before``. One that "stop"
        was used on is still saving its world: how that ends is waited for (#828)."""
        proc = self.proc
        if proc is None or not proc.running:
            return False
        if proc is not before and proc.told_to_stop:
            with contextlib.suppress(subprocess.TimeoutExpired):
                proc.proc.wait(self.m.config.server.stop_timeout)
        return proc.running

    def _stopped_since(self, before) -> bool:
        """Whether the server that an update or an install has just started, in place of ``before``, was up and then ended
        because "stop" was used on it, in its console or in the game: the start that it's a part of leaves it off (#785)."""
        proc = self.proc
        return proc is not None and proc is not before and not proc.running and proc.ready.is_set() and proc.told_to_stop

    def _stays_stopped(self, more: str = "") -> str:
        """The job's words then, and what else there's to say of the update (``more``)."""
        self._stopped_by_command(self.proc)
        self._forget_failed_start()
        if more:
            return f"it was up, then stop was used in its console or in the game, so it stays off\n{more}"
        return "it was up, then stop was used in its console or in the game, so it stays off"

    def _check_left_running(self) -> None:
        if self.left_running():
            raise LeftRunning()

    def _ended(self) -> None:
        """The server this one started has stopped, by itself too: nobody is on any more (#825), and the note about its
        process goes (leftover.py)."""
        self.players.clear()
        ended = getattr(self.m, "ended", None)
        if ended:
            ended(self.proc)

    def end_left_running(self, now: bool = False) -> str:
        """End the Minecraft left running from before: told to, as its own console would, it saves the world first.
        ``now`` (asked for on the Dashboard, once it didn't end that way): at once, whatever it's doing."""
        from . import leftover
        left = self.left_running()
        if left is None:
            return "already stopped"
        state, server = self.m.config.state_dir, self.m.server_dir
        if now:
            log.warning("ending the Minecraft left running from before (process %d) without waiting for it", left.pid)
            leftover.end_now(left)
        else:
            log.info("telling the Minecraft left running from before (process %d) to stop", left.pid)
        if (not now and not leftover.ask(left, state, server)) \
                or not leftover.wait(left, 30 if now else self.m.config.server.stop_timeout):
            self._left_stuck = left.mark
            raise RuntimeError("its Minecraft didn't stop when it was told to: the Dashboard says what you can do")
        self._left_stuck = None
        self.left_running()  # (its note goes)
        log.info("the Minecraft left running from before has ended")
        return ("its Minecraft was ended: what it hadn't saved is lost. Press Start to run it again" if now else
                "its Minecraft saved the world and stopped. Press Start to run it again")

    def _before_start(self) -> str:
        """What goes in on the way up: an update (a server started by hand after sitting stopped), and what the
        Dashboard's Add promised (#582); and what comes off: a mod that was removed or moved to Players (#610).
        Returns why it didn't, if it didn't: the server starts as it is."""
        why = gone = self._stays = ""
        self.m.forget_last_start()
        before = self.proc
        added, back = self.add_missing, self.put_back
        self.add_missing, self.put_back = False, set()
        update = not self.autostart and self.m.config.updates.auto_upgrade and not (added and self.m.lock.needed)
        try:  # (first: what only takes a mod off leaves the others' files as they are)
            self.m.put_back(back)
        except Exception as e:
            log.warning("couldn't put a mod's file back: %s", e)
            gone = f"a mod's file couldn't be put back: {e}"  # (starts with words: the page translates it as a second line)

        def look() -> str | None:
            if update:
                said = self.check_for_updates(allow_stopped=True)
            elif added or self.m.unlisted_mods(self.m.lock.needed):  # (updates wait for the owner: only what was added goes in, and what was taken off goes)
                said = self.check_for_updates(allow_stopped=True, target=self.m.lock.minecraft, only_new=True, asked=added)
            else:
                return None
            return said if added and said != "up to date" else None
        # (With a mod there that the server doesn't start with, an update would fail over it too: that one goes first.)
        def off(plan) -> str | None:
            result = self._take_off(plan)
            return None if result is None or result.process else ""  # ("": off for good, and the start says what's wrong now)
        broken, rest = lambda: off(self.m.without_broken()), lambda: off(self.m.without_unlisted())
        for step in (broken, look, rest):
            if self.proc and self.proc.running or self._stopped_since(before):
                break
            try:
                said = step()
            except Exception as e:
                why = str(e)
                log.warning("update before starting failed (%s); starting the current version", e)
                self.m.recover()  # (if its backup couldn't be put back, don't start half-updated files)
                if step != look or self.m.met_something_else():  # (the port is still taken: it would only fail again)
                    break
            else:
                why = why if said is None or added and not said else said
        if back & {m.key for m in self.m.gone_mods()}:  # (an update that went in wrote every mod's file)
            why = gone or why
        return why.strip().split("\n")[0][:400]

    def _take_off(self, plan) -> Result | None:
        """Take off mods that were removed or moved to Players (``plan``, if there's any), with everything else left as it
        is: that needs no mod site, and no plan for all the others (#650)."""
        if plan is None:
            return None
        result = self.m.apply(plan, restart=True)
        self._stays = f"\n{still_there(result.stays)}" if result.stays else self._stays
        if result.process:
            self.proc = result.process
        if not result.ok:
            raise RuntimeError(result.text) from result.error
        self.kept_own = result.text.removeprefix(result.message).strip()
        self._aside += "".join(f"\n{line}" for line in result.own_files)
        return result

    def _forget_failed_start(self) -> None:
        """Another start was asked for, or the server is up, however it got there (a plain start, or after an install
        or update): an earlier failed start's explanation goes from the Dashboard (#188)."""
        # (a crash's stays until it's dismissed, what was chosen on it is done, or the mod it's about is gone)
        p = self.problem
        if p and (p.get("kind") == "start" or p.get("fixed") or self._still_so(p) is None):
            self.problem = None

    def _forget_gone(self) -> None:
        """An update went in: the Dashboard's explanation goes when the server is up again, or when the mod it's about is off
        (#660)."""
        if self.proc and self.proc.running:
            self._forget_failed_start()
        elif self.problem and self._still_so({**self.problem, "fixed": None}) is None:
            self.problem = None

    def _explain(self, lines: list[str], kind: str, since: float = float("inf"), refused: str = "") -> dict | None:
        """Keep what went wrong, in plain words with fix buttons, for the Dashboard, and return it. ``since``: only crash
        reports written after this are this start's (diagnose.last_report). ``refused``: why it wasn't started, for when
        Minecraft didn't run at all (no ``lines``)."""
        from .explain import explain
        forced = self.m.config.java_version
        java_auto = forced is not None and forced < (self.m.lock.java_major or 8)
        try:
            if lines or not refused:
                problem = explain(lines, self.m.server_dir, self.m.lock.mods, since=since, kind=kind, java_auto=java_auto)
            else:  # (no crash report is this start's, and Minecraft said nothing)
                problem = explain([refused], self.m.server_dir, self.m.lock.mods, kind=kind, java_auto=java_auto)
                if problem:
                    problem["evidence"] = ""
        except Exception:
            log.exception("couldn't work out what went wrong")
            return None
        self.problem = problem
        return problem

    def _stay_off(self) -> None:
        """The server was stopped by someone: nothing starts it again by itself."""
        self._stopped = self.proc
        self.want_running = self.gave_up = False
        self.keep_on = None  # (a start outside the hours lasts until it's stopped, at most)
        self._hours_stop_owed = None

    @staticmethod
    def _asked_after(proc) -> None:
        """A start or a restart is asked for: a "stop" used on ``proc`` before that is over. What was asked for last counts."""
        if proc is not None and proc.typed_stop.by is not None:
            proc.stopping = True  # (it isn't a crash)
            proc.typed_stop = TypedStop()

    def _stopped_by_command(self, proc) -> bool:
        """Whether ``proc`` ended because "stop" was typed in its console, or used by an operator in the game: the
        server stays off then, as after the Stop button (#626)."""
        if proc is None or proc.running or not proc.told_to_stop:
            return False
        by = proc.typed_stop.by
        proc.stopping = True  # handled: it isn't a crash
        self._stay_off()
        self._ended()
        self.activity.all_left()
        log.info("server stopped: stop was typed in its console" if not by else
                 "server stopped over RCON: another program sent it stop" if by == "Rcon" else
                 f"server stopped: {by} used /stop in the game")
        sch = self.m.config.schedule
        if not self.web_enabled and not (sch.hours_on and sch.hours):
            log.info("nothing left to run: closing")  # (no control panel to start it from, and no hours that would)
            self.stop_requested.set()
        return True

    def stays_off(self, proc) -> bool:
        """For everything that stops a server and starts it again (a restart, an update): whether "stop" was used on
        ``proc`` before that, in its console or in the game. The server is off then. Asked once ``proc`` has ended: a
        big world takes its time to be saved, and it's still running meanwhile (#626)."""
        if proc is None or proc.running or proc.typed_stop.by is None:
            return False
        self.stop_server()  # (an update has started it again, with what it put in)
        proc.stopping = False
        return self._stopped_by_command(proc)

    def _start_again(self, proc) -> str:
        self.stop_server()
        return "stopped" if self.stays_off(proc) else self.start_server()

    def stop_server(self) -> str:
        gave_up = self.gave_up
        self._stay_off()
        if not self.proc or not self.proc.running:
            if self.left_running():
                self._hours_was_on = True  # (stopped by hand: its hours don't start it again, as after any Stop)
                return self.end_left_running()
            return "the server stays off, also after an update" if gave_up else "already stopped"
        self.proc.stop(self.m.config.server.stop_timeout)
        self._ended()
        self.activity.all_left()
        log.info("server stopped")
        return "stopped"

    def restart_server(self, warn: bool = False) -> str:
        """``warn``: with players on, they're told in game and given a minute first (#205). Stop pressed
        meanwhile stops the server instead; Craft Conductor closing meanwhile stops it as it closes."""
        proc = self.proc
        if proc is not None and proc.typed_stop.by is not None:
            self._asked_after(proc)  # (it was stopping when Restart was pressed)
            return self._start_again(proc)
        if warn and self.proc and self.proc.running and self.players:
            self.proc.say(f"Server restarting in {RESTART_WARNING} seconds")
            self.restart_warning = called_off = threading.Event()
            if self.job:
                self.job["can_stop"] = True  # (the page keeps Stop pressable)
            try:
                end = time.monotonic() + RESTART_WARNING
                while not (called_off.is_set() or self.stop_requested.is_set()) and proc.running and time.monotonic() < end:
                    called_off.wait(min(1.0, end - time.monotonic()))
            finally:
                self.restart_warning = None
                if self.job:
                    self.job.pop("can_stop", None)
            if self.stop_requested.is_set():
                return "not restarted: Craft Conductor is closing"
            if called_off.is_set():
                return self.stop_server()
            if self.proc and self.proc.running:
                self.proc.say("Restarting now!")
        return self._start_again(proc)

    def call_off_restart(self) -> bool:
        """Stop pressed while a restart warns players: it stops instead of restarting (True)."""
        waiting = self.restart_warning
        if waiting is None:
            return False
        waiting.set()
        return True

    def backup_now(self, label: str = "manual") -> str:
        """A backup of the server folder, taken safely while it runs (saving paused), then pruned
        and copied to the backup copy folder if one is set."""
        from . import backup, lastbackup
        self._check_left_running()  # (its saving can't be paused: the copy could catch the world half-written)
        cfg = self.m.config
        proc = self.proc if self.proc is not None and self.proc.running else None
        looked = lastbackup.looks(self.m) if proc is None else None  # (one that runs has saved more by the next)
        try:
            if proc:
                proc.pause_saving()
            left_out: list[str] = []
            path = backup.create(self.m.server_dir, cfg.backups.dir, label, cfg.backups.exclude, cfg.backups.include, left_out)
            from . import snapshots
            snapshots.record(path, self.m, cfg.backups.include)
        finally:
            if proc:
                proc.resume_saving()
        backup.prune(cfg.backups.dir, cfg.backups.keep)
        # Read it back (it's still in the computer's cache, so this is quick): a backup that
        # can't be restored is worse than none, and it's better to know now.
        from . import areas
        from .properties import read_properties
        level = read_properties(self.m.server_dir / "server.properties").get("level-name") or "world"
        checked = areas.check(cfg.backups.dir, path.name, level)
        if not checked["ok"]:
            log.error("the new backup %s doesn't look right: %s", path.name, checked["detail"])
            self.m.notifier.send(f"The backup {path.name} doesn't look right: {checked['detail']}")
        not_copied: list[str] = []
        copied = backup.send_copies(path, cfg.backups, cfg.root, not_copied)
        if not_copied and not getattr(self, "_copy_told", False):
            # (nobody sees a scheduled backup's own message; told once, until one is copied again)
            self.m.notifier.send(f"The backup {path.name} couldn't be copied to its second folder: {not_copied[0]}")
        self._copy_told = bool(not_copied)
        lastbackup.note(self.m, path, looked if checked["ok"] and not left_out else None, copied=not not_copied)
        return f"created {path.name}" + (" (checked)" if checked["ok"] else " (but it doesn't look right: " + checked["detail"] + ")") + \
            (f" (copied to {copied.parent})" if copied else
             f"\ncouldn't be copied to its second folder: {not_copied[0]}" if not_copied else "") + \
            (f"\nleft out (couldn't be read): {', '.join(left_out)}" if left_out else "")

    def scheduled_backup(self) -> str:
        """The backup by the clock, unless the server is off and still as the last one has it (#797)."""
        from . import lastbackup
        if self.proc is None or not self.proc.running:
            if name := lastbackup.same(self.m):
                said = f"scheduled backup skipped: the server is off, and nothing has changed since {name}"
                if self._skip_said != name:  # (once, not every hour)
                    self._skip_said = name
                    log.info("%s", said)
                hub = getattr(self, "hub", None)
                self._copy_told = not lastbackup.copy_again(self.m, name, hub.cloud if hub is not None else None)
                return said
        return self.backup_now("scheduled")

    # --------------------------------------------------- playit.gg tunnel
    TUNNEL_FRESH = 60  # seconds a check is reused for (however many pages ask)

    def tunnel_check(self, force: bool = False) -> dict | None:
        from . import tunnel
        from .properties import read_properties
        address = self.m.config.tunnel_address
        if not address:
            self.tunnel_status = None
            return None
        old = self.tunnel_status
        if old and not force and time.time() - old["checked"] < self.TUNNEL_FRESH and old.get("address") == address:
            return old
        motd = read_properties(self.m.server_dir / "server.properties").get("motd", "")
        new = {**tunnel.check(address, motd, self.state in ("running", STILL_RUNNING)), "address": address}
        if old and old.get("address") == address and old["status"] != new["status"]:
            if new["status"] in ("down", "wrong") and old["status"] == "ok":
                log.warning("playit.gg tunnel stopped working: %s", new["words"])
                self.m.notifier.send(f"playit.gg tunnel stopped working ({address}). {new['words']}")
            elif new["status"] == "ok" and old["status"] in ("down", "wrong"):
                log.info("playit.gg tunnel works again")
                self.m.notifier.send(f"playit.gg tunnel works again ({address}).")
        self.tunnel_status = new
        return new

    # -------------------------------------------------------- schedules
    def _run_schedules(self, idle: bool = True) -> None:
        """Scheduled restarts and backups (craft-conductor.toml [schedule], set on the Settings page).

        Looked at on every turn of the loop, busy or not: a time that comes while another job runs
        (an update, a long backup) is kept and done as soon as that's finished, never skipped. With a
        backup and a restart due together, the backup is made first, then the server restarts."""
        import datetime as dt
        from . import schedule
        now = dt.datetime.now()
        last, self._sched_last = self._sched_last, now
        sch = self.m.config.schedule
        try:
            if schedule.due(sch.backup, last, now):
                self._backup_owed = True
                if self.left_running():
                    log.warning("the scheduled backup waits: its Minecraft is still running from before")
            if schedule.due(sch.restart, last, now) and self._restart_owed is None:
                self._restart_owed = now.timestamp()
        except schedule.CronError as e:  # (checked when saved; a hand-edited file could still be wrong)
            log.warning("schedule: %s", e)
            return
        self._run_hours(now, idle)
        if not idle:
            return
        if self._backup_owed and not self.left_running():
            self._backup_owed = not self.submit("scheduled backup", self.scheduled_backup)
            return  # (a restart due too comes once the backup is made)
        if self._restart_owed is None:
            return
        due_at, self._restart_owed = self._restart_owed, None
        if not (self.want_running and self.proc is not None and self.proc.running):
            return  # nothing to restart
        if self.started_at is not None and self.started_at >= due_at:
            return  # it has restarted since (an update did)
        if sch.restart_when_empty and self.players:
            log.info("scheduled restart skipped: %d player(s) online", len(self.players))
            return

        def scheduled_restart():
            proc = self.proc
            self.m.countdown(proc, "Scheduled restart")
            return self._start_again(proc)
        if not self.submit("scheduled restart", scheduled_restart):
            self._restart_owed = due_at  # (something else started just now: next time)

    def _run_hours(self, now, idle: bool) -> None:
        """Start the server when its hours begin (or when Craft Conductor opens during them), and stop it
        when they end: after waiting for players to leave, if asked (at most ``wait_minutes``), a backup
        if asked, and the in-game countdown. A start outside the hours (``keep_on``) holds the stop off."""
        from . import schedule
        sch = self.m.config.schedule
        if not (sch.hours_on and sch.hours) or self.setup_pending:
            self._hours_was_on, self._hours_stop_owed = None, None
            return
        on = schedule.hours_on_at(sch.hours, now)
        was, self._hours_was_on = self._hours_was_on, on
        running = self.proc is not None and self.proc.running
        # (a job runs one that's off, to try it: an update, which stops it again)
        tried = running and not idle and not self.want_running and self.proc is not self._stopped and self.proc.typed_stop.by is None
        stamp = now.timestamp()
        if on:
            self._hours_stop_owed = None
            if was is not True:  # the hours begin (an hour or two asked for gives way; "until I stop it" doesn't)
                if isinstance(self.keep_on, float):
                    self.keep_on = None
                if self.left_running():
                    self._hours_was_on = was  # (started once its Minecraft from before has ended)
                elif not running or tried:
                    if not idle or not self.submit("scheduled start", self.start_server):
                        self._hours_was_on = was  # (busy: started as soon as the job is done)
                    else:
                        log.info("server hours: starting the server")
            return
        kept = self.keep_on == "stop" or (isinstance(self.keep_on, float) and self.keep_on > stamp)
        over = was is True and not kept
        if isinstance(self.keep_on, float) and not kept:  # the hour or two asked for is over
            self.keep_on, over = None, True
        if over:
            self.gave_up = False  # (one that wouldn't run stays off too: an update doesn't start it now)
            if running:
                self._hours_stop_owed = stamp
        if self._hours_stop_owed is None or not idle:
            return
        if not running:
            self._hours_stop_owed = None
            return
        if sch.wait_for_players and self.players and stamp - self._hours_stop_owed < sch.wait_minutes * 60:
            if not self._hours_waiting_said:
                self._hours_waiting_said = True
                log.info("server hours are over: waiting up to %d minutes for the %d player(s) online to leave",
                         sch.wait_minutes, len(self.players))
            return
        self._hours_stop_owed, self._hours_waiting_said = None, False
        self.submit("scheduled stop", self._stop_for_hours)

    def _stop_for_hours(self) -> str:
        sch = self.m.config.schedule
        if not (self.proc and self.proc.running):
            return "already stopped"
        if sch.backup_before_stop:
            self.backup_now("before-scheduled-stop")
        if self.players and self.proc and self.proc.running:
            self.m.countdown(self.proc, "the server's hours are over", stopping=True)
        log.info("server hours: stopping the server")
        return self.stop_server()

    def start_kept_on(self, keep: str | None) -> str:
        """Start pressed (the Schedule's question when outside its hours): kept on for ``"1h"``, ``"2h"``, or
        until Stop is pressed (``"stop"``); otherwise as usual."""
        self.keep_on = {"1h": time.time() + 3600, "2h": time.time() + 7200, "stop": "stop"}.get(keep or "")
        return self.start_server()

    def hours_info(self) -> dict:
        """For the page: whether the hours are used, on now, what changes next, and a start's hold."""
        import datetime as _dt
        from . import schedule
        sch = self.m.config.schedule
        active = bool(sch.hours_on and sch.hours)
        now = _dt.datetime.now()
        nxt = schedule.next_change(sch.hours, now) if active else None
        return {"active": active, "on": active and schedule.hours_on_at(sch.hours, now), "hours": sch.hours if active else [],
                "next": nxt[0].timestamp() if nxt else None, "next_starts": nxt[1] if nxt else None,
                "kept": self.keep_on if isinstance(self.keep_on, (float, str)) else None}

    # -------------------------------------------------------- lifecycle
    def _on_stop_signal(self, *_args) -> None:
        # Never touch a threading lock in a signal handler: Python runs handlers on the main thread,
        # so Event.set() self-deadlocks if the signal lands while Event.wait() holds its lock (#469).
        self._stop_signal = True

    def _wait_stop(self, timeout: float) -> bool:
        if not self._stop_signal:
            self.stop_requested.wait(timeout)
        if self._stop_signal:
            self.stop_requested.set()
        return self.stop_requested.is_set()

    def run(self, web: bool = False) -> int:
        set_current_server(self.server_id)
        state = self.m.config.state_dir
        state.mkdir(parents=True, exist_ok=True)
        if (pid := running_pid(self.m)) and pid != os.getpid():
            log.error("Craft Conductor is already running (pid %s)", pid)
            return 1
        note_pid(pid_path(self.m))
        stop_request_path(self.m).unlink(missing_ok=True)
        handler = _EventHandler(self.events, self.server_id)
        craft_conductor_log = logging.getLogger("craft_conductor")
        craft_conductor_log.addHandler(handler)
        if craft_conductor_log.getEffectiveLevel() > logging.INFO:
            craft_conductor_log.setLevel(logging.INFO)  # the activity feed needs INFO records
        if threading.current_thread() is threading.main_thread():
            for sig in (signal.SIGTERM, signal.SIGINT):
                signal.signal(sig, self._on_stop_signal)
            register_dump_signal()
        ui = None
        try:
            if web:
                from .hub import Hub
                from .web import WebUI
                ui = WebUI(Hub.single(self))
                ui.start()
                self.ui = ui
                self.web_enabled = True
                if self.open_browser:
                    from .opener import open_url
                    threading.Timer(1.0, open_url, args=(ui.url,)).start()
            if not self.hub_managed:
                self._settle_update()
            try:  # (a restore, world swap or update Craft Conductor was closed in the middle of: said now, not at the next start)
                left = self.left_running()
                if left:
                    log.warning("its Minecraft is still running from before (process %d): Craft Conductor was closed before it "
                                "could stop it. Stop it first: it saves the world, and then the server can start again", left.pid)
                elif self.job is None:  # (a new server's setup may run already: it isn't one that was cut off)
                    self.m.recover()
            except Exception as e:
                log.warning("couldn't finish what was interrupted when Craft Conductor closed: %s", e)
            code = self._loop()
            if not self.hub_managed:
                rollback.closed(state)
            return code
        finally:
            if ui:
                ui.stop()
                ui.hub.stop_throwaway_servers()
            self._close_server()
            self.activity.all_left()
            logging.getLogger("craft_conductor").removeHandler(handler)
            drop_pid(pid_path(self.m))

    def _close_server(self) -> None:
        """Craft Conductor is closing: stop the server, one that's only just starting included, and let nothing start
        any more (a start, a restart or an update under way would leave its Minecraft running: #619)."""
        self.m.no_more_starts()
        if not (self.proc and self.proc.running):
            return
        cut_short = self.job is not None and not self.proc.ready.is_set()
        log.info("stopping server")
        self.proc.stop(self.m.config.server.stop_timeout)
        self._ended()
        if cut_short and self.ops.acquire(timeout=CLOSE_WAIT):  # (an update puts the files back that it was trying)
            self.ops.release()

    def _boot(self) -> str:
        try:
            return self.start_server()
        except ClosingDown:
            raise
        except Exception as e:
            # (while its Minecraft from before still runs it wasn't tried: that one is ended by someone, and it's off then)
            self.want_running, self.gave_up = False, self.m.lock.installed and not isinstance(e, LeftRunning)
            if not self.web_enabled:
                # Without the web UI there's nobody to fix things interactively.
                self.exit_code = 1
                self.stop_requested.set()
            raise

    def _notice_accepted(self) -> bool:
        """Accepted for this server, or (a server in the control panel's list) in the control panel,
        which keeps it in its own folder: without that, a server made in the control panel never got
        past this point, so it never checked for updates, ran its schedules or restarted after a crash."""
        hub = getattr(self, "hub", None)
        return notice.accepted(self.m.config.root) or (self.hub_managed and hub is not None and notice.accepted(hub.root))

    def _loop(self) -> int:
        if not self.hub_managed:
            self._forward_console()
        self._setup_done()
        if not self._notice_accepted():
            log.info("waiting for the first-run notice to be accepted in the web UI")
            while not self._notice_accepted():
                if self._wait_stop(1) or stop_request_path(self.m).exists():
                    stop_request_path(self.m).unlink(missing_ok=True)
                    return self.exit_code
            log.info("notice accepted")
        if self.setup_pending:
            log.info("waiting for the server to be set up in the web UI")
        elif self.autostart:
            self.submit("start", self._boot)
        # Let the first start finish before the first scheduled update check.
        self.next_check = time.monotonic() + 60
        import datetime as _dt
        self._sched_last = _dt.datetime.now()  # schedules count from now, not from a missed past

        last_error = None
        while not self.stop_requested.is_set():
            if self._stop_signal:
                self.stop_requested.set()
                break
            try:  # (one step going wrong is logged, and the next tick tries again: never the server left without a manager)
                if stop_request_path(self.m).exists():
                    self._take_stop_request()
                    log.info("stop requested")
                    self.stop_requested.set()
                    break
                idle = not self.ops.locked()
                if (idle and self.want_running and self.proc is not None and not self.proc.running
                        and not self.proc.stopping and not self._stopped_by_command(self.proc)):
                    self._handle_crash()
                req = request_path(self.m)
                requested = req.exists()
                if idle:
                    self._setup_done()
                if self.setup_pending:  # nothing to check or restart until the server exists
                    self._wait_stop(self.tick)
                    continue
                if idle and (requested or time.monotonic() >= self.next_check):
                    target = (req.read_text().strip() or None) if requested else None
                    req.unlink(missing_ok=True)
                    packfiles.note_soon(self.m)  # (a minute after the server is opened, then with each check until it's kept)
                    self.submit("update check", self.check_for_updates, requested, target)
                if idle:
                    self._watch_config()
                    self._watch_lock()
                self._run_schedules(idle)  # (busy too: a time that comes meanwhile waits, it isn't skipped)
                if idle:
                    self._watch_lag()
                sreq = self_update_request_path(self.m)
                if self.hub_managed:  # the hub checks for and installs craft-conductor updates
                    self._wait_stop(self.tick)
                    continue
                if idle and sreq.exists():
                    sreq.unlink(missing_ok=True)
                    self.check_self_update()
                    info = self.updater.release
                    if info and info.get("can_install") and self.updater.begin(info["version"]):
                        self.submit(f"update Craft Conductor to {info['version']}", self.apply_self_update)
                if self.m.config.self_update_check and time.monotonic() >= self.next_self_check:
                    self.next_self_check = time.monotonic() + SELF_CHECK_INTERVAL
                    threading.Thread(target=self.check_self_update, daemon=True, name="self-update-check").start()
            except Exception as e:
                if str(e) != last_error:  # (once, not every tick)
                    log.exception("something went wrong looking after the server; carrying on")
                last_error = str(e)
            self._wait_stop(self.tick)
        return self.exit_code

    def _take_stop_request(self) -> None:
        """A stop asked for from outside (request_stop): with a warning and players on, they're told
        in game and given a minute first (STOP_WARNING; Craft Conductor closing meanwhile cuts it short)."""
        path = stop_request_path(self.m)
        try:
            words = path.read_text(encoding="utf-8").partition("\n")[2]
        except (OSError, UnicodeDecodeError):
            words = ""
        path.unlink(missing_ok=True)
        words = "".join(c for c in words if c.isprintable()).strip()[:120]
        if self.left_running():  # (it can't be told anything first: only to save and stop)
            try:
                self.end_left_running()
            except RuntimeError as e:
                log.error("%s", e)
            return
        if words and self.proc and self.proc.running and self.players:
            self.proc.say(f"Server stopping in 1 minute: {words}")
            self._wait_stop(STOP_WARNING)
            if self.proc and self.proc.running:
                self.proc.say("Stopping now!")

    def _watch_lock(self) -> None:
        """A server installed from outside while it's listed here: `craft-conductor create` into the servers
        folder, picked up before it finished, showed "not installed yet" until a Start (#303). While it isn't
        installed, its lock file is looked at again when it changes (one stat a tick, only then)."""
        if self.m.lock.installed or (self.proc is not None and self.proc.running):
            return
        from . import lock as lockmod
        try:
            stamp = (self.m.config.root / lockmod.LOCK_NAME).stat().st_mtime_ns
        except OSError:
            return
        if stamp == getattr(self, "_lock_stamp", None):
            return
        try:
            newer = lockmod.load(self.m.config.root)
        except ValueError:
            return  # (still being written: looked at again next tick)
        self._lock_stamp = stamp
        if newer.installed:
            self.m.lock = newer
            self.next_check = time.monotonic()  # (what it says about updates was worked out for an empty server)
            log.info("found Minecraft %s installed in %s", newer.minecraft, self.m.config.root)

    def _watch_config(self) -> None:
        """craft-conductor.toml edited by hand while this runs: read it again, so a schedule turned off in
        the file really stops (it used to keep making backups from the settings in memory). A file that can't be
        used yet (half-typed, a mistake) is left alone, and said so once; the settings in memory stay."""
        from . import config as configmod
        from .manager import config_stamp
        stamp = config_stamp(self.m.config)
        if stamp is None or stamp == self.m.config_stamp:
            return
        try:
            self.m.reload_config()
        except Exception as e:
            self.m.config_stamp = stamp  # (said once; looked at again when the file changes again)
            log.warning("craft-conductor.toml was changed, but it can't be used yet (%s): Craft Conductor keeps the "
                        "settings it had", e)
            self.config_problem = (f"its craft-conductor.toml has a problem: {e}. Its earlier settings are used "
                                   "until the file is put right")
            return
        self.config_problem = None
        if configmod.written_here(stamp):
            return
        log.info("craft-conductor.toml was changed by hand: its settings are in use now (memory, port and other "
                 "launch settings apply from the server's next start)")

    def failure_report(self, what: str, error: BaseException | str, console: list[str] | None = None) -> Path | None:
        """Write what went wrong (the error, recent activity, the server's last output) to a file
        people can read or send to someone helping them; returns its path."""
        import traceback
        folder = self.m.config.state_dir / "logs"
        try:
            folder.mkdir(parents=True, exist_ok=True)
            stamp = time.strftime("%Y%m%d-%H%M%S")
            path = folder / f"{stamp}-{re.sub(r'[^a-z0-9]+', '-', what.lower()).strip('-') or 'failure'}.txt"
            events, _ = self.events.since(0, 200)
            lines = self.proc.tail(200) if console is None and self.proc else (console or [])
            parts = [f"Craft Conductor {__version__}: {what} failed at {time.strftime('%Y-%m-%d %H:%M:%S')}",
                     f"Server folder: {self.m.server_dir}", "", "Error:", str(error)]
            if isinstance(error, BaseException):
                parts += ["", "Where it happened:", "".join(traceback.format_exception(error)).rstrip()]
            parts += ["", "Recent Craft Conductor activity:"] + [f"  {time.strftime('%H:%M:%S', time.localtime(e['time']))} "
                                                     f"{e.get('level', '')}: {e.get('message', '')}" for e in events]
            if lines:
                parts += ["", "The server's last output:"] + [f"  {x}" for x in lines]
            server_log = self.m.server_dir / "logs" / "latest.log"
            crashes = self.m.server_dir / "crash-reports"
            parts += ["", f"Minecraft's own log: {server_log}" + ("" if server_log.exists() else " (not written yet)")]
            if crashes.is_dir():
                parts.append(f"Minecraft's crash reports: {crashes}")
            path.write_text("\n".join(parts) + "\n", encoding="utf-8")
            for old in sorted(folder.glob("*.txt"))[:-20]:  # keep the last 20
                old.unlink(missing_ok=True)
            return path
        except OSError as e:
            log.warning("couldn't write a failure report: %s", e)
            return None

    def _handle_crash(self) -> None:
        self.crashed_at = time.time()
        self._ended()
        self.activity.all_left(self.crashed_at)
        now = time.monotonic()
        self.crashes.append(now)
        while self.crashes and now - self.crashes[0] > CRASH_WINDOW:
            self.crashes.popleft()
        since = self.proc.reports_since  # (an earlier crash's report says nothing about this one)
        problem = self._explain(self.proc.tail(400), "crash", since=since)
        tail = "\n".join(self.proc.tail(15))
        if problem:  # what the Dashboard says, where people look (never a mod that it doesn't blame, #624)
            log.error("%s", problem["title"])
            tail = f"{self._why_it_crashed(problem)}\n{tail}"
        report = self.failure_report("server crash", f"the server stopped unexpectedly ({exit_words(self.proc.returncode)})"
                                     + (f"\n{problem['title']}\n{problem['evidence']}" if problem else ""))
        where = f"The details are in {report} (and Minecraft's own log, {self.m.server_dir / 'logs' / 'latest.log'})"
        log.error("%s", where)
        tail = f"{tail}\n{where}"
        self.proc.stopping = True  # handled; don't count this exit twice
        if not self.m.config.restart_on_crash or len(self.crashes) > MAX_CRASHES:
            self.m.notifier.send(f"Server stopped unexpectedly ({exit_words(self.proc.returncode)}); not restarting.\n{tail}")
            self.want_running, self.gave_up = False, self.m.config.restart_on_crash  # (set not to restart: it stays off)
            if not self.web_enabled:
                self.exit_code = 1
                self.stop_requested.set()
            return
        self.m.notifier.send(f"Server crashed ({exit_words(self.proc.returncode)}); restarting.\n{tail}")
        delay = min(60, 5 * len(self.crashes))

        def restart():
            self.stop_requested.wait(delay)
            if self.stop_requested.is_set() or not self.want_running:
                return "cancelled"
            try:
                return self.start_server(after_crash=True)
            except Exception:
                if self.proc:
                    self.proc.stopping = False  # let crash handling try again
                raise
        self.submit("restart after crash", restart)

    @staticmethod
    def _why_it_crashed(problem: dict) -> str:
        """What a phone and Discord are told of what the Dashboard says went wrong. For a mod that may be players' only, it
        asks what to do."""
        if problem["cause"] != "players-only":
            return f"What went wrong: {problem['title']}"
        return (f"{problem['actions'][0]['name']} stopped the server. Nothing has been changed: the Dashboard explains why, "
                "and has buttons to choose what to do.")

    def _forward_console(self) -> None:
        """Pass lines typed into this terminal through to the server console."""
        if not sys.stdin or not sys.stdin.isatty():
            return

        def pump():
            for line in sys.stdin:
                if self.proc and self.proc.running and line.strip():
                    self.proc.send(line.rstrip("\n"))
        threading.Thread(target=pump, daemon=True, name="console").start()

    # ---------------------------------------------------------- updates
    def check_only(self, target: str | None = None) -> str:
        decision, changes = self.m.check(target, retry_failed=True)
        self.last_check = decision_to_dict(self.m, decision, changes)
        from . import reminders
        reminders.remind(self.m, self.last_check.get("lagging"))
        if self.last_check["up_to_date"]:
            lag = self.last_check.get("lagging")
            if lag:
                return (f"up to date on Minecraft {self.m.lock.minecraft}; {lag['version']} waits for "
                        f"{len(lag['mods'])} mod(s) to support it")
            return f"up to date (Minecraft {self.m.lock.minecraft})"
        if decision.plan:
            return f"update available: Minecraft {decision.plan.minecraft}"
        return "no installable combination found"

    def check_for_updates(self, force: bool = False, target: str | None = None,
                          allow_stopped: bool = False, only_new: bool = False, asked: bool = True) -> str:
        """``only_new``: install the mods that aren't there yet, take off the ones that were removed or moved to players'
        mods (not one that the server didn't start without: Add isn't to fail over that one), and leave the rest as it is
        (automatic updates off). Not ``asked`` for (nothing was added): only take off, and what failed before isn't tried
        again."""
        cfg = self.m.config.updates
        self.next_check = time.monotonic() + cfg.check_interval
        try:
            decision, changes = self.m.check(target, retry_failed=force)
        except Exception as e:
            if force:  # (somebody waits for it: a job that failed. By itself it's looked at again later, #790)
                raise
            log.warning("update check failed: %s", e)
            return f"update check failed: {e}"
        self.last_check = decision_to_dict(self.m, decision, changes)
        from . import reminders
        reminders.remind(self.m, self.last_check.get("lagging"))
        for plan in decision.blocked:
            if plan.minecraft == decision.latest != self.m.lock.minecraft and plan.fingerprint not in self.announced:
                self.announced.add(plan.fingerprint)
                if any(b.key == "craft-conductor:failed" for b in plan.blockers):
                    continue  # already reported when it failed
                waiting = ", ".join(b.name for b in plan.blockers) or f"{plan.loader} loader"
                self.m.notifier.send(f"Minecraft {plan.minecraft} is out; waiting on: {waiting}")
        if not decision.plan or not changes or changes.empty:
            return "up to date" if decision.plan else "no installable combination found"
        if only_new:
            off = self.m.unlisted_mods(self.m.lock.needed)
            decision.plan = decision.plan.only_new(self.m.lock, [m.key for m in off], add=asked)
            changes = decision.plan.changes(self.m.lock)
            if changes.empty:
                return "up to date"
            if not asked and decision.plan.fingerprint in self.m.lock.failed_plans:
                log.info("the server didn't start without the mods that were taken off, so they stay for now")
                return "up to date"
        if decision.plan.fingerprint in self.m.put_off and not (force or allow_stopped):
            return "up to date"  # (taking the removed mods off waits for the next start, #675)
        if self.left_running():
            if force:
                raise LeftRunning()
            return "update available: it waits until its Minecraft from before has stopped"
        summary = "\n".join(changes.summary())
        running = bool(self.proc and self.proc.running)
        if not (force or allow_stopped or self.autostart or running):
            # A server you start by hand isn't booted just to update it; it updates when you start it.
            return "update available (applies the next time the server starts)"
        if not (cfg.auto_upgrade or force or only_new):
            if decision.plan.fingerprint not in self.announced:
                self.announced.add(decision.plan.fingerprint)
                self.m.notifier.send(f"Update available (run `craft-conductor update` to apply):\n{summary}")
            return "update available (automatic upgrades are off)"
        missing = self.m.missing_manual(decision.plan)
        if missing:
            key = "manual:" + decision.plan.fingerprint
            if key not in self.announced:
                self.announced.add(key)
                self.m.notifier.send(str(ManualDownloadRequired(missing, self.m.config.manual_dir)))
            return f"waiting for {len(missing)} manual download(s)"
        if cfg.wait_for_empty and self.proc and self.proc.running and not force:
            online = self.proc.players_online()
            if online:
                log.info("update ready but %s player(s) online; waiting", online)
                self.next_check = time.monotonic() + EMPTY_RETRY
                return f"waiting for {online} player(s) to leave"
        if self.rehearsal is not None and self.rehearsal.state == "running" and not force:
            return "waiting for the update test to finish"
        if cfg.rehearse and not force and changes.minecraft:
            why = self._rehearsal_gate(decision.plan)
            if why:
                return why
        was_running, before = bool(self.proc and self.proc.running), self.proc
        told = before is not None and before.told_to_stop  # (off already too: the update goes in, and it stays off, #626)
        # (one that gave up isn't started over an ordinary update, unless that was asked for: nothing says that it's better now)
        restart = (was_running or self.want_running or self.gave_up and (force or self.m.off_in(decision.plan))) and not told
        first = None if was_running else self._take_off(self.m.without_broken())  # (an update would fail over it too)
        result = self.m.apply(decision.plan, server=before, restart=restart)
        if first and result.ok and result.message == "already up to date":
            result = first
        self._stays = f"\n{still_there(result.stays)}" if result.stays else self._stays
        if result.ok:
            log.info(result.message)  # failures are already logged by the rollback
        self.kept_own = result.text.removeprefix(result.message).strip() if result.ok else ""
        if result.process:
            self.proc = result.process
            if self.proc is not before:  # (this update started it: a refused one gives back what it was given, which may be off)
                self.want_running, self.gave_up = True, False
        elif not result.ok and self.proc and not self.proc.running and self.want_running:
            # Neither the new nor the old version came back up; let crash handling retry.
            self.proc.stopping = False
        if was_running or told:
            self.stays_off(before)
        try:
            self.last_check = decision_to_dict(self.m, *self.m.check())
        except Exception:
            pass
        if result.ok:
            self._forget_gone()
        else:
            raise RuntimeError(result.text) from result.error
        if restart and result.process is None and not allow_stopped and (self.want_running or self.gave_up):
            self.start_server()  # (a mod went for good, which starts nothing: on the way up the start comes next, here it's this, #650)
        return result.text

    def make_manager(self):
        hub = getattr(self, "hub", None)
        if hub is not None:
            return hub.make_manager
        return lambda cfg: Manager(cfg, http=self.m.http, echo=False)

    def find_lag(self, automatic: bool = False):
        """Look for what's making the server lag (see lagfinder.py), in the background."""
        from . import lagfinder
        self.lag = f = lagfinder.LagFinder(self, automatic=automatic)

        def run():
            set_current_server(self.server_id)
            result = f.run() or {}
            if automatic and f.state == "done":
                tps, summary = result.get("tps"), result.get("summary", "")
                # (each part a line of its own: the page translates a message line by line, #549)
                lines = []
                lines.append(f"The server kept falling behind with players on ({tps} TPS)." if tps
                             else "The server kept falling behind with players on.")
                if summary:
                    lines.append(summary)
                lines.append("The details are on the Dashboard, under Performance.")
                self.m.notifier.send("\n".join(lines))
        threading.Thread(target=run, daemon=True, name="lag-finder").start()
        return f

    def _watch_lag(self) -> None:
        """While people play, read the speed every couple of minutes; when it keeps falling
        behind, find out why by itself (at most once an hour)."""
        from . import lagfinder, perf
        now = time.monotonic()
        if (now < self._next_lag_watch or not self.m.config.server.find_lag or not self.players
                or not (self.proc and self.proc.running and self.proc.ready.is_set())):
            return
        self._next_lag_watch = now + lagfinder.WATCH_EVERY
        loader = self.m.lock.loader or self.m.config.server.loader
        minecraft = self.m.lock.minecraft or ""
        if not perf.command_for(loader, minecraft):
            return
        if self.meter is None:
            self.meter = perf.Meter()

        def sample():
            got = self.meter.sample(self.proc, loader, minecraft) or {}
            tps = got.get("tps")
            self._slow = self._slow + 1 if tps is not None and tps < lagfinder.LAGGY_TPS else 0
            busy = (self.lag is not None and self.lag.state == "running") or \
                (self.rehearsal is not None and self.rehearsal.state == "running")
            if self._slow >= lagfinder.WATCH_SAMPLES and not busy and time.monotonic() - self._last_lag_look >= lagfinder.AUTO_GAP:
                self._slow = 0
                self._last_lag_look = time.monotonic()
                log.info("the server keeps falling behind (%s TPS) with players on: looking for why", tps)
                self.find_lag(automatic=True)
        threading.Thread(target=sample, daemon=True, name="lag-watch").start()

    def start_rehearsal(self, target: str | None = None, minutes: int | None = None, fingerprint: str | None = None):
        """Try the update on a copy of the server, in the background (it isn't one of the server's
        jobs: crash restarts and backups carry on meanwhile). When it's done the update check runs
        again, so an automatic update waiting for it goes ahead (or is held back) straight away."""
        from . import rehearsal
        r = rehearsal.Rehearsal(self, self.make_manager(), target=target, minutes=minutes or rehearsal.WATCH_DEFAULT)
        r.for_fingerprint = fingerprint
        self.rehearsal = r

        def run():
            set_current_server(self.server_id)
            r.run()
            self.next_check = 0.0
        threading.Thread(target=run, daemon=True, name=f"rehearsal:{r.id}").start()
        return r

    def _rehearsal_gate(self, plan) -> str | None:
        """Before a new Minecraft goes in by itself: None once it has worked on a copy of the
        server; otherwise why it waits. A rehearsal is started if there's no recent one; one that
        didn't work is reported once and holds the update back until someone looks (Updates page:
        rehearse again, or update anyway)."""
        from . import rehearsal
        if rehearsal.passed(self.m.config, plan.fingerprint):
            return None
        key = "rehearsal:" + plan.fingerprint
        held = f"held back: the update to Minecraft {plan.minecraft} didn't work on a copy of the server"
        if key in self.announced:
            return held
        r = self.rehearsal
        if r is not None and r.for_fingerprint == plan.fingerprint and r.state != "running":
            self.announced.add(key)
            result = r.result or {}
            why = result.get("summary") or result.get("error") or ""
            # (each part a line of its own: the page translates a message line by line, #549)
            lines = []
            lines.append(f"The update to Minecraft {plan.minecraft} was held back: it was tried on a copy of the server first.")
            if why:
                lines.append(why)
            lines.append("See the server's Updates page.")
            self.m.notifier.send("\n".join(lines))
            return held
        log.info("trying the update to Minecraft %s on a copy of the server first", plan.minecraft)
        self.start_rehearsal(plan.minecraft, fingerprint=plan.fingerprint)
        return f"trying the update to Minecraft {plan.minecraft} on a copy of the server first"

    def remove_and_upgrade(self, version: str, mods: list[str]) -> str:
        """The admin's answer to a reminder: drop the mods that haven't caught up, then update. If the update isn't done
        (it failed, or waits for a download by hand), they stay (#703)."""
        lag = (self.last_check or {}).get("lagging")

        def over() -> bool:
            if not self.m.mods_back():
                return False
            c = self.last_check = {**(self.last_check or {}), "lagging": lag}  # (the page offers it again)
            if not c.get("manual"):  # (or else it shows what to download)
                try:
                    self.last_check = decision_to_dict(self.m, *self.m.check())
                except Exception:
                    pass
            return True
        try:
            self.m.go_without(version, mods)
            said = self.check_for_updates(force=True, target=version)
        except Exception:
            over()
            raise
        if over() and (missing := self.last_check.get("manual")):
            return (f"waiting for {len(missing)} manual download(s)\n"
                    "Nothing was removed yet: once the files are in, choose to remove and update again.")
        return said

    # ------------------------------------------------------------ setup
    def wait_for_manual_downloads(self, limit: float = MANUAL_WAIT) -> None:
        """Setup pauses while the person downloads the mods whose authors don't let other apps
        download them (the page's manual downloads panel), and carries on once they're all in:
        dropped on the panel, or copied into the manual-downloads folder."""
        waiting = self.last_check["manual"]
        log.info("waiting for %d mod(s) to be downloaded by hand: %s", len(waiting), ", ".join(m["name"] for m in waiting))
        self._manual_stop = False
        self.waiting_for_manual = True
        deadline = time.monotonic() + limit
        try:
            while True:
                self.refresh_manual()
                left = self.last_check.get("manual") or []
                if not left:
                    break
                if self._manual_stop:
                    raise RuntimeError("setup stopped: it was waiting for mods to be downloaded by hand")
                if time.monotonic() > deadline:
                    raise RuntimeError("setup stopped after waiting too long for these mods to be downloaded by hand: "
                                       + ", ".join(m["name"] for m in left))
                self._manual_arrived.wait(MANUAL_POLL)  # (also looks now and then: files copied in by hand)
                self._manual_arrived.clear()
        finally:
            self.waiting_for_manual = False
        log.info("every mod downloaded by hand is in; carrying on")

    def refresh_manual(self) -> None:
        """Drop the mods that are now in the manual-downloads folder (and match CurseForge's
        checksum) from the ones waiting."""
        c = self.last_check
        if not c or not c.get("manual"):
            return
        folder = self.m.config.manual_dir
        def have(x: dict) -> bool:
            path = folder / x["filename"]
            try:
                st = path.stat()
            except OSError:
                return False
            seen = (st.st_mtime_ns, st.st_size)
            if not x.get("sha1"):
                return path.is_file()
            if self._manual_wrong.get(x["filename"]) == seen:
                return False  # (the same wrong file as last time: not hashed again)
            if sha1_file(path) == str(x["sha1"]).lower():
                return True
            self._manual_wrong[x["filename"]] = seen
            return False
        c["manual"] = [x for x in c["manual"] if not have(x)]

    def manual_arrived(self, stop: bool = False) -> None:
        """A mod downloaded by hand came in (``stop``: the person stopped the wait)."""
        if stop:
            self._manual_stop = True
        self._manual_arrived.set()

    @property
    def setup_pending(self) -> bool:
        return setupmod.is_pending(self.m.config.root)

    #: The steps a new server goes through, as the setup page shows them (job["progress"]).
    SETUP_STEPS = ("pack", "plan", "manual", "java", "mods", "runtime", "boot")

    def _progress(self, step: str, done: int | None = None, total: int | None = None) -> None:
        """Where setting up this server is at, for the page: the step, and how many of its files are in."""
        job = self.job
        if not isinstance(job, dict):
            return
        progress = job.get("progress") or {"steps": []}
        steps = list(progress["steps"])
        if step == "mods" and total == 0:
            steps = [s for s in steps if s != "mods"]  # (no mods to get)
        elif step not in steps:  # (waiting for mods downloaded by hand: only when it happens)
            steps.append(step)
            steps.sort(key=self.SETUP_STEPS.index)
        job["progress"] = {"steps": steps, "step": step, "done": done, "total": total}

    def run_setup(self, spec: "setupmod.SetupSpec") -> str:
        """First-time setup from the web UI: write the config, then install and boot the server."""
        if self.m.lock.installed:
            raise RuntimeError("this server is already set up")
        if isinstance(self.job, dict):
            self.job["progress"] = {"steps": [s for s in self.SETUP_STEPS if s != "manual" and (s != "pack" or spec.modpack_version)]}
        self.m.progress = self._progress
        try:
            return self._run_setup(spec)
        finally:
            self.m.progress = None
            self._setup_done()

    def _setup_done(self) -> None:
        """Once everything is installed the setup is over, also when it was cut off (or something failed) before it
        said so itself: the setup page can't go on from there, the Dashboard can (#623)."""
        if self.setup_pending and self.m.lock.installed:
            setupmod.clear_pending(self.m.config.root)

    def _run_setup(self, spec: "setupmod.SetupSpec") -> str:
        setupmod.configure(self.m.config.root, spec)
        if spec.modpack_version:
            self._progress("pack")
        if spec.modpack_version.startswith("curseforge:"):
            from . import curseforgepack
            log.info("downloading the modpack from CurseForge")
            curseforgepack.apply(self.m.config.root, spec.modpack_version, self.m.http,
                                 self.m.config.curseforge_api_key, exclude=spec.modpack_exclude)
        elif spec.modpack_version:
            from . import modpack
            log.info("downloading the modpack")
            modpack.apply(self.m.config.root, spec.modpack_version, self.m.http, exclude=spec.modpack_exclude)
        self.m.reload_config()
        setupmod.whitelist_as_chosen(self.m.server_dir, spec)  # a modpack's server.properties may turn it on
        # (with a world of one's own only what was picked on the setup page: a modpack's settings weren't made for it)
        worldtools.note_first(self.m.config.state_dir, spec.properties if spec.world_source is not None else
                              read_properties(self.m.server_dir / "server.properties"))
        if spec.owner_name:  # (the person's own name: on the whitelist, so they aren't locked out of their server)
            from .http import HttpError
            from .players import Players, PlayerError
            try:
                log.info("%s", Players(self.m.server_dir, self.m.http).act("whitelist-add", spec.owner_name))
            except (PlayerError, HttpError, OSError, RuntimeError) as e:
                log.warning("couldn't put %s on the whitelist (%s): add yourself on the Players page", spec.owner_name, e)
        if spec.world_source is not None:
            log.info("bringing in your world")
            setupmod.bring_in(self.m.server_dir, spec)
        log.info("setting up a %s server (Minecraft %s, %d mod(s))", self.m.config.server.loader,
                 self.m.config.server.minecraft, len(self.m.config.mods))
        self._progress("plan")
        self.check_only()
        if not self.last_check or not self.last_check.get("target"):
            raise RuntimeError(self._setup_conflict(spec))
        if self.last_check.get("manual"):
            self._progress("manual")
            self.wait_for_manual_downloads()
        if self.autostart:
            self.start_server()
        else:
            # Install (with a test boot) but leave starting it to the person.
            self.check_for_updates(force=True)
            if not self.m.lock.installed:
                raise RuntimeError("the server couldn't be installed; see the activity log")
        setupmod.clear_pending(self.m.config.root)
        packfiles.note_soon(self.m)
        self.next_check = time.monotonic() + self.m.config.updates.check_interval
        if self.autostart:
            return f"your server is ready: Minecraft {self.m.lock.minecraft}"
        return f"your server is ready (Minecraft {self.m.lock.minecraft}); press Start to play"

    def _setup_conflict(self, spec: "setupmod.SetupSpec") -> str:
        """Why a new server can't be made with the choices on the setup page. Its Minecraft version
        and server type stay as chosen: other versions that would work are only suggested."""
        from .planner import LOADER_NAMES
        blocked = (self.last_check or {}).get("blocked", [])[:1]
        if not blocked:
            return "no Minecraft version works with these choices"
        b = blocked[0]
        minecraft, loader = b["minecraft"], LOADER_NAMES.get(spec.loader, spec.loader)
        # The mods you picked, each with the chain down to what's missing (which then needn't be said again).
        reasons = [x["explain"] for x in (b["blockers"] if all(x["dependency"] for x in b["blockers"])
                                          else [x for x in b["blockers"] if not x["dependency"]])]
        if b.get("loader_missing"):
            reasons.insert(0, f"Can't use {loader}: {b['loader_reason']}." if b.get("loader_reason")
                           else f"There's no {loader} build for Minecraft {minecraft} yet.")
        # (a line each: the page translates them line by line, however many reasons there are, #550)
        text = "\n".join([f"Minecraft {minecraft} with {loader} doesn't work with these choices.", *reasons,
                          "Your Minecraft version has not been changed."])
        if spec.modpack_version:  # (a modpack is made for its own Minecraft: no other version is looked for, #411)
            return text
        try:
            others = self.m.planner().alternatives(minecraft)
        except Exception as e:  # (only a suggestion)
            log.debug("couldn't look for other Minecraft versions: %s", e)
            others = []
        if others:
            text += (f"\nThese choices appear to work on Minecraft {', '.join(others)}: to use one, pick it under "
                     "Minecraft version and create the server again, or remove the mods that can't be used.")
        return text

    # ------------------------------------------------------- self-update
    @property
    def self_update(self) -> dict | None:
        """The newer craft-conductor release that was found, if any."""
        return self.updater.release

    @self_update.setter
    def self_update(self, info: dict | None) -> None:
        self.updater.offer(info)

    def check_self_update(self) -> str:
        if self.updater.in_progress:  # (what's being installed isn't offered again)
            return f"Craft Conductor {self.updater.release['version']} is being installed"
        try:
            release = selfupdate.check(self.m.http, channel=self.m.config.self_update_channel)
        except Exception as e:
            log.info("craft-conductor update check failed: %s", e)
            return f"couldn't check for Craft Conductor updates: {e}"
        if release is None:
            self.updater.offer(None)
            return f"Craft Conductor {selfupdate.__version__} is the latest version"
        can, why = selfupdate.install_method(release)
        first = self.updater.offer({**release.to_dict(), "current": selfupdate.__version__, "can_install": can, "reason": why})
        if first:
            self.m.notifier.send(f"Craft Conductor {release.version} is available (you have {selfupdate.__version__}). "
                                 f"Update from the web UI or with `craft-conductor self-update`.")
        return f"Craft Conductor {release.version} is available"

    def _settle_update(self) -> None:
        """Up and running: if this is the copy an update was installing, say so (the guard then lets the
        previous version go); tell whoever listens how the last update ended."""
        try:
            outcome = rollback.settle(self.m.config.state_dir, selfupdate.__version__)
        except Exception:
            log.exception("couldn't settle the last update")
            return
        if outcome:
            self.m.notifier.send(outcome.get("message") or "Craft Conductor was updated.")

    def apply_self_update(self) -> str:
        """Install the accepted update (see Updater.begin), stop the server cleanly, and restart craft-conductor on the new version."""
        u = self.updater
        if not u.in_progress:
            raise RuntimeError("no craft-conductor update is accepted")
        old, new = selfupdate.__version__, (u.release or {}).get("version", "")
        try:
            message = u.run_install(self.m.http, self.m.config.state_dir)
        except Exception as e:
            note = f"The update to Craft Conductor {new} didn't work: {e}"
            rollback.record_failure(self.m.config.state_dir, old, new, note, bool(u.failure and u.failure.get("reverted")))
            self.m.notifier.send(note[:1000])
            raise
        if self.proc and self.proc.running:
            if self.players:
                self.proc.say("Server restarting in 1 minute: updating the server manager")
                self.stop_requested.wait(60)
            self.proc.say("Restarting now!")
        self.m.notifier.send(f"{message}; restarting Craft Conductor")
        self.restart_requested = True
        self.stop_requested.set()  # run() stops the server; cli re-executes craft-conductor
        return message
