"""Running the Minecraft server as a child process."""

from __future__ import annotations

import logging
import queue
import re
import subprocess
import threading
import time
from collections import deque
from pathlib import Path
from typing import Callable

from .desktop import NO_WINDOW, child_env

log = logging.getLogger(__name__)

READY = re.compile(r"\]: Done \([\d.,]+s\)!|^Done \([\d.,]+s\)!")
SAVED = re.compile(r"Saved the (?:game|world)")  # save-all's answer ("world" before Minecraft 1.13)
SAVE_TIMEOUT = 60  # seconds a big world on a slow disk may take to be written out
PLAYERS = re.compile(r"There are (\d+) (?:of a max of|/) ?(\d+) players online")
# Read from the start of the line, so that nothing a player writes ("<Steve> x]: Bob joined the game") can look like it.
# Minecraft 26.x logs these as system chat ("]: System chat: Steve joined the game"). A name with a team's prefix or suffix
# ("[Red] Steve joined the game", or any text) can't be told from chat, "/say" or a mob's name there, so it's taken from what
# Minecraft notes for itself, always with the bare name (#726): "Steve[/192.0.2.1:50000] logged in with entity id 7 at (..."
# just before someone joins, and "Steve lost connection: Disconnected" just before they leave.
#: (a Bedrock player's name, through Floodgate, starts with its prefix: "." unless set otherwise, #212)
_PLAYER = r"((?:[^\sA-Za-z0-9_\[\]<>]{1,3})?[A-Za-z0-9_]{1,16})"
_LOGGED = r"^[^\[\]<>]{0,40}(?:\[[^\[\]]*\] ?)+: "
JOINED = re.compile(_LOGGED + r"(?:System chat: (?=\S+ joined the game$))?" + _PLAYER +
                    r"(?: joined the game$|\[\S[^<>]{0,80}\] logged in with entity id \d+ at \()")
LEFT = re.compile(_LOGGED + r"(?:System chat: (?=\S+ left the game$))?" + _PLAYER + r"(?: left the game$| lost connection: )")
# "stop", typed in the console or used by an operator in the game (#626). Minecraft answers the command, before it says
# "Stopping server", which it says after a crash too. Read from the start of the line, so that nothing a player writes
# ("<Steve> ...") can look like it; a name can have a team's prefix ("[Admin] Steve").
STOP_ANSWER = re.compile(r"(?:\[[^\[\]]*\] ?)+: (?:System chat: )?(?:Stopping the server|"
                         r"\[((?:\[[^\[\]<>]{1,40}\] ?)*[^\[\]<>:]{1,64}): Stopping the server\])")
STOPPING = re.compile(r"(?:\[[^\[\]]*\] ?)+: Stopping server")
STOP_SOON = 60  # seconds a server that was told to stop has to begin (it does at once)
MAX_COMMAND = 32767  # Minecraft's own limit for a command's text
SEND_WAIT = 5  # seconds the server has to take a command from its console (it does at once, unless it hangs)
_CONTROL = re.compile(r"[\x00-\x08\x0b-\x1f\x7f]")  # (tabs are fine; line breaks are refused first)
# Terminal colour codes (ESC [ ... m, 38;2;r;g;b too) that Paper's plugins write even to a program (#132).
_ESCAPES = re.compile(r"\x1b\[[0-9;:?]*[ -/]*[@-~]")
# The console speaks UTF-8 both ways. Minecraft reads its console as UTF-8, but may write it in
# Java's own encoding, which on Windows is the computer's code page (Java 17 and older; Paper's
# console on any Java): these make that UTF-8 too. Checked with real servers on Windows: vanilla
# 1.16.5 (Java 8), 1.20.1 (Java 17) and 26.3 (Java 25), Fabric 1.21.1, Forge 1.20.1, Paper 1.21.1.
# A -D in the server's own JVM arguments comes after these, so it still wins.
CONSOLE_UTF8 = ["-Dfile.encoding=UTF-8", "-Dstdout.encoding=UTF-8", "-Dstderr.encoding=UTF-8",
                "-Dstdin.encoding=UTF-8", "-Dsun.stdout.encoding=UTF-8", "-Dsun.stderr.encoding=UTF-8"]
# Java is told that there's no screen, as on a Linux server. "nogui" isn't enough: when Fabric fails
# before it has read its arguments (a damaged server file, say), it opened a window with the error,
# and the server hung behind it until somebody closed it (#865).
NO_SCREEN = "-Djava.awt.headless=true"


def check_command(command: str) -> None:
    """Refuse console text that isn't exactly one command: a line break would start a second
    command, and other control characters (NUL especially) confuse the server's console."""
    if "\n" in command or "\r" in command:
        raise ValueError("a console command is one line")
    if _CONTROL.search(command):
        raise ValueError("a console command can't contain control characters")
    if len(command) > MAX_COMMAND:
        raise ValueError(f"that command is too long (at most {MAX_COMMAND} characters)")


