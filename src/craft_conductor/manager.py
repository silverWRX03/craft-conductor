"""The upgrade pipeline.

    plan -> stage (download + verify, install loader into .craft-conductor/staging)
         -> warn players, stop -> back up -> swap files in -> boot and verify
         -> on any failure: restore the backup and start the old version again

Nothing in the server directory changes until every download has been fetched
and hash-checked, so a network hiccup or a missing file can never leave the
server half-upgraded.

If Craft Conductor itself is stopped half-way (the computer turns off, the process is
killed), ``.craft-conductor/update-in-progress.json`` says which backup to put back: the
next start does that before anything else (:meth:`Manager.recover`). The update counts
as finished once the new craft-conductor.lock.json is on disk.
"""

from __future__ import annotations

import copy
import errno
import hashlib
import json
import logging
import math
import os
import re
import shutil
import threading
import time
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Callable, Collection

from . import backup, leftover, lock as lockmod, ownfiles, pinghelper, private
from .config import Config
from .http import HttpClient, HttpError, sha1_file
from .java import JavaManager
from .loaders import Loader, Runtime, get_loader
from .loaders.base import version_key
from .lock import Lock
from .minecraft import Mojang
from .mods import ModFile, ModProvider, hold, providers_for
from .notify import Notifier
from .planner import LOADER_NAMES, Blocker, Changes, Decision, Plan, Planner, installed, now_players
from .process import CONSOLE_UTF8, NO_SCREEN, ServerProcess
from .removal import rmtree

log = logging.getLogger(__name__)

JOURNAL = "update-in-progress.json"
ONE_OF_MANY = {"routine": True}     # (a line for each mod: LogBuffer.ROUTINE)
LEAVING = "leaving-for-update.json"  # the mods that were taken off the list for an update (go_without)
INTERRUPTED = "Craft Conductor stopped in the middle of this update"
# What an update or a start writes in the server's folder itself, besides the parts that have a name (parts.py).
ITS_OWN = frozenset({"libraries", "versions", ".fabric", ".quilt", ".cache", ".mixin.out", "plugins", "dynmap", "run.bat", "run.sh",
                     "user_jvm_args.txt", "eula.txt", "server.properties"})


class UpgradeError(Exception):
    pass


class LeftRunning(UpgradeError):
    """The server's Minecraft still runs, left by a Craft Conductor that was ended by force (leftover.py): nothing
    may write (or copy) the server's files until it has ended."""
    WORDS = ("its Minecraft is still running from before (Craft Conductor was closed before it could stop it): "
             "stop it first")

    def __init__(self):
        super().__init__(self.WORDS)


class ClosingDown(UpgradeError):
    """Craft Conductor is closing (Manager.no_more_starts): this start isn't made, or was cut short by it."""

    def __init__(self):
        super().__init__("not started: Craft Conductor is closing")


class ManualDownloadRequired(UpgradeError):
    def __init__(self, mods: list[ModFile], folder: Path):
        self.mods = mods
        self.folder = folder
        lines = [f"  {m.name} ({m.filename}): {m.manual_url}" for m in mods]
        super().__init__(
            f"{len(mods)} mod(s) can't be downloaded automatically because their authors block it. "
            f"Download them from these links, put the files in {folder}, then update again:\n" + "\n".join(lines))


@dataclass
class Staged:
    dir: Path
    java: str
    java_major: int
    runtime: Runtime | None
    only_off: bool = False  # no file comes in: what stays is in the mods folder already


@dataclass
class Result:
    ok: bool
    message: str
    process: ServerProcess | None = None
    backup: Path | None = None
    # The owner's own mod files that were kept, switched off: with the name of one of the update's, or not in the backup.
    aside: list[str] = field(default_factory=list)
    maybe: list[str] = field(default_factory=list)  # (switched off as well: maybe the owner's, ownfiles.other_builds)
    added: list[str] = field(default_factory=list)
    stays: list[str] = field(default_factory=list)  # the mods that were taken off and are still there (still_there)
    error: Exception | None = None  # what it failed over: the failure report has all of it (#790)

    @property
    def text(self) -> str:
        """The message, with what was kept on a line of its own (the page translates a message line by line)."""
        kept = []
        if self.stays:
            kept.append(still_there(self.stays))
        if self.aside:
            kept.append(ownfiles.same_name(self.aside))
        if self.maybe:
            kept.append(ownfiles.another_build(self.maybe))
        if self.added:
            kept.append(ownfiles.added_since(self.added))
        return "\n".join([self.message, *kept])

    @property
    def own_files(self) -> list[str]:
        """The lines of ``text`` on the owner's own files that were kept, switched off (tests/job_messages.py reads them there)."""
        return ([ownfiles.same_name(self.aside)] if self.aside else []) + ([ownfiles.another_build(self.maybe)] if self.maybe else [])


def still_there(names: list[str]) -> str:
    """What's said of the mods that are off the mod list and stay, as the server needs them."""
    if len(names) == 1:  # (written out: the page translates each)
        return f"{names[0]} is still installed, though it's off the mod list: the server didn't start without it."
    return f"{', '.join(names)} are still installed, though they're off the mod list: the server didn't start without them."


# What Java and Windows or Linux say when there's no memory or no room (explain.py knows the other causes that are no mod's).
_NO_ROOM = re.compile(r"insufficient memory for the Java Runtime|Could not reserve enough space|No space left on device|"
                      r"not enough space on the disk", re.I)
_WORST_LINE = re.compile(r"error|exception|fatal|could not|cannot|failed|crash", re.I)


def failure_reason(error: Exception) -> str:
    """Why an update failed, in one line, for the saved note ("update manually to try again" says
    why it isn't retried by itself). The message's first line can end in a colon with the details
    after it (the server's last log lines): then the most telling of those is a second line."""
    file = getattr(error, "filename2", None) or getattr(error, "filename", None)
    if file and getattr(error, "winerror", None) in (5, 32):  # (Windows' own words are "Access is denied" and the whole path)
        return f"{Path(file).name} is open in another program (or Windows won't let Craft Conductor change it): close it and try again"
    text = str(error)
    lines = [x.strip() for x in text.splitlines() if x.strip()]
    if not lines:
        return repr(error)[:300]
    first = lines[0]
    if first.endswith(":"):
        rest = lines[1:]
        pick = next((x for x in reversed(rest) if _WORST_LINE.search(x)), rest[-1] if rest else "")
        first = f"{first}\n{pick or '(the server printed nothing)'}"  # (a line of its own: the page translates the first)
    return first[:300]


def left_out(lock: Lock, plan: Plan) -> None:
    """Put in ``lock`` what ``plan`` leaves off the server and why, and what players get instead."""
    lock.skipped = {b.key: b.reason for b in plan.dropped}
    lock.client_only = {b.key: b.name for b in plan.dropped if b.client_only}
    lock.left_out_as = {b.key: b.config for b in plan.dropped if b.config and b.config != b.key}
    lock.players = [copy.copy(m) for m in plan.players]


def config_stamp(config) -> tuple | None:
    """What craft-conductor.toml looked like when it was last read (its time and size): a different one
    means it was changed since, by hand or by another program."""
    try:
        st = config.path.stat()
    except OSError:
        return None
    return (st.st_mtime_ns, st.st_size)


