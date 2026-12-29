"""Loading and editing ``craft-conductor.toml``."""

from __future__ import annotations

import contextlib
import json
import logging
import functools
import os
import re
import threading
import time
import tomllib
from dataclasses import dataclass, field
from pathlib import Path

from . import private

log = logging.getLogger(__name__)

STATE_DIR = ".craft-conductor"
CONFIG_NAME = "craft-conductor.toml"
LOADERS = ("fabric", "quilt", "neoforge", "forge", "paper", "purpur", "vanilla")
MOD_SOURCES = ("modrinth", "curseforge", "hangar")  # Hangar: Paper plugins
STRATEGIES = ("latest-compatible", "latest", "mods-only")
CHANNELS = ("release", "beta", "alpha")
UPDATE_CHANNELS = ("stable", "beta")   # Craft Conductor's own releases (selfupdate.CHANNELS)
# How long a new friends' invite link works. The friends' download port is open on the router only
# while a link works, so a week at most; 3 days covers a weekend (Friday to Sunday).
LINK_DAYS = (1, 3, 7)
DEFAULT_LINK_DAYS = 3


class ConfigError(Exception):
    pass


#: one change to a craft-conductor.toml at a time, each read, changed and written whole: two settings
#: saved at once lost one, and a reader could find the file half-written ("[server] loader is required")
_edit_lock = threading.RLock()


def _one_edit_at_a_time(change):
    @functools.wraps(change)
    def wrapper(*args, **kwargs):
        with _edit_lock:
            return change(*args, **kwargs)
    return wrapper


def read_text(path: Path) -> str:
    """craft-conductor.toml's text. TOML files are UTF-8, whatever this computer's own encoding
    (Windows': mostly not); one an older editor saved in that encoding is still read. Line
    endings come back as ``\\n``, as with open() in text mode."""
    with _edit_lock:  # (not while one is put in place: Windows can't replace a file that's open)
        raw = path.read_bytes()
    try:
        text = raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        import locale
        text = raw.decode(locale.getpreferredencoding(False), errors="replace")
    return text.replace("\r\n", "\n").replace("\r", "\n")


# Settings that are secrets: a craft-conductor.toml holding one is this account's only (private.py).
SECRETS = (("web", "password"), ("client", "token"), ("notify", "discord_webhook"), ("curseforge", "api_key"))
_SECRET_LINE = re.compile(r"""(?m)^\s*(?:password|token|discord_webhook|api_key)\s*=\s*(?:"[^"\n]|'[^'\n])""")


def write_text(path: Path, text: str) -> None:
    """Write craft-conductor.toml's text (UTF-8; this computer's own line endings, as before), whole:
    a finished copy replaces it, so nothing reads it half-written. Once it holds a secret, the copy is
    made this account's before the secret goes in."""
    with _edit_lock:
        tmp, target = _write_beside(path, text)
        _put_in_place(tmp, target)


def _write_beside(path: Path, text: str) -> tuple[Path, Path]:
    target = path.resolve() if path.is_symlink() else path  # (a linked file stays linked)
    tmp = target.with_name(f".{target.name}.{os.getpid()}.{threading.get_ident()}.tmp")
    try:
        if _SECRET_LINE.search(text):
            os.close(os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600))
            private.protect(tmp)
        tmp.write_text(text, encoding="utf-8")
    except BaseException:
        tmp.unlink(missing_ok=True)
        raise
    return tmp, target


_written: list[tuple[int, int]] = []  # the last files put in place here: their time and size (manager.config_stamp)


def written_here(stamp: tuple[int, int]) -> bool:
    """Whether Craft Conductor wrote the craft-conductor.toml with this time and size itself: nobody changed it by hand (#837)."""
    return stamp in _written


def _put_in_place(tmp: Path, target: Path) -> None:
    try:
        st = tmp.stat()
        _written.append((st.st_mtime_ns, st.st_size))  # (noted first: the file is looked at from other threads)
        del _written[:-100]
        for attempt in range(8):  # (put in place whole; on Windows antivirus may hold it a moment)
            try:
                os.replace(tmp, target)
                break
            except PermissionError:
                if attempt == 7:
                    raise
                time.sleep(0.1 * (attempt + 1))
    finally:
        tmp.unlink(missing_ok=True)


def _holds_secret(data: dict) -> bool:
    return any(isinstance(data.get(table), dict) and str(data[table].get(key) or "").strip() for table, key in SECRETS)


_kept_as_typed: set[str] = set()  # (said once)


def _hashed_web_password(path: Path, password: str) -> str:
    """The ``[web] password`` as it's kept: one typed into craft-conductor.toml is swapped for its
    hash there, so the password itself is never on disk. A file that can't be written (mounted
    read-only) keeps working, from memory, and the log says so once."""
    from . import webauth
    if webauth.is_hashed(password) or str(path) in _kept_as_typed:
        return password
    hashed = webauth.hash_password(password)
    try:
        set_value(path, "web", "password", json.dumps(hashed))
    except OSError as e:
        if str(path) not in _kept_as_typed:
            _kept_as_typed.add(str(path))
            log.warning("the [web] password in %s is still there as typed: couldn't put its hash there instead (%s)",
                        path, e)
        return password
    log.info("the [web] password in %s is now kept as a hash", path)
    return hashed


# A mod for players (``[client] mods``): a Modrinth slug or id, or ``curseforge:<project id>``
# (a CurseForge modpack's mods that only run on players' computers).
CLIENT_MOD = re.compile(r"[A-Za-z0-9_.-]{1,100}|curseforge:\d{1,10}")


@dataclass
class ModSpec:
    source: str
    id: str
    required: bool = True
    # Set on specs created automatically for a mod's dependencies.
    dependency_of: str | None = None
    # This mod's own lowest release channel (a mod with only alpha/beta builds), else the server's.
    channel: str | None = None
    # Its datapack build (Modrinth's "datapack" loader) instead of a mod: for a mod with no build
    # for the server type (Terralith on Forge 26.x). It goes in the world's datapacks folder.
    datapack: bool = False
    # From a modpack: held at the file the pack lists (a pin), and the pack's own list says what else
    # it needs, so no dependencies are added for it.
    pack: bool = False

    @property
    def label(self) -> str:
        return f"{self.source}:{self.id}"


@dataclass(frozen=True)
class Pin:
    """A mod held at one build: Modrinth's version id or CurseForge's file id, and the Minecraft
    version it was picked on (a build made for another one is allowed there, since the person
    chose it; a different Minecraft waits for another pick)."""
    version: str
    minecraft: str = ""


PIN_KEY = re.compile(r"(modrinth|curseforge):[A-Za-z0-9]{1,40}")
PIN_VERSION = re.compile(r"(?!.*\.\.)[A-Za-z0-9][A-Za-z0-9._-]{0,39}")  # (it goes in a web address: never "..")


