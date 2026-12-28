"""Snapshots: a backup plus a note of what the server was, so backups can say what changed and a
roll back puts the whole server back (its craft-conductor settings and mod list too, not only its files).

Next to each backup ``<name>.tar.gz`` is ``<name>.tar.gz.json``: Minecraft and loader versions, the
mods, the server's settings (server.properties), a fingerprint of each mod config file, the world's
size, and the text of ``craft-conductor.toml`` and ``craft-conductor.lock.json`` at the time. Backups made before craft-conductor
0.15 have no note: they restore as before (the files only).
"""

from __future__ import annotations

import base64
import copy
import errno
import hashlib
import filecmp
import json
import logging
import os
import re
import shutil
import tarfile
import time
import tomllib
import zlib
from pathlib import Path, PurePosixPath

from . import backup, clientpack, config as configmod, lock as lockmod, lockbox, ownfiles, parts, private, safearchive, wholeback
from .config import CONFIG_NAME
from .http import sha1_file
from .properties import SECRET_KEYS, read_properties

log = logging.getLogger(__name__)

NOTE = ".json"
CONFIG_FILES = 3000                 # config files fingerprinted at most
SECRET = re.compile(r"password|secret|token", re.I)  # settings never shown in a list of changes


def note_path(archive: Path) -> Path:
    return archive.with_name(archive.name + NOTE)


def _folder_size(path: Path) -> int:
    total = 0
    for dirpath, _, filenames in os.walk(path):
        for name in filenames:
            try:
                total += os.lstat(os.path.join(dirpath, name)).st_size
            except OSError:
                pass
    return total


PACK_STATE = f"{configmod.STATE_DIR}/modpack.json"  # (packupdate.state_path: the pack a server was made from)


def describe(m) -> dict:
    """What the server is now (the same fields as a snapshot's note)."""
    sd, root = m.server_dir, m.config.root
    props = read_properties(sd / "server.properties")
    configs: dict[str, str] = {}
    folder = sd / "config"
    if folder.is_dir():
        for path in sorted(folder.rglob("*"))[:CONFIG_FILES]:
            if path.is_file() and path.stat().st_size <= 2_000_000:
                try:
                    configs[path.relative_to(sd).as_posix()] = hashlib.sha1(path.read_bytes()).hexdigest()
                except OSError:
                    pass
    for_players: dict[str, str] = {}  # (your own files for players, #595)
    for path in clientpack.local_jars(m.config):
        try:
            for_players[path.name] = sha1_file(path)
        except OSError:
            for_players[path.name] = ""
    lk = m.lock
    level = props.get("level-name") or "world"
    # (your own files among the server's mods, and the player lists: a roll back puts them back too, #805)
    own = {}
    for rel in ownfiles.own_files(m):
        try:
            own[rel] = sha1_file(sd / rel)
        except OSError:
            own[rel] = ""

    def text(name: str) -> str | None:
        try:
            return configmod.read_text(root / name)
        except OSError:
            return None
    # A pack update writes its new settings before its backup is made: the backup is of the server as it
    # was, so its note holds the settings and the pack's record from before them (#358).
    before = getattr(m, "settings_before", None)
    toml = before["toml"] if before else text(CONFIG_NAME)
    if toml and getattr(m, "leaving", None):  # (the mods that go with this update are still in: rolling back to it keeps them)
        toml = configmod.with_mods(toml, m.leaving["mods"], m.leaving["before"], m.leaving["after"])
    toml, props = _without(toml, props, _secrets(toml, props))  # (never a password or key in a note)
    return {
        "pack": before["pack"] if before else text(PACK_STATE),
        "time": time.time(), "minecraft": lk.minecraft, "loader": lk.loader, "loader_version": lk.loader_version,
        "mods": {x.key: {"name": x.name, "version": x.version_number} for x in lk.mods},
        "properties": props, "configs": configs, "world_bytes": _folder_size(sd / level) if (sd / level).is_dir() else 0,
        "toml": toml, "lock": text(lockmod.LOCK_NAME),
        "client_mods": for_players, "own_mods": own, "players": {name: _entries(sd / name) for name in PLAYER_LISTS},
    }


PLAYER_LISTS = ("whitelist.json", "ops.json", "banned-players.json")


def _entries(path: Path) -> str:
    """What's in one of Minecraft's player lists, as a checksum: the same players in another order or spelling are the same."""
    try:
        entries = json.loads(path.read_text(encoding="utf-8-sig"))
        entries = sorted(json.dumps(x, sort_keys=True) for x in entries) if isinstance(entries, list) else [json.dumps(entries)]
    except FileNotFoundError:
        entries = []
    except (OSError, ValueError):
        return ""
    return hashlib.sha1("\n".join(entries).encode()).hexdigest()