def exit_words(code: int | None) -> str:
    """An exit code in words people can use: Windows reports -1 as 4294967295."""
    if code is None:
        return "no exit code"
    if code >= 1 << 31:
        code -= 1 << 32
    if code == -1:
        return "it was ended unexpectedly (exit code -1)"
    return f"exit code {code}"


class ConsoleStuck(RuntimeError):
    """The server doesn't read its console any more (it hangs), so a command couldn't be given to it."""

    def __init__(self):
        super().__init__("the server isn't reading its console: it may be frozen")


class _Console:
    """Writes commands to the server's console, one at a time, on a thread of its own. A server that hangs stops
    reading them; once what's waiting fills the pipe, a write waits forever, and Stop waited with it (#574)."""

    def __init__(self, stdin):
        self._stdin = stdin
        self._waiting: queue.SimpleQueue = queue.SimpleQueue()
        self._since: float | None = None  # (when the write going on now began)
        self._closed = False
        threading.Thread(target=self._run, daemon=True, name="server-console").start()

    def write(self, command: str, keep: bool = False) -> None:
        """Returns once the server's pipe has it. ConsoleStuck after SEND_WAIT seconds: the command is dropped
        then, or, with ``keep``, still written if the server reads on."""
        since = self._since
        stuck = since is not None and time.monotonic() - since > SEND_WAIT
        if self._closed:
            raise BrokenPipeError("the server's console is closed")
        if stuck and not keep:
            raise ConsoleStuck()
        item = {"text": command + "\n", "done": threading.Event(), "error": None, "dropped": False}
        self._waiting.put(item)
        if not item["done"].wait(timeout=0 if stuck else SEND_WAIT):
            item["dropped"] = not keep
            raise ConsoleStuck()
        if item["error"] is not None:
            raise item["error"]

    def close(self) -> None:
        self._waiting.put(None)

    def _run(self) -> None:
        while (item := self._waiting.get()) is not None:
            if item["dropped"]:
                continue
            self._since = time.monotonic()
            try:
                self._stdin.write(item["text"])
                self._stdin.flush()
            except Exception as e:  # (it exited: whoever sent it is told)
                item["error"] = e
            self._since = None
            item["done"].set()
        self._closed = True
        while not self._waiting.empty():
            if (item := self._waiting.get()) is not None:
                item["error"] = BrokenPipeError("the server's console is closed")
                item["done"].set()


class TypedStop:
    """Whether the server ended because someone used Minecraft's own ``stop``, and who. How it ended doesn't tell: a
    Minecraft that couldn't start ends with 0 too."""

    def __init__(self):
        self._at: float | None = None  # when it was told to
        self._by = ""
        self._going = False            # it said it's stopping, right after

    def typed(self, command: str) -> None:
        if command.strip().removeprefix("/").removeprefix("minecraft:") == "stop":
            self._told("")

    def heard(self, line: str) -> None:
        if "Stopping " not in line:
            return
        if m := STOP_ANSWER.fullmatch(line):
            self._told(m.group(1) or "")
        elif self._soon() and STOPPING.fullmatch(line):
            self._going = True

    def ends(self) -> None:
        """It has ended, or Craft Conductor stops it now, to start it again: a stop from just before that counts, however
        long it takes to save the world, and however much later it's asked."""
        self._going = self._going or self._soon()

    def _told(self, by: str) -> None:
        self._at, self._by, self._going = time.monotonic(), by, False

    def _soon(self) -> bool:
        return self._at is not None and time.monotonic() - self._at <= STOP_SOON

    @property
    def by(self) -> str | None:
        """Who stopped the server that has ended: a player's name, "Rcon", or "" for its console. None when nobody did
        (one that was told to and went on running, and ended later, neither)."""
        return self._by if self._going or self._soon() else None


