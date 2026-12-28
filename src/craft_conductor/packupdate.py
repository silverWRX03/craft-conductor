"""Moving a server made from a modpack to another version of the pack (#95).

A server made from a modpack remembers it: ``[modpack]`` in craft-conductor.toml (its site, project
and version) and, in ``.craft-conductor/modpack.json``, what the pack put where: the file each of
its mods is held at, its mods for players, the mods left out when it was set up, and a checksum of
each file it copied in (configs, scripts...). Updating the pack:

* holds the pack's mods at the new version's files: mods the pack no longer has are taken off,
  new ones added, the rest moved to their new file. A pack mod you removed stays removed, one you
  held at another build (Change version) stays there, and mods you added yourself are left alone;
* does the same with its mods for players (in the friends' download), and with the ones that aren't on
  its site (clientpack.py names them, or where to download them);
* copies its new files in, except the server's settings (server.properties), the ones you changed since
  the pack put them there (they're kept, and the result says which) and, once there's a world, the pack's
  own files for it: only its data packs and its mods' settings come in (#649). A mod file the pack had in
  its own files and no longer has goes, unless you changed it; one you switched off or removed stays so
  (_not_on, #736). The server's lists of players are its own (players_lists);
* moves the server to the pack's Minecraft version when the new version has another one, and
  its loader to the new version's build.

The server is then updated as usual: a backup first, the new files, a test start. If that fails,
the server is put back from the backup and craft-conductor.toml as it was: nothing is half done.
"""

from __future__ import annotations

import contextlib
import hashlib
import json
import logging
import os
import re
import shutil
import tempfile
import tomllib
import unicodedata
import zipfile
from dataclasses import dataclass, field
from pathlib import Path, PurePosixPath

from . import config as configmod, lock as lockmod, ownfiles, packfiles, private, safearchive
from .backup import OFF, list_backups
from .config import ModSpec, Pin
from .doctor import foreign_address
from .http import HashMismatch, HttpClient, HttpError, sha1_file
from .modpack import MODRINTH_FILE, ModpackError
from .mods.base import ModError
from .parts import IP_FILES, LOG_FOLDERS, OLD_PLAYER_FILES, PLAYER_FILES
from .planner import installed
from .properties import as_minecraft_reads, number, read_properties, remotely_controlled, take_over, write_properties
from .removal import rmtree

log = logging.getLogger(__name__)

STATE = "modpack.json"
UPDATE = "pack-update.json"  # (an update of the pack that runs, or was cut off: see Change._note)
SERVER_SETTINGS = "server.properties"
NEWER = 10   # versions offered at most
SETTING = ("key", "chosen", "now", "used_by")  # a server setting that was chosen and the modpack has its own of (setup.py)


def state_path(root: Path) -> Path:
    return root / configmod.STATE_DIR / STATE


def load_state(root: Path) -> dict:
    try:
        data = json.loads(private.read_text(state_path(root)))
    except (OSError, ValueError):
        data = {}
    data = data if isinstance(data, dict) else {}
    for key in ("mods", "friends", "files", "players"):
        data[key] = data.get(key) if isinstance(data.get(key), dict) else {}
    settings = data.get("settings") if isinstance(data.get("settings"), list) else []
    data["settings"] = [x for x in settings if isinstance(x, dict) and all(isinstance(x.get(k), str) for k in SETTING)]
    data["removed"] = [str(k) for k in data.get("removed") or [] if isinstance(k, str)]
    return data


def pack_files(root: Path, plan_mods: list, mods_dir: Path) -> tuple[set[str], bool]:
    """The jar names in the mods folder that are the modpack's own files, as its maker checked them
    (each mod at the file the pack holds it at, and the pack's own jars unchanged), and whether
    mods were left out of the pack. A server not made from a pack: nothing."""
    state = load_state(root)
    held = state["mods"]
    own = {x.filename for x in plan_mods if held.get(x.key) is not None and str(held[x.key]) == str(x.version_id)}
    for path, sha1 in state["files"].items():
        parts = PurePosixPath(str(path)).parts
        if len(parts) == 2 and parts[0] == "mods" and parts[1].endswith(".jar"):
            jar = Path(mods_dir) / parts[1]
            try:
                if jar.is_file() and not jar.is_symlink() and sha1_file(jar) == str(sha1).lower():
                    own.add(parts[1])
            except OSError:
                pass
    return own, bool(state["removed"])


def record(root: Path, source: str, project: str, version: str, name: str, mods: dict[str, str],
           removed: list[str], friends: dict[str, str], files: dict[str, str], players: dict[str, dict] | None = None) -> None:
    """Remember the pack a server was made from (or moved to): ``[modpack]`` and modpack.json.
    ``mods`` and ``friends``: mod key -> the file the pack holds it at; ``files``: path -> sha1;
    ``players``: its mods for players that aren't on its site (modpack.players_files)."""
    path = root / configmod.CONFIG_NAME
    pack = {"source": source, "project": project, "version": version, "name": name[:200]}
    configmod.set_values(path, "modpack", {key: configmod.toml_string(value) for key, value in pack.items()})
    _save_state(root, {"mods": mods, "removed": sorted(set(removed)), "friends": friends, "files": files, "players": players or {}})


def note_settings(root: Path, settings: list[dict[str, str]]) -> None:
    """Remember which of the settings chosen on the setup page the pack put in has its own of, for the page to say (#632)."""
    _save_state(root, {**load_state(root), "settings": settings})


def _save_state(root: Path, state: dict) -> None:
    path = state_path(root)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(STATE + ".tmp")
    tmp.write_text(json.dumps(state, indent=1, sort_keys=True), encoding="utf-8")
    private.replace(tmp, path)


def copy_member(z: zipfile.ZipFile, member: zipfile.ZipInfo, server_dir: Path, parts: tuple[str, ...]) -> str:
    """Copy one of a pack's own files into the server folder (never through a link); its sha1."""
    digest = hashlib.sha1()
    with safearchive.open_new(server_dir, parts) as out, open_member(z, member) as src:
        while chunk := src.read(1 << 20):
            digest.update(chunk)
            out.write(chunk)
    return digest.hexdigest()


def open_member(z: zipfile.ZipFile, member: zipfile.ZipInfo) -> safearchive.Member:
    return safearchive.Member(z, member, ModpackError("the modpack's file is damaged"))


def put_file(server_dir: Path, parts: tuple[str, ...], put, root: Path | None = None):
    """One of a pack's own files into the server folder, whole or not at all: ``put(folder)`` writes it (its answer comes
    back). In server.properties, the settings a server keeps as its own stay as they are (properties.take_over).
    ``root``: of a new server, whose setup remembers which settings, and which files for its world, came from the pack."""
    if not is_settings(server_dir, parts):
        if root:
            from .setup import put_packs_file
            return put_packs_file(root, server_dir, parts, put)
        return _put_whole(server_dir, parts, put)
    if safearchive.is_link(server_dir / SERVER_SETTINGS):
        raise safearchive.UnsafeName("it would replace a link")
    done, theirs = _packs_settings(server_dir, parts, put)
    if root:
        from .setup import note_packs_settings
        note_packs_settings(root, theirs)
    take_over(server_dir / SERVER_SETTINGS, theirs)
    return done


def _half_written(server_dir: Path) -> Path:
    """Where a pack's file is until all of it is there: beside the server's folder, as a backup that's put back is. (It's cleared
    away at each start, so its name is nobody else's.)"""
    return server_dir.with_name(server_dir.name + ".craft-conductor-pack")


def _put_whole(server_dir: Path, parts: tuple[str, ...], put):
    """``put(folder)`` writes one of a pack's files, and then it's moved to its place: one that's half there (a full disk, or
    ended by force) would be taken for the person's, a world's level.dat too (#689)."""
    target, away = server_dir.joinpath(*parts), _half_written(server_dir)
    above = [server_dir.joinpath(*parts[:n]) for n in range(1, len(parts))]
    if safearchive.is_link(target) or target.is_dir() or any(safearchive.is_link(p) or p.exists() and not p.is_dir() for p in above):
        return put(server_dir)  # (it says why it can't be)
    try:
        away.mkdir(exist_ok=True)
        done, whole = put(away), away.joinpath(*parts)
        target.parent.mkdir(parents=True, exist_ok=True)
        try:
            if target.exists():
                shutil.copymode(target, whole)
            private.replace(whole, target)
        except OSError:  # (the running server has the one that's there open, say)
            return put(server_dir)
        return done
    finally:
        rmtree(away, ignore_errors=True)