def _secrets(toml: str | None, props: dict) -> dict:
    """The passwords and keys in craft-conductor.toml's text and server.properties' settings:
    {"toml": {"table.key": value}, "properties": {key: value}}."""
    found = {"toml": {}, "properties": {k: str(v) for k, v in props.items() if k in SECRET_KEYS and str(v).strip()}}
    if toml and any(key in toml for _, key in configmod.SECRETS):
        try:
            data = tomllib.loads(toml)
        except tomllib.TOMLDecodeError:
            data = {}
        for table, key in configmod.SECRETS:
            value = data.get(table, {}).get(key) if isinstance(data.get(table), dict) else None
            if isinstance(value, str) and value.strip():
                if (table, key) == ("web", "password"):
                    from . import webauth
                    if not webauth.is_hashed(value):  # (a password is only ever kept as its hash)
                        value = webauth.hash_password(value)
                found["toml"][f"{table}.{key}"] = value
    return found


def _without(toml: str | None, props: dict, found: dict) -> tuple[str | None, dict]:
    for dotted in found["toml"]:
        table, key = dotted.split(".", 1)
        toml = configmod.with_value(toml, table, key, '""')
    return toml, {k: ("" if k in found["properties"] else v) for k, v in props.items()}


def _sealed(found: dict) -> str:
    return base64.b64encode(lockbox.lock(json.dumps(found).encode())).decode()


def _opened(sealed: str) -> dict:
    data = json.loads(lockbox.unlock(base64.b64decode(sealed)))
    if not isinstance(data, dict):
        raise ValueError("the locked part of the note is damaged")
    return {"toml": dict(data.get("toml") or {}), "properties": dict(data.get("properties") or {})}


_secured_folders: set[str] = set()


def secure_notes_once(folder: Path) -> None:
    """Notes made before backups locked their secrets can hold passwords and keys as they were
    written: lock them (each backups folder once while Craft Conductor runs)."""
    if str(folder) in _secured_folders:
        return
    _secured_folders.add(str(folder))
    try:
        notes = list(folder.glob("*" + NOTE))
    except OSError:
        return
    for path in notes:
        try:
            note = json.loads(private.read_text(path))
            if not isinstance(note, dict) or not isinstance(note.get("properties", {}), dict):
                continue
            found = _secrets(note.get("toml"), note.get("properties") or {})
            if not found["toml"] and not found["properties"]:
                continue
            if note.get("secrets"):  # (some locked already: keep those, add these)
                old = _opened(note["secrets"])
                found = {"toml": {**found["toml"], **old["toml"]}, "properties": {**found["properties"], **old["properties"]}}
            note["toml"], note["properties"] = _without(note.get("toml"), note.get("properties") or {}, found)
            note["secrets"] = _sealed(found)
            private.write_text(path, json.dumps(note))
            log.info("the note of the backup %s keeps its passwords and keys locked to this computer now",
                     path.name[: -len(NOTE)])
        except (OSError, ValueError, lockbox.LockedElsewhere):
            continue


def record(archive: Path, m, holds=None) -> None:
    """Write the note next to a backup just made (never fails the backup). Its passwords and keys
    are left out, or locked to this computer when the backup holds "secrets" (``holds``, as for
    backup.create). It's this account's only."""
    try:
        note = describe(m)
        if "secrets" in set(parts.COMPLETE if holds is None else holds):
            found = _secrets(configmod.read_text(m.config.path) if m.config.path.exists() else None,
                             read_properties(m.server_dir / "server.properties"))
            if found["toml"] or found["properties"]:
                note["secrets"] = _sealed(found)
        private.write_text(note_path(archive), json.dumps(note))
    except Exception:
        log.exception("couldn't note what's in the backup %s", archive.name)


def load(archive: Path) -> dict | None:
    try:
        return json.loads(private.read_text(note_path(archive)))
    except (OSError, ValueError):
        return None


def _mb(n: int) -> str:
    return f"{abs(n) / 1e6:.0f} MB" if abs(n) >= 1e6 else f"{abs(n) / 1e3:.0f} KB"


def _type_name(loader: str) -> str:
    from .planner import LOADER_NAMES
    return LOADER_NAMES.get(loader, loader)


EMPTY = "(empty)"


