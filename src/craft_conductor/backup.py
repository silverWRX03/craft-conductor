"""Snapshots of the server directory, used for manual restores and automatic rollback."""

from __future__ import annotations

import errno
import filecmp
import gzip
import hashlib
import io
import itertools
import json
import logging
import os
import re
import shutil
import tarfile
import threading
import time
import zlib
from datetime import datetime
from pathlib import Path, PurePosixPath
from typing import Callable, Iterable

from . import lockbox, parts, private, safearchive
from .config import STATE_DIR
from .livefiles import LiveFile
from .properties import read_properties, write_properties
from . import removal
from .removal import rmtree

log = logging.getLogger(__name__)

SUFFIX = ".tar.gz"
MAX_RESTORE_BYTES = 1 << 40        # unpacked; the disk's free space decides first
MAX_RESTORE_MEMBERS = 2_000_000    # (a big web map can be hundreds of thousands of small files)
STALE_PART = 3600                  # an unfinished backup untouched this long was cut off
ABOUT = "craft-conductor/backup.json"   # in a backup, beside server/: what it holds
LOCKED = "craft-conductor/locked.bin"   # ...and its locked part (lockbox.py)
LEFT_OUT = "craft-conductor/left-out.json"  # ...and the files that couldn't be read (see create), when there are any
KEPT = "craft-conductor/kept.json"      # restoring: the server's own files moved into the new folder
DOWNLOADED = ".downloaded.json"         # in a backups folder: which ones came back from the cloud, and when
DONE_WITH = '{"done with": true}'      # the note of a backup nobody needs that couldn't be deleted yet (discard)


class RestoreError(ValueError):
    """A backup that can't be restored. The server is left exactly as it was."""


class Links:
    """The links (symbolic ones, Windows junctions) in a server's folder, for a copy of it (a backup, an export, the
    copy an update is tried on): what one leads to is copied, as an ordinary folder or file, so a world that's kept on
    another disk is in the copy and the copy never writes to the real one (#700, #701). Not one that leads round in a
    circle or to a folder above it, nor into ``never`` (where the copy itself goes). Nor what's left beside the world
    of one that was replaced (``left``, #755)."""

    def __init__(self, base: Path, never: Iterable[Path] = ()):
        self.base = os.path.realpath(base)
        self.never = {os.path.normcase(os.path.realpath(p)) for p in never}
        from . import world
        self.left = world.left_over(Path(self.base))

    @staticmethod
    def _within(path: str, folder: str) -> bool:
        return path == folder or path.startswith(folder.rstrip(os.sep) + os.sep)

    def stays(self, path: Path, rel: str) -> bool:
        """Whether the link ``rel`` can stay a link: it leads to the same place inside the server's folder wherever
        that folder is, so the copy's leads to the copy's own."""
        try:
            to = os.path.normpath(os.path.join(os.path.dirname(rel), os.readlink(path)))
        except OSError:
            return False
        if os.path.splitdrive(to)[0] or to.startswith(("/", os.sep)) or to.split(os.sep)[0] == os.pardir:
            return False
        return os.path.normcase(os.path.realpath(os.path.join(self.base, to))) == os.path.normcase(os.path.realpath(path))

    def follow(self, path: Path, through: tuple[str, ...]) -> tuple[Path, tuple[str, ...]] | None:
        """What a link leads to, and ``through`` for what's in it (the folders of the links followed to get there);
        None for one that isn't followed. FileNotFoundError when nothing is there (its disk isn't plugged in, say)."""
        to, here = os.path.realpath(path), os.path.normcase(os.path.realpath(path.parent))
        if not os.path.exists(to):
            raise FileNotFoundError(f"{path.name} is a link to a folder that isn't there (is its disk plugged in?)")
        there = os.path.normcase(to)
        if any(self._within(x, there) for x in (*through, here)) or any(self._within(there, x) for x in self.never):
            log.warning("the link %s leads to a folder that it's in, or to where copies are kept: it's left out", path)
            return None
        return Path(to), (*through, here)

    def skips(self, path: Path, through: tuple[str, ...]) -> bool:
        """Whether a folder reached by way of a link is one of ``never``."""
        return bool(through) and os.path.normcase(path) in self.never

    def walk(self, skip: Iterable[str] = (), gone: Callable[[str, OSError], None] = lambda rel, e: None,
             inner: bool = True):
        """Each file there: (where to read it, its name in the folder). ``skip``: folders at the top that are left out.
        ``gone`` is told of a link that leads nowhere. ``inner``: also what the links that can stay links lead to."""
        def folder(at: Path, prefix: str, through: tuple[str, ...]):
            try:
                names = sorted(os.listdir(at))
            except OSError:
                return
            for name in names:
                if not prefix and name in self.left:
                    continue
                path, rel, on = at / name, prefix + name, through
                if safearchive.is_link(path):
                    if not prefix and name in skip or not inner and self.stays(path, rel):
                        continue
                    try:
                        found = self.follow(path, through)
                    except FileNotFoundError as e:
                        gone(rel, e)
                        continue
                    if found is None:
                        continue
                    path, on = found
                if path.is_dir():
                    if not (not prefix and name in skip or self.skips(path, on)):
                        yield from folder(path, rel + "/", on)
                elif path.is_file():
                    yield path, rel
        yield from folder(Path(self.base), "", ())