def is_settings(server_dir: Path, parts: tuple[str, ...]) -> bool:
    """Whether that's the server's server.properties, by whatever name this computer takes for it."""
    own = server_dir / SERVER_SETTINGS
    return _same_file(server_dir.joinpath(*parts), own) or not own.exists() and [_plain(p) for p in parts] == [SERVER_SETTINGS]


def players_lists(server_dir: Path, files: list[tuple[str, ...]], say: bool = True) -> set[tuple[str, ...]]:
    """Which of a pack's files have the name of one of the server's lists of players, or lie in a folder with that name. The
    lists are the server's own, so these stay out (``say``: and that's said)."""
    lists = PLAYER_FILES | IP_FILES | OLD_PLAYER_FILES
    names = {p[0] for p in files}
    names = {n for n in names if _plain(n) in lists or any(_same_file(server_dir / n, server_dir / x) for x in lists)}
    found = {p for p in files if p[0] in names}
    if say and {_plain(n) for n in names} - {"usercache.json"}:  # (that one only has the names of players seen before)
        log.info("The modpack brought its own list of operators or allowed players; it wasn't used.")
    return found


def _same_file(a: Path, b: Path) -> bool:
    try:
        return os.path.samefile(a, b)
    except OSError:  # (one isn't there)
        return False


def _plain(name: str) -> str:
    """A file's name as Windows' and macOS' disks may take it: capitals, and what else they see no difference in."""
    return unicodedata.normalize("NFKD", name).casefold().encode("ascii", "ignore").decode()


def _packs_settings(server_dir: Path, parts: tuple[str, ...], put) -> tuple:
    """What ``put`` answers, and the settings in a pack's server.properties. It's said when one that a server keeps as its
    own is on there and off here."""
    with tempfile.TemporaryDirectory() as tmp:
        done = put(Path(tmp))
        theirs = as_minecraft_reads(Path(tmp).joinpath(*parts))
    if remotely_controlled(theirs) and not remotely_controlled(read_properties(server_dir / SERVER_SETTINGS)):
        log.info("The modpack wanted remote control of the server on; it stays off.")
    return done, theirs


# --------------------------------------------------------------- a version of the pack
@dataclass
class Mod:
    key: str
    version: str        # the file the pack holds it at (Modrinth version id, CurseForge file id)
    name: str
    path: str = ""      # mods/<file>.jar, as the pack names it
    required: bool = True
    channel: str | None = None
    slug: str = ""

    @property
    def listed(self) -> set[str]:
        """How the players' list (``client.mods``) can name it."""
        return {_listed_as(self.key), self.slug} - {""}


def _listed_as(key: str) -> str:
    """How the players' list names a mod: a Modrinth one by its id, a CurseForge one by its key."""
    return key.removeprefix("modrinth:")


@dataclass
class Pack:
    """One version of a modpack: what it puts on the server and gives players."""
    source: str
    project: str
    version: str
    name: str
    minecraft: str
    loader: str
    server: dict[str, Mod] = field(default_factory=dict)
    friends: dict[str, Mod] = field(default_factory=dict)
    loader_version: str = ""   # the loader's build it was made with ("" when it doesn't say)
    gone: dict[str, Mod] = field(default_factory=dict)  # its mods whose project is gone from Modrinth: files of its own


def _key(m) -> str:
    key = getattr(m.providers.get("curseforge"), "api_key", "") or m.config.curseforge_api_key
    if not key:
        raise ModpackError("CurseForge modpacks need a CurseForge API key (Craft Conductor settings → CurseForge)")
    return key


def _curseforge(m, version: str) -> Pack:
    from . import curseforgepack
    info = curseforgepack.preview(m.http, _key(m), f"curseforge:{version}")
    pack = Pack("curseforge", str(info.get("project", "")), version, info["name"], info["minecraft"], info["loader"],
                loader_version=info.get("loader_version") or "")
    state = load_state(m.config.root)
    theirs = {**dict.fromkeys([*state["removed"], *(f"{s.source}:{s.id}" for s in m.config.mods)]), **state["mods"]}
    for x in info["mods"]:
        early = x.get("channel") if x.get("channel") in ("beta", "alpha") else None
        mod = Mod(f"curseforge:{x['project_id']}", x["version_id"], x["name"], x["path"], x["required"], early)
        if x.get("gone"):  # (from CurseForge: it can't be had, and one from before stays as it is, or removed, #727)
            for had, now in ((theirs, pack.server), (state["friends"], pack.friends)):
                if mod.key in had:
                    mod.version = had[mod.key] or mod.version
                    now[mod.key] = mod
            continue
        (pack.server if x["included_on_server"] else pack.friends)[mod.key] = mod
    return pack


def _modrinth(m, version: str) -> Pack:
    from . import modpack
    info = modpack.version_info(m.http, version)
    data = modpack.preview(m.http, version)
    pack = Pack("modrinth", info["project_id"], version, info["name"], data["minecraft"], data["loader"],
                loader_version=data.get("loader_version") or "")
    for x in data["mods"]:
        if not x["project_id"]:
            continue  # (one of its own files: Change.write)
        mod = Mod(f"modrinth:{x['project_id']}", x["version_id"], x["name"], x["path"], slug=x["slug"])
        if x["gone"]:
            pack.gone[mod.key] = mod
        elif x["included_on_server"]:
            pack.server[mod.key] = mod
        elif x["client_side"] != "unsupported":
            pack.friends[mod.key] = mod
    return pack


def open_version(m, version: str) -> Pack:
    rec = m.config.modpack
    if rec is None:
        raise ModpackError("this server wasn't made from a modpack (or was made before Craft Conductor remembered which)")
    if not re.fullmatch(r"[A-Za-z0-9]{8}" if rec.source == "modrinth" else r"\d{1,10}", version or ""):
        raise ModpackError("that isn't a version of this modpack")
    pack = _modrinth(m, version) if rec.source == "modrinth" else _curseforge(m, version)
    if pack.project != rec.project:
        raise ModpackError(f"{pack.name} isn't a version of {rec.name or 'this modpack'}")
    return pack


# --------------------------------------------------------------- newer versions
CHANNELS = {1: "release", 2: "beta", 3: "alpha"}
RANK = {"release": 0, "beta": 1, "alpha": 2}


def _older(minecraft: str, than: str | None) -> bool:
    """Whether Minecraft ``minecraft`` is older than ``than`` (releases only: snapshots and unknowns aren't)."""
    from .setup import RELEASE, release_key
    return bool(than and RELEASE.fullmatch(minecraft or "") and RELEASE.fullmatch(than)
                and release_key(minecraft) < release_key(than))


def _world_minecraft(m) -> str | None:
    lk = m.lock
    return lk.minecraft if lk.installed else (m.config.server.minecraft if m.config.server.minecraft != "latest" else None)