def changes(before: dict, after: dict) -> list[str]:
    """What changed from ``before`` to ``after``, in plain words, most important first."""
    out: list[str] = []
    types = before.get("loader"), after.get("loader")
    if another := all(types) and types[0] != types[1]:
        out.append(f"Server type {_type_name(types[0])} → {_type_name(types[1])}")
    if before.get("minecraft") != after.get("minecraft"):
        out.append(f"Minecraft {before.get('minecraft') or '(not installed)'} → {after.get('minecraft') or '(not installed)'}")
    if not another and before.get("loader_version") != after.get("loader_version") and before.get("minecraft") == after.get("minecraft"):
        out.append(f"{after.get('loader') or 'loader'} {before.get('loader_version')} → {after.get('loader_version')}")
    bm, am = before.get("mods", {}), after.get("mods", {})
    for key in sorted(set(am) - set(bm), key=lambda k: am[k]["name"].lower()):
        out.append(f"+ {am[key]['name']} {am[key]['version']}")
    for key in sorted(set(bm) - set(am), key=lambda k: bm[k]["name"].lower()):
        out.append(f"− {bm[key]['name']} {bm[key]['version']}")
    for key in sorted(set(am) & set(bm), key=lambda k: am[k]["name"].lower()):
        if am[key]["version"] != bm[key]["version"]:
            out.append(f"~ {am[key]['name']} {bm[key]['version']} → {am[key]['version']}")
    bp, ap = before.get("properties", {}), after.get("properties", {})
    for key in sorted(k for k in set(bp) | set(ap) if not SECRET.search(k)):
        if bp.get(key) != ap.get(key):
            out.append(f"Setting {key}: {bp.get(key, '(none)') or EMPTY} → {ap.get(key, '(none)') or EMPTY}")
    bc, ac = before.get("configs", {}), after.get("configs", {})
    changed = sorted(p for p in set(bc) | set(ac) if bc.get(p) != ac.get(p))
    if changed:
        shown = ", ".join(changed[:3])
        out.append(f"Mod config files changed: {shown}" + (f" and {len(changed) - 3} more" if len(changed) > 3 else ""))
    # (a note from before 0.31.5 doesn't have these: nothing is said of them then)
    was, now = ({(key, name): sha1 for key in ("own_mods", "client_mods") if key in before and key in after
                 for name, sha1 in note[key].items()} for note in (before, after))
    yours = sorted({PurePosixPath(k[1]).name.removesuffix(backup.OFF) for k in set(was) | set(now) if was.get(k) != now.get(k)}, key=str.lower)
    if yours:
        shown = ", ".join(yours[:3])
        out.append(f"Your own mod files changed: {shown}" + (f" and {len(yours) - 3} more" if len(yours) > 3 else ""))
    lists = [x for x in PLAYER_LISTS if "players" in before and "players" in after and before["players"].get(x) != after["players"].get(x)]
    if lists:
        out.append(f"Player lists changed: {', '.join(lists)}")
    if (before.get("toml") or "") != (after.get("toml") or "") and before.get("toml") is not None:
        out.append("craft-conductor's settings for the server changed")
    grew = (after.get("world_bytes") or 0) - (before.get("world_bytes") or 0)
    if abs(grew) >= 5_000_000:
        out.append(f"The world {'grew' if grew > 0 else 'shrank'} by {_mb(grew)}")
    return out


_listed: dict[Path, tuple[tuple, dict]] = {}  # (the Backups page asks every few seconds)


def listing(backups_dir: Path) -> dict[str, dict]:
    """For each backup: whether it's a full snapshot, and what changed since the one before it.
    Worked out again only when a backup or a note changes."""
    archives = backup.list_backups(backups_dir)
    stamp = tuple((a.name, *_mtime(note_path(a))) for a in archives)
    cached = _listed.get(backups_dir)
    if cached and cached[0] == stamp:
        return cached[1]
    out = _listing(archives)
    if len(_listed) > 50:
        _listed.clear()
    _listed[backups_dir] = (stamp, out)
    return out


def _mtime(path: Path) -> tuple[int, int]:
    try:
        st = path.stat()
        return st.st_mtime_ns, st.st_size
    except OSError:
        return 0, 0


def _listing(archives: list[Path]) -> dict[str, dict]:
    out: dict[str, dict] = {}
    previous = None
    for archive in archives:  # oldest first
        note = load(archive)
        out[archive.name] = {"snapshot": note is not None, "minecraft": (note or {}).get("minecraft"),
                             "mods": len((note or {}).get("mods", {})),
                             "changes": changes(previous, note) if note and previous else None}
        previous = note or previous
    return out


LINK_SETTINGS = ("enabled", "token", "expires")  # ([client]: the friends' download, its link and until when it works)


def _links(root: Path, m) -> dict:
    """The invite link's settings as they are now."""
    try:
        client = configmod.load(root).client
    except (configmod.ConfigError, OSError):
        client = m.config.client
    return {key: getattr(client, key) for key in LINK_SETTINGS}


def _with_links(text: str, links: dict) -> str:
    """A craft-conductor.toml's text with the invite link as in ``links``: only what differs is written."""
    try:
        then = tomllib.loads(text).get("client")
    except tomllib.TOMLDecodeError:
        then = None
    then = then if isinstance(then, dict) else {}
    for key, value in links.items():
        if then.get(key, type(value)()) != value:
            text = configmod.with_value(text, "client", key, json.dumps(value))
    return text


FOLDERS = (("server", "dir"), ("backups", "dir"), ("backups", "copy_to"))  # (where this computer keeps the server's things)


def _with_folders(text: str, current: str | None, m) -> str:
    """A craft-conductor.toml's text with the folders the server uses now (``current``: its text now). The backup's own may be
    another server's (it was imported since) or another computer's, or lose the backups that moved (#136, #706)."""
    try:
        now = tomllib.loads(current or "")
    except tomllib.TOMLDecodeError:
        now = {}
    if not now:  # (its settings are gone or damaged: as they were when they were last read)
        c, root = m.config, m.config.root
        now = {"server": {"dir": _in_root(c.server.dir, root)}, "backups": {
            "dir": _in_root(c.backups.dir, root), **({"copy_to": str(c.backups.copy_to)} if c.backups.copy_to else {})}}
    for table, key in FOLDERS:
        value = now.get(table, {}).get(key)
        text = configmod.without_value(text, table, key) if value is None else \
            configmod.with_value(text, table, key, configmod.toml_string(str(value)))
    return text


