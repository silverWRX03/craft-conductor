"""Several Minecraft servers in one craft-conductor, run from the web UI: what `craft-conductor start` opens.

The hub never starts a server on its own; each one waits for its Start button.
Servers live in ``<home>/servers/<id>/`` (each an ordinary craft-conductor folder with its
own craft-conductor.toml), plus ``<home>`` itself if it holds a server from craft-conductor 0.1-0.3,
plus any other folder you started craft-conductor in. ``craft-conductor run`` still runs one server
the old way (and starts it); the web UI treats that as a hub with one server.
"""

from __future__ import annotations

import collections
import json
import logging
import os
import tomllib
import re
import secrets
import shutil
import signal
import stat
import sys
import threading
import time
import unicodedata
from pathlib import Path
from typing import Callable

from . import config as configmod, private, rollback, selfupdate, servericon, setup as setupmod
from .config import ConfigError, WebConfig
from .daemon import (CLOSE_WAIT, Daemon, SELF_CHECK_INTERVAL, STILL_RUNNING, current_server, drop_pid, note_pid, noted_pid,
                     register_dump_signal, running_pid, set_current_server)
from .http import HttpClient
from .clientpack import client_dir
from .loaders import mods_folder
from .manager import Manager
from .removal import rmtree

log = logging.getLogger(__name__)

SERVERS_DIR = "servers"
HUB_FILE = "hub.json"
HOME_ID = "main"           # the server kept directly in the home folder (craft-conductor 0.1-0.3)
START_AFTER_UPDATE = "start_after_update"  # hub.json: the servers to start again after Craft Conductor updates
# What each part of hub.json is (Hub._hub_file).
HUB_FILE_KINDS = {"extra": list, "hidden": list, "hand_folders": list, "share": dict, "upnp": dict, "discord": dict,
                  "web": dict, "self_update": dict, "locations": dict, "guide": dict, START_AFTER_UPDATE: dict, "copy_owners": dict,
                  "taken_up": dict, "deleting": dict}
SCAN_EVERY = 5.0
STILL_ARRIVING = ("Its files are still being copied into its folder, or another program is writing in it. "
                  "It can be used here once that has been quiet for a moment.")
LEFT_RUNNING_HERE = ("Its Minecraft is still running from before: Craft Conductor was closed before it could stop it. Stop saves "
                     "its world and ends it.")
NOTICES_KEPT, NOTICE_CHARS = 50, 8000  # the servers' messages kept for the bell (the page keeps its own copy)


def hub_pid_path(home: Path) -> Path:
    return home / configmod.STATE_DIR / "hub.pid"


def hub_stop_path(home: Path) -> Path:
    return home / configmod.STATE_DIR / "hub-stop-requested"


def hub_panel_path(home: Path) -> Path:
    """The control panel's address while Craft Conductor runs (its port can differ from the usual one)."""
    return home / configmod.STATE_DIR / "panel-url"


def running_panel(home: Path) -> str | None:
    """The address of the control panel a running Craft Conductor listens on, if it said."""
    try:
        url = hub_panel_path(home).read_text(encoding="utf-8").strip()
    except OSError:
        return None
    return url if re.fullmatch(r"https?://[A-Za-z0-9.\[\]:-]{1,260}:\d{1,5}/", url) else None


def running_hub(home: Path) -> int | None:
    pid = noted_pid(hub_pid_path(home))
    return pid if pid != os.getpid() else None


def receive(handler, dest: Path, max_bytes: int) -> Path:
    """Stream a request body into ``dest`` (atomically)."""
    length = int(handler.headers.get("Content-Length") or 0)
    if not 0 < length <= max_bytes:
        raise ValueError("the file is empty or too large")
    dest.parent.mkdir(parents=True, exist_ok=True)
    handler._body_read = True  # (an error now doesn't try to read it again)
    tmp = dest.with_name(f".{dest.name}.part")
    try:
        with open(tmp, "wb") as out:
            remaining = length
            while remaining:
                chunk = handler.rfile.read(min(1 << 16, remaining))
                if not chunk:
                    raise ValueError("the upload was interrupted")
                out.write(chunk)
                remaining -= len(chunk)
        private.replace(tmp, dest)
    finally:
        tmp.unlink(missing_ok=True)
    return dest


def port_free(port: int) -> bool:
    """Whether nothing on this computer is listening on a TCP port."""
    import socket
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        try:
            s.bind(("0.0.0.0", port))
            return True
        except OSError:
            return False


def slugify(name: str) -> str:
    """The id (and folder name) of a new server made from its name: accented letters keep their letter
    ("Rückkehr Café" is ``ruckkehr-cafe``, not ``r-ckkehr-caf``, #287)."""
    plain = "".join(c for c in unicodedata.normalize("NFKD", name.lower()) if not unicodedata.combining(c))
    return re.sub(r"[^a-z0-9]+", "-", plain).strip("-")[:40] or "server"


def _folder_id(name: str) -> str:
    """The id of a server folder added from elsewhere, worked out from its folder name each time it's
    found. Kept as before (letters outside a-z dropped): people's access to a server is kept by its id."""
    return re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")[:40] or "server"


def read_hub_file(state_dir: Path, strict: bool = False) -> dict:
    """hub.json, with any part of the wrong kind left out (as if it weren't there): one damaged or
    edited by hand stopped Craft Conductor (``"extra": 5``) or every page (``"share": null``).
    Read without a Hub too (uninstall.py). ``strict``: a file that's there but can't be opened
    raises OSError instead of reading as empty (before writing it back, so it isn't emptied)."""
    try:
        data = json.loads(private.read_text(state_dir / HUB_FILE))
    except FileNotFoundError:
        return {}
    except OSError:
        if strict:
            raise
        return {}
    except ValueError:
        return {}
    if not isinstance(data, dict):
        return {}
    for key, kind in HUB_FILE_KINDS.items():
        if key in data and not isinstance(data[key], kind):
            del data[key]
    if "copy_owners" in data:
        data["copy_owners"] = {k: v for k, v in data["copy_owners"].items() if isinstance(v, str)}
    return data


def extra_roots(data: dict) -> list[Path]:
    """The server folders added from elsewhere (hub.json ``extra``)."""
    return [Path(p) for p in data.get("extra", []) if isinstance(p, str)]


def discover_servers(home: Path, data: dict, servers: Path) -> dict[str, Path]:
    """The servers Craft Conductor manages, by id: the one kept in the home folder itself, each in the
    servers folder, and each added from elsewhere (hub.json ``extra``), but not the hidden ones."""
    found: dict[str, Path] = {}
    hidden = {Path(p) for p in data.get("hidden", []) if isinstance(p, str)}
    if (home / configmod.CONFIG_NAME).exists() and home not in hidden:
        found[HOME_ID] = home
    if servers.is_dir():
        for d in sorted(servers.iterdir()):
            if (d / configmod.CONFIG_NAME).exists() and d.name not in found and d.resolve() not in hidden:
                found[d.name] = d
    for root in extra_roots(data):
        if (root / configmod.CONFIG_NAME).exists() and root not in found.values() and root not in hidden:
            sid, n = _folder_id(root.name), 2
            while sid in found:
                sid, n = f"{_folder_id(root.name)}-{n}", n + 1
            found[sid] = root
    return found


def _folder_mark(root: Path) -> int:
    """Which folder it is: one that was deleted and copied in again has another."""
    try:
        return os.stat(root).st_ino
    except OSError:
        return 0


def _runs(d: Daemon) -> bool:
    """The server runs: started here, or left running by an earlier Craft Conductor (leftover.py)."""
    return bool(d.proc and d.proc.running) or d.left_running() is not None


def _stopped_on_purpose(d: Daemon | None) -> bool:
    """Its server was stopped last: with Stop, with "stop" in its console or the game (#626), or at the end of its hours.
    Not one that crashed, nor one that only stops because Craft Conductor closes."""
    if d is None or d.proc is None:
        return False
    crashed = d.crashed_at is not None and d.crashed_at > (d.started_at or 0)
    return d.proc.typed_stop.by is not None or not d.want_running and not crashed


def _shown(path: str | Path, tops: list[Path]) -> str:
    """A file that's about to be deleted, as it's said: by its place in the server's folder, not on this computer."""
    path = Path(path)
    return next((str(path.relative_to(top.parent)) for top in tops if path == top or top in path.parents), path.name)


def _held_words(path: Path, tops: list[Path]) -> str:
    if path.is_dir():
        return (f"nothing was deleted: the folder {_shown(path, tops)} is open in another program (a command window, say). "
                "Close it, then try again.")
    return f"nothing was deleted: {_shown(path, tops)} is open in another program. Close it there, then try again."


def _refuse_if_held(going: list[Path]) -> None:
    """Nothing is deleted while Windows would stop halfway, at a file that another program has open (#756)."""
    from . import removal
    path = removal.held(going, wait=3)
    if path is not None:
        raise RuntimeError(_held_words(path, going))


def rehearsing(d: Daemon) -> bool:
    """An update being tried on a copy of the server (rehearsal.py): not one of its jobs, but its copy
    runs from inside the server's folder."""
    return d.rehearsal is not None and d.rehearsal.state == "running"


def _backups_dir(path: Path) -> str | None:
    """What a craft-conductor.toml says for [backups] dir (None when it says nothing)."""
    try:
        value = tomllib.loads(configmod.read_text(path)).get("backups", {}).get("dir")
    except (OSError, ValueError):
        return None
    return value if isinstance(value, str) else None


def put_tomls(tomls: dict) -> bool:
    """Set what servers' craft-conductor.toml says for [backups] dir, where it isn't that already (a move undone, or
    finished). False: one of them couldn't be written now."""
    ok = True
    for path, literal in tomls.items():
        try:
            if not Path(path).exists() or _backups_dir(Path(path)) == literal:
                continue
            if literal is None:
                configmod.unset_value(Path(path), "backups", "dir")
            else:
                configmod.set_value(Path(path), "backups", "dir", configmod.toml_string(literal))
        except ConfigError as e:  # (a mistake in it: its owner's to put right)
            log.warning("couldn't set the backups folder in %s: %s", path, e)
        except OSError as e:
            log.warning("couldn't set the backups folder in %s: %s", path, e)
            ok = False
    return ok


