"""Bringing an existing Minecraft world to a server.

A world can come from a .zip (a zipped world folder, a server's world, or a
download) or from the singleplayer worlds on this computer: the Minecraft Launcher's
``saves`` folder, and the instances of Prism Launcher, the Modrinth App and
CurseForge. The world goes into the server's world folder (``level-name``);
a server's separate ``world_nether``/``world_the_end`` folders (Paper, Spigot) are
folded back into the vanilla layout.
"""

from __future__ import annotations

import base64
import errno
import gzip
import hashlib
import logging
import os
import re
import shutil
import sys
import zipfile
import zlib
from collections.abc import Callable
from pathlib import Path

from . import nbt, safearchive
from .properties import read_properties
from .removal import rmtree

log = logging.getLogger(__name__)

MAX_WORLD = 64 << 30   # uncompressed; refuses zip bombs
MAX_WORLD_FILES = 200_000  # a world explored for years has tens of thousands
SKIP = {"session.lock"}
OPEN_IN_MINECRAFT = ("that world is open in Minecraft: choose Save and Quit to Title there (or close Minecraft), "
                     "then try again")


class WorldError(ValueError):
    pass


DAMAGED = "that file isn't a .zip, or it's damaged"


def in_use(folder: Path) -> bool:
    """Whether Minecraft has this world open. Since 1.16 the game (and a server) locks the world's
    ``session.lock`` for as long as the world is open: in single-player, until Save and Quit to
    Title. A copy made meanwhile could catch it half-saved. Older versions don't lock it, so for
    their worlds this says False, as it does when it can't tell."""
    try:
        f = open(folder / "session.lock", "r+b")  # (never written to)
    except PermissionError as e:
        return getattr(e, "winerror", None) == 32  # (Windows: open in a program that doesn't share it)
    except OSError:
        return False
    with f:
        try:
            if os.name == "nt":
                import msvcrt
                msvcrt.locking(f.fileno(), msvcrt.LK_NBLCK, 1)
                msvcrt.locking(f.fileno(), msvcrt.LK_UNLCK, 1)
            else:
                import fcntl
                fcntl.lockf(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
                fcntl.lockf(f, fcntl.LOCK_UN)
        except OSError:
            return True
    return False


# ----------------------------------------------------------------- reading
#: data packs Minecraft itself has (its feature packs, by version), never a mod's
BUILT_IN_PACKS = frozenset({"vanilla", "bundle", "trade_rebalance", "update_1_20", "update_1_21", "minecart_improvements",
                            "redstone_experiments", "winter_drop", "tests", "mod_resources"})
_PACK_ID = re.compile(r"[a-z0-9_.-]{1,64}")


def mod_packs(enabled) -> list[str]:
    """Of a world's data packs (level.dat's DataPacks → Enabled), the ones mods brought: a server
    without those mods loses their blocks and items, and its log only says "Missing data pack …" (#234).
    Forge and NeoForge name them ``mod:<id>``; Fabric and Quilt by the mod's id. Data packs from a file
    (``file/…``) travel with the world, and Minecraft's own aren't anyone's mod."""
    out = []
    for name in enabled if isinstance(enabled, list) else []:
        if not isinstance(name, str) or name.startswith("file/"):
            continue
        name = name[4:] if name.startswith("mod:") else name
        if _PACK_ID.fullmatch(name) and name not in BUILT_IN_PACKS and name not in out:
            out.append(name)
    return sorted(out)[:200]


def level_info(level_dat: bytes) -> dict:
    """The world's name, the Minecraft version it was last played on, and the mods whose data it has."""
    try:
        data = nbt.loads(gzip.decompress(level_dat)).get("Data", {})
    except (OSError, EOFError, zlib.error, nbt.NBTError):
        return {}
    if not isinstance(data, dict):
        return {}
    version = data.get("Version") if isinstance(data.get("Version"), dict) else {}
    packs = data.get("DataPacks") if isinstance(data.get("DataPacks"), dict) else {}
    return {"name": data.get("LevelName") if isinstance(data.get("LevelName"), str) else None,
            "version": version.get("Name") if isinstance(version.get("Name"), str) else None,
            "hardcore": bool(getattr(data.get("hardcore"), "value", 0)),
            "mods": mod_packs(packs.get("Enabled"))}


def version_of(source: Path) -> str | None:
    """The Minecraft version a world to import (a world folder, or a .zip) was last played on."""
    if source.is_dir():
        level = source / "level.dat"
        return level_info(level.read_bytes()).get("version") if level.is_file() and level.stat().st_size <= 16 << 20 else None
    return inspect_zip(source).get("version")


def _world_prefix(names: list[str]) -> str:
    """The folder in a zip that holds level.dat (the shallowest one)."""
    found = sorted((n for n in names if n.replace("\\", "/").split("/")[-1] == "level.dat"),
                   key=lambda n: n.count("/"))
    if not found:
        raise WorldError("there's no Minecraft world in that file (no level.dat); zip the world's folder and try again")
    return found[0][: -len("level.dat")].replace("\\", "/")


def _extract(z: zipfile.ZipFile, prefix: str, dest: Path, skipped: safearchive.Skipped, sub: str = "") -> int:
    """Unpack the members under ``prefix`` into ``dest`` (``dest/sub``). Members that could land
    outside it, or can't be made on every computer, are left out (and counted in ``skipped``)."""
    count = 0
    for member in z.infolist():
        name = member.filename.replace("\\", "/")
        if member.is_dir() or not name.startswith(prefix):
            continue
        try:
            rel = safearchive.parts(name[len(prefix):])
            if rel[-1] in SKIP:
                continue
            with safearchive.open_new(dest, (sub, *rel) if sub else rel) as out, safearchive.Member(z, member, WorldError(DAMAGED)) as src:
                shutil.copyfileobj(src, out, 1 << 20)
        except safearchive.UnsafeName as e:
            skipped.add(member.filename, str(e))
            continue
        count += 1
    return count


def inspect_zip(archive: Path) -> dict:
    safearchive.check_zip(archive, MAX_WORLD_FILES, WorldError)
    level = None
    try:
        with zipfile.ZipFile(archive) as z:
            infos = z.infolist()
            if len(infos) > MAX_WORLD_FILES:  # (the end record understated it)
                raise WorldError(f"that file holds too many files ({len(infos):,}; at most {MAX_WORLD_FILES:,})")
            names = [i.filename for i in infos]
            prefix = _world_prefix(names)
            level = next(i for i in infos if i.filename.replace("\\", "/") == prefix + "level.dat")
            info = level_info(z.read(level)) if level.file_size <= 16 << 20 else {}
            size = sum(i.file_size for i in infos)
    except WorldError:
        raise
    except Exception as e:
        raise WorldError(DAMAGED) from safearchive.damage(e, level)
    if size > MAX_WORLD:
        log.warning("refused the world %s: it unpacks to %s (at most %s)", safearchive.printable(archive.name),
                    safearchive.size_words(size), safearchive.size_words(MAX_WORLD))
        raise WorldError(f"that world is too big to import (it unpacks to {safearchive.size_words(size)})")
    return {**info, "size": size}


def _copy_folder(source: Path, dest: Path) -> None:
    """Copy a world folder, leaving out links: a link in a downloaded world could otherwise
    copy files from anywhere on this computer into the server."""
    links = []

    def ignore(folder: str, names: list[str]) -> set[str]:
        out = {n for n in names if n in SKIP}
        for n in names:
            p = Path(folder) / n
            if safearchive.is_link(p):
                links.append(str(p.relative_to(source)))
                out.add(n)
        return out
    shutil.copytree(source, dest, ignore=ignore)
    if links:
        log.warning("left %d link(s) out of the world %s (links can point anywhere on this computer): %s",
                    len(links), safearchive.printable(source.name),
                    "; ".join(safearchive.printable(x) for x in links[:5]))


# --------------------------------------------------------------- installing
_OF_A_WORLD = re.compile(r"level\.dat(_old)?|session\.lock|uid\.dat|icon\.png|region|entities|poi|data|dimensions|DIM.*|"
                         r"players|playerdata|stats|advancements", re.IGNORECASE)


def of_a_world(name: str) -> bool:
    """Whether a file or folder in a world's folder is that world's own: its land, players and progress. The rest is
    for whatever world is there (``datapacks``, Forge's ``serverconfig``): a modpack can bring those."""
    return bool(_OF_A_WORLD.fullmatch(name))


Clash = Callable[[Path, Path], None]  # (what's done with a file that the world has one of the same name as: that one)


def _bring_along(there: Path, new: Path, clash: Clash | None) -> None:
    """Copy what's in a folder without a world of its own (a modpack's data packs for the server's world) into the
    world that takes its place. Nothing the world has itself is replaced (``clash`` is told)."""
    for folder, dirs, files in os.walk(there):
        here = Path(folder)
        dirs[:] = [d for d in dirs if not safearchive.is_link(here / d) and not (here == there and of_a_world(d))]
        for name in files:
            source, target = here / name, new / (here / name).relative_to(there)
            if here == there and of_a_world(name) or safearchive.is_link(source):
                continue
            if target.exists():
                if clash:
                    clash(source, target)
                continue
            try:
                target.parent.mkdir(parents=True, exist_ok=True)
            except (FileExistsError, FileNotFoundError, NotADirectoryError):  # (it has a file where this one's folder would go)
                if clash:
                    clash(source, target)
                continue
            shutil.copy2(source, target)


def _no_world_at(dest: Path) -> None:
    if safearchive.is_link(dest) or dest.exists() and (not dest.is_dir() or (dest / "level.dat").exists()):
        raise WorldError(f"{dest} already exists")


def put(new: Path, dest: Path, clash: Clash | None = None) -> None:
    """Move a world's folder to ``dest``, all of it or nothing. No world may be there yet; what a modpack put there for
    the server's world goes in with this one."""
    _no_world_at(dest)
    if not dest.exists():
        os.replace(new, dest)
        return
    _bring_along(dest, new, clash)
    old = dest.with_name(f".{dest.name}.replaced")  # (cut off here, ``recover`` puts it back)
    rmtree(old, ignore_errors=True)
    os.replace(dest, old)
    try:
        os.replace(new, dest)
    except OSError:
        os.replace(old, dest)
        raise
    _done_with(old)


def _done_with(old: Path) -> None:
    """Delete a world that another took the place of. (Under the other name first, one ``recover`` never puts back:
    what's left of it when this is cut off, or when a file in it is in use, doesn't come back by itself, #755.) Of a link only the link goes: the world it leads to is somewhere else."""
    if safearchive.is_link(old):
        for remove in (os.unlink, os.rmdir):  # (rmdir: a Windows junction)
            try:
                return remove(old)
            except OSError:
                continue
        return
    rubbish = old.with_name(old.name.removesuffix(".replaced") + ".importing")
    rmtree(rubbish, ignore_errors=True)
    try:
        os.replace(old, rubbish)
    except OSError:  # (a file in it is in use)
        rubbish = old
    rmtree(rubbish, ignore_errors=True)


def install(source: Path, dest: Path, clash: Clash | None = None) -> dict:
    """Put a world (a .zip or a world folder) at ``dest``, where no world may be yet (``put``)."""
    _no_world_at(dest)
    tmp = dest.with_name(f".{dest.name}.importing")
    rmtree(tmp, ignore_errors=True)
    try:
        if source.is_dir():
            if not (source / "level.dat").is_file() or (source / "level.dat").is_symlink():
                raise WorldError("that folder isn't a Minecraft world (no level.dat)")
            if in_use(source):
                raise WorldError(OPEN_IN_MINECRAFT)
            _copy_folder(source, tmp)
            info = level_info((source / "level.dat").read_bytes())
        else:
            info = inspect_zip(source)
            safearchive.ensure_space(dest.parent, info["size"], WorldError, "that world")
            skipped = safearchive.Skipped(f"the world {safearchive.printable(source.name)}")
            tmp.mkdir(parents=True)
            with zipfile.ZipFile(source) as z:
                names = [n.replace("\\", "/") for n in z.namelist()]
                prefix = _world_prefix(names)
                _extract(z, prefix, tmp, skipped)
                # A Paper/Spigot server keeps the Nether and the End next to the world.
                base = prefix.rstrip("/")
                for suffix, dim in (("_nether", "DIM-1"), ("_the_end", "DIM1")):
                    side = f"{base}{suffix}/{dim}/" if base else None
                    if side and any(n.startswith(side) for n in names) and not (tmp / dim).exists():
                        _extract(z, side, tmp, skipped, dim)
            skipped.log()
        put(tmp, dest, clash)
    except OSError as e:
        log.error("couldn't import the world into %s: %s%s", dest, e,
                  " (the disk is full; nothing was changed)" if getattr(e, "errno", None) == errno.ENOSPC else "")
        raise
    finally:
        rmtree(tmp, ignore_errors=True)
    log.info("imported the world %s%s", info.get("name") or dest.name,
             f" (last played on Minecraft {info['version']})" if info.get("version") else "")
    return info


def replace(source: Path, dest: Path) -> dict:
    """Swap the world at ``dest`` for another (the caller makes a backup first)."""
    old = dest.with_name(f".{dest.name}.replaced")
    recover(dest)
    rmtree(old, ignore_errors=True)
    if dest.exists():
        os.replace(dest, old)
    try:
        info = install(source, dest)
    except Exception:
        if old.exists() and not dest.exists():
            os.replace(old, dest)  # put the old world back
        raise
    _done_with(old)
    return info


def _replaced(dest: Path) -> bool:
    """Whether another world is in the place of the one kept beside it: that one is only left over then, not the only
    whole one."""
    try:
        return bool(level_info((dest / "level.dat").read_bytes()))
    except OSError:
        return False


def recover(dest: Path) -> bool:
    """Put the old world back if Craft Conductor stopped half-way through replacing it (the
    computer turned off): without it, Minecraft would make a brand-new world on the next start.
    What's left beside the world is removed too (the half-imported copy, or the old world when the new one was in
    place already): it went into every backup."""
    old = dest.with_name(f".{dest.name}.replaced")
    importing = dest.with_name(f".{dest.name}.importing")
    put_back = False
    if old.is_dir() and not dest.exists():
        os.replace(old, dest)
        log.warning("putting the world %s back: replacing it was interrupted", dest.name)
        put_back = True
    elif old.is_dir() and _replaced(dest):
        _done_with(old)
        log.warning("removed the replaced world %s: deleting it was interrupted", old.name)
    if importing.is_dir() and dest.exists():
        rmtree(importing, ignore_errors=True)
        log.warning("removed the half-imported world %s left by an import that was interrupted", importing.name)
    return put_back


def left_over(server_dir: Path) -> set[str]:
    """The folders ``recover`` removes, which no copy of the server's folder needs."""
    try:
        dest = level_dir(server_dir)
    except (OSError, WorldError):
        return set()
    return {f".{dest.name}.importing"} | ({f".{dest.name}.replaced"} if _replaced(dest) else set())


def level_dir(server_dir: Path) -> Path:
    """The server's world folder (``level-name`` in server.properties). The name comes from a
    file that modpacks, imported servers and backups can bring, so it must be a plain folder
    name: ``../..`` would point the world, and replacing it, at a folder outside the server."""
    level = read_properties(server_dir / "server.properties").get("level-name") or "world"
    if not safearchive.plain_name(level):
        raise WorldError(f"the world's folder name (level-name in server.properties) must be a plain folder "
                         f"name, not {safearchive.printable(level)!r}: change it on the Settings page")
    return server_dir / level


# ------------------------------------------------------ singleplayer worlds
def _launcher_saves() -> list[tuple[str, Path]]:
    """(launcher, saves folder) pairs that exist on this computer."""
    from . import join, launchers
    out: list[tuple[str, Path]] = [("Minecraft Launcher", join.minecraft_dir() / "saves")]
    for d in launchers.prism_dirs():
        if launchers.prism_instances(d).is_dir():
            for inst in sorted(launchers.prism_instances(d).iterdir()):
                for game in ("minecraft", ".minecraft"):
                    out.append((f"Prism: {inst.name}", inst / game / "saves"))
    for d in launchers.modrinth_dirs():
        if (d / "profiles").is_dir():
            for prof in sorted((d / "profiles").iterdir()):
                out.append((f"Modrinth: {prof.name}", prof / "saves"))
    for d in launchers.curseforge_dirs():
        if (d / "Instances").is_dir():
            for inst in sorted((d / "Instances").iterdir()):
                out.append((f"CurseForge: {inst.name}", inst / "saves"))
    if os.name != "nt" and sys.platform != "darwin":
        flatpak = Path.home() / ".var/app/com.mojang.Minecraft/.minecraft/saves"
        out.append(("Minecraft Launcher (Flatpak)", flatpak))
    return [(name, p) for name, p in out if p.is_dir()]


def save_id(path: Path) -> str:
    return hashlib.sha1(str(path).encode()).hexdigest()[:16]


def list_saves(sources: list[tuple[str, Path]] | None = None, limit: int = 200) -> list[dict]:
    """Singleplayer worlds on this computer, newest first."""
    worlds = []
    for launcher, saves in sources if sources is not None else _launcher_saves():
        try:
            entries = list(saves.iterdir())
        except OSError:
            continue
        for w in entries:
            level = w / "level.dat"
            if not level.is_file():
                continue
            try:
                info = level_info(level.read_bytes())
                icon = w / "icon.png"
                worlds.append({
                    "id": save_id(w), "folder": w.name, "name": info.get("name") or w.name,
                    "version": info.get("version"), "hardcore": info.get("hardcore", False), "launcher": launcher,
                    "mods": info.get("mods") or [],  # (the mods whose data it has: the setup page says so, #234)
                    "played": level.stat().st_mtime, "path": str(w),
                    "icon": "data:image/png;base64," + base64.b64encode(icon.read_bytes()).decode()
                            if icon.is_file() and icon.stat().st_size < 64 * 1024 else None})
            except OSError:
                continue
    worlds.sort(key=lambda x: x["played"], reverse=True)
    return worlds[:limit]


def find_save(sid: str, sources: list[tuple[str, Path]] | None = None) -> Path:
    for w in list_saves(sources, limit=10_000):
        if w["id"] == sid:
            return Path(w["path"])
    raise WorldError("that world isn't there any more")