def versions(m) -> dict:
    """The pack's version this server is on, and the newer ones (newest first, as stable as the one
    it's on or more): {"pack": {...}, "current": {...}, "newer": [{id, name, date, minecraft, channel}]}."""
    rec = m.config.modpack
    if rec is None:
        return {"pack": None, "current": None, "newer": []}
    if rec.source == "modrinth":
        from .mods.modrinth import API
        from .modpack import pack_name
        listed = [{"id": v.get("id", ""), "name": pack_name("", v.get("version_number", ""), v.get("name", "")),
                   "date": v.get("date_published", ""),
                   "minecraft": list(v.get("game_versions") or []), "channel": v.get("version_type", "release")}
                  for v in m.http.get_json(f"{API}/project/{rec.project}/version", cache=False)]
    else:
        from . import curseforgepack
        api = curseforgepack._Api(m.http, _key(m))
        raw = [f for f in api.get(f"/mods/{rec.project}/files", {"pageSize": 50}) if not f.get("isServerPack")]
        if not any(str(f.get("id")) == rec.version for f in raw):
            raw += list(api.files([int(rec.version)]).values())
        listed = [{"id": str(f.get("id", "")), "name": f.get("displayName") or f.get("fileName", ""), "date": f.get("fileDate", ""),
                   "minecraft": [v for v in f.get("gameVersions", []) if re.fullmatch(r"\d+(\.\d+)+", str(v))],
                   "channel": CHANNELS.get(f.get("releaseType"), "alpha")} for f in raw]
    current = next((v for v in listed if v["id"] == rec.version), None)
    if current is None:
        return {"pack": rec.name, "current": {"id": rec.version, "name": rec.name}, "newer": []}
    allowed = max(RANK.get(current["channel"], 0), 0)
    newer = sorted((v for v in listed if v["date"] > current["date"] and RANK.get(v["channel"], 2) <= allowed),
                   key=lambda v: v["date"], reverse=True)
    # Not offered: a version only for an older Minecraft than the world's (opening a world in an older Minecraft
    # can damage it, #329). Packs publish the same version for several Minecraft versions.
    world = _world_minecraft(m)
    older = [v for v in newer if v["minecraft"] and all(_older(mc, world) for mc in v["minecraft"])]
    newer = [v for v in newer if v not in older]
    return {"pack": rec.name, "current": current, "newer": newer[:NEWER], "older": len(older), "world": world}


# --------------------------------------------------------------- what changes
@dataclass
class Plan:
    """What updating the pack to ``new`` changes in the server's settings."""
    new: Pack
    add: list[Mod] = field(default_factory=list)
    remove: list[str] = field(default_factory=list)       # keys of pack mods it no longer has
    move: list[Mod] = field(default_factory=list)         # pack mods held at another file now
    same: list[Mod] = field(default_factory=list)         # held at the same file, for another Minecraft than the new version's (#723)
    kept_removed: list[Mod] = field(default_factory=list)  # pack mods you removed: they stay removed
    kept_held: list[Mod] = field(default_factory=list)     # pack mods you held at another build: they stay there
    friends_add: list[Mod] = field(default_factory=list)
    friends_remove: list[str] = field(default_factory=list)
    friends_move: list[Mod] = field(default_factory=list)
    minecraft: str | None = None                          # the new Minecraft, when it changes
    loader_version: str | None = None                     # the loader's new build, when it changes

    @property
    def dropped(self) -> list[str]:
        """The mods it takes off the server (not one that's gone from Modrinth: that stays, as the pack's own file; nor one
        that you moved to Players: that's said of friends' mods)."""
        return [k for k in self.remove if k not in self.new.gone and k not in self.friends_remove]

    @property
    def gone(self) -> set[str]:
        """The projects gone from Modrinth whose files the pack still has (without the ones you removed)."""
        return {k.removeprefix("modrinth:") for k in self.new.gone if k not in {x.key for x in self.kept_removed}}

    def to_dict(self, names: dict[str, str]) -> dict:
        n = lambda k: names.get(k) or k  # noqa: E731
        return {"name": self.new.name, "version": self.new.version, "minecraft": self.minecraft,
                "loader": self.new.loader, "loader_version": self.loader_version,
                "added": [x.name for x in self.add], "removed": [n(k) for k in self.dropped], "updated": len(self.move),
                "kept_removed": [x.name for x in self.kept_removed], "kept_held": [x.name for x in self.kept_held], "kept_off": [],
                "friends_added": [x.name for x in self.friends_add], "friends_removed": [n(k) for k in self.friends_remove],
                "friends_updated": len(self.friends_move)}


def plan(m, new: Pack) -> Plan:
    cfg, lk = m.config, m.lock
    if new.loader != cfg.server.loader:
        raise ModpackError(f"{new.name} runs on {new.loader}, not {cfg.server.loader} like this server: make a new server from it")
    from . import packrecord
    packrecord.ensure(m)  # (a server from an export made before it held the record: made again, or it stops here, #589)
    state = load_state(cfg.root)
    old, old_friends = state["mods"], state["friends"]
    listed = {f"{s.source}:{s.id}": s for s in cfg.mods}
    gone = set(state["removed"]) | {k for k in old if k not in listed}  # removed when it was set up, or since
    world = _world_minecraft(m)
    if _older(new.minecraft, world):  # (never: opening the world in an older Minecraft can damage it, #329)
        raise ModpackError(f"{new.name} is for Minecraft {new.minecraft}, older than this server's {world}: opening the "
                           "world in an older Minecraft can damage it. To play that version, make a new server from it")
    p = Plan(new, minecraft=new.minecraft if new.minecraft != (lk.minecraft or cfg.server.minecraft) else None)
    if new.loader_version and new.loader_version != (lk.loader_version if lk.installed else cfg.server.loader_version):
        p.loader_version = new.loader_version
    for key, mod in new.server.items():
        if key in gone:
            p.kept_removed.append(mod)
        elif key not in old:
            if key not in listed:
                p.add.append(mod)  # (one you added yourself is left as you added it)
        elif old[key] != mod.version:
            unchanged = cfg.pins.get(key) is not None and cfg.pins[key].version == old[key]
            (p.move if unchanged else p.kept_held).append(mod)  # (held at another build, or Newest: as you chose)
        elif _held_before(cfg.pins.get(key), mod, new):
            p.same.append(mod)
    p.kept_removed += [mod for key, mod in new.gone.items() if key in gone]
    p.remove = [k for k in old if k not in new.server and k in listed and listed[k].pack]
    mine = set(cfg.client.mods)
    for key, mod in new.friends.items():
        if key not in old_friends:
            if not mod.listed & mine:
                p.friends_add.append(mod)
        elif mod.listed & mine and cfg.pins.get(key) is not None and cfg.pins[key].version == old_friends[key] != mod.version:
            p.friends_move.append(mod)
        elif old_friends[key] == mod.version and _held_before(cfg.pins.get(key), mod, new):
            p.same.append(mod)
    p.friends_remove = [k for k in old_friends if k not in new.friends and _listed_as(k) in mine]
    p.friends_remove += [k for k in old if k in cfg.client.only and _listed_as(k) in mine  # (you moved it to Players, #737)
                         and not any(k in x for x in (new.server, new.friends, new.gone, old_friends))]
    return p


def _held_before(pin: Pin | None, mod: Mod, new: Pack) -> bool:
    """Whether a mod is held at the file that the pack still has, but for an earlier version's Minecraft: its site may not
    list that file for the new one (the pack does)."""
    return pin is not None and pin.version == mod.version and pin.minecraft != new.minecraft


def preview(m, version: str) -> dict:
    """What updating the pack to ``version`` would change, for the page to ask first."""
    p = plan(m, open_version(m, version))
    out = p.to_dict(_names(m, p.dropped + p.friends_remove))
    if any(_is_jar(rel) and not (m.server_dir / rel).is_file() for rel in load_state(m.config.root)["files"]):
        with tempfile.TemporaryDirectory() as tmp:  # (what it has now only the pack's file says)
            stay = _not_on(m, {rel: sha1 for rel, sha1, *_ in _files(m, p.new, _download_pack(m, p.new, Path(tmp)), p.gone)})
        for rel, (_, off) in stay.items():
            out["kept_off" if off else "kept_removed"].append(rel.rpartition("/")[2])
    return out


def _names(m, keys: list[str]) -> dict[str, str]:
    """What these mods are called. The server knows its own; their site knows friends' (#737), if it answers."""
    names = {x.key: x.name for x in m.lock.players + m.lock.mods}
    ask = [k for k in keys if k not in names]
    if ids := [_listed_as(k) for k in ask if k.startswith("modrinth:")]:
        with contextlib.suppress(ModError, HttpError):
            names.update({f"modrinth:{pid}": x.get("title") for pid, x in m.providers["modrinth"].projects(ids).items()})
    if any(k.startswith("curseforge:") for k in ask):
        from . import curseforgepack
        names.update(curseforgepack.names(m.http, _key(m), ask))
    return names