def create(server_dir: Path, backups_dir: Path, label: str, exclude: list[str],
           holds: Iterable[str] | None = None, left_out: list[str] | None = None) -> Path:
    """A backup of ``server_dir``. ``holds``: the parts it holds (parts.CHOICES, and "logs" and
    "secrets", which go in locked to this computer and account: lockbox.py); None for every part
    but the logs (the backups made before an update or a new world, which a roll back relies on).
    ``exclude``: folders (by name) left out besides. What it holds is written first in it
    (``craft-conductor/backup.json``), so restoring it keeps the server's own copy of the rest.

    The server may be running: a file that goes away meanwhile is passed over, and one that can't be read at all
    is left out and added to ``left_out`` (restoring keeps the server's own copy of it, too). Unless it's the
    world's: a backup without part of the world is none, so that raises (#572)."""
    left_out = left_out if left_out is not None else []
    links = Links(server_dir, [backups_dir])
    holds = set(parts.COMPLETE if holds is None else holds)
    backups_dir.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    safe = re.sub(r"[^A-Za-z0-9._-]+", "_", label)
    dest = backups_dir / f"{stamp}-{safe}{SUFFIX}"
    n = 2
    while dest.exists():  # two backups in the same second: keep both
        dest = backups_dir / f"{stamp}.{n}-{safe}{SUFFIX}"  # sorts after the first one
        n += 1
    tmp = dest.with_name(dest.name + ".part")
    excluded = set(exclude)
    not_in_it = excluded | links.left
    props = server_dir / "server.properties"
    props_text = props.read_bytes().decode("latin-1") if props.is_file() else None  # (latin-1: every byte as it is)
    level = (read_properties(props).get("level-name") or "world") if props_text is not None else "world"
    props_secret = props_text is not None and bool(parts.properties_without_secrets(props_text)[1])
    ip_bans = _has_entries(server_dir / "banned-ips.json")

    def rel(info: tarfile.TarInfo) -> str:
        return info.name.split("/", 1)[1] if "/" in info.name else ""

    def plain(info: tarfile.TarInfo):  # what goes in as it is
        r = rel(info)
        if not r:
            return info
        if r.split("/", 1)[0] in not_in_it or info.name.endswith("session.lock") or r == "server.properties":
            return None
        if r.rsplit("/", 1)[-1].startswith(dest.name):  # (backups kept inside the server's folder: not this one's parts)
            return None
        part = parts.part_of(r, level)
        return info if part is None or (part in holds and part in parts.CHOICES) else None

    def locked(info: tarfile.TarInfo):  # what goes in locked
        r = rel(info)
        if not r:
            return info
        if r.split("/", 1)[0] in not_in_it or r.rsplit("/", 1)[-1].startswith(dest.name):
            return None
        if r == "server.properties":
            return info if "secrets" in holds and props_secret else None
        part = parts.part_of(r, level)
        if part == "secrets":
            return info if "secrets" in holds and ip_bans else None
        return info if part == "logs" and "logs" in holds else None

    _remove_stale_parts(backups_dir)
    log.info("backing up %s -> %s", server_dir, dest)
    inner = backups_dir / f"{dest.name}.locked.part"   # (never listed as backups; tidied if left behind)
    sealed = backups_dir / f"{dest.name}.sealed.part"
    try:
        def unreadable(name: str, e: OSError) -> None:
            if _in_a_world(server_dir, name, level):
                raise e
            left_out.append(name)
            log.warning("the backup is made without %s: it couldn't be read (%s)", name, e.strerror or e)
        sensitive = bool(holds & set(parts.LOCKED)) and _gather(server_dir, inner, locked, unreadable, links)
        if sensitive:  # (a backup with a locked part is this account's only, too)
            os.close(os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600))
            private.protect(tmp)
            lockbox.lock_file(inner, sealed)
        about_it = {"format": 1, "holds": sorted(holds & set(parts.CHOICES)), "level": level,
                    "locked": sorted(holds & set(parts.LOCKED)) if sensitive else [], "excluded": sorted(excluded)}
        # Region files are already compressed, so a fast compression level is plenty.
        with tarfile.open(tmp, "w:gz", compresslevel=1) as tar:
            _add_bytes(tar, ABOUT, json.dumps(about_it, indent=1).encode(), time.time())  # (first: read quickly)
            _add_tree(tar, server_dir, "server", plain, unreadable, links)
            if props_text is not None:  # (its passwords only ever in the locked part)
                _add_bytes(tar, "server/server.properties",
                           parts.properties_without_secrets(props_text)[0].encode("latin-1"), props.stat().st_mtime)
            if sensitive:
                tar.add(sealed, arcname=LOCKED, recursive=False)
            if left_out:
                _add_bytes(tar, LEFT_OUT, json.dumps(left_out).encode(), time.time())
        tmp.rename(dest)
    except BaseException as e:
        # A cut-off backup is never listed (only finished ones get the .tar.gz name); remove it
        # too, so a full disk gets its space back.
        tmp.unlink(missing_ok=True)
        if isinstance(e, OSError) and e.errno == errno.ENOSPC:
            free = safearchive.free_bytes(backups_dir)
            log.error("couldn't make the backup %s: the disk is full (%s free). The unfinished file was removed; "
                      "free some space, or keep fewer backups", dest.name,
                      safearchive.size_words(free) if free is not None else "nothing")
        elif isinstance(e, Exception):
            log.error("couldn't make the backup %s: %s", dest.name, e)
        raise
    finally:
        inner.unlink(missing_ok=True)
        sealed.unlink(missing_ok=True)
    return dest


def _has_entries(path: Path) -> bool:
    """Whether a player list (banned-ips.json) lists anyone."""
    try:
        return bool(json.loads(path.read_text(encoding="utf-8-sig")))
    except (OSError, ValueError):
        return path.is_file()  # (unreadable: treated as holding something)


def _add_tree(tar: tarfile.TarFile, path: Path, name: str, keep, unreadable, links: Links, through: tuple[str, ...] = ()) -> None:
    """``tar.add`` for the folder of a server that may be running (livefiles.py): what's gone when it's its turn is
    passed over, and ``unreadable(name in the server folder, error)`` is told of what can't be read. A link goes in as
    what it leads to (Links), unless it can stay one: restoring refuses any other."""
    rel = name.split("/", 1)[1] if "/" in name else ""
    names: list[str] = []
    f, nowhere = None, False
    try:
        info = tar.gettarinfo(path, name)
        info = keep(info) if info is not None else None  # (None: a socket or a pipe)
        if (info is not None and rel and (info.issym() or os.name == "nt" and info.isdir() and safearchive.is_link(path))
                and not links.stays(path, rel)):
            nowhere = True
            found = links.follow(path, through)
            nowhere, info = False, None
            if found is not None:
                path, through = found
                info = tar.gettarinfo(path, name)
                info = keep(info) if info is not None and (info.isdir() or info.isreg() or info.islnk()) else None
        if info is None or info.isdir() and links.skips(path, through):
            _forget(tar, name)
            return
        if info.isreg():
            f = LiveFile(path)
        elif info.isdir():
            names = sorted(os.listdir(path))
    except (FileNotFoundError, PermissionError) as e:
        _forget(tar, name)
        if not rel:
            raise
        if nowhere or isinstance(e, PermissionError):  # (``nowhere``: a link to a disk that isn't there now)
            unreadable(rel, e)
        return
    # (From here an error stops the backup: half a file in it would spoil everything after it.)
    if f is None:
        tar.addfile(info)
    else:
        with f:
            info.size = f.size
            tar.addfile(info, f)
    for n in names:
        _add_tree(tar, path / n, f"{name}/{n}", keep, unreadable, links, through)


