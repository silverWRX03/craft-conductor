"""First-time server setup, shared by the web UI's setup page and the terminal wizard.

`craft-conductor start` with no server yet writes a placeholder config and marks setup as
*pending*; the web UI then shows the setup page instead of the dashboard, and
nothing is downloaded or started until the person submits it.
"""

from __future__ import annotations

import contextlib
import filecmp
import functools
import glob
import hashlib
import json
import logging
import os
import re
import shutil
import sys
import tomllib
import zipfile
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path

from . import config as configmod
from .config import ConfigError, ModSpec
from .doctor import foreign_address
from . import private, safearchive, serverprops
from .properties import number as prop_number, read_properties, server_name, servers_own, write_properties
from .removal import rename, rmtree

log = logging.getLogger(__name__)

PENDING = "setup-pending"
# A new server is open to anyone with the address until you turn the whitelist on yourself,
# whatever a modpack or Minecraft's own defaults say, unless it can be reached from the internet
# (reach.py): then its whitelist is on (CLOSED_BY_DEFAULT), and off only if the person was warned.
OPEN_BY_DEFAULT = {"white-list": "false", "enforce-whitelist": "false"}
CLOSED_BY_DEFAULT = {"white-list": "true", "enforce-whitelist": "true"}
NAME_LIMIT = 59  # server.properties motd is shown in the server list; keep it short
WORLD_CHOICE = r"(save:)?[a-f0-9]{16}"  # an upload's staging id, or a singleplayer world's
PACK_VERSION = r"[A-Za-z0-9]{8}|curseforge:\d{1,10}"  # Modrinth's id of it, or CurseForge's of its file
RELEASE = re.compile(r"\d{1,3}(\.\d{1,3}){1,2}")  # a Minecraft release (1.21.1, 26.2): not a snapshot

LOADER_INFO = [
    ("fabric", "Fabric", "Lightweight and quick to update. Most performance and quality-of-life mods.", True),
    ("neoforge", "NeoForge", "The modern Forge. Big content mods and modpacks for recent versions.", True),
    ("forge", "Forge", "The classic loader. Best for older modpacks (Minecraft 1.20.1 and earlier).", True),
    ("quilt", "Quilt", "A Fabric fork that also runs most Fabric mods.", True),
    ("paper", "Paper", "Fast plain Minecraft that runs server plugins (from Modrinth). Players join with no mods.", True),
    ("purpur", "Purpur", "Paper with many more settings to tweak gameplay (purpur.yml). Runs the same plugins. Players join with no mods.", True),
    ("vanilla", "Vanilla", "Plain Minecraft with no mods.", False),
]
DIFFICULTIES = ("peaceful", "easy", "normal", "hard")
GAMEMODES = ("survival", "creative", "adventure", "spectator")
# What the setup page writes to server.properties, each with the value that means nothing was chosen; and the names
# of the ones that aren't among its advanced settings.
SETTINGS = {"server-port": "25565", "motd": "A Minecraft server", "max-players": "20", "difficulty": "normal", "gamemode": "survival",
            **{p.key: p.default for p in serverprops.PROPS}}
BASICS = {"server-port": "Port", "motd": "Server name", "max-players": "Max players", "difficulty": "Difficulty", "gamemode": "Game mode"}
# Minecraft's other settings, as they usually are: neither the setup page nor the Settings page has them, a modpack may (#731).
OTHERS = {"server-ip": "", "enable-query": "false", "query.port": "25565", "accepts-transfers": "false", "bug-report-link": "",
          "broadcast-console-to-ops": "true", "broadcast-rcon-to-ops": "true", "chat-spam-threshold-seconds": "10",
          "command-spam-threshold-seconds": "10", "enable-code-of-conduct": "false", "enable-jmx-monitoring": "false",
          "enable-legacy-status": "true", "key-rotation-period-seconds": "60",
          "function-permission-level": "2", "generator-settings": "{}",
          "log-ips": "true", "max-chained-neighbor-updates": "1000000", "pause-when-empty-seconds": "60",
          "prevent-proxy-connections": "false", "previews-chat": "false", "rate-limit": "0", "region-file-compression": "deflate",
          "resource-pack-id": "", "resource-pack-prompt": "", "status-heartbeat-interval": "0", "text-filtering-config": "",
          "text-filtering-version": "0", "use-native-transport": "true", "max-build-height": "256", "snooper-enabled": "true",
          "announce-player-achievements": "true"}
WORLDS_PACKS = ("initial-enabled-packs", "initial-disabled-packs")
MOST_OTHERS = 50  # settings of a modpack's that are named and that no page has
_NOT_TEXT = re.compile("[\x7f-\x9f\u061c\u200e\u200f\u202a-\u202e\u2066-\u2069]")  # (controls, and what turns the direction of a line around)
# Everyone invited can read Activity: these are named there without their values. A seed tells a player where everything in
# the world is; the others say who can get in as whom and what operators may do, or are links of the person's own.
NOT_IN_ACTIVITY = {"level-seed", *(p.key for p in serverprops.PROPS if p.group in ("Players & access", "Resource pack"))}


def pending_path(root: Path) -> Path:
    return root / ".craft-conductor" / PENDING


def is_pending(root: Path) -> bool:
    return pending_path(root).exists()


@contextlib.contextmanager
def _saving_choices():
    """Nothing is made, or downloaded, for a setup whose choices can't be kept for the next try."""
    try:
        yield
    except OSError as e:
        raise ConfigError(f"What you chose couldn't be saved, so setup stopped: {e.strerror or e}. "
                          "If the disk is full, free some space, then try again.") from e


def mark_pending(root: Path, spec: SetupSpec | None = None) -> None:
    """``spec``: what a new server is asked for, known from here on however little of it gets made (_choices)."""
    path = pending_path(root)
    note = json.dumps(_choices(spec, _chosen_world(spec) if spec.world_source else None)) if spec else "waiting for setup in the web UI\n"
    with _saving_choices():
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(note, encoding="utf-8")


def clear_pending(root: Path) -> None:
    _GOING_IN.pop(root, None)
    pending_path(root).unlink(missing_ok=True)
    with contextlib.suppress(OSError):  # (left behind, it does nothing)
        private.unlink(_packs_list(root))
    rmtree(_kept_world_dir(root), ignore_errors=True)
    rmtree(_half_written(root), ignore_errors=True)


def noted(root: Path) -> dict:
    """What a setup that hasn't finished was asked for and its files don't say (_choices): {} for nothing (it's
    only marked as pending, as by versions before 0.31.5). Whatever isn't of the right kind (a damaged file) is left out."""
    try:
        data = json.loads(private.read_text(pending_path(root)))
    except (OSError, ValueError, RecursionError):
        return {}
    if not isinstance(data, dict):
        return {}

    def text(d: dict, key: str, like: str = r"(?s).*") -> str:
        value = d.get(key)
        return value if isinstance(value, str) and re.fullmatch(like, value) else ""

    def texts(d: dict, key: str) -> list[str]:
        value = d.get(key)
        return [x for x in value if isinstance(x, str)] if isinstance(value, list) else []
    from .players import NAME_RE
    w = data.get("world") if isinstance(data.get("world"), dict) else {}
    chosen_world = {"world": text(w, "world", WORLD_CHOICE), "name": text(w, "name"), "version": text(w, "version") or None,
                    "mods": texts(w, "mods"), "older_ok": w.get("older_ok") is True,
                    "folder": f if safearchive.plain_name(f := text(w, "folder")) else "",
                    "own": texts(w, "own") if isinstance(w.get("own"), list) else None, "level": text(w, "level"), "came": texts(w, "came")}

    def settings(d: object) -> dict[str, str]:
        ok = isinstance(d, dict) and all(isinstance(v, str) and re.fullmatch(r"[\w.-]+", k, re.ASCII) and not servers_own(k) for k, v in d.items())
        return d if ok else {}
    before, packs, by_hand, files = settings(data.get("settings")), data.get("pack_settings"), data.get("by_hand"), data.get("kept_files")
    return {"settings": before if "server-port" in before else {}, "pack_settings": [settings(d) for d in packs] if isinstance(packs, list) else [],
            "world": chosen_world if chosen_world["world"] else None, "modpack": text(data, "modpack", PACK_VERSION),
            "by_hand": {k: v for k, v in by_hand.items() if safearchive.plain_name(k) and isinstance(v, str) and (not v or safearchive.plain_name(v))}
            if isinstance(by_hand, dict) else {},
            "kept_files": {k: v for k, v in files.items() if _a_path(k) and _a_path(v)} if isinstance(files, dict) else {},
            "modpack_name": text(data, "modpack_name"), "modpack_exclude": texts(data, "modpack_exclude"),
            "owner_name": text(data, "owner_name", NAME_RE.pattern)}


