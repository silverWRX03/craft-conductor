"""Which mod files in a server's folder are the owner's own (#595): not the ones Craft Conductor manages (the lock file
has them), nor a modpack's own, nor what an update or an install put there that isn't done.

That last kind is noted in ``.craft-conductor/update-files.json`` before it's put there: {"mods": {name: sha1}} for the files
of listed mods, {"pack": {path in the server folder: sha1}} for a modpack's own (its settings files too). The note outlives
the update's own (``Manager.journal_path``): an update whose backup is damaged or gone leaves its files there, and neither
the lock file nor the pack's record ever had them. The next update takes such a mod's file out; a file of the pack's own
only goes with an update of the pack (#644).

{"maybe": {name: [sha1, key of a mod]}} in it are other builds of a mod, which a restore put back: they count as the
owner's own files, and are switched off when an update puts that mod in (#702)."""

from __future__ import annotations

import itertools
import json
import logging
import os
import zipfile
from pathlib import Path

from . import backup, private, removal
from .http import sha1_file

log = logging.getLogger(__name__)

NOTE = "update-files.json"


def _same(path: Path, sha1: str) -> bool:
    try:
        return path.is_file() and sha1_file(path) == sha1
    except OSError:
        return False


def _another(path: Path, sha1: str) -> bool:
    """A whole mod file that isn't the one with this sha1 (nor half of it, from when copying it was cut off)."""
    try:
        return zipfile.is_zipfile(path) and sha1_file(path) != sha1
    except OSError:
        return False


def _there(m, name: str, put: dict[str, str], whole: bool = False) -> bool:
    """A file in the mods folder is one an update put there: as it was, or (not ``whole``) what came of it when copying
    it was cut off; also switched off since ("x.jar.disabled")."""
    path, jar = m.mods_dir / name, name.removesuffix(backup.OFF)
    if jar not in put:
        return False
    try:
        return path.is_file() and (sha1_file(path) == put[jar] or not whole and not zipfile.is_zipfile(path)
                                   and (jar == name or not (m.mods_dir / jar).exists()))
    except OSError:  # (can't tell: the owner's, so it's never lost)
        return False


def _note(m) -> Path:
    return m.config.state_dir / NOTE


def _noted(m) -> tuple[dict[str, str], dict[str, str]]:
    """What updates that aren't done put there: listed mods' files in the mods folder (name -> sha1), and a modpack's own
    files (path in the server folder -> sha1)."""
    def read(files: object) -> dict[str, str]:
        return {str(k): str(v) for k, v in files.items()} if isinstance(files, dict) else {}
    try:
        note = json.loads(private.read_text(_note(m)))
        if isinstance(note, dict) and not note.keys() <= {"mods", "pack", "maybe"}:
            # (An earlier build's, name -> sha1: with a modpack it can't tell which are the pack's own, so none is taken for a mod's.)
            note = {"mods": note} if m.config.modpack is None else {"pack": {_folder(m) + k: v for k, v in note.items()}}
        return (read(note.get("mods")), read(note.get("pack"))) if isinstance(note, dict) else ({}, {})
    except FileNotFoundError:
        pass
    except (OSError, ValueError):
        return {}, {}
    try:  # (an update that 0.31.4 or older was cut off in: its files are the ones it had ready)
        return {p.name: sha1_file(p) for p in (m.staging_dir / "mods").glob("*.jar")} if m.journal_path.exists() else {}, {}
    except OSError:
        return {}, {}


def maybe_yours(m) -> dict[str, tuple[str, str]]:
    """The mod files that a restore put back and that may be the owner's: name -> its sha1 and the mod (key) it's a build of."""
    try:
        found = json.loads(private.read_text(_note(m))).get("maybe") or {}
        return {str(name): (str(sha1), str(key)) for name, (sha1, key) in found.items()}
    except (OSError, ValueError, TypeError, AttributeError):
        return {}


def _folder(m) -> str:
    return m.mods_dir.relative_to(m.server_dir).as_posix() + "/"


def _in_mods(m, files: dict[str, str]) -> dict[str, str]:
    """The ones of these files (path in the server folder -> sha1) that are in the mods folder: name -> sha1."""
    folder = _folder(m)
    return {rel[len(folder):]: str(sha1).lower() for rel, sha1 in files.items() if rel.startswith(folder)}


def _put(m) -> dict[str, str]:
    """All that updates that aren't done put in the mods folder: name -> sha1."""
    listed, pack = _noted(m)
    return {**listed, **_in_mods(m, pack)}


def _write(m, listed: dict[str, str], pack: dict[str, str], maybe: dict[str, tuple[str, str]]) -> None:
    path = _note(m)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(NOTE + ".tmp")
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump({"mods": listed, "pack": pack, **({"maybe": maybe} if maybe else {})}, f)
        f.flush()
        os.fsync(f.fileno())  # (as Manager's note: it's for when the power goes)
    private.replace(tmp, path)