def _forget(tar: tarfile.TarFile, name: str) -> None:
    """The file just looked at isn't added: another name of it (a hard link) mustn't point at it."""
    if tar.inodes and tar.inodes[last := next(reversed(tar.inodes))] == name:
        del tar.inodes[last]


def _in_a_world(server_dir: Path, rel: str, level: str) -> bool:
    """Whether a file is part of a world: the server's own, or another one (a folder with a level.dat)."""
    if parts.part_of(rel, level) == "world" or rel == level or rel.startswith(level.rstrip("/") + "/"):
        return True
    return any((server_dir / p / "level.dat").exists() for p in PurePosixPath(rel).parents if str(p) != ".")


def _gather(server_dir: Path, dest: Path, keep, unreadable, links: Links) -> bool:
    """The files ``keep`` passes, in a .tar.gz at ``dest`` (this account's only); False if there
    are none."""
    os.close(os.open(dest, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600))
    private.protect(dest)
    found = False

    def note(info):
        nonlocal found
        info = keep(info)
        if info is not None and info.isfile():
            found = True
        return info
    with tarfile.open(dest, "w:gz", compresslevel=1) as tar:
        _add_tree(tar, server_dir, "server", note, unreadable, links)
    return found


def _add_bytes(tar: tarfile.TarFile, name: str, data: bytes, mtime: float) -> None:
    info = tarfile.TarInfo(name)
    info.size, info.mtime, info.mode = len(data), int(mtime), 0o600
    tar.addfile(info, io.BytesIO(data))


_about: dict[str, tuple[tuple, dict | None]] = {}  # path -> (its size and date, what it holds)


def about(archive: Path) -> dict | None:
    """What a backup holds (its first file, ``craft-conductor/backup.json``), or None for one
    made before Craft Conductor wrote that: it holds everything, nothing locked."""
    try:
        st = archive.stat()
    except OSError:
        return None
    cached = _about.get(str(archive))
    if cached and cached[0] == (st.st_size, st.st_mtime_ns):
        return cached[1]
    found = _read_about(archive)
    _about[str(archive)] = ((st.st_size, st.st_mtime_ns), found)
    return found


def _read_about(archive: Path) -> dict | None:
    try:
        with tarfile.open(archive, "r:gz") as tar:
            first = tar.next()
            if first is not None and first.name == ABOUT and first.isfile() and first.size < 1 << 16:
                data = json.loads(tar.extractfile(first).read())
                return data if isinstance(data, dict) else None
    except (tarfile.TarError, OSError, EOFError, zlib.error, ValueError):
        return None
    return None


def _remove_stale_parts(backups_dir: Path) -> None:
    """Unfinished backups left by a Craft Conductor that was stopped mid-way (they're never listed
    or restored, but they fill the disk). One still being written is younger than STALE_PART."""
    cutoff = time.time() - STALE_PART
    for part in backups_dir.glob("*.part"):
        try:
            if part.stat().st_mtime < cutoff:
                part.unlink()
                log.info("removed the unfinished backup %s", part.name)
        except OSError:
            pass


def _archives(backups_dir: Path) -> list[Path]:
    if not backups_dir.exists():
        return []
    # Oldest first: by the time in the name, then (for two in the same second) by when it was made.
    return sorted(backups_dir.glob(f"*{SUFFIX}"), key=lambda p: (p.name[:15], p.stat().st_mtime_ns, p.name))


def list_backups(backups_dir: Path) -> list[Path]:
    return [p for p in _archives(backups_dir) if not _done_with(p)]


def _note(archive: Path) -> Path:
    return archive.with_name(archive.name + ".json")  # (its snapshot note: snapshots.py)


def _done_with(archive: Path) -> bool:
    """Whether this one only waits to be deleted (see discard)."""
    try:
        note = _note(archive)
        return note.stat().st_size <= len(DONE_WITH) and private.read_text(note) == DONE_WITH
    except (OSError, ValueError):
        return False


def _delete(archive: Path) -> None:
    archive.unlink(missing_ok=True)
    _note(archive).unlink(missing_ok=True)


def discard(archive: Path) -> bool:
    """Delete a backup nobody needs any more. One that can't be deleted now (a virus scanner or a sync program has it
    open) is no error: its note says so, it's not listed as a backup, and the next clean-up tries again (prune)."""
    try:
        _delete(archive)
        return True
    except OSError as e:
        if _done_with(archive):  # (said the first time)
            return False
        log.warning("couldn't delete %s, which isn't needed any more (%s): the next clean-up of old backups tries again",
                    archive.name, e)
    try:
        if archive.exists():
            private.write_text(_note(archive), DONE_WITH)
    except OSError as e:  # (then it's a backup like the others, and goes when it's old)
        log.warning("couldn't note that %s isn't needed any more: %s", archive.name, e)
    return False


def _downloaded(backups_dir: Path) -> dict[str, str]:
    """The backups that were brought back from the cloud: name -> when, as a backup's name says it."""
    try:
        found = private.read_json(backups_dir / DOWNLOADED)
    except (OSError, ValueError):
        return {}
    return {k: v for k, v in found.items() if isinstance(v, str)} if isinstance(found, dict) else {}


def note_downloaded(archive: Path) -> None:
    """``archive`` is being brought back: its name says when it was made, and the next clean-up went by that (#711)."""
    known = {k: v for k, v in _downloaded(archive.parent).items() if (archive.parent / k).exists()}
    try:
        private.write_text(archive.parent / DOWNLOADED,
                           json.dumps({**known, archive.name: datetime.now().strftime("%Y%m%d-%H%M%S")}, indent=1))
    except OSError as e:
        log.warning("couldn't note that %s was downloaded (%s): the next clean-up may delete it", archive.name, e)


def _old(backups: list[Path], keep: int, downloaded: dict[str, str]) -> list[Path]:
    """All but the newest ``keep``. A downloaded one takes nobody's place, and is as old as its download."""
    made = [p for p in backups if p.name not in downloaded]
    stays = made[-keep:]
    return [p for p in backups if p not in stays
            and (p.name not in downloaded or sum(x.name[:15] >= downloaded[p.name] for x in made) >= keep)]