def _a_path(value: object) -> bool:
    """Whether it's the path of a file in the server's folder, as setup writes it down."""
    try:
        return isinstance(value, str) and "/".join(safearchive.parts(value)) == value
    except safearchive.UnsafeName:
        return False


def _write_note(root: Path, note: dict) -> None:
    path = pending_path(root)
    tmp = path.with_name(path.name + ".part")
    with _saving_choices():
        tmp.write_text(json.dumps(note), encoding="utf-8")
        private.replace(tmp, path)  # (never half a note)


def _kept_world_dir(root: Path) -> Path:
    return pending_path(root).with_name("setup-world")


def kept_world(root: Path) -> Path | None:
    """The uploaded world of a setup that hasn't finished: it's needed again when what failed came before it."""
    choice = (noted(root).get("world") or {}).get("world", "")
    if not choice or choice.startswith("save:"):
        return None
    return next(iter((_kept_world_dir(root) / choice).glob("*.zip")), None)


def _keep_upload(root: Path, choice: str, source: Path) -> Path:
    """Move an uploaded world in with the unfinished server: the uploads' folder is cleared of old ones, and here it
    goes when the server is deleted. All of it or nothing: cut off halfway, the upload is still where it was."""
    folder = _kept_world_dir(root)
    rmtree(folder, ignore_errors=True)  # (another one chosen before, or half a copy)
    folder.mkdir(parents=True)
    there, part = folder / choice, folder / f"{choice}.part"
    try:
        os.rename(source.parent, there)
    except OSError:  # (the servers are on another drive)
        safearchive.ensure_space(folder, source.stat().st_size, ConfigError, "that world")
        try:
            shutil.copytree(source.parent, part)
            os.rename(part, there)
        except OSError:
            rmtree(part, ignore_errors=True)
            raise
        rmtree(source.parent, ignore_errors=True)
    return there / source.name


def _is_upload(spec: SetupSpec) -> bool:
    """Whether the world chosen is an uploaded one (else it's one of the person's own, which is only ever read)."""
    return spec.world_source.is_file() and spec.world_source.parent.name == spec.world


def _chosen_world(spec: SetupSpec) -> dict:
    """The world to bring in, as it's noted. ``folder``: the one it was put in, in the server's (_world_in_its_place), and
    ``own``: which of the modpack's files for it it has itself (None: that modpack isn't in yet). ``level``: the checksum of
    its level.dat, as it was brought in, and ``came``: what else came with it (_beside_the_world)."""
    from . import world
    source, upload = spec.world_source, _is_upload(spec)
    try:
        info = world.inspect_zip(source) if upload else world.level_info((source / "level.dat").read_bytes())
    except (OSError, world.WorldError):
        info = {}  # (said when it's brought in)
    return {"world": spec.world, "name": source.stem if upload else info.get("name") or source.name,
            "version": info.get("version"), "mods": info.get("mods") or [], "older_ok": spec.world_older_ok, "folder": "", "own": None, "level": "", "came": []}


def _choices(spec: SetupSpec, chosen_world: dict | None) -> dict:
    """Kept until setup is done, for trying again (#613): the modpack (its download may be what failed), the world
    to bring in, and the person's own name for the whitelist."""
    return {"world": chosen_world, "modpack": spec.modpack_version, "modpack_name": spec.modpack_name,
            "modpack_exclude": spec.modpack_exclude, "owner_name": spec.owner_name}


def _note(root: Path, server_dir: Path, spec: SetupSpec) -> None:
    """Note what this try is asked for, before anything is made of it: a try that can't be noted stops here."""
    before, source = noted(root).get("world"), spec.world_source
    if source is None:  # (none, or the one of the try before, which is in the server already)
        chosen_world = before and {**before, "older_ok": before["older_ok"] or spec.world_older_ok, "own": None}
    elif source == kept_world(root):
        # (still to be brought in: what's in the folder the try before had for it may be the modpack's own world)
        chosen_world = {**before, "older_ok": before["older_ok"] or spec.world_older_ok, "folder": "", "own": None}
    else:
        chosen_world = _chosen_world(spec)
    if before and chosen_world["world"] != before["world"]:
        forget_world(root, server_dir)
    _write_note(root, {**_choices(spec, chosen_world), "by_hand": noted(root).get("by_hand", {})})
    if source is not None and source != kept_world(root) and _is_upload(spec):
        # (after the note: when it can't be moved, the next try still knows a world was chosen)
        spec.world_source = _keep_upload(root, spec.world, source)


# The world a try brought in stays the person's, whatever the next try does: it's set aside before a modpack's files go
# in (they'd be written over it) and then goes where the server's settings say by then.
_SIDES = ("_nether", "_the_end", "")  # (a Paper server's Nether and End; the world last: once that's set aside, all of it is)


def _aside(root: Path) -> Path:
    return _kept_world_dir(root) / "brought-in" / "world"


def brought_in(root: Path, server_dir: Path) -> Path | None:
    """The world chosen for a setup that hasn't finished, when a try before brought it in."""
    chosen = noted(root).get("world")
    if not chosen:
        return None
    places = [_aside(root), *([server_dir / chosen["folder"]] if chosen["folder"] else [])]
    return next((p for p in places if (p / "level.dat").is_file()), None)


def _sides(there: Path) -> list[Path]:
    """The folders of the world at ``there`` that exist."""
    return [f for side in _SIDES if (f := there.with_name(there.name + side)).is_dir() and not safearchive.is_link(f)]


def _move_world(there: Path, to: Path, back: Path | None = None) -> None:
    """``back`` (the server's root): from where it was set aside, the world itself first. Cut off halfway, either way, the
    world is in the server and what's still set aside is the rest of it (world_back)."""
    from . import world
    to.parent.mkdir(parents=True, exist_ok=True)
    for folder in _sides(there)[::-1 if back else 1]:
        dest = to.with_name(to.name + folder.name[len(there.name):])
        world.put(folder, dest, _beside(back, dest) if back else None)


def _beside(root: Path, level: Path) -> Callable[[Path, Path], None]:
    """A world is about to come to ``level`` (world.put), and has a file (``its``) by the name of one that's there: the
    modpack's gives way, the person's goes in under another name (noted, as in _make_room, #693). So does a folder of
    theirs, with all of theirs in it, where the world has a file."""
    from . import ownfiles
    names: dict[Path, Path] = {}  # (what's in the way in the world -> the name for theirs)

    def clash(there: Path, its: Path) -> None:
        path = f"{level.name}/{there.relative_to(level).as_posix()}"
        top = next((p for p in its.parents if p.is_file()), its)
        inside = its.relative_to(top)
        same = (its, *(p / inside for p in top.parent.glob(glob.escape(top.name) + ".old*")))
        if _still_the_packs(there, level, *_so_far(root).of(path)) or any(p.is_file() and filecmp.cmp(there, p, shallow=False) for p in same):
            return
        if top not in names:
            names[top], note = ownfiles.free_beside(top), noted(root)
            path = "/".join(path.split("/")[:path.count("/") + 1 - len(inside.parts)])
            _write_note(root, {**note, "kept_files": {**note.get("kept_files", {}), path: path + names[top].name[len(top.name):]}})
        (kept := names[top] / inside).parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(there, kept)
    return clash


def bring_in(server_dir: Path, spec: SetupSpec) -> None:
    """The world chosen, when it isn't in the server yet (_world_in_its_place)."""
    from . import world
    level = world.level_dir(server_dir)
    world.install(spec.world_source, level, _beside(spec.unfinished, level) if spec.unfinished else None)
    _say_kept(server_dir, spec, [])


def _remove_world(there: Path) -> None:
    if there in (folders := _sides(there)):
        (there / "level.dat").unlink(missing_ok=True)  # (first: what's left of it when this is cut off is no world)
    for folder in folders:
        rmtree(folder)


def _clear_away(root: Path, server_dir: Path) -> None:
    """What a try that was ended while it brought the world in left beside it (world.install, world.put): half a copy of it,
    and the modpack's files for the world, which are in the world too. Never a folder with a whole world of its own.
    And a modpack's file that it was writing."""
    rmtree(_half_written(root), ignore_errors=True)
    for p in server_dir.glob(".*"):
        if p.name.endswith(".importing") or p.name.endswith(".replaced") and not (p / "level.dat").exists():
            if p.is_dir() and not safearchive.is_link(p):
                rmtree(p, ignore_errors=True)