class Hub:
    def __init__(self, home: Path, make_manager: Callable[[configmod.Config], Manager] | None = None,
                 http: HttpClient | None = None, tick: float = 2.0):
        self.home = home.resolve()
        self.http = http or HttpClient()
        self.make_manager = make_manager or (lambda cfg: Manager(cfg, http=self.http, echo=False))
        self.tick = tick
        self._start_state()
        self._web = self._load_web()
        self._apply_curseforge_key()

    @classmethod
    def single(cls, daemon: Daemon) -> Hub:
        """`craft-conductor run --web`: a hub view of one server run the classic way."""
        hub = cls.__new__(cls)
        hub.home = daemon.m.config.root
        hub.http = daemon.m.http
        hub.make_manager = lambda cfg: Manager(cfg, http=hub.http, echo=False)
        hub.tick = daemon.tick
        hub._start_state()  # (everything a hub keeps: the same as __init__'s, so no route meets a missing one)
        hub._single = daemon
        hub.updater = daemon.updater
        hub.daemons = {HOME_ID: daemon}
        daemon.m.notifier.listeners.append(lambda message: hub.keep_notice(HOME_ID, message))  # (its messages for the bell too, #241)
        hub.stop_requested = daemon.stop_requested
        hub.web_port_chosen = True  # (`craft-conductor run`: its craft-conductor.toml says the port)
        return hub

    def _start_state(self) -> None:
        """What every hub keeps while it runs: set by __init__ and by single() alike (a field only one of
        them set made the other's routes fail)."""
        self.trials: dict = {}  # test boots (trial.Trial) by id
        self.setup_checks: dict = {}  # the setup page's file checks (filecheck.for_setup) by what was checked
        self.previews: dict = {}  # map previews (preview.Preview) by id
        self._push = None  # phone notifications (the installed app): see the push property
        self.gallery = None  # the last seed gallery (preview.Gallery)
        self.map_session = None  # the last previewed world, to explore (preview.MapSession)
        self._upnp_lock = threading.Lock()
        #: ports lent to throwaway servers (a mod test, a map preview) until they're released, or for
        #: HOLD_PORT seconds: picked long before Java binds them, two at once could get the same (#163)
        self._held_ports: dict[int, float] = {}
        self._held_lock = threading.Lock()
        self._upnp_status: dict | None = None
        self._gateway, self._gateway_at = None, 0.0
        self.join_requests: dict[str, list[dict]] = {}  # friends asking to be let in, by server
        self._status_lock = threading.Lock()  # the Discord status message
        self._status_sent, self._status_at = None, 0.0
        self.discord_bot = None  # Whitelist through Discord, while it's on (discordbot.WhitelistBot)
        self._cloud = None  # backups in the cloud (cloud.Cloud): see the cloud property
        from . import backup
        backup.to_cloud = lambda root, archive, keep: self.cloud.queue(root, archive, keep)
        backup.moved_owners = lambda: read_hub_file(self.state_dir, strict=True).get("copy_owners", {})
        self._health = None      # warnings about this computer (health.Health): see the health property
        self._health_lock = threading.Lock()
        self._request_times: dict[str, float] = {}
        self._requests_lock = threading.Lock()
        self.checks: dict = {}  # quick mod checks running in the background (trial.CheckJob) by id
        self._single: Daemon | None = None
        self.daemons: dict[str, Daemon] = {}
        self._threads: dict[str, threading.Thread] = {}
        self.problems: dict[str, dict] = {}      # servers that can't be run here, and why
        self._arriving: dict[str, Path] = {}     # new folders in the servers folder that aren't all there yet (_wait_for_copy)
        #: the servers' messages (what goes to Discord and phones), newest last, for the owner's bell (#241)
        self.notices: collections.deque[dict] = collections.deque(maxlen=NOTICES_KEPT)
        self._notice_lock = threading.Lock()  # (its own: _lock is held through a whole server create)
        self.stop_requested = threading.Event()
        self.closing = False  # (nothing is started any more)
        self._stop_signal = False
        self.restart_requested = False
        self.uninstalling = False  # (Uninstall Craft Conductor… under way: the loop does nothing more, web.py)
        self.updater = selfupdate.Updater()  # where this copy stands with its own update (one source for everything)
        self.open_browser = False
        self.ui = None
        self.share = None           # the share server for friends' downloads, while one is switched on
        self.share_error: str | None = None
        self._share_lock = threading.Lock()
        self._lock = threading.RLock()
        self._hub_lock = threading.RLock()  # hub.json: one change at a time (see _update_hub_file)

    # --------------------------------------------------------- settings
    @property
    def is_single(self) -> bool:
        return self._single is not None

    @property
    def root(self) -> Path:
        return self.home

    @property
    def state_dir(self) -> Path:
        return self._single.m.config.state_dir if self._single else self.home / configmod.STATE_DIR

    @property
    def web(self) -> WebConfig:
        return self._single.m.config.web if self._single else self._web

    def _hub_file(self) -> dict:
        """hub.json, with any part of the wrong kind left out (read_hub_file)."""
        return read_hub_file(self.state_dir)

    def _update_hub_file(self, change: Callable[[dict], object]) -> object:
        """Change hub.json: read it, let ``change`` edit what's in it, write it back, all as one step,
        so two changes at once (a page saving a setting while the router forwarding, which waits for
        the router, writes down its ports) never undo each other. Nothing is written if ``change``
        raises. Returns what ``change`` returned. Slow work (network) goes before or after, never in it."""
        with self._hub_lock:
            data = read_hub_file(self.state_dir, strict=True)  # (one that couldn't be read isn't emptied)
            result = change(data)
            self._save_hub_file(data)
            return result

    def _save_hub_file(self, data: dict) -> None:
        self.state_dir.mkdir(parents=True, exist_ok=True)
        # (this account's only: it can hold the CurseForge key and the Discord bot token)
        private.write_text(self.state_dir / HUB_FILE, json.dumps(data, indent=2) + "\n")

    def _load_web(self) -> WebConfig:
        """Control panel settings: hub.json, else the [web] of a server kept in the home folder."""
        web = WebConfig()
        legacy = self.home / configmod.CONFIG_NAME
        if legacy.exists():
            try:
                old = configmod.load(self.home).web
                web = WebConfig(host=old.host, port=old.port, password=old.password,
                                allowed_hosts=list(old.allowed_hosts), risks_in_file=list(old.risks_in_file))
            except ConfigError:
                pass
        saved = self._hub_file().get("web", {})
        # The control panel's port was chosen (not the usual one): it's kept even when it's taken.
        self.web_port_chosen = web.port != WebConfig().port or (isinstance(saved, dict) and "port" in saved)
        if isinstance(saved, dict):
            web.host = str(saved.get("host", web.host))
            web.port = int(saved.get("port", web.port))
            web.password = str(saved.get("password", web.password))
            web.allowed_hosts = [str(x).lower() for x in saved.get("allowed_hosts", web.allowed_hosts)]
            web.tls_cert = str(saved.get("tls_cert", web.tls_cert))
            web.tls_key = str(saved.get("tls_key", web.tls_key))
            chosen = saved.get("accept_risks", [])  # (Craft Conductor settings → Advanced)
            chosen = configmod._risks(chosen if isinstance(chosen, list) else [])
            web.accept_risks = [x for x in configmod.RISKS if x in {*chosen, *web.risks_in_file}]
            if saved.get("password"):
                from . import webauth
                if not webauth.is_hashed(web.password):  # (typed into hub.json: kept there as its hash)
                    hashed = webauth.hash_password(web.password)
                    self._update_hub_file(lambda data: data.setdefault("web", {}).update(password=hashed))
                    web.password = hashed
        web.accept_risks = web.accept_risks or list(web.risks_in_file)
        web.enabled = True
        return web

    def save_web(self, **changes) -> None:
        """Remember control panel settings (they apply the next time craft-conductor starts)."""
        self._update_hub_file(lambda data: data.setdefault("web", {}).update(changes))
        for key, value in changes.items():  # what's configured now (the running panel keeps its address)
            if hasattr(self.web, key):
                setattr(self.web, key, value)

    # ------------------------------------------------------- CurseForge
    def curseforge_key(self) -> str:
        """The CurseForge API key: saved in craft-conductor settings, or CRAFT_CONDUCTOR_CURSEFORGE_API_KEY."""
        return str(self._hub_file().get("curseforge_api_key") or os.environ.get("CRAFT_CONDUCTOR_CURSEFORGE_API_KEY", ""))

    def _apply_curseforge_key(self) -> None:
        # Servers read CRAFT_CONDUCTOR_CURSEFORGE_API_KEY when their craft-conductor.toml has no key of its own.
        key = self._hub_file().get("curseforge_api_key")
        if key:
            os.environ["CRAFT_CONDUCTOR_CURSEFORGE_API_KEY"] = key

    def save_curseforge_key(self, key: str) -> None:
        """Check a key with CurseForge, then use it everywhere (empty removes it)."""
        from .mods import curseforge as cf
        key = key.strip()
        if key:
            if not re.fullmatch(r"[A-Za-z0-9$./_+=-]{20,120}", key):
                raise ConfigError("that doesn't look like a CurseForge API key")
            try:
                # (never a remembered answer: that was for whichever key asked before)
                self.http.get_json(f"{cf.API}/games/{cf.MINECRAFT_GAME_ID}", headers={"x-api-key": key}, cache=False)
            except Exception as e:
                raise ConfigError(f"CurseForge didn't accept that key ({e})") from None

        def change(data: dict) -> None:
            if key:
                data["curseforge_api_key"] = key
            else:
                data.pop("curseforge_api_key", None)
        self._update_hub_file(change)
        if key:
            os.environ["CRAFT_CONDUCTOR_CURSEFORGE_API_KEY"] = key
        else:
            os.environ.pop("CRAFT_CONDUCTOR_CURSEFORGE_API_KEY", None)
            cf.use_bundled_key()  # back to the built-in one, if this build has one
        for d in list(self.daemons.values()):
            try:
                d.m.reload_config()
            except Exception as e:
                log.warning("couldn't reload a server's settings: %s", e)

    # ---------------------------------------------------------- Discord
    def discord(self):
        """The Discord bot for posting invites, or None if none is set up."""
        from .discord import Discord
        token = str(self._hub_file().get("discord", {}).get("token") or "")
        return Discord(self.http, token) if token else None

    def discord_settings(self) -> dict:
        d = self._hub_file().get("discord", {})
        bot = d.get("bot") if isinstance(d.get("bot"), dict) and isinstance(d["bot"].get("id"), str) else None
        return {"set": bool(d.get("token")), "bot": bot, "guild": d.get("guild", ""), "channel": d.get("channel", ""),
                "status_channel": d.get("status_channel", "")}

    def set_discord_status(self, channel: str) -> None:
        """Keep a live status message in this channel ("" stops it)."""
        from .discord import SNOWFLAKE
        if channel and not SNOWFLAKE.fullmatch(channel):
            raise ValueError("that isn't a Discord channel")

        def change(data: dict) -> None:
            if "discord" not in data:
                raise ValueError("add a Discord bot first")
            data["discord"]["status_channel"] = channel
            data["discord"].pop("status_message", None)
        self._update_hub_file(change)
        self._status_sent = None
        if channel:
            threading.Thread(target=self.discord_status, daemon=True, name="discord-status").start()

    STATUS_REFRESH = 600  # post the same status again at most this often (the "updated" time)

    def discord_status(self, off: bool = False) -> None:
        """Bring the live status message up to date: edit it when something changed (state,
        players), post a new one if it was deleted. Quietly does nothing without a bot or channel."""
        from .discord import DiscordError, MessageGone, status_embed
        if not (self._status_lock.acquire(timeout=10) if off else self._status_lock.acquire(blocking=False)):
            return  # (one update at a time; the closing one waits for a running one)
        try:
            data = self._hub_file()
            d = data.get("discord", {})
            channel, bot = d.get("status_channel"), self.discord()
            if not channel or bot is None:
                return
            embed = status_embed(self.summary(), (self.share_settings().get("address") or "").strip(), off=off)
            sig = json.dumps(embed, sort_keys=True)
            if sig == self._status_sent and time.monotonic() - self._status_at < self.STATUS_REFRESH and not off:
                return
            embed["timestamp"] = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
            try:
                if d.get("status_message"):
                    bot.edit(channel, d["status_message"], "", embed)
                else:
                    raise MessageGone()
            except MessageGone:
                msg = bot.post(channel, "", embed)

                def remember(data: dict) -> None:
                    if isinstance(data.get("discord"), dict):  # (unless the bot was removed meanwhile)
                        data["discord"]["status_message"] = msg["id"]
                self._update_hub_file(remember)
            self._status_sent, self._status_at = sig, time.monotonic()
        except (DiscordError, OSError) as e:
            log.warning("couldn't update the Discord status message: %s", e)
        finally:
            self._status_lock.release()

    def save_discord_token(self, token: str) -> dict | None:
        """Check a bot token with Discord and keep it (empty removes it). Returns the bot."""
        from .discord import Discord, check_token
        if not token.strip():
            self._update_hub_file(lambda data: data.pop("discord", None))
            return None
        token = check_token(token)
        bot = Discord(self.http, token).me()  # (asked before hub.json is opened: it takes a moment)
        self._update_hub_file(lambda data: data.__setitem__("discord", {"token": token, "bot": bot}))
        return bot

    # ------------------------------------------- Whitelist through Discord
    def discord_whitelist(self) -> dict:
        w = self._hub_file().get("discord", {}).get("whitelist")
        w = w if isinstance(w, dict) else {}
        bot = self.discord_bot
        return {"enabled": bool(w.get("enabled")), "mode": w.get("mode", "ask"), "role": w.get("role", ""),
                "status": bot.status() if bot else None}

    def set_discord_whitelist(self, enabled: bool, mode: str = "ask", role: str = "") -> None:
        from .discordbot import check_settings
        mode, role = check_settings(mode, role)

        def change(data: dict) -> None:
            if "discord" not in data:
                raise ValueError("add a Discord bot first")
            data["discord"]["whitelist"] = {"enabled": bool(enabled), "mode": mode, "role": role}
        self._update_hub_file(change)
        old, self.discord_bot = self.discord_bot, None
        if old is not None:
            old.close()
            if not enabled:
                threading.Thread(target=old.unregister, daemon=True, name="discord-commands").start()
        self.sync_discord_bot()

    def sync_discord_bot(self) -> None:
        """Start or stop the bot to match the settings; keep /whitelist's server list current."""
        from .discordbot import WhitelistBot
        d = self._hub_file().get("discord", {})
        w = d.get("whitelist", {})
        want = bool(w.get("enabled") and d.get("token")) and not self.is_single
        bot = self.discord_bot
        if not want:
            if bot is not None:
                bot.close()
                self.discord_bot = None
            return
        if bot is None or bot.token != d["token"] or (bot.state == "stopped" and bot.stop.is_set()):
            if bot is not None:
                bot.close()
            bot = self.discord_bot = WhitelistBot(self, d["token"], w)
            bot.start()
        else:
            bot.settings = w
            if bot.state == "connected":
                bot.register()

    def summary_for_discord(self) -> list[dict]:
        """The Minecraft servers /whitelist can pick from (ones that are set up)."""
        from .properties import read_properties, server_name
        out = []
        for sid, d in list(self.daemons.items()):
            if d.setup_pending:
                continue
            motd = server_name(read_properties(d.m.server_dir / "server.properties"), sid)
            out.append({"id": sid, "name": motd})
        return out

    @staticmethod
    def reading_players(d: Daemon) -> bool:
        """Whether a change to the server's player lists has to wait: it's starting, or stopped with a job that
        may start it. Minecraft reads the files early in its start, so a change made in them now is missed (#597)."""
        return d.state == "starting" or (d.state == "stopped" and bool(d.job))

    def left_running(self, sid: str) -> bool:
        """The server's Minecraft was left running by an earlier Craft Conductor (leftover.py)."""
        d = self.daemons.get(sid)
        return d is not None and d.left_running() is not None

    def whitelist_from_discord(self, sid: str, name: str, who: str) -> str:
        """Let in someone who asked with /whitelist (in "Let them in" mode). PlayerError: they weren't."""
        from .players import PlayerError, Players
        d = self.daemons[sid]
        if self.reading_players(d):
            raise PlayerError("the server is starting; try again in a moment")
        running = d.state == "running"
        message = Players(d.m.server_dir, d.m.http, d.send_command if running else None,
                         d.ask_command if running else None).act("whitelist-add", name)
        self.answer_join_request(sid, name)
        log.info("%s let themselves into %s through Discord (%s)", name, sid, who)
        d.m.notifier.send(f"{name} was let in through Discord (/whitelist, by {who}).")
        return message

    def remember_discord_channel(self, guild: str, channel: str) -> None:
        def change(data: dict) -> None:
            if "discord" in data:
                data["discord"].update(guild=guild, channel=channel)
        self._update_hub_file(change)

    # ---------------------------------------------------------- sharing
    # ------------------------------------------------ mod conflict memory
    def share_conflicts(self) -> bool:
        """Whether mod conflicts that "Find which mods break it" finds are shared (conflicts.py)."""
        return bool(self._hub_file().get("share_conflicts")) and not self.is_single

    def set_share_conflicts(self, on: bool) -> None:
        self._update_hub_file(lambda data: data.__setitem__("share_conflicts", bool(on)))

    @property
    def known_conflicts(self):
        if getattr(self, "_known", None) is None:
            from .conflicts import Known
            self._known = Known(self.state_dir, self.http)
        return self._known

    def share_settings(self) -> dict:
        """Friends' downloads: the share server's port, and the address friends use (blank = the
        address they opened the invite with)."""
        from .share import DEFAULT_PORT
        s = self._hub_file().get("share", {}) if not self.is_single else {}
        port = s.get("port")  # (one that isn't a port, in a hub.json edited by hand: the usual one)
        port = port if isinstance(port, int) and not isinstance(port, bool) and 0 < port < 65536 else DEFAULT_PORT
        address = s.get("address")
        return {"port": port, "address": address if isinstance(address, str) else ""}

    def save_share(self, port: int, address: str) -> None:
        # (a playit.gg tunnel for the downloads, kept here before, needs a paid plan: no longer offered)
        self._update_hub_file(lambda data: data.__setitem__("share", {"port": port, "address": address}))
        self.update_share(restart=True)
        if address:
            self.whitelist_when_reachable("a public address is set in Sharing with friends")

    def update_share(self, restart: bool = False) -> None:
        """Run the share server while any server has its friend download switched on, with a link
        that still works (it's reachable from the internet: closed when there's nothing to share)."""
        if self.is_single:
            return
        from .share import ShareServer
        with self._share_lock:
            now = time.time()
            wanted = any(d.m.config.client.link_works(now) for d in list(self.daemons.values()))
            port = self.share_settings()["port"]
            was = self.share.port if self.share else None
            if self.share and (not wanted or restart or self.share.port != port):
                self.share.stop()
                self.share = None
                if not wanted:
                    log.info("no invite link works any more, so friends' downloads stopped (port %s closed)", was)
            if wanted and self.share is None:
                server = ShareServer(self, port)
                try:
                    server.start()
                    self.share, self.share_error = server, None
                except (OSError, ValueError) as e:  # (ssl.SSLError is an OSError)
                    self.share_error = f"port {port} is busy ({e.strerror or e}); pick another in Craft Conductor settings"
                    log.warning("couldn't start sharing: %s", self.share_error)
            now_port = self.share.port if self.share else None
        if now_port != was and self.upnp_settings()["enabled"]:
            # The router forwards the download port only while a link works: taken back (or
            # asked for again) now, not at the next half-hourly renewal.
            threading.Thread(target=self.upnp_sync, daemon=True, name="upnp").start()

    def share_fingerprint(self) -> str:
        """The share server's certificate fingerprint (it goes in every invite)."""
        if self.share and self.share.fingerprint:
            return self.share.fingerprint
        if not getattr(self, "_fingerprint", None):  # sharing is off: make/read the certificate once
            from . import tlscert
            self._fingerprint = tlscert.ensure(self.state_dir / "tls")[2]
        return self._fingerprint

    PUBLIC_IP_SERVICES = ("https://api.ipify.org?format=json", "https://api64.ipify.org?format=json",
                          "https://ifconfig.co/json")

    def public_ip(self) -> str:
        """This network's IPv4 address on the internet, as other sites see it. Never an IPv6 one: the friends' download
        only listens on IPv4 (#720). Asked anew each time: it may have changed a moment ago (#829)."""
        import ipaddress
        errors, ipv6 = [], False
        for url in self.PUBLIC_IP_SERVICES:
            try:
                ip = str(self.http.get_json(url, headers={"Accept": "application/json"}, cache=False).get("ip", "")).strip()
                addr = ipaddress.ip_address(ip)
            except Exception as e:
                errors.append(str(e))
                continue
            if addr.is_global and addr.version == 4:
                return str(addr)
            ipv6 = ipv6 or addr.version == 6
        if ipv6:
            raise RuntimeError("couldn't find your IPv4 address, only an IPv6 one, which friends can't use here; "
                               "type the IPv4 address in under Craft Conductor settings → Sharing")
        raise RuntimeError("couldn't find your public address (" + (errors[-1] if errors else "no answer") + "); "
                           "check the internet connection, or type it in under Craft Conductor settings → Sharing")

    def share_status(self) -> dict:
        from .cli import lan_ip
        return {**self.share_settings(), "running": bool(self.share), "error": self.share_error, "lan_ip": lan_ip()}

    # ---------------------------------------------------------- servers
    def _extra_roots(self) -> list[Path]:
        return extra_roots(self._hub_file())

    def add_folder(self, root: Path) -> None:
        """Also list a server folder that lives somewhere else (e.g. where craft-conductor was started)."""
        root = root.resolve()
        if root == self.home or root.parent == self.servers_dir or root in self._extra_roots():
            return
        # It joins the list: its backups go where the others' do, when a backups folder was chosen (#302).
        # Done before it's listed, so an open control panel never picks it up with its own folder.
        if self.backups_location is not None and (root / configmod.CONFIG_NAME).exists():
            try:
                if self._backups_literal(configmod.load(root)) in (None, "backups"):
                    found = self.discover()
                    sid, n = _folder_id(root.name), 2
                    while sid in found:
                        sid, n = f"{_folder_id(root.name)}-{n}", n + 1
                    self._imported_backups(root, sid)
            except (ConfigError, OSError, ValueError) as e:
                log.warning("%s keeps its backups in its own folder: %s", root, e)

        def change(data: dict) -> None:
            extra = [p for p in data.get("extra", []) if isinstance(p, str)]
            if str(root) not in extra:
                data["extra"] = extra + [str(root)]
        self._update_hub_file(change)

    def discover(self) -> dict[str, Path]:
        return discover_servers(self.home, self._hub_file(), self.servers_dir)

    def scan(self) -> None:
        """Pick up new server folders, and restart the manager of any server whose manager stopped."""
        if self.is_single or getattr(self, "_scan_paused", False):  # (not while servers are being moved)
            return
        with self._lock:
            found = self.discover()
            waiting = {sid: root for sid, root in found.items() if sid not in self._arriving and not self._managed(sid)}
            # (with no server yet it's written down too: or else the first one that's copied in counts as an earlier version's.
            # Not while the drive they're on is away.)
            first = not self._looked and self.servers_dir.parent.is_dir()
            known = self._taken_up(found) if waiting or first else {}
            self._looked = self._looked or first
            for sid, root in waiting.items():
                if known is None or root.parent != self.servers_dir or sid in self.daemons or known.get(str(root)) == _folder_mark(root):
                    self._attach(sid, root)
                else:
                    self._arriving[sid] = root
                    self.problems[sid] = {"root": str(root), "name": root.name, "problem": STILL_ARRIVING}
                    threading.Thread(target=self._wait_for_copy, args=(sid, root), daemon=True, name=f"arriving:{sid}").start()

    def _managed(self, sid: str) -> bool:
        thread = self._threads.get(sid)
        return sid in self.daemons and thread is not None and thread.is_alive()

    #: A server folder that wasn't here before is left alone, not even its settings are read, until nothing in it has
    #: changed for this many seconds: it may still be being copied in, and its hours would start half of it (#753).
    COPY_WAIT = 15.0
    _looked = False  # (whether it was written down yet, since Craft Conductor was opened, which servers were here)

    def _taken_up(self, found: dict[str, Path]) -> dict | None:
        """The server folders that were looked after before (hub.json): those are taken up at once. None: all of them
        are, as when an earlier version, which didn't write them down, was here last."""
        if self.COPY_WAIT <= 0:
            return None
        known = self._hub_file().get("taken_up")
        if known is None:
            earlier = (self.state_dir / HUB_FILE).exists()
            self._note_taken_up(*(found.values() if earlier else ()))
            return None if earlier else {}
        return known

    def _note_taken_up(self, *roots: Path) -> None:
        def change(data: dict) -> None:
            known = {p: mark for p, mark in data.get("taken_up", {}).items() if os.path.isdir(p)}
            data["taken_up"] = {**known, **{str(root): _folder_mark(root) for root in roots}}
        try:
            now = self._hub_file().get("taken_up")
            if now is None or any(now.get(str(root)) != _folder_mark(root) for root in roots):
                self._update_hub_file(change)
        except OSError as e:  # (then it's looked at again the next time)
            log.warning("couldn't write down which servers are here: %s", e)

    def _wait_for_copy(self, sid: str, root: Path) -> None:
        """Take up a new server folder once it's all there. Looks at it in the background: it can have many files."""
        from . import locations as locmod
        look = locmod.Arriving(root, self.COPY_WAIT)
        try:
            while not self.stop_requested.is_set() and (root / configmod.CONFIG_NAME).exists():
                began = time.monotonic()
                if look.done():
                    with self._lock:
                        if not (self.uninstalling or getattr(self, "_scan_paused", False)):
                            self._arriving.pop(sid, None)
                            if self.discover().get(sid) == root and not self._managed(sid):
                                self._note_taken_up(root)
                                self._attach(sid, root)
                            return
                self.stop_requested.wait(max(2.0, 5 * (time.monotonic() - began)))
        finally:
            with self._lock:
                self._arriving.pop(sid, None)
                if self.problems.get(sid, {}).get("problem") == STILL_ARRIVING:
                    del self.problems[sid]

    def _attach(self, sid: str, root: Path) -> None:
        try:
            m = self.make_manager(configmod.load(root))
            m.mod_files = self.mod_files  # (files the setup page or a check already downloaded)
        except (ConfigError, OSError, ValueError) as e:
            problem = f"its craft-conductor.toml has a problem: {e}" if isinstance(e, ConfigError) else str(e)
            self.problems[sid] = {"root": str(root), "problem": problem}
            self.daemons.pop(sid, None)
            return
        if pid := running_pid(m):
            if pid != os.getpid():
                self.problems[sid] = {"root": str(root), "name": m.config.root.name,
                                      "problem": "another Craft Conductor window (or `craft-conductor run`) is running this server"}
                self.daemons.pop(sid, None)
                return
        self.problems.pop(sid, None)
        if self.COPY_WAIT > 0:
            self._note_taken_up(root)
        self._friends_download_on(sid, m)
        self._end_long_link(sid, m)
        from . import backup
        backup.keep_owner(root)
        try:  # (made with 0.31.4 or older: it only takes over the copies that are where it copies to now. It may have been
              # made on a new computer, and be told only later of the drive with the old one's copies, #781)
            copies = m.config.backups
            backup.start_copies_made(root, [place for place, used in (("folder", copies.copy_to), ("cloud", copies.cloud)) if not used])
        except OSError as e:
            log.warning("couldn't write down that %s has made no copies of its backups yet: %s", sid, e)
        d = Daemon(m, tick=self.tick, autostart=False, server_id=sid, hub_managed=True)
        d.hub = self
        m.notifier.listeners.append(lambda message, sid=sid: self.notice(sid, message))
        d.web_enabled = True  # problems are shown in the web UI instead of stopping craft-conductor
        self.daemons[sid] = d
        if self.closing:  # (a server being made as Craft Conductor closes)
            m.no_more_starts()
        t = threading.Thread(target=d.run, daemon=True, name=f"server:{sid}")
        self._threads[sid] = t
        t.start()

    def _friends_download_on(self, sid: str, m) -> None:
        """The friends' download is always on (the panel has no switch for it): a server that had it off gets it when
        Craft Conductor starts, with a link if it never had one (working for the usual days: the download port is only
        open while a link works). A link that stopped stays stopped: New links on the Friends page makes new ones.
        A server still waiting for first-time setup is left alone until it is created."""
        c = m.config.client
        if c.enabled or setupmod.is_pending(m.config.root):
            return
        from .clientpack import make_link
        try:
            configmod.set_value(m.config.path, "client", "enabled", "true")
            if not c.token:
                make_link(m.config.path)
            m.reload_config()
        except (ConfigError, OSError) as e:
            log.warning("couldn't switch on %s's friends' download: %s", sid, e)
            return
        log.info("switched on %s's friends' download (always on now)", sid)

    def _end_long_link(self, sid: str, m) -> None:
        """An invite link made before links worked a week at most ("until I make new ones", or
        30 days) stops now: while it works, the download port is open. The owner was told in the
        release notes before updating, and is told here again (activity and bell)."""
        from .clientpack import stop_link
        from .config import LINK_DAYS
        c, now = m.config.client, time.time()
        if not c.link_works(now) or (c.expires and c.expires <= now + max(LINK_DAYS) * 86400 + 3600):
            return
        try:
            stop_link(m.config.path, now)
            m.reload_config()
        except (ConfigError, OSError) as e:
            log.warning("couldn't stop %s's long-lived invite link: %s", sid, e)
            return
        log.info("stopped %s's invite link: links now work for a week at most", sid)
        m.notifier.send("The friends' invite links of this server stopped: links now work for a week at most (the download "
                        "port is only open while one works). Make new links on its Friends page; friends who already set up keep playing.")

    @property
    def health(self):
        """Warnings about this computer: disk space, CPU, memory (health.py)."""
        if self._health is None:
            from .health import Health
            self._health = Health(self)
        return self._health

    @property
    def push(self):
        if self._push is None:
            from .push import Push
            self._push = Push(self.state_dir)
        return self._push

    def notice(self, sid: str, message: str) -> None:
        """A server's message (what goes to Discord): kept for the bell, and sent to phones."""
        self.keep_notice(sid, message)
        self.phone_notify(sid, message)

    def keep_notice(self, sid: str, message: str) -> None:
        """Kept for the owner's bell (/api/hub's notices)."""
        with self._notice_lock:  # (times only go up: the page asks for the ones after the last it has)
            now = time.time()
            if self.notices and self.notices[-1]["time"] >= now:
                now = self.notices[-1]["time"] + 0.001  # (each one's time tells it apart)
            self.notices.append({"sid": sid, "message": str(message)[:NOTICE_CHARS], "time": now})

    def phone_notify(self, sid: str, message: str) -> None:
        """A server's message (what goes to Discord), to the phones that turned notifications on."""
        from .properties import read_properties, server_name
        d = self.daemons.get(sid)
        name = sid
        if d is not None:
            name = server_name(read_properties(d.m.server_dir / "server.properties"), sid)
        self.push.notify(name, message, url=f"/#s/{sid}/dashboard", tag=sid.replace("-", "_")[:32], sid=sid)

    def get(self, sid: str) -> Daemon | None:
        return self.daemons.get(sid)

    def only(self) -> tuple[str, Daemon] | None:
        """The one server, when there is exactly one (older single-server URLs use it)."""
        return next(iter(self.daemons.items())) if len(self.daemons) == 1 else None

    def ports(self, exclude: str | None = None) -> dict[int, str]:
        """Minecraft port -> server id, for every server here."""
        from .properties import read_properties
        out = {}
        for sid, d in list(self.daemons.items()):
            if sid != exclude:
                try:
                    out[int(read_properties(d.m.server_dir / "server.properties").get("server-port", "25565"))] = sid
                except ValueError:
                    pass
        return out

    HOLD_PORT = 30 * 60

    def free_port(self, start: int = 25565, hold: bool = False) -> int:
        """The first port from ``start`` nobody uses. With ``hold``, it's lent (to a throwaway server)
        and not given out again until :meth:`release_port`, or HOLD_PORT seconds."""
        taken, reserved = self.ports(), self.reserved_ports()
        with self._held_lock:
            now = time.monotonic()
            self._held_ports = {p: until for p, until in self._held_ports.items() if until > now}
            port = start
            while port in taken or port in reserved or port in self._held_ports or not port_free(port):
                port += 1
            if hold:
                self._held_ports[port] = now + self.HOLD_PORT
        return port

    def release_port(self, port: int) -> None:
        with self._held_lock:
            self._held_ports.pop(port, None)

    def reserved_ports(self) -> set[int]:
        """Ports craft-conductor itself listens on (the control panel, the tunnels' ways in to it, and
        the friends' download)."""
        out = {self.web.port}
        if self.ui is not None and self.ui.httpd is not None:
            out.add(self.ui.httpd.server_address[1])
        if self.ui is not None:
            doors = getattr(self.ui, "doors", None)
            if doors is not None:
                out |= {p for p in (*doors.ports(), int(doors.saved_tailscale().get("port") or 0)) if p}
        if not self.is_single:
            out.add(self.share_settings()["port"])
        return out

    def port_info(self, port: int, exclude: str | None = None) -> dict:
        """Whether a Minecraft port can be used: by another server here, by craft-conductor, or by another program."""
        from .properties import read_properties, server_name
        used_by = None
        sid = self.ports(exclude).get(port)
        if sid is not None and sid in self.daemons:
            used_by = server_name(read_properties(self.daemons[sid].m.server_dir / "server.properties"), sid)
        running_here = sid is not None and sid in self.daemons and _runs(self.daemons[sid])
        return {"port": port, "used_by": used_by, "craft-conductor": port in self.reserved_ports(),
                "busy": not running_here and not port_free(port), "suggestion": self.free_port()}

    def check_port(self, daemon: Daemon) -> None:
        """Refuse to start a server whose port another running server here already uses."""
        from .properties import read_properties, server_name
        port = read_properties(daemon.m.server_dir / "server.properties").get("server-port", "25565")
        for sid, other in list(self.daemons.items()):
            if other is daemon or not _runs(other):
                continue
            if read_properties(other.m.server_dir / "server.properties").get("server-port", "25565") == port:
                name = server_name(read_properties(other.m.server_dir / "server.properties"), sid)
                raise RuntimeError(f"port {port} is already used by {name}, which is running; "
                                   "stop it first, or give this server another port in its Settings")

    # ------------------------------------------- reaching a server from outside (reach.py)
    def taken_ports(self, exclude: str | None = None) -> set[int]:
        """Every port a server here (but ``exclude``) or Craft Conductor itself uses: Minecraft's,
        RCON's and the query port when they're on, Bedrock's (Geyser), the control panel's, the
        friends' download's."""
        from .properties import read_properties
        from .reach import geyser_ports
        out = set(self.reserved_ports())
        for sid, d in list(self.daemons.items()):
            if sid == exclude:
                continue
            try:
                props = read_properties(d.m.server_dir / "server.properties")
                out.add(int(props.get("server-port", "25565") or 25565))
                if props.get("enable-rcon") == "true":
                    out.add(int(props.get("rcon.port", "25575") or 25575))
                if props.get("enable-query") == "true":
                    out.add(int(props.get("query.port", "25565") or 25565))
                out.update(port for port, _ in geyser_ports(d.m.server_dir))  # (Bedrock players)
            except (OSError, ValueError):
                continue
        return out

    def pick_open_port(self, exclude: str | None = None, udp: bool = False) -> int:
        """A free port to open on the router for a server (reach.OPEN_RANGE, never 25565)."""
        from . import reach
        return reach.pick_port(self.taken_ports(exclude), reach.udp_free if udp else port_free)

    def why_reachable(self, daemon: Daemon) -> list[str]:
        """Why a server can be reached from the internet (reach.why_reachable)."""
        from . import reach
        from .properties import read_properties
        try:
            port = int(read_properties(daemon.m.server_dir / "server.properties").get("server-port", "25565") or 25565)
        except ValueError:
            port = 25565
        c = daemon.m.config
        return reach.why_reachable(c.reach_way, c.tunnel_address, self.upnp_settings()["enabled"] and c.reach_way == "forward",
                                   "" if self.is_single else self.share_settings()["address"],
                                   reach.read_state(c.state_dir).get("port_test"), port)

    def before_start(self, daemon: Daemon) -> None:
        """Before a server starts: the Bedrock port chosen for port forwarding goes into Geyser's
        config (Geyser writes it on its first start), and a reachable server made with the
        whitelist rule gets its whitelist on (reach.py)."""
        from . import reach
        wanted = reach.read_state(daemon.m.config.state_dir).get("bedrock_port")
        if isinstance(wanted, int) and daemon.m.config.reach_way == "forward":
            try:
                reach.set_geyser_port(daemon.m.server_dir, wanted)
            except (OSError, ValueError) as e:
                log.warning("couldn't set the Bedrock port in Geyser's config: %s", e)
        self.bedrock_both_ways(daemon)
        self.whitelist_when_reachable()

    def bedrock_both_ways(self, daemon: Daemon) -> bool:
        """Geyser 2.12 and later take only Bedrock's new connection method at first, which a Bedrock
        player who adds the server by address can't join with (#211): set it to take both, with a UDP
        port of its own for the new one (picked like the Bedrock port, and kept). Done once a server;
        a change made by hand afterwards stays. True when Geyser's config was changed (it takes it
        at its next start)."""
        from . import reach
        server_dir, state_dir = daemon.m.server_dir, daemon.m.config.state_dir
        if reach.geyser_transport(server_dir) not in ("nethernet", "both"):
            return False
        state = reach.read_state(state_dir)
        forward = daemon.m.config.reach_way == "forward"
        current = reach.geyser_webrtc_port(server_dir)
        if state.get("bedrock_both") and not (forward and current is not None and not reach.in_open_range(current)):
            return False
        bedrock, taken = reach.geyser_port(server_dir), self.taken_ports(exclude=daemon.server_id)
        port = current if current is not None and current != bedrock and current not in taken else state.get("webrtc_port")
        if forward and not (isinstance(port, int) and reach.in_open_range(port)):
            port = None  # (one in the range opened on routers)
        if not (isinstance(port, int) and port != bedrock and port not in taken):
            port = bedrock + 1 if not forward and bedrock < 65535 and bedrock + 1 not in taken and reach.udp_free(bedrock + 1) else None
        while port is None or port == bedrock:
            port = self.pick_open_port(exclude=daemon.server_id, udp=True)
        try:
            changed = reach.set_geyser_both(server_dir, port, replace=port != current)
        except (OSError, ValueError) as e:
            log.warning("couldn't set Geyser to take both of Bedrock's connection methods: %s", e)
            return False
        reach.write_state(state_dir, bedrock_both=True, webrtc_port=port)
        if changed and forward and self.upnp_settings()["enabled"]:
            threading.Thread(target=self.upnp_sync, daemon=True, name="upnp").start()
        return changed

    def after_ready(self, daemon: Daemon) -> None:
        """A server finished starting: its whitelist goes on if it could be reached meanwhile. Geyser writes
        its config on its first start, with only the new Bedrock connection method: it's set to both now, for
        the next start, and the owner told."""
        try:
            self.whitelist_when_reachable()
        except Exception:
            log.exception("couldn't look at the whitelist")
        try:
            if self.bedrock_both_ways(daemon):
                daemon.m.notifier.send("Bedrock players: Geyser was set up so they can join by address. "
                                       "Restart the server once for it to take effect.")
        except Exception:
            log.exception("couldn't check Geyser's connection methods")

    def whitelist_when_reachable(self, why: str = "") -> list[str]:
        """Turn the whitelist on for each server made with this rule (reach.py) that can now be
        reached from the internet and has it off, unless its owner turned it off knowingly.
        Each one says so in its activity (and the bell). Returns the servers' ids."""
        from . import reach
        from .players import Players, PlayerError
        from .properties import read_properties, server_name
        done = []
        for sid, d in list(self.daemons.items()):
            state = reach.read_state(d.m.config.state_dir)
            if not state.get("guarded") or state.get("opted_out"):
                continue
            state = d.state
            if state == "starting":  # (it has read its settings already: turned on as soon as it's up, after_ready)
                continue
            running = state == "running"
            props = read_properties(d.m.server_dir / "server.properties")
            if props.get("white-list", "false") == "true":
                continue
            reasons = self.why_reachable(d)
            if not reasons:
                continue
            if state == STILL_RUNNING:
                continue  # (left running from before: it wouldn't hear of it. Done as the server next starts, #609)
            try:
                Players(d.m.server_dir, d.m.http, d.send_command if running else None).act("whitelist-on", "")
            except (PlayerError, OSError) as e:
                log.warning("couldn't turn on %s's whitelist: %s", sid, e)
                continue
            name = server_name(props, sid)
            # Said as this server's (its Activity takes only its own messages): this runs in a page's request
            # (Sharing with friends) or a background check, and only reached the bell (#281).
            before = current_server()
            set_current_server(sid)
            try:
                log.info("turned on %s's whitelist: %s", sid, reasons[0])
                d.m.notifier.send(f"The whitelist of {name} is now on, because it can be reached from the internet "
                                  f"({why or reasons[0]}). Add your friends on the Players page.")
            finally:
                set_current_server(before)
            done.append(sid)
        return done

    def _check_health(self) -> None:
        if not self._health_lock.acquire(blocking=False):
            return  # (the last look hasn't finished: a drive that doesn't answer)
        try:
            self.health.check()
        except Exception:
            log.exception("couldn't check the computer's disk, CPU and memory")
        finally:
            self._health_lock.release()

    def memory_plan(self, adding: str | None = None) -> dict:
        """The memory given to the running servers (plus ``adding``, about to start) against this
        computer's, leaving some for the computer itself (limits.py)."""
        from . import limits, stats
        from .setup import suggested_memory_gb, total_ram_gb
        total = total_ram_gb()
        default = suggested_memory_gb(total)
        gb = lambda d: stats.heap_bytes(d.m.config.server.memory, default) / 1024 ** 3  # noqa: E731
        running = {sid: d for sid, d in list(self.daemons.items()) if _runs(d) and sid != adding}
        extra = self.daemons.get(adding)
        plan = limits.memory_fits([gb(d) for d in running.values()], gb(extra) if extra else 0.0, total)
        plan["running"] = [{"id": sid, "gb": round(gb(d), 1)} for sid, d in running.items()]
        plan["adding_gb"] = round(gb(extra), 1) if extra else 0.0
        # What's free now: other programs (a browser, a game) use memory the total doesn't say about (#187).
        from .health import memory_available_gb
        free = memory_available_gb()
        plan["available_gb"] = round(free, 1) if free is not None else None
        plan["fits_free"] = free is None or not extra or plan["adding_gb"] <= free - limits.FREE_MARGIN_GB
        return plan

    def check_memory(self, daemon: Daemon) -> None:
        """Say (in the activity) when starting this server gives the servers more memory than the
        computer has; the page asks before starting it (see memory_plan)."""
        sid = next((k for k, v in list(self.daemons.items()) if v is daemon), None)
        if sid is None:
            return
        plan = self.memory_plan(sid)
        if not plan["fits"]:
            log.warning("the running servers are given %.1f GB of memory with this one, and this computer has %.1f GB: "
                        "it may slow down or a server may crash; give them less memory, or stop one", plan["after_gb"], plan["total_gb"])
        elif not plan["fits_free"]:
            log.warning("this server is given %.1f GB of memory, and only %.1f GB is free on this computer now (other programs "
                        "use the rest): it may slow down, or Windows may fill the disk making room", plan["adding_gb"], plan["available_gb"])

    @property
    def staging_dir(self) -> Path:
        return self.state_dir / "staging"

    def _resume_copies(self) -> None:
        """The backups' copies to the cloud that waited when Craft Conductor closed go on, in the background (#754)."""
        from .cloud import in_use
        try:
            if in_use(self.state_dir):
                self.cloud.resume()
        except Exception:  # (the copies never keep Craft Conductor from opening)
            log.exception("couldn't go on with the copies to the cloud")

    @property
    def cloud(self):
        """The cloud backups are copied to, for every server here (cloud.py)."""
        from .cloud import Cloud
        if self._cloud is None or self._cloud.dir != self.state_dir / "cloud":
            def tools() -> Path:
                folder = self.state_dir / "tools"
                folder.mkdir(parents=True, exist_ok=True)
                return folder

            def notify(text: str) -> None:
                self.keep_notice("", text)
                try:
                    self.push.notify("Craft Conductor", text, url="/#craft-conductor", tag="cc_cloud", kind="backups")
                except Exception:  # (telling about it never stops the copies)
                    log.exception("couldn't send the notice about cloud backups")
            self._cloud = Cloud(self.state_dir, tools, self.http, notify=notify)
        return self._cloud

    @property
    def mod_files(self):
        """Mod files kept by their hash, for every server here (modfiles.py)."""
        from .modfiles import Store
        if getattr(self, "_mod_files", None) is None or self._mod_files.folder != self.state_dir / "mod-files":
            self._mod_files = Store(self.state_dir / "mod-files", self.http)
        return self._mod_files

    def stage_upload(self, handler, filename: str, max_bytes: int) -> dict:
        """Keep an upload (from the setup page) until the server it's for is created."""
        import secrets
        cutoff = time.time() - 86400
        if self.staging_dir.is_dir():
            for old in self.staging_dir.iterdir():
                if old.stat().st_mtime < cutoff:
                    rmtree(old, ignore_errors=True)
        sid = secrets.token_hex(8)
        dest = self.staging_dir / sid / filename
        receive(handler, dest, max_bytes)
        return {"id": sid, "filename": filename, "size": dest.stat().st_size}

    def world_source(self, choice: str) -> Path | None:
        """Where a world picked on the setup page (or Settings) is: an upload, or a singleplayer save."""
        from . import world
        if not choice:
            return None
        if choice.startswith("save:"):
            save = world.find_save(choice[5:])
            if world.in_use(save):  # (said now, on the page; copying checks again)
                raise ConfigError(world.OPEN_IN_MINECRAFT)
            return save
        found = list((self.staging_dir / choice).glob("*.zip")) if re.fullmatch(r"[a-f0-9]{16}", choice) else []
        if not found:
            raise ConfigError("the uploaded world isn't here any more; upload it again")
        return found[0]

    # ------------------------------------------- mods downloaded by hand, found where they were saved
    def hand_folders(self) -> list[str]:
        """The folders the owner said to always look in for mods downloaded by hand (besides Downloads)."""
        from .handdownload import MAX_FOLDERS
        return [p for p in self._hub_file().get("hand_folders", []) if isinstance(p, str)][:MAX_FOLDERS]

    def remember_hand_folder(self, folder: Path) -> list[str]:
        from .handdownload import MAX_FOLDERS

        def change(data: dict) -> list[str]:
            kept = [p for p in data.get("hand_folders", []) if isinstance(p, str) and p != str(folder)]
            data["hand_folders"] = ([str(folder)] + kept)[:MAX_FOLDERS]
            return data["hand_folders"]
        return self._update_hub_file(change)

    def forget_hand_folder(self, text: str) -> list[str]:
        def change(data: dict) -> list[str]:
            data["hand_folders"] = [p for p in data.get("hand_folders", []) if isinstance(p, str) and p != text]
            return data["hand_folders"]
        return self._update_hub_file(change)

    def look_for_hand_downloads(self, files: list[dict], extra: Path | None, into: Callable[[dict], Path]) -> dict:
        """Look for ``files`` (mods to download by hand, with CurseForge's SHA-1) in the Downloads
        folder, the folders to always look in and ``extra``; copy each one found to ``into(file)``.
        The answer names only the files asked for, never anything else in those folders, and says
        where it looks (``downloads``: None when there's no Downloads folder it can read)."""
        from . import folders, handdownload
        downloads, remembered = folders.downloads_dir(), self.hand_folders()
        places = handdownload.where_to_look(remembered, extra, downloads)
        found, wrong = handdownload.look([p for _, p in places], files) if files else ({}, {})
        taken, _ = handdownload.copy_found(found, files, into)
        label = {p: name for name, p in places}
        by_name = {x["filename"]: x for x in files}
        return {"found": [{"filename": x["filename"], "name": x["name"], "where": label.get(found[x["filename"]].parent, "")}
                          for x in taken],
                "wrong": [{"filename": f, "name": by_name[f]["name"], "where": label.get(p.parent, "")} for f, p in wrong.items()],
                "looked": [name for name, _ in places], "downloads": str(downloads) if downloads else None, "folders": remembered}

    def take_staged(self, stage_ids: list[str], mods_dir: Path) -> int:
        """Move jars picked with "Local files" on the setup page into a server's mods folder."""
        moved = 0
        for stage_id in stage_ids:
            folder = self.staging_dir / stage_id
            for f in folder.glob("*.jar"):
                mods_dir.mkdir(parents=True, exist_ok=True)
                shutil.move(str(f), mods_dir / f.name)
                moved += 1
            rmtree(folder, ignore_errors=True)
        return moved

    def staged_names(self, stage_id: str) -> list[str]:
        """The names of the mod files of one upload that still waits to be taken."""
        return [f.name for f in (self.staging_dir / stage_id).glob("*.jar")] if re.fullmatch(r"[a-f0-9]{16}", stage_id) else []

    def _new_id(self, base: str) -> str:
        """An id (and folder name) for a new server: no other server's, and no folder that's in use, its
        own or the backups of one taken off the list but kept (``<backups folder>/<id>``): sharing that,
        keeping the newest few of one would remove the other's."""
        loc = self.backups_location
        taken = set(self.discover()) | {HOME_ID}
        sid, n = base, 2
        while sid in taken or (self.servers_dir / sid).exists() or (loc is not None and (loc / sid).exists()):
            sid, n = f"{base}-{n}", n + 1
        return sid

    def _starts_clean(self, sid: str) -> None:
        """A new server gets this id: nothing of an earlier one with it carries over (one whose folder was deleted by
        hand, say): what people may do there, and friends waiting to be let in (#721)."""
        from .users import Users
        users = self.ui.users if self.ui is not None else Users(self.state_dir)
        if users.forget_server(sid):
            log.info("nobody has a grant for the earlier %s any more", sid)
        with self._requests_lock:
            self.join_requests.pop(sid, None)

    def create(self, spec: setupmod.SetupSpec) -> str:
        """Make a new server folder from the setup page and start installing it (not running it)."""
        if self.is_single:
            raise RuntimeError("this Craft Conductor runs a single server (`craft-conductor run`); use `craft-conductor start` for several")
        self._not_while_moving()
        with self._lock:
            sid = self._new_id(slugify(spec.motd))
            root = self.servers_dir / sid
            if spec.port in self.ports():
                if spec.port_chosen:
                    other = self.ports()[spec.port]
                    raise ConfigError(f"port {spec.port} is already used by another server here ({other}); pick another")
                spec.port = self.free_port(spec.port)  # two servers can't share a port
            if spec.port in self.reserved_ports():  # (the server couldn't start on it)
                if spec.port_chosen:
                    raise ConfigError(f"Craft Conductor itself uses port {spec.port} (the control panel or friends' "
                                      "downloads); pick another")
                spec.port = self.free_port(spec.port)
            from . import backup, reach
            if spec.reach == "forward" and not ((reach.in_open_range(spec.port) or spec.port_chosen and spec.port != reach.USUAL_PORT)
                                                and spec.port not in self.taken_ports() and port_free(spec.port)):
                spec.port = self.pick_open_port()  # (the router gets a port that isn't Minecraft's usual one; one typed in stays, #232)
            spec.reachable = (spec.reach in ("playit", "forward") or self.upnp_settings()["enabled"]
                              or bool(self.share_settings()["address"]))
            setupmod.whitelist_defaults(spec)  # (refused before any file is written: whitelist off unconfirmed)
            spec.network_access = False  # the hub's own setting decides who can open the panel
            spec.world_source = self.world_source(spec.world)  # before any files are written
            setupmod.world_not_newer(spec)
            self._starts_clean(sid)
            try:
                setupmod.mark_pending(root, spec)  # (first: cut short after this, its Setup page knows what was chosen)
            except ConfigError:
                rmtree(root, ignore_errors=True)  # (nothing but this folder was made)
                raise
            setupmod.write_settings(root, spec)
            backup.start_copies_made(root)
            if self.backups_location is not None:  # (its backups in the folder chosen for backups)
                self.set_server_backups(configmod.load(root), sid, self.backups_location)
            cfg = configmod.load(root)
            self.take_staged(spec.local_mods, cfg.server.dir / mods_folder(spec.loader))
            self.take_staged(spec.client_local, client_dir(cfg))  # friends' own files
            if cfg.manual_dir:
                self.take_staged(spec.manual_files, cfg.manual_dir)  # mods downloaded by hand (handdownload.py)
            self._attach(sid, root)
            d = self.daemons.get(sid)
            if d is None:
                raise RuntimeError(self.problems.get(sid, {}).get("problem", "the server couldn't be loaded"))
        log.info("creating server %s in %s", sid, root)
        if not d.submit("set up server", d.run_setup, spec):
            raise RuntimeError("the new server is busy; try again")
        return sid

    # ------------------------------------------------------------- where files are kept
    def locations(self) -> dict:
        """Where servers, backups (None: in each server's own folder) and exports are kept, and
        whether the owner has chosen (locations.py)."""
        from . import locations as places
        cached = getattr(self, "_locations", None)
        if cached is None:
            # (read while a move saves the new places, what was read is the old places: kept only if
            # nothing was saved meanwhile, or the page would show the old folder until the next save, #451)
            seen = getattr(self, "_locations_saved", 0)
            cached = places.read(self._hub_file(), self.home)
            if seen == getattr(self, "_locations_saved", 0):
                self._locations = cached
        return cached

    def _forget_locations(self) -> None:
        """The places changed on disk: read them again next time (and not keep one read before)."""
        self._locations_saved = getattr(self, "_locations_saved", 0) + 1
        self._locations = None

    @property
    def servers_dir(self) -> Path:
        return self.locations()["servers"]

    @property
    def exports_dir(self) -> Path:
        return self.locations()["exports"]

    @property
    def backups_location(self) -> Path | None:
        return self.locations()["backups"]

    def _save_locations(self, places: dict, chosen: bool = True, also: Callable[[dict], None] | None = None) -> None:
        """``also``: what else changes in hub.json, in the same write."""
        from . import locations as locmod

        def change(data: dict) -> None:
            if also:
                also(data)
            data["locations"] = locmod.stored(places, chosen)
        self._update_hub_file(change)
        self._forget_locations()

    def _backups_literal(self, cfg) -> str | None:
        return _backups_dir(cfg.path)

    def _backups_ours(self, sid: str, cfg) -> bool:
        """Whether a server's backups are where Craft Conductor puts them (its own folder, or the
        backups folder), so a move takes them along; a server whose file names another folder keeps it."""
        literal = self._backups_literal(cfg)
        loc = self.backups_location
        return literal in (None, "backups") or (loc is not None and Path(literal) == loc / sid)

    def set_server_backups(self, cfg, sid: str, location: Path | None) -> None:
        """Point a server's backups at ``location``/<id>, or back at its own folder (None)."""
        if location is None:
            configmod.unset_value(cfg.path, "backups", "dir")
        else:
            configmod.set_value(cfg.path, "backups", "dir", configmod.toml_string(str(location / sid)))

    def _not_while_moving(self) -> None:
        if (m := self.moving()) and m.get("running"):
            raise RuntimeError("Craft Conductor is moving its files to another folder; try again when it's done")

    def _imported_backups(self, root: Path, sid: str) -> None:
        """An imported server's backups go where this computer keeps backups. It's on the list already, with a
        backups folder of its own: this is never why an import failed, and one that's cut off is put back (recover_move)."""
        from . import locations as locmod
        cfg, loc, own = configmod.load(root), self.backups_location, root / "backups"
        if loc is None or not own.is_dir() or (loc / sid).exists():
            return
        plan = locmod.Plan("backups", None, loc, [locmod.Item(own, loc / sid)])
        try:
            locmod.prepare(plan)
            locmod.Mover(plan, self.state_dir, {"tomls": {str(cfg.path): None}}).run(lambda: self.set_server_backups(cfg, sid, loc))
        except (locmod.LocationError, OSError) as e:
            log.warning("the imported server's backups stay in %s: %s", own, e)
            put_tomls({str(cfg.path): None})

    def _busy(self, ds: dict) -> list[str]:
        out = []
        for sid, d in ds.items():
            name = sid
            try:
                from .properties import read_properties, server_name
                name = server_name(read_properties(d.m.server_dir / "server.properties"), sid)
            except OSError:
                pass
            if _runs(d):
                out.append(f"{name} is running")
            elif d.job:
                out.append(f"{name} is busy ({d.job['name']})")
            elif rehearsing(d):
                out.append(f"{name} is trying an update on a copy of itself (stop it on its Updates page)")
            elif d.m.journal_path.exists():
                out.append(f"{name} has an interrupted update to put right first (start it once)")
        return out

    def _servers_plan(self, old: Path, new: Path):
        """Moving the servers folder: each server folder in it (the ones on the list, and the ones
        taken off it but kept), and the managers of the servers in it."""
        from . import locations as locmod
        items = []
        if old.is_dir():
            items = [locmod.Item(d, new / d.name) for d in sorted(old.iterdir())
                     if d.is_dir() and (d / configmod.CONFIG_NAME).exists()]
        ds = {sid: d for sid, d in list(self.daemons.items()) if d.m.config.root.parent == old}
        return locmod.Plan("servers", old, new, items), ds

    def _backups_plan(self, old: Path | None, new: Path | None):
        """Moving the backups to ``new``/<id> (None: each server's own folder): the servers whose
        backups are where Craft Conductor puts them; the others keep theirs (said in ``keeps``)."""
        from . import locations as locmod
        items, ds, keeps = [], {}, []
        for sid, d in sorted(self.daemons.items()):
            cfg = d.m.config
            if not self._backups_ours(sid, cfg):
                keeps.append(f"{sid} keeps its own backups folder ({cfg.backups.dir}), set in its {configmod.CONFIG_NAME}")
                continue
            ds[sid] = d
            dst = new / sid if new else cfg.root / "backups"
            if cfg.backups.dir.is_dir() and locmod._norm(cfg.backups.dir) != locmod._norm(dst):
                items.append(locmod.Item(cfg.backups.dir, dst))
        return locmod.Plan("backups", old, new, items), ds, keeps

    def _exports_plan(self, old: Path, new: Path):
        """Moving the exports: each server's exports folder, and exports kept at the top. A folder
        moves whole only when it holds nothing but exports; a folder of the person's own that an
        export was put in keeps their files: only the exports in it move (#443, as uninstall: #427)."""
        from . import locations as locmod

        def export(p: Path) -> bool:
            return p.name.endswith(".craft-conductor.zip") and not p.is_dir()
        items = []
        if old.is_dir():
            for x in sorted(old.iterdir()):
                if export(x):
                    items.append(locmod.Item(x, new / x.name))
                elif x.is_dir() and (zips := sorted(e for e in x.iterdir() if export(e))):
                    if all(export(e) for e in x.iterdir()):
                        items.append(locmod.Item(x, new / x.name))
                    else:
                        items += [locmod.Item(e, new / x.name / e.name) for e in zips]
        ds = {sid: d for sid, d in list(self.daemons.items()) if d.job and d.job.get("name") == "export"}
        return locmod.Plan("exports", old, new, items), ds

    def plan_locations(self, wanted: dict) -> dict:
        """What choosing ``wanted`` (kind -> a folder; "" for backups: in each server's own folder)
        would do: the places, each move's plan, warnings, and the servers to stop first (``busy``).
        Refused (locations.LocationError) when a place can't be one, or a move couldn't go ahead."""
        from . import locations as locmod
        if self.is_single:
            raise locmod.LocationError("this Craft Conductor runs one server in its own folder (`craft-conductor run`): "
                                       "its backups and exports stay there")
        if (why := locmod.choosable()) is not None:
            raise locmod.LocationError(why)
        if (m := self.moving()) and m.get("running"):
            raise locmod.LocationError("Craft Conductor is already moving files; wait for it to finish")
        current = self.locations()
        new = {k: current[k] for k in locmod.KINDS}
        for kind, value in wanted.items():
            if kind not in locmod.KINDS:
                raise locmod.LocationError(f"unknown folder: {kind}")
            new[kind] = None if kind == "backups" and not value else Path(str(value))
        warnings: list[str] = []
        for kind in locmod.KINDS:
            if kind in wanted and new[kind] is not None:
                staying = current[kind] is not None and locmod._norm(new[kind]) == locmod._norm(current[kind])
                new[kind], w = locmod.check_place(kind, str(new[kind]), new, self.state_dir, staying=staying)
                warnings += w

        def same(a, b) -> bool:
            return (a and locmod._norm(a)) == (b and locmod._norm(b))
        plans, affected, keeps = [], {}, []
        if not same(new["servers"], current["servers"]):
            plan, ds = self._servers_plan(current["servers"], new["servers"])
            plans.append(plan)
            affected.update(ds)
        if not same(new["backups"], current["backups"]):
            plan, ds, keeps = self._backups_plan(current["backups"], new["backups"])
            plans.append(plan)
            affected.update(ds)
        if not same(new["exports"], current["exports"]):
            plan, ds = self._exports_plan(current["exports"], new["exports"])
            plans.append(plan)
            affected.update(ds)
        for plan in plans:
            locmod.prepare(plan)
        busy = self._busy(affected)
        if any(plan.kind == "servers" for plan in plans):
            busy += [f"{sid} is busy (being copied in)" for sid in self._arriving]
        return {"places": new, "plans": plans, "warnings": warnings, "keeps": keeps, "busy": busy}

    def change_locations(self, wanted: dict, go: bool = False) -> dict:
        """Choose where files are kept (see plan_locations). Without ``go``, only what it would do;
        with it, the places are saved and what's there is moved, in the background (``moving``)."""
        from . import locations as locmod
        p = self.plan_locations(wanted)
        summary = {"changes": [{"kind": plan.kind, "from": str(plan.old) if plan.old else None, "to": str(plan.new) if plan.new else None,
                                "count": len(plan.items), "size": plan.size} for plan in p["plans"]],
                   "warnings": p["warnings"], "keeps": p["keeps"], "busy": p["busy"]}
        if not go:
            return summary
        if p["busy"]:
            # (a line each: the page translates them line by line, #550)
            raise locmod.LocationError("stop these first: " + "\nalso: ".join(p["busy"]))
        if not any(plan.items for plan in p["plans"]):
            self._save_locations(p["places"])  # (nothing to move: only the setting)
            for kind in locmod.KINDS:
                if p["places"][kind]:
                    locmod.write_readme(kind, p["places"][kind])
            return {**summary, "move": None}
        self._mover = None
        self._move = {"running": True, "ok": None, "message": "", "kind": p["plans"][0].kind, "progress": 0.0,
                      "left": [], "changes": summary["changes"], "started": time.time()}
        threading.Thread(target=self._run_moves, args=(p,), daemon=True, name="move-files").start()
        return {**summary, "move": self.moving()}

    def moving(self) -> dict | None:
        """The move under way, or the last one (for the page): what, how far, and how it went."""
        status = getattr(self, "_move", None)
        mover = getattr(self, "_mover", None)
        if status and mover is not None and status.get("running"):
            status["progress"] = mover.progress()
        return dict(status) if status else None

    def _hold(self, ds: dict) -> list:
        """Keep these servers from doing anything (starting, updating, backing up) while files move."""
        held = []
        try:
            for sid, d in ds.items():
                if not d.ops.acquire(blocking=False):
                    raise RuntimeError(f"{sid} just started doing something; try again in a moment")
                d.job = {"name": "moving its files", "started": time.time()}
                held.append(d)
        except BaseException:
            self._release(held)
            raise
        return held

    @staticmethod
    def _release(held: list) -> None:
        for d in held:
            d.job = None
            d.ops.release()

    def _run_moves(self, p: dict) -> None:
        from . import locations as locmod
        status = self._move
        try:
            for plan in p["plans"]:
                status["kind"], status["progress"] = plan.kind, 0.0
                if plan.kind == "backups":  # (planned again: the servers may have just moved)
                    plan = self._backups_plan(plan.old, plan.new)[0]
                    locmod.prepare(plan)
                status["left"] = status["left"] + self._move_one(plan)
            status.update(running=False, ok=True, progress=1.0,
                          message="Moved." if not status["left"] else "Moved. Some old files were in use: they're still in their old place.")
            log.info("moved %s", ", ".join(f"{c['kind']} to {c['to'] or 'each server folder'}" for c in status["changes"]))
        except Exception as e:
            status.update(running=False, ok=False, message=str(e))
            log.warning("moving files stopped: %s", e)
        finally:
            self._mover = None
            self._forget_locations()

    def _move_one(self, plan) -> list[str]:
        """Move one kind of files (servers, backups or exports), holding the servers concerned: the
        old files that couldn't be deleted (in use)."""
        from . import backup, locations as locmod
        servers_move = plan.kind == "servers"
        if servers_move:
            ds = self._servers_plan(plan.old, plan.new)[1]
        elif plan.kind == "backups":
            ds = self._backups_plan(plan.old, plan.new)[1]
        else:
            ds = {}  # (exports: a new export waits for the move instead: Api.export)
        extra: dict = {}
        if plan.kind == "backups":
            extra = {"tomls": {str(d.m.config.path): self._backups_literal(d.m.config) for d in ds.values()},
                     "now": {str(d.m.config.path): str(plan.new / sid) if plan.new else None for sid, d in ds.items()}}
        if servers_move:  # (whose its copies of backups are, in the cloud and the copy folder, stays: #707)
            owners = [(backup.path_mark(i.src), i.dst, backup.copy_owner(i.src)) for i in plan.items]
        mover = self._mover = locmod.Mover(plan, self.state_dir, extra)
        held = self._hold(ds)
        stopped: dict = {}
        try:
            if servers_move:  # (their managers stop: every path they know changes)
                self._scan_paused = True
                for sid, d in ds.items():
                    d.stop_requested.set()
                    t = self._threads.pop(sid, None)
                    stopped[sid] = d
                    if t:
                        t.join(timeout=30)
                        if t.is_alive():  # (its manager is stuck: nothing moves under it, and it isn't started twice)
                            self._threads[sid] = t
                            del stopped[sid]
                            raise RuntimeError(f"{sid} didn't stop in time; nothing was moved. Try again in a moment")

            def switch() -> None:
                places = {k: self.locations()[k] for k in locmod.KINDS}
                places[plan.kind] = plan.new
                # Saving the place in hub.json is what decides (_went_in): what can fail on a full disk goes before it,
                # and nothing after it undoes the move (#751).
                if plan.kind == "backups":
                    now = {Path(p): x if x is None else configmod.toml_string(x) for p, x in extra["now"].items()}
                    with configmod.ready_values(now, "backups", "dir") as put:
                        self._save_locations(places)
                        mover.keep_note = bool(put())
                elif servers_move:
                    def move_hidden(data: dict) -> None:  # (servers taken off the list moved too)
                        data["hidden"] = [str(plan.new / Path(x).name) if Path(x).parent == plan.old else x
                                          for x in data.get("hidden", []) if isinstance(x, str)]
                        moved = data.setdefault("copy_owners", {})
                        for was, _, _ in owners:
                            moved.pop(was, None)
                        moved.update({backup.path_mark(dst): owner for _, dst, owner in owners})
                    self._save_locations(places, also=move_hidden)
                    if self._cloud is not None:
                        self._cloud.servers_moved([(i.src, i.dst) for i in plan.items])
                else:
                    self._save_locations(places)
            left = mover.run(switch)
        finally:
            self._release(held)
            if servers_move:
                for sid, d in stopped.items():
                    moved = plan.new / d.m.config.root.name
                    self._attach(sid, moved if (moved / configmod.CONFIG_NAME).exists() else d.m.config.root)
                self._scan_paused = False
            else:
                for d in ds.values():
                    try:
                        d.m.reload_config()
                    except (ConfigError, OSError):
                        pass
        if plan.new is not None:
            locmod.write_readme(plan.kind, plan.new)
        if plan.old is not None and plan.old.is_dir():
            try:  # (the old folder, left with only its README: gone)
                if not [x for x in plan.old.iterdir() if x.name != locmod.README]:
                    (plan.old / locmod.README).unlink(missing_ok=True)
                    plan.old.rmdir()
            except OSError:
                pass
        return [str(x) for x in left]

    def _went_in(self, data: dict) -> bool:
        """Whether a move that was cut off (its note) had its new place saved already: then its files are there."""
        kind, new, extra = data.get("kind"), data.get("new"), data["extra"]
        used = self.locations().get(kind)
        if (str(used) if used else None) != new:
            return False
        if kind != "backups" or "now" in extra:
            return True
        # (the backups of one server, imported: its own file decides. An older version set these files before the place)
        said = [_backups_dir(Path(p)) for p in extra.get("tomls") or {}]
        return bool(said) and all(x == new or (x and new and Path(x).parent == Path(new)) for x in said)

    def recover_move(self) -> str | None:
        """A move cut off last time (the computer turned off): put back, or finished when it was that far (locations.recover)."""
        from . import locations as locmod
        message = locmod.recover(self.state_dir, lambda extra: put_tomls(extra.get("tomls") or {}), self._went_in,
                                 lambda extra: put_tomls(extra.get("now") or {}))
        self._forget_locations()
        if message:
            log.warning(message)
            self._move = {"running": False, "ok": False, "message": message, "kind": "",
                          "progress": 0.0, "left": [], "changes": [], "started": time.time(), "recovered": True}
        return message

    def drop_unfinished(self) -> None:
        """At start: delete what an import that was cut off last time left (#745), in the background: it can be a lot."""
        from . import locations as locmod
        if left := locmod.unfinished(self.servers_dir, self.state_dir):
            log.info("an import was cut off last time: what it had unpacked is deleted (%s)", ", ".join(map(str, left)))
            threading.Thread(target=lambda: [locmod.drop_unfinished(x) for x in left], daemon=True, name="imports-clean").start()

    def import_server(self, stage_id: str, password: str | None = None, skip_locked: bool = False) -> dict:
        """Add a server from an export (Settings → Export on another computer): its id, and the
        secrets the export left out (``left_out``), to be entered again. An export with a locked
        part needs its password: then {"needs_password": True, "locked": [...]}, and the upload
        stays for the next try."""
        if self.is_single:
            raise RuntimeError("this Craft Conductor runs a single server (`craft-conductor run`); use `craft-conductor start` to import servers")
        if not re.fullmatch(r"[a-f0-9]{16}", stage_id or ""):
            raise ConfigError("that upload isn't here any more; upload the file again")
        found = list((self.staging_dir / stage_id).glob("*.zip"))
        if not found:
            raise ConfigError("that upload isn't here any more; upload the file again")
        from . import transfer
        try:
            sid, manifest = self.import_archive(found[0], password=password, skip_locked=skip_locked)
        except transfer.NeedsPassword as e:
            return {"needs_password": True, "locked": e.locked}
        rmtree(self.staging_dir / stage_id, ignore_errors=True)
        left_out = manifest.get("left_out")
        return {"id": sid, "left_out": [str(x) for x in left_out] if isinstance(left_out, list) else [],
                "opened": list(manifest.get("opened") or [])}

    EXPORT = re.compile(r"[^\\/:*?\"<>|\0]{1,200}\.craft-conductor\.zip")

    def exports_list(self) -> list[dict]:
        """The exports in the exports folder (each server's folder in it, and the top), newest
        first, for Import a server…: no upload needed for these."""
        from . import folders
        base, out = self.exports_dir, []
        if not base.is_dir():
            return out
        for p in [*base.glob("*.craft-conductor.zip"), *base.glob("*/*.craft-conductor.zip")]:
            try:
                st = os.lstat(p)
                if not stat.S_ISREG(st.st_mode) or folders.link_stat(st) or folders.link_stat(os.lstat(p.parent)):
                    continue
            except OSError:
                continue
            out.append({"path": p.relative_to(base).as_posix(), "server": p.parent.name if p.parent != base else "",
                        "name": p.name, "size": st.st_size, "created": st.st_mtime})
        return sorted(out, key=lambda x: -x["created"])[:500]

    def import_export(self, rel: str, password: str | None = None, skip_locked: bool = False) -> dict:
        """Import a server from an export in the exports folder (``rel``, as exports_list says it)."""
        from . import folders, locations as locmod, transfer
        if self.is_single:
            raise RuntimeError("this Craft Conductor runs a single server (`craft-conductor run`); use `craft-conductor start` to import servers")
        parts = str(rel or "").split("/")
        if not 1 <= len(parts) <= 2 or not self.EXPORT.fullmatch(parts[-1]) or any(x in ("", ".", "..") or "\\" in x for x in parts):
            raise ConfigError("that isn't an export in the exports folder")
        path = self.exports_dir.joinpath(*parts)
        try:
            st = os.lstat(path)
        except OSError:
            raise ConfigError("that export isn't in the exports folder any more") from None
        if not stat.S_ISREG(st.st_mode) or folders.link_stat(st) or not locmod.inside(path, self.exports_dir):
            raise ConfigError("that isn't an export in the exports folder")
        try:
            sid, manifest = self.import_archive(path, password=password, skip_locked=skip_locked)
        except transfer.NeedsPassword as e:
            return {"needs_password": True, "locked": e.locked}
        left_out = manifest.get("left_out")
        return {"id": sid, "left_out": [str(x) for x in left_out] if isinstance(left_out, list) else [],
                "opened": list(manifest.get("opened") or [])}

    def import_archive(self, archive: Path, name: str | None = None,
                       prepare: Callable[[Path], None] | None = None,
                       password: str | None = None, skip_locked: bool = False) -> tuple[str, dict]:
        """A new server from an export (``name`` renames it; ``prepare`` adjusts its folder
        before it's loaded): its id, and the export's details."""
        from . import backup, locations as locmod, transfer
        self._not_while_moving()
        manifest = transfer.read_manifest(archive)
        with self._lock:
            base = slugify(name or manifest.get("name") or manifest.get("folder") or "imported")
            root = None
            try:
                # (made whole where the list doesn't look: Craft Conductor closed meanwhile left half a server, #745)
                root = locmod.start_unfinished(self.servers_dir, self.state_dir, self._new_id(base))
                manifest = transfer.import_into(archive, root, password=password, skip_locked=skip_locked)
                backup.start_copies_made(root)
                sid = self._new_id(base)
                shown_as = self._fit_import(root, sid, manifest, name, prepare)
                self._starts_clean(sid)
                final = self.servers_dir / sid
                locmod.finish(root, final)
            except Exception as e:
                if root is not None:
                    locmod.drop_unfinished(root.parent)
                if isinstance(e, PermissionError) and os.name == "nt" and e.filename and Path(e.filename) == root:
                    raise transfer.TransferError("couldn't import it: another program (an antivirus, say) keeps one of its "
                                                 "new files open; try again in a few minutes") from e
                if isinstance(e, OSError):
                    raise transfer.TransferError(f"couldn't import it: {e}") from e
                raise
            # From here it's on the list: nothing that goes wrong now may say that the import failed.
            try:
                self._imported_backups(final, sid)
                self._attach(sid, final)
            except Exception:  # (the next look at the servers folder picks it up: scan)
                log.exception("imported %s, but it couldn't be opened yet", sid)
        log.info("imported %s into %s", shown_as, final)
        return sid, manifest

    def _fit_import(self, root: Path, sid: str, manifest: dict, name: str | None, prepare: Callable[[Path], None] | None) -> str:
        """Make an unpacked export fit in here, before it's on the list as ``sid``: its backups folder, name and port.
        Returns the name it's listed with."""
        from . import clientpack
        if manifest.get("friends_id") and any(clientpack.read_friends_id(d.m.config) == manifest["friends_id"]
                                              for d in list(self.daemons.values())):
            # A copy of a server that's here: friends set it up apart from the other (#254)
            (configmod.load(root).state_dir / clientpack.FRIENDS_ID).unlink(missing_ok=True)
        # (its backups: where this computer keeps them. Ones that came along are in its own folder until it's listed)
        self.set_server_backups(configmod.load(root), sid, None if (root / "backups").is_dir() else self.backups_location)
        from .properties import number, read_properties, server_name, write_properties
        props_path = configmod.load(root).server.dir / "server.properties"
        if name:
            write_properties(props_path, {"motd": name[:59]})
        elif (shown := server_name(read_properties(props_path), sid)) and shown.casefold() in self._names():
            # (two cards with the same name are easy to mix up: the copy is "Name (2)", as a name is the motd)
            n_copy = 2
            while f"{shown} ({n_copy})".casefold() in self._names():
                n_copy += 1
            write_properties(props_path, {"motd": f"{shown[:50]} ({n_copy})"})
            log.info("the imported server has the name of one already here (%s); it is now %s (%d)", shown, shown, n_copy)
        port = number(read_properties(props_path), "server-port", 25565)
        if port in self.ports():  # another server here already uses it
            new = self.free_port(port)
            write_properties(props_path, {"server-port": str(new)})
            log.info("the imported server used port %d, which is taken here; it now uses %d", port, new)
        if prepare:
            prepare(root)
        # (the name it's listed with: the export's own may be missing or damaged, #287)
        return server_name(read_properties(props_path), sid)

    def _names(self) -> set[str]:
        """The names of the servers here as the server list shows them (lower case)."""
        from .properties import read_properties, server_name
        out = set()
        for sid, d in list(self.daemons.items()):
            try:
                out.add(server_name(read_properties(d.m.server_dir / "server.properties"), sid).casefold())
            except OSError:
                out.add(sid.casefold())
        return out

    def delete(self, sid: str, delete_files: bool) -> str:
        """Take a server off the list; with ``delete_files``, also erase its world, mods,
        backups and settings. Only files craft-conductor made inside the server's folder are touched."""
        from . import backup
        with self._lock:
            d = self.daemons.get(sid)
            if d is None:
                return self._delete_rest(sid, delete_files)
            if _runs(d) or d.job:
                raise RuntimeError("stop the server (and wait for anything it's doing to finish) first")
            if rehearsing(d):  # (its copy runs from inside the server's folder, and would be left running)
                raise RuntimeError("an update is being tried on a copy of this server: stop it on its Updates page first")
            cfg = d.m.config
            root = cfg.root
            going = self._going(sid, d) if delete_files else []
            _refuse_if_held([cfg.path, *going])  # (before anything is changed, #756)
            d.stop_requested.set()
            t = self._threads.pop(sid, None)
            if t:
                t.join(timeout=30)
                if t.is_alive():  # (still busy: its folder is never deleted from under it)
                    self._threads[sid] = t
                    d.stop_requested.clear()  # (it carries on as before)
                    raise RuntimeError("it's still finishing something: try again in a minute")
            if delete_files:
                self._begin_deleting(sid, d, going)
            self.daemons.pop(sid, None)
            # It no longer counts as using its Java; deleted, a shared Java only it used goes too.
            others = {dd.m.lock.java_major for dd in self.daemons.values()}
            gone = d.m.java.forget(prune=delete_files, keep=others)
            if gone:
                log.info("removed the shared Java %s: no other server uses it", ", ".join(map(str, gone)))

            def forget(data: dict) -> None:
                data["extra"] = [p for p in data.get("extra", []) if p != str(root)]
                if not delete_files:
                    data["hidden"] = sorted(set(data.get("hidden", [])) | {str(root)})
                else:  # (the copies of its backups stay its own: the next server in this place gets another mark, and no
                       # other gets this one's, #761. One made again after its disk died, say, still finds its copies.)
                    owners = data.setdefault("copy_owners", {})
                    was = backup.copy_owner(root, owners)
                    owners.update({f"deleted {was}": was, backup.path_mark(root): secrets.token_hex(16)})
            self._update_hub_file(forget)
            if delete_files and self._cloud is not None:
                self._cloud.servers_moved([])  # (which folder there is whose is looked up again)
            if not delete_files:
                if setupmod.is_pending(root):
                    setupmod.let_go(root, cfg.server.dir)
                log.info("removed server %s from the list; its files are still in %s", sid, root)
                return f"removed from the list; its files are still in {root}"
            return self._erase(sid, root, going)

    def _going(self, sid: str, d: Daemon) -> list[Path]:
        """What goes when this server is deleted with its files, after its craft-conductor.toml: its backups last."""
        from . import locations as locmod
        cfg, root, loc, store = d.m.config, d.m.config.root, self.backups_location, d.m.java.dir
        chosen = loc is not None and locmod.inside(cfg.backups.dir, loc / sid) and cfg.backups.dir.is_dir()
        apart = [cfg.backups.dir] if chosen else []  # (its backups, in the folder chosen for backups)
        if root.parent == self.servers_dir:
            return [root, *apart]  # craft-conductor's own folder for this server
        # A folder craft-conductor doesn't own (the home folder, or one you pointed it at): delete
        # only what belongs to the server, and leave anything else there alone.
        inside = [cfg.server.dir, cfg.manual_dir, root / "craft-conductor.lock.json",
                  *([cfg.state_dir] if root != self.home else []), cfg.backups.dir]
        # (never anything outside the server's folder, nor the shared Java folder)
        return [p for p in inside if p is not None and p.exists() and root in p.parents
                and p != store and p not in store.parents] + apart

    def _begin_deleting(self, sid: str, d: Daemon, going: list[Path]) -> None:
        """From here on it's no server any more, whatever happens to the rest: its craft-conductor.toml goes first. What's
        left is noted in hub.json until it's gone, so that it's on the list and can be deleted there (#756)."""
        from . import removal
        from .properties import read_properties, server_name
        cfg = d.m.config
        note = {"name": server_name(read_properties(cfg.server.dir / "server.properties"), sid), "root": str(cfg.root),
                "paths": [str(p) for p in going],
                "problem": "Only a part of this server is deleted: Craft Conductor was closed before it was done. Press Delete again."}
        self._erasing = sid  # (until _erase is done, or this fails: not on the list as half deleted meanwhile)
        try:
            self._update_hub_file(lambda data: data.setdefault("deleting", {}).__setitem__(sid, note))
            try:
                removal.delete(cfg.path)
            except OSError as e:
                self._forget_deleting(sid)
                raise RuntimeError(_held_words(cfg.path, [cfg.path])) from e
        except BaseException:
            self._erasing = None
            raise

    def _erase(self, sid: str, root: Path, going: list[Path]) -> str:
        """Delete what's left of a server that is none any more."""
        from . import removal
        self._erasing, p = sid, root
        try:
            for p in going:
                removal.delete(p)
            if root == self.home:
                setupmod.clear_pending(root)
            elif root.parent != self.servers_dir and root.exists() and not any(root.iterdir()):
                root.rmdir()
        except OSError as e:
            log.warning("deleting server %s stopped halfway: %s", sid, e)
            file = _shown(e.filename or p, going)
            said = (f"Only a part of this server is deleted: {file} couldn't be. If it's open in another program, close that. "
                    "Then press Delete again.")
            self._update_hub_file(lambda data: data.get("deleting", {}).get(sid, {}).update(problem=said))
            raise RuntimeError(said) from e
        finally:
            self._erasing = None
        self._forget_deleting(sid)
        log.info("deleted server %s and all of its files (%s)", sid, root)
        return "deleted, with its world, mods and backups"

    def _forget_deleting(self, sid: str) -> None:
        def forget(data: dict) -> None:
            data.get("deleting", {}).pop(sid, None)
            if not data.get("deleting"):
                data.pop("deleting", None)
        self._update_hub_file(forget)

    def _half_deleted(self) -> dict[str, dict]:
        """The servers whose deletion stopped halfway, by id: ``name``, ``root``, ``paths`` and ``problem``. Not one where
        there's a whole server again: that note goes."""
        out = {}
        for sid, note in self._hub_file().get("deleting", {}).items():
            if sid == getattr(self, "_erasing", None) or not isinstance(note, dict) or not isinstance(note.get("root"), str) \
                    or not isinstance(note.get("paths"), list) or not all(isinstance(p, str) for p in note["paths"]):
                continue
            if any((Path(p) / configmod.CONFIG_NAME).exists() for p in (note["root"], *note["paths"])):
                self._forget_deleting(sid)
            elif any(os.path.lexists(p) for p in note["paths"]):
                out[sid] = {"name": str(note.get("name") or sid), "root": note["root"], "paths": note["paths"],
                            "problem": str(note.get("problem") or "")}
        return out

    def _delete_rest(self, sid: str, delete_files: bool) -> str:
        """Delete pressed for a server whose deletion stopped halfway."""
        note = self._half_deleted().get(sid)
        if note is None:
            raise RuntimeError("there's no server with that id")
        root, going = Path(note["root"]), [Path(p) for p in note["paths"]]
        if not delete_files:
            self._forget_deleting(sid)
            return f"removed from the list; its files are still in {root}"
        _refuse_if_held(going)
        return self._erase(sid, root, going)

    # ----------------------------------------------- router port forwarding
    UPNP_EVERY = 30 * 60  # renew the forwards (they're asked for with a 2-hour limit)

    def upnp_settings(self) -> dict:
        u = self._hub_file().get("upnp", {}) if not self.is_single else {}
        mapped = u.get("mapped") if isinstance(u.get("mapped"), list) else []
        return {"enabled": bool(u.get("enabled")), "mapped": [tuple(x) for x in mapped if isinstance(x, list) and len(x) == 2]}

    def upnp_wanted(self) -> list[tuple[int, str, str]]:
        """(port, protocol, label) craft-conductor forwards: the Minecraft port (and Bedrock's, on UDP, with
        Geyser) of each server set to "Open a port on my router" (reach.way "forward": never one set to only
        friends at home, or to playit.gg) and friends' downloads (only while a link works: the share server runs).
        Never the control panel's port or a server's RCON port, even if one of those is the same number."""
        from .properties import read_properties
        out, private = [], {self.web.port}
        if self.ui is not None and getattr(self.ui, "httpd", None) is not None:
            private.add(self.ui.httpd.server_address[1])  # (the port it actually listens on)
        for sid, d in sorted(self.daemons.items()):
            try:
                props = read_properties(d.m.server_dir / "server.properties")
                port = int(props.get("server-port", "25565") or 25565)
                if props.get("enable-rcon") == "true":
                    private.add(int(props.get("rcon.port", "25575") or 25575))
            except (OSError, ValueError):
                continue
            if d.m.config.reach_way != "forward":
                continue
            out.append((port, "TCP", f"Craft Conductor {sid}"[:60]))
            from .reach import geyser_ports
            for bedrock, proto in geyser_ports(d.m.server_dir):  # Bedrock players (Geyser)
                out.append((bedrock, proto, f"Craft Conductor {sid} Bedrock"[:60]))
        if self.share:
            out.append((self.share_settings()["port"], "TCP", "Craft Conductor friends' downloads"))
        seen, unique = set(), []
        for port, proto, label in out:
            if port in private:
                log.warning("not forwarding port %s on the router: the control panel or RCON uses it", port)
            elif (port, proto) not in seen:
                seen.add((port, proto))
                unique.append((port, proto, label))
        return unique

    def upnp_sync(self, enabled: bool | None = None) -> dict:
        """Forward the wanted ports (or, switched off, take back the ones craft-conductor forwarded)."""
        from . import upnp
        with self._upnp_lock:
            settings = self.upnp_settings()
            if enabled is not None:
                settings["enabled"] = enabled
            wanted = self.upnp_wanted() if settings["enabled"] else []
            status = {"enabled": settings["enabled"], "checked": time.time(), "ports": [], "router": "", "external_ip": "",
                      "error": "", "warning": "", "exposure": upnp.EXPOSURE_WARNING if settings["enabled"] else ""}
            mapped = set(settings["mapped"])
            if settings["enabled"] or mapped:
                try:
                    gw = self._gateway if self._gateway and time.time() - self._gateway_at < 600 else None
                    if gw is None:
                        gw = upnp.find()
                        self._gateway, self._gateway_at = gw, time.time()
                    status["router"] = gw.name
                    for port, proto in sorted(mapped - {(p, pr) for p, pr, _ in wanted}):
                        try:
                            upnp.remove(gw, port, proto)
                            mapped.discard((port, proto))
                        except upnp.UpnpError as e:
                            log.warning("couldn't take back port %s on the router: %s", port, e)
                    for port, proto, label in wanted:
                        try:
                            upnp.add(gw, port, proto, label)
                            mapped.add((port, proto))
                            status["ports"].append({"port": port, "protocol": proto, "label": label, "ok": True})
                        except upnp.UpnpError as e:
                            status["ports"].append({"port": port, "protocol": proto, "label": label, "ok": False, "error": str(e)})
                    if wanted:
                        try:
                            status["external_ip"] = upnp.external_ip(gw)
                            status["warning"] = upnp.shared_address(status["external_ip"]) or ""
                        except upnp.UpnpError:
                            pass
                except upnp.UpnpError as e:
                    self._gateway = None
                    status["error"] = str(e)
                except OSError as e:
                    self._gateway = None
                    status["error"] = f"couldn't look for the router ({e.strerror or e})"
            # (written into hub.json as it is now: anything saved while the router was asked stays)
            saved = {"enabled": settings["enabled"], "mapped": [list(x) for x in sorted(mapped)]}
            self._update_hub_file(lambda data: data.__setitem__("upnp", saved))
            self._upnp_status = status
            if status["error"] and settings["enabled"]:
                log.warning("automatic port forwarding: %s", status["error"])
            return status

    def _upnp_close(self) -> None:
        from . import upnp
        mapped = self.upnp_settings()["mapped"]
        gw = self._gateway or upnp.find(timeout=2)
        for port, proto in mapped:
            try:
                upnp.remove(gw, port, proto)
            except upnp.UpnpError as e:
                log.warning("couldn't take back port %s on the router: %s", port, e)
        self._update_hub_file(lambda data: data.__setitem__("upnp", {**data.get("upnp", {}), "mapped": []}))

    def upnp_status(self) -> dict:
        from .upnp import EXPOSURE_WARNING
        settings = self.upnp_settings()
        return self._upnp_status or {**settings, "ports": [], "checked": None, "error": "", "warning": "",
                                     "exposure": EXPOSURE_WARNING if settings["enabled"] else ""}

    # ---------------------------------------------------- playit.gg tunnels
    AGENT_CHECK_EVERY = 10  # (the pages ask while someone sets playit.gg up: the process list is read at most this often)

    def playit_agent(self) -> bool | None:
        from . import tunnel
        cached = getattr(self, "_agent_seen", None)
        if cached is None or time.monotonic() - cached[0] > self.AGENT_CHECK_EVERY:
            cached = self._agent_seen = (time.monotonic(), tunnel.agent_running())
        return cached[1]

    def playit_status(self) -> dict:
        """Getting playit.gg's program: whether it runs here, and how far the guided download is."""
        from . import tunnel
        agent = self.playit_agent()
        return {"platform": tunnel.platform(), "agent": agent,
                # (installed but stopped: started again, not downloaded again, #357)
                "installed": agent is True or tunnel.agent_installed(),
                "install": dict(getattr(self, "_playit_install", None) or {"state": "idle"}),
                "apt": list(tunnel.APT_STEPS), "download_page": tunnel.DOWNLOAD, "guide": tunnel.GUIDE,
                "signer": tunnel.SIGNER}

    def playit_install(self) -> dict:
        """Download playit.gg's installer, check it, and open it (Windows; only when asked)."""
        from . import tunnel
        if tunnel.platform() != "windows":
            raise RuntimeError("on this system, install playit.gg its own way (the steps are on the page)")
        with self._lock:
            if (getattr(self, "_playit_install", None) or {}).get("state") == "downloading":
                return self.playit_status()
            self._playit_install = {"state": "downloading", "got": 0, "size": None}

        def progress(got, size):
            self._playit_install = {"state": "downloading", "got": got, "size": size}

        def run():
            try:
                path, version = tunnel.download_installer(self.http, self.state_dir / "downloads" / "playit", progress)
                tunnel.open_installer(path)
                log.info("opened playit.gg's installer %s (checked: SHA-256 and %s's signature)", version, tunnel.SIGNER)
                self._playit_install = {"state": "opened", "version": version}
            except Exception as e:  # (said on the page; nothing that failed a check is kept or run)
                log.warning("couldn't get playit.gg's program: %s", e)
                self._playit_install = {"state": "error", "error": str(e)}
        threading.Thread(target=run, daemon=True, name="playit-install").start()
        return self.playit_status()

    def check_tunnels(self) -> None:
        """Check each server's playit.gg tunnel (every 5 minutes), and say when one stops or
        starts working again (in its activity, and to Discord if set up)."""
        for d in list(self.daemons.values()):
            if d.m.config.tunnel_address:
                d.tunnel_check(force=True)

    # -------------------------------------------------- friends asking to join
    JOIN_REQUESTS_KEPT = 20

    def add_join_request(self, sid: str, name: str, ip: str) -> str:
        """A friend (with the invite) asks to be let in: kept for the owner to Allow or Ignore
        on the Players page. One ask per address every 10 seconds; at most 20 waiting."""
        now = time.time()
        with self._requests_lock:
            last = self._request_times.get(ip, 0)
            if now - last < 10:
                return "slow down"
            self._request_times[ip] = now
            if len(self._request_times) > 500:  # forget old addresses
                self._request_times = {k: v for k, v in self._request_times.items() if now - v < 60}
            d = self.daemons.get(sid)
            if d is not None:
                from .players import Players
                try:
                    if any(str(p.get("name", "")).lower() == name.lower() for p in Players(d.m.server_dir)._read("whitelist")):
                        return "already allowed"
                except Exception:  # an unreadable whitelist: ask the owner anyway
                    pass
            before = self.join_requests.get(sid, [])
            waiting = [r for r in before if r["name"].lower() != name.lower()]
            again = len(waiting) < len(before)
            waiting.append({"name": name, "time": now})
            self.join_requests[sid] = waiting[-self.JOIN_REQUESTS_KEPT:]
        log.info("%s asks to join %s", name, sid)
        if d is not None and not again:  # (one message for a request that's waiting, however often they ask, #575)
            d.m.notifier.send(f"{name} asks to join: allow them on the Players page in Craft Conductor.")
        return "asked"

    def answer_join_request(self, sid: str, name: str) -> None:
        with self._requests_lock:
            self.join_requests[sid] = [r for r in self.join_requests.get(sid, []) if r["name"].lower() != name.lower()]

    def summary(self) -> list[dict]:
        out = []
        for sid, d in list(self.daemons.items()):
            from .properties import number, read_properties, server_name
            props = read_properties(d.m.server_dir / "server.properties")
            lk = d.m.lock
            state = d.state
            out.append({
                "id": sid, "name": server_name(props, sid), "state": state,
                "setup_pending": d.setup_pending, "job": d.job, "minecraft": lk.minecraft,
                "loader": lk.loader or d.m.config.server.loader,
                "players": None if state == STILL_RUNNING else len(d.players),  # (None: not known, there may be some, #609)
                "max_players": number(props, "max-players", 20),
                "port": props.get("server-port", "25565"), "folder": str(d.m.config.root),
                "update": bool(d.last_check and not d.last_check.get("up_to_date") and d.last_check.get("target")),
                "crashed_at": d.crashed_at, "last_job": d.last_job,
                "join_requests": len(self.join_requests.get(sid, [])),
                "icon": servericon.stamp(d.m.server_dir),  # (when it changed: the page asks for the new picture)
                # (a mistake typed into its craft-conductor.toml while it runs: said here at once, not after a restart, #283)
                **({"problem": LEFT_RUNNING_HERE} if state == STILL_RUNNING else {"problem": d.config_problem} if d.config_problem else {}),
            })
        for sid, p in list(self.problems.items()):
            out.append({"id": sid, "name": p.get("name") or sid, "state": "unavailable", "problem": p["problem"],
                        "folder": p["root"]})
        for sid, p in self._half_deleted().items():
            if sid not in self.daemons and sid not in self.problems:
                out.append({"id": sid, "name": p["name"], "state": "unavailable", "problem": p["problem"], "folder": p["root"],
                            "partly_deleted": True})
        return out

    # ------------------------------------------------------ self-update
    def update_channel(self) -> str:
        """Which Craft Conductor releases are offered: stable (the default) or beta too."""
        if self._single:
            return self._single.m.config.self_update_channel
        saved = self._hub_file().get("self_update")
        return selfupdate.channel_or_default(saved.get("channel") if isinstance(saved, dict) else None)

    def set_update_channel(self, channel: str) -> None:
        if channel not in selfupdate.CHANNELS:
            raise ConfigError("the update channel is stable or beta")
        if self._single:
            configmod.set_value(self._single.m.config.path, "craft-conductor", "update_channel", json.dumps(channel))
            self._single.m.reload_config()
            self.updater.forget()  # (what was offered may not be on this channel)
            return

        def change(data: dict) -> None:
            saved = data.get("self_update") if isinstance(data.get("self_update"), dict) else {}
            data["self_update"] = {**saved, "channel": channel}
        self._update_hub_file(change)
        self.updater.forget()
        log.info("Craft Conductor updates: %s channel", channel)

    def check_self_update(self) -> str:
        if self._single:
            return self._single.check_self_update()
        if self.updater.in_progress:  # (what's being installed isn't offered again)
            return f"Craft Conductor {self.updater.release['version']} is being installed"
        try:
            release = selfupdate.check(self.http, channel=self.update_channel())
        except Exception as e:
            log.info("craft-conductor update check failed: %s", e)
            return f"couldn't check for Craft Conductor updates: {e}"
        if release is None:
            self.updater.offer(None)
            return f"Craft Conductor {selfupdate.__version__} is the latest version"
        can, why = selfupdate.install_method(release)
        first = self.updater.offer({**release.to_dict(), "current": selfupdate.__version__, "can_install": can, "reason": why})
        if first:  # (phones are told too; the update itself is done in the control panel)
            self.update_push(f"Craft Conductor {release.version} is available (you have {selfupdate.__version__}). "
                             "Open Craft Conductor on your computer to update.", "/#craft-conductor")
        return f"Craft Conductor {release.version} is available"

    def self_update_info(self) -> dict | None:
        """The update on offer and where it stands (selfupdate.Updater.snapshot), or None."""
        return self.updater.snapshot()

    def start_self_update(self, version: str) -> bool:
        """Accept the update and install it in the background. False when one is already under way:
        a second click (or a second browser) starts nothing. When this copy doesn't know that version
        yet (it was just started again: after a failed update put it back, #245), it looks first."""
        u = self.updater
        if not u.in_progress and version and u.release is None:
            self.check_self_update()
        if not self.updater.begin(version):
            return False
        self.run_job(f"update Craft Conductor to {version}", self.apply_self_update)
        return True

    def apply_self_update(self) -> str:
        """Install the accepted update (see start_self_update), stop every server cleanly, and
        restart craft-conductor on the new version."""
        if self._single:
            return self._single.apply_self_update()
        u = self.updater
        if not u.in_progress:
            raise RuntimeError("no craft-conductor update is accepted")
        old, new = selfupdate.__version__, (u.release or {}).get("version", "")
        try:
            message = u.run_install(self.http, self.state_dir)
        except Exception as e:
            self.update_failed(old, new, str(e), bool(u.failure and u.failure.get("reverted")))
            raise
        running = {sid: d for sid, d in list(self.daemons.items()) if d.proc and d.proc.running}
        # They're stopped for the update and started again on the new version (start_after_update).
        if running:
            try:
                self._update_hub_file(lambda data: data.__setitem__(START_AFTER_UPDATE, {"servers": sorted(running), "at": time.time()}))
            except (OSError, ValueError) as e:  # (a full disk: they stay off, but the update that's in place goes on, #749)
                log.warning("couldn't note which servers to start again after the update: %s", e)
        if any(d.players for d in running.values()):
            for d in running.values():
                d.proc.say("Server restarting in 1 minute: updating the server manager")
            self.stop_requested.wait(60)
        for d in running.values():
            d.proc.say("Restarting now!")
        log.info("%s; restarting Craft Conductor", message)
        self.restart_requested = True
        self.stop_requested.set()
        return message

    START_AFTER_UPDATE_WAIT = 600     # seconds after the update at most: a guard that never let go doesn't hold them back
    START_AFTER_UPDATE_EXPIRY = 3600  # an older note (Craft Conductor was closed meanwhile) starts nothing by surprise

    def start_after_update(self) -> bool:
        """Start again the servers that were running before Craft Conductor updated itself (they were
        stopped for it), once the update's guard has let the previous version go (rollback.py), so
        that putting the previous version back never meets servers already running. True while
        that's still to come (the loop asks again)."""
        noted = self._hub_file().get(START_AFTER_UPDATE)
        if not noted:
            return False
        at = noted.get("at") if isinstance(noted, dict) else None
        waited = time.time() - at if isinstance(at, (int, float)) else self.START_AFTER_UPDATE_EXPIRY + 1
        if waited <= self.START_AFTER_UPDATE_EXPIRY and rollback.pending(self.state_dir) is not None \
                and waited < self.START_AFTER_UPDATE_WAIT:
            return True  # (the new version is still proving itself)
        self._update_hub_file(lambda data: data.pop(START_AFTER_UPDATE, None))
        if waited > self.START_AFTER_UPDATE_EXPIRY:
            log.info("not starting the servers that ran before the last update of Craft Conductor: that was a while ago")
            return False
        for sid in noted.get("servers", []) if isinstance(noted, dict) else []:
            d = self.daemons.get(str(sid))
            if d is None or d.setup_pending or _runs(d):
                continue
            if d.submit("start", d.start_server):
                log.info("starting %s again: it was running before Craft Conductor updated", sid)
        return False

    # What the phones (and Discord) are told about the update. Phones can't update anything: they're told,
    # and tapping the notification opens Craft Conductor, where it's done.
    def update_push(self, message: str, url: str = "/") -> None:
        try:
            self.push.notify("Craft Conductor", message, url=url, tag="cc_update", kind="updates")
        except Exception:
            log.exception("couldn't send the update notification")

    def update_failed(self, old: str, new: str, why: str, reverted: bool) -> None:
        """An update that didn't work, before the restart (Craft Conductor carries on): recorded, so every
        open page and phone hears of it once."""
        message = f"The update to Craft Conductor {new} didn't work: {why}"
        if reverted:
            message += f" Craft Conductor {old} is back."
        rollback.record_failure(self.state_dir, old, new, message, reverted)
        self.update_push(message[:300], "/#craft-conductor")

    def settle_update(self) -> None:
        """Called once the control panel is up. If this copy is the one an update was installing, it says so
        (the guard then lets the previous version go); and the phones hear how the last update ended."""
        try:
            outcome = rollback.settle(self.state_dir, selfupdate.__version__)
        except Exception:
            log.exception("couldn't settle the last update")
            return
        if outcome:
            if outcome.get("ok"):
                self.update_push(f"Craft Conductor was updated to {outcome['to']}. Open it to launch the new version.")
            else:
                self.update_push(outcome.get("message") or "The Craft Conductor update didn't work.", "/#craft-conductor")

    def update_result(self) -> dict | None:
        """How the last update ended, for the page (read again only when the file changed: every page asks every 2 s)."""
        path = self.state_dir / rollback.RESULT
        try:
            stamp = path.stat().st_mtime_ns
        except OSError:
            return None
        cached = getattr(self, "_result_cache", None)
        if cached is None or cached[0] != stamp:
            cached = self._result_cache = (stamp, rollback.public(rollback.result(self.state_dir)))
        return cached[1]

    def run_job(self, name: str, fn: Callable[[], str]) -> None:
        """Run a hub-level task (like installing a craft-conductor update) in the background."""
        def runner():
            set_current_server(None)
            try:
                fn()
            except Exception as e:
                log.error("%s failed: %s", name, e)
        threading.Thread(target=runner, daemon=True, name=f"hub:{name}").start()

    def _on_stop_signal(self, *_args) -> None:
        # Never touch a threading lock in a signal handler: Python runs handlers on the main thread,
        # so Event.set() self-deadlocks if the signal lands while Event.wait() holds its lock (#469).
        self._stop_signal = True

    def _wait_stop(self, timeout: float) -> None:
        if not self._stop_signal:
            self.stop_requested.wait(timeout)
        if self._stop_signal:
            self.stop_requested.set()

    # --------------------------------------------------------- lifecycle
    def run(self) -> int:
        """Serve the web UI and manage the servers until asked to stop."""
        from .web import WebUI

        state = self.state_dir
        state.mkdir(parents=True, exist_ok=True)
        if pid := running_hub(self.home):
            log.error("Craft Conductor is already running (pid %s)", pid)
            return 1
        note_pid(hub_pid_path(self.home))
        hub_stop_path(self.home).unlink(missing_ok=True)
        from . import preview
        threading.Thread(target=preview.clean, args=(self,), daemon=True, name="preview-clean").start()  # last time's maps
        threading.Thread(target=shutil.rmtree, args=(self.state_dir / "trials",), kwargs={"ignore_errors": True},
                         daemon=True, name="trials-clean").start()  # (a mod test cut off last time)
        if threading.current_thread() is threading.main_thread():
            for sig in (signal.SIGTERM, signal.SIGINT):
                signal.signal(sig, self._on_stop_signal)
            register_dump_signal()
        ui = None
        try:
            self.recover_move()
            self.drop_unfinished()
            self.scan()
            self._resume_copies()
            ui = WebUI(self)
            ui.start(fallback=not self.web_port_chosen)
            self.ui = ui
            hub_panel_path(self.home).write_text(ui.url, encoding="utf-8")  # (opening Craft Conductor again finds it)
            self.settle_update()
            if self.open_browser:
                from .opener import open_url
                threading.Timer(1.0, open_url, args=(ui.url,)).start()
            next_scan, next_self_check = 0.0, time.monotonic() + 30
            next_status = time.monotonic() + 20
            next_tunnels = time.monotonic() + 60
            next_upnp = time.monotonic() + 15
            next_health = time.monotonic() + 30
            after_update = START_AFTER_UPDATE in self._hub_file()  # (servers stopped for an update of Craft Conductor)
            while not self.stop_requested.is_set():
                if self._stop_signal:
                    self.stop_requested.set()
                    break
                if hub_stop_path(self.home).exists():
                    hub_stop_path(self.home).unlink(missing_ok=True)
                    log.info("stop requested")
                    break
                if self.uninstalling:  # (Craft Conductor is being removed: nothing is started or written again)
                    self._wait_stop(self.tick)
                    continue
                try:  # (one step going wrong is logged, and the next go round tries again: never Craft Conductor stopping)
                    now = time.monotonic()
                    if now >= next_scan:
                        next_scan = now + SCAN_EVERY
                        self.scan()
                        self.update_share()
                        if after_update:
                            after_update = self.start_after_update()
                    if now >= next_self_check:
                        next_self_check = now + SELF_CHECK_INTERVAL
                        self.run_job("craft-conductor update check", self.check_self_update)
                    if now >= next_tunnels:
                        next_tunnels = now + 300
                        threading.Thread(target=self.check_tunnels, daemon=True, name="tunnels").start()
                    if now >= next_upnp:
                        next_upnp = now + self.UPNP_EVERY
                        if self.upnp_settings()["enabled"]:
                            threading.Thread(target=self.upnp_sync, daemon=True, name="upnp").start()
                    if now >= next_health:
                        next_health = now + 60
                        threading.Thread(target=self._check_health, daemon=True, name="health").start()
                    if now >= next_status:
                        next_status = now + 30
                        threading.Thread(target=self.discord_status, daemon=True, name="discord-status").start()
                        threading.Thread(target=self.sync_discord_bot, daemon=True, name="discord-whitelist-sync").start()
                except Exception:
                    log.exception("something went wrong in Craft Conductor's own loop; carrying on")
                self._wait_stop(self.tick)
            rollback.closed(self.state_dir)
            return 0
        finally:
            self.closing = True
            for d in list(self.daemons.values()):
                d.m.no_more_starts()
            if self._cloud is not None:
                self._cloud.close()
            if ui:
                ui.stop()
            if self.share:
                self.share.stop()
            if self._hub_file().get("discord", {}).get("status_channel"):
                self.discord_status(off=True)  # say craft-conductor is closed, rather than leave "online" up
            if self.discord_bot is not None:
                self.discord_bot.close()
            self.stop_throwaway_servers()
            if self.upnp_settings()["mapped"]:  # the servers stop: close the ports on the router too
                try:
                    self._upnp_close()
                except Exception:
                    log.exception("couldn't take the ports back on the router")
            self._stop_all()
            hub_panel_path(self.home).unlink(missing_ok=True)
            drop_pid(hub_pid_path(self.home))

    def stop_throwaway_servers(self) -> None:
        """Stop the servers Craft Conductor makes for a while: a map's private server, a mod test's or
        a map's server still being made, an update rehearsal's copy of a server (each a process of its
        own: it would keep running, holding its port, memory and files, after Craft Conductor)."""
        if self.map_session is not None:  # (a map's private server)
            self.map_session.close()
        if self.gallery is not None:
            self.gallery.cancel.set()
        for job in [*self.trials.values(), *self.previews.values()]:
            if job.state == "running":
                try:
                    job.stop()
                except Exception:
                    log.exception("couldn't stop a mod test's or map's server")
        for d in list(self.daemons.values()):  # (an update rehearsal's copy of a server)
            if d.rehearsal is not None:
                d.rehearsal.close()

    def _stop_all(self) -> None:
        for d in self.daemons.values():
            d.stop_requested.set()
        # (one that's still starting gets the time to come up, and as long again to stop: ServerProcess.stop)
        longest = 2 * max((d.m.config.server.stop_timeout for d in self.daemons.values()), default=60) + CLOSE_WAIT + 30
        for t in self._threads.values():
            t.join(timeout=longest)
        noted = self._hub_file().get(START_AFTER_UPDATE)
        if isinstance(noted, dict):  # (closing for its own update: players were warned a minute before)
            servers = noted.get("servers", [])
            again = [sid for sid in servers if not _stopped_on_purpose(self.daemons.get(str(sid)))]
            if again != servers:
                try:
                    self._update_hub_file(lambda data: data.__setitem__(START_AFTER_UPDATE, {**noted, "servers": again}))
                except Exception:
                    log.exception("couldn't write down which servers stay off after the update")