def prune(backups_dir: Path, keep: int, asked: bool = False, made: set[str] | None = None) -> list[Path]:
    """Delete the old backups, all but the newest ``keep``, and say which went. It comes after something that worked
    (a setup, an update, a new backup), which one that can't be deleted now doesn't turn into a failure: that's
    logged, and the next clean-up tries again. ``asked``: the person pressed a button for just this, so it's an error
    (once the others are gone). ``made``: only the backups of these names count, and go (note_copy)."""
    removed, failed = [], None
    try:
        for path in _archives(backups_dir):
            if (made is None or path.name in made) and _done_with(path) and discard(path):
                log.info("deleted %s, which couldn't be deleted before", path.name)
        backups = [p for p in list_backups(backups_dir) if made is None or p.name in made]
    except OSError as e:
        if asked:
            raise
        log.warning("couldn't look for old backups in %s (%s): the next clean-up tries again", backups_dir, e)
        return []
    for path in _old(backups, keep, {} if asked else _downloaded(backups_dir)) if keep > 0 else []:
        try:
            _delete(path)
            removed.append(path)
        except OSError as e:
            failed = failed or e
            log.warning("couldn't delete the old backup %s (%s): the next clean-up tries again", path.name, e)
    if failed and asked:
        raise failed
    return removed


COPY_OWNER = ".craft-conductor-server"  # in each copy folder: the server whose backups these are (copy_owner)


OWNER_KEPT = "copies-owner.json"  # in the server's .craft-conductor folder: the same, for when hub.json is gone (keep_owner)

#: Set by the hub: the servers that Craft Conductor moved (hub.json "copy_owners": path_mark of where one is now -> its
#: mark, which stays what it was), the places of deleted ones (a mark for the next server there), and the deleted ones'
#: own marks, which no server gets again (#761).
moved_owners: Callable[[], dict[str, str]] = dict


def path_mark(root: Path, nth: int = 1) -> str:
    # (hashed: a folder OneDrive or Google Drive syncs needn't learn where the server is, or the account name)
    path = os.path.normcase(str(root.resolve())) + (f"\n{nth}" if nth > 1 else "")
    return hashlib.sha256(path.encode("utf-8")).hexdigest()[:32]


def copy_owner(root: Path, moved: dict[str, str] | None = None) -> str:
    """What a copy folder's COPY_OWNER mark says for the server in ``root`` (also read by uninstall.py): by where it is,
    or where it was before its folder was moved (#707). A server made since in that old place gets a mark of its own.
    ``moved``: hub.json's "copy_owners", when there's no hub to ask."""
    moved = moved_owners() if moved is None else moved
    mark, n = path_mark(root), 1
    if mark in moved:
        return moved[mark]
    if kept := _kept_owner(root).get(mark):  # (Craft Conductor was installed again: a new hub.json)
        return kept
    while mark in moved.values():
        n += 1
        mark = path_mark(root, n)
    return mark


def _kept_owner(root: Path) -> dict[str, str]:
    """path_mark of where the server is -> its mark. (Of anywhere else, in a copy of its folder made by hand: not its.)"""
    try:
        data = json.loads((root / STATE_DIR / OWNER_KEPT).read_text(encoding="utf-8"))
    except (OSError, ValueError, RecursionError):
        return {}
    return {k: v for k, v in data.items() if isinstance(v, str)} if isinstance(data, dict) else {}


def keep_owner(root: Path) -> None:
    """Write a mark that isn't by where the server is in its own folder too: its copies stay its own when Craft Conductor
    is installed again."""
    try:
        mark, owner = path_mark(root), copy_owner(root)
        if owner != mark and _kept_owner(root) != {mark: owner}:
            (root / STATE_DIR).mkdir(exist_ok=True)
            private.write_text(root / STATE_DIR / OWNER_KEPT, json.dumps({mark: owner}))
    except OSError as e:
        log.warning("couldn't write down whose copies of backups are %s's: %s", root.name, e)


COPIES_MADE = "copies-made.json"  # in the server's .craft-conductor folder: the names of the copies it made (note_copy)
COPIES_NOTED = 5000               # (how many, for each of the two places)
_noting = threading.Lock()


def _copies_made(root: Path) -> dict[str, list[str]] | None:
    """The names of the copies this server made itself, in its copy folder ("folder") and in the cloud ("cloud"). A place
    that isn't in it: none was written down there yet (note_copy). None: the list is damaged. OSError: it can't be read."""
    try:
        data = private.read_json(root / STATE_DIR / COPIES_MADE)
    except FileNotFoundError:
        return {}
    except RecursionError:  # (nested too deep: damaged)
        return None
    if not isinstance(data, dict):
        return None
    return {place: [x for x in names if isinstance(x, str)] if isinstance(names := data[place], list) else []
            for place in ("folder", "cloud") if place in data}


def _write_copies_made(root: Path, lists: dict[str, list[str]]) -> None:
    (root / STATE_DIR).mkdir(exist_ok=True)  # (never the server's folder: it may only be away)
    private.write_text(root / STATE_DIR / COPIES_MADE, json.dumps(lists, indent=1))


def copies_made(root: Path, place: str) -> set[str] | None:
    """The names of the server's own copies in ``place``; None when all in its folder there are (see note_copy)."""
    try:
        lists = _copies_made(root)
    except OSError:
        lists = None
    return set() if lists is None else set(lists[place]) if place in lists else None


def start_copies_made(root: Path, places: Iterable[str] = ("folder", "cloud")) -> None:
    """This server has no copies in ``places`` yet: what's in its folder there is another computer's, whose server was in
    the same place (#781). A list that's there stays."""
    with _noting:
        lists = _copies_made(root)
        if lists is not None and (new := {place: [] for place in places if place not in lists}):
            _write_copies_made(root, {**lists, **new})