def _put_by(level: Path, root: Path, back: bool = False) -> Path:
    """A world that setup didn't bring makes way: it's kept beside its place, under another name (noted: its folder's name ->
    where it goes ``back`` to, see _by_hand_back)."""
    n, kept = 2, level.with_name(level.name + "-old")
    while _sides(kept) or kept.exists():
        n, kept = n + 1, level.with_name(f"{level.name}-old{n}")
    note = noted(root)
    _write_note(root, {**note, "by_hand": {**note.get("by_hand", {}), kept.name: level.name if back else ""}})
    for folder in _sides(level):
        os.rename(folder, kept.with_name(kept.name + folder.name[len(level.name):]))
    return kept


def _by_hand_away(root: Path, server_dir: Path) -> None:
    """A modpack is about to go in, and the chosen world is set aside. Any other world makes way too (#670): whether the
    modpack brings one, and where, is only known once all of it is in."""
    worlds, same = {p.parent.name for p in server_dir.glob("*/level.dat")} - noted(root)["by_hand"].keys(), _Listed(root).same
    sides = {same(n + side) for n in worlds for side in _SIDES if side}
    for name in sorted(n for n in worlds if same(n) not in sides):
        if safearchive.plain_name(name) and not safearchive.is_link(server_dir / name):
            _put_by(server_dir / name, root, back=True)


def _by_hand_back(root: Path, server_dir: Path, taken: str = "") -> list[str]:
    """...and goes back, with what the modpack brought for any world, unless there's one now, or one is about to come
    (``taken``: its folder). The folders of the worlds that stay under another name."""
    for name, was in noted(root).get("by_hand", {}).items():
        kept, to = server_dir / name, server_dir / was
        if was and was.lower() != taken.lower() and not ((kept / "level.dat").is_file() and _of_the_world(server_dir, to)):
            _move_world(kept, to, back=root)
            note = noted(root)
            _write_note(root, {**note, "by_hand": {k: v for k, v in note["by_hand"].items() if k != name}})
    return [name for name in noted(root).get("by_hand", {}) if (server_dir / name).is_dir()]


def _say_kept(server_dir: Path, spec: SetupSpec, names: list[str]) -> None:
    for name in names:
        if name not in spec.kept_worlds:
            spec.kept_worlds.append(name)
            log.info("there was a world in the server's folder already: it's kept as %s", name)
    files = sorted(f for f in noted(spec.unfinished).get("kept_files", {}).values() if (server_dir / f).exists()) if spec.unfinished else []
    if files and (said := ", ".join(files[:5]) + (", …" if len(files) > 5 else "")) != spec.kept_files:
        spec.kept_files = said
        log.info("there were files in the server's folder that the modpack or the world has too: they're kept as %s", ", ".join(files[:50]))


def _make_way(level: Path, root: Path) -> None:
    """The chosen world is about to come to ``level``. A modpack's own world gives way to it, and leaves what it brings
    for any world. A world setup doesn't know (the first try's test start made it, or it was put there by hand) is
    kept, under another name."""
    from . import world
    files = _packs_files(root)
    theirs = [p[len(level.name) + 1:] for p in files if files.same(p).startswith(files.same(level.name) + "/")]
    if _still_the_packs(level / "level.dat", level, *files.of(f"{level.name}/level.dat")):
        for folder in _sides(level):
            (folder / "level.dat").unlink(missing_ok=True) if folder == level else rmtree(folder)
        return
    known = {files.same(p.split("/")[0]) for p in theirs}
    if not any(world.of_a_world(p.name) and (folder != level or files.same(p.name) not in known) for folder in _sides(level) for p in folder.iterdir()):
        return
    kept = _put_by(level, root)
    for p in theirs:
        if not world.of_a_world(p.split("/")[0]) and (kept / p).is_file():
            (level / p).parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(kept / p, level / p)


def world_back(root: Path, server_dir: Path, spec: SetupSpec | None = None) -> None:
    """A try stopped while the world was set aside: it goes back to where it was, without what that try's modpack was
    putting there. Or while it was being moved: the rest of it goes to where the world is. A world that was put there by
    hand goes back too; when it can't, it's said (``spec``: that try's)."""
    place = brought_in(root, server_dir)
    if place == _aside(root):
        packs_files_out(root, server_dir)
        place = server_dir / (noted(root)["world"]["folder"] or "world")
        _make_way(place, root)  # (what's still there then may be the person's: it goes in with the world, world.put)
    if place:
        _move_world(_aside(root), place, back=root)
    kept = _by_hand_back(root, server_dir)
    if spec is not None:
        _say_kept(server_dir, spec, kept)


def forget_world(root: Path, server_dir: Path) -> None:
    """Another world (or a new one) was chosen for the next try: the one before goes, wherever setup put it. One that
    setup didn't put there is kept, under another name (#670), and so are those that made way for the one before."""
    from . import world
    from .http import sha1_file
    if brought_in(root, server_dir) == _aside(root):
        world_back(root, server_dir)  # (a try was cut off while it was set aside: what it is, is seen in its place)
    if there := brought_in(root, server_dir):
        chosen = noted(root)["world"]
        # ("": not known, so it may be the person's; and what they put in it since goes along with it, #687)
        if chosen["level"] != sha1_file(there / "level.dat") or set(_beside_the_world(there)) - set(chosen["came"]):
            _put_by(there, root)
        else:
            _remove_world(there)
            log.info("removed the world %s from the first try: another was chosen on the setup page", there.name)
    if data := noted(root):
        _write_note(root, {**data, "world": None, "by_hand": dict.fromkeys(data["by_hand"], "")})
    rmtree(_kept_world_dir(root), ignore_errors=True)
    with contextlib.suppress(world.WorldError):  # (a name it can't have is said when the next one is brought in)
        _make_way(world.level_dir(server_dir), root)


def let_go(root: Path, server_dir: Path) -> None:
    """The unfinished server is taken off the list and its files stay: not the uploaded world's copy, which only setup
    knew of (what was chosen from the person's own folders was only ever read)."""
    try:
        world_back(root, server_dir)
    except (OSError, ValueError) as e:
        log.warning("couldn't put the world back in the server's folder, so it stays in %s: %s", _aside(root), e)
        return
    rmtree(_kept_world_dir(root), ignore_errors=True)
    rmtree(_half_written(root), ignore_errors=True)


# What a modpack puts in the server's folder is listed as it goes in, a line for each step: a try that's cut off, or runs into
# a full disk, leaves no other record of it.
def _packs_list(root: Path) -> Path:
    return pending_path(root).with_name("setup-pack")


def _half_written(root: Path) -> Path:
    """Where a modpack's new file is until all of it is there: beside the server's folder (its path there isn't longer than the
    one it gets: Windows can refuse a long one). It goes when setup is done, or tried again."""
    return root / ".pack"


def put_packs_file(root: Path, server_dir: Path, parts: tuple[str, ...], put):
    """``put(folder)`` writes one of a modpack's files into the server's folder (packupdate.put_file; its answer comes back).
    Until setup is done, it's listed (_packs_files). It goes to its place whole, when its checksum is in the list: a file
    that's there without one may be the person's."""
    if not is_pending(root):
        return put(server_dir)
    from .http import sha1_file
    path, target, away = "/".join(parts), server_dir.joinpath(*parts), _half_written(root)

    def note(*what: str) -> None:  # (a new line first: one that was cut off doesn't spoil the next)
        with open(_packs_list(root), "ab", buffering=0) as f:
            known = _GOING_IN.pop(root, None)
            size = f.tell()
            f.write(b"".join(b"\n" + json.dumps([path, x]).encode() for x in what))
            if known and known[0] == size:
                for x in what:
                    known[1].add(path, x)
                _GOING_IN[root] = f.tell(), known[1]
    above = [server_dir.joinpath(*parts[:n]) for n in range(1, len(parts))]
    refused = safearchive.is_link(target) or target.is_dir() or any(safearchive.is_link(p) or p.exists() and not p.is_dir() for p in above)
    if refused or server_dir.stat().st_dev != root.stat().st_dev:  # (``put`` says why; or it can't be moved: another drive)
        if not refused:
            _make_room(root, server_dir, path, "")
        note("over")
        return put(server_dir)
    away.mkdir(exist_ok=True)
    try:
        done = put(away)
        whole = away.joinpath(*parts)
        sha1 = done if isinstance(done, str) else sha1_file(whole)
        if _make_room(root, server_dir, path, sha1):
            note("new", sha1)
            target.parent.mkdir(parents=True, exist_ok=True)
            private.replace(whole, target)
        else:
            note("over")
    except BaseException:
        rmtree(away, ignore_errors=True)
        raise
    return done


