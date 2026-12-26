"""Update rehearsal: try an update on a copy of the server before doing it for real.

The server folder (world included, with saving paused while it's copied) is copied into
``.craft-conductor/rehearsal/``. The update is installed on the copy, which then runs for a few minutes on
a private port on this computer (nobody can join it). The report says whether it started and
how long that took, how well it kept up (TPS), and which mods complained in the log. The copy
is deleted afterwards; the real server isn't touched.
"""

from __future__ import annotations

import json
import logging
import os
import re
import secrets
import shutil
import socket
import threading
import time
from pathlib import Path

from . import backup, config as configmod, livefiles, ownfiles, perf, safearchive
from .properties import write_properties
from .removal import rmtree
from .snapshots import PACK_STATE

log = logging.getLogger(__name__)

WATCH_DEFAULT = 3            # minutes the copy runs after it has started
WATCH_MAX = 15
SAMPLE_EVERY = 20            # seconds between TPS readings
MAX_LINES = 50_000           # server output kept for the report
FRESH = 7 * 24 * 3600        # a passing rehearsal lets an automatic update go ahead for a week
REPORT_NAME = "rehearsal.json"
SKIP = ("logs", "crash-reports", "backups", "debug")  # not copied (not needed to run)

_LEVEL = re.compile(r"[/\[ ](WARN|WARNING|ERROR|FATAL|SEVERE)\]|\b(Exception|Error):", re.I)
# The rest of a logged exception (its stack trace): part of the error before it, not more errors.
_TRACE = re.compile(r"^\s*(at\s|\.\.\. \d+ more|Caused by:|Suppressed:)")
_LAG = re.compile(r"Can't keep up! .*?Running (\d+)ms or (\d+) ticks behind", re.I)
_WORD = re.compile(r"[a-z0-9]+")


class RehearsalError(Exception):
    pass


def folder_size(path: Path, never=()) -> int:
    """How much the copy of a server's folder takes: with what its links lead to, as they're copied."""
    total = 0
    for file, _ in backup.Links(path, never).walk(SKIP, inner=False):
        try:
            total += file.stat().st_size
        except OSError:
            pass
    return total


def _copy_server(src: Path, dst: Path, never=()) -> None:
    """The server's folder without what isn't needed to run. A link's own copy is of what it leads to: with the link in
    it, the copy's Minecraft would open the real world (#700)."""
    links = backup.Links(src, never)

    def copy(src: Path, dst: Path, prefix: str, through: tuple[str, ...]) -> None:
        linked = []

        def leave(folder: str, names: list[str]) -> list[str]:
            out = []
            for name in names:
                path = Path(folder) / name
                rel = prefix + path.relative_to(src).as_posix()
                # (each world's session.lock is locked while the server runs, and Windows won't let it be read: the copy
                # makes its own as it starts)
                if name == "session.lock" or rel in SKIP:
                    out.append(name)
                elif safearchive.is_link(path):
                    if not links.stays(path, rel):
                        out.append(name)
                        linked.append((path, rel, dst / path.relative_to(src)))
                elif links.skips(path, through):
                    out.append(name)
            return out
        shutil.copytree(src, dst, symlinks=True, copy_function=_copy_live, ignore=leave)
        for path, rel, to in linked:
            try:
                found = links.follow(path, through)
            except FileNotFoundError as e:
                log.warning("the copy is made without %s: %s", rel, e)
                continue
            if found is not None and found[0].is_dir():
                copy(found[0], to, rel + "/", found[1])
            elif found is not None and found[0].is_file():
                _copy_live(str(found[0]), str(to))
    copy(src, dst, "", ())


def _copy_live(src: str, dst: str) -> None:
    """copytree's copy function for the folder of a server that may be running (livefiles.py)."""
    try:
        livefiles.copy(src, dst)
    except FileNotFoundError:  # (gone since the folder was listed)
        if os.path.exists(src):
            raise


def _free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def _tokens(mod) -> set[str]:
    """Words a log line about ``mod`` is likely to contain: its name, file name and id."""
    words = set()
    name = mod.name.lower()
    if len(name) >= 4:
        words.add(name)
    stem = re.split(r"[-_+ ]\d|[-_+](?:fabric|forge|neoforge|quilt|paper|purpur|mc)\b", Path(mod.filename).stem.lower())[0]
    if len(stem) >= 4:
        words.add(stem)
    mod_id = mod.key.partition(":")[2].lower()
    if len(mod_id) >= 4 and not mod_id.isupper():
        words.add(mod_id)
    return words