def note_copy(root: Path, place: str, name: str, there: Iterable[str]) -> set[str]:
    """Write down that the server made the copy ``name``, which is in ``place`` now. Returns the names of all it made there:
    only those count as its copies, and are ever deleted. One that isn't there (any more, or now: two drives may take
    turns) stays on the list, and doesn't count. ``there``: the copies that were in its folder before this one. They're its
    own when it has no list: Craft Conductor 0.31.4 or older made it, which cleaned all of them up. When the list can't be
    read or written, the answer is empty: nothing is deleted. A damaged one starts again, with this copy."""
    try:
        with _noting:
            lists = _copies_made(root)
            if lists is None:
                log.warning("the list of the copies that %s made of its backups is damaged: the ones from before are never "
                            "deleted by a clean-up now", root.name)
                lists = {"folder": [], "cloud": []}
            names = lists.get(place, sorted(there))
            lists[place] = [*(x for x in names if x != name), name][-COPIES_NOTED:]
            _write_copies_made(root, lists)
            return set(lists[place])
    except OSError as e:
        log.warning("couldn't write down that %s is a copy that %s made (%s): no old copies are deleted now", name, root.name, e)
        return set()


def copy_name(name: str, there: Iterable[str], made: set[str] | None) -> str:
    """The name for a copy of the backup ``name``: its own, unless another computer's copy has it (one that's in ``there``
    and isn't one of ``made``)."""
    there, free, n = set(there), name, 2
    while made is not None and free in there and free not in made:
        free, n = f"{name.removesuffix(SUFFIX)}-{n}{SUFFIX}", n + 1
    return free


def copied_to(folder: Path, root: Path) -> Path | None:
    """The server's own folder in ``folder``, when there are copies of its backups in it."""
    me = copy_owner(root)
    for mark in sorted(folder.glob(f"*/{COPY_OWNER}")):
        if mark.read_text(encoding="utf-8", errors="replace").strip() == me and list_backups(mark.parent):
            return mark.parent
    return None


def _copy_dir(folder: Path, root: Path) -> Path:
    """The server's own folder in ``folder``: named after the server's folder, or "<name>-2" and so on
    when another server of that name (somewhere else on this computer) has it. Two servers in one
    folder pruned each other's copies."""
    safe = re.sub(r"[^A-Za-z0-9._ -]+", "_", root.name).strip() or "server"
    me = copy_owner(root)
    for n in range(1, 100):
        dest = folder / (safe if n == 1 else f"{safe}-{n}")
        mark = dest / COPY_OWNER
        dest.mkdir(exist_ok=True)
        try:
            with open(mark, "x", encoding="utf-8") as f:  # (a folder an earlier version made: claimed)
                f.write(me)
            return dest
        except FileExistsError:
            if mark.read_text(encoding="utf-8").strip() == me:
                return dest
    raise OSError(f"too many servers named {safe} copy their backups to {folder}")


#: Set by the hub to cloud.Cloud.queue: (server folder, backup, how many to keep there).
to_cloud = None


def send_copies(archive: Path, cfg, root: Path, not_copied: list[str] | None = None) -> Path | None:
    """A new backup worth keeping, copied where ``cfg`` ([backups]) says: the copy folder (now; its
    path is returned) and the cloud (queued: it's copied in the background). ``not_copied`` gets why
    the first couldn't be made (copy_out)."""
    copied = copy_out(archive, cfg.copy_to, root, cfg.copy_keep, not_copied)
    if getattr(cfg, "cloud", False) and to_cloud is not None:
        try:
            to_cloud(root, archive, cfg.cloud_keep)
        except Exception:  # (the backup is made whatever happens to its copy)
            log.exception("couldn't queue the backup's copy to the cloud")
    return copied


def copy_out(archive: Path, folder: Path | None, root: Path, keep: int = 10,
             not_copied: list[str] | None = None) -> Path | None:
    """Copy a backup to another place too (a USB drive, a OneDrive/Dropbox/Google Drive folder),
    in a folder of the server's own (``root``: the server's folder), keeping the newest ``keep``
    that this server made there (note_copy). Its details (snapshots.py) go along, so that one
    restored from there is as whole (#702). A copy that can't be made (the drive is unplugged) is
    logged, never an error: the backup itself is made. ``not_copied`` gets why, without the folder's name: people you've invited see it too."""
    if folder is None:
        return None
    dest_dir, there, parts_made, name = folder / root.name, True, [], archive.name
    try:
        if not (there := folder.exists()):
            raise OSError(f"{folder} isn't there (is the drive plugged in?)")
        dest_dir = _copy_dir(folder, root)
        _remove_stale_parts(dest_dir)
        before = [p.name for p in dest_dir.glob(f"*{SUFFIX}")]
        name = copy_name(name, before, copies_made(root, "folder"))
        dest, note = dest_dir / name, _note(archive)
        if note.is_file():
            from . import snapshots
            snapshots.secure_notes_once(archive.parent)  # (an older note's passwords locked before it leaves)
        for source, to in ((archive, dest), (note, _note(dest))) if note.is_file() else ((archive, dest),):
            parts_made.append(to.with_name(to.name + ".part"))
            shutil.copyfile(source, parts_made[-1])
        for part in reversed(parts_made):  # (the details first: a backup that's listed has them)
            part.replace(part.with_suffix(""))
        prune(dest_dir, keep, made=note_copy(root, "folder", name, before))
        log.info("copied the backup to %s", dest)
        return dest
    except OSError as e:
        copied = dest_dir / name
        for part in parts_made:  # (half a copy: a full drive would stay full, #708)
            try:
                if part.name == _note(copied).name + ".part" and not part.exists() and not copied.exists():
                    _note(copied).unlink(missing_ok=True)  # (the details were in place, their backup never was)
                part.unlink(missing_ok=True)
            except OSError:
                pass  # (_remove_stale_parts tries again)
        log.warning("couldn't copy the backup to %s: %s", dest_dir, e)
        if not_copied is not None:
            not_copied.append("the folder isn't there (is the drive plugged in?)" if not there else
                              "the drive is full" if e.errno == errno.ENOSPC else e.strerror or "Activity says why")
        return None