def _pins(raw) -> dict[str, Pin]:
    out = {}
    for key, value in (raw.items() if isinstance(raw, dict) else ()):
        if not PIN_KEY.fullmatch(str(key)) or not isinstance(value, dict):
            raise ConfigError(f"pins: {key!r} isn't a held mod (\"modrinth:<id>\" = {{ version = \"...\" }})")
        version, minecraft = str(value.get("version", "")), str(value.get("minecraft", ""))
        if not PIN_VERSION.fullmatch(version) or not re.fullmatch(r"[A-Za-z0-9.+_-]{0,40}", minecraft):
            raise ConfigError(f"pins: {key} has no valid version")
        out[str(key)] = Pin(version, minecraft)
    return out


def pin_literal(pin: Pin) -> str:
    return f'{{ version = "{pin.version}", minecraft = "{pin.minecraft}" }}'


@_one_edit_at_a_time
def set_pin(path: Path, key: str, pin: Pin | None) -> None:
    """Hold a mod at a build (``None``: back to the newest build by itself)."""
    text = read_text(path)
    if (new := with_pin(text, key, pin)) != text:
        write_text(path, new)


def with_pin(text: str, key: str, pin: Pin | None) -> str:
    if not PIN_KEY.fullmatch(key) or (pin is not None and not PIN_VERSION.fullmatch(pin.version)):
        raise ConfigError(f"{key!r} can't be held at that version")
    if pin is None:
        return without_value(text, "pins", f'"{key}"')
    if not re.fullmatch(r"[A-Za-z0-9.+_-]{0,40}", pin.minecraft):
        raise ConfigError("that isn't a Minecraft version")
    return with_value(text, "pins", f'"{key}"', pin_literal(pin))


@dataclass
class ServerConfig:
    dir: Path
    loader: str
    minecraft: str
    memory: str = "4G"
    jvm_args: list[str] = field(default_factory=list)
    aikar_flags: bool = False       # Aikar's garbage-collection flags (see jvmflags.py)
    startup_timeout: int = 600
    stop_timeout: int = 120
    find_lag: bool = True           # when it lags with players on, find out why by itself (lagfinder.py)
    cpu_cores: int = 0              # CPU cores it may use; 0: all (limits.py; not on macOS)
    priority: str = "normal"        # "low": the rest of the computer comes first
    #: the loader held at this build while the server is on ``minecraft`` (a modpack's own: players on
    #: the pack can join); "" = its newest build
    loader_version: str = ""


# A loader build (NeoForge 21.1.109, Forge 47.2.0, Fabric 0.16.5, 26.1.0.33-beta): it goes in
# download addresses and file paths.
LOADER_BUILD = re.compile(r"\d{1,4}(?:\.\d{1,6}){1,4}(?:[-+][0-9A-Za-z]{1,20}(?:\.[0-9A-Za-z]{1,20}){0,3})?")


def loader_build(text: str, minecraft: str = "") -> str:
    """A modpack's loader build as the server's loader takes it ("" when it's odd or missing): Forge's
    without the Minecraft version some packs put first ("1.20.1-47.2.0")."""
    text = str(text or "").strip()
    if minecraft and text.startswith(f"{minecraft}-"):
        text = text[len(minecraft) + 1:]
    return text if LOADER_BUILD.fullmatch(text) else ""


@dataclass
class UpdateConfig:
    strategy: str = "latest-compatible"
    mod_channel: str = "release"
    auto_upgrade: bool = True
    check_interval: int = 6 * 3600
    warn_minutes: list[int] = field(default_factory=lambda: [10, 5, 1])
    wait_for_empty: bool = False
    verify_boot: bool = True
    wait_for_all_mods: bool = True   # upgrade Minecraft only once every mod (optional ones too) supports it
    remind_days: int = 30            # then remind about mods still not updated, this often
    rehearse: bool = False           # try a new Minecraft on a copy of the server before updating by itself


@dataclass
class BackupConfig:
    dir: Path
    keep: int = 10
    exclude: list[str] = field(default_factory=lambda: ["logs", "crash-reports"])
    # What manual and scheduled backups hold (parts.py): every part, unless some are left out; "logs"
    # and "secrets" (passwords, keys, IP bans) go in locked to this computer. Backups before an
    # update or a new world always hold everything a roll back needs.
    include: list[str] = field(default_factory=lambda: ["world", "mods", "configs", "players", "maps"])
    copy_to: Path | None = None      # also copy each backup here (a USB drive, a synced folder)
    copy_keep: int = 10              # how many copies to keep there
    cloud: bool = False              # also copy each backup to the cloud connected in Craft Conductor settings (cloud.py)
    cloud_keep: int = 10             # how many to keep there


@dataclass
class ScheduleConfig:
    """Cron expressions (minute hour day-of-month month day-of-week), "" = off; and the server's hours
    (roadmap 45): the windows of the week it runs in, ``"mon 18:00-23:00"`` (schedule.parse_window)."""
    restart: str = ""
    backup: str = ""
    restart_when_empty: bool = False  # skip a scheduled restart while players are online
    hours_on: bool = False            # Use a schedule (the hours stay kept while it's off: No schedule)
    hours: list[str] = field(default_factory=list)
    wait_for_players: bool = True     # when the hours end with players on: wait for them to leave...
    wait_minutes: int = 30            # ...this long at most
    backup_before_stop: bool = True   # and make a backup before it stops


# Safety rules a power user (or anyone, knowingly) may switch off: ``[web] accept_risks`` in
# craft-conductor.toml, or Craft Conductor settings → Advanced. What each one allows.
RISKS = {
    "weak-remote-password": "Other devices and tunnels may sign in with a PIN or a password that isn't strong (never the default PASSWORD)",
    "tailscale-funnel": "Tailscale may put the control panel on the internet, for anyone (Funnel)",
    "reset-without-code": "Resetting the password on this computer doesn't need the code from the file",
    "no-sign-in-limit": "No limit on wrong passwords and codes",
    "any-port": "You choose the port friends use from outside, even 25565",
}


def _risks(value) -> list[str]:
    if not isinstance(value, list):
        raise ConfigError("[web] accept_risks must be a list, like [\"any-port\"]")
    unknown = [str(x) for x in value if str(x) not in RISKS]
    if unknown:
        log.warning("[web] accept_risks: unknown %s (known: %s)", ", ".join(unknown), ", ".join(RISKS))
    return [x for x in RISKS if x in {str(v) for v in value}]


@dataclass
class WebConfig:
    enabled: bool = False
    host: str = "127.0.0.1"
    port: int = 8765
    password: str = ""   # empty = chosen in the web UI (starts as PASSWORD); set here to lock it
    allowed_hosts: list[str] = field(default_factory=list)  # extra host names, e.g. behind a proxy
    tls_cert: str = ""   # HTTPS: a certificate and its key (PEM files), e.g. from `tailscale cert`
    tls_key: str = ""
    accept_risks: list[str] = field(default_factory=list)   # RISKS switched off: these and Craft Conductor settings' own
    risks_in_file: list[str] = field(default_factory=list)  # the ones from craft-conductor.toml (the page can't undo them)