def _make_room(root: Path, server_dir: Path, path: str, sha1: str) -> bool:
    """One of a modpack's files is about to go to its place. What the person put there by hand, after the try before or while
    this one was going on, makes way (#687): a world as a whole (as in _by_hand_away), another file under another name beside
    it (noted, and said when setup is done). False: it's the same file, and stays theirs."""
    from . import backup, ownfiles, world
    from .http import sha1_file
    target, (top, _, inside) = server_dir / path, path.partition("/")
    names = (top[:len(top) - len(side)] for side in _SIDES if top.lower().endswith(side)) if inside else ()
    level = next((server_dir / n for n in names if n and (server_dir / n / "level.dat").is_file()), None)
    if not (level or os.path.lexists(target)):
        return True
    files = _so_far(root)
    if level and not _still_the_packs(level / "level.dat", level, *files.of(f"{level.name}/level.dat")):
        kept, whole = _put_by(level, root, back=True), True
        sides = {files.same(level.name + side): kept.with_name(kept.name + side) for side in _SIDES}
        for p, x in files.items():  # (what the modpack has there already is the modpack's)
            of, _, rest = p.partition("/")
            if (there := sides.get(files.same(of))) is None:
                continue
            if _still_the_packs(there / rest, there, *x):
                (server_dir / p).parent.mkdir(parents=True, exist_ok=True)
                private.replace(there / rest, server_dir / p)
            else:
                whole = whole and not world.of_a_world(rest.split("/")[0])
        if not whole and not noted(root).get("world"):  # (copied over the modpack's world, which this server would get)
            raise ConfigError("A world was copied into the server's folder while the modpack's was going in. "
                              "Yours is kept; press Create my server to try again.")
    if not os.path.lexists(target) or files.same(path) == "eula.txt" or _still_the_packs(target, server_dir, *files.of(path)):
        return True
    if (here := sha1_file(target)) == sha1:
        return False
    is_mod = files.same(top) == "mods" and files.same(path).endswith(".jar")
    names = glob.escape(target.stem if is_mod else target.name) + ("*" + target.suffix + backup.OFF if is_mod else ".old*")
    if any(p.is_file() and sha1_file(p) == here for p in target.parent.glob(names)):
        return True  # (kept already, at a try before)
    kept = backup.free_name(target) if is_mod else ownfiles.free_beside(target)
    note = noted(root)
    _write_note(root, {**note, "kept_files": {**note.get("kept_files", {}), path: kept.relative_to(server_dir).as_posix()}})
    rename(target, kept, wait=5)
    return True


def _files_back(root: Path, server_dir: Path) -> None:
    """The modpack's files are out again: the ones that made way for them (_make_room) get their own names back."""
    note = noted(root)
    if not note.get("kept_files"):
        return
    for path, kept in note["kept_files"].items():
        target, there = server_dir / path, server_dir / kept
        if there.exists() and not os.path.lexists(target) and not any(safearchive.is_link(p) for p in (there, *there.parents)[:kept.count("/") + 1]):
            private.replace(there, target)
    _write_note(root, {**note, "kept_files": {}})


class _Listed(dict[str, tuple[bool, str]]):
    """What the last try's modpack put in, or was putting in when it was cut off: path -> whether nothing else was there, and
    its checksum ("": it's written over something, or not moved there whole). A file is in it once, by the first of its names:
    where "A.toml" and "a.toml" are one file (Windows' disks and most of macOS'), a modpack can have it by both (#687)."""

    def __init__(self, root: Path) -> None:
        super().__init__()
        here = pending_path(root).parent
        self.same: Callable[[str], str] = str.lower if here.with_name(here.name.upper()).exists() else str
        self._names: dict[str, str] = {}   # (``same`` of a path -> the path it's in here by)

    def of(self, path: str) -> tuple[bool, str]:
        return self.get(self._names.get(self.same(path), path), (False, ""))

    def add(self, path: str, what: object) -> None:
        path = self._names.setdefault(self.same(path), path)
        if what in ("new", "over"):
            self[path] = (what == "new", "")
        elif path in self and isinstance(what, str) and re.fullmatch(r"[0-9a-f]{40}", what):
            self[path] = (self[path][0], what)


def _packs_files(root: Path) -> _Listed:
    """The list, as it's on the disk."""
    out = _Listed(root)
    try:
        lines = private.read_bytes(_packs_list(root)).split(b"\n")
    except OSError:
        return out
    for line in lines:
        try:
            path, what = json.loads(line)
        except (ValueError, TypeError, RecursionError):  # (cut off, or damaged)
            continue
        if _a_path(path):
            out.add(path, what)
    return out


_GOING_IN: dict[Path, tuple[int, _Listed]] = {}   # (a server's folder -> how long its list is, and what's in it)


def _so_far(root: Path) -> _Listed:
    """_packs_files while they go in, when it's asked for one after the other: read once, and put_packs_file keeps up with it."""
    size = path.stat().st_size if (path := _packs_list(root)).exists() else 0
    if _GOING_IN.get(root, (-1,))[0] != size:
        _GOING_IN[root] = size, _packs_files(root)
    return _GOING_IN[root][1]


def _still_the_packs(path: Path, below: Path, new: bool, sha1: str) -> bool:
    """Whether a file is as the modpack put it there, where there was none before."""
    from .http import sha1_file
    upto = len(path.parts) - len(below.parts) + 1  # (the file, and its folders up to ``below``)
    if not new or not sha1 or any(safearchive.is_link(p) for p in (path, *path.parents)[:upto]) or not path.is_file():
        return False
    return sha1_file(path) == sha1


def _of_the_world(server_dir: Path, there: Path) -> list[str]:
    """The files of the world at ``there``, without what a modpack can bring for any world, as paths in the server's folder."""
    from . import world
    out = []
    for top in _sides(there):
        for folder, dirs, files in os.walk(top):
            here = Path(folder)
            its = [n for n in dirs + files if here != top or world.of_a_world(n)]
            dirs[:] = [d for d in dirs if d in its and not safearchive.is_link(here / d)]
            out += [(here / n).relative_to(server_dir).as_posix() for n in its if n not in dirs]
    return out


def _same_folder(a: Path, b: Path) -> bool:
    """...also by a name in other capitals, on a disk where that's the same one."""
    try:
        return a == b or str(a).lower() == str(b).lower() and os.path.samefile(a, b)
    except OSError:  # (one isn't there)
        return False


def _take_out(files: list[Path], below: Path) -> None:
    """Delete files, and the folders that are empty then."""
    for path in sorted(files, key=lambda p: p.name != "level.dat"):  # (first: what's left when this is cut off is no world)
        private.unlink(path)
        for folder in path.parents:
            try:
                if folder == below:
                    break
                folder.rmdir()
            except OSError:  # (there's something in it)
                break


@functools.lru_cache(maxsize=1024)
def _sum_then(path: Path, size: int, mtime_ns: int) -> str:
    from .http import sha1_file
    return sha1_file(path)


def packs_own(root: Path, folder: Path) -> set[str]:
    """The files in ``folder`` (the server's mods) that go when the last try's modpack isn't chosen any more (packs_files_out),
    for the setup page. It asks each time it's opened, so a file is only read again once it has changed."""
    out, files = set(), _packs_files(root)
    theirs = {files.same(p) for p in noted(root).get("kept_files", {})}  # (one of theirs by that name comes back then)
    with contextlib.suppress(OSError):
        for file in folder.iterdir() if files else ():
            new, sha1 = files.of(path := f"{folder.name}/{file.name}")
            if new and sha1 and files.same(path) not in theirs:
                with contextlib.suppress(OSError):
                    there = file.stat()
                    if _sum_then(file, there.st_size, there.st_mtime_ns) == sha1:
                        out.add(file.name)
    return out


