"""What a friend's Minecraft needs to join a server: the "client pack".

The pack is a small JSON description (Minecraft and loader version, the server's
address, and a download link and hash for every mod a player needs). The friend's
copy of craft-conductor (`craft-conductor join`, see join.py) fetches it from the share server and sets up
an installation in their own Minecraft Launcher. Nothing is redistributed: every mod
is downloaded by the player straight from Modrinth or CurseForge.

A server made from a modpack also names the pack's file (``pack_files``): the friend's Craft
Conductor downloads it from CurseForge or Modrinth and takes the pack's configs and scripts from it
(packfiles.py).

Which mods go in: every mod the server runs that also runs on clients (Modrinth's
``client_side`` isn't "unsupported"; CurseForge doesn't say, so those are included),
plus client-only extras the server's admin picked (a minimap, JEI, Sodium ...) and
their required dependencies, and a CurseForge modpack's mods that only run on players' computers
(``curseforge:<id>`` entries; the pack lists their dependencies itself).
"""

from __future__ import annotations

import base64
import logging
import re
import secrets
import threading
import time
from pathlib import Path
from urllib.parse import urlparse

from . import modcheck
from .config import DEFAULT_LINK_DAYS, LINK_DAYS, ConfigError, ModSpec
from .http import HttpError, sha1_file
from .mods.base import ModError, ModFile, Project, Unavailable, same_project
from .mods.modrinth import ModrinthProvider
from .planner import lowest

log = logging.getLogger(__name__)

FORMAT = 1
# Where a pack may send players' downloads (HTTPS only). Anything else is refused on
# both ends, so a tampered pack can't point players at arbitrary files.
DOWNLOAD_HOSTS = ("cdn.modrinth.com", "edge.forgecdn.net", "mediafilez.forgecdn.net")
CACHE_SECONDS = 300
CLIENT_DIR = "client-mods"  # next to craft-conductor.toml: your own .jar files for players
LOCAL_URL = "local:"        # in a pack: served by the share server (share.py fills in the address)
JAR_NAME = re.compile(r"[A-Za-z0-9 ()\[\]+_.,'-]{1,120}\.jar")


def client_dir(config) -> Path:
    return config.root / CLIENT_DIR


# Each server's own id for friends' computers: two servers with the same name (two friends who kept "A
# Minecraft Server") shared one game folder, launcher profile and Prism instance there (#254). Made once
# and kept in the server's .craft-conductor folder; an export takes it along (the same server, moved),
# and an import here of a server that's already here gets a new one (a copy: hub.import_archive).
FRIENDS_ID = "friends-id"
FRIENDS_ID_FORM = re.compile(r"[0-9a-f]{16}")
_id_lock = threading.Lock()


def read_friends_id(config) -> str | None:
    try:
        value = (config.state_dir / FRIENDS_ID).read_text(encoding="ascii").strip()
    except (OSError, UnicodeError):
        return None
    return value if FRIENDS_ID_FORM.fullmatch(value) else None


def friends_id(config) -> str:
    """The server's id for friends' computers, made the first time it's asked for."""
    with _id_lock:
        value = read_friends_id(config)
        if value is None:
            value = secrets.token_hex(8)
            config.state_dir.mkdir(parents=True, exist_ok=True)
            (config.state_dir / FRIENDS_ID).write_text(value + "\n", encoding="ascii")
        return value


def local_jars(config) -> list[Path]:
    """Your own mod files for players, from the client-mods folder."""
    folder = client_dir(config)
    return sorted(p for p in folder.glob("*.jar") if JAR_NAME.fullmatch(p.name) and p.is_file()) if folder.is_dir() else []


def new_token() -> str:
    return secrets.token_urlsafe(18)