def _packs(m) -> dict[str, str]:
    """The modpack's own files in the mods folder, as the pack has them: name -> sha1."""
    from .packupdate import load_state
    return _in_mods(m, load_state(m.config.root)["files"])


def own_files(m, undoing: bool = False) -> list[str]:
    """The owner's own mod files in the server folder, on or off (paths in it). ``undoing`` an update: also another
    file by the name of a mod the lock file lists (the update had taken that mod's file out, or it was changed)."""
    packs, put = _packs(m), _put(m)
    names = [*m.unmanaged_jars(), *(x + backup.OFF for x in m.disabled_jars())]
    if undoing:  # (as the folder spells it: on Windows an update's Good.jar is there by the name good.jar too)
        here = {p.name for p in m.mods_dir.glob("*.jar")}
        names += [name for name, sha1 in _managed(m).items() if name in here and sha1 and _another(m.mods_dir / name, sha1)]

    def the_packs(name: str) -> bool:  # (it can have both again)
        jar = name.removesuffix(backup.OFF)
        return jar in packs and _same(m.mods_dir / name, packs[jar])
    folder = m.mods_dir.relative_to(m.server_dir).as_posix()
    return [f"{folder}/{name}" for name in names if not the_packs(name) and not _there(m, name, put)]


def _managed(m) -> dict[str, str]:
    """The mod files the lock file lists: name -> sha1 ("" for one from a site that gives another checksum)."""
    return {x.filename: (x.sha1 or "").lower() for x in m.lock.mods if not x.datapack}


def not_yours(m, name: str) -> tuple[Path, str] | None:
    """The mod file by this name that isn't the owner's own, and its sha1: one a mod on the list has (also when the file
    is gone), or one there that's the modpack's, or an update's. Capitals aside: Windows takes them for the same name."""
    for x, sha1 in _managed(m).items():
        if x.lower() == name.lower():
            path = m.mods_dir / x
            return path, sha1_file(path) if path.is_file() else sha1
    path = m.mods_dir / name
    if not path.is_file() or any((m.server_dir / rel).samefile(path) for rel in own_files(m)):
        return None
    return path, sha1_file(path)


def left_behind(m) -> list[Path]:
    """What an update that was cut off or couldn't be undone left in the mods folder, switched on: the next one takes it
    out (#644). Not a file of a modpack's own: only the pack's next update knows whether it still has that one."""
    listed, pack = _noted(m)
    managed, packs, put = _managed(m), _packs(m), _in_mods(m, pack)
    return [m.mods_dir / name for name, sha1 in listed.items()
            if name not in managed and packs.get(name) != sha1 and name not in put and _there(m, name, listed)]


def the_packs_left(m) -> dict[str, str]:
    """The modpack's own files that an update of the pack put in the server folder and wasn't done with, as they are there
    now (path in it -> sha1): the pack's as much as the ones in its record."""
    pack = _noted(m)[1]
    put, folder = _in_mods(m, pack), _folder(m)
    return {rel: sha1_file(m.server_dir / rel) for rel, sha1 in pack.items()
            if (_there(m, rel[len(folder):], put) if rel.startswith(folder) else _same(m.server_dir / rel, sha1))}


def in_the_way(m, files: dict[str, str]) -> list[Path]:
    """The owner's own files that have the name of one an update is about to put in the mods folder (name -> sha1),
    and aren't that very file. Asked before ``expect``."""
    coming = {name.lower(): name for name in files}
    if not any(name.lower() in coming for name in m.unmanaged_jars()):
        return []
    out = []
    for path in (m.server_dir / rel for rel in own_files(m)):
        name = coming.get(path.name.lower())  # (Windows takes Mine.jar and mine.jar for the same name, Linux doesn't)
        if name and (m.mods_dir / name).exists() and (m.mods_dir / name).samefile(path) and not _same(path, files[name].lower()):
            out.append(path)
    return out


def in_place_of_a_mods(m) -> list[Path]:
    """The owner's own builds put over the file of a mod that the lock file lists: an update takes that file out."""
    managed = _managed(m)
    return [path for path in (m.server_dir / rel for rel in own_files(m, undoing=True)) if path.name in managed]


def other_builds(m, plan) -> list[Path]:
    """The files there that may be the owner's (``maybe_yours``) and are another build of a mod that ``plan`` has: with
    both, the server wouldn't start. Not one of the modpack's own."""
    maybe, packs = maybe_yours(m), _packs(m)
    keys = {key for x in plan.mods for key in (x.key, x.listed_as)} if maybe else set()
    return [m.mods_dir / name for name in (m.unmanaged_jars() if keys else ()) if name in maybe and name not in packs
            and maybe[name][1] in keys and _same(m.mods_dir / name, maybe[name][0])]


def put_aside(path: Path, taken: bool = True) -> Path:
    """Switch an owner's own mod file off, under another name if an update's file gets the one it had (``taken``)."""
    dest = path.with_name(path.name + backup.OFF)
    if taken or dest.exists():
        dest = backup.free_name(path)
    removal.rename(path, dest, wait=5)
    log.info("your own %s is %s now: an update has a file of that name, or that mod", path.name, dest.name)
    return dest


