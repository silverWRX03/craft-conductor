"""A roll back is whole, or it wasn't done (#744): the server's files, its settings, the list of what's installed and the
modpack's record go back together.

Before the folders are swapped (``backup.restore``), what a roll back is about to write is copied to
``.craft-conductor/roll-back``, with a note of it. The server folder it replaces stays beside the new one until all of it
is written; then the note gets another name, in one step, and only after that the old folder is deleted. While the note
is there the roll back isn't done: when it fails it's undone at once, and when Craft Conductor was stopped in it, at the
next start (``recover``, from Manager.recover), as an update is. An undo can be cut off too: each step of it can be done
again.

An older Craft Conductor doesn't know this note. Opened in between, it goes on with the server as it is and takes
``backup.KEPT`` away: then there's nothing to undo any more, and the note goes.
"""

from __future__ import annotations

import errno
import json
import logging
import os
import time
from pathlib import Path, PurePosixPath

from . import backup, clientpack, config as configmod, lock as lockmod, ownfiles, private, removal
from .removal import rmtree

log = logging.getLogger(__name__)

FOLDER, NOTE, DONE, JARS = "roll-back", "note.json", "done.json", "client-mods"
HALF = ".rollback"  # (the name a file has while a roll back writes it)


def _files() -> tuple[str, ...]:
    """All that a roll back writes outside the server folder, but for the players' mod files."""
    from . import manager, packupdate
    return (configmod.CONFIG_NAME, lockmod.LOCK_NAME, *(f"{configmod.STATE_DIR}/{x}" for x in (
        packupdate.STATE, packupdate.UPDATE, ownfiles.NOTE, manager.JOURNAL)))


def _folder(m) -> Path:
    return m.config.state_dir / FOLDER


def _beside(m, end: str) -> Path:
    return m.server_dir.with_name(m.server_dir.name + end)


def _to_disk(path: Path, data: bytes, like: Path | None = None) -> None:
    """Write a file that has to be there when the power goes (``like``: readable by whom that one is)."""
    with open(path, "wb") as f:
        if like is not None:
            private.keep_access(like, path)
        f.write(data)
        f.flush()
        os.fsync(f.fileno())


def _write_note(m, note: dict) -> None:
    tmp = _folder(m) / (NOTE + ".tmp")
    _to_disk(tmp, json.dumps(note).encode())
    private.replace(tmp, _folder(m) / NOTE)


def _begin(m, archive: Path, players_had: object) -> dict:
    folder, root = _folder(m), m.config.root
    rmtree(folder, ignore_errors=True)
    folder.mkdir(parents=True, exist_ok=True)
    had = [rel for rel in _files() if (root / rel).is_file()]
    for rel in had:
        _to_disk(folder / PurePosixPath(rel).name, private.read_bytes(root / rel), root / rel)
    players = clientpack.client_dir(m.config)
    new = [x for x in players_had if not (players / x).exists()] if isinstance(players_had, dict) else []
    note = {"archive": archive.name, "had": had, "new": new}
    _write_note(m, note)
    return note


def take_out(m, jar: Path) -> None:
    """Delete a mod file from the players' folder, for a roll back: it's kept until that's done."""
    folder = _folder(m)
    if not (folder / NOTE).is_file():
        return jar.unlink()
    (folder / JARS).mkdir(exist_ok=True)
    removal.rename(jar, folder / JARS / jar.name, wait=5)


def restore(archive: Path, m, players_had: object, then) -> dict:
    """backup.restore, with ``then`` (called with its answer): all that's to be written once the server's files are back.
    When something of it fails, a RestoreError says why, and all is as it was."""
    note: dict = {}

    def begin() -> None:
        try:
            note.update(_begin(m, archive, players_had))
        except OSError as e:
            rmtree(_folder(m), ignore_errors=True)
            raise backup.RestoreError(_reason(e)) from e

    def settle(result: dict) -> None:
        _write_note(m, {**note, "worlds": m._worlds()[0]})  # (what's put there after a cut isn't deleted: see _undo)
        then(result)
        private.replace(_folder(m) / NOTE, _folder(m) / DONE)  # (from here on, it's done)
    try:
        result = backup.restore(archive, m.server_dir, lambda: ownfiles.own_files(m), begin=begin, then=settle)
    except Exception as e:
        if not note:
            raise
        log.exception("rolling back to %s failed; undoing it", archive.name)
        try:
            _undo(m)
        except (OSError, ValueError) as again:
            raise backup.RestoreError(f"the roll back to {archive.name} failed: {_reason(e)}. Putting everything back as it was failed "
                                      f"too: {_reason(again)}. It's tried again when the server starts") from e
        if isinstance(e, backup.RestoreError):
            raise
        raise backup.RestoreError(f"the backup {archive.name} can't be restored: {_reason(e)}. The server was left as it was") from e
    rmtree(_folder(m), ignore_errors=True)
    return result


def _reason(e: Exception) -> str:
    if isinstance(e, OSError):
        if e.errno == errno.ENOSPC:
            return "the disk is full"
        if isinstance(e, PermissionError) and (path := e.filename2 or e.filename):
            return (f"{Path(os.fsdecode(path)).name} is open in another program (or Windows won't let Craft Conductor change it): "
                    "close it and try again")
    return str(e)