# A friends' invite link is shared (in a Discord channel, a group chat), so it's not single-use:
# everyone with it can set up. Instead it stops working after the time the owner picked (3 days
# unless they choose otherwise, a week at most), and the owner can stop it, or replace it, whenever
# they like. While no link works, the friends' download port is closed (hub.update_share).
def checked_link_days(days) -> int:
    try:
        days = int(days)
    except (TypeError, ValueError):
        raise ConfigError("pick how long the links work") from None
    if days not in LINK_DAYS:
        raise ConfigError("pick how long the links work: 1, 3 or 7 days")
    return days


def link_expiry(days: int, now: float | None = None) -> int:
    """When a link made (or renewed) now stops working."""
    return int((time.time() if now is None else now) + days * 86400)


def make_link(config_path: Path, days: int = DEFAULT_LINK_DAYS, now: float | None = None) -> None:
    """A new invite link (the previous one stops working at once), working for ``days``."""
    from . import config as configmod
    days = checked_link_days(days)
    configmod.set_value(config_path, "client", "token", f'"{new_token()}"')
    configmod.set_value(config_path, "client", "link_days", str(days))
    configmod.set_value(config_path, "client", "expires", str(link_expiry(days, now)))


def renew_link(config_path: Path, days: int, now: float | None = None) -> None:
    """Keep the link, working for ``days`` from now."""
    from . import config as configmod
    days = checked_link_days(days)
    configmod.set_value(config_path, "client", "link_days", str(days))
    configmod.set_value(config_path, "client", "expires", str(link_expiry(days, now)))


def stop_link(config_path: Path, now: float | None = None) -> None:
    """The link stops working now (friends who already set up keep playing)."""
    from . import config as configmod
    configmod.set_value(config_path, "client", "expires", str(max(1, int(time.time() if now is None else now))))


def allowed_url(url: str) -> bool:
    u = urlparse(url)
    return u.scheme == "https" and u.hostname in DOWNLOAD_HOSTS


def _entry(m: ModFile, side: str, path: str | None = None) -> dict:
    out = {"name": m.name, "filename": m.filename, "url": m.url, "sha1": m.sha1, "sha512": m.sha512,
           "project": m.key, "source": m.source, "version": m.version_number, "version_id": m.version_id,
           "channel": m.channel, "side": side}
    if path:
        out["path"] = path  # (on this computer: for the file check only, never sent to players)
    return out


class PackBuilder:
    def __init__(self, manager):
        self.m = manager
        self._cache: dict[str, tuple[tuple, float, dict]] = {}  # by address: local and internet friends differ

    def build(self, address: str) -> dict:
        m = self.m
        lk, cfg = m.lock, m.config
        if not lk.installed:
            raise ModError("the server isn't installed yet")
        key = (lk.updated_at, lk.minecraft, tuple(cfg.client.mods), cfg.client.memory_gb, address,
               cfg.server.dir, tuple((p.name, p.stat().st_mtime) for p in local_jars(cfg)), tuple(sorted(cfg.pins.items())),
               cfg.modpack, tuple(cfg.client.skip), tuple(cfg.client.only), tuple(sorted(cfg.client.channels.items())),
               cfg.updates.mod_channel, tuple((x.label, x.channel) for x in cfg.mods))
        cached = self._cache.get(address)
        if cached and cached[0] == key and time.monotonic() - cached[1] < CACHE_SECONDS:
            return cached[2]
        pack = self._build(address)
        if len(self._cache) >= 8:  # addresses come from requests: keep only a few
            self._cache.clear()
        self._cache[address] = (key, time.monotonic(), pack)
        return pack

    def _build(self, address: str) -> dict:
        m = self.m
        lk, cfg = m.lock, m.config
        got = players_mods(m, lk.mods, lk.minecraft, lk.loader_version, lk.java_major)
        plugins = m.loader.mods_folder != "mods"
        mods, manual, skipped, problems = got["mods"], got["manual"], got["skipped"], got["problems"]
        for entry in mods:  # (where a file is on this computer isn't for players)
            entry.pop("path", None)

        from .properties import read_properties, server_name
        from . import packfiles
        props = read_properties(m.server_dir / "server.properties")
        icon = m.server_dir / "server-icon.png"
        return {
            # The modpack's own files (configs, scripts): friends download the pack from its site and
            # take them from it, as launchers do; without them a pack's server can refuse them (#288).
            "pack_files": packfiles.describe(m),
            # (its own id: a friend's computer keeps two servers of the same name apart, #254)
            "server_id": friends_id(cfg),
            "format": FORMAT,
            "name": server_name(props, cfg.root.name),
            "minecraft": lk.minecraft,
            "loader": "vanilla" if plugins else lk.loader,
            "loader_version": None if plugins else lk.loader_version,
            "java_major": lk.java_major,
            "address": address,
            "memory_gb": cfg.client.memory_gb,
            "mods": mods,
            "manual": manual,
            "skipped": skipped,
            "problems": problems,
            "icon":("data:image/png;base64," + base64.b64encode(icon.read_bytes()).decode())
                    if icon.is_file() and icon.stat().st_size < 64 * 1024 else None,
            "updated": lk.updated_at,
        }