def packs_files_out(root: Path, server_dir: Path) -> None:
    """The next try starts without what the last one's modpack put in the server's folder (#653, #671). Only files that are
    still as it put them there go, and its own world only when all of it is: else the person may have put theirs over it.
    What a version before this list put there stays."""
    from . import world
    _GOING_IN.pop(root, None)
    if not (files := _packs_files(root)):
        _files_back(root, server_dir)
        return
    chosen, mine = noted(root).get("world") or {}, brought_in(root, server_dir)
    level = read_properties(server_dir / "server.properties").get("level-name") or "world"
    tops = {p.split("/")[0] for p in files}
    names, others = {level, *(p.split("/")[0] for p in files if p.count("/") == 1 and p.endswith("/level.dat"))}, set(files)
    for name in names - {n + side for n in names for side in _SIDES if side}:
        there = server_dir / name
        tops_here = {t: side for t in tops for side in _SIDES if _same_folder(server_dir / t, server_dir / (name + side))}
        theirs = {p: x for p, x in files.items() if p.split("/")[0] in tops_here}
        if theirs and mine and chosen["own"] is not None and _same_folder(there, server_dir / chosen["folder"]):
            # The person's own (set aside, it may have the modpack's files in it already): it stays, without them.
            extras = {p.split("/", 1)[1]: x for p, x in theirs.items() if not tops_here[p.split("/")[0]]}
            _take_out([mine / p for p, x in extras.items() if not world.of_a_world(p.split("/")[0])
                       and p not in chosen["own"] and _still_the_packs(mine / p, mine, *x)], mine)
        others -= theirs.keys()
        if not theirs or mine and _same_folder(there, mine):
            continue
        same = {p for p, x in theirs.items() if _still_the_packs(server_dir / p, server_dir / p.split("/")[0], *x)}
        if {files.same(p) for p in _of_the_world(server_dir, there)} <= {files.same(p) for p in same}:
            _take_out([server_dir / p for p in same], server_dir)
    _take_out([server_dir / p for p in others if _still_the_packs(server_dir / p, server_dir / p.split("/")[0], *files[p])], server_dir)
    private.unlink(_packs_list(root))  # (last: cut off before, all of this is done again)
    _files_back(root, server_dir)


def _names_in(source: Path) -> dict[str, int] | None:
    """The files of the person's world in a .zip, and how big each is; None when it can't be read (said when it's brought in)."""
    from . import world
    try:
        with zipfile.ZipFile(source) as z:
            names = {n.replace("\\", "/"): z.getinfo(n).file_size for n in z.namelist()}
        prefix = world._world_prefix(list(names))
    except (OSError, ValueError, zipfile.BadZipFile):
        return None
    return {n[len(prefix):]: size for n, size in names.items() if n.startswith(prefix)}


def _its_own(source: Path, paths: list[str]) -> list[str]:
    """Which of these files, that a modpack brings for any world, the person's world (a folder or a .zip) has itself."""
    if source.is_dir():
        return [p for p in paths if os.path.lexists(source / p)]
    if (names := _names_in(source)) is None:
        return paths
    have = {n.casefold() for n in names}
    return [p for p in paths if p.casefold() in have]


def _beside_the_world(source: Path) -> list[str]:
    """What lies in a world (a folder or a .zip) that isn't of the world itself: each data pack, and any other file, with how
    big it is (one of the same name may be another one)."""
    from . import world
    names = {(p := Path(folder) / n).relative_to(source).as_posix(): p.lstat().st_size for folder, _, files in os.walk(source) for n in files} \
        if source.is_dir() else _names_in(source) or {}
    out: dict[str, int] = {}
    for n, size in names.items():
        if n and not n.endswith("/") and not world.of_a_world(n.split("/")[0]):
            top = "/".join(n.split("/")[:2]).casefold()
            out[top] = out.get(top, 0) + size
    return sorted(f"{top}:{size}" for top, size in out.items())


def _level_sum(source: Path) -> str:
    """The checksum of the level.dat of the person's world (a folder or a .zip); "" (not known) when it can't be read:
    what's wrong with it is said when it's brought in."""
    from . import world
    from .http import sha1_file
    try:
        if source.is_dir():
            return sha1_file(source / "level.dat")
        with zipfile.ZipFile(source) as z:
            names = {n.replace("\\", "/"): n for n in z.namelist()}
            level = z.getinfo(names[world._world_prefix(list(names)) + "level.dat"])
            return hashlib.sha1(z.read(level)).hexdigest() if level.file_size <= 16 << 20 else ""
    except Exception:  # (damaged: each way of packing has an error of its own for that)
        return ""


def _world_in_its_place(server_dir: Path, spec: SetupSpec) -> None:
    """After the modpack: the server's settings now say which folder its world is in. The chosen one goes there, or
    (spec.world_source) is about to be brought in there."""
    from . import world
    root = spec.unfinished
    if root is None or not (chosen := noted(root).get("world")):
        return
    level, there = world.level_dir(server_dir), _aside(root)
    if not (there / "level.dat").is_file():
        there = None
        if spec.world_source is None:  # (never a new world instead)
            raise ConfigError("the uploaded world isn't here any more; upload it again")
    _make_way(level, root)
    files = _packs_files(root)
    packs = [p[len(level.name) + 1:] for p in files if files.same(p).startswith(files.same(level.name) + "/")]
    own = _its_own(there or spec.world_source, [p for p in packs if not world.of_a_world(p.split("/")[0])])
    came = {} if there else {"level": _level_sum(spec.world_source), "came": _beside_the_world(spec.world_source)}
    _write_note(root, {**noted(root), "world": {**chosen, "folder": level.name, "own": own, **came}})
    if there:
        spec.world_source = None
        _move_world(there, level, back=root)


# A modpack's own server.properties counts over what was chosen (#632). The settings are noted before the modpack goes in
# (configure), and the modpack's as they do (note_packs_settings): the next try, and its form, start without the
# modpack's, and what was replaced can be said.
def settings_as_chosen(cfg: configmod.Config) -> dict[str, str]:
    """The server's settings; while its setup isn't done, as they were before a modpack's went in."""
    props = read_properties(cfg.server.dir / "server.properties")
    return {k: v for k, v in {**props, **_without_the_packs(cfg.root, props)}.items() if v is not None}


def _without_the_packs(root: Path, now: dict[str, str]) -> dict[str, str | None]:
    """What makes the settings those from before the modpack of a try that failed (None: it wasn't there). What was changed
    by hand since stays."""
    note = noted(root)
    before, packs = note.get("settings"), note.get("pack_settings")
    if not before or not packs:
        return {}
    gone = {k: v for k, v in before.items() if k not in now}
    return gone | {k: before.get(k) for k, v in now.items() if v != before.get(k) and any(k in p and _same(k, v, p[k]) for p in packs)}


def _settings_back(root: Path, server_dir: Path) -> None:
    """The next try starts from what was chosen: the modpack of the try before may be another, or none, by now."""
    path = server_dir / "server.properties"
    if changes := _without_the_packs(root, read_properties(path)):
        with _saving_choices():
            write_properties(path, changes)


def note_packs_settings(root: Path, theirs: dict[str, str]) -> None:
    """A modpack's server.properties is about to go in (packupdate.put_file): until setup is done, it's known what came from it."""
    note = noted(root)
    if note.get("settings"):
        _write_note(root, {**note, "pack_settings": [*note["pack_settings"], {k: v for k, v in theirs.items() if not servers_own(k)}]})


def _plain(key: str, value: str) -> str:
    """A setting's value as Minecraft reads it: packs for older versions write some in other ways (difficulty=2)."""
    if key == "motd":
        return server_name({"motd": value})
    kind = serverprops.BY_KEY[key].kind if key in serverprops.BY_KEY else ""
    if kind == "text":
        return value.strip()
    value = value.strip().lower().removeprefix("minecraft:")
    if kind == "bool":
        return "true" if value == "true" else "false"
    if names := {"difficulty": DIFFICULTIES, "gamemode": GAMEMODES}.get(key):
        return names[int(value)] if value in ("0", "1", "2", "3") else value
    if key == "level-type":
        return {"default": "normal", "largebiomes": "large_biomes"}.get(value, value)
    return str(int(value)) if re.fullmatch(r"-?\d{1,10}", value) else value


def _same(key: str, a: str, b: str) -> bool:
    return _plain(key, a) == _plain(key, b)


def _shown(key: str, value: str) -> str:
    """One line of plain text, whatever a modpack wrote there."""
    return server_name({"motd": _NOT_TEXT.sub("", _plain(key, value))})[:100]


# A modpack's server-ip that this computer doesn't have: its maker's own, say (#820).
NOT_OUR_ADDRESS = "server-ip: the modpack has an address that this computer doesn't have, so it's left out."


def other_settings(now: dict[str, str], before: dict[str, str]) -> list[str]:
    """The settings from a modpack (``now``) that no page has and that aren't as usual, nor as they were: Minecraft's own, and
    any a mod reads there (#731). Not what a server keeps as its own: that never comes from a modpack. Nor the data packs of
    a new world: the loader writes the names of all the mods' own there."""
    return [k for k, v in now.items() if k not in SETTINGS and k not in WORLDS_PACKS and not servers_own(k) and v.strip()
            and not _same(k, v, before.get(k, OTHERS.get(k, "")))
            and (k != "query.port" or _same("enable-query", now.get("enable-query", ""), "true"))][:MOST_OTHERS]  # (off: it does nothing)