def _in_root(path: Path, root: Path) -> str:
    root = root.resolve()
    return path.relative_to(root).as_posix() if path.is_relative_to(root) else str(path)


def _own_files_as_then(m, players_had: object, result: dict, undoing: bool = False) -> list[str]:
    """After a restore: each of the owner's own mod files back on the side it was on at the backup, the server's or
    players' (#595). The names of the ones the backup hasn't got: they're in the mods folder, switched off.
    ``players_had``: the files players had then, name -> sha1. ``undoing`` an update: what they got since stays theirs."""
    kept = dict(result["own"])
    # (A backup from before the fix doesn't say who had what; one without the mods left them as they are now.)
    if isinstance(players_had, dict) and m.loader.mods_folder == "mods" and "mods" not in result["kept"]:
        players = clientpack.client_dir(m.config)
        in_backup = {PurePosixPath(rel).name.removesuffix(backup.OFF): sha1_file(m.server_dir / rel)
                     for rel in ownfiles.own_files(m) if rel not in kept.values()}
        kept_sha1 = {rel: sha1_file(m.server_dir / as_file) for rel, as_file in kept.items()}
        on_server: dict[str, Path] = {}  # (every mod file there by its sha1, once one is looked for)
        for name, sha1 in players_had.items():
            if not clientpack.JAR_NAME.fullmatch(name):
                continue
            theirs = players / name
            # (the very file they had, also when it was kept under another name; without it, the one of that name)
            found = [rel for rel in kept if kept_sha1[rel] == sha1]
            found += [rel for rel in kept if PurePosixPath(rel).name.removesuffix(backup.OFF) == name and rel not in found]
            if not theirs.exists():
                if not found and not on_server:
                    on_server = {sha1_file(p): p for p in m.mods_dir.glob("*.jar*") if p.is_file()}
                jar = m.server_dir / kept[found[0]] if found else on_server.get(sha1)  # (both had it then: the server keeps its own)
                if jar is None:
                    continue
                players.mkdir(parents=True, exist_ok=True)
                shutil.copy2(jar, theirs)
            for rel in found:
                if filecmp.cmp(m.server_dir / kept[rel], theirs, shallow=False):
                    (m.server_dir / kept.pop(rel)).unlink()
        for jar in [] if undoing else clientpack.local_jars(m.config):
            if jar.name not in players_had and (jar.name in in_backup or sha1_file(jar) in in_backup.values()):
                as_file = backup.keep_switched_off(jar, m.mods_dir / jar.name)  # (None: the server has this very file)
                wholeback.take_out(m, jar)
                if as_file is not None:
                    kept[jar.name] = as_file
    return _own_names(kept)


def _own_names(kept: dict[str, str]) -> list[str]:
    return sorted(PurePosixPath(as_file).name.removesuffix(backup.OFF) for as_file in kept.values())


def _kept(own: list[str]) -> str:
    return f"Not in this backup, so kept but switched off: {ownfiles.names(own)}"


def undo_update(archive: Path, m) -> list[str]:
    """Put the server's files back after an update that failed or was cut off, its mod list being still the one from
    before it: the names of the owner's own mod files that aren't in the backup, treated as in roll_back, and of the
    worlds and .zip files that they put there since, which stay (ownfiles.added_since says both)."""
    note = load(archive) or {}
    result = backup.restore(archive, m.server_dir, lambda: ownfiles.own_files(m, undoing=True), lambda new: _put_there_since(m, new))
    ownfiles.settle(m, whole=True)
    try:
        own = _own_files_as_then(m, note.get("client_mods"), result, undoing=True)
    except OSError as e:  # (nothing is lost: it's on the side it's on, or switched off in the mods folder)
        log.warning("undoing an update: couldn't put a mod file of your own back where it was: %s", e)
        own = _own_names(result["own"])
    return own + result["since"]


def _put_there_since(m, new: Path) -> list[str]:
    """What's at the top of the server's folder and not in its backup, unpacked at ``new``, and is a world (a folder with
    one in it, up to two folders down) or a .zip: somebody put it there while the update went on (#689). Not the server's
    own world (its start makes that), nor what a modpack's new version brought."""
    from .manager import ITS_OWN
    levels = {(read_properties(folder / "server.properties").get("level-name") or "world").split("/")[0] for folder in (m.server_dir, new)}
    packs, out = [m.server_dir / rel for rel in ownfiles.the_packs_left(m)], []

    def its(p: Path) -> bool:  # (a modpack may have it by two names that are one here: "Lobby" and "lobby")
        return any(str(x).lower() == str(p).lower() and os.path.samefile(x, p) for x in packs)
    for path in sorted(m.server_dir.iterdir()):
        name = path.name
        if (os.path.lexists(new / name) or safearchive.is_link(path) or name.lower() in ITS_OWN
                or any(parts.part_of(name, level) for level in levels)):
            continue
        found = [path] if path.suffix.lower() == ".zip" and path.is_file() else [
            p for down in ("", "*/", "*/*/") for x in ("level.dat", "level.dat_old") for p in path.glob(down + x)]
        if not all(map(its, found)):
            out.append(name)
    return out