def players_mods(m, server_mods: list, minecraft: str, loader_version: str | None, java_major: int | None,
                 client_mods: list[str] | None = None, players: list | None = None) -> dict:
    """What players' Minecraft gets for ``server_mods`` (the installed ones, or the ones a check
    is about to install): {"mods", "manual", "skipped", "problems"}.

    The server's mods that also run on players' computers, the mods they need there (``players``:
    the ones left off the server because only players run them, sides.py; else the installed
    server's), the extras picked for players (``client_mods``, else the config's), CurseForge
    players' mods (a modpack's, or ones moved off the server) with what they need, and your own files. Then the mod loader's own check (filecheck.py): a server
    mod its site calls server-only goes in after all when a player's mod needs it (the site was
    wrong, and the loader would stop), and what's still wrong is in ``problems``."""
    cfg = m.config
    modrinth = m.providers.get("modrinth") or ModrinthProvider(m.http)
    # Paper's plugins only run on the server: players join with plain Minecraft.
    plugins = m.loader.mods_folder != "mods"
    loaders = () if plugins else m.loader.mod_loaders
    client_mods = cfg.client.mods if client_mods is None else client_mods
    mods: list[dict] = []
    manual: list[dict] = []
    missed: list[tuple] = []  # players' mods without a build: (provider, its id there, why)
    included: set[str] = set()

    # The server's own mods, unless they only run on servers. (A datapack build never: players
    # get the land the server makes with it.)
    server_mods = [] if plugins else [x for x in server_mods if not x.datapack]
    sides = {}
    ids = [x.project_id for x in server_mods if x.source == "modrinth"]
    if ids:
        try:
            sides = {pid: p.get("client_side", "unknown") for pid, p in modrinth.projects(ids).items()}
        except Exception as e:  # can't tell: include them all (a spare server mod is harmless)
            log.warning("couldn't look up which mods players need (%s); including all of them", e)
    # CurseForge doesn't say: the same mod on Modrinth does (sides.py); one Modrinth doesn't know is
    # included, marked "guessed" for the Mods page.
    curse = [x for x in server_mods if x.source == "curseforge"]
    matched = {}
    if curse:
        from . import sides as sidesmod
        try:
            matched = sidesmod.on_modrinth(modrinth, curse)
        except Exception as e:
            log.info("couldn't match CurseForge mods on Modrinth (%s)", e)
    skip = set(cfg.client.skip)  # (set to Server on the Mods page)
    left_out = []  # (unless a player's mod needs one after all: see _check_players)
    for x in server_mods:
        if x.key in skip or (x.source == "modrinth" and sides.get(x.project_id) == "unsupported") or (
                x.key in matched and matched[x.key].client_side == "unsupported"):
            left_out.append(x)
            continue
        included.add(x.key)
        if x.manual or not allowed_url(x.url):
            manual.append({"name": x.name, "filename": x.filename, "url": x.manual_url or x.url, "sha1": x.sha1})
        else:
            entry = _entry(x, "both", _here(m, x))
            if x.source == "curseforge" and x.key not in matched:
                entry["guessed"] = True  # (no one says whether players need it: included to be safe)
            mods.append(entry)

    # Mods the server's mods need on players' computers only, that the mod files said (sides.py).
    for_players = m.lock.players if players is None else players
    names = {x.key: x.name for x in [*server_mods, *for_players]}  # (a players' mod can need another: #144)
    # The early builds a mod may have: what the players' list says, else as the server's own list has it
    # (for the same mod, and for what a server's mod needs on players' computers).
    from .sides import picked_channels
    picked = picked_channels(m, [*server_mods, *for_players])

    def early(item: str) -> str | None:
        return cfg.client.channels.get(item) or picked.get(item if item.startswith("curseforge:") else f"modrinth:{item}")
    for x in for_players:
        if x.key in included or not loaders:
            continue
        included.add(x.key)
        if x.manual or not allowed_url(x.url):
            manual.append({"name": x.name, "filename": x.filename, "url": x.manual_url or x.url, "sha1": x.sha1})
        else:
            entry = _entry(x, "client")
            if x.dependency_of:
                entry["needed_by"] = names.get(x.dependency_of, x.dependency_of)  # a companion another mod needs
            mods.append(entry)

    # Mods the server's mods need on players' computers only (the server skips those),
    # then the extras you picked for players; each with its required dependencies.
    # What a mod needs is looked for with that mod's early builds, as on the server (planner.py).
    todo = [ModSpec("modrinth", dep, dependency_of=names.get(x.key, x.name), channel=picked.get(x.key))
            for x in server_mods if x.source == "modrinth"
            for dep in x.dependencies if f"modrinth:{dep}" not in included]
    todo += [ModSpec("modrinth", slug, channel=early(slug)) for slug in client_mods if not slug.startswith("curseforge:")]
    pending = {x.id for x in cfg.mods if x.source == "modrinth"} - {k for x in server_mods for k in (x.project_id, x.key)}
    while todo and loaders:
        spec = todo.pop(0)
        try:
            f = modrinth.resolve(spec, minecraft, loaders, lowest(cfg.updates.mod_channel, spec.channel), side="client")
        except (Unavailable, ModError) as e:
            if spec.dependency_of is None:
                missed.append((modrinth, spec, str(e)))
            continue
        if f.key in included:
            continue
        included.add(f.key)
        # A players' mod that's also one of the server's mods, not installed there yet (added since the
        # last update): it's on Both, as the Mods page says, not for players only (#380).
        entry = _entry(f, "both" if spec.dependency_of is None and ({spec.id, f.project_id} & pending) else "client")
        if spec.dependency_of:
            entry["needed_by"] = spec.dependency_of  # a companion another mod needs
        (mods if allowed_url(f.url) else manual).append(entry)
        todo += [ModSpec("modrinth", dep, dependency_of=f.name, channel=spec.channel) for dep in f.dependencies
                 if f"modrinth:{dep}" not in included]

    # CurseForge mods for players' computers only (a modpack's, or ones moved off the server), with
    # the mods they need that aren't here yet (a modpack's are, unless one was left out).
    curseforge = m.providers.get("curseforge")
    cf_todo = [ModSpec("curseforge", item.split(":", 1)[1], channel=early(item)) for item in (client_mods if loaders else [])
               if item.startswith("curseforge:")]
    while cf_todo:
        spec = cf_todo.pop(0)
        try:
            if curseforge is None:
                raise ModError("CurseForge mods need a CurseForge API key")
            f = curseforge.resolve(spec, minecraft, loaders, lowest(cfg.updates.mod_channel, spec.channel))
        except (Unavailable, ModError, HttpError) as e:
            if spec.dependency_of is None:
                missed.append((curseforge, spec, str(e)))
            continue
        mine = Project("curseforge", f.project_id, "", f.name)
        if f.key in included or any(same_project(mine, Project(e.get("source") or "", "", "", e.get("name") or ""))
                                    for e in mods + manual):
            continue  # (here already, perhaps from Modrinth: two copies of one mod stop the game)
        included.add(f.key)
        if f.manual or not allowed_url(f.url):
            manual.append({"name": f.name, "filename": f.filename, "url": f.manual_url or f.url, "sha1": f.sha1})
        else:
            entry = _entry(f, "client")
            if spec.dependency_of:
                entry["needed_by"] = spec.dependency_of
            mods.append(entry)
        cf_todo += [ModSpec("curseforge", dep, dependency_of=f.name, channel=spec.channel) for dep in f.dependencies
                    if f"curseforge:{dep}" not in included]

    # Left out: what has no build here, unless friends get that mod anyway (from the server, #585).
    given = included | {x.listed_as for x in [*server_mods, *for_players] if x.listed_as and x.key in included}
    skipped = [{"name": spec.id if spec.source == "modrinth" else spec.label, "reason": why}
               for provider, spec, why in missed if not _given(provider, spec, given, mods + manual)]

    # Your own files for players (the share server hands them out).
    for jar in ([] if plugins else local_jars(cfg)):
        mods.append({"name": jar.stem, "filename": jar.name, "url": LOCAL_URL + jar.name, "sha1": sha1_file(jar),
                     "sha512": None, "project": f"local:{jar.name}", "side": "client", "local": True})

    problems = _check_players(m, mods, manual, left_out, minecraft, loader_version, java_major)
    return {"mods": mods, "manual": manual, "skipped": skipped, "problems": problems}