@dataclass
class ClientConfig:
    """The download friends use to set up Minecraft for this server (see clientpack.py)."""
    enabled: bool = False
    token: str = ""                 # secret part of the invite link
    mods: list[str] = field(default_factory=list)   # extra client-only mods: Modrinth slugs, or curseforge:<id>
    memory_gb: int = 4              # memory the friends' Minecraft gets
    expires: int = 0                # when the invite link stops working (Unix time); 0 = never
    link_days: int = DEFAULT_LINK_DAYS  # how long new links work (one of LINK_DAYS)
    #: mods only players get, never the server ("source:project id"), even when a server mod lists
    #: one as required: moved there after it stopped the server, or in Manage Mods
    only: list[str] = field(default_factory=list)
    #: server mods players don't get ("source:project id"), though they could run them: set to Server on
    #: the Mods page (a mod a player's mod needs still goes in, or their Minecraft wouldn't start)
    skip: list[str] = field(default_factory=list)
    #: extra mods allowed early builds (picked with Show beta/alpha builds): mod -> beta | alpha (#165)
    channels: dict[str, str] = field(default_factory=dict)
    #: extra mods that were the players' before the server got them too: friends keep them until the server runs
    #: them, also when the update that brought them there was undone (clientpack.py, #627)
    kept: list[str] = field(default_factory=list)

    def link_works(self, now: float) -> bool:
        return bool(self.enabled and self.token) and (not self.expires or now < self.expires)


@dataclass
class Config:
    root: Path
    server: ServerConfig
    updates: UpdateConfig
    backups: BackupConfig
    mods: list[ModSpec]
    java_default: str = "java"
    java_versions: dict[int, str] = field(default_factory=dict)
    java_version: int | None = None     # force a Java major version; None = what Minecraft needs
    java_auto_install: bool = True      # download Temurin when the needed version isn't available
    java_image: str = "jre"
    manual_dir: Path | None = None      # where to drop mods that must be downloaded by hand
    web: WebConfig = field(default_factory=lambda: WebConfig())
    self_update_check: bool = True      # look for new craft-conductor releases (installing always asks first)
    self_update_channel: str = "stable"  # stable releases only, or betas too (UPDATE_CHANNELS)
    discord_webhook: str = ""
    curseforge_api_key: str = ""
    restart_on_crash: bool = True
    client: ClientConfig = field(default_factory=ClientConfig)
    schedule: ScheduleConfig = field(default_factory=ScheduleConfig)
    tunnel_address: str = ""   # a playit.gg tunnel friends join through ("host" or "host:port")
    reach_way: str = ""        # how friends outside join: playit | forward | home ("" = not chosen; reach.py)
    #: mods held at one version (Manage Mods → Change version): "source:project id" -> Pin
    pins: dict[str, "Pin"] = field(default_factory=dict)
    modpack: "Modpack | None" = None   # the modpack it was made from, if it was
    #: ``[players] ping``: show each player's ping on the Connected Players card, by putting Craft
    #: Conductor's own helper mod or plugin on this server (pinghelper.py); off unless turned on, per server
    player_ping: bool = False

    @property
    def path(self) -> Path:
        return self.root / CONFIG_NAME

    @property
    def state_dir(self) -> Path:
        return self.root / STATE_DIR


_DURATION = re.compile(r"^\s*(\d+)\s*([smhd]?)\s*$")


def parse_duration(value: str | int) -> int:
    """Parse ``"30m"``, ``"6h"``, ``"1d"`` or plain seconds into seconds."""
    if isinstance(value, int):
        return value
    m = _DURATION.match(value)
    if not m:
        raise ConfigError(f"invalid duration: {value!r} (use e.g. 30m, 6h, 1d)")
    n, unit = int(m.group(1)), m.group(2) or "s"
    return n * {"s": 1, "m": 60, "h": 3600, "d": 86400}[unit]


def _jvm_args(value: list | str) -> list[str]:
    """[server] jvm_args: a list of flags; written as one string ("-XX:+UseZGC -Xss2m"), split at the
    spaces (else each letter went to Java as a flag of its own)."""
    return value.split() if isinstance(value, str) else [str(x) for x in value]


def _choice(value: str, choices: tuple[str, ...], name: str) -> str:
    if value not in choices:
        raise ConfigError(f"{name} must be one of {', '.join(choices)} (got {value!r})")
    return value


# The kind of value a setting must have (its name, as written in the file). A hand-edited file with
# another kind (``warn_minutes = 5``, ``dir = 7``) is a plain error here, not a crash where it's used.
_KINDS = {
    ("server", "dir"): (str,), ("server", "jvm_args"): (list, str), ("server", "startup_timeout"): (str, int),
    ("server", "stop_timeout"): (str, int), ("updates", "check_interval"): (str, int), ("updates", "warn_minutes"): (list,),
    ("updates", "remind_days"): (int,), ("backups", "dir"): (str,), ("backups", "keep"): (int,),
    ("backups", "exclude"): (list,), ("backups", "include"): (list,), ("backups", "copy_keep"): (int,),
    ("backups", "cloud"): (bool,), ("backups", "cloud_keep"): (int,),
    ("downloads", "manual_dir"): (str,), ("web", "port"): (int,),
}
_KIND_WORDS = {str: "text in quotes", int: "a whole number", list: "a list in [ ]", bool: "true or false"}


def _check_kinds(data: dict) -> None:
    for table in {t for t, _ in _KINDS} | {"java", "craft-conductor", "client", "modpack"}:
        if table in data and not isinstance(data[table], dict):
            raise ConfigError(f"[{table}] must be a section (a line [{table}] with settings under it)")
    for (table, key), kinds in _KINDS.items():
        value = data.get(table, {}).get(key)
        # (true and false are whole numbers to Python: never a port, a count or a timeout here)
        if value is not None and (not isinstance(value, kinds) or (isinstance(value, bool) and bool not in kinds)):
            raise ConfigError(f"[{table}] {key} must be " + " or ".join(_KIND_WORDS[k] for k in kinds)
                              + f" (got {value!r})")


def load(root: Path) -> Config:
    path = root / CONFIG_NAME
    if not path.exists():
        raise ConfigError(f"{path} not found - run `craft-conductor init` first")
    try:
        data = tomllib.loads(read_text(path))
    except tomllib.TOMLDecodeError as e:
        raise ConfigError(f"{path}: {e}") from e
    if _holds_secret(data):
        private.protect_once(path)
    try:
        _check_kinds(data)
        cfg = parse(root, data)
    except (TypeError, AttributeError) as e:  # (a value of a kind not checked above: still an error, not a crash)
        raise ConfigError(f"{path}: a setting has the wrong kind of value ({e})") from e
    if cfg.web.password:
        cfg.web.password = _hashed_web_password(path, cfg.web.password)
    from . import snapshots
    snapshots.secure_notes_once(cfg.backups.dir)  # (notes from before their secrets were locked)
    return cfg


def _backup_parts(value) -> list[str]:
    """backups.include, checked: some of parts.CHOICES and parts.LOCKED."""
    from . import parts
    known = parts.CHOICES + parts.LOCKED
    if not isinstance(value, list) or any(x not in known for x in value):
        raise ConfigError(f"backups.include lists what backups hold: some of {', '.join(known)}")
    return [x for x in known if x in value]


def _limits(s: dict) -> tuple[int, str]:
    """server.cpu_cores and server.priority, checked (limits.py)."""
    from . import limits
    try:
        return limits.check(s.get("cpu_cores", 0), str(s.get("priority", "normal")))
    except ValueError as e:
        raise ConfigError(f"server.{e}") from None


