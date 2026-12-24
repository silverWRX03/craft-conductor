"""First-time server setup, shared by the web UI's setup page and the terminal wizard.

`craft-conductor start` with no server yet writes a placeholder config and marks setup as
*pending*; the web UI then shows the setup page instead of the dashboard, and
nothing is downloaded or started until the person submits it.
"""

from __future__ import annotations

import functools
import json
import os
import re
import sys
import tomllib
from dataclasses import dataclass, field
from pathlib import Path

from . import config as configmod
from .config import ConfigError, ModSpec
from . import serverprops
from .properties import write_properties

PENDING = "setup-pending"
# A new server is open to anyone with the address until you turn the whitelist on yourself,
# whatever a modpack or Minecraft's own defaults say, unless it can be reached from the internet
# (reach.py): then its whitelist is on (CLOSED_BY_DEFAULT), and off only if the person was warned.
OPEN_BY_DEFAULT = {"white-list": "false", "enforce-whitelist": "false"}
CLOSED_BY_DEFAULT = {"white-list": "true", "enforce-whitelist": "true"}
NAME_LIMIT = 59  # server.properties motd is shown in the server list; keep it short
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


def pending_path(root: Path) -> Path:
    return root / ".craft-conductor" / PENDING


def is_pending(root: Path) -> bool:
    return pending_path(root).exists()


def mark_pending(root: Path) -> None:
    path = pending_path(root)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("waiting for setup in the web UI\n")


def clear_pending(root: Path) -> None:
    pending_path(root).unlink(missing_ok=True)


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
        if spec.modpack_version and not re.fullmatch(r"[A-Za-z0-9]{8}|curseforge:\d{1,10}", spec.modpack_version):
            raise ConfigError("that isn't a Modrinth or CurseForge modpack version")
        if spec.world and not re.fullmatch(r"(save:)?[a-f0-9]{16}", spec.world):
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
    """Put the whitelist back to what was picked on the setup page (whitelist_defaults), after a
    modpack's files may have changed server.properties."""
    write_properties(server_dir / "server.properties", whitelist_defaults(spec))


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
    """Write craft-conductor.toml, server.properties and eula.txt for a new server (downloads nothing)."""
    path = root / configmod.CONFIG_NAME
    web_password = configmod.load(root).web.password if path.exists() else ""
    backups_dir = _kept_backups_dir(path)
    reach_way = spec.reach or _kept_reach(path)
    root.mkdir(parents=True, exist_ok=True)
    path.write_text(configmod.render_template(spec.loader, spec.minecraft))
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
    reach.write_state(cfg.state_dir, guarded=True)  # (its whitelist follows reach.py's rule from now on)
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