def recover(m) -> list[str]:
    """What's to be done about a roll back that Craft Conductor was stopped in, and what there's to say of it, a line each.
    Raises a RestoreError when it can't be undone now: the server mustn't start like that."""
    folder, staging, aside = _folder(m), _beside(m, ".restoring"), _beside(m, ".replaced")
    if (folder / DONE).is_file():
        archive = _archive(folder / DONE)
        if m.server_dir.is_dir():  # (not what a later restore, by an older version, was cut off in)
            if not (staging / "server").exists():
                rmtree(staging, ignore_errors=True)
            rmtree(aside, ignore_errors=True)
        rmtree(folder, ignore_errors=True)
        return [f"the roll back to {archive} had finished"]
    if not (folder / NOTE).is_file():
        if folder.exists():  # (it was only beginning)
            rmtree(folder, ignore_errors=True)
        return []
    archive = _archive(folder / NOTE)
    try:
        said = _undo(m, later=True)
    except (OSError, ValueError) as e:
        raise backup.RestoreError(f"Craft Conductor was stopped in the middle of a roll back to {archive}, and putting everything back "
                                  f"as it was before failed: {_reason(e)}") from e
    if said is None:
        return []
    log.warning("a roll back to %s was interrupted; everything was put back as it was before it", archive)
    return [f"the roll back to {archive} was interrupted, so everything was put back as it was before it", *said]


def _archive(path: Path) -> str:
    note = private.read_json(path)
    return str(note.get("archive") or "a backup") if isinstance(note, dict) else "a backup"


def _undo(m, later: bool = False) -> list[str] | None:
    """Everything as it was before the roll back. The settings and the lists first: once they're back they aren't touched
    again, so what's set after a try that couldn't move the folders stays. ``later``: at a start after it was cut off.
    What there's to say, a line each (None: an older version went on with the server since, and nothing was changed)."""
    folder, staging, aside, here = _folder(m), _beside(m, ".restoring"), _beside(m, ".replaced"), m.server_dir
    note = private.read_json(folder / NOTE)
    note = note if isinstance(note, dict) else {}
    ours = (staging / backup.KEPT).is_file()
    if not ours and (aside.exists() or any((folder / PurePosixPath(rel).name).is_file() for rel in _files())):
        rmtree(folder, ignore_errors=True)
        return None
    try:
        _papers_back(m, note)
    finally:  # (also when the rest fails: what's saved until the next try is saved from what's in memory)
        _read_again(m)
    swapped = here.exists() and not (staging / "server").exists()
    if ours and swapped:
        if later and "worlds" in note and "since" not in note:
            note["since"] = m._worlds()[0] != note["worlds"]
            _write_note(m, note)
        removal.rename(here, staging / "server", wait=10)
    if ours and aside.is_dir() and not here.exists():
        removal.rename(aside, here, wait=10)
    said = [x for x in (ours and backup.recover(here, tidy=False) or "").splitlines() if x not in (backup.PUT_BACK, backup.CUT_OFF)]
    if note.get("since") and (staging / "server").exists():
        changed = staging.with_name(f"{staging.name}-{time.strftime('%Y%m%d-%H%M%S')}")
        removal.rename(staging, changed, wait=10)
        said.append(f"the server's folder had changed since: as it was then, it's in {changed}")
    rmtree(staging, ignore_errors=True)
    rmtree(folder, ignore_errors=True)
    return said


def read_again(m) -> None:
    """The settings and the list of what's installed, as they're on disk now: they may be another loader's (#766)."""
    m.lock = lockmod.Lock()  # (empty while the settings are read: with a list, reload_config takes no other loader)
    m.reload_config()
    m.lock = lockmod.load(m.config.root)


def _read_again(m) -> None:
    """``read_again``, for an undo: also when there are no settings, or they can't be read."""
    try:
        if m.config.path.exists():
            return read_again(m)
    except configmod.ConfigError as e:  # (as damaged as they were before the roll back)
        log.warning("the settings that were put back can't be read: %s", e)
    m.lock = lockmod.load(m.config.root)


def _papers_back(m, note: dict) -> None:
    """The settings, the lists and the players' mod files, each as it was. One that can't be written now doesn't keep the
    others from it; the first error is raised after."""
    folder, root, players = _folder(m), m.config.root, clientpack.client_dir(m.config)
    had, new, error = note.get("had"), note.get("new"), None

    def back(rel: str) -> None:
        copy, path = folder / PurePosixPath(rel).name, root / rel
        if copy.is_file():
            if path.is_file() and private.read_bytes(path) == private.read_bytes(copy):
                private.unlink(copy)
            else:
                path.parent.mkdir(parents=True, exist_ok=True)
                private.replace(copy, path)
        elif isinstance(had, list) and rel not in had:
            private.unlink(path)

    def jar_back(jar: Path) -> None:
        players.mkdir(parents=True, exist_ok=True)
        removal.rename(jar, players / jar.name, wait=5)
    jobs = [(back, rel) for rel in _files()]
    for name in (configmod.CONFIG_NAME, lockmod.LOCK_NAME):  # (half written ones: there may be passwords in them)
        jobs += [(private.unlink, x) for x in (root / (name + HALF), *root.glob(f".{name}.*.tmp"))]
    jobs += [(private.unlink, players / x) for x in (new if isinstance(new, list) else []) if clientpack.JAR_NAME.fullmatch(str(x))]
    jobs += [(jar_back, jar) for jar in sorted((folder / JARS).glob("*.jar"))]
    for act, what in jobs:
        try:
            act(what)
        except OSError as e:
            log.error("undoing a roll back: %s couldn't be put back: %s", what, e)
            error = error or e
    if error is not None:
        raise error