def _packs_settings(server_dir: Path, spec: SetupSpec) -> None:
    """Say what a modpack's own server.properties replaced of what the setup page had, chosen or usual: in Activity, and for
    the page once setup is done. What it says nothing about stays as it was; so does the port, when the modpack's is
    taken here."""
    from . import packupdate
    path, chosen = server_dir / "server.properties", spec.settings_before
    now, replaced = read_properties(path), []
    back: dict[str, str | None] = {k: v for k, v in chosen.items() if k not in now}
    for key, usual in SETTINGS.items():
        mine = chosen.get(key, usual)
        if key in OPEN_BY_DEFAULT or key not in now or _same(key, mine, now[key]):
            continue  # (the whitelist stays as chosen: whitelist_as_chosen)
        if key == "motd" and mine.lower() == now[key].lower() == usual.lower():
            continue  # (Minecraft's own usual name: "A Minecraft Server")
        used_by = ""
        if key == "server-port":
            port = prop_number(now, key, 0)
            used_by = spec.port_used_by(port) if spec.port_used_by and 0 < port < 65536 else ""
            if used_by or not 0 < port < 65536:
                back[key] = mine
            if not 0 < port < 65536:
                continue
        replaced.append({"key": key, "used_by": used_by, "chosen": _shown(key, mine), "now": _shown(key, now[key])})
    away = foreign_address(now.get("server-ip", ""))
    if away:  # (the server couldn't start on it, and the Setup page has no field for it, #820)
        back["server-ip"] = chosen.get("server-ip")
    for key in other_settings(now, chosen):  # (named; with its value when that's a number, a switch or an address: a mod's may be secret)
        plain = key == "server-ip" or OTHERS.get(key, "") not in ("", "{}")
        replaced.append({"key": key, "used_by": "another computer" if away and key == "server-ip" else "", "chosen": "", "now": _shown(key, now[key]) if plain else ""})
    if back:
        write_properties(path, back)
    packupdate.note_settings(spec.unfinished, replaced)
    if replaced:
        log.info("the modpack has its own server settings; you can change them on the server's Settings page")
    for x in replaced:
        log.info("%s", _said(**x))


def _said(key: str, chosen: str, now: str, used_by: str) -> str:
    """What became of a setting, for Activity, which everyone invited can read (the page says more: app-setup.js)."""
    p = serverprops.BY_KEY.get(key)
    label = p.label if p else BASICS.get(key, key)

    def shown(value: str) -> str:
        if p and p.kind == "bool":
            return "On" if value == "true" else "Off"
        return value.replace("_", " ").capitalize() if key in ("difficulty", "gamemode", "level-type") else value
    if used_by and key == "server-ip":
        return NOT_OUR_ADDRESS
    if used_by:  # (not by whom: that may be a server the reader wasn't invited to)
        return f"Port: the modpack wants {now}, which is already used here, so yours stays: {chosen}."
    if key in NOT_IN_ACTIVITY or key not in SETTINGS:
        return f"{label}: the modpack has its own."
    if not now:
        return f"{label}: the setup page had {shown(chosen)}, the modpack leaves it empty."
    if not chosen:
        return f"{label}: it was empty on the setup page, the modpack sets {shown(now)}."
    return f"{label}: the setup page had {shown(chosen)}, the modpack sets {shown(now)}."


def as_chosen(cfg: configmod.Config) -> dict:
    """What a first try of the setup wrote down (configure), as the setup page's form has it, for the form to
    start from when it's opened again (#613). {} when nothing was sent yet."""
    from . import packupdate
    server_dir = cfg.server.dir
    props, note = settings_as_chosen(cfg), noted(cfg.root)
    if "server-port" not in props and not note:
        return {}
    out: dict = {"tried": True, "properties": {}}
    for key, name, lo, hi in (("port", "server-port", 1024, 65535), ("max_players", "max-players", 1, 1000)):
        if lo <= (value := prop_number(props, name, 0)) <= hi:
            out[key] = value
    for key, allowed in (("difficulty", DIFFICULTIES), ("gamemode", GAMEMODES)):
        if props.get(key) in allowed:
            out[key] = props[key]
    for key in serverprops.BY_KEY:
        if key in props:
            try:
                out["properties"].update(serverprops.validate({key: props[key]}))
            except ConfigError:
                pass  # (a modpack's own value that the form can't have: it stays in the file)
    # The modpack's own (its mods for players, the builds it holds mods at) come with it again.
    pack = packupdate.load_state(cfg.root) if cfg.modpack is not None else {"mods": {}, "friends": {}}
    held = {**pack["mods"], **pack["friends"]}
    try:
        eula = "eula=true" in (server_dir / "eula.txt").read_text(encoding="utf-8", errors="replace").replace(" ", "").lower().splitlines()
    except OSError:
        eula = False
    out.update(
        accept_eula=eula, friends=cfg.client.enabled, aikar_flags=cfg.server.aikar_flags,
        follow_newest=cfg.server.minecraft != "latest" and cfg.updates.strategy != "mods-only",
        client_mods=[{"slug": m, "channel": cfg.client.channels.get(m)} for m in cfg.client.mods if f"modrinth:{m}" not in pack["friends"]],
        pins={k: {"version": p.version, "minecraft": p.minecraft} for k, p in cfg.pins.items() if held.get(k) != p.version},
        # (downloaded by hand and loaded: they needn't be again)
        manual=sorted(p.name for p in cfg.manual_dir.glob("*.jar")) if cfg.manual_dir and cfg.manual_dir.is_dir() else [],
        world={k: v for k, v in note["world"].items() if k not in ("folder", "own", "level", "came")} if note.get("world") else None)
    return out


@functools.lru_cache(maxsize=1)  # it doesn't change, and on macOS finding out runs a program
@functools.lru_cache(maxsize=1)  # (it doesn't change; on macOS reading it runs a program, and pages ask every few seconds)
def total_ram_gb() -> float | None:
    try:
        if os.name == "nt":
            import ctypes

            class MemoryStatus(ctypes.Structure):
                _fields_ = [("dwLength", ctypes.c_ulong), ("dwMemoryLoad", ctypes.c_ulong),
                            ("ullTotalPhys", ctypes.c_ulonglong), ("ullAvailPhys", ctypes.c_ulonglong),
                            ("ullTotalPageFile", ctypes.c_ulonglong), ("ullAvailPageFile", ctypes.c_ulonglong),
                            ("ullTotalVirtual", ctypes.c_ulonglong), ("ullAvailVirtual", ctypes.c_ulonglong),
                            ("ullAvailExtendedVirtual", ctypes.c_ulonglong)]
            status = MemoryStatus()
            status.dwLength = ctypes.sizeof(MemoryStatus)
            if ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(status)):
                return status.ullTotalPhys / 1024 ** 3
            return None
        if sys.platform == "darwin":
            import subprocess
            out = subprocess.run(["sysctl", "-n", "hw.memsize"], capture_output=True, text=True, errors="replace", timeout=5)
            return int(out.stdout.strip()) / 1024 ** 3
        return os.sysconf("SC_PAGE_SIZE") * os.sysconf("SC_PHYS_PAGES") / 1024 ** 3
    except (OSError, ValueError, AttributeError):
        return None