def _lock_then(note: dict | None) -> lockmod.Lock | None:
    """What was installed, by a backup's note."""
    try:
        return lockmod.Lock.from_dict(json.loads(note["lock"]))
    except (ValueError, TypeError, AttributeError, KeyError):  # (it doesn't say, or it's damaged)
        return None


def _stays(archive: Path, part: str) -> bool:
    """Whether restoring this backup leaves that part of the server as it is: the backup doesn't hold it."""
    about = backup.about(archive)
    return about is not None and part not in (about.get("holds") or [])


def _saved_by(m) -> str | None:
    """The Minecraft that saved the server's world last: the installed one when the world doesn't say, None without a world."""
    from . import world
    try:
        level = world.level_dir(m.server_dir)
        if not level.is_dir():
            return None
        found = world.version_of(level)
    except (OSError, ValueError, world.WorldError):
        found = None
    return found if found and re.fullmatch(r"[\w. -]{1,40}", found) else m.lock.minecraft


def another_type(note: dict | None, m) -> str:
    """The server's type at the backup, by its note, when it's another one than now ("": it isn't, or it doesn't say)."""
    try:
        then = tomllib.loads((note or {}).get("toml") or "").get("server", {}).get("loader")
    except (tomllib.TOMLDecodeError, AttributeError):  # (damaged: a roll back to it says so)
        return ""
    return str(then) if then and then != m.config.server.loader else ""


# What only a server of that type has in its folder, as Craft Conductor installs it. (A Quilt server has a server.jar too, so
# that tells only what a backup may be of, never what it is.)
MARKS = {"fabric": "fabric-server-launch.jar", "quilt": "quilt-server-launch.jar", "paper": "paper.jar", "purpur": "purpur.jar",
         "neoforge": "libraries/net/neoforged/neoforge", "forge": "libraries/net/minecraftforge/forge", "vanilla": "server.jar"}


def _by_its_names(archive: Path, m) -> str:
    """The type of server that a backup without details is of, by the names of its files, when it's surely another one than
    this server ("": it isn't, or it can't be told). Never for a backup of this server's own: that has what its type
    installs, whatever else lies about in it, and also when the server's folder is damaged or gone now."""
    mine = {m.config.server.loader, m.lock.loader} & MARKS.keys()
    there: set[str] = set()
    try:
        with tarfile.open(archive, "r|gz") as tar:  # (the names only: nothing is unpacked)
            for member in tar:
                name = member.name
                if name == backup.LEFT_OUT:  # (a file that couldn't be read: it may be this type's)
                    return ""
                there |= {kind for kind, mark in MARKS.items() if name == f"server/{mark}" or name.startswith(f"server/{mark}/")}
    except (tarfile.TarError, OSError, EOFError, zlib.error, ValueError):  # (restoring it says what's wrong)
        return ""
    left_out = (backup.about(archive) or {}).get("excluded") or []
    if there & mine or any(MARKS[kind].split("/")[0] in left_out for kind in mine):
        return ""
    others = there - {"vanilla"}
    kind = others.pop() if len(others) == 1 else ""
    return kind if kind and not (m.server_dir / MARKS[kind]).exists() else ""


def _refuse_another_type(archive: Path, m) -> None:
    """Without its details, the settings would stay this type's, and the next start put that on the backup's world (#782)."""
    if kind := _by_its_names(archive, m):
        then, now = _type_name(kind), _type_name(m.config.server.loader)
        raise backup.RestoreError(f"This is a backup of a {then} server, and this server is {now}. It has no details file (or a damaged "
                                  f"one), so it can't be restored here: make a new {then} server and restore it there. Nothing was changed.")


def left_as_is(archive: Path, m) -> list[str]:
    """What's said of the server's type when it's another one in this backup (#766), and of a world and mods that it doesn't
    hold, before it's restored and after: they stay, and Minecraft's version doesn't (#704). A line each, which the page
    translates."""
    from . import packupdate
    note = load(archive) or {}
    then, now, saved, out = note.get("minecraft"), m.lock.minecraft, _saved_by(m), []
    if becomes := another_type(note, m):
        was, becomes = _type_name(m.config.server.loader), _type_name(becomes)
        out.append(f"The server's type changes from {was} to {becomes}, as in this backup.")
    if _stays(archive, "world"):
        if then and saved and then != saved and not packupdate._older(saved, then):  # (also when it can't be told)
            out.append(f"The world isn't in this backup: it stays as Minecraft {saved} saved it, and the server gets Minecraft {then}. "
                       f"Opening it in an older version can lose what {saved} added (blocks, items, whole chunks).")
        else:
            out.append("The world isn't in this backup: it stays as it is.")
    if _stays(archive, "mods") and m.loader.name != "vanilla":
        if becomes:
            out.append(f"The mods aren't in this backup: they stay the ones for {was}, so the server may not start.")
        elif then and now and then != now:
            out.append(f"The mods aren't in this backup: they stay the ones for Minecraft {now}, and the server gets Minecraft {then}, "
                       "so it may not start.")
        else:
            out.append("The mods aren't in this backup: they stay as they are.")
    return out