_VERSION = re.compile(r"(?<![^\W_])(?:v|mc)?\d+(?:\.\d+)*[a-z]?(?![^\W_])")  # (in a file's name: 1.0, v2, mc1.21.1, 0.5a)


def _is_jar(rel: str) -> bool:
    """A mod file right in the mods folder: only those can be switched off (and never one outside it, whatever the record says)."""
    return re.fullmatch(r"mods/[^/\\]+\.jar", rel) is not None


def _not_on(m, coming: dict[str, str]) -> dict[str, tuple[str, bool]]:
    """Which of the mod files that a version of the pack has among its own (``coming``: path -> sha1) the server had and has no
    more: you switched them off, or removed them, so they stay so (#736). Each with the one the server had, by the same name or
    with another version in it, and whether that one is there, switched off."""
    # (with the ones an update that was cut off left there: the one it put another in place of wasn't removed by you)
    server_dir = m.server_dir
    had = packfiles.as_named(server_dir, {**load_state(m.config.root)["files"], **ownfiles.the_packs_left(m)}, coming)

    def there(rel: str) -> bool:
        return (server_dir / rel).is_file()

    def by_name(rels) -> dict[str, list[str]]:
        found: dict[str, list[str]] = {}
        for rel in rels:
            name = _VERSION.sub("#", rel.lower().removeprefix("mods/").removesuffix(".jar"))
            if _is_jar(rel) and any(c.isalpha() for c in name):  # ("[1.21] core-1.0.jar", "[1.21.1] core-1.1.jar": "[#] core-#")
                found.setdefault(name, []).append(rel)
        return found
    out: dict[str, tuple[str, bool]] = {}
    new = by_name(rel for rel in coming if rel not in had)
    for name, rels in by_name(rel for rel in had if rel not in coming).items():
        if len(rels) == len(new.get(name, ())) == 1 and not there(rels[0]) and not there(new[name][0]) and not there(new[name][0] + OFF):
            out[new[name][0]] = rels[0], there(rels[0] + OFF)
    return out | {rel: (rel, there(rel + OFF)) for rel in coming if rel in had and _is_jar(rel) and not there(rel)}