def suggested_memory_gb(total: float | None = None) -> int:
    """Half the computer's memory, between 2 and 8 GB (4 GB if unknown)."""
    total = total_ram_gb() if total is None else total
    if not total:
        return 4
    return int(max(2, min(8, total // 2)))


@dataclass
class SetupSpec:
    loader: str = "fabric"
    minecraft: str = "latest"
    follow_newest: bool = False    # a quick start put on an older Minecraft for its mods: it still moves up (#465)
    mods: list[str] = field(default_factory=list)            # Modrinth slugs, required
    optional_mods: list[str] = field(default_factory=list)   # Modrinth slugs, optional
    memory_gb: int = 4
    aikar_flags: bool = False
    motd: str = "A Minecraft server"
    max_players: int = 20
    difficulty: str = "normal"
    gamemode: str = "survival"
    port: int = 25565
    network_access: bool = False   # let other devices on the network open the control panel
    accept_eula: bool = False
    properties: dict[str, str] = field(default_factory=dict)  # advanced server.properties settings
    friends: bool = False          # make a download that sets up friends' Minecraft for this server
    port_chosen: bool = False      # the port was picked by the person (not just the default)
    modpack_version: str = ""      # a Modrinth modpack version (or curseforge:<file id>) to build the server from
    modpack_exclude: list[str] = field(default_factory=list)  # exact mods/*.jar paths manually removed from that pack
    modpack_name: str = ""         # what the page calls it (shown when the setup is opened again)
    local_mods: list[str] = field(default_factory=list)  # uploaded jars waiting in the hub's staging area
    client_mods: list[str] = field(default_factory=list)   # friends' Minecraft only: Modrinth slugs, or curseforge:<id>
    client_local: list[str] = field(default_factory=list)  # uploaded jars for friends, in the staging area
    manual_files: list[str] = field(default_factory=list)  # mods downloaded by hand from CurseForge, in the staging area
    mod_channels: dict = field(default_factory=dict)  # slug -> "beta"/"alpha": mods picked with only early builds (friends' too)
    datapacks: list[str] = field(default_factory=list)  # of the mods, ones installed as their datapack build
    pins: dict = field(default_factory=dict)  # mods held at one build (Change version): "source:id" -> Pin
    world: str = ""                # an existing world: an upload's staging id, or "save:<id>" (singleplayer)
    world_source: Path | None = None  # where that world is, found by the hub (never from the form)
    reach: str = ""                # how friends outside join: playit | forward | home (reach.py)
    whitelist_off_ok: bool = False  # the person was warned and still wants the whitelist off on a reachable server
    world_older_ok: bool = False    # the person was warned the imported world is from a newer Minecraft, and imports it anyway
    owner_name: str = ""           # the person's own Minecraft name, put on the whitelist so they aren't locked out
    reachable: bool = False        # it can be reached from the internet (decided by the hub, never from the form)
    unfinished: Path | None = None  # the server's folder, while its setup isn't done (configure; never from the form)
    settings_before: dict[str, str] = field(default_factory=dict)  # its settings before the modpack's own (configure; never from the form)
    kept_worlds: list[str] = field(default_factory=list)  # folders of worlds that made way for this try's (_say_kept; never from the form)
    kept_files: str = ""           # other files that made way for the modpack's: the first of their names now (_say_kept; never from the form)
    port_used_by: Callable[[int], str] | None = None  # whose a Minecraft port is here, "" for nobody's (web.py; never from the form)

    @classmethod
    def from_dict(cls, d: dict) -> SetupSpec:
        """Build and validate a spec from untrusted input (the web form)."""
        def slugs(key: str) -> list[str]:
            items = d.get(key) or []
            if not isinstance(items, list):
                raise ConfigError(f"{key} must be a list")
            out = []
            for item in items:
                item = str(item).strip()
                if not re.fullmatch(r"[A-Za-z0-9_.-]{1,100}|curseforge:\d{1,10}", item):
                    raise ConfigError(f"{item!r} is not a valid mod id")
                if item not in out:
                    out.append(item)
            return out

        def texts(key: str) -> list[str]:  # (a list of names; anything else sent: none)
            value = d.get(key)
            return [x for x in value if isinstance(x, str)] if isinstance(value, list) else []

        def pack_paths(key: str) -> list[str]:
            items = d.get(key) or []
            if not isinstance(items, list) or len(items) > 5000:
                raise ConfigError(f"{key} must be a list of mod files")
            out = []
            for value in items:
                path = str(value)
                parts = path.split("/")
                if len(path) > 500 or "\\" in path or not path.startswith("mods/") or not path.endswith(".jar") \
                        or any(p in ("", ".", "..") for p in parts):
                    raise ConfigError(f"{path!r} isn't a mod file from the selected modpack")
                if path not in out:
                    out.append(path)
            return out

        def number(key: str, lo: int, hi: int, default: int) -> int:
            try:
                value = int(d.get(key, default))
            except (TypeError, ValueError):
                raise ConfigError(f"{key} must be a number") from None
            if not lo <= value <= hi:
                raise ConfigError(f"{key} must be between {lo} and {hi}")
            return value

        spec = cls(
            loader=str(d.get("loader", "fabric")),
            minecraft=str(d.get("minecraft", "latest")).strip() or "latest",
            follow_newest=bool(d.get("follow_newest")),
            mods=slugs("mods"),
            optional_mods=slugs("optional_mods"),
            memory_gb=number("memory_gb", 1, 64, 4),
            aikar_flags=d.get("aikar_flags") is True,
            motd=" ".join(str(d.get("motd", "A Minecraft server")).split())[:NAME_LIMIT] or "A Minecraft server",
            max_players=number("max_players", 1, 1000, 20),
            difficulty=str(d.get("difficulty", "normal")),
            gamemode=str(d.get("gamemode", "survival")),
            port=number("port", 1024, 65535, 25565),
            network_access=bool(d.get("network_access", False)),
            accept_eula=d.get("accept_eula") is True,
            properties=serverprops.validate(d.get("properties")),
            friends=d.get("friends") is True,
            port_chosen="port" in d,
            reach=str(d.get("reach") or ""),
            whitelist_off_ok=d.get("whitelist_off_ok") is True,
            world_older_ok=d.get("world_older_ok") is True,
            owner_name=str(d.get("owner_name") or "").strip(),
            modpack_version=str(d.get("modpack_version") or ""),
            modpack_exclude=pack_paths("modpack_exclude"),
            modpack_name=str(d.get("modpack_name") or "")[:200],
            local_mods=texts("local_mods"),
            client_mods=texts("client_mods"),
            client_local=texts("client_local"),
            manual_files=texts("manual_files"),
            world=str(d.get("world") or ""),
            mod_channels={str(k): v for k, v in (d.get("mod_channels") or {}).items()
                          if v in ("beta", "alpha")} if isinstance(d.get("mod_channels"), dict) else {},
            datapacks=slugs("datapacks"),
            pins=_pins(d.get("pins")),
        )
        if any(x.startswith("curseforge:") or x not in spec.mods + spec.optional_mods for x in spec.datapacks):
            raise ConfigError("only the Modrinth mods picked can use their datapack build")
        if spec.loader not in configmod.LOADERS:
            raise ConfigError(f"unknown server type {spec.loader!r}")
        # 1.21-pre1, 1.21.5-rc2 and, since 26.x, 26.4-pre-3 and 26.4-snapshot-10 (#378)
        if not re.fullmatch(r"latest|\d+(\.\d+){1,3}(-[A-Za-z0-9.]+){0,3}|\d{2}w\d{2}[a-z]", spec.minecraft):
            raise ConfigError(f"{spec.minecraft!r} is not a Minecraft version")
        if spec.difficulty not in DIFFICULTIES or spec.gamemode not in GAMEMODES:
            raise ConfigError("invalid difficulty or game mode")
        from .reach import WAYS
        if spec.reach and spec.reach not in WAYS:
            raise ConfigError("friends outside join through playit.gg, port forwarding, or not at all (home)")
        from .players import NAME_RE
        if spec.owner_name and not NAME_RE.fullmatch(spec.owner_name):
            raise ConfigError("a Minecraft name is 1 to 16 letters, numbers or _")
        if spec.modpack_version and not re.fullmatch(PACK_VERSION, spec.modpack_version):
            raise ConfigError("that isn't a Modrinth or CurseForge modpack version")
        if spec.world and not re.fullmatch(WORLD_CHOICE, spec.world):
            raise ConfigError("that world choice isn't valid; pick the world again")
        if not all(re.fullmatch(r"[a-f0-9]{16}", x) for x in spec.local_mods + spec.client_local + spec.manual_files):
            raise ConfigError("bad uploaded file reference")
        if not all(configmod.CLIENT_MOD.fullmatch(x) for x in spec.client_mods):
            raise ConfigError("friends' mods must be Modrinth projects or CurseForge modpack mods")
        spec.client_mods = list(dict.fromkeys(spec.client_mods))
        if spec.client_mods or spec.client_local:
            spec.friends = True  # picking mods for friends means making their download
        if spec.loader == "vanilla" and (spec.mods or spec.optional_mods or spec.local_mods):
            raise ConfigError("vanilla servers can't run mods; pick a mod loader or remove the mods")
        if not spec.accept_eula:
            raise ConfigError("you need to accept the Minecraft EULA to run a server")
        # Fabric and Quilt mods almost all need Fabric API; add it unless it's there.
        if spec.loader in ("fabric", "quilt") and (spec.mods or spec.optional_mods) \
                and "fabric-api" not in spec.mods + spec.optional_mods:
            spec.mods.insert(0, "fabric-api")
        return spec


def _pins(raw) -> dict:
    """Held versions from the form: {"modrinth:<id>": {"version": ..., "minecraft": ...}} (or just the version)."""
    if raw is None:
        return {}
    if not isinstance(raw, dict) or len(raw) > 500:
        raise ConfigError("pins must be a list of held versions")
    out = {}
    for key, value in raw.items():
        version, minecraft = (value.get("version"), value.get("minecraft") or "") if isinstance(value, dict) else (value, "")
        key, version, minecraft = str(key), str(version or ""), str(minecraft)
        if not configmod.PIN_KEY.fullmatch(key) or not configmod.PIN_VERSION.fullmatch(version)                 or not re.fullmatch(r"[A-Za-z0-9.+_-]{0,40}", minecraft):
            raise ConfigError(f"{key!r} can't be held at that version")
        out[key] = configmod.Pin(version, minecraft)
    return out


def _mod_spec(item: str, required: bool, channel: str | None = None, datapack: bool = False) -> ModSpec:
    """A mod from the setup form: a Modrinth slug, or ``curseforge:<project id>``."""
    if item.startswith("curseforge:"):
        return ModSpec("curseforge", item.split(":", 1)[1], required=required, channel=channel)
    return ModSpec("modrinth", item, required=required, channel=channel, datapack=datapack)


def world_not_newer(spec: SetupSpec) -> None:
    """A world brought in from a newer Minecraft than the server's (#233): opening it in an older one can lose
    what the newer one added, and setup's first start would save it so. Refused unless the person said to
    import it anyway (the setup page asks)."""
    if spec.world_source is None or spec.world_older_ok or not RELEASE.fullmatch(spec.minecraft or ""):
        return
    from . import world
    try:
        version = world.version_of(spec.world_source)
    except (OSError, world.WorldError):
        return  # (said when it's brought in)
    if version and RELEASE.fullmatch(version) and release_key(version) > release_key(spec.minecraft):
        raise ConfigError(f"This world was last played on Minecraft {version}, newer than this server's {spec.minecraft}. "
                          f"Opening it in an older version can lose what {version} added. Use Minecraft {version}, "
                          "choose another world, or confirm that you want to import it anyway.")


def release_key(version: str) -> tuple[int, ...]:
    return tuple(int(x) for x in version.split("."))


def whitelist_defaults(spec: SetupSpec) -> dict[str, str]:
    """The whitelist a new server starts with: on when it can be reached from the internet (the
    person can still turn it off on the setup page, once warned), else off unless ticked."""
    if not spec.reachable:
        return {k: spec.properties.get(k, v) for k, v in OPEN_BY_DEFAULT.items()}
    if spec.properties.get("white-list") == "false":
        if not spec.whitelist_off_ok:
            from .reach import WHITELIST_OFF_WARNING
            raise ConfigError(WHITELIST_OFF_WARNING + " Turn the whitelist back on, or confirm that you want it off.")
        return {k: spec.properties.get(k, "false") for k in OPEN_BY_DEFAULT}
    return dict(CLOSED_BY_DEFAULT)


def whitelist_as_chosen(server_dir: Path, spec: SetupSpec) -> None:
    """After a modpack's files: put the whitelist back to what was picked on the setup page
    (whitelist_defaults), which its server.properties may have changed, and the chosen world in its place. What else
    the modpack changed is said."""
    write_properties(server_dir / "server.properties", whitelist_defaults(spec))
    if spec.settings_before:
        _packs_settings(server_dir, spec)
    _world_in_its_place(server_dir, spec)
    if spec.unfinished:
        from . import world
        _say_kept(server_dir, spec, _by_hand_back(spec.unfinished, server_dir, world.level_dir(server_dir).name if spec.world_source else ""))


def _kept_backups_dir(path: Path) -> str | None:
    """The backups folder an existing craft-conductor.toml names, as written (None: none, or unreadable).
    New server makes the file, points its backups at the folder chosen in Folders, then setup writes the
    file again: without this the backups went back into the server's own folder (#282)."""
    try:
        value = tomllib.loads(path.read_text(encoding="utf-8")).get("backups", {}).get("dir")
    except (OSError, ValueError, AttributeError):
        return None
    return value if isinstance(value, str) and value else None


def _kept_reach(path: Path) -> str:
    """How friends outside join, as an existing craft-conductor.toml says ("" for none). Chosen when the
    server was made; setup tried again after a failure writes the file without it (#301)."""
    from .reach import WAYS
    try:
        value = tomllib.loads(path.read_text(encoding="utf-8")).get("reach", {}).get("way")
    except (OSError, ValueError, AttributeError):
        return ""
    return value if value in WAYS else ""


def configure(root: Path, spec: SetupSpec) -> configmod.Config:
    """Write craft-conductor.toml, server.properties and eula.txt for a new server (downloads nothing).
    What's written here comes back in the form when setup fails and is opened again: ``as_chosen``."""
    if is_pending(root):  # (not a mod check's or a trial's copy, or the terminal wizard)
        spec.unfinished = root
        server_dir = configmod.load(root).server.dir if (root / configmod.CONFIG_NAME).exists() else root / "server"
        packs_files_out(root, server_dir)  # (first: the settings still say which folder that modpack's world is in)
        _settings_back(root, server_dir)
        _note(root, server_dir, spec)
        world_back(root, server_dir)
        _clear_away(root, server_dir)
        if there := brought_in(root, server_dir):
            _move_world(there, _aside(root))
        if spec.modpack_version:
            _by_hand_away(root, server_dir)
    cfg = write_settings(root, spec)
    if spec.unfinished and spec.modpack_version:
        props = read_properties(cfg.server.dir / "server.properties")
        spec.settings_before = {k: v for k, v in props.items() if re.fullmatch(r"[\w.-]+", k, re.ASCII) and not servers_own(k)}
        _write_note(root, {**noted(root), "settings": spec.settings_before})
    return cfg


def write_settings(root: Path, spec: SetupSpec) -> configmod.Config:
    path = root / configmod.CONFIG_NAME
    web_password = configmod.load(root).web.password if path.exists() else ""
    backups_dir = _kept_backups_dir(path)
    reach_way = spec.reach or _kept_reach(path)
    root.mkdir(parents=True, exist_ok=True)
    configmod.write_text(path, configmod.render_template(spec.loader, spec.minecraft))
    if backups_dir is not None:  # (the folder chosen for backups, set when the server was made: #282)
        configmod.set_value(path, "backups", "dir", configmod.toml_string(backups_dir))
    configmod.set_value(path, "server", "memory", json.dumps(f"{spec.memory_gb}G"))
    if spec.aikar_flags:
        configmod.set_value(path, "server", "aikar_flags", "true")
    if spec.minecraft != "latest" and not spec.follow_newest:
        # Choosing a specific version (e.g. for a modpack) means staying on it; mods still update. (A quick
        # start that began on an older version only because its mods weren't ready keeps moving up.)
        configmod.set_value(path, "updates", "strategy", '"mods-only"')
    if spec.network_access:
        configmod.set_value(path, "web", "host", '"0.0.0.0"')
    if web_password:
        configmod.set_value(path, "web", "password", json.dumps(web_password))
    if spec.friends:
        from .clientpack import make_link
        configmod.set_value(path, "client", "enabled", "true")
        make_link(path)  # (working for the usual 3 days)
        if spec.client_mods:
            configmod.set_client_mods(path, spec.client_mods, spec.mod_channels)
    for slug in spec.mods:
        configmod.append_mod(path, _mod_spec(slug, required=True, channel=spec.mod_channels.get(slug),
                                             datapack=slug in spec.datapacks))
    for slug in spec.optional_mods:
        configmod.append_mod(path, _mod_spec(slug, required=False, channel=spec.mod_channels.get(slug),
                                             datapack=slug in spec.datapacks))
    for key, pin in spec.pins.items():
        configmod.set_pin(path, key, configmod.Pin(pin.version, pin.minecraft or (spec.minecraft if spec.minecraft != "latest" else "")))
    if reach_way:
        configmod.set_value(path, "reach", "way", json.dumps(reach_way))
    whitelist = whitelist_defaults(spec)
    cfg = configmod.load(root)
    cfg.server.dir.mkdir(parents=True, exist_ok=True)
    from . import reach
    # Its whitelist follows reach.py's rule from now on: off through the warning, it isn't turned on again by itself (#633).
    reach.write_state(cfg.state_dir, guarded=True, opted_out=spec.reachable and whitelist["white-list"] == "false")
    write_properties(cfg.server.dir / "server.properties", {
        **spec.properties,
        **whitelist,
        "motd": spec.motd, "max-players": str(spec.max_players), "difficulty": spec.difficulty,
        "gamemode": spec.gamemode, "server-port": str(spec.port),
    })
    if spec.accept_eula:
        (cfg.server.dir / "eula.txt").write_text(
            "# Accepted in the craft-conductor setup (https://aka.ms/MinecraftEULA)\neula=true\n")
    return cfg