def undone_by(archive: Path, m) -> list[str]:
    """What rolling back to this backup undoes (one with a note): not in what it doesn't hold."""
    now, note = describe(m), load(archive) or {}
    if "client_mods" in note:  # (players' files: only one that's gone comes back, what they have now stays, _own_files_as_then)
        now["client_mods"] = {name: sha1 for name, sha1 in note["client_mods"].items() if name in now["client_mods"]}
    kept = {key: now[key] for part, key in (("world", "world_bytes"), ("mods", "mods"), ("configs", "configs"), ("mods", "own_mods"),
                                             ("mods", "client_mods"), ("players", "players")) if _stays(archive, part)}
    return changes({**note, **kept}, now)


def _ids(m, jar: Path) -> set[str]:
    """What a mod file calls itself (nothing: a plugin, or a file that can't be read)."""
    from . import modcheck
    try:
        return {x.id for x in modcheck.read_file(jar, m.loader.name) if x.file == jar.name}  # (not what's bundled in it)
    except OSError:
        return set()


def _runtime(m) -> list[tuple]:
    """The files of the Minecraft and loader that the list says are installed: another version's differ, or aren't there."""
    files = [*m.lock.runtime_files, *(x[1:] for x in m.lock.launch if x.startswith("@"))]
    return [(x, sha1_file(p) if (p := m.server_dir / x).is_file() else p.exists()) for x in files]


def _before(m) -> dict:
    """What's there before a backup without details is restored, for _as_found."""
    there = [(x, p) for x in m.lock.mods if (p := m.mod_path(x)).is_file()]
    maybe = {(name, sha1): key for name, (sha1, key) in ownfiles.maybe_yours(m).items()}  # (an earlier restore's)
    return {"runtime": _runtime(m), "maybe": maybe,
            "own": {sha1_file(m.server_dir / rel) for rel in ownfiles.own_files(m)} - {sha1 for _, sha1 in maybe},
            "mods": {(x.filename, sha1_file(p)): x for x, p in there}, "ids": {i: x.key for x, p in there for i in _ids(m, p)}}


def _let_go(m, lock: lockmod.Lock, put_back) -> list:
    """The settings stay as they are now, so a mod that a restore put back (``put_back``: whether it's one of those) may not
    be in them any more, or be the players' only. The next start would take it off again, and the world would open without
    its blocks: it comes off ``lock`` instead, with what only it needs, and its file is the owner's own from here on."""
    now, was = {x.key: x for x in m.lock.mods}, m.lock
    stay = now.keys() - m._go_with([x.key for x in m.unlisted_mods()])
    for x in lock.mods:  # (listed by another name since: as the list of now says)
        x.listed_as = (now[x.key].listed_as if x.key in now else None) or x.listed_as
    only, listed, m.lock = m.config.client.only, {s.label for s in m.config.mods}, lock
    try:
        off = {x.key for x in m.unlisted_mods()}
        going = off | {key for key in m._go_with(off) if key not in stay and key not in listed}
    finally:
        m.lock = was
    gone = [x for x in lock.mods if x.key in going and put_back(x)]
    keys = {x.key for x in gone}
    lock.mods = [x for x in lock.mods if x.key not in keys]
    lock.needed, lock.taken_off, lock.blamed = ([k for k in x if k not in keys] for x in (lock.needed, lock.taken_off, lock.blamed))
    # (what friends get of the ones that are the players' now)
    have = {x.key for x in [*lock.mods, *lock.players]}
    lock.players = lock.players + [x for x in was.players if x.key in only and x.key not in have]
    for then, there in ((lock.skipped, was.skipped), (lock.client_only, was.client_only), (lock.left_out_as, was.left_out_as)):
        then.update({k: v for k, v in there.items() if k in only})
    return gone


def _marks(m, gone: list) -> dict[str, tuple[str, str]]:
    """The mods that were let go, for when an update puts one in again (ownfiles.maybe_yours)."""
    return {x.filename: (sha1_file(p), x.key) for x in gone if not x.datapack and (p := m.mod_path(x)).is_file()}


def _said_gone(m, gone: list) -> str:
    """What's said of them ("": nothing). Not of a modpack's own files: that keeps them."""
    files = sorted({x.filename for x in gone} - ownfiles._packs(m).keys()) if gone else []
    return f"Not in the server's mod list, so kept but not updated by itself: {ownfiles.names(files)}" if files else ""