def _restore_filter(staging: Path, skipped: safearchive.Skipped):
    """The tarfile filter for restoring: Python's "data" filter (no absolute paths, nothing
    outside the folder, no devices, no setuid bits), and also every link must point inside the
    restored ``server`` folder (the data filter only checks the staging folder around it, and a
    link to ``..`` would point outside the server once it's moved into place). Totals are counted
    as members are read, so a backup that unpacks to too much is stopped before it fills the disk."""
    server = os.path.realpath(staging / "server")
    seen = {"bytes": 0, "members": 0}

    def inside(path: str) -> bool:
        return os.path.commonpath([server, path]) == server

    def check(member: tarfile.TarInfo, dest: str) -> tarfile.TarInfo | None:
        seen["members"] += 1
        seen["bytes"] += max(member.size, 0)
        if seen["members"] > MAX_RESTORE_MEMBERS:
            raise RestoreError(f"it's too big: it holds more than {MAX_RESTORE_MEMBERS:,} files")
        if seen["bytes"] > MAX_RESTORE_BYTES:
            raise RestoreError(f"it's too big: it unpacks to more than {safearchive.size_words(MAX_RESTORE_BYTES)}")
        member = tarfile.data_filter(member, dest)  # (anything climbing out of the folder refuses the backup)
        name = os.path.normpath(member.name.replace("\\", "/")).replace("\\", "/")  # ("server/../x" is "x")
        if name in (ABOUT, LOCKED, LEFT_OUT):
            return member if member.isfile() else None
        if name.split("/", 1)[0] != "server":
            skipped.add(member.name, "it isn't part of the server folder")
            return None
        if name == "server" and not member.isdir():
            raise RestoreError("its server folder isn't a folder")
        if member.issym() or member.islnk():
            where = os.path.dirname(os.path.join(dest, member.name)) if member.issym() else dest
            target = os.path.realpath(os.path.join(where, member.linkname))
            if not inside(target):
                raise tarfile.LinkOutsideDestinationError(member, target)
        return member
    return check


def restore(archive: Path, server_dir: Path, own: Callable[[], Iterable[str]] = tuple,
            since: Callable[[Path], Iterable[str]] = lambda new: (), begin: Callable[[], None] = lambda: None,
            then: Callable[[dict], None] | None = None) -> dict:
    """Replace ``server_dir`` with the archive's contents.

    The backup is unpacked next to the server first (``<dir>.restoring``); the server is only
    touched once that worked, and is kept as ``<dir>.replaced`` until the new one is in place.
    A backup that is damaged, unsafe or too big for the disk raises :class:`RestoreError` and
    leaves the server as it was.

    What the backup left out (a part not chosen, its locked part when it was locked on another
    computer or account) is the server's own copy, moved into the new folder before the swap
    (``kept.json`` says what, so an interruption puts it back: ``recover``). Returns what
    happened to the locked part: {"locked": [...], "opened": [...], "why": ..., "kept": [...]}.

    ``own``: gives the mod files of the owner's own in the server folder ("mods/x.jar", or "mods/x.jar.disabled"),
    asked once the backup is unpacked (that can take minutes, and one may be added meanwhile). One the backup hasn't
    got would be gone for good: it's kept, switched off, and ``result["own"]`` says as which file (#595).

    ``since``: gives what else stands in the server folder and stays, by its name there, when it's asked with the unpacked
    server folder. It's moved into that one, as what the backup left out, and ``result["since"]`` has the names (#689).

    ``result["said"]``: what there's to say of a restore before this one that was cut off, a line each.

    ``begin`` is called right before the folders are swapped, and ``then`` (with the result) right after: both folders are
    still there while it runs, and stay when it raises (wholeback.py undoes it, #744).
    """
    staging = server_dir.with_name(server_dir.name + ".restoring")
    aside = server_dir.with_name(server_dir.name + ".replaced")
    # (raises while something of the server's is still in ``staging``)
    said = [x for x in (recover(server_dir) or "").splitlines() if x not in (PUT_BACK, CUT_OFF)]
    if staging.exists():
        rmtree(staging)
    try:
        size = archive.stat().st_size
    except OSError as e:
        raise RestoreError(f"the backup {archive.name} can't be read: {e}") from e
    # A backup unpacks to at least its own size (worlds are already compressed).
    safearchive.ensure_space(staging, size, RestoreError, f"restoring {archive.name}")
    skipped = safearchive.Skipped(f"the backup {safearchive.printable(archive.name)}")
    staging.mkdir(parents=True)
    if os.name != "nt":
        # The backup's locked part (passwords, banned addresses) is opened in here: never readable by other
        # accounts meanwhile. (On Windows the folder has the server folder's own access, beside it.)
        os.chmod(staging, 0o700)
    result = {"locked": [], "opened": [], "why": None, "kept": []}
    kept_own: dict[str, str] = {}
    try:
        with tarfile.open(archive, "r:gz") as tar:
            tar.extractall(staging, filter=_restore_filter(staging, skipped))
        skipped.log()
        if not (staging / "server").is_dir() or (staging / "server").is_symlink():
            raise RestoreError("it isn't a Craft Conductor backup (there's no server folder in it)")
        info = _about_file(staging / ABOUT)
        if info is not None:
            result = _complete(staging, server_dir, info, skipped)
        props = staging / "server" / "server.properties"
        if props.is_file() and parts.properties_without_secrets(props.read_bytes().decode("latin-1"))[1]:
            private.protect(props)  # (unpacked with the folder's permissions: its passwords are this account's only)
        for rel in own():
            if (as_file := keep_switched_off(server_dir / rel, staging / "server" / rel)) is not None:
                kept_own[rel] = PurePosixPath(rel).with_name(as_file).as_posix()
        if stays := list(since(staging / "server")):
            _note_kept(staging, [*result["kept"], *stays])
            for name in stays:
                removal.rename(server_dir / name, staging / "server" / name)  # (just copied there: an antivirus may hold it)
    except BaseException as e:
        _drop_staging(staging, server_dir)
        reason = _why(e, server_dir)
        if reason is None:
            raise
        log.error("couldn't restore %s: %s. The server was left as it was", archive.name, reason)
        raise RestoreError(f"the backup {archive.name} can't be restored: {reason}. "
                           "The server was left as it was") from e
    if aside.exists():  # (left over from a restore that finished, but was stopped before tidying up)
        rmtree(aside, ignore_errors=True)
        if aside.exists():  # (it can't be deleted: out of the way under another name, said in the log, #216)
            stray = aside.with_name(f"{aside.name}-{time.strftime('%Y%m%d-%H%M%S')}")
            try:
                aside.rename(stray)
                log.warning("couldn't delete %s (an earlier server folder): moved it to %s, to delete by hand", aside, stray)
            except OSError as e:
                _drop_staging(staging, server_dir)
                raise RestoreError(f"an earlier copy of the server folder ({aside.name}) is in the way and couldn't be "
                                   f"removed ({e}). The server was left as it was") from e
    try:
        if then is not None and not (staging / KEPT).is_file():  # (with it there, this is still ours to undo)
            _note_kept(staging, [])
        begin()
    except Exception as e:
        _drop_staging(staging, server_dir)
        raise RestoreError(f"the backup {archive.name} can't be restored: {_why(e) or e}. The server was left as it was") from e
    if server_dir.exists():
        try:
            removal.rename(server_dir, aside)  # (tried again for a few seconds while OneDrive holds a file, #290)
        except OSError as e:
            _drop_staging(staging, server_dir)
            raise RestoreError(f"the server folder couldn't be moved aside ({e}): is a program still using a "
                               "file in it? The server was left as it was") from e
    try:
        removal.rename(staging / "server", server_dir)
    except OSError:
        if aside.exists() and not server_dir.exists():
            removal.rename(aside, server_dir)  # put it back (tried again while OneDrive or an antivirus holds a file)
        _drop_staging(staging, server_dir)
        raise
    result = {**result, "own": kept_own, "since": stays, "said": said}
    if then is not None:
        then(result)
    rmtree(staging, ignore_errors=True)
    rmtree(aside, ignore_errors=True)
    if aside.exists():
        log.warning("the backup is in place, but the server folder it replaced couldn't be deleted: it's in %s", aside)
    return result