def _memory(value) -> str:
    """Java heap size: a number with M or G (``4G``, ``4096M``), or ``auto``."""
    text = str(value).strip()
    if text.lower() == "auto":
        return "auto"
    if re.fullmatch(r"\d+[MmGg]", text) and int(text[:-1]) > 0:
        return text.upper()
    raise ConfigError(f"server.memory is {value!r}; use something like 4G, 4096M, or auto")


def _copy_folder(value) -> Path | None:
    text = str(value or "").strip()
    if not text:
        return None
    path = Path(text).expanduser()
    if not path.is_absolute():
        raise ConfigError("backups.copy_to must be a full path, e.g. D:\\craft-conductor-backups or /media/usb/craft-conductor")
    return path


def _tunnel(value) -> str:
    from .tunnel import TunnelError, parse_address
    try:
        parse_address(str(value or ""))
    except TunnelError as e:
        raise ConfigError(f"tunnel.address: {e}") from None
    return str(value or "").strip()


def _reach(value) -> str:
    from .reach import WAYS
    way = str(value or "").strip()
    if way and way not in WAYS:
        raise ConfigError("reach.way must be one of " + ", ".join(WAYS))
    return way


def _schedule(c: dict) -> ScheduleConfig:
    from .schedule import CronError, HoursError, parse, parse_hours
    try:
        wait = int(c.get("wait_minutes", 30))
    except (TypeError, ValueError):
        raise ConfigError("schedule.wait_minutes must be a whole number of minutes") from None
    if not 0 <= wait <= 240:
        raise ConfigError("schedule.wait_minutes must be between 0 and 240")
    try:
        hours = parse_hours(c.get("hours", []))
    except HoursError as e:
        raise ConfigError(f"schedule.hours: {e}") from None
    out = ScheduleConfig(restart=str(c.get("restart", "")).strip(), backup=str(c.get("backup", "")).strip(),
                         restart_when_empty=bool(c.get("restart_when_empty", False)),
                         hours_on=bool(c.get("hours_on", False)), hours=hours,
                         wait_for_players=bool(c.get("wait_for_players", True)), wait_minutes=wait,
                         backup_before_stop=bool(c.get("backup_before_stop", True)))
    for name in ("restart", "backup"):
        try:
            parse(getattr(out, name))
        except CronError as e:
            raise ConfigError(f"schedule.{name}: {e}") from None
    return out


def _client(c: dict) -> ClientConfig:
    mods = c.get("mods", [])
    if not isinstance(mods, list) or not all(isinstance(m, str) and CLIENT_MOD.fullmatch(m) for m in mods):
        raise ConfigError("client.mods must be a list of Modrinth project ids or slugs, or curseforge:<project id>")
    token = str(c.get("token", ""))
    if token and not re.fullmatch(r"[A-Za-z0-9_-]{16,64}", token):
        raise ConfigError("client.token looks wrong; delete it and Craft Conductor makes a new one")
    memory = int(c.get("memory_gb", 4))
    if not 1 <= memory <= 32:
        raise ConfigError("client.memory_gb must be between 1 and 32")
    try:
        expires, days = int(c.get("expires", 0)), int(c.get("link_days", DEFAULT_LINK_DAYS))
    except (TypeError, ValueError):
        raise ConfigError("client.expires and client.link_days must be whole numbers") from None
    if expires < 0:
        raise ConfigError("client.expires must be a time (or 0 for never)")
    if days not in LINK_DAYS:  # (30 days and "until replaced" were offered before: now a week at most)
        days = max(LINK_DAYS)
    only = c.get("only", [])
    if not isinstance(only, list) or not all(isinstance(k, str) and PIN_KEY.fullmatch(k) for k in only):
        raise ConfigError('client.only must be a list of mods like "modrinth:<project id>" or "curseforge:<project id>"')
    skip = c.get("skip", [])
    if not isinstance(skip, list) or not all(isinstance(k, str) and PIN_KEY.fullmatch(k) for k in skip):
        raise ConfigError('client.skip must be a list of mods like "modrinth:<project id>" or "curseforge:<project id>"')
    channels = c.get("channels", {})
    if not isinstance(channels, dict) or not all(isinstance(k, str) and CLIENT_MOD.fullmatch(k) and v in ("beta", "alpha")
                                                 for k, v in channels.items()):
        raise ConfigError('client.channels must be a table like {"simple-voice-chat" = "beta"}')
    kept = c.get("kept", [])  # (only a note: one that isn't written right counts for nothing)
    return ClientConfig(enabled=bool(c.get("enabled", False)), token=token, mods=list(mods), memory_gb=memory,
                        expires=expires, link_days=days, only=list(dict.fromkeys(only)),
                        skip=list(dict.fromkeys(skip)), channels=dict(channels),
                        kept=[x for x in kept if x in mods] if isinstance(kept, list) else [])


def channels_table(channels: dict[str, str]) -> str:
    """``client.channels`` as a TOML inline table."""
    return "{" + ", ".join(f"{toml_string(k)} = {toml_string(v)}" for k, v in sorted(channels.items())) + "}"


#: a [client.channels] table, in any spelling TOML allows, up to the next table; group 1: what's under its header
_CHANNELS_TABLE = re.compile(r"""(?m)^[ \t]*\[[ \t]*(?:client|"client"|'client')[ \t]*\.[ \t]*(?:channels|"channels"|'channels')"""
                             r"""[ \t]*\][^\n]*(?:\n|\Z)((?:(?![ \t]*\[)[^\n]*\n|(?![ \t]*\[)[^\n]+\Z)*)""")


@_one_edit_at_a_time
def set_client_mods(path: Path, mods: list[str], channels: dict[str, str], kept: list[str] | None = None) -> None:
    """Write the players' list (``client.mods``) with the early builds agreed to for its mods
    (``client.channels``), in one go. A choice for a mod that isn't on the list is left out (#585).
    ``kept``: the ones on it that go on the server now too (``client.kept``, with the ones noted before; #627)."""
    before = read_text(path)
    text = with_value(before, "client", "mods", json.dumps(mods))
    noted = tomllib.loads(text)["client"].get("kept", [])
    keep = [x for x in mods if x in [*(noted if isinstance(noted, list) else []), *(kept or [])]]
    if keep != noted:
        text = with_value(text, "client", "kept", json.dumps(keep))
    channels = {k: v for k, v in channels.items() if k in mods}
    if channels != tomllib.loads(text)["client"].get("channels", {}):
        # (written by hand as a table of its own: it can't be there twice, so it becomes the one line;
        # the comments around it stay)
        text = _CHANNELS_TABLE.sub(lambda m: "".join(x for x in m.group(1).splitlines(keepends=True)
                                                     if not x.strip() or x.lstrip().startswith("#")), text)
        text = with_value(text, "client", "channels", channels_table(channels))
    if text != before:
        write_text(path, text)