# --------------------------------------------------------------- doing it
class Change:
    """The settings changed for a pack update, ready to be undone; ``write`` puts the pack's files in."""

    def __init__(self, m, p: Plan, d=None):
        self.m, self.p, self.d = m, p, d
        self.path = m.config.path
        self.before = self.after = None            # the settings without and with the pack's new version, once settings() wrote them
        self.files: dict[str, str] | None = None   # the new version's own files (path -> sha1), once written
        self.kept: list[str] = []      # files you changed: left as they are
        #: files that were there by the name of one it brings newly: the pack's are used (path -> your file's sha1 and
        #: the pack's, #649), and your copy beside each that backups leave out (path -> its path)
        self.replaced: dict[str, list[str]] = {}
        self.beside: dict[str, str] = {}
        self.backup = ""                           # the backup made just before (its file's name)
        self.brought: dict[str, str] = {}          # the settings the pack brought, for a server that had none (_brought)
        self.port: dict[str, object] = {}          # ... and its port, when that's used here already (_keep_port)
        self.world = False             # it had something new for a world that's there: left out
        self.written = 0
        self.archive: Path | None = None
        self.players: dict[str, dict] = {}         # its mods for players that aren't on Modrinth
        self.lost: list[str] = []                  # its files gone from Modrinth that couldn't be downloaded
        self.aside: list[str] = []                 # your own mod files with the name of one of its files: switched off
        self.off: list[str] = []                   # its own mod files that you had switched off, and the ones you had
        self.out: list[str] = []                   # removed: they stay so (_not_on)
        self.managed: list | None = None           # the server's installed mods, when write() changed them
        self.only_files = False                    # no mod from a mod site changes: write() is all there's to do
        self.maybe: list[str] = []                 # files that may be yours, another build of one of its mods: switched off

    def _note(self, **more) -> None:
        """What to put right if Craft Conductor is stopped before this is done: the settings (``recover``), or only the
        pack's record, once the mods are in (``went_in``). It holds what craft-conductor.toml does: this account's only."""
        path = _update_path(self.m.config.root)
        path.parent.mkdir(parents=True, exist_ok=True)
        private.write_text(path, json.dumps({**self._so_far(), **more}))

    def _so_far(self) -> dict:
        return {"name": self.p.new.name, "before": self.before, "after": self.after, "replaced": self.replaced, "beside": self.beside,
                "settings": self.brought, "port": self.port, "backup": self.backup, "names": {x.key: x.name for x in self.p.add + self.p.friends_add}}

    def settings(self) -> None:
        try:
            pack = private.read_text(state_path(self.m.config.root))
        except OSError:
            pack = None

        def noted(text: str) -> str:  # (what's set on a page until the last moment is in it)
            self.before, self.after = text, self._with_the_new_version(text)
            # (what the update's backup notes as the server's settings: these, not the new ones, #358)
            self.m.settings_before = {"toml": text, "pack": pack}
            self._note()
            return self.after
        configmod.rewrite(self.path, noted)
        self.m.reload_config()

    def _with_the_new_version(self, text: str) -> str:
        p, new, now = self.p, self.p.new, tomllib.loads(text)
        listed = _mods_in(now)
        for mod in p.add:
            if mod.key not in listed:
                block = configmod.mod_block(ModSpec(*mod.key.split(":", 1), required=mod.required, channel=mod.channel, pack=True))
                text = configmod.with_pin(configmod.with_mod(text, block), mod.key, Pin(mod.version, new.minecraft))
        for mod in p.move + p.same:
            text = configmod.with_pin(text, mod.key, Pin(mod.version, new.minecraft))
        for key in p.remove:
            text = configmod.with_pin(configmod.without_mod(text, *key.split(":", 1)), key, None)
        friends = now.get("client", {}).get("mods", [])
        mods = list(friends)
        added = {mod.key for mod in p.add}
        for key in p.friends_remove:
            mods = [x for x in mods if x != _listed_as(key)]
            if key not in added:  # (now one of its server mods: held at that file)
                text = configmod.with_pin(text, key, None)
        for mod in p.friends_add + p.friends_move:
            if not mod.listed & set(mods):
                mods.append(_listed_as(mod.key))
            text = configmod.with_pin(text, mod.key, Pin(mod.version, new.minecraft))
        if mods != friends:
            text = configmod.with_value(text, "client", "mods", json.dumps(mods))
        only = now.get("client", {}).get("only", [])
        if left := [x for x in only if x in p.friends_remove]:
            text = configmod.with_value(text, "client", "only", json.dumps([x for x in only if x not in left]))
        # (its loader held at the new version's build)
        for table, key, value in (("server", "minecraft", p.minecraft), ("server", "loader_version", new.loader_version),
                                  ("modpack", "version", new.version), ("modpack", "name", new.name[:200])):
            if value:
                text = configmod.with_value(text, table, key, configmod.toml_string(value))
            elif key == "loader_version":
                text = configmod.without_value(text, table, key)
        return text

    def undo(self) -> list[str]:
        """The settings as before the update, with what was set since. What there's to say of it, a line each."""
        self.m.settings_before = None
        said = _yours_back(self.m, self._so_far()) + (_settings_back(self.m, self._so_far()) if self.after else [])
        if self.managed is not None:
            self.m.lock.mods = self.managed
            lockmod.save(self.m.config.root, self.m.lock, touch=False)
        ownfiles.settle(self.m)
        self.m.reload_config()
        return said

    def fetch(self, folder: Path) -> None:
        """Download the new version (into ``folder``) before the server is stopped for the update."""
        self.archive = _download_pack(self.m, self.p.new, folder)
        if self.p.new.source == "modrinth":
            from . import modpack
            index, z = modpack.read_index(self.archive)
            z.close()
            self.players = modpack.players_files(index, self.p.gone, self.m.http)

    def changes_mods(self) -> bool:
        """Whether a mod file that's there goes, or is replaced by one of the pack's own: not while the server uses it
        (Windows doesn't let go of it)."""
        server_dir, old = self.m.server_dir, self._had()
        new = {rel: sha1 for rel, sha1, *_ in _files(self.m, self.p.new, self.archive, self.p.gone)}
        return any(rel.startswith("mods/") and rel.endswith(".jar") and old.get(rel) != new.get(rel)
                   and (server_dir / rel).is_file() for rel in {*old, *new})

    def _had(self) -> dict[str, str]:
        """The pack's own files the server has (path -> sha1): the ones in its record, and what an update of it that was cut
        off left there (#644)."""
        return {**load_state(self.m.config.root)["files"], **ownfiles.the_packs_left(self.m)}

    def write(self) -> None:
        """The pack's own files (configs, scripts, mods that aren't on a mod site), into the server folder:
        called once the update's backup is made (Manager.apply's ``prepare``), so a failed update puts
        them back too."""
        server_dir, before, had = self.m.server_dir, self._had(), None if self.only_files else _saved(self.m)
        self.files, own = {}, server_dir / SERVER_SETTINGS
        there = own.is_file()
        left = ownfiles.the_packs_left(self.m)  # (nobody played these yet: an update that was cut off was putting them in)
        worlds = {p.parent.name.lower() for p in server_dir.glob("*/level.dat*")  # (not one that only comes in now)
                  if p.relative_to(server_dir).as_posix() not in left}
        coming = {rel: sha1 for rel, sha1, *_ in _files(self.m, self.p.new, self.archive, self.p.gone)}
        # Only its capitals changed: the same file (#776), also one a mod on the list had.
        renamed = set(packfiles.other_names(server_dir, [*before, *(f"mods/{x.filename}" for x in self.m.lock.mods)], coming).values())
        old = packfiles.as_named(server_dir, before, coming)
        coming = {rel: sha1 for rel, sha1 in coming.items() if not _in_a_world(rel, worlds)
                  and not is_settings(server_dir, PurePosixPath(rel).parts)}
        stay = _not_on(self.m, coming)
        coming = {rel: sha1 for rel, sha1 in coming.items() if rel not in stay or stay[rel][1]}
        # Your own mod files by the name of one that comes (asked before those are noted).
        jars = {t.name: sha1 for rel, sha1 in coming.items()
                if rel not in old and (t := server_dir / rel).parent == self.m.mods_dir and t.suffix == ".jar"}
        mine = {p.name.lower(): p for p in ownfiles.in_the_way(self.m, jars)}
        ownfiles.expect_the_packs(self.m, coming)
        self.backup = next((x.name for x in reversed(list_backups(self.m.config.backups.dir))), "")
        no_backup = {x.lower() for x in (*self.m.config.backups.exclude, *LOG_FOLDERS)}  # (the folders it leaves out)
        for rel, sha1, put, gone in _files(self.m, self.p.new, self.archive, self.p.gone, say=True):
            if _in_a_world(rel, worlds):
                self.world |= sha1 != old.get(rel)
                if rel in old:
                    self.files[rel] = old[rel]
                continue
            parts = PurePosixPath(rel).parts
            target = server_dir.joinpath(*parts)
            if own.is_file() and is_settings(server_dir, parts):  # (its port, its world's folder, who can join: the server's own by now)
                if there and sha1_file(own) != sha1:
                    self.kept += [SERVER_SETTINGS] * (SERVER_SETTINGS not in self.kept)
                    with contextlib.suppress(HttpError, HashMismatch, OSError):
                        _packs_settings(server_dir, parts, put)
                continue
            self.files[rel] = sha1
            was, off = stay.get(rel, (rel, False))
            if rel in stay:
                (self.off if off else self.out).append(target.name)
                if not off or sha1_file(server_dir / (was + OFF)) == sha1 and was == rel:
                    continue
                if was == rel and sha1_file(server_dir / (rel + OFF)) != old[rel]:
                    self.kept.append(rel)
                    continue
            # (a mod's file: yours is switched off, below, and any other was one of the server's mods)
            replaces = target.is_file() and rel not in old and not (rel.startswith("mods/") and rel.endswith(".jar"))
            if target.is_file():
                here = sha1_file(target)
                if here == sha1:
                    continue
                if rel in old and here != old[rel]:
                    self.kept.append(rel)  # (you changed it since the pack put it there)
                    continue
            yours = mine.pop(target.name.lower(), None) if target.parent == self.m.mods_dir else None
            moved = ownfiles.put_aside(yours) if yours else None
            if replaces:  # (noted first: it's said also when the power goes)
                self.replaced[rel] = [here, sha1]
                if rel.split("/", 1)[0].lower() in no_backup:
                    self.beside[rel] = ownfiles.free_beside(target).relative_to(server_dir).as_posix()
                self._note()
                if rel in self.beside:
                    shutil.copy2(target, server_dir / self.beside[rel])
            try:
                put_file(server_dir, parts, put)
            except (HttpError, HashMismatch, OSError) as e:
                if not gone:
                    raise
                # (as when a server is made from the pack, #411: the others needn't wait for it, and it's said)
                log.warning("%s isn't on Modrinth any more and its file couldn't be downloaded (%s)", rel, e)
                self.lost.append(target.name)
                del self.files[rel]
                if moved is not None:  # (nothing took its name)
                    moved.rename(target)
                if self.replaced.pop(rel, None) and rel in self.beside:
                    private.replace(server_dir / self.beside.pop(rel), target)
                continue
            if off:
                private.replace(target, server_dir / (rel + OFF))
                if was != rel and sha1_file(server_dir / (was + OFF)) == old[was]:
                    private.unlink(server_dir / (was + OFF))
            self.written += 1
            if not there and is_settings(server_dir, parts):
                self.port = _keep_port(self.d, self.m)
                self.brought = _brought(server_dir, self.port)
                if foreign_address(read_properties(target).get("server-ip", "")):  # (it couldn't start on it, #820)
                    self.brought["server-ip"] = "left out"
                    write_properties(target, {"server-ip": None})
                self._note()  # (it's said also when the power goes)
            if moved is not None:
                self.aside.append(moved.name)
        # A mod whose project went from Modrinth since: its file is one of the pack's own now, and stays when
        # the update takes away the ones the server had from Modrinth.
        packs = packfiles.as_named(server_dir, self.files, [f"mods/{x.filename}" for x in self.m.lock.mods])
        kept = [x for x in self.m.lock.mods if not (x.key in self.p.remove and f"mods/{x.filename}" in packs)]
        if len(kept) != len(self.m.lock.mods):
            self.managed, self.m.lock.mods = self.m.lock.mods, kept
        from .modpack import _safe_target
        for rel, sha1 in old.items():  # what the pack doesn't have any more: a mod file goes (unless you changed it)
            if rel in self.files:
                continue
            if not rel.startswith("mods/") or not rel.endswith(".jar"):
                self.files[rel] = sha1  # (it stays, and is the pack's still when a later version brings it again, #649)
                continue
            try:
                target = _safe_target(server_dir, rel)  # (never outside the server folder, whatever the file says)
            except safearchive.UnsafeName:
                continue
            if target.is_file() and not safearchive.is_link(target) and sha1_file(target) == sha1:
                target.unlink()
        if renamed:
            listed, put = ownfiles._noted(self.m)  # (the pack's by its new name too, until this is done)
            jars = {rel: self.files[rel] for rel in renamed if _is_jar(rel) and rel in self.files and rel not in self.kept}
            ownfiles.replace(self.m, listed, {**put, **jars}, ownfiles.maybe_yours(self.m))
            for rel in renamed:
                for name in (rel, rel + OFF):
                    packfiles.rename_to(server_dir, name)
        self._note(had=had, record=self._record())

    def _record(self) -> dict:
        """What ``record`` is told once this is done."""
        new, state = self.p.new, load_state(self.m.config.root)
        removed = sorted(set(state["removed"]) | {x.key for x in self.p.kept_removed})
        return {"source": new.source, "project": new.project, "version": new.version, "name": new.name,
                "mods": {x.key: x.version for x in new.server.values() if x.key not in removed}, "removed": removed,
                "friends": {x.key: x.version for x in new.friends.values()},
                "files": state["files"] if self.files is None else self.files, "players": self.players}

    def done(self) -> None:
        self.m.settings_before = None
        _finish(self.m, self._record())