OFF = ".disabled"  # (a mod file with this after its name isn't loaded: Manager.set_jar)


def keep_switched_off(jar: Path, dest: Path) -> str | None:
    """Copy a mod file of the owner's own next to ``dest``, switched off: the name it got, or None when that folder
    has the same file already, on or off and whatever its name. Another file of its name there stays as it is (this
    one is "x (2).jar", the next one "x (3).jar")."""
    if not jar.is_file() or safearchive.is_link(jar):
        return None
    if any(p.is_file() and filecmp.cmp(jar, p, shallow=False)
           for pattern in ("*.jar", "*.jar" + OFF) for p in dest.parent.glob(pattern)):
        return None
    dest = free_name(dest)
    dest.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(jar, dest)
    return dest.name


def free_name(jar: Path) -> Path:
    """Where a mod file can go switched off, beside ``jar`` or by its name: no file there has the name, on or off."""
    stem = jar.name.removesuffix(OFF).removesuffix(".jar")
    base = re.sub(r" \(\d+\)$", "", stem)
    for name in itertools.chain([stem], (f"{base} ({n})" for n in itertools.count(2))):
        if not any(jar.with_name(name + x).exists() for x in (".jar", ".jar" + OFF)):
            return jar.with_name(name + ".jar" + OFF)


def _about_file(path: Path) -> dict | None:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return data if isinstance(data, dict) else None


def _complete(staging: Path, server_dir: Path, info: dict, skipped) -> dict:
    """Make the unpacked backup a whole server: open its locked part if it was locked here, and
    keep the server's own copy of what it left out."""
    new = staging / "server"
    level = str(info.get("level") or "world")
    holds, locked = set(info.get("holds") or []), set(info.get("locked") or [])
    excluded = set(info.get("excluded") or [])
    opened, why = set(), None
    if locked and (staging / LOCKED).is_file():
        inner = staging / "craft-conductor" / "locked.tar.gz"
        try:
            lockbox.unlock_file(staging / LOCKED, inner)
            with tarfile.open(inner, "r:gz") as tar:
                tar.extractall(staging, filter=_restore_filter(staging, skipped))
            opened = locked
        except lockbox.LockedElsewhere:
            why = "they were locked on another computer or account"
        except (ValueError, OSError, tarfile.TarError, EOFError, zlib.error) as e:
            why = f"that part of the backup is damaged ({e})"
        finally:
            inner.unlink(missing_ok=True)
    kept = []
    missing = _left_out(staging)
    current_props = server_dir / "server.properties"
    mine = (read_properties(current_props).get("level-name") or "world") if current_props.is_file() else level
    if "world" not in holds and mine != level and (new / "server.properties").is_file():
        write_properties(new / "server.properties", {"level-name": mine})  # (the world kept is the one it uses)
    if server_dir.is_dir():
        for rel, part in parts.split(server_dir, mine):
            if ((part in parts.CHOICES and part not in holds) or rel.split("/", 1)[0] in excluded
                    or (part in parts.LOCKED and part not in opened)) and not (new / rel).exists():
                kept.append(rel)
        # (each file the backup couldn't read, unless its whole folder is kept already)
        kept += [rel for rel in missing if (server_dir / rel).is_file() and not (new / rel).exists()
                 and not any(rel.startswith(k + "/") for k in kept)]
    if "secrets" not in opened and current_props.is_file() and (new / "server.properties").is_file():
        _, mine = parts.properties_without_secrets(current_props.read_bytes().decode("latin-1"))
        if mine:  # (the server's own passwords, into the backup's settings)
            restored = (new / "server.properties").read_bytes().decode("latin-1")
            text, theirs = parts.properties_without_secrets(restored)
            private.write_bytes(new / "server.properties",
                                parts.properties_with_secrets(text, {**mine, **theirs}).encode("latin-1"))
    # (what's in a folder that's a link is copied: it may be on another disk, and that folder stays as it is)
    linked = {rel for rel in kept if any(safearchive.is_link(server_dir / p) for p in PurePosixPath(rel).parents if str(p) != ".")}
    _note_kept(staging, [rel for rel in kept if rel not in linked])
    for rel in kept:
        (new / rel).parent.mkdir(parents=True, exist_ok=True)
        if rel not in linked:
            os.replace(server_dir / rel, new / rel)
        elif (server_dir / rel).is_dir():
            for path, name in Links(server_dir / rel).walk():
                (new / rel / name).parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(path, new / rel / name)
        else:
            shutil.copy2(server_dir / rel, new / rel)
    if locked - opened:
        log.warning("restoring: the backup's %s couldn't be opened (%s); the server's own were kept",
                    " and ".join(sorted(locked - opened)), why)
    return {"locked": sorted(locked), "opened": sorted(opened), "why": why, "kept": kept}


def _note_kept(staging: Path, kept: list[str]) -> None:
    """Before any of these is moved from the server folder into the unpacked one: an interruption puts them back."""
    path = staging / KEPT
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(kept, f)
        f.flush()
        os.fsync(f.fileno())  # (it's for when the power goes)
    private.replace(tmp, path)