def _as_found(archive: Path, m, before: dict) -> tuple[list, lockmod.Lock]:
    """After restoring a backup without details: the list of what's installed keeps only what's surely there, or an update
    check said "up to date" of an older Minecraft and older mods (#702). Now it puts them right. A mod file is known when
    it's the one from before, or another backup's details have it; another build of a mod on the list is noted, so that
    the update takes it out, or switches it off when no details know it: it may be the owner's. When it's another
    Minecraft, its version is the one that saved the world last. The mods that aren't on the list any more: _let_go.
    Gives those, and the list."""
    lock, known = copy.deepcopy(m.lock), dict(before["mods"])
    said = [x for a in backup.list_backups(m.config.backups.dir) if (x := load(a))]
    notes = [x for note in said if (x := _lock_then(note)) is not None]
    for x in (x for then in notes for x in then.mods if x.sha1):
        known.setdefault((x.filename, x.sha1.lower()), x)
    if not _stays(archive, "mods"):
        found = {x.key: x for x in lock.mods if x.datapack}
        older, maybe, packs, theirs = {}, {}, ownfiles._packs(m), {x for note in said for x in _packs_then(note, m)}
        for jar in sorted(m.mods_dir.glob("*.jar")):
            sha1 = sha1_file(jar)
            mod = known.get((jar.name, sha1))
            if sha1 in before["own"] or jar.name in packs:  # (a modpack's own file: its next version knows it)
                continue
            if mod is not None and mod.key not in found:
                found[mod.key] = mod
            elif mod is not None:
                older[jar.name] = sha1, mod.key
            elif key := before["maybe"].get((jar.name, sha1)) or next((before["ids"][x] for x in _ids(m, jar) if x in before["ids"]), None):
                (older if (jar.name, sha1) in theirs else maybe)[jar.name] = sha1, key
        lock.mods = list(found.values())
    lock.mods = [x for x in lock.mods if not x.datapack or (p := m.mod_path(x)).is_file() and (x.filename, sha1_file(p)) in before["mods"]]
    gone = _let_go(m, lock, lambda x: not _stays(archive, "world" if x.datapack else "mods"))
    if not _stays(archive, "mods"):  # (beside a mod that's the owner's file now, an older build of it is too)
        off = {x.key for x in gone}
        ownfiles.replace(m, {name: sha1 for name, (sha1, key) in older.items() if key not in off}, maybe={**maybe, **_marks(m, gone)})
    if _runtime(m) != before["runtime"]:
        lock.loader_version = None  # (not known: the update puts this Minecraft or a newer one in whole)
        saved_by = _saved_by(m)
        if saved_by and re.fullmatch(r"\d+(\.\d+){1,3}", saved_by):
            lock.minecraft = saved_by
        lock.runtime_files += sorted({x for then in notes for x in then.runtime_files if (m.server_dir / x).exists()}
                                     - set(lock.runtime_files))
    return gone, lock


def _packs_then(note: dict, m) -> list[tuple[str, str]]:
    """The modpack's own mod files, by a backup's note: name and sha1."""
    try:
        return list(ownfiles._in_mods(m, json.loads(note.get("pack") or "{}").get("files") or {}).items())
    except (ValueError, TypeError, AttributeError):
        return []


def _found(archive: Path, m, before: dict) -> str:
    """``_as_found``, and what's said of the mods that were let go ("": nothing)."""
    try:
        gone, lock = _as_found(archive, m, before)
        said = _said_gone(m, gone)
    except (OSError, ValueError) as e:  # (the files are back, which is what was asked for)
        log.warning("restoring: couldn't work out what's installed now: %s", e)
        return ""
    if lock.to_dict() != m.lock.to_dict():
        lockmod.save(m.config.root, lock, touch=False)
        m.lock = lock
    return said


def another_pack_version(note: dict, m) -> bool:
    """Whether the server was on another version of its modpack at the backup than its settings say now."""
    try:
        then = tomllib.loads(note.get("toml") or "").get("modpack")
    except tomllib.TOMLDecodeError:
        return False
    now = m.config.modpack
    return isinstance(then, dict) and now is not None and (then.get("project"), then.get("version")) != (now.project, now.version)


def _pack_put_right(m) -> str:
    """An update of the modpack that was cut off, put right once the server's files are back: before the list of what's
    installed changes, which tells whether it had finished, and before the mods are judged by the settings."""
    from . import packupdate
    return packupdate.recover(m, packupdate.went_in(m))


def restore_files(archive: Path, m) -> tuple[dict, str]:
    """Put the server's files back, and the list of what's installed with them (the command line's restore; its settings
    stay as they are now): backup.restore's answer, and what to say about the owner's own mod files, treated as in
    roll_back, about mods that aren't in the settings any more, and about an update that was cut off
    (a line each; "": nothing)."""
    earlier = wholeback.recover(m)[1:]
    note = load(archive)
    if note is None:
        _refuse_another_type(archive, m)
        note = {}
    then = _lock_then(note)
    before = _before(m) if then is None else {}
    told: list[str] = []

    def after(result: dict) -> None:
        own, gone, said, pack = _own_names(result["own"]), [], "", _pack_put_right(m)
        if then is not None:
            def stays(x) -> bool:
                return _stays(archive, "world" if x.datapack else "mods")
            then.mods = [x for x in then.mods if not stays(x)] + [x for x in m.lock.mods if stays(x)]
            then.needed = list(dict.fromkeys([*then.needed, *m.lock.needed]))
            gone = _let_go(m, then, lambda x: not stays(x))
            said = _said_gone(m, gone)
            lockmod.save(m.config.root, then, touch=False)
            m.lock = then
        try:
            packs = json.loads(note.get("pack") or "{}").get("files") or ()
            if not _stays(archive, "mods"):  # (which of its files were its pack's, whose record isn't put back)
                here = {p.name: sha1_file(p) for p in m.mods_dir.glob("*.jar")}
                ownfiles.replace(m, {}, {rel: sha1 for name, sha1 in here.items() if (rel := f"{m.loader.mods_folder}/{name}") in packs}, _marks(m, gone))
            own = _own_files_as_then(m, note.get("client_mods"), result)
        except (OSError, ValueError, TypeError, AttributeError, KeyError) as e:
            if getattr(e, "errno", None) == errno.ENOSPC:
                raise
            log.warning("restoring: couldn't put a mod file of your own back where it was: %s", e)
        if then is None:
            said = _found(archive, m, before)
        told.extend([_kept(own) if own else "", said, pack, m.forget_interrupted_update(), *earlier])
    result = wholeback.restore(archive, m, note.get("client_mods"), after)
    return result, "\n".join(filter(None, told))