class ServerProcess:
    def __init__(self, argv: list[str], cwd: Path, echo: bool = True,
                 on_line: Callable[[str], None] | None = None, cpu_cores: int = 0, priority: str = "normal"):
        self.argv = argv
        self.cpu_cores, self.priority = cpu_cores, priority  # (limits.py)
        self.cwd = cwd
        self.echo = echo
        self.on_line = on_line
        self.proc: subprocess.Popen | None = None
        self.lines: deque[str] = deque(maxlen=500)
        self.line_count = 0
        self.ready = threading.Event()
        self._line_cond = threading.Condition()
        self._console: _Console | None = None  # (made with the first command)
        self._console_lock = threading.Lock()
        self._console_over = False
        self._reader: threading.Thread | None = None
        self.stopping = False
        self.typed_stop = TypedStop()
        self.reports_since = float("inf")  # (diagnose.last_report before it started: Manager.start_server)

    @property
    def running(self) -> bool:
        return self.proc is not None and self.proc.poll() is None

    @property
    def returncode(self) -> int | None:
        return None if self.proc is None else self.proc.poll()

    def start(self) -> None:
        if self.running:
            raise RuntimeError("server is already running")
        log.info("starting server: %s", " ".join(self.argv))
        self.ready.clear()
        self.stopping = False
        self.typed_stop = TypedStop()
        with self._line_cond:
            self.lines.clear()
        from . import limits
        extra = limits.popen_options(self.cpu_cores, self.priority)
        options = {**NO_WINDOW, **extra}
        if "creationflags" in extra and "creationflags" in NO_WINDOW:  # (Windows: no window, and the priority)
            options["creationflags"] = NO_WINDOW["creationflags"] | extra["creationflags"]
        self.proc = subprocess.Popen(
            self.argv, cwd=self.cwd, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT, text=True, bufsize=1, encoding="utf-8", errors="replace", env=child_env(),
            **options)
        with self._console_lock:
            self._console, self._console_over = None, False
        if self.cpu_cores or self.priority != "normal":
            limits.after_start(self.proc.pid, self.cpu_cores)
            log.info("limits: %s, %s priority", f"{self.cpu_cores} CPU core(s)" if self.cpu_cores else "all CPU cores", self.priority)
        self._reader = threading.Thread(target=self._read, daemon=True, name="server-output")
        self._reader.start()

    def _read(self) -> None:
        proc = self.proc
        assert proc and proc.stdout
        for raw in proc.stdout:
            line = raw.rstrip("\r\n")
            if self.echo:
                print(line, flush=True)  # (a terminal shows the colours)
            if "\x1b" in line:
                line = _ESCAPES.sub("", line)
            with self._line_cond:
                self.lines.append(line)
                self.line_count += 1
                self._line_cond.notify_all()
            if READY.search(line):
                self.ready.set()
            if not self.stopping:
                self.typed_stop.heard(line)
            if self.on_line:
                try:
                    self.on_line(line)
                except Exception:  # never let a callback kill the reader
                    log.exception("output callback failed")
        with self._console_lock:
            if self.proc is proc:  # (not the console of one started since)
                self.typed_stop.ends()
                self._console_over = True
                if self._console:
                    self._console.close()
        with self._line_cond:
            self._line_cond.notify_all()

    def wait_ready(self, timeout: float) -> bool:
        """Wait until the server logs ``Done (...)!``. False on timeout or if it exits."""
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            if self.ready.wait(timeout=1):
                return True
            if not self.running:
                return False
        return False

    def ended_by_itself(self) -> bool:
        """It ended, and nobody told it to: neither Craft Conductor, nor "stop" in its console or the game, nor another
        program (a signal, on Linux and macOS); and all it said has been read. False when that isn't sure."""
        if not self.proc or self.running or self.stopping:
            return False
        if self._reader:
            self._reader.join(timeout=5)
        return self._all_read() and self.typed_stop.by is None and (self.returncode or 0) >= 0

    @property
    def told_to_stop(self) -> bool:
        """"stop" was used on it, in its console or in the game, and nobody has seen to that yet (Daemon.stays_off)."""
        if not self.running and self._reader:
            self._reader.join(timeout=5)  # (all it said has to be read first)
        return not self.stopping and self.typed_stop.by is not None

    def send(self, command: str, keep: bool = False, own: bool = False) -> None:
        """Type a command into the server's console. ConsoleStuck when the server doesn't take it (see _Console).
        ``own``: Craft Conductor's own "stop", not one that was typed."""
        if not self.running or not self.proc or not self.proc.stdin:
            raise RuntimeError("server is not running")
        check_command(command)
        with self._console_lock:
            if self._console_over:
                raise RuntimeError("server is not running")
            if self._console is None:
                self._console = _Console(self.proc.stdin)
            console = self._console
        if not own:
            self.typed_stop.typed(command)
            if self.stopping:  # (typed while a restart or an update has the world saved: #626)
                self.typed_stop.ends()
        console.write(command, keep)

    def say(self, message: str) -> None:
        """Tell everyone on the server. Messages are often built from names Craft Conductor didn't
        choose (mods, versions, reasons): line breaks and control characters become spaces."""
        if self.running:
            try:
                self.send("say " + " ".join(re.sub(r"[\x00-\x1f\x7f]", " ", message).split())[:1000])
            except ConsoleStuck as e:  # (a warning before a stop mustn't keep a frozen server from being stopped)
                log.warning("couldn't tell the players: %s", e)
            except (RuntimeError, OSError):  # (it ended just now, by "stop": what warned of a restart or an update goes on)
                pass

    def players_online(self, timeout: float = 5) -> int | None:
        """Ask the server how many players are online (None if it doesn't answer)."""
        def parse(lines):
            for line in lines:
                if m := PLAYERS.search(line):
                    return int(m.group(1))
            return None
        return self.ask("list", parse, timeout=timeout)

    def ask(self, command: str, parse, timeout: float = 5):
        """Send a console command and return ``parse(lines)`` for the lines it printed, as soon
        as that isn't None (None if the server doesn't answer in time, or exits first)."""
        if not self.running:
            return None
        with self._line_cond:
            start = self.line_count
        # Sent without holding the lines: a server that has stopped reading its console would keep
        # the reader, the console page and every other question waiting on this one.
        try:
            self.send(command)
        except (RuntimeError, OSError):  # (it exited meanwhile)
            return None
        deadline = time.monotonic() + timeout
        with self._line_cond:
            while True:
                new = min(self.line_count - start, len(self.lines))
                if new:
                    result = parse(list(self.lines)[len(self.lines) - new:])
                    if result is not None:
                        return result
                left = deadline - time.monotonic()
                if left <= 0 or self._all_read():
                    return None
                self._line_cond.wait(timeout=min(0.5, left))

    def _all_read(self) -> bool:
        """The server has exited and everything it wrote is in ``lines``: no answer can come now."""
        return not self.running and not (self._reader and self._reader.is_alive())

    def save_all(self, timeout: float | None = None) -> bool:
        """Have the server write the whole world to disk (``save-all flush``) and wait until it says
        it has (at most ``timeout`` seconds, SAVE_TIMEOUT by default). False if it didn't say so in time."""
        return bool(self.ask("save-all flush", lambda lines: True if any(SAVED.search(x) for x in lines) else None,
                             timeout=SAVE_TIMEOUT if timeout is None else timeout))

    def pause_saving(self) -> bool:
        """Before a running server's files are copied (a backup, an export, a copy to try something
        on): saving off, so nothing changes them meanwhile, and the whole world written out first,
        waiting for the server to say it's done (a fixed pause could be too short for a big world on
        a slow disk). If it doesn't say so in time the copy still goes ahead, with a warning."""
        try:
            self.send("save-off")
            saved = self.save_all()
        except ConsoleStuck:  # (its files can still be copied)
            saved = False
        if not saved:
            log.warning("the server didn't say it had saved the world within %d seconds; copying its files anyway",
                        SAVE_TIMEOUT)
        return saved

    def resume_saving(self) -> None:
        """Saving on again, after pause_saving (if the server is still running)."""
        if self.running:
            try:
                self.send("save-on", keep=True)
            except ConsoleStuck as e:
                log.warning("saving isn't back on yet: %s", e)

    def stop(self, timeout: float = 120) -> int | None:
        """Stop gracefully with ``stop``; terminate, then kill, if it hangs."""
        if not self.proc:
            return None
        if not self.stopping:
            self.typed_stop.ends()
        self.stopping = True
        if self.running:
            starting = not self.ready.is_set()
            try:
                self.send("stop", keep=True, own=True)
            except (RuntimeError, BrokenPipeError, OSError):
                pass
            deadline = time.monotonic() + timeout
            if starting:
                # Minecraft can't take a command until it's up: a stop sent while it starts is answered "An
                # unexpected error occurred", and it came up and ran on until it was forced to stop (#293).
                # Sent again as soon as it's up (one that never says "Done" may still take the first).
                while self.running and time.monotonic() < deadline:
                    if self.ready.wait(timeout=0.5):
                        if self.running:
                            log.info("the server is up now: stopping it")
                            try:
                                self.send("stop", keep=True, own=True)
                            except (RuntimeError, BrokenPipeError, OSError):
                                pass
                        deadline = time.monotonic() + timeout  # (as long to stop as one that was up)
                        break
            try:
                self.proc.wait(timeout=max(0.0, deadline - time.monotonic()))
            except subprocess.TimeoutExpired:
                log.warning("server did not stop within %ss; terminating", timeout)
                self.proc.terminate()
                try:
                    self.proc.wait(timeout=30)
                except subprocess.TimeoutExpired:
                    self.proc.kill()
                    self.proc.wait()
        if self._reader:
            self._reader.join(timeout=5)
        return self.proc.returncode

    def tail(self, n: int = 30) -> list[str]:
        with self._line_cond:  # (read while the server writes a line: "deque mutated during iteration")
            return list(self.lines)[-n:]

    def since(self, count: int) -> list[str] | None:
        """What it printed after ``line_count`` was this (None: more than is kept)."""
        with self._line_cond:
            new = self.line_count - count
            return None if new > len(self.lines) else list(self.lines)[len(self.lines) - new:]