@dataclass(frozen=True)
class Modpack:
    """The modpack a server was made from (``[modpack]``): its site, project and the version it's on.
    Updating the pack moves it to another version (packupdate.py)."""
    source: str        # modrinth | curseforge
    project: str       # the pack's project id
    version: str       # Modrinth's version id, or CurseForge's file id
    name: str = ""     # the pack and version, as people know it ("All the Mods 11 1.2")


def toml_string(text: str) -> str:
    """Any text (a modpack's name, emoji and all) as a TOML string. JSON's escapes are TOML's, except
    for characters outside the Basic Multilingual Plane, which JSON escapes in halves TOML refuses:
    they're written as they are (the file is UTF-8). DEL is the one control character JSON leaves."""
    clean = "".join(ch for ch in text if not 0xD800 <= ord(ch) <= 0xDFFF)
    return json.dumps(clean, ensure_ascii=False).replace("\x7f", "\\u007f")


def _modpack(raw) -> "Modpack | None":
    if not raw:
        return None
    source, project, version = (str(raw.get(k, "")) for k in ("source", "project", "version")) if isinstance(raw, dict) else ("", "", "")
    ids = r"[A-Za-z0-9]{8}" if source == "modrinth" else r"\d{1,10}"
    if source not in ("modrinth", "curseforge") or not re.fullmatch(ids, project) or not re.fullmatch(ids, version):
        raise ConfigError("[modpack] needs source (modrinth or curseforge), project and version")
    return Modpack(source, project, version, str(raw.get("name", ""))[:200])


def parse(root: Path, data: dict) -> Config:
    s = data.get("server", {})
    if "loader" not in s:
        raise ConfigError("[server] loader is required")
    server = ServerConfig(
        dir=(root / s.get("dir", "server")).resolve(),
        loader=_choice(s["loader"], LOADERS, "server.loader"),
        minecraft=str(s.get("minecraft", "latest")),
        memory=_memory(s.get("memory", "4G")),
        jvm_args=_jvm_args(s.get("jvm_args", [])),
        aikar_flags=bool(s.get("aikar_flags", False)),
        find_lag=bool(s.get("find_lag", True)),
        cpu_cores=_limits(s)[0], priority=_limits(s)[1],
        startup_timeout=parse_duration(s.get("startup_timeout", 600)),
        stop_timeout=parse_duration(s.get("stop_timeout", 120)),
        loader_version=str(s.get("loader_version", "")),
    )
    if server.loader_version and not LOADER_BUILD.fullmatch(server.loader_version):
        raise ConfigError('[server] loader_version must be a loader build like "21.1.109" (or leave it out for the newest)')

    u = data.get("updates", {})
    updates = UpdateConfig(
        strategy=_choice(u.get("strategy", "latest-compatible"), STRATEGIES, "updates.strategy"),
        mod_channel=_choice(u.get("mod_channel", "release"), CHANNELS, "updates.mod_channel"),
        auto_upgrade=bool(u.get("auto_upgrade", True)),
        check_interval=parse_duration(u.get("check_interval", "6h")),
        warn_minutes=sorted((int(x) for x in u.get("warn_minutes", [10, 5, 1])), reverse=True),
        wait_for_empty=bool(u.get("wait_for_empty", False)),
        verify_boot=bool(u.get("verify_boot", True)),
        wait_for_all_mods=bool(u.get("wait_for_all_mods", True)),
        remind_days=max(1, int(u.get("remind_days", 30))),
        rehearse=bool(u.get("rehearse", False)),
    )

    b = data.get("backups", {})
    include = _backup_parts(b.get("include", ["world", "mods", "configs", "players", "maps"]))
    backups = BackupConfig(
        dir=(root / b.get("dir", "backups")).resolve(),
        keep=int(b.get("keep", 10)),
        # (logs chosen on the Backups page win over the "logs" and "crash-reports" left out here before)
        exclude=[x for x in b.get("exclude", ["logs", "crash-reports"])
                 if "logs" not in include or x not in ("logs", "crash-reports", "debug")],
        include=include,
        copy_to=_copy_folder(b.get("copy_to", "")),
        copy_keep=max(1, int(b.get("copy_keep", 10))),
        cloud=bool(b.get("cloud", False)),
        cloud_keep=max(1, int(b.get("cloud_keep", 10))),
    )

    mods = []
    for i, m in enumerate(data.get("mods", [])):
        if "id" not in m:
            raise ConfigError(f"mods[{i}] is missing `id`")
        mods.append(ModSpec(
            source=_choice(m.get("source", "modrinth"), MOD_SOURCES, f"mods[{i}].source"),
            id=str(m["id"]),
            required=bool(m.get("required", True)),
            channel=_choice(m["channel"], CHANNELS, f"mods[{i}].channel") if "channel" in m else None,
            datapack=bool(m.get("datapack", False)),
            pack=bool(m.get("pack", False)),
        ))
    if any(m.datapack and m.source != "modrinth" for m in mods):
        raise ConfigError("datapack = true works for Modrinth mods only")
    if mods and server.loader == "vanilla":
        raise ConfigError("the vanilla loader cannot run mods; set [server] loader or remove [[mods]]")

    j = data.get("java", {})
    java_versions = {}
    for k, v in j.get("versions", {}).items():
        try:
            java_versions[int(k)] = v
        except ValueError:
            raise ConfigError(f"java.versions keys must be Java major versions (got {k!r})") from None

    forced = j.get("version", "auto")
    if forced != "auto" and not (isinstance(forced, int) or str(forced).isdigit()):
        raise ConfigError(f'[java] version must be "auto" or a major version like 21 (got {forced!r})')

    return Config(
        root=root.resolve(),
        server=server,
        updates=updates,
        backups=backups,
        mods=mods,
        java_default=j.get("default", "java"),
        java_versions=java_versions,
        java_version=None if forced == "auto" else int(forced),
        java_auto_install=bool(j.get("auto_install", True)),
        java_image=_choice(j.get("image", "jre"), ("jre", "jdk"), "java.image"),
        manual_dir=(root / data.get("downloads", {}).get("manual_dir", "manual-downloads")).resolve(),
        self_update_check=bool(data.get("craft-conductor", {}).get("update_check", True)),
        self_update_channel=_choice(data.get("craft-conductor", {}).get("update_channel", "stable"),
                                    UPDATE_CHANNELS, "craft-conductor.update_channel"),
        web=WebConfig(
            enabled=bool(data.get("web", {}).get("enabled", False)),
            host=str(data.get("web", {}).get("host", "127.0.0.1")),
            port=int(data.get("web", {}).get("port", 8765)),
            password=str(data.get("web", {}).get("password", "")),
            allowed_hosts=[str(x).lower() for x in data.get("web", {}).get("allowed_hosts", [])],
            tls_cert=str(data.get("web", {}).get("tls_cert", "")),
            tls_key=str(data.get("web", {}).get("tls_key", "")),
            accept_risks=_risks(data.get("web", {}).get("accept_risks", [])),
            risks_in_file=_risks(data.get("web", {}).get("accept_risks", [])),
        ),
        discord_webhook=data.get("notify", {}).get("discord_webhook", ""),
        curseforge_api_key=(data.get("curseforge", {}).get("api_key", "")
                            or os.environ.get("CRAFT_CONDUCTOR_CURSEFORGE_API_KEY", "")),
        restart_on_crash=bool(s.get("restart_on_crash", True)),
        client=_client(data.get("client", {})),
        schedule=_schedule(data.get("schedule", {})),
        tunnel_address=_tunnel(data.get("tunnel", {}).get("address", "")),
        reach_way=_reach(data.get("reach", {}).get("way", "")),
        pins=_pins(data.get("pins", {})),
        modpack=_modpack(data.get("modpack")),
        player_ping=_ping_setting(data.get("players", {})),
    )