def _given(provider, spec: ModSpec, given: set[str], entries: list[dict]) -> bool:
    """Whether players get this mod though it couldn't be looked up for them: by its key or the name it's
    listed by (``given``), or the same mod from the other mod site."""
    if spec.label in given:
        return True
    try:
        project = provider.project(spec.id)
    except Exception:  # (no such mod, or its site can't be asked)
        return False
    return project.key in given or any(
        same_project(project, Project(e.get("source") or "", "", "", e.get("name") or ""))
        for e in entries if e.get("source") != project.source)


def _here(m, mod) -> str | None:
    """The server's own copy of an installed mod's file (this exact build), if it has one."""
    path = m.mod_path(mod)
    if not path.is_file():
        return None
    installed = next((x for x in m.lock.mods if x.key == mod.key), None)
    return str(path) if installed and installed.version_id == mod.version_id else None


def _check_players(m, mods: list[dict], manual: list[dict], left_out: list, minecraft: str,
                   loader_version: str | None, java_major: int | None) -> list[dict]:
    from . import filecheck
    loader = m.loader.name
    if loader not in modcheck.LOADERS:
        return []
    store = filecheck.store_for(m)
    for entry in mods:  # (your own files, from the folder they're in)
        if entry.get("local"):
            entry["path"] = str(client_dir(m.config) / entry["filename"])
    where = dict(minecraft=minecraft, loader_version=loader_version, java_major=java_major)
    files = filecheck.Files(mods, loader, store)
    problems = files.problems("client", **where)
    missing = {p.needs: p.mod for p in problems if p.kind == "missing"}
    added = False
    for x in left_out:
        if not missing:
            break
        entry = _entry(x, "both", _here(m, x))
        found = filecheck.infos_of(entry, loader, store)
        gives = {i for f in found or () if f.side != "server" for i in (f.id, *f.provides)}
        needed = [missing[i] for i in gives if i in missing]
        if not needed:
            continue
        entry["needed_by"] = needed[0]
        if x.manual or not allowed_url(x.url):
            manual.append({"name": x.name, "filename": x.filename, "url": x.manual_url or x.url, "sha1": x.sha1})
        else:
            mods.append(entry)
        for i in gives:
            missing.pop(i, None)
        added = True
    if added:
        problems = filecheck.Files(mods, loader, store).problems("client", **where)
    if manual:  # (a mod to download by hand can't be looked into here: only what's there is told)
        problems = [p for p in problems if p.kind != "missing"]
    return [{"mod": p.mod, "needs": p.needs, "kind": p.kind, "text": p.text} for p in problems]