def roll_back(archive: Path, m) -> str:
    """Put the whole server back as it was in ``archive``: its files, and (for a snapshot) its
    craft-conductor settings and mod list. Its invite links and its folders stay as they are now. The server must be
    stopped."""
    from . import packupdate
    earlier = wholeback.recover(m)[1:]  # (one that was cut off: first, as all of this goes by what's there)
    note = load(archive)
    if note is None:
        _refuse_another_type(archive, m)
    root = m.config.root
    toml_path = root / CONFIG_NAME
    current = configmod.read_text(toml_path) if toml_path.exists() else None
    mine = _secrets(current, {})["toml"]
    links = _links(root, m)
    before, left = _before(m) if note is None else {}, left_as_is(archive, m)
    own, also, theirs = [], [], None

    def then(result: dict) -> None:
        nonlocal own, also, theirs
        if _stays(archive, "mods"):
            ownfiles.keep_listed(m)
        else:  # (what an update left there went with the folder)
            ownfiles.replace(m, {})
        own, also = _own_names(result["own"]), [*left, *earlier, *result["said"]]  # (``also``: each on a line of its own, as the
        forget = getattr(m, "forget_interrupted_update", lambda *a: "")            # page translates a message)
        if note is None:  # (``forget``: this backup was chosen: an interrupted update mustn't put another one back)
            also += [x for x in [_pack_put_right(m), _found(archive, m, before), forget()] if x]
            return
        for name, text in ((CONFIG_NAME, note.get("toml")), (lockmod.LOCK_NAME, note.get("lock"))):
            if text is not None:
                if name == CONFIG_NAME:
                    text = _with_folders(_with_links(text, links), current, m)
                tmp = root / (name + wholeback.HALF)
                configmod.write_text(tmp, text)
                private.replace(tmp, root / name)
        if "pack" in note:  # (the pack's record as it was: its version, files and mods, #358)
            pack_state = root / PACK_STATE
            if note["pack"] is None:
                pack_state.unlink(missing_ok=True)
            else:
                pack_state.parent.mkdir(parents=True, exist_ok=True)
                configmod.write_text(pack_state, note["pack"])
        if note.get("secrets"):
            try:
                theirs = _opened(note["secrets"])["toml"]
            except (ValueError, lockbox.LockedElsewhere) as e:
                log.warning("rolling back: the backup's passwords and keys couldn't be opened (%s); the server's own were kept", e)
        told = _secrets(note.get("toml"), {})["toml"]  # (a note from before: they're in its text)
        for dotted, value in (theirs if theirs is not None else {**mine, **told}).items():
            table, key = dotted.split(".", 1)
            if (table, key) == ("client", "token"):
                continue  # (as it is now: _with_links)
            configmod.set_value(toml_path, table, key, json.dumps(value))
        needed = m.lock.needed
        wholeback.read_again(m)  # (here: when the backup's settings can't be used, all of it is undone, #766)
        packupdate.forget(m)  # (the settings are the backup's now, also when an update of the pack was interrupted)
        forget(needed)
        try:
            own = _own_files_as_then(m, note.get("client_mods"), result)
        except OSError as e:  # (nothing is lost: it's on the side it's on, or switched off in the mods folder)
            if e.errno == errno.ENOSPC:  # (half a mod file for players)
                raise
            log.warning("rolling back: couldn't put a mod file of your own back where it was: %s", e)
    result = wholeback.restore(archive, m, (note or {}).get("client_mods"), then)
    if note is None:
        if own:
            also.append(_kept(own))
        return "\n".join([f"restored {archive.name} (an older backup: only the files; run an update check to "
                          "re-sync the mods)", *also])
    if note.get("toml") is not None:  # (its mod list was chosen: an update that was cut off puts none of its mods back on it)
        from .manager import LEAVING
        (m.config.state_dir / LEAVING).unlink(missing_ok=True)
    locked = set(result.get("locked") or []) - set(result.get("opened") or []) or (note.get("secrets") and theirs is None)
    # (the note about passwords a sentence of its own: the page translates a message sentence by sentence, #542)
    message = f"rolled back to {archive.name}: Minecraft {note.get('minecraft')}, {len(note.get('mods', {}))} mod(s)." + (
        " Its passwords, keys and IP bans were locked on another computer or account, so the server's own were kept."
        if locked else "")
    if own:
        also.append(_kept(own))
    return "\n".join([message, *also])