def _keep_port(d, m) -> dict[str, object]:
    """As in setup, a pack's port that another server here or Craft Conductor uses isn't taken over (#677): the server keeps the
    one it had, which the newest backup that has its settings knows. When none does, or that one is used too by now, it gets a
    free one. The port the pack ``wants``, and whether the server's own is ``kept``; {}: the pack's is used."""
    from . import snapshots
    path, hub = m.server_dir / SERVER_SETTINGS, getattr(d, "hub", None)
    if hub is None:
        return {}
    wants, used = number(read_properties(path), "server-port", 0), {*hub.ports(exclude=d.server_id), *hub.reserved_ports()}
    if not wants or wants not in used:
        return {}
    notes = (snapshots.load(x) or {} for x in reversed(list_backups(m.config.backups.dir)))
    had = next((port for x in notes if (port := number(x.get("properties") or {}, "server-port", 0))), 0)
    kept = 0 < had < 65536 and had not in used
    write_properties(path, {"server-port": str(had if kept else hub.free_port())})
    return {"wants": str(wants), "kept": kept}


def _brought(server_dir: Path, port: dict[str, object]) -> dict[str, str]:
    """Which settings the server has from a pack's server.properties, when it had none: the ones that aren't as usual, and
    always whether there's a whitelist, each with its value in words ("": it's not for everyone who reads Activity, or no page
    has the setting: setup.other_settings). Its port too when it isn't the pack's (``port``: _keep_port)."""
    from .serverprops import BY_KEY
    from .setup import NOT_IN_ACTIVITY, SETTINGS, _same, _shown, other_settings
    now, out = read_properties(server_dir / SERVER_SETTINGS), {}
    for key, usual in SETTINGS.items():
        if key not in now or _same(key, usual, now[key]) and not (key == "white-list" or key == "server-port" and port):
            continue
        value = _shown(key, now[key])
        if key == "motd" and value.lower() == usual.lower():
            continue  # (Minecraft's own usual name: "A Minecraft Server")
        if key in BY_KEY and BY_KEY[key].kind == "bool":
            value = "On" if value == "true" else "Off"
        elif key in ("difficulty", "gamemode", "level-type"):
            value = value.replace("_", " ").capitalize()
        out[key] = "" if key in NOT_IN_ACTIVITY else value
    return out | dict.fromkeys(other_settings(now, {}), "")


def _settings_said(brought: dict[str, str], port: dict[str, object]) -> list[str]:
    """What to say of them (``_brought``, ``_keep_port``), as setup does of a new server's (#658)."""
    from .serverprops import BY_KEY
    from .setup import BASICS, NOT_OUR_ADDRESS
    details = []
    if brought:
        details.append("the modpack has its own server settings; you can change them on the server's Settings page")
    for key, value in brought.items():
        if key == "server-port" and port:
            wants = port["wants"]
            details.append(f"Port: the modpack wants {wants}, which is already used here, so yours stays: {value}." if port["kept"]
                           else f"Port: the modpack wants {wants}, which is already used here, so the server gets a free one: {value}.")
            continue
        if key == "server-ip" and value:
            details.append(NOT_OUR_ADDRESS)
            continue
        label = BY_KEY[key].label if key in BY_KEY else BASICS.get(key, key)
        details.append(f"{label}: the modpack sets {value}." if value else f"{label}: the modpack has its own.")
    return details


def _finish(m, new: dict) -> None:
    """The pack is updated: remember it (``new``: Change._record)."""
    _players_copies(m, load_state(m.config.root)["files"], new["files"])
    record(m.config.root, **new)
    forget(m)
    ownfiles.settle(m)


def _players_copies(m, before: dict, now: dict) -> None:
    """A pack's own mod you also added to your files for players, so friends got it (#590): the old version's
    file goes from there too when the pack has another now, or friends would get that one beside the new one."""
    from .clientpack import client_dir, local_jars
    # (one that stays off the server, as you moved it to them: theirs is the only one they get, #736)
    only, jars = dict.fromkeys((was for was, _ in _not_on(m, now).values()), ""), local_jars(m.config)
    before, now, only = (packfiles.as_named(client_dir(m.config), x, [f"mods/{jar.name}" for jar in jars]) for x in (before, now, only))
    for jar in jars:
        sha1 = before.get(f"mods/{jar.name}")
        if f"mods/{jar.name}" in only:
            continue
        if sha1 and sha1 != now.get(f"mods/{jar.name}") and sha1_file(jar) == sha1:
            jar.unlink()
            log.info("%s was the pack's old file: taken out of your own files for players", jar.name)


# --------------------------------------------------------------- one that was cut off
def _update_path(root: Path) -> Path:
    return root / configmod.STATE_DIR / UPDATE


def _cut_off(m) -> dict:
    """The note of an update of the pack that Craft Conductor was stopped in (not of one that runs now)."""
    if getattr(m, "settings_before", None):
        return {}
    try:
        note = json.loads(private.read_text(_update_path(m.config.root)))
    except (OSError, ValueError):
        return {}
    return note if isinstance(note, dict) and isinstance(note.get("before"), str) and isinstance(note.get("after"), str) else {}


def went_in(m) -> str:
    """The version that an update that was cut off went to, when it had only the pack's record left to write ("": it hadn't):
    the pack's own files were all there, and the lock file was saved since (``had``; None: no mod of it changes). Asked before
    anything is put right."""
    note = _cut_off(m)
    return str(note.get("name") or "the modpack") if isinstance(note.get("record"), dict) and note.get("had") != _saved(m) else ""


def _saved(m) -> list:
    """Which lock file this is: what's installed, and when that update was done (the mods can be the same after one, too)."""
    return [installed(m.lock).fingerprint, m.lock.updated_at]


def recover(m, went_in: str) -> str:
    """Put an update of the pack that was cut off right, after the server's files were (Manager.recover). The settings said
    the new version from its first moment on: it was never offered again, and the version after it took its mods for ones
    held by hand (#644). What there's to say, a line each ("": nothing)."""
    rmtree(_half_written(m.server_dir), ignore_errors=True)
    note, details = _cut_off(m), []
    if not note:
        return ""
    if went_in:
        _finish(m, note["record"])
        beside = note.get("beside", {})
        details += _settings_said(note.get("settings", {}), note.get("port", {}))
        details += _replaced([x for x in note.get("replaced", {}) if x not in beside], list(beside.values()), _backup_there(m, note))
        return "\n".join(details)
    brought, port = note.get("settings"), note.get("port", {})
    if brought and _brought(m.server_dir, port) == brought:  # (they stayed: nothing was put back from a backup)
        details += _settings_said(brought, port)
    details += _yours_back(m, note) + _settings_back(m, note)
    m.reload_config()
    name = note.get("name")
    return "\n".join([f"Craft Conductor was stopped while it updated the modpack to {name}: update the pack again", *details])


def forget(m) -> None:
    try:
        private.unlink(_update_path(m.config.root))
    except OSError as e:
        log.warning("couldn't remove %s: %s", UPDATE, e)


def _backup_there(m, note: dict) -> bool:
    return bool(note.get("backup")) and (m.config.backups.dir / note["backup"]).is_file()


def _replaced(names: list[str], copies: list[str], in_backup: bool = True) -> list[str]:
    """What to say of your files that the pack's took the place of (#649). ``copies``: the ones kept beside them."""
    details = []
    if names:
        files = _first(names)
        details.append(f"replaced by the pack's: {files} (yours are in the backup made just before)" if in_backup
                       else f"replaced by the pack's: {files} (the backup with yours is gone)")
    if copies:
        files = _first(copies)
        details.append(f"replaced by the pack's; yours are kept as {files} (backups leave that folder out)")
    return details


def _first(names: list[str]) -> str:
    return ", ".join(names[:5]) + (", …" if len(names) > 5 else "")