def complaints(lines: list[str], mods) -> dict:
    """Warnings and errors in ``lines``, by the mod they name (``other`` when none), and how often
    the server said it couldn't keep up."""
    names = [(m.name, _tokens(m)) for m in mods]
    by_mod: dict[str, dict] = {}
    other = {"warnings": 0, "errors": 0, "examples": []}
    lag = {"count": 0, "worst_ms": 0}
    last = None  # (the complaint a stack trace belongs to: [entry, "errors"|"warnings", its line])

    def mod_entry(who: str) -> dict:
        return by_mod.setdefault(who, {"name": who, "warnings": 0, "errors": 0, "examples": []})

    def example(entry: dict, line: str) -> None:
        if len(entry["examples"]) < 3 and line.strip() not in entry["examples"]:
            entry["examples"].append(line.strip()[:300])

    def named(line: str) -> str | None:
        low = line.lower()
        return next((n for n, words in names if any(w in low for w in words)), None)

    for raw in lines:
        line = raw.rstrip()
        if _TRACE.match(line):
            if last and last[0] is other and (who := named(line)):  # (a trace through a mod's code: that mod's)
                other[last[1]] -= 1
                if last[2].strip()[:300] in other["examples"]:
                    other["examples"].remove(last[2].strip()[:300])
                last[0] = mod_entry(who)
                last[0][last[1]] += 1
                example(last[0], last[2])
            continue
        last = None
        if m := _LAG.search(line):
            lag["count"] += 1
            lag["worst_ms"] = max(lag["worst_ms"], int(m.group(1)))
            continue
        hit = _LEVEL.search(line)
        if not hit:
            continue
        kind = "warnings" if re.search(r"WARN", hit.group(0), re.I) else "errors"
        who = named(line)
        entry = other if who is None else mod_entry(who)
        entry[kind] += 1
        example(entry, line)
        last = [entry, kind, line]
    ranked = sorted(by_mod.values(), key=lambda e: (-e["errors"], -e["warnings"], e["name"]))
    return {"mods": ranked, "other": other, "lag": lag}


def verdict(result: dict) -> tuple[str, str]:
    """(good|warn|bad, words) for a finished rehearsal."""
    if not result.get("started"):
        return "bad", "The update didn't start on the copy: " + (result.get("error") or "see the details")
    if result.get("crashed"):
        return "bad", "The copy started but then stopped by itself: " + (result.get("error") or "see the details")
    errors = sum(m["errors"] for m in result["complaints"]["mods"])
    tps = result.get("tps_avg")
    problems = []  # (a sentence each: the page translates a message sentence by sentence, #550)
    if errors:
        problems.append(f"Mods logged {errors} error(s).")
    if tps is not None and tps < 18:
        problems.append(f"It kept up at only {tps} TPS (20 is perfect).")
    if result["complaints"]["lag"]["count"] >= 3:
        problems.append(f"It fell behind {result['complaints']['lag']['count']} times.")
    if problems:
        return "warn", " ".join(["It worked, but not without problems.", *problems, "Look at the details before updating."])
    return "good", "It worked: the copy started and ran without problems."


def load_report(cfg) -> dict | None:
    try:
        return json.loads((cfg.state_dir / REPORT_NAME).read_text())
    except (OSError, ValueError):
        return None


def passed(cfg, fingerprint: str) -> bool:
    """A rehearsal of exactly this update worked recently."""
    r = load_report(cfg)
    return bool(r and r.get("fingerprint") == fingerprint and r.get("verdict") in ("good", "warn")
                and time.time() - r.get("finished", 0) < FRESH)