def free_beside(path: Path) -> Path:
    """The name for a copy of an owner's file beside it ("map.conf.old")."""
    return next(x for n in itertools.count(1) if not (x := path.with_name(f"{path.name}.old{n if n > 1 else ''}")).exists())


def names(files: list[str]) -> str:
    """Mod files in a message: the first five, by the names they have switched on."""
    return ", ".join(x.removesuffix(backup.OFF) for x in files[:5]) + (", …" if len(files) > 5 else "")


def same_name(files: list[str]) -> str:
    return f"Same file name as the update's, so kept but switched off: {names(files)}"


def another_build(files: list[str]) -> str:
    return f"Maybe a file of your own, so kept but switched off: {names(files)}"


def added_since(files: list[str]) -> str:
    """What's said of what snapshots.undo_update kept: mod files, and worlds and .zip files (a line each)."""
    said = []
    if mods := [x for x in files if x.endswith(".jar")]:
        said.append(f"Added since the update began, so kept but switched off: {names(mods)}")
    if others := [x for x in files if x not in mods]:
        said.append(f"Added since the update began, so kept in the server's folder: {names(others)}")
    return "\n".join(said)


def expect(m, files: dict[str, str]) -> None:
    """Note the files an update is about to put in the mods folder (name -> sha1): not what the lock file lists, nor
    one the owner has there already, on or off (that stays theirs)."""
    managed = _managed(m)
    new = {name: sha1.lower() for name, sha1 in files.items() if managed.get(name) != sha1.lower()
           and not any(_same(m.mods_dir / x, sha1.lower()) for x in (name, name + backup.OFF))}
    listed, pack = _noted(m)
    _write(m, {**listed, **new}, pack, maybe_yours(m))


def expect_the_packs(m, files: dict[str, str]) -> None:
    """The same for the own files of a modpack's new version (path in the server folder -> sha1), before the first is put."""
    from .packupdate import load_state
    before, (listed, pack), put = load_state(m.config.root)["files"], _noted(m), _put(m)
    new = {rel: sha1.lower() for rel, sha1 in files.items() if before.get(rel) != sha1.lower() and (
        rel.removeprefix(_folder(m)) in put or not any(_same(m.server_dir / (rel + x), sha1.lower()) for x in ("", backup.OFF)))}
    if new:
        _write(m, listed, {**pack, **new}, maybe_yours(m))


def keep_listed(m) -> None:
    """Before the mod list and the pack's record are put back and the mods folder isn't: what's in it now by them."""
    listed, pack = _noted(m)
    replace(m, {**listed, **{name: sha1 or sha1_file(m.mods_dir / name) for name, sha1 in _managed(m).items()
                             if (m.mods_dir / name).is_file()}}, {**pack, **{_folder(m) + name: sha1 for name, sha1 in _packs(m).items()}},
            maybe_yours(m))


def keep_note(m) -> None:
    """Before the files an update had ready are removed: an older version's update told by them alone (``_put``)."""
    if not _note(m).exists():
        replace(m, *_noted(m))


def settle(m, whole: bool = False) -> None:
    """After an update, done or put back, and at each start: only what's still there and nothing else lists stays noted.
    (One deleted by hand and put there again later is the owner's. One switched off stays noted when a later update puts
    the same file there once more.) ``whole``: the backup from before the update is back, so none is there half."""
    if not _note(m).exists():
        return
    from .packupdate import load_state
    before, (listed, pack) = load_state(m.config.root)["files"], _noted(m)
    managed, packs, folder = _managed(m), _packs(m), _folder(m)

    def stays(name: str, put: dict[str, str]) -> bool:
        return _there(m, name + backup.OFF, put, whole) \
            or name not in managed and packs.get(name) != put[name] and _there(m, name, put, whole)
    put = _in_mods(m, pack)
    replace(m, {name: sha1 for name, sha1 in listed.items() if stays(name, listed)},
            {rel: sha1 for rel, sha1 in pack.items() if (stays(rel[len(folder):], put) if rel.startswith(folder) else
                                                         before.get(rel) != sha1 and _same(m.server_dir / rel, sha1))},
            {name: x for name, x in maybe_yours(m).items() if managed.get(name) != x[0]})  # (on the list by now: Craft Conductor's)


def replace(m, listed: dict[str, str], pack: dict[str, str] | None = None, maybe: dict[str, tuple[str, str]] | None = None) -> None:
    """Note these files (``listed``: as ``expect``, ``pack``: as ``expect_the_packs``, ``maybe``: as ``maybe_yours``), and no others."""
    try:
        if listed or pack or maybe:
            _write(m, listed, pack or {}, maybe or {})
        else:
            _note(m).unlink(missing_ok=True)
    except OSError as e:
        log.warning("couldn't write %s: %s", NOTE, e)