def _yours_back(m, note: dict) -> list[str]:
    """After an update of the pack that failed or was cut off: your files that it replaced and backups leave out, from the
    copies beside them. What's still replaced, in words."""
    left, kept = [], []
    for rel, (yours, packs) in note.get("replaced", {}).items():
        target, copy = m.server_dir / rel, note["beside"].get(rel)
        here = sha1_file(target) if target.is_file() else None
        try:
            if copy is None:
                left += [rel] * (here != yours)
            elif here == yours:
                (m.server_dir / copy).unlink(missing_ok=True)
            elif here in (None, packs):
                private.replace(m.server_dir / copy, target)
            else:  # (half of the pack's, or yours again since)
                kept.append(copy)
        except OSError as e:
            log.warning("couldn't put %s back: yours is kept as %s (%s)", target, copy, e)
            kept.append(copy)
    return _replaced(left, kept, _backup_there(m, note))


def _settings_back(m, note: dict) -> list[str]:
    """The settings as before the update, with all that was set since: only what it wrote itself is taken back. What
    couldn't be kept, in words."""
    from .sides import _slug
    said = []

    def back(now: str) -> str:
        said.clear()
        try:
            text, removed, friends, lost = _taken_back(note["before"], note["after"], now, lambda pid: _slug(m, pid))
        except (ValueError, TypeError, AttributeError, KeyError) as e:
            log.warning("craft-conductor.toml can't be read (%s): the one from before the update is used", e)
            copy = ownfiles.free_beside(m.config.path)
            private.write_text(copy, now)
            file = copy.name
            said.append(f"your settings file couldn't be read, so it's as before the update: yours is kept as {file}")
            from .snapshots import _links, _with_links
            return _with_links(note["before"], _links(m.config.root, m))
        state = load_state(m.config.root)
        if (removed or friends) and any(state.values()):  # (the pack's next version doesn't bring them again)
            _save_state(m.config.root, {**state, "removed": sorted({*state["removed"], *removed}), "friends": {**friends, **state["friends"]}})
        if lost:
            names = _first([note.get("names", {}).get(x, x) for x in lost])
            said.append(f"you changed this since, but it came with the update and went with it: {names}")
        return text
    configmod.rewrite(m.config.path, back)
    forget(m)
    return said


def _mods_in(settings: dict) -> dict[str, dict]:
    return {f"{x.get('source', 'modrinth')}:{x['id']}": x for x in settings.get("mods", [])}


def _taken_back(before: str, after: str, now: str, slugs) -> tuple[str, list[str], dict[str, str], list[str]]:
    """``now`` (a craft-conductor.toml's text) without what an update of the pack wrote in it (``before`` -> ``after``), where
    it's still as the update wrote it: the rest is what was set since, and stays (a mod added, removed or moved, another
    version of one, any setting). Also what came with the update and was taken off since, the server's mods and friends'
    (key -> version), and what was changed since but goes with the update all the same. ``slugs``: a Modrinth mod's."""
    was, wrote, have = (tomllib.loads(x) for x in (before, after, now))
    if now in (before, after) or have.get("modpack", {}).get("version") != wrote["modpack"]["version"]:  # (cut off before that)
        return before if now == after else now, [], {}, []
    (mods_was, mods_wrote, mods_now), lost = (_mods_in(x) for x in (was, wrote, have)), []
    came = [key for key in mods_wrote if key not in mods_was]
    for key in came:
        if mods_now.get(key, {}).get("pack"):  # (one you took off and added again is yours)
            now = configmod.without_mod(now, *key.split(":", 1))
            if mods_now[key] != mods_wrote[key]:
                lost.append(key)
    yours = {key for key in mods_now if key not in mods_wrote}
    again = {key for key in mods_was if key not in mods_wrote and yours and (
        key in yours or key.startswith("modrinth:") and {f"modrinth:{x}" for x in slugs(key[9:])} & yours)}
    for key in mods_was:
        if key not in mods_wrote and key not in again:  # (added again since: it's yours now, as you added it)
            now = configmod.with_mod(now, configmod.mod_as_written(before, *key.split(":", 1)))

    friends_was, friends_wrote, friends_now = (x.get("client", {}).get("mods", []) for x in (was, wrote, have))
    friends = [x for x in friends_was if x in friends_now or x not in friends_wrote]
    friends += [x for x in friends_now if x not in friends_wrote and x not in friends]
    if friends != friends_now:
        now = configmod.with_value(now, "client", "mods", json.dumps(friends))
    # (one it took from friends that you had moved to Players)
    only_was, only_wrote, only_now = (x.get("client", {}).get("only", []) for x in (was, wrote, have))
    if left := [x for x in only_was if x not in only_wrote and x not in only_now and x not in again]:
        now = configmod.with_value(now, "client", "only", json.dumps([*only_now, *left]))
    friends_came = [x if ":" in x else f"modrinth:{x}" for x in friends_wrote if x not in friends_was]

    pins_was, pins_wrote, pins_now = (x.get("pins", {}) for x in (was, wrote, have))
    here = {*_mods_in(tomllib.loads(now)), *(x if ":" in x else f"modrinth:{x}" for x in friends)}
    for key in {**pins_was, **pins_wrote, **pins_now}:
        pin = pins_was.get(key)
        if pins_now.get(key) != pins_wrote.get(key):  # (another version chosen since)
            if key in here or key not in {*came, *friends_came}:
                continue
            if key in pins_now:
                lost.append(key)
        elif pins_wrote.get(key) == pin or key in again:
            continue
        now = configmod.with_pin(now, key, Pin(pin["version"], pin.get("minecraft", "")) if pin else None)

    server_was, server_wrote, server_now = (x.get("server", {}) for x in (was, wrote, have))
    set_since = {x for x in ("minecraft", "loader_version") if server_now.get(x) != server_wrote.get(x)}
    if server_was.get("minecraft") != server_wrote.get("minecraft"):  # (a loader's build is for one Minecraft)
        if "minecraft" in set_since:
            set_since.add("loader_version")
        elif "loader_version" in set_since and server_now.get("loader_version"):
            set_since.clear()
            lost.append("loader_version")
    for table, key, value in (*(("server", x, server_was.get(x)) for x in ("minecraft", "loader_version") if x not in set_since),
                              *(("modpack", x, was["modpack"].get(x)) for x in ("version", "name"))):
        if value is None:
            now = configmod.without_value(now, table, key)
        elif value != have[table].get(key):
            now = configmod.with_value(now, table, key, configmod.toml_string(str(value)))
    return (now, [x for x in came if x not in mods_now],
            {x: pins_wrote.get(x, {}).get("version", "") for x in friends_came if x.removeprefix("modrinth:") not in friends_now},
            list(dict.fromkeys(lost)))


def _download_pack(m, new: Pack, folder: Path) -> Path:
    if new.source == "curseforge":
        from . import curseforgepack
        api = curseforgepack._Api(m.http, _key(m))
        mod, f = curseforgepack._pack(api, int(new.version))
        return curseforgepack._download(api, mod, f, folder / "pack.zip", "modpack file")
    from . import modpack
    info = modpack.version_info(m.http, new.version)
    archive = m.http.download(info["url"], folder / "pack.mrpack", sha1=info["sha1"], sha512=info["sha512"])
    if archive.stat().st_size > modpack.MAX_PACK:
        raise ModpackError("that modpack is too big")
    return archive


