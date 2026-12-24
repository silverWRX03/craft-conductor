"""Which mod files in a server's folder are the owner's own (#595): not the ones Craft Conductor manages (the lock file
has them), nor a modpack's own, nor what an update or an install put there that isn't done.

That last kind is noted in ``.craft-conductor/update-files.json`` (name -> sha1) before it's put there. The note outlives
the update's own (``Manager.journal_path``): an update whose backup is damaged or gone leaves its files in the mods folder,
and the lock file never had them."""

from __future__ import annotations

import json
import logging
import os
import zipfile
from pathlib import Path

from . import backup
from .http import sha1_file

log = logging.getLogger(__name__)

NOTE = "update-files.json"


def _same(path: Path, sha1: str) -> bool:
    try:
        return path.is_file() and sha1_file(path) == sha1
    except OSError:
        return False


def _there(m, name: str, put: dict[str, str]) -> bool:
    """A file in the mods folder is one an update put there: as it was, switched off since ("x.jar.disabled", and no
    "x.jar"), or what came of it when copying it was cut off."""
    path, jar = m.mods_dir / name, name.removesuffix(backup.OFF)
    if jar not in put or (jar != name and (m.mods_dir / jar).exists()):
        return False
    try:
        return path.is_file() and (sha1_file(path) == put[jar] or not zipfile.is_zipfile(path))
    except OSError:  # (can't tell: the owner's, so it's never lost)
        return False


def _note(m) -> Path:
    return m.config.state_dir / NOTE


def _put(m) -> dict[str, str]:
    """The files updates that aren't done put in the mods folder: name -> sha1."""
    try:
        files = json.loads(_note(m).read_text(encoding="utf-8"))
        return {str(k): str(v) for k, v in files.items()} if isinstance(files, dict) else {}
    except FileNotFoundError:
        pass
    except (OSError, ValueError):
        return {}
    try:  # (an update that 0.31.4 or older was cut off in: its files are the ones it had ready)
        return {p.name: sha1_file(p) for p in (m.staging_dir / "mods").glob("*.jar")} if m.journal_path.exists() else {}
    except OSError:
        return {}


def _write(m, files: dict[str, str]) -> None:
    path = _note(m)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(NOTE + ".tmp")
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(files, f)
        f.flush()
        os.fsync(f.fileno())  # (as Manager's note: it's for when the power goes)
    os.replace(tmp, path)


def _packs(m) -> dict[str, str]:
    """The modpack's own files in the mods folder, as the pack has them: name -> sha1."""
    from .packupdate import load_state
    folder = m.mods_dir.relative_to(m.server_dir).as_posix() + "/"
    return {rel[len(folder):]: str(sha1).lower() for rel, sha1 in load_state(m.config.root)["files"].items() if rel.startswith(folder)}


def own_files(m) -> list[str]:
    """The owner's own mod files in the server folder, on or off (paths in it)."""
    packs, put = _packs(m), _put(m)
    names = [*m.unmanaged_jars(), *(x + backup.OFF for x in m.disabled_jars())]

    def the_packs(name: str) -> bool:  # (it can have both again)
        jar = name.removesuffix(backup.OFF)
        return jar in packs and _same(m.mods_dir / name, packs[jar])
    folder = m.mods_dir.relative_to(m.server_dir).as_posix()
    return [f"{folder}/{name}" for name in names if not the_packs(name) and not _there(m, name, put)]


def _managed(m) -> dict[str, str]:
    """The mod files the lock file lists: name -> sha1 ("" for one from a site that gives another checksum)."""
    return {x.filename: (x.sha1 or "").lower() for x in m.lock.mods if not x.datapack}


def expect(m, files: dict[str, str]) -> None:
    """Note the files an update is about to put in the mods folder (name -> sha1): not what the lock file lists, nor
    one the owner has there already, on or off (that stays theirs)."""
    managed = _managed(m)
    new = {name: sha1.lower() for name, sha1 in files.items() if managed.get(name) != sha1.lower()
           and not any(_same(m.mods_dir / x, sha1.lower()) for x in (name, name + backup.OFF))}
    _write(m, {**_put(m), **new})


def expect_the_packs(m, target: Path, sha1: str) -> None:
    """The same for a modpack's own file, about to be put at ``target`` (anywhere in the server folder)."""
    if target.parent == m.mods_dir and target.suffix == ".jar":
        expect(m, {target.name: sha1})


def keep_listed(m) -> None:
    """Before the mod list and the pack's record are put back and the mods folder isn't: what's in it now by them."""
    replace(m, {**_put(m), **_packs(m), **{name: sha1 or sha1_file(m.mods_dir / name) for name, sha1 in _managed(m).items()
                                           if (m.mods_dir / name).is_file()}})


def keep_note(m) -> None:
    """Before the files an update had ready are removed: an older version's update told by them alone (``_put``)."""
    if not _note(m).exists():
        replace(m, _put(m))


def settle(m) -> None:
    """After an update, done or put back: only what's still there and nothing else lists stays noted."""
    if not _note(m).exists():
        return
    managed, packs, put = _managed(m), _packs(m), _put(m)
    replace(m, {name: sha1 for name, sha1 in put.items() if name not in managed and packs.get(name) != sha1
                and (_there(m, name, put) or _there(m, name + backup.OFF, put))})


def replace(m, files: dict[str, str]) -> None:
    """Note these files, and no others."""
    try:
        if files:
            _write(m, files)
        else:
            _note(m).unlink(missing_ok=True)
    except OSError as e:
        log.warning("couldn't write %s: %s", NOTE, e)