class Manager:
    def __init__(self, config: Config, http: HttpClient | None = None, mojang: Mojang | None = None,
                 loader: Loader | None = None, providers: dict[str, ModProvider] | None = None,
                 java_probe: Callable[[str], int | None] | None = None, notifier: Notifier | None = None,
                 echo: bool = True, sleep: Callable[[float], None] = time.sleep):
        self.config = config
        self.config_stamp = config_stamp(config)
        self.last_diagnosis = None  # why the last boot failed (diagnose.Diagnosis), if it did
        self.forget_last_start()
        self.http = http or HttpClient()
        self.mojang = mojang or Mojang(self.http)
        self.loader = loader or get_loader(config.server.loader, self.http, self.mojang)
        self.providers = providers or providers_for(config, self.http)
        hold(self.providers, config.pins)
        #: a store of mod files shared by every server (modfiles.Store), set by the hub: a file the
        #: setup page or a check already downloaded isn't downloaded again
        self.mod_files = None
        self.java = JavaManager(config, self.http, java_probe)
        self.notifier = notifier or Notifier(self.http, config.discord_webhook)
        #: what recover() last put right ({"time", "message"}): the page shows it once, so it's in the bell too (#200)
        self.recovered: dict | None = None
        self.leaving: dict | None = None  # (the mods that go with the update that's being done: go_without)
        self.echo = echo
        self.sleep = sleep
        self.lock = lockmod.load(config.root)
        self._backing_up = False  # (the backup before an update is being made)
        self._noting = threading.Lock()  # (the note of an update has the lock file as it was when it began)
        #: plans that only take mods off, whose try met something else (_rollback): for the next start, not for each hourly look
        self.put_off: set[str] = set()
        self._found: dict[str, str] = {}  # what the last check found the listed mods to be: "source:id" as listed -> key
        self._launching, self.closing = threading.Lock(), False  # (no_more_starts)
        #: called with every line of server output (the web UI's console uses this)
        self.on_line: Callable[[str], None] | None = None
        #: called with each server process as soon as it has been launched
        self.on_process: Callable[[ServerProcess], None] | None = None
        #: called with each step of an install, and how many of its files are in: (step, done, total).
        #: Steps: "java", "mods", "runtime", "boot". Set while a new server is made (Daemon.run_setup).
        self.progress: Callable[[str, int | None, int | None], None] | None = None

    def _report(self, step: str, done: int | None = None, total: int | None = None) -> None:
        if self.progress is None:
            return
        try:
            self.progress(step, done, total)
        except Exception as e:  # (only what the page shows: never what stops an install)
            log.debug("couldn't report progress (%s): %s", step, e)

    # ----------------------------------------------------------------- paths
    @property
    def server_dir(self) -> Path:
        return self.config.server.dir

    @property
    def staging_dir(self) -> Path:
        return self.config.state_dir / "staging"

    # ------------------------------------------------------ interrupted work
    @property
    def journal_path(self) -> Path:
        return self.config.state_dir / JOURNAL

    def may_go_back(self) -> bool:
        """An update can still put the server's folder back as it was before it, so what's saved there now could be lost."""
        return self._backing_up or self.journal_path.exists()

    def _lock_stamp(self) -> str:
        """craft-conductor.lock.json as it is on disk, in short."""
        try:
            return hashlib.sha256(private.read_bytes(self.config.root / lockmod.LOCK_NAME)).hexdigest()
        except OSError:
            return ""

    def _journal_write(self, data: dict, path: Path | None = None) -> None:
        path = path or self.journal_path
        self.config.state_dir.mkdir(parents=True, exist_ok=True)
        tmp = path.with_name(path.name + ".tmp")
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(data, f)
            f.flush()
            os.fsync(f.fileno())
        private.replace(tmp, path)

    def go_without(self, version: str, mods: list[str]) -> None:
        """The owner chose to update to this Minecraft without these mods (source:id): they go from the list, until it's in
        (mods_back)."""
        from . import config as configmod
        self.mods_back(cut_off=True)
        path = self.config.path
        before = after = configmod.read_text(path)
        blocks = {x: configmod.mod_as_written(before, *x.split(":", 1)) for x in mods}
        blocks = {x: block for x, block in blocks.items() if block}
        self._journal_write({"minecraft": version, "mods": blocks}, self.config.state_dir / LEAVING)  # (first: it may be cut off)
        self.leaving = {"minecraft": version, "mods": blocks, "before": before}
        for x in blocks:
            if configmod.remove_mod(path, *x.split(":", 1)):
                log.info("removed %s from craft-conductor.toml so the server can move to Minecraft %s", x, version)
            after = configmod.without_mod(after, *x.split(":", 1))
        self.leaving["after"] = after
        self.reload_config()

    def mods_back(self, cut_off: bool = False) -> bool:
        """The update that go_without was for is over: unless it's in, its mods are on the list again, or the next start would
        take them off the old version, and their blocks from the world (#703). ``cut_off``: only one that Craft Conductor was
        stopped in the middle of. Whether they were put back now."""
        from . import config as configmod
        path, going = self.config.state_dir / LEAVING, self.leaving
        if cut_off and going or not (going or path.exists()):
            return False
        try:
            going = going or json.loads(private.read_text(path))
            version, mods = str(going["minecraft"]), {str(k): str(v) for k, v in going["mods"].items()}
        except OSError as e:  # (the note stays: the next start tries it again)
            log.warning("couldn't read %s: %s", path.name, e)
            return False
        except (ValueError, TypeError, KeyError, AttributeError):
            log.warning("the note about the mods that were taken off for an update is damaged; removing it")
            version, mods = "", {}
        back = bool(mods) and self.lock.minecraft != version
        if back:
            try:
                configmod.put_mods_back(self.config.path, mods, going.get("before", ""), going.get("after", ""))
                log.info("the update to Minecraft %s isn't in: back on the list: %s", version, ", ".join(mods))
            except Exception as e:  # (the same)
                log.warning("couldn't put the mods back on the list: %s", e)
                self.leaving = None
                return False
        self.leaving = None
        try:
            path.unlink(missing_ok=True)
        except OSError as e:
            log.warning("couldn't remove %s: %s", path.name, e)
        if back:
            try:
                self.reload_config()
            except Exception as e:  # (a mistake in the file by now: said where it's read next)
                log.warning("couldn't read craft-conductor.toml again: %s", e)
        return back

    def left_running(self) -> leftover.Leftover | None:
        """The server's Minecraft, left running by a Craft Conductor that was ended by force."""
        return leftover.find(self.config.state_dir, self.server_dir)

    def check_left_running(self) -> None:
        if self.left_running():
            raise LeftRunning()

    def ended(self, proc: ServerProcess | None) -> None:
        """The server was stopped (or ended by itself): the note about its process goes."""
        if proc is not None and not proc.running:
            leftover.forget(self.config.state_dir)

    def _coming(self, plan: Plan) -> dict[str, str]:
        """The files an update that's ready puts in the mods folder: name -> sha1."""
        ready = self.staging_dir / "mods"
        return {x.filename: x.sha1 or sha1_file(ready / x.filename) for x in plan.mods if not x.datapack and (ready / x.filename).exists()}

    def _journal_begin(self, title: str, archive: Path | None, plan: Plan, worlds: str) -> None:
        """Note, before the first server file changes, what to put back if this run is cut off. ``worlds``: as they were
        when ``archive`` was begun (_worlds)."""
        ownfiles.expect(self, self._coming(plan))
        with self._noting:
            self._journal_write({"title": title, "archive": str(archive) if archive else None, "lock": self._lock_stamp(),
                                 "plan": "" if plan.changes(self.lock).empty else plan.fingerprint,
                                 "undone": self._new_in(plan), "started": time.time(), "worlds": worlds})

    def off_in(self, plan: Plan) -> list[str]:
        """The mods ``plan`` takes off because the owner did, as ``Lock.needed`` keeps them if the server doesn't start."""
        stay = {x.key for x in plan.mods}
        return [key for key in self._off_list() if key not in stay]

    def _note_undone(self, new: dict[str, list[str]], off: list[str]) -> None:
        """A change was undone: note what it would have put in and taken off."""
        self.lock.undone = {**self.lock.undone, **new}  # (a new one: a page may be going through the old one)
        self.lock.needed = list(dict.fromkeys([*self.lock.needed, *off]))

    def _new_in(self, plan: Plan) -> dict[str, list[str]]:
        """The mods ``plan`` adds to the server, as ``Lock.undone`` keeps them if it's undone: each one that
        craft-conductor.toml lists, with the mods that come along for it and that nothing else here needs."""
        have, listed = {x.key for x in self.lock.mods}, {s.label for s in self.config.mods}
        new = {x.key: x.listed_as or x.key for x in plan.mods if x.key not in have}

        def needed_by(keys: list[str]) -> list[str]:
            out, todo = [], list(keys)
            while todo:
                for k in plan.needs.get(todo.pop(0), []):
                    if k in new and k not in out:
                        out.append(k)
                        todo.append(k)
            return out
        others = {*needed_by([x.key for x in plan.mods if x.key in have]), *(k for k, label in new.items() if label in listed)}
        return {label: [key, *(k for k in needed_by([key]) if k not in others)] for key, label in new.items() if label in listed}

    def _forget_undone(self) -> None:
        """A mod of an update that was undone isn't on the list any more: added again, it's one waiting for its
        first update, as any other. And one that Remove took off may be on it again. (Not forgotten over a name that isn't
        known yet: once a check knows that it's another mod's, the one that was taken off may go, #735. See _surely_off.)"""
        with self._noting:  # (a page's change, and Craft Conductor's own look at the changed file, come at the same moment)
            listed = {s.label for s in self.config.mods}
            left, off = {k: v for k, v in self.lock.undone.items() if k in listed}, self._off_list()
            off = [k for k in self.lock.taken_off if k in off]
            if (left, off) == (self.lock.undone, self.lock.taken_off) or self.journal_path.exists():
                return  # (while an update runs: when it's done, by _journal_end)
            try:
                if self.lock.installed:
                    lockmod.save(self.config.root, replace(self.lock, undone=left, taken_off=off), touch=False)
                self.lock.undone, self.lock.taken_off = left, off  # (once it's saved)
            except OSError as e:  # (tried again the next time)
                log.warning("couldn't note that a mod of an undone update was taken off the list: %s", e)

    def _journal_end(self) -> None:
        ownfiles.settle(self)
        try:
            self.journal_path.unlink(missing_ok=True)
        except OSError as e:  # (harmless: a note older than the lock file counts as finished)
            log.warning("couldn't remove %s: %s", self.journal_path.name, e)
        self._forget_undone()

    def forget_interrupted_update(self, needed: Collection[str] = ()) -> str:
        """The server was restored by hand (after its lock file was): an interrupted update must not
        put another backup back, and isn't tried again by itself either. What there's to say of it, a line each.
        ``needed``: what the lock file said of that before (Lock.needed): it's still so."""
        from . import packupdate
        went_in = packupdate.went_in(self)
        try:
            journal = json.loads(private.read_text(self.journal_path))
            plan = str(journal.get("plan") or "")
        except (OSError, ValueError, TypeError, AttributeError):
            plan = ""
        if plan:
            self.lock.failed_plans[plan] = str(journal.get("error") or INTERRUPTED)[:300]
            self._note_undone(lockmod.undone_mods(journal.get("undone")), journal.get("needed") or [])
            lockmod.save(self.config.root, self.lock, touch=False)
        self._journal_end()
        # (what's here now is yet to be started, #650)
        self._note(didnt_start=[], blamed=[], needed=list(dict.fromkeys([*self.lock.needed, *needed])))
        return packupdate.recover(self, went_in)

    def recover(self) -> str | None:
        """Finish safely whatever a Craft Conductor that was stopped half-way left undone: an
        update (its backup is put back), a restore or a world swap (the old folder is put back).
        Run before starting the server or updating it. Returns what was done, if anything."""
        from . import areas, packupdate, wholeback, world
        self.mods_back(cut_off=True)
        self.check_left_running()  # (its files are in use: and what's put back would be written over)
        try:  # (first: it also puts the notes back that the rest goes by)
            done, own = wholeback.recover(self), []
        except backup.RestoreError as e:
            raise UpgradeError(str(e)) from e
        went_in = packupdate.went_in(self)
        try:
            done += (backup.recover(self.server_dir) or "").splitlines()
        except backup.RestoreError as e:  # (its world, say, is still beside it: the server would make a new one, #691)
            raise UpgradeError(str(e)) from e
        try:
            if world.recover(world.level_dir(self.server_dir)):
                done.append("the world was put back (replacing it had been interrupted)")
        except world.WorldError:
            pass
        if area := areas.recover(self.config.state_dir, self.server_dir):
            done.append(area)
        if self.journal_path.exists():
            done.append(self._recover_update(own))
        else:
            ownfiles.settle(self)
        pack = packupdate.recover(self, went_in)
        if went_in and pack and not done:
            done.append(f"the update ({went_in}) had finished")
        message = "; ".join(done)
        if not (message or pack):
            return None
        said = f"Craft Conductor was stopped in the middle of something: {done[0]}." if done else pack
        kept = []
        for x in done[1:]:
            kept.append(f"also: {x}")  # (a line each, which the page translates)
        if message and pack:
            kept.append(pack)
        if own:
            kept.append(ownfiles.added_since(own))
        text = "\n".join([said, *kept])
        self.notifier.send(text)
        self.recovered = {"time": time.time(), "message": text}
        return message or pack

    def _recover_update(self, own: list[str]) -> str:
        """What was done about the update that was cut off. The owner's own mod files kept, switched off, go in ``own``."""
        ownfiles.keep_note(self)
        try:
            journal = json.loads(private.read_text(self.journal_path))
            title, plan = str(journal.get("title") or "an update"), str(journal.get("plan") or "")
            archive = Path(journal["archive"]) if journal.get("archive") else None
            if archive is not None and archive.resolve().parent != self.config.backups.dir.resolve():
                raise ValueError("its backup isn't in the server's backups folder")
        except (OSError, ValueError, TypeError, AttributeError, KeyError):
            log.warning("the note about an interrupted update is damaged; removing it")
            self._journal_end()
            return "a damaged note about an interrupted update was removed"
        rmtree(self.staging_dir, ignore_errors=True)  # (its downloads, no longer needed either way)
        if journal.get("lock") != self._lock_stamp():
            # The new craft-conductor.lock.json was saved: the update had finished, only the note was left.
            self._journal_end()
            return f"the update ({title}) had finished"
        if archive is None:  # (a first install into an empty folder: there was nothing to keep)
            self._journal_end()
            log.warning("an install (%s) was interrupted; it starts again from the beginning", title)
            return f"the interrupted install ({title}) starts again"
        if not archive.is_file():
            if not plan:  # (only the modpack's own files changed: the listed mods' files, taken out for it, are the same)
                try:
                    self.put_back([x.key for x in self.gone_mods()])
                except Exception as e:  # (Check my setup shows the ones that aren't there)
                    log.warning("couldn't put the mods' files back: %s", e)
            self._journal_end()
            log.error("an update (%s) was interrupted, and the backup made before it (%s) is gone: the server may be "
                      "half-updated; restore a backup on the Backups page", title, archive.name)
            return (f"the update ({title}) was interrupted and its backup {archive.name} is gone, so the server may be "
                    "half-updated: restore a backup on the Backups page")
        kept = self._keep_played(journal, title, archive)
        log.warning("the update (%s) was interrupted; putting the backup %s back", title, archive.name)
        from . import snapshots
        try:
            own += snapshots.undo_update(archive, self)
        except Exception as e:  # (the note stays: the next start tries again)
            raise UpgradeError(f"Craft Conductor was stopped in the middle of an update ({title}), and putting the "
                               f"backup {archive.name} back failed: {e}") from e
        self.lock = lockmod.load(self.config.root)
        if plan:  # (not tried again by itself; a manual update still can)
            self.lock.failed_plans[plan] = str(journal.get("error") or INTERRUPTED)[:300]
            self._note_undone(lockmod.undone_mods(journal.get("undone")), journal.get("needed") or [])
            lockmod.save(self.config.root, self.lock, touch=False)
        self._journal_end()
        return (f"the update ({title}) was interrupted, so the backup {archive.name} was put back"
                + (f". The world had changed since: as it was, it's in the backup {', '.join(kept)}" if kept else ""))

    def _keep_played(self, journal: dict, title: str, archive: Path) -> list[str]:
        """Before the backup made before an interrupted update is put back: a backup of the world as it is now, if it
        isn't as it was before the update. A Minecraft the update had started, left running when Craft Conductor was
        ended by force, may have been played on for hours (#609), or someone put a world of their own there (#680).
        No name when it's all as it was then. When in doubt, it's made: one too many is no harm. Made once: when putting
        the backup back then fails, the next go finds it noted. (Cut off once that's back, the next go makes one more, and
        both are named: what was played is in the first.)"""
        try:
            since, made = float(journal.get("started") or 0), float(journal.get("kept_at") or 0)
        except (TypeError, ValueError):
            since = made = 0.0
        noted = journal.get("kept") or []
        noted = [Path(str(x)).name for x in (noted if isinstance(noted, list) else [noted])]
        there = [x for x in noted if made and (self.config.backups.dir / x).is_file()]
        at, (worlds, newest) = time.time(), self._worlds()
        # (a note by an earlier version says only when it began)
        same = worlds == journal["worlds"] if "worlds" in journal else newest <= max(since, made)
        last = there and there[-1] == noted[-1]  # (not when that one was deleted meanwhile)
        if not worlds or same and (last or not made and newest < math.inf):
            return there
        from . import snapshots
        cfg = self.config.backups
        try:
            kept = backup.create(self.server_dir, cfg.dir, "world-before-putting-back", cfg.exclude, ["world"])
        except Exception as e:  # (the note stays: the next start tries again, and nothing is lost)
            raise UpgradeError(f"Craft Conductor was stopped in the middle of an update ({title}), and the world was "
                               f"played on since. It couldn't be backed up, so the backup {archive.name} wasn't put "
                               f"back: {e}") from e
        snapshots.record(kept, self, ["world"])
        there.append(kept.name)
        self._journal_write({**journal, "kept": there, "kept_at": at, "worlds": worlds})
        log.warning("the world has changed since that update: as it is now, it's in the backup %s", kept.name)
        return there

    def _worlds(self) -> tuple[str, float]:
        """The worlds in the server's folder, and whatever else is there that isn't Minecraft's own, a mod or a setting (a
        world can be anywhere, whole or not, or in a zip: #680): what tells whether it's all the same later, and when a
        file of it was last changed. ("", 0) when there's none. By each file's name, size and date (a world that's copied
        in keeps its dates): none is read, so a big world takes no time. The world's datapacks aren't looked at: an update
        puts those there. Something that can't be looked at counts as changed just now."""
        from . import parts, world
        try:
            level = world.level_dir(self.server_dir).name
        except world.WorldError:
            level = "world"
        seen, newest, start = [], 0.0, len(str(self.server_dir))

        def unknown(e: OSError) -> None:
            nonlocal newest
            if not isinstance(e, FileNotFoundError):  # (gone meanwhile)
                seen.append(f"{str(e.filename)[start:]}|?")
                newest = math.inf

        def note(path: str) -> None:
            nonlocal newest
            try:
                st = os.stat(path)
            except OSError as e:
                return unknown(e)
            seen.append(f"{path[start:]}|{st.st_size}|{st.st_mtime_ns}")
            newest = max(newest, st.st_mtime)

        def asked(name: str) -> bool:  # (what a backup of the world has, but for ITS_OWN)
            part = parts.part_of(name, level)
            return name not in self.config.backups.exclude and (
                part == "world" or part is None and name.lower() not in ITS_OWN and not name.lower().endswith((".jar", ".log")))

        cfg, datapacks = self.config, os.path.join(self.server_dir, level, "datapacks")
        # (Craft Conductor's own can be in there as well)
        ours = {datapacks, *map(str, (cfg.backups.dir, cfg.state_dir, cfg.path, cfg.root / lockmod.LOCK_NAME))}
        try:
            tops = [os.path.join(self.server_dir, x) for x in os.listdir(self.server_dir) if asked(x)]
        except OSError as e:
            unknown(e)
            tops = []
        for top in tops:
            if top in ours:
                continue
            if not os.path.isdir(top):
                note(top)
                continue
            for here, inside, files in os.walk(top, onerror=unknown):
                inside[:] = [x for x in inside if os.path.join(here, x) not in ours]
                for name in files:
                    note(os.path.join(here, name))
        seen.sort()
        return hashlib.sha1("\n".join(seen).encode("utf-8", "surrogatepass")).hexdigest() if seen else "", newest

    def reload_config(self) -> None:
        """Re-read craft-conductor.toml (after it was edited, e.g. from the web UI)."""
        from . import config as configmod

        stamp = config_stamp(self.config)  # (taken first: a change made while it's read is noticed next time)
        new = configmod.load(self.config.root)
        if new.server.loader != self.config.server.loader:
            if self.lock.installed:
                raise UpgradeError("changing the loader of an installed server isn't supported")
            # Nothing installed yet (first-time setup): just switch.
            self.loader = get_loader(new.server.loader, self.http, self.mojang)
        self.config = new
        self.java.config = new
        self.notifier.discord_webhook = new.discord_webhook
        cf = self.providers.get("curseforge")
        if cf is not None and hasattr(cf, "api_key"):
            cf.api_key = new.curseforge_api_key
        hold(self.providers, new.pins)
        self.config_stamp = stamp
        self._forget_undone()

    # ------------------------------------------------------------- planning
    def planner(self) -> Planner:
        return Planner(self.config, self.lock, self.mojang, self.loader, self.providers, self.unverified_jars(),
                       trim=self.trim)

    def check(self, target: str | None = None, retry_failed: bool = False) -> tuple[Decision, Changes | None]:
        if hasattr(self.http, "clear_cache"):
            self.http.clear_cache()  # always look at fresh release data
        decision = self.planner().decide(target, retry_failed=retry_failed)
        plans = [p for p in (decision.plan, *decision.blocked) if p is not None]
        self._found = {x.listed_as: x.key for p in plans for x in p.mods if x.listed_as} \
            | {b.config: b.key for p in plans for b in (*p.blockers, *p.dropped) if b.config and b.key in p.projects}
        changes = decision.plan.changes(self.lock) if decision.plan else None
        if changes is not None and changes.empty and self.lock.installed:
            self._note_left_out(decision.plan)
        return decision, changes

    def _note_left_out(self, plan: Plan) -> None:
        """Nothing to install, but what's left off the server may have changed (a mod only players run,
        added since): noted now, not at the next install, so Manage Mods says why and offers Move to
        players' mods, and the friends' download has it (#134, #144)."""
        with self._noting:  # (a mod taken off the list at this moment stays forgotten: _forget_undone)
            new = copy.deepcopy(self.lock)
            left_out(new, plan)
            listed = {x.key: x.listed_as for x in plan.mods}
            for x in new.mods:  # (installed under its slug before this was noted: one row in Manage Mods)
                x.listed_as = listed.get(x.key) or x.listed_as
            if new.to_dict() == self.lock.to_dict():
                return
            try:
                lockmod.save(self.config.root, new, touch=False)
                self.lock = new  # (once it's saved)
            except OSError as e:
                log.warning("couldn't note which mods are left off the server: %s", e)

    def trim(self, plan: Plan | None) -> None:
        """Leave off the server the mods only players run, that the mod sites didn't say (sides.py)."""
        from . import sides
        try:
            sides.trim(self, plan)
        except Exception as e:  # (never a reason to fail a check: they go on the server, as before)
            log.warning("couldn't work out which mods only players run: %s", e)

    @property
    def mods_dir(self) -> Path:
        """Where the server loads mods from (plugins/ for Paper)."""
        return self.server_dir / self.loader.mods_folder

    def mod_path(self, mod: ModFile) -> Path:
        """Where an installed mod's file is: the mods folder, or for a datapack build the world's
        datapacks folder (the world is made with it the first time the server starts)."""
        if mod.datapack:
            from .world import level_dir
            return level_dir(self.server_dir) / "datapacks" / mod.filename  # (never outside the server)
        return self.mods_dir / mod.filename

    def _off_list(self) -> dict[str, ModFile]:
        """The installed mods that aren't in the mod list any more, by what's noted, or were moved to players' mods."""
        listed, players = {s.label for s in self.config.mods}, self.config.client.only
        return {m.key: m for m in self.lock.mods
                if m.key in players or (m.dependency_of is None and not {m.key, m.listed_as} & listed)}

    def unlisted_mods(self, stay: Collection[str] = ()) -> list[ModFile]:
        """Installed mods that aren't in the mod list any more, or were moved to players' mods: the next start takes them
        off (#610). A quick look at what's noted: whether one is only listed by another name is for the check to say.
        ``stay``: not these."""
        off, players = {k: m for k, m in self._off_list().items() if k not in stay}, self.config.client.only
        while True:  # (a library that an installed mod needs stays with it, as an update keeps it)
            needed = {f"{m.source}:{d}" for m in self.lock.mods if m.key not in off for d in m.dependencies}
            held = [key for key in off if key in needed and key not in players]
            if not held:
                return list(off.values())
            for key in held:
                del off[key]

    def _without(self, keys: Collection[str]) -> Plan:
        """What's installed without these mods, and without what only they needed."""
        return Plan(self.lock.minecraft or "", self.lock.loader or "", self.lock.loader_version).only_new(self.lock, keys, add=False)

    def _go_with(self, keys: Collection[str]) -> set[str]:
        """The installed mods (keys) that go when these do: they themselves, and what only they needed."""
        return {m.key for m in self.lock.mods} - {m.key for m in self._without(keys).mods}

    def asking_for(self, key: str) -> set[str]:
        """The installed mods (keys) that can't do without this one: what needs it, what needs those, and so on."""
        out: set[str] = set()
        todo = [key]
        while todo:
            one = todo.pop()
            more = {m.key for m in self.lock.mods if one in {f"{m.source}:{d}" for d in m.dependencies}} \
                | {m.dependency_of for m in self.lock.mods if m.key == one and m.dependency_of}  # (found on another site)
            todo += more - out
            out |= more
        return out - {key}

    def _for_good(self, off: Collection[str]) -> set[str]:
        """Of the mods that were taken off (``off``), the ones that go for good, without a try: the ones the last start surely
        failed over, or that Remove was pressed again for. Each with the mods that can't do without it and what only they
        needed; any other one is tried first (#659). Not one that was put back: Remove says that it may go."""
        if not self.lock.blamed or not self.didnt_start():
            return set()
        going = self._go_with([m.key for m in self.unlisted_mods([m.key for m in self.lock.mods if m.key not in off or m.key in self.lock.needed])])
        over = {x for key in going & set(self.lock.blamed) for x in (key, *self.asking_for(key))}
        return self._go_with(over & going & set(off))

    def _surely_off(self) -> set[str]:
        """The mods (keys) that go without asking their site: moved to Players, taken off with Remove, or put back since. Not that
        one while the list has a name that isn't known to be another mod's: it may be the same mod, added again (#650)."""
        lock, players = self.lock, self.config.client.only
        named = {x for m in [*lock.mods, *lock.players] for x in (m.key, m.listed_as)} \
            | {*lock.skipped, *lock.left_out_as, *lock.left_out_as.values()}
        unsure = {s.label: s.source for s in self.config.mods if s.label not in named}
        return {k for k, m in self._off_list().items() if k in players or k in (*lock.taken_off, *lock.needed)
                and not any(source == m.source and self._found.get(label, k) == k for label, source in unsure.items())}

    def without_broken(self) -> Plan | None:
        """What's installed without the mods that go for good (None: there's none), which is done first: neither a try nor an
        update can work with one of those there."""
        return self._plan_without(self._for_good(self._surely_off()))

    def without_unlisted(self) -> Plan | None:
        """What's installed without the mods that the owner took off, for when no check can say what all the others would
        be (#650): the ones that go for good; or else the ones that weren't tried yet; or else the ones that were put back, while
        the server starts. None: there's none, or it was tried (once is enough, until something else has changed)."""
        broken, sure = self.without_broken(), self._surely_off()
        if broken is not None:
            return broken
        plan = self._plan_without(sure - set(self.lock.needed)) or (None if self.didnt_start() else self._plan_without(sure))
        return plan if plan is not None and plan.fingerprint not in self.lock.failed_plans else None

    def _plan_without(self, keys: Collection[str]) -> Plan | None:
        lock, players = self.lock, self.config.client.only
        off = self.unlisted_mods([m.key for m in lock.mods if m.key not in keys])
        if not off:
            return None
        plan = self._without([m.key for m in off])
        # (what's left off the server already is as it was noted)
        plan.players, plan.dropped = lock.players, [
            Blocker(k, lock.client_only.get(k, k), why, False, client_only=k in lock.client_only, config=lock.left_out_as.get(k))
            for k, why in lock.skipped.items()] + [now_players(m.key, m.name, m.listed_as) for m in off if m.key in players]
        return plan

    def took_off(self, *names: str) -> None:
        """Remove or Move to Players was pressed for these mods (their keys, or as the mod list had them): it's tried
        without them, whatever came of that before."""
        keys = [m.key for m in self.lock.mods if {m.key, m.listed_as} & set(names)]
        self._note(taken_off=list(dict.fromkeys([*self.lock.taken_off, *keys])), needed=[k for k in self.lock.needed if k not in keys])
        plan = self._plan_without(self._surely_off() - set(self.lock.needed))
        if plan is not None:
            self._note(failed_plans={k: v for k, v in self.lock.failed_plans.items() if k != plan.fingerprint})

    def take_off_again(self, key: str) -> bool:
        """Remove was pressed for a mod that's off the list already, or that only such ones need: whether it goes with the next
        start. For good if it was tried without them and they were put back, as after a start that surely failed over it,
        whatever that one's words were (#650). Only this one: not all that are off the list (#659)."""
        off = {key, *self.asking_for(key)} & set(self._off_list())
        tried = bool(off) and off <= set(self.lock.needed)
        self.took_off(*off)
        if key not in self._go_with([m.key for m in self.unlisted_mods([m.key for m in self.lock.mods if m.key not in self._surely_off()])]):
            return False
        if tried:
            self._note(didnt_start=self._starts_with(), blamed=[*(self.lock.blamed if self.didnt_start() else []), key])
        return True

    def _still_there(self, keys: Collection[str]) -> list[str]:
        """The names of the mods (``keys``) that were taken off and are still there, or there again."""
        return [m.name for k, m in self._off_list().items() if k in keys]

    def _starts_with(self) -> list[str]:
        """What a start is tried with: what's installed, and the owner's own mod files."""
        return [installed(self.lock).fingerprint, *self.unmanaged_jars()]

    def didnt_start(self) -> bool:
        """Whether the last start failed over what's there now: then nothing that works is lost with a mod that it failed
        over, and that one isn't put back when the server doesn't start without it either (#650)."""
        return self.lock.didnt_start == self._starts_with()

    def _note_start(self, over: Collection[str] | None = None) -> None:
        """A start with what's installed begins, or it failed over a mod: ``over``, the files that were to blame."""
        off = self._off_list()
        self._note(didnt_start=[] if over is None else self._starts_with(), blamed=[m.key for m in self.lock.mods if m.filename in (over or ())],
                   needed=[k for k in self.lock.needed if k in off])

    def _note(self, **notes: list[str] | dict[str, str]) -> None:
        with self._noting:
            if all(getattr(self.lock, k) == v for k, v in notes.items()) or self.journal_path.exists():
                return  # (an update's note has the lock file as it was)
            for k, v in notes.items():
                setattr(self.lock, k, v)
            try:
                lockmod.save(self.config.root, self.lock, touch=False)
            except OSError as e:  # (then a mod that's taken off comes back, as after an update)
                log.warning("couldn't note how the server's start went, or what was taken off: %s", e)

    def gone_mods(self) -> list[ModFile]:
        """The installed mods (in the lock file) whose file isn't there any more: deleted or moved by hand. An update
        check doesn't see it (it compares versions), and putting it back unasked would undo what someone did."""
        return [m for m in self.lock.mods if not self.mod_path(m).is_file()]

    def put_back(self, keys) -> list[str]:
        """Put the files of these installed mods back (the same builds), with the mods they need whose file is gone
        too; returns their names. Only what's gone is written."""
        gone = {m.key: m for m in self.gone_mods()}
        todo, wanted = [k for k in keys if k in gone], []
        while todo:
            mod = gone.pop(todo.pop(0), None)
            if mod is not None:
                wanted.append(mod)
                todo += [f"{mod.source}:{d}" for d in mod.dependencies]
        for mod in wanted:
            dest = self.mod_path(mod)
            dest.parent.mkdir(parents=True, exist_ok=True)
            local = self._local_copy(mod)  # (one downloaded by hand: still in its folder)
            if local is not None:
                shutil.copy2(local, dest)
            elif mod.manual:
                raise ManualDownloadRequired([mod], self.config.manual_dir)
            elif self.mod_files is None or not self.mod_files.copy_to(mod.sha1, dest):
                if not mod.url:  # (a mod found in the folder, not downloaded by Craft Conductor)
                    raise UpgradeError(f"Craft Conductor doesn't know where {mod.name} came from: add its file again on the Mods page")
                self.http.download(mod.url, dest, sha1=mod.sha1, sha512=mod.sha512, sha256=mod.sha256)
            log.info("put back %s %s: its file was gone from the mods folder", mod.name, mod.version_number)
        return [m.name for m in wanted]

    def unmanaged_jars(self) -> list[str]:
        mods_dir = self.mods_dir
        if not mods_dir.is_dir():
            return []
        managed = {m.filename for m in self.lock.mods}
        return sorted(p.name for p in mods_dir.glob("*.jar") if p.name not in managed and not pinghelper.is_helper(p.name))

    def unverified_jars(self) -> list[str]:
        """The jars there that nothing says work on another Minecraft. Not a modpack's own while the pack is updated
        (packupdate.Change): its new version has others for them, or takes them off (#722)."""
        jars = self.unmanaged_jars()
        if not jars or not getattr(self, "settings_before", None):
            return jars
        yours = {Path(x).name for x in ownfiles.own_files(self)}
        return [x for x in jars if x in yours]

    def disabled_jars(self) -> list[str]:
        """Jars switched off by hand (``.jar.disabled``): the server doesn't load them."""
        mods_dir = self.mods_dir
        return sorted(p.name[:-len(".disabled")] for p in mods_dir.glob("*.jar.disabled")
                      if not pinghelper.is_helper(p.name)) if mods_dir.is_dir() else []

    def set_jar(self, name: str, action: str, is_off: bool = False) -> str:
        """Switch a jar added by hand off (renamed to .jar.disabled) or on, or remove it. Only
        jars actually in the folder, and not ones craft-conductor manages, can be named. ``is_off``: the one
        that's switched off is meant (there can be one of each)."""
        managed = {m.filename for m in self.lock.mods}
        on, off = set(self.unmanaged_jars()), set(self.disabled_jars())
        if name in managed and not is_off:
            raise UpgradeError(f"{name} is managed by Craft Conductor: remove it from the list instead")
        if name not in (off if is_off else on | off):
            raise UpgradeError(f"there's no {name} in the {self.mods_dir.name} folder")
        path, disabled = self.mods_dir / name, self.mods_dir / (name + ".disabled")
        if action != "remove" and path.exists() and disabled.exists():  # (Linux and macOS would write over the other one)
            raise UpgradeError(f"{name} is in the {self.mods_dir.name} folder twice, on and switched off: "
                               "remove or rename one of the two first")
        if action == "disable" and name in on:
            path.rename(disabled)
            return f"{name} switched off (from the next restart)"
        if action == "enable" and name in off:
            disabled.rename(path)
            return f"{name} switched on (from the next restart)"
        if action == "remove":
            (disabled if is_off or name not in on else path).unlink()
            ownfiles.settle(self)  # (put there again by hand, it's the owner's)
            return f"{name} removed"
        raise UpgradeError("nothing to do")

    # --------------------------------------------------------------- running
    def eula_accepted(self) -> bool:
        eula = self.server_dir / "eula.txt"
        return eula.exists() and "eula=true" in eula.read_text().replace(" ", "").lower()

    def launch_argv(self, lock: Lock | None = None, java: str | None = None) -> list[str]:
        lock = lock or self.lock
        if not lock.installed:
            raise UpgradeError("nothing is installed yet - run `craft-conductor update` first")
        java = java or self.java.select(lock.java_major or 8)
        mem = self.config.server.memory
        if mem == "auto":
            from .setup import suggested_memory_gb
            mem = f"{suggested_memory_gb()}G"
        gc = []
        if self.config.server.aikar_flags:
            from .jvmflags import aikar
            from .stats import heap_bytes
            gc = aikar(heap_bytes(mem, 4))
        return [java, f"-Xms{mem}", f"-Xmx{mem}", *gc, *CONSOLE_UTF8, NO_SCREEN, *self.config.server.jvm_args, *lock.launch]

    def new_process(self, lock: Lock | None = None) -> ServerProcess:
        s = self.config.server
        return ServerProcess(self.launch_argv(lock), self.server_dir, echo=self.echo, on_line=self.on_line,
                             cpu_cores=s.cpu_cores, priority=s.priority)

    def no_more_starts(self) -> None:
        """Once this returns, no Minecraft is started any more, and one that was is known (``on_process``): for whoever
        closes, so that a start under way doesn't leave one running with nothing looking after it (#619)."""
        with self._launching:
            self.closing = True

    def forget_last_start(self) -> None:
        """What a start that failed leaves for the Dashboard to explain: never the one before's (#625)."""
        self.last_start_lines: list[str] = []   # what Minecraft said
        self.last_start_since = float("inf")    # crash reports written after this are its own (diagnose.last_report)
        self.last_start_ended = False           # Minecraft ended by itself before it was up (#620)
        self.last_start_cause = ""              # what was wrong, as the Dashboard has it (explain.py)

    def met_something_else(self) -> bool:
        """Whether the last start failed over what no mod has a part in: a taken port, too little memory, a full disk, the
        EULA (#675)."""
        return self.last_start_cause in ("port", "server-ip", "memory", "eula") or any(map(_NO_ROOM.search, self.last_start_lines))

    def start_server(self, lock: Lock | None = None) -> ServerProcess:
        self.forget_last_start()
        if not self.eula_accepted():
            raise UpgradeError(f"the Minecraft EULA has not been accepted ({self.server_dir / 'eula.txt'}); "
                               "run `craft-conductor init --accept-eula` or set eula=true yourself")
        self.check_left_running()
        proc = self.new_process(lock)
        proc.minecraft = (lock or self.lock).minecraft
        from .diagnose import diagnose, last_report
        proc.reports_since = self.last_start_since = last_report(self.server_dir)
        pinghelper.sync(self, lock)  # (before the start: mods load only then)
        leftover.hear_ctrl_c()
        if lock is None:
            self._note_start()
        with self._launching:
            if self.closing:
                raise ClosingDown()
            proc.start()
            if proc.proc is not None:
                leftover.note(self.config.state_dir, self.server_dir, proc.proc.pid)
                self.java.lease(proc.argv[0], proc.proc.pid)  # (its Java isn't removed while it runs)
            if self.on_process:
                self.on_process(proc)
        if not proc.wait_ready(self.config.server.startup_timeout):
            if self.closing:  # (it was stopped: nothing is wrong with it)
                proc.stop(self.config.server.stop_timeout)
                self.ended(proc)
                raise ClosingDown()
            self.last_start_ended = proc.ended_by_itself()
            lines = proc.tail(400)
            self.last_start_lines = lines  # (the Dashboard explains what went wrong from these)
            from .explain import explain, over_a_mod, over_which_mods
            used = lock or self.lock
            old_java = (self.config.java_version or 99) < (used.java_major or 8)  # (picked by hand: it's not a mod's fault)
            if lock is None and self.last_start_ended and over_a_mod(lines, self.server_dir, self.lock.mods, proc.reports_since, old_java):
                self._note_start(over_which_mods(lines, self.server_dir, self.lock.mods))
            proc.stop(self.config.server.stop_timeout)
            self.ended(proc)
            self.last_diagnosis = diagnose(lines, self.server_dir, used.mods, since=proc.reports_since)
            # What the Dashboard says, and never a mod that it doesn't blame (#624); then what Minecraft said about it.
            problem = explain(lines, self.server_dir, used.mods, since=proc.reports_since, kind="start", java_auto=old_java)
            tail, why = "\n".join(lines[-20:]), ""
            if problem:
                self.last_start_cause = problem["cause"]
                why = problem["title"]
                log.error("%s", why)
                tail = "\n".join([x for x in problem["evidence"].split("\n") if x not in tail] + [tail])
            raise UpgradeError(f"server did not finish starting{('. ' + why) if why else ''}:\n{tail}")
        self.last_diagnosis = None
        # Minecraft (1.21.9 and newer) writes a secret of its own into server.properties as it starts.
        from .properties import SECRET_KEYS, read_properties
        props = self.server_dir / "server.properties"
        if any(read_properties(props).get(key) for key in SECRET_KEYS):
            private.protect(props)
        return proc

    def countdown(self, proc: ServerProcess, reason: str, stopping: bool = False) -> None:
        """The in-game warnings before a restart (or a stop: ``stopping``), at Settings' warning minutes."""
        steps = self.config.updates.warn_minutes
        for i, minutes in enumerate(steps):
            if not proc.running:
                return
            proc.say(f"Server {'stopping' if stopping else 'restarting'} in {minutes} minute{'s' if minutes != 1 else ''}: {reason}")
            nxt = steps[i + 1] if i + 1 < len(steps) else 0
            self.sleep((minutes - nxt) * 60)
        proc.say("Stopping now!" if stopping else "Restarting now!")

    # --------------------------------------------------------------- staging
    def _local_copy(self, mod: ModFile) -> Path | None:
        """A verified copy of ``mod`` already on disk (installed, or dropped in by hand)."""
        places = [self.mod_path(mod)]
        if mod.manual and self.config.manual_dir:
            places.append(self.config.manual_dir / mod.filename)
        installed = next((m for m in self.lock.mods if m.key == mod.key), None)
        for path in places:
            if not path.is_file():
                continue
            if mod.sha1:
                if sha1_file(path) == mod.sha1.lower():
                    return path
            elif mod.manual or (installed and installed.version_id == mod.version_id):
                return path
        return None

    def missing_manual(self, plan: Plan) -> list[ModFile]:
        """Mods in ``plan`` that must be downloaded by hand and haven't been yet."""
        return [m for m in plan.mods if m.manual and self._local_copy(m) is None]

    def stage(self, plan: Plan, changes: Changes) -> Staged:
        files = {m.key: (m.filename, m.sha1) for m in self.lock.mods}
        if changes.only_off and all(files[m.key] == (m.filename, m.sha1) for m in plan.mods):
            if self.staging_dir.exists():
                rmtree(self.staging_dir)
            return Staged(self.staging_dir, "", self.lock.java_major, None, only_off=True)  # (no site is asked for anything)
        missing = self.missing_manual(plan)
        if missing:
            if self.config.manual_dir:
                self.config.manual_dir.mkdir(parents=True, exist_ok=True)
            raise ManualDownloadRequired(missing, self.config.manual_dir)
        info = self.mojang.info(plan.minecraft)
        self._report("java")
        java = self.java.select(info.java_major)
        if self.staging_dir.exists():
            rmtree(self.staging_dir)
        mods_out = self.staging_dir / "mods"
        mods_out.mkdir(parents=True)

        self._report("mods", 0, len(plan.mods))
        for done, mod in enumerate(plan.mods, 1):
            local = self._local_copy(mod)
            if local:
                shutil.copy2(local, mods_out / mod.filename)
            elif self.mod_files is not None and self.mod_files.copy_to(mod.sha1, mods_out / mod.filename):
                log.info("%s %s was already downloaded", mod.name, mod.version_number, extra=ONE_OF_MANY)
            else:
                log.info("downloading %s %s", mod.name, mod.version_number, extra=ONE_OF_MANY)
                self.http.download(mod.url, mods_out / mod.filename, sha1=mod.sha1, sha512=mod.sha512, sha256=mod.sha256)
            self._report("mods", done, len(plan.mods))

        runtime = None
        if changes.runtime:
            rt_dir = self.staging_dir / "runtime"
            rt_dir.mkdir()
            log.info("installing %s %s for Minecraft %s", self.loader.name, plan.loader_version, plan.minecraft)
            self._report("runtime")
            try:
                runtime = self.loader.install(plan.minecraft, plan.loader_version, rt_dir, java)
            except HttpError as e:
                held = self.config.server.loader_version
                if e.status not in (400, 404) or not held or held != plan.loader_version or held not in e.url:
                    raise
                if self.loader.name == "fabric" and version_key(held) < version_key("0.12"):  # (its site has the file for servers since then, #851)
                    raise UpgradeError(f"Fabric {held} is too old to be set up here (the oldest that works is 0.12): choose another version of "
                                       "the modpack, or change loader_version in craft-conductor.toml") from e
                name = LOADER_NAMES.get(self.loader.name, self.loader.name)  # (a modpack's build that was taken down, #734; Fabric's site says 400)
                raise UpgradeError(f"{name} {held} isn't available any more: choose another version of the modpack, or change "
                                   "loader_version in craft-conductor.toml") from e
        return Staged(self.staging_dir, java, info.java_major, runtime)

    def mod_problems(self, staged: Staged, plan: Plan) -> list:
        """What the mod loader would refuse in the staged mods, with the server's own files
        (modcheck.py): checked before anything changes."""
        from . import modcheck
        if self.loader.name not in modcheck.LOADERS:
            return []
        ready = [p for m in plan.mods if not m.datapack and (p := self.mod_path(m)).is_file()] if staged.only_off else \
            sorted((staged.dir / "mods").glob("*.jar"))
        # (your own file by the name of one of these is switched off, and what an earlier update left goes: apply)
        coming = {p.name for p in [*ready, *ownfiles.left_behind(self), *ownfiles.other_builds(self, plan)]}
        files = ready + [self.mods_dir / n for n in self.unmanaged_jars() if n not in coming]
        mods, complete = [], True
        for path in files:
            try:
                mods += modcheck.read_file(path, self.loader.name)
            except OSError:
                complete = False
        problems = modcheck.check(mods, loader=self.loader.name, minecraft=plan.minecraft, loader_version=plan.loader_version,
                                  java_major=staged.java_major, side="server", complete=complete)
        if problems and self.config.modpack is not None:
            from .packupdate import pack_files
            own, left_out = pack_files(self.config.root, plan.mods, self.mods_dir)
            if own:
                def file_of(name: str) -> str:  # (what's inside a mod's file is part of it, #822)
                    return name.split("/", 1)[0]
                givers: dict[str, set[str]] = {}
                for info in mods:
                    for mod_id in (info.id, *info.provides):
                        givers.setdefault(mod_id, set()).add(file_of(info.file))
                # A modpack's own mods are its maker's to check (as on the setup page: filecheck.pack_own).
                problems = [p for p in problems
                            if not (file_of(p.file) in own and givers.get(p.needs, set()) <= own
                                    and not (left_out and p.kind == "missing"))]
        return problems

    def _asked_for(self, plan: Plan, problems: list) -> list[str]:
        """Of the mods that ``plan`` takes off because the owner did, the ones that these problems come of: a file that stays
        asks for that mod, or for one that it needed. The others weren't in the way: they go with the next update (#735)."""
        from . import modcheck
        stay, wanted, needed = {x.key for x in plan.mods}, {p.needs for p in problems}, set()
        for mod in self.lock.mods:
            if mod.key in stay or mod.datapack:
                continue
            try:
                ids = {x for info in modcheck.read_file(self.mod_path(mod), self.loader.name) for x in (info.id, *info.provides)}
            except OSError:  # (gone, or damaged: it's no use to any)
                continue
            if wanted & ids:
                needed |= {mod.key, *self.asking_for(mod.key)}
        return [key for key in self.off_in(plan) if key in needed]

    def _swap(self, staged: Staged, plan: Plan) -> Lock:
        server = self.server_dir
        mods_dir = self.mods_dir
        mods_dir.mkdir(parents=True, exist_ok=True)
        stay = {m.key for m in plan.mods} if staged.only_off else set()
        for old in self.lock.mods:
            if old.key not in stay:
                private.unlink_patiently(self.mod_path(old))
        for mod in plan.mods if not staged.only_off else ():
            dest = self.mod_path(mod)
            dest.parent.mkdir(parents=True, exist_ok=True)  # (a datapack's: the world may not exist yet)
            shutil.copy2(staged.dir / "mods" / mod.filename, dest)

        new = copy.deepcopy(self.lock)
        if staged.runtime:
            rt_dir = staged.dir / "runtime"
            for name in set(self.lock.runtime_files) | set(staged.runtime.files):
                _remove(server / name)
            for name in staged.runtime.files:
                shutil.move(str(rt_dir / name), str(server / name))
            # Forge/NeoForge generate this for the user to edit; never overwrite theirs.
            jvm_args = rt_dir / "user_jvm_args.txt"
            if jvm_args.exists() and not (server / "user_jvm_args.txt").exists():
                shutil.copy2(jvm_args, server / "user_jvm_args.txt")
            new.launch = staged.runtime.launch
            new.runtime_files = staged.runtime.files
        new.minecraft = plan.minecraft
        new.loader = plan.loader
        new.loader_version = plan.loader_version
        new.java_major = staged.java_major
        new.mods = [copy.copy(m) for m in plan.mods]
        new.didnt_start, new.blamed = [], []
        left_out(new, plan)
        return new

    # --------------------------------------------------------------- upgrade
    def _no_room_for_backup(self) -> str | None:
        """Why the backup before an update won't fit on the disk (None: it will, or there's nothing to go by).
        Its size is about the newest backup's, with some to spare (the world grows, and Minecraft still has to
        save it). Asked after the update's files are downloaded, so they count too."""
        from .safearchive import free_bytes, size_words
        try:
            backups = backup.list_backups(self.config.backups.dir)
            newest = backups[-1].stat().st_size if backups else 0
            empty = not (self.server_dir.exists() and any(self.server_dir.iterdir()))
        except OSError:
            return None
        if not newest or empty:
            return None
        needed = int(newest * 1.1) + (64 << 20)
        free = free_bytes(self.config.backups.dir)
        if free is None or free >= needed:
            return None
        return (f"there isn't room for the backup before it: it needs about {size_words(needed)} and the disk has "
                f"{size_words(free)} free. Free some space, or keep fewer backups")

    def apply(self, plan: Plan, server: ServerProcess | None = None, restart: bool = False,
              verify: bool | None = None, make_backup: bool = True, prepare=None) -> Result:
        """Apply ``plan``. If ``server`` is running it is stopped first.

        Without ``make_backup`` (a throwaway copy of a server, see rehearsal.py) no backup is made, and
        a failed update isn't put back.

        ``prepare`` is called once the backup is made, before the new files go in: other changes to
        the server folder that belong to this update (a modpack's new config files: packupdate.py),
        put back with the rest when it fails.

        With ``restart`` the upgraded (or rolled back) server is left running and
        returned in :attr:`Result.process`. Not when only mods come off that go for good (``_for_good``): they
        stay off, and starting it is the caller's.
        """
        if make_backup and not (server is not None and server.running):
            try:
                self.recover()  # (an earlier update cut off half-way is put right first)
            except UpgradeError as e:
                return Result(False, str(e), server)
        changes = plan.changes(self.lock)
        if changes.minecraft and self.lock.installed and plan.minecraft != self.lock.minecraft:
            left = {p.name for p in [*ownfiles.left_behind(self), *ownfiles.other_builds(self, plan)]}
            local = [x for x in self.unverified_jars() if x not in left]
            if local:
                return Result(False, "Minecraft compatibility is unverified for local files: " + ", ".join(local)
                              + ". Identify or disable them on the Mods page before upgrading.", server)
        if changes.empty and prepare is None:
            return Result(True, "already up to date", server)
        old_mc = self.lock.minecraft
        new_mc = plan.minecraft  # (each blank one word: the page translates the title, #500)
        title = ((f"Minecraft {old_mc} -> {new_mc}" if old_mc else f"Minecraft (new install) -> {new_mc}") if changes.minecraft
                 else f"mod updates for Minecraft {new_mc}")
        will_boot = restart or (self.config.updates.verify_boot if verify is None else verify)
        if will_boot and not self.eula_accepted():
            return Result(False, "the Minecraft EULA has not been accepted; run `craft-conductor init --accept-eula`", server)

        try:
            staged = self.stage(plan, changes)
        except Exception as e:
            # Nothing has been touched yet; the running server keeps running.
            return Result(False, f"could not prepare update ({title}): {e}", server, error=e)
        for_good = staged.only_off and prepare is None and make_backup and not (server is not None and server.running) \
            and {m.key for m in changes.removed} <= self._for_good(self._off_list())
        if for_good:  # (nothing here works that could be put back: the start after this one says what's wrong with the rest)
            will_boot = restart = False
        problems = [] if for_good else self.mod_problems(staged, plan)
        if problems:  # (the loader would refuse to start: nothing is changed, the server keeps running)
            rmtree(self.staging_dir, ignore_errors=True)
            self.mods_back()
            off = [k for k in self._asked_for(plan, problems) if k not in self.lock.needed]
            self._note(needed=list(dict.fromkeys([*self.lock.needed, *off])))  # (as when it's tried and undone, #610)
            reason = "\nalso: ".join(p.text for p in problems[:3])  # (a line each, which the page translates)
            more = f"\n(and {len(problems) - 3} more)" if len(problems) > 3 else ""
            refused = (f"could not prepare update ({title}): the mods wouldn't start together: {reason}{more}\n"
                       "Change the version of a mod, or remove it, in Manage Mods.")
            stays = self._still_there(off)
            if stays:  # (said now: from here on it stays with every update, #657)
                self.notifier.send(f"{refused}\n{still_there(stays)}")
            return Result(False, refused, server, stays=stays)

        no_room = self._no_room_for_backup() if make_backup else None
        if no_room:  # (before players are warned: an update that can't be made doesn't kick them, #310)
            rmtree(self.staging_dir, ignore_errors=True)
            message = f"Update not done ({title}): {no_room}. Nothing was changed, and the server kept running."
            log.error("%s", message)
            return Result(False, message, server)

        was_running = server is not None and server.running
        if was_running:
            self.countdown(server, title)
            server.stop(self.config.server.stop_timeout)
            self.ended(server)

        archive = None
        # A first install with no world yet has only the setup's own files: its backup is only for
        # putting them back if the install fails, and goes once it worked (not listed as a backup).
        worth_keeping = self.lock.installed or any(self.server_dir.glob("*/level.dat"))
        try:
            self._backing_up = make_backup
            worlds = self._worlds()[0] if make_backup else ""  # (before the backup: that can take minutes)
            if make_backup and self.server_dir.exists() and any(self.server_dir.iterdir()):
                label = (f"before-install-{plan.minecraft}" if not old_mc else f"before-mod-updates-{plan.minecraft}"
                         if old_mc == plan.minecraft else f"before-{old_mc}-to-{plan.minecraft}")
                archive = backup.create(self.server_dir, self.config.backups.dir, label, self.config.backups.exclude)
                from . import snapshots
                snapshots.record(archive, self)
                if worth_keeping and not changes.only_off:  # (that one's: once it's known whether the backup stays, #675)
                    backup.send_copies(archive, self.config.backups, self.config.root)
            left = ownfiles.left_behind(self)
            going = {m.filename for m in (changes.removed if staged.only_off else self.lock.mods)}
            coming = self._coming(plan)
            in_the_way = ownfiles.in_the_way(self, coming) + [
                p for p in ownfiles.in_place_of_a_mods(self) if p.name in going]
            maybe = [p for p in ownfiles.other_builds(self, plan) if p not in in_the_way  # (nor the very file that comes)
                     and sha1_file(p) != coming.get(p.name, "").lower()]
            if make_backup:
                self._journal_begin(title, archive, plan, worlds)
        except Exception as e:
            # Nothing in the server folder has changed: start the old version again.
            self._backing_up = False
            rmtree(self.staging_dir, ignore_errors=True)
            full = isinstance(e, OSError) and e.errno == errno.ENOSPC
            message = (f"Update not done ({title}): the backup before it couldn't be made"
                       + (" because the disk is full; free some space, or keep fewer backups" if full else f": {e}")
                       + ". Nothing was changed.")
            log.error("%s", message)
            proc = None
            if (restart or was_running) and self.lock.installed:
                try:
                    proc = self.start_server()
                except Exception as e2:
                    message += f"\nThe server also failed to start again: {e2}"
            self.notifier.send(message)
            return Result(False, message, proc)
        finally:
            self._backing_up = False  # (from here on its note says so)

        proc = None
        try:
            self.server_dir.mkdir(parents=True, exist_ok=True)
            for path in left:
                path.unlink(missing_ok=True)
            aside = [ownfiles.put_aside(path).name for path in in_the_way]
            maybe = [ownfiles.put_aside(path, taken=False).name for path in maybe]
            if prepare is not None:
                prepare()
            new_lock = self._swap(staged, plan)
            if make_backup and changes.minecraft:
                from . import worldtools
                worldtools.note_update(self.config.state_dir, self.server_dir, old_mc, new_mc)
            if will_boot:
                self._report("boot")
                proc = self.start_server(new_lock)
                if not restart:
                    proc.stop(self.config.server.stop_timeout)
                    self.ended(proc)
                    proc = None
            new_lock.failed_plans.pop(plan.fingerprint, None)
            self.put_off.discard(plan.fingerprint)
            here = {x.key for x in new_lock.mods}
            new_lock.undone = {k: v for k, v in new_lock.undone.items() if v[0] not in here}
            lockmod.save(self.config.root, new_lock)
            self.lock = new_lock  # (once it's saved: one that can't be is undone, by the list from before)
        except Exception as e:
            if isinstance(e, ClosingDown):
                log.info("Craft Conductor is closing: the update isn't finished, and is taken back")
            else:
                log.exception("update failed; rolling back")
            if proc is not None and proc.running:
                proc.stop(self.config.server.stop_timeout)
                self.ended(proc)
            return self._rollback(plan, title, e, archive, (restart or was_running) and make_backup, prepare is None)
        finally:
            rmtree(self.staging_dir, ignore_errors=True)
        self._journal_end()  # (the new lock file is saved: the update is done)

        if archive is not None and not worth_keeping:
            if backup.discard(archive):
                log.info("the install worked, so the copy of the setup's files made before it (%s) was removed: "
                         "it was only there to put them back if the install failed", archive.name)
            archive = None
        elif archive is not None and changes.only_off:
            backup.send_copies(archive, self.config.backups, self.config.root)
        backup.prune(self.config.backups.dir, self.config.backups.keep)
        lines = "\n".join(changes.summary(minecraft=False))  # (the title says Minecraft's version: once, #555)
        said, kept = f"Updated: {title}\n{lines}" if lines else f"Updated: {title}", []
        stays = self._still_there(self.lock.needed)
        if stays:
            kept.append(still_there(stays))
        if aside:
            kept.append(ownfiles.same_name(aside))
        if maybe:
            kept.append(ownfiles.another_build(maybe))
        self.notifier.send("\n".join([said, *kept]))
        return Result(True, f"updated: {title}", proc, archive, aside=aside, maybe=maybe, stays=stays)

    def _rollback(self, plan: Plan, title: str, error: Exception, archive: Path | None,
                  restart: bool, mods_only: bool = True) -> Result:
        self.mods_back()  # (first: the ones that were to go with it stay, and the old version isn't tried without them)
        reason, own, kept = failure_reason(error), [], []
        changes, tried = plan.changes(self.lock), not isinstance(error, OSError)
        # (a taken port, no memory or a full disk says nothing about the mods that were taken off: they aren't kept for it)
        met_something_else = self.met_something_else()
        off = self.off_in(plan) if tried and not met_something_else else []
        # (needed, for sure, only if nothing else was different: or else it's tried on its own first, #750)
        needed = off if changes.only_off else [k for k in off if k in self.lock.needed]
        put_off = changes.only_off and met_something_else
        if put_off:
            self.put_off.add(plan.fingerprint)  # (the next start tries it again, #675)
        if isinstance(error, PermissionError):
            error = UpgradeError(reason)
        if archive:
            from . import snapshots
            try:
                own = snapshots.undo_update(archive, self)
            except Exception as e:
                # The note about this update stays, so the next start puts the backup back first.
                message = (f"Update failed ({title}): {error}\nPutting the backup {archive.name} back failed too: {e}\n"
                           "The server wasn't started. If the disk is full, free some space; then start the server: "
                           "Craft Conductor puts the backup back first.")
                log.error("%s", message)
                # (its "worlds" stays as it was before the update: what the update's start wrote counts as changed too)
                try:  # (the reason goes into the lock file once the backup is back)
                    self._journal_write({**json.loads(private.read_text(self.journal_path)), "error": reason, "needed": needed,
                                         **({"plan": ""} if put_off else {})})
                except (OSError, ValueError, TypeError):
                    pass
                self.notifier.send(message)
                return Result(False, message, None, archive)
        if isinstance(error, ClosingDown):  # (nothing is wrong with the update: it isn't kept from being tried again)
            self._journal_end()
            message = f"Update not done ({title}): Craft Conductor is closing. Nothing was changed."
            result = Result(False, message, None, archive, added=own)
            log.info("%s", result.text)
            return result
        # Remember this exact combination so it is not retried until something changes.
        # (none: it's what's installed, with other files of the modpack's own. A mod that's taken off goes once its file can.)
        if not (put_off or changes.empty) and (tried or not changes.only_off):
            self.lock.failed_plans[plan.fingerprint] = reason
        self._note_undone(self._new_in(plan), needed)
        lockmod.save(self.config.root, self.lock, touch=False)
        self._journal_end()
        if archive and changes.only_off:
            if put_off and not self.journal_path.exists():  # (it's back in place: one more for each start with the port taken
                backup.discard(archive)                     # would push older ones out)
                archive = None
            else:
                backup.send_copies(archive, self.config.backups, self.config.root)
        message = f"Update failed and was rolled back ({title}): {error}"
        proc = None
        if archive and mods_only and len(needed) < len(off):
            proc = self._try_without([k for k in off if k not in needed], restart)
        stays = self._still_there([k for k in off if k in self.lock.needed])
        if restart and proc is None and self.lock.installed:
            try:
                proc = self.start_server()
            except Exception as e:
                message += f"\nThe previous version also failed to start: {e}"
        if stays:
            kept.append(still_there(stays))
        if own:
            kept.append(ownfiles.added_since(own))
        self.notifier.send("\n".join([message, *kept]))
        return Result(False, message, proc, archive, added=own, stays=stays, error=error)

    def _try_without(self, off: list[str], restart: bool) -> ServerProcess | None:
        """An update failed that also took these mods off, as the owner did: whether the server needs them only shows
        without the update (#750). They go now, or are noted as needed; the server that runs since, if it does."""
        plan = self._plan_without(off)
        if plan is None:
            return None
        if plan.fingerprint in self.lock.failed_plans:  # (that was tried before)
            self._note(needed=list(dict.fromkeys([*self.lock.needed, *off])))
            return None
        return self.apply(plan, restart=restart, verify=True).process

    # ---------------------------------------------------------------- import
    def import_existing(self) -> tuple[list[ModFile], list[str]]:
        """Identify jars already in ``mods/`` on Modrinth so craft-conductor can manage them.

        Returns the identified mods (now recorded in the lock) and the unrecognised file names.
        """
        from .mods.modrinth import ModrinthProvider

        modrinth = self.providers.get("modrinth") or ModrinthProvider(self.http)
        mods_dir = self.mods_dir
        jars = {sha1_file(p): p for p in sorted(mods_dir.glob("*.jar"))
                if not pinghelper.is_helper(p.name)} if mods_dir.is_dir() else {}
        found = modrinth.identify(list(jars))
        identified, unknown = [], []
        for sha1, path in jars.items():
            version = found.get(sha1)
            if not version:
                unknown.append(path.name)
                continue
            project = modrinth.project(version["project_id"])
            identified.append(ModFile(
                key=project.key, source="modrinth", project_id=project.id, name=project.name,
                version_id=version["id"], version_number=version["version_number"],
                filename=path.name, url="", sha1=sha1,
            ))
        known = {m.key for m in self.lock.mods}
        self.lock.mods += [m for m in identified if m.key not in known]
        if self.lock.minecraft is None and self.config.server.minecraft != "latest":
            self.lock.minecraft = self.config.server.minecraft
        self.lock.loader = self.lock.loader or self.config.server.loader
        lockmod.save(self.config.root, self.lock)
        return identified, unknown


def _remove(path: Path) -> None:
    if path.is_dir() and not path.is_symlink():
        rmtree(path)
    elif path.exists() or path.is_symlink():
        private.unlink_patiently(path)