def _files(m, new: Pack, archive: Path, gone: set[str], say: bool = False):
    """The new version's own files: (path in the server folder, sha1, write it into a folder, one of the mods ``gone`` from Modrinth).
    ``say``: as players_lists."""
    if new.source == "curseforge":
        from . import curseforgepack
        manifest, z = curseforgepack.read_manifest(archive)
        prefixes = (str(manifest.get("overrides") or "overrides") + "/",)
        downloads = []
    else:
        from . import modpack
        index, z = modpack.read_index(archive)
        prefixes = modpack.OVERRIDES
        downloads = modpack.other_files(index, m.server_dir, gone)
    from .modpack import _override_members
    with z:
        what = f"the modpack {safearchive.printable(new.name)}"
        chosen = {"/".join(parts): (member, parts) for member, parts in _override_members(z, m.server_dir, what, prefixes)}
        first: dict[str, str] = {}
        for rel, (member, parts) in list(chosen.items()):  # (two names that are one file here: the first name, with what's in the later)
            one = first.setdefault(packfiles.plain(rel), rel)
            if one != rel and not is_settings(m.server_dir, parts) and packfiles.one_file(m.server_dir, one, rel):
                chosen[one] = member, chosen[one][1]
                del chosen[rel]
        lists = players_lists(m.server_dir, [*(parts for _, parts in chosen.values()), *(tuple(rel.split("/")) for rel, _, _ in downloads)], say)
        for rel, (member, parts) in chosen.items():  # (server-overrides/ over overrides/, as when it was set up)
            if parts in lists:
                continue
            yield rel, _member_sha1(z, member), lambda folder, member=member, parts=parts: copy_member(z, member, folder, parts), False
    for rel, url, hashes in downloads:
        sha1 = hashes.get("sha1")
        if not sha1 or tuple(rel.split("/")) in lists:
            continue
        found = MODRINTH_FILE.match(url)
        yield rel, sha1, lambda folder, rel=rel, url=url, hashes=hashes: _download_to(m.http, url, hashes, folder, rel), \
            bool(found and found.group(1) in gone)


def _in_a_world(rel: str, worlds: set[str]) -> bool:
    """Whether a pack's file belongs to a world that's there (played or not, by whatever name; Paper keeps its Nether
    and End beside it): the map, the players' things. Not its data packs and its mods' settings."""
    top, *inside = rel.lower().split("/")
    return bool({top, top.removesuffix("_nether"), top.removesuffix("_the_end")} & worlds) \
        and inside[:1] not in (["datapacks"], ["serverconfig"])


def _member_sha1(z: zipfile.ZipFile, member: zipfile.ZipInfo) -> str:
    digest = hashlib.sha1()
    with open_member(z, member) as src:
        while chunk := src.read(1 << 20):
            digest.update(chunk)
    return digest.hexdigest()


def _download_to(http: HttpClient, url: str, hashes: dict, folder: Path, rel: str) -> None:
    from .modpack import _safe_target
    target = _safe_target(folder, rel)
    target.parent.mkdir(parents=True, exist_ok=True)
    http.download(url, target, sha1=hashes.get("sha1"), sha512=hashes.get("sha512"))


def run(d, version: str) -> str:
    """The update, as a job of the server's (daemon.py): settings, then the usual update with the
    pack's files put in after its backup. Everything goes back as it was when it fails."""
    m = d.m
    if not (d.proc and d.proc.running):
        m.recover()  # (one that was cut off is put right first, as in Manager.apply: the settings are planned from)
    p = plan(m, open_version(m, version))
    with tempfile.TemporaryDirectory() as tmp:
        change = Change(m, p, d)
        change.fetch(Path(tmp))
        message = _update(d, change)
    details, settings = [], _settings_said(change.brought, change.port)
    if p.add or p.dropped or p.move:
        details.append(f"{len(p.add)} mod(s) added, {len(p.dropped)} removed, {len(p.move)} moved to the pack's new file")
    if change.kept:
        files = ", ".join(change.kept[:5]) + (", …" if len(change.kept) > 5 else "")
        details.append(f"kept your changes to {files}")
    details += _replaced([x for x in change.replaced if x not in change.beside], list(change.beside.values()))
    if change.world:
        details.append("the world stays as you play it: the pack's own files for it weren't used")
    if out := [*(x.name for x in p.kept_removed), *change.out]:
        details.append(f"left out as before: {', '.join(out[:5])}")
    if change.off:
        details.append(f"switched off as before: {', '.join(change.off[:5])}")
    if change.aside:
        details.append(ownfiles.same_name(change.aside))
    if change.maybe:
        details.append(ownfiles.another_build(change.maybe))
    if change.lost:
        details.append(f"left out, gone from Modrinth: {', '.join(change.lost[:5])}")
    log.info("%s%s", message, f" ({'; '.join(details)})" if details else "")
    for line in settings:
        log.info("%s", line)
    # (each detail on a line of its own: the page translates a message line by line, #542)
    return "\n".join([message, *settings, *details])


def _may_run(hours: dict) -> bool:
    """Not outside the server's hours, unless it's kept on (``Daemon.hours_info``)."""
    return bool(hours["on"] or hours["kept"] or not hours["active"])


def _update(d, change: Change) -> str:
    from . import backup
    m, p = d.m, change.p
    stopped = False  # (stopped to put its files back after a failed update: started again after)
    try:
        change.settings()
        decision, changes = m.check(p.minecraft, retry_failed=True)
        if decision.plan is None:
            blocked = decision.blocked[0] if decision.blocked else None
            # (a line each: the page translates them line by line, #550)
            why = "\n".join(b.explain(blocked.minecraft, blocked.loader) for b in blocked.blockers[:3]) if blocked and blocked.blockers \
                else (blocked.loader_problem if blocked else "nothing could be installed")
            raise ModpackError(f"{p.new.name} can't be installed: {why}")
        missing = m.missing_manual(decision.plan)
        if missing:
            raise ModpackError(f"{p.new.name} has {len(missing)} mod(s) to download by hand first: "
                               + ", ".join(x.name for x in missing[:5]) + ". Download them (Mods page), then update the pack again.")
        was_running, before = bool(d.proc and d.proc.running), d.proc
        told = before is not None and before.told_to_stop  # (as in Daemon.check_for_updates)
        again = d.gave_up and not was_running and not told and _may_run(d.hours_info())  # (it gets a try with this version, #676)
        if (changes is None or changes.empty) and not (was_running and change.changes_mods()) and not again:
            # (only its own files changed: backed up first all the same)
            cfg = m.config
            proc = d.proc if d.proc and d.proc.running else None
            try:  # (a running server's world: saving paused while it's copied, as for any backup)
                if proc:
                    proc.pause_saving()
                archive = backup.create(m.server_dir, cfg.backups.dir, f"before-pack-{p.new.version}", cfg.backups.exclude)
            finally:
                if proc:
                    proc.resume_saving()
            from . import snapshots
            snapshots.record(archive, m)  # (so Roll back to this puts the pack's version back too, #358)
            change.only_files = True
            try:
                change.write()
            except Exception as e:
                # Never swapped in under a running server (its world would go on being written to the old
                # folder, and be lost): stopped first, as Stop does, then put back as it was.
                if d.proc and d.proc.running:
                    d.stop_server()
                    stopped = True
                own = snapshots.undo_update(archive, m)
                if own:
                    reason = e.friendly if isinstance(e, HttpError) else str(e)
                    raise ModpackError(f"{reason}\n{ownfiles.added_since(own)}") from e
                raise
            running = bool(d.proc and d.proc.running)
            message = f"Updated the pack to {p.new.name}: its files" + (" (used from the server's next start)" if running else "")
        else:
            result = m.apply(decision.plan, server=before, restart=again or (was_running or d.want_running) and not told, prepare=change.write)
            if result.process:
                d.proc = result.process
                if again and d.proc is not before:  # (a refused one gives back what it was given, which is off)
                    d.want_running, d.gave_up = True, False
            if was_running or told:
                d.stays_off(before)
            if not result.ok:
                raise ModpackError(result.text) from result.error
            d._forget_gone()  # (as after any other update)
            message = f"Updated the pack to {p.new.name}"
            change.aside += result.aside
            change.maybe += result.maybe
    except Exception as e:
        said = change.undo()
        if stopped and not d.stays_off(d.proc):
            try:
                d.start_server()
            except Exception as e2:
                log.warning("couldn't start the server again after the failed pack update: %s", e2)
        if said:
            raise ModpackError("\n".join([e.friendly if isinstance(e, HttpError) else str(e), *said])) from e
        raise
    change.done()
    packfiles.note_soon(m)
    try:
        from .daemon import decision_to_dict
        d.last_check = decision_to_dict(m, *m.check())
    except Exception:
        pass
    return message