def _ping_setting(table) -> bool:
    """``[players] ping``: on only for a real ``true`` (never "yes", 1 or text)."""
    return isinstance(table, dict) and table.get("ping") is True


TEMPLATE = """\
# Craft Conductor configuration - https://github.com/silverWRX03/craft-conductor

[server]
dir = "server"                 # server directory (world, config/, mods/, server.properties)
loader = "{loader}"            # fabric | quilt | neoforge | forge | paper | purpur | vanilla
minecraft = "{minecraft}"      # version a new server is made on, whatever its mods ("latest" = newest release the loader runs)
# loader_version = "21.1.109"  # hold the loader at this build while on that Minecraft (a modpack sets it); unset = newest
memory = "4G"
jvm_args = []                  # extra JVM flags, e.g. ["-XX:+UseZGC"]
aikar_flags = false            # Aikar's GC flags: fewer lag spikes with lots of memory (16 GB+)
find_lag = true                # when it lags with players on, find out why by itself
cpu_cores = 0                  # CPU cores it may use (0 = all; Linux and Windows)
priority = "normal"            # "low": other programs on this computer come first
startup_timeout = "10m"        # how long a boot may take before it counts as failed
stop_timeout = "2m"
restart_on_crash = true

[updates]
# latest-compatible: move to the newest release that the loader and every required mod support
# latest:            only ever move to the newest release, waiting until everything supports it
# mods-only:         never change the Minecraft version, just keep mods updated
strategy = "latest-compatible"
mod_channel = "release"        # lowest mod release channel to accept: release | beta | alpha
auto_upgrade = true            # let `craft-conductor run` apply upgrades on its own
check_interval = "6h"
warn_minutes = [10, 5, 1]      # in-game countdown before a restart
wait_for_empty = false         # postpone upgrades until nobody is online
verify_boot = true             # boot the upgraded server and roll back if it fails to start
wait_for_all_mods = true       # upgrade Minecraft only when every mod (optional ones too) supports it
remind_days = 30               # a month after a new version is out (and every month after), list the mods holding it back
rehearse = false               # before updating Minecraft by itself, try the update on a copy of the server first

[backups]
dir = "backups"
keep = 10
include = ["world", "mods", "configs", "players", "maps"]  # also "logs" and "secrets" (locked to this computer)
exclude = ["logs", "crash-reports"]
# copy_to = "/media/usb/craft-conductor-backups"   # also copy every backup here (a USB drive, a synced folder)
# copy_keep = 10
# cloud = false                # also copy every backup to the cloud connected in Craft Conductor settings
# cloud_keep = 10

[schedule]                     # cron: minute hour day-of-month month day-of-week, local time; "" = off
restart = ""                   # e.g. "0 4 * * *" = every day at 4:00 (players get the countdown first)
backup = ""                    # e.g. "0 */6 * * *" = every 6 hours
restart_when_empty = false     # skip a scheduled restart while players are online
hours_on = false               # start and stop the server by its hours (the Schedule page)
hours = []                     # e.g. ["mon 18:00-23:00", "sat 10:00-24:00"]: half hours, local time
wait_for_players = true        # when the hours end with players on, wait for them to leave...
wait_minutes = 30              # ...up to this many minutes (0-240)
backup_before_stop = true      # make a backup before the hours stop it

[java]
version = "auto"               # "auto" = whatever the Minecraft version needs, or force one, e.g. 21
auto_install = true            # download Eclipse Temurin into the shared Java folder when no Java on this computer fits
image = "jre"                  # jre | jdk
default = "java"               # a system Java to use if it is exactly the right version
# Java you installed yourself, by major version (used before downloading; Java found on this
# computer is added here when a server starts using it):
# [java.versions]
# 17 = "/usr/lib/jvm/java-17-openjdk/bin/java"
# 21 = "/usr/lib/jvm/java-21-openjdk/bin/java"

[notify]
discord_webhook = ""

# [players]
# ping = true                  # show each player's ping on the Dashboard: adds Craft Conductor's small helper mod or plugin to this server (players install nothing)

[craft-conductor]
update_check = true            # tell you when a new version of Craft Conductor is out (it never installs without asking)
update_channel = "stable"      # stable | beta (early versions: newer, less tested)

[web]
enabled = false                # or start with `craft-conductor run --web`
host = "127.0.0.1"             # only this machine (the safe default); "0.0.0.0" opens it to your network
port = 8765
password = ""                  # empty = starts as PASSWORD and you choose your own when you sign in;
                               # one typed here is replaced by its hash when Craft Conductor reads it
# allowed_hosts = ["mc.example.com"]  # host names used to reach the panel through a reverse proxy

[downloads]
# Some CurseForge authors block third-party downloads. Craft Conductor prints a link for each;
# download the file and drop it in this folder (or straight into mods/), then update again.
manual_dir = "manual-downloads"

[curseforge]
api_key = ""                   # or set CRAFT_CONDUCTOR_CURSEFORGE_API_KEY; only needed for curseforge mods

# One [[mods]] block per mod. Dependencies are resolved automatically.
# required = true  -> Minecraft upgrades wait for this mod
# required = false -> the mod is left out of an upgrade if it isn't ready, and comes back when it is
"""


def render_template(loader: str, minecraft: str) -> str:
    return TEMPLATE.format(loader=loader, minecraft=minecraft)


def mod_block(spec: ModSpec) -> str:
    ident = spec.id if spec.id.isdigit() and spec.source == "curseforge" else f'"{spec.id}"'
    channel = f'channel = "{spec.channel}"  # accepts early (unstable) builds\n' if spec.channel in CHANNELS else ""
    datapack = "datapack = true  # its datapack build, in the world's datapacks folder\n" if spec.datapack else ""
    pack = "pack = true  # from a modpack: held at the pack's file, changed only by the pack's next version\n" if spec.pack else ""
    return f'\n[[mods]]\nsource = "{spec.source}"\nid = {ident}\nrequired = {str(spec.required).lower()}\n{channel}{datapack}{pack}'


_MODS_HEADING = re.compile(r"""\s*\[\[\s*(?:mods|"mods"|'mods')\s*\]\]\s*(#.*)?$""")
_PIECES = re.compile(r""""(?:\\.|[^"\\])*"|'[^']*'|#[^\n]*|[\[\]{}\n]""")  # (a text, a comment, a bracket, a line's end)