class Rehearsal:
    """One rehearsal of the update to ``target`` (None: the update the Updates page offers)."""

    def __init__(self, daemon, make_manager, target: str | None = None, minutes: int = WATCH_DEFAULT):
        if not 1 <= minutes <= WATCH_MAX:
            raise RehearsalError(f"watch the copy for 1 to {WATCH_MAX} minutes")
        self.id = secrets.token_hex(6)
        self.d = daemon
        self.make_manager = make_manager
        self.target = target
        self.minutes = minutes
        self.root = daemon.m.config.state_dir / "rehearsal" / self.id
        self.state = "running"
        self.step = "Getting ready…"
        self.progress: float | None = None
        self.log: list[str] = []
        self.result: dict | None = None
        self.cancel = threading.Event()
        self.started = time.time()
        self.proc = None
        self.copy = None  # the copy's Manager
        self.for_fingerprint: str | None = None  # the update an automatic rehearsal is for

    def say(self, text: str) -> None:
        self.log.append(text)
        log.info("rehearsal: %s", text)

    def to_dict(self) -> dict:
        return {"id": self.id, "state": self.state, "step": self.step, "progress": self.progress,
                "log": self.log[-50:], "result": self.result, "minutes": self.minutes,
                "elapsed": int(time.time() - self.started)}

    def close(self) -> None:
        """Stop now (craft-conductor is quitting): the copy's server doesn't outlive craft-conductor."""
        self.cancel.set()
        if self.copy is not None:
            self.copy.no_more_starts()
        proc = self.proc
        if proc is not None and proc.running:
            proc.stop(30)

    def _check_cancel(self) -> None:
        if self.cancel.is_set():
            raise InterruptedError

    # ------------------------------------------------------------ steps
    def _copy(self) -> None:
        m = self.d.m
        cfg = m.config
        never = [cfg.backups.dir, cfg.state_dir]
        size = folder_size(m.server_dir, never)
        free = shutil.disk_usage(cfg.state_dir if cfg.state_dir.exists() else cfg.root).free
        if free < size * 1.2 + 1_000_000_000:
            raise RehearsalError(f"not enough free disk space for a copy of the server ({size / 1e9:.1f} GB "
                                 f"needed, {free / 1e9:.1f} GB free)")
        self.step = "Copying the server and its world…"
        self.say(f"Copying the server ({size / 1e9:.2f} GB)…")
        proc = self.d.proc if self.d.proc and self.d.proc.running else None
        try:
            if proc:  # save everything, and keep the world files still while they're copied
                proc.pause_saving()
            _copy_server(m.server_dir, self.root / "server", never)
        finally:
            if proc:
                proc.resume_saving()
        # (what the modpack put where, too: without it its own mods are checked as if you had added them, #589;
        # and what an earlier update left behind)
        for name in (configmod.CONFIG_NAME, "craft-conductor.lock.json", PACK_STATE, f"{configmod.STATE_DIR}/{ownfiles.NOTE}"):
            if (cfg.root / name).is_file():
                (self.root / name).parent.mkdir(exist_ok=True)
                shutil.copy2(cfg.root / name, self.root / name)
        path = self.root / configmod.CONFIG_NAME
        configmod.set_value(path, "server", "dir", '"server"')
        configmod.set_value(path, "backups", "dir", '"backups"')
        configmod.set_value(path, "backups", "keep", "1")
        # Private: only this computer can reach it, and no remote console.
        write_properties(self.root / "server" / "server.properties", {
            "server-ip": "127.0.0.1", "server-port": str(_free_port()), "enable-rcon": "false",
            "enable-query": "false", "motd": "craft-conductor update rehearsal"})

    def _manager(self):
        from .setup import total_ram_gb
        from .doctor import server_memory_gb
        m = self.make_manager(configmod.load(self.root))
        # The shared Java folder, as every server uses it: nothing copied, and a Java the update needs
        # is there for the real update too. The copy doesn't count as a server using it.
        m.java.temporary = True
        m.notifier.discord_webhook = ""  # nobody needs to hear about the copy
        m.config.backups.copy_to = None
        m.config.backups.cloud = False
        m.echo = False
        # Two servers at once: leave the real one its memory.
        if self.d.proc and self.d.proc.running:
            mine = server_memory_gb(m.config.server.memory)
            total = total_ram_gb() or 0
            spare = int(total - mine - 2) if total else mine
            if total and spare < mine:
                smaller = max(2, spare)
                m.config.server.memory = f"{smaller}G"
                self.memory_note = (f"The copy ran with {smaller} GB of memory (the server has {mine:g} GB) because the "
                                    "real server was running too; it may have been slower than the real update will be.")
        return m

    def _watch(self, proc, loader: str, minecraft: str) -> dict:
        cmd = perf.command_for(loader, minecraft)
        samples: list[dict] = []
        end = time.monotonic() + self.minutes * 60
        next_sample = time.monotonic() + 10  # (the first seconds are always busy)
        total = self.minutes * 60
        while time.monotonic() < end:
            self._check_cancel()
            if not proc.running:
                return {"samples": samples, "crashed": True}
            left = end - time.monotonic()
            self.progress = round(1 - left / total, 3)
            self.step = f"Watching the copy run ({int(left // 60)}:{int(left % 60):02d} left)…"
            if cmd and time.monotonic() >= next_sample:
                got = proc.ask(cmd, perf.parse, timeout=4)
                if got:
                    samples.append(got)
                next_sample = time.monotonic() + SAMPLE_EVERY
            time.sleep(1)
        return {"samples": samples, "crashed": False}

    def run(self) -> dict | None:
        """Run it (in this thread): the result is also kept in ``.craft-conductor/rehearsal.json``."""
        from .diagnose import diagnose, headline
        self.memory_note = ""
        m = self.d.m
        result: dict = {"started": False, "crashed": False, "error": "", "from": m.lock.minecraft}
        try:
            self._copy()
            self._check_cancel()
            self.step = "Working out the update…"
            rm = self.copy = self._manager()
            decision, changes = rm.check(self.target, retry_failed=True)
            if decision.plan is None or changes is None or changes.empty:
                raise RehearsalError("there's no update to test" if decision.plan else "no update can be installed yet")
            plan = decision.plan
            result.update({"to": plan.minecraft, "fingerprint": plan.fingerprint, "changes": changes.summary(),
                           "target": self.target})
            self.say(f"Installing the update on the copy: {', '.join(changes.summary()[:3])}")
            self.step = "Installing the update on the copy…"
            self._check_cancel()
            began = time.time()
            lines: list[str] = []  # everything the copy says, from its first line

            def keep(line: str) -> None:
                if len(lines) < MAX_LINES:
                    lines.append(line)
            rm.on_line = keep
            rm.on_process = lambda p: setattr(self, "proc", p)  # (known from its launch, to stop it if need be)
            applied = rm.apply(plan, restart=True, make_backup=False)
            if rm.closing:
                raise InterruptedError
            if not applied.ok or applied.process is None:
                if applied.process is not None and applied.process.running:
                    applied.process.stop(30)
                diag = rm.last_diagnosis.to_dict() if rm.last_diagnosis else None
                result["error"] = ((diag or {}).get("summary") or headline(applied.message))[:400]
                result["diagnosis"] = diag
                if applied.message.count("\n"):  # (the server's last lines follow the first)
                    result["last_lines"] = applied.message.splitlines()[1:][-15:]
                self.say("✗ The update didn't start on the copy.")
            else:
                proc = applied.process
                result["started"] = True
                result["start_seconds"] = round(time.time() - began, 1)
                self.say(f"✓ It started ({result['start_seconds']} s including the install). Watching it for "
                         f"{self.minutes} minute(s)…")
                watched = self._watch(proc, rm.config.server.loader, plan.minecraft)
                if watched["crashed"]:
                    result["crashed"] = True
                    diag = diagnose(proc.tail(400), rm.server_dir, rm.lock.mods, since=proc.reports_since)
                    result["diagnosis"] = diag.to_dict()
                    result["error"] = diag.summary or "the server stopped (see the last lines)"
                    result["last_lines"] = proc.tail(15)
                    self.say("✗ The copy stopped by itself.")
                tps = [s["tps"] for s in watched["samples"] if s.get("tps") is not None]
                mspt = [s["mspt"] for s in watched["samples"] if s.get("mspt") is not None]
                result["tps_avg"] = round(sum(tps) / len(tps), 1) if tps else None
                result["tps_min"] = round(min(tps), 1) if tps else None
                result["mspt_avg"] = round(sum(mspt) / len(mspt), 1) if mspt else None
                result["mspt_max"] = round(max(mspt), 1) if mspt else None
                if proc.running:
                    self.step = "Stopping the copy…"
                    proc.stop(rm.config.server.stop_timeout)
            result["complaints"] = complaints(lines, rm.lock.mods if result["started"] else plan.mods)
            result["note"] = self.memory_note
            result["verdict"], result["summary"] = verdict(result)
            result["finished"] = time.time()
            result["minutes"] = self.minutes
            self.result = result
            m.config.state_dir.mkdir(parents=True, exist_ok=True)
            (m.config.state_dir / REPORT_NAME).write_text(json.dumps(result, indent=1))
            self.say(result["summary"])
            self.state = "done"
        except InterruptedError:
            self.say("Stopped.")
            self.state = "cancelled"
        except Exception as e:
            if not isinstance(e, (RehearsalError, OSError)):
                log.exception("the update rehearsal failed")
            self.say(f"The test couldn't be done: {e}")
            self.result = {**result, "error": str(e), "verdict": "error"}
            self.state = "failed"
        finally:
            if self.proc is not None and self.proc.running:
                self.proc.stop(30)
            self.step, self.progress = "", None
            rmtree(self.root, ignore_errors=True)
            try:
                self.root.parent.rmdir()
            except OSError:
                pass
        return self.result