def _left_out(staging: Path) -> list[str]:
    """The files an unpacked backup says it was made without: plain paths inside the server folder only."""
    try:
        found = json.loads((staging / LEFT_OUT).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    return [x for x in found if isinstance(x, str) and x and not re.search(r"[\\:\x00]", x)
            and not any(p in ("", ".", "..") for p in x.split("/"))] if isinstance(found, list) else []


def _put_back_kept(staging: Path, server_dir: Path) -> str:
    """Move what a restore took from the server folder (``kept.json``) back into it. While something can't be moved, that
    raises a RestoreError, and all of it stays for the next go. What has something else in its place by now (a world the
    server made since) or no server folder to go to, or may be the server's (the note is damaged), is never deleted:
    ``staging`` gets a name of its own then, and the answer says so (#691)."""
    new, here, error = staging / "server", server_dir.is_dir(), None
    try:
        kept, keep = private.read_json(staging / KEPT), False
        if not isinstance(kept, list):  # (0.31.4 and the power going: what the server folder hasn't got goes back)
            keep = new.is_dir()
            kept = [p.name for p in new.iterdir() if not (server_dir / p.name).exists()] if keep and here else []
    except FileNotFoundError:
        return ""
    except OSError as e:
        kept, keep, error = [], False, e
    for rel in map(str, kept):
        try:
            if not os.path.lexists(new / rel):
                continue
            if not here or os.path.lexists(server_dir / rel):
                keep = True
            else:
                (server_dir / rel).parent.mkdir(parents=True, exist_ok=True)
                removal.rename(new / rel, server_dir / rel, wait=0 if error else 5)
        except (FileExistsError, NotADirectoryError):  # (a file is where its folder was)
            keep = True
        except OSError as e:
            log.error("couldn't put %s back into %s: it's in %s (%s)", rel, server_dir, new, e)
            error = e
    aside = staging.with_name(f"{staging.name}-{time.strftime('%Y%m%d-%H%M%S')}")
    try:
        if error is None and keep:
            removal.rename(staging, aside, wait=5)
    except OSError as e:
        error = e
    if error is not None:
        raise RestoreError(f"files of the server's that a restore had moved couldn't be put back: they're in {staging}. "
                           "If another program has one of them open, close it, then try again") from error
    if keep:
        said = f"files of the server's that a restore had moved may still be in {aside}: look there before you delete it"
        log.warning("%s", said)
        return said
    (staging / KEPT).unlink(missing_ok=True)
    return ""


def _drop_staging(staging: Path, server_dir: Path) -> None:
    """A restore that didn't go ahead: put back what it took from the server folder, then remove its
    unpacked copy. Not while something of the server's couldn't be put back: it's still in there."""
    try:
        _put_back_kept(staging, server_dir)
        rmtree(staging, ignore_errors=True)
    except RestoreError as e:
        log.error("the restore's unpacked copy is kept: %s", e)


def _in_use(e: OSError, server_dir: Path) -> str | None:
    """The server's file another program holds open (Windows refuses to read or move it), or None."""
    if not (isinstance(e, PermissionError) or getattr(e, "winerror", None) in (32, 33)) or not e.filename:
        return None
    try:
        rel = Path(os.fsdecode(e.filename)).resolve().relative_to(server_dir.resolve())
    except (ValueError, OSError):
        return None  # (not one of the server's files: the backup's own, or the disk's)
    return str(rel) if rel.parts else None


def _why(e: BaseException, server_dir: Path | None = None) -> str | None:
    """A restore failure in plain words (None for one that isn't about the backup or the disk)."""
    if isinstance(e, OSError) and server_dir is not None and (name := _in_use(e, server_dir)):
        return (f"{name} in the server's folder is open in another program (or Windows won't let Craft Conductor "
                "read it): close it and try again")
    if isinstance(e, RestoreError):
        return str(e)
    if isinstance(e, tarfile.FilterError):
        return f"it holds a file or link that would end up outside the server folder ({e})"
    if isinstance(e, OSError) and e.errno == errno.ENOSPC:
        return "the disk filled up while unpacking it"
    if isinstance(e, (tarfile.TarError, EOFError, zlib.error, gzip.BadGzipFile)):
        return f"it's damaged or cut short ({e})"
    if isinstance(e, OSError):
        return f"it couldn't be unpacked ({e})"
    return None


PUT_BACK = "the server folder was put back (a restore had been interrupted)"
CUT_OFF = "a roll back was stopped before it changed anything (the server is as it was)"


def recover(server_dir: Path, tidy: bool = True) -> str | None:
    """Put the server folder back if Craft Conductor stopped in the middle of swapping a restored
    backup in (the computer turned off between the two renames): the old folder is still there,
    complete, as ``<dir>.replaced``. A restore stopped while unpacking (``<dir>.restoring`` with
    nothing of the server's in it) changed nothing: its half-unpacked copy is removed, and said.
    Returns what was done (PUT_BACK, also with a line on what couldn't go back to its place, or CUT_OFF), or None. Raises a
    RestoreError while something of the server's is in there and can't be put back: the server mustn't start without it.
    ``tidy``: False when the server's folder itself was moved into ``<dir>.restoring`` (wholeback._undo): it's not only the
    backup's files then, and who moved it says what becomes of it."""
    aside = server_dir.with_name(server_dir.name + ".replaced")
    done = None
    if aside.is_dir() and not server_dir.exists():
        aside.rename(server_dir)
        log.warning("put the server folder %s back: a restore was interrupted", server_dir)
        done = PUT_BACK
    staging = server_dir.with_name(server_dir.name + ".restoring")
    if aside.is_dir() and staging.is_dir() and not (staging / "server").exists():
        rmtree(staging, ignore_errors=True)  # (the folders were swapped: it was only being tidied up)
    elif (staging / KEPT).is_file():
        said = _put_back_kept(staging, server_dir)
        if tidy and server_dir.is_dir():  # (only the backup's files are left in it: the next start took it for another one, #806)
            rmtree(staging, ignore_errors=True)
        done = "\n".join(x for x in (PUT_BACK if server_dir.is_dir() else "", said) if x) or None
    elif staging.is_dir() and server_dir.is_dir():  # (only the backup's files: nothing of the server's to lose)
        rmtree(staging, ignore_errors=True)
        log.warning("a restore into %s was stopped while unpacking; the server is as it was, and the "
                    "half-unpacked copy was removed", server_dir)
        done = done or CUT_OFF
    return done