def _mod_lines(text: str) -> list[str]:
    """craft-conductor.toml's lines, each mod in a ``[[mods]]`` block. Written by hand as ``mods = [ … ]``, they become
    blocks at the end of the file: both can't be there. A comment beside or above a mod stays with it."""
    lines = text.splitlines(keepends=True)
    if lines and not lines[-1].endswith("\n"):
        lines[-1] += "\n"
    end = next((i for i, line in enumerate(lines) if re.match(r"\s*\[", line)), len(lines))
    at, to, mods = next(((i, j, found["mods"]) for i, j, found in _statements(lines, 0, end) if "mods" in found), (0, 0, None))
    if not isinstance(mods, list) or not all(isinstance(x, dict) for x in mods):
        return lines
    above, behind, stay = [[] for _ in mods], [""] * len(mods), []
    depth = done = 0
    beside = False  # (a mod ended on this line)
    for piece in _PIECES.findall("".join(lines[at:to])):
        if piece in ("[", "{"):
            depth += 1
        elif piece in ("]", "}"):
            depth -= 1
            if piece == "}" and depth == 1:
                done, beside = done + 1, True
        elif piece == "\n":
            beside = False
        elif piece.startswith("#"):
            if depth and beside:
                behind[done - 1] = f"  {piece}"
            else:
                (above[done] if depth and done < len(mods) else stay).append(f"{piece}\n")
    lines[at:to] = stay
    for mod, before, comment in zip(mods, above, behind):
        lines += ["\n", *before, f"[[mods]]{comment}\n", *(f"{_key(k)} = {_literal(v)}\n" for k, v in mod.items())]
    return lines


def _mod_blocks(lines: list[str]) -> list[tuple[int, int, dict]]:
    """Each ``[[mods]]`` block: its first line, the one after its last value, and what it says."""
    heads = [i for i, line in enumerate(lines) if re.match(r"\s*\[", line)] + [len(lines)]
    out = []
    for i, end in zip(heads, heads[1:]):
        if _MODS_HEADING.match(lines[i]):
            values = _statements(lines, i + 1, end)
            out.append((i, values[-1][1] if values else i + 1, {k: v for _, _, found in values for k, v in found.items()}))
    return out


def _mod_at(lines: list[str], source: str, mod_id: str) -> list[tuple[int, int]]:
    return [(i, j) for i, j, mod in _mod_blocks(lines) if str(mod.get("id")) == mod_id and mod.get("source", "modrinth") == source]


def _without(lines: list[str], blocks: list[tuple[int, int]]) -> list[str]:
    """``lines`` without these mod blocks, and the empty lines under them. A comment above the next heading stays."""
    for i, j in reversed(blocks):
        while j < len(lines) and not lines[j].strip():
            j += 1
        del lines[i:j]
    return lines


@_one_edit_at_a_time
def append_mod(path: Path, spec: ModSpec) -> None:
    write_text(path, with_mod(read_text(path), mod_block(spec)))


def with_mod(text: str, block: str) -> str:
    """``text`` (a craft-conductor.toml) with this ``[[mods]]`` block (mod_block) at its end."""
    return "".join(_mod_lines(text)) + block


@_one_edit_at_a_time
def remove_mod(path: Path, source: str, mod_id: str) -> bool:
    """Remove a ``[[mods]]`` block, leaving the rest of the file (and its comments) intact."""
    text = read_text(path)
    there = bool(_mod_at(_mod_lines(text), source, mod_id))
    if there:
        write_text(path, without_mod(text, source, mod_id))
    return there


def without_mod(text: str, source: str, mod_id: str) -> str:
    lines = _mod_lines(text)
    return "".join(_without(lines, _mod_at(lines, source, mod_id)))


def mod_as_written(text: str, source: str, mod_id: str) -> str:
    """A mod's ``[[mods]]`` block as it's in ``text``, its comments with it ("": it isn't there)."""
    lines = _mod_lines(text)
    return "".join("\n" + "".join(lines[i:j]) for i, j in _mod_at(lines, source, mod_id)[:1])


def with_mods(text: str, blocks: dict[str, str], before: str = "", after: str = "") -> str:
    """``text`` with these mods (source:id -> its block, as mod_as_written gives it) on the list again, where they aren't.
    Taking them off made ``after`` of ``before``: if nothing else has changed since, they're back in their old places."""
    if before and text == after:
        return before
    for key, block in blocks.items():
        if not mod_as_written(text, *key.split(":", 1)):
            text = with_mod(text, block)
    return text


@_one_edit_at_a_time
def put_mods_back(path: Path, blocks: dict[str, str], before: str = "", after: str = "") -> None:
    """with_mods, in the file."""
    text = read_text(path)
    now = with_mods(text, blocks, before, after)
    if now != text:
        write_text(path, now)


@_one_edit_at_a_time
def set_mod_required(path: Path, source: str, mod_id: str, required: bool) -> bool:
    """Set ``required`` in a ``[[mods]]`` block in place: the rest of the block (its channel, its
    datapack, comments) and its place in the list stay as they are. False if it isn't listed."""
    lines = _mod_lines(read_text(path))
    for i, j in _mod_at(lines, source, mod_id)[:1]:
        literal = "true" if required else "false"
        for at, to, found in _statements(lines, i + 1, j):
            if "required" in found:
                indent = re.match(r"[ \t]*", lines[at])[0]
                lines[at:to] = [f"{indent}required = {literal}{_comment(''.join(lines[at:to]))}\n"]
                break
        else:  # (written by hand without it: it was required)
            lines.insert(j, f"required = {literal}\n")
        write_text(path, "".join(lines))
        return True
    return False


@_one_edit_at_a_time
def set_mods(path: Path, specs: list[ModSpec]) -> None:
    """Replace every ``[[mods]]`` block with ``specs``, keeping the rest of the file as it is."""
    lines = _mod_lines(read_text(path))
    kept = _without(lines, [(i, j) for i, j, _ in _mod_blocks(lines)])
    write_text(path, "".join(kept) + "".join(mod_block(spec) for spec in specs))


@_one_edit_at_a_time
def set_value(path: Path, table: str, key: str, literal: str) -> None:
    """Set ``key = literal`` inside ``[table]``, keeping every other line (and comment) as is."""
    write_text(path, with_value(read_text(path), table, key, literal))


def _statements(lines: list[str], start: int, end: int) -> list[tuple[int, int, dict]]:
    """Each ``key = value`` in ``lines[start:end]``: its first line, the one after its last (a list may go over
    several), and what it sets."""
    out, i = [], start
    while i < end:
        for j in range(i + 1, end + 1):
            try:
                found = tomllib.loads("".join(lines[i:j]))
                break
            except tomllib.TOMLDecodeError:
                continue
        else:  # (a mistake in it: by its name, so that setting it puts it right)
            name, j = re.match(r"\s*([A-Za-z0-9_-]+)\s*=", lines[i]), i + 1
            found = {name[1]: None} if name else {}
        if found:
            out.append((i, j, found))
        i = j
    return out


def _comment(statement: str) -> str:
    """The comment after a ``key = value`` ("": none), with the space before it."""
    statement = statement.rstrip()
    for m in re.finditer(r"\s*#", statement):
        try:
            tomllib.loads(statement[:m.start()])
        except tomllib.TOMLDecodeError:  # (a # in a text, or in the middle of a list)
            continue
        return statement[m.start():]
    return ""


def _key(name: str) -> str:
    return name if re.fullmatch(r"[A-Za-z0-9_-]+", name) else toml_string(name)


def _literal(value) -> str:
    """A value read from a TOML file, as TOML on one line."""
    if isinstance(value, dict):
        return "{" + ", ".join(f"{_key(k)} = {_literal(v)}" for k, v in value.items()) + "}"
    if isinstance(value, list):
        return "[" + ", ".join(map(_literal, value)) + "]"
    if isinstance(value, str):
        return toml_string(value)
    return str(value).lower() if isinstance(value, (bool, int, float)) else value.isoformat()


def _name(key: str) -> str:
    """A key as it's written ('"modrinth:AABB"', 21), as it's read."""
    return next(iter(tomllib.loads(f"{key} = 0")))


def _under(found, path: list[str]):
    """The value at ``path`` in what a line sets, or None."""
    for name in path:
        found = found.get(name) if isinstance(found, dict) else None
    return found


def _table(lines: list[str], table: str) -> tuple[str, int, list[tuple[int, int, dict]]] | None:
    """Where ``table`` is in ``lines``, whichever way it's written: what goes before the name of a key there, the
    line a new one goes on, and the values it has (_statements). None: it isn't there. One written as
    ``table = { … }`` becomes a line for each of its values, in its place: ``[table]`` can't be there as well."""
    def named(path: list[str]) -> str:
        return r"\s*\.\s*".join(rf"""(?:{re.escape(x)}|"{re.escape(x)}"|'{re.escape(x)}')""" for x in path)
    path = table.split(".")
    heads = [i for i, line in enumerate(lines) if re.match(r"\s*\[", line)] + [len(lines)]
    for i, end in zip(heads, heads[1:]):
        if re.match(rf"\s*\[\s*{named(path)}\s*\]\s*(#.*)?$", lines[i]):
            return "", i + 1, _statements(lines, i + 1, end)
    for n in range(len(path)):  # (above every heading; for java.versions, under [java] too)
        rest, before = path[n:], ".".join(path[n:]) + "."
        head = next((i for i in heads[:-1] if n and re.match(rf"\s*\[\s*{named(path[:n])}\s*\]\s*(#.*)?$", lines[i])), None)
        if n and head is None:
            continue
        start = head + 1 if n else 0

        def values() -> list[tuple[int, int, dict]]:
            end = next((i for i, line in enumerate(lines) if i >= start and re.match(r"\s*\[", line)), len(lines))
            return _statements(lines, start, end)
        at = None
        for m in range(1, len(rest) + 1):
            for i, j, found in values():
                own = _under(found, rest[:m])
                if isinstance(own, dict) and re.match(rf"\s*{named(rest[:m])}\s*=", lines[i]):
                    comment = _comment("".join(lines[i:j])).strip()
                    rows = [comment] * bool(comment) + [f"{'.'.join(rest[:m])}.{_key(k)} = {_literal(v)}" for k, v in own.items()]
                    lines[i:j] = [f"{x}\n" for x in rows]
                    at = i + len(rows)
                    break
        mine = [(i, j, own) for i, j, found in values() if isinstance(own := _under(found, rest), dict)]
        if mine or at is not None:
            return before, mine[-1][1] if mine else at, mine
    return None


def with_value(text: str, table: str, key: str, literal: str) -> str:
    """``text`` (a craft-conductor.toml) with ``key = literal`` inside ``[table]``, or where that table is when it's
    written by hand as ``table = { … }`` or ``table.key = …``. ``key`` as it's written there (a pin's in quotes)."""
    lines = text.splitlines(keepends=True)
    where = _table(lines, table)
    if where is None:
        return text + "\n" * (bool(text) and not text.endswith("\n")) + f"\n[{table}]\n{key} = {literal}\n"
    before, at, values = where
    own = _name(key)
    there = [(i, j) for i, j, found in values if own in found]
    name, comment = f"{before}{key} = ", ""
    if there:
        at, end = there[0]
        comment = _comment("".join(lines[at:end]))
        if m := re.match(rf"\s*{re.escape(before + key)}\s*=[ \t]*", lines[at]):  # (indented as it was)
            name = m[0]
    for i, j in reversed(there):
        del lines[i:j]
    if lines and at == len(lines) and not lines[-1].endswith("\n"):
        lines[-1] += "\n"
    lines.insert(at, f"{name}{literal}{comment}\n")
    return "".join(lines)


@_one_edit_at_a_time
def set_values(path: Path, table: str, literals: dict[str, str]) -> None:
    """``set_value`` for several keys that only mean something together: all of them are saved, or none."""
    text = read_text(path)
    for key, literal in literals.items():
        text = with_value(text, table, key, literal)
    write_text(path, text)


@_one_edit_at_a_time
def unset_value(path: Path, table: str, key: str) -> bool:
    """Remove ``key = ...`` from ``[table]`` (every other line, and comment, stays). False if it wasn't there."""
    text = read_text(path)
    new = without_value(text, table, key)
    if new != text:
        write_text(path, new)
    return new != text


@contextlib.contextmanager
def ready_values(literals: dict[Path, str | None], table: str, key: str):
    """``set_value`` (None: ``unset_value``) in several files, written beside each of them here: a full disk stops it now.
    Gives what puts them all in place, which takes no more room: the files where that didn't work."""
    def edited(path: Path) -> tuple[str, str]:
        text, literal = read_text(path), literals[path]
        return text, without_value(text, table, key) if literal is None else with_value(text, table, key, literal)

    def put() -> list[Path]:
        failed = []
        for path, (text, tmp, target) in ready.items():
            try:
                with _edit_lock:
                    if read_text(path) == text:
                        _put_in_place(tmp, target)
                    else:  # (something else was set in it meanwhile)
                        write_text(path, edited(path)[1])
            except (OSError, ConfigError) as e:
                log.warning("couldn't change %s: %s", path, e)
                failed.append(path)
        return failed
    ready: dict[Path, tuple[str, Path, Path]] = {}
    try:
        for path in literals:
            text, new = edited(path)
            if new != text:
                ready[path] = (text, *_write_beside(path, new))
        yield put
    finally:
        for _, tmp, _ in ready.values():
            tmp.unlink(missing_ok=True)


def without_value(text: str, table: str, key: str) -> str:
    lines = text.splitlines(keepends=True)
    where = _table(lines, table)
    there = [(i, j) for i, j, found in where[2] if _name(key) in found] if where else []
    for i, j in reversed(there):
        del lines[i:j]
    return "".join(lines) if there else text


def rewrite(path: Path, change) -> None:
    """Change craft-conductor.toml with ``change`` (its text -> the new one), which may take a while: done over again when
    something else was set in it meanwhile, so nothing is lost and nothing waits."""
    while True:
        text = read_text(path)
        new = change(text)
        with _edit_lock:
            if read_text(path) == text:
                if new != text:
                    write_text(path, new)
                return


def hold_loader(path: Path, build: str) -> None:
    """Hold the loader at a modpack's build (``[server] loader_version``); "" lets it take the newest."""
    if build:
        set_value(path, "server", "loader_version", json.dumps(build))
    else:
        unset_value(path, "server", "loader_version")
